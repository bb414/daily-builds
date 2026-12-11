"""Anki packages (.apkg) without Anki installed.

write_apkg: the deck as a real Anki package. Each word becomes a "Basic (and
reversed card)" note: card 1 asks for the meaning (Háček's "read"), card 2 for
the word (Háček's "write"). Words you have drilled arrive as review cards with
the same due date and the same FSRS memory state (stability and difficulty), so
Anki's own FSRS carries on where Háček left off. Your answers go into Anki's
review log, which Anki's FSRS optimiser can learn from.

read_apkg: notes, decks, tags and review history from a package exported by
Anki (tick "Support older Anki versions" when exporting, so the collection is
stored in the older format Python's sqlite3 can open).

Standard library only.
"""
import hashlib
import html
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timezone

from . import model as M

MODEL_ID = 1733900000001
DECK_BASE = 1733900000100
BASE91 = ('abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'
          '!#$%&()*+,-./:;<=>?@[]^_`{|}~')

SCHEMA = '''
CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null,
  ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null,
  models text not null, decks text not null, dconf text not null, tags text not null);
CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null,
  usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null,
  flags integer not null, data text not null);
CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null,
  mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null,
  ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null,
  odue integer not null, odid integer not null, flags integer not null, data text not null);
CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null,
  ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null);
CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);
CREATE INDEX ix_notes_usn on notes (usn);
CREATE INDEX ix_cards_usn on cards (usn);
CREATE INDEX ix_revlog_usn on revlog (usn);
CREATE INDEX ix_cards_nid on cards (nid);
CREATE INDEX ix_cards_sched on cards (did, queue, due);
CREATE INDEX ix_revlog_cid on revlog (cid);
CREATE INDEX ix_notes_csum on notes (csum);
'''

CSS = ('.card { font-family: Arial, sans-serif; font-size: 24px; text-align: center; color: #2a0d18; background: #f6f1f4; }\n'
       '.card small { color: #6b4757; font-size: 16px; }')


def guid_for(text):
    """A stable note guid (Anki's base-91 style), so importing again updates notes instead of duplicating them."""
    n = int.from_bytes(hashlib.sha256(text.encode('utf-8')).digest()[:8], 'big')
    out = []
    while n:
        out.append(BASE91[n % 91])
        n //= 91
    return ''.join(reversed(out)) or 'a'


def strip_html(s):
    return html.unescape(re.sub(r'<[^>]*>', '', s))


def field_checksum(s):
    return int(hashlib.sha1(strip_html(s).encode('utf-8')).hexdigest()[:8], 16)


def day_start_ms(iso, seq=0):
    d = datetime.strptime(iso, '%Y-%m-%d').replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000) + 12 * 3600 * 1000 + seq


def _model(now):
    tmpl = lambda name, ordinal, q, a: {'name': name, 'ord': ordinal, 'qfmt': q, 'afmt': a, 'bqfmt': '', 'bafmt': '', 'did': None, 'bfont': '', 'bsize': 0}
    fld = lambda name, ordinal: {'name': name, 'ord': ordinal, 'sticky': False, 'rtl': False, 'font': 'Arial', 'size': 20, 'media': []}
    return {
        'id': str(MODEL_ID), 'name': 'Háček (read and write)', 'type': 0, 'mod': now, 'usn': -1, 'sortf': 0, 'did': None,
        'tmpls': [tmpl('Read', 0, '{{Front}}', '{{FrontSide}}<hr id=answer>{{Back}}'),
                  tmpl('Write', 1, '{{Back}}', '{{FrontSide}}<hr id=answer>{{Front}}')],
        'flds': [fld('Front', 0), fld('Back', 1)],
        'css': CSS, 'latexPre': '\\documentclass[12pt]{article}\n\\special{papersize=3in,5in}\n\\usepackage[utf8]{inputenc}\n\\usepackage{amssymb,amsmath}\n\\pagestyle{empty}\n\\setlength{\\parindent}{0in}\n\\begin{document}\n',
        'latexPost': '\\end{document}', 'latexsvg': False, 'tags': [], 'vers': [], 'req': [[0, 'any', [0]], [1, 'any', [1]]],
    }


def _deck(did, name, now):
    return {'id': did, 'name': name, 'mod': now, 'usn': -1, 'desc': '', 'dyn': 0, 'conf': 1, 'collapsed': False, 'browserCollapsed': False,
            'extendNew': 0, 'extendRev': 0, 'lrnToday': [0, 0], 'newToday': [0, 0], 'revToday': [0, 0], 'timeToday': [0, 0]}


DCONF = {'1': {'id': 1, 'name': 'Default', 'mod': 0, 'usn': 0, 'maxTaken': 60, 'autoplay': True, 'timer': 0, 'replayq': True, 'dyn': False,
               'new': {'bury': False, 'delays': [1.0, 10.0], 'initialFactor': 2500, 'ints': [1, 4, 0], 'order': 1, 'perDay': 20},
               'lapse': {'delays': [10.0], 'leechAction': 1, 'leechFails': 8, 'minInt': 1, 'mult': 0.0},
               'rev': {'bury': False, 'ease4': 1.3, 'ivlFct': 1.0, 'maxIvl': 36500, 'perDay': 200, 'hardFactor': 1.2}}}


def write_apkg(project, path, today, filt=None, history=True):
    """Write the deck to an Anki package. Returns counts of notes, cards and review log rows."""
    cards = [c for c in project['cards'] if (not filt or ((not filt.get('lang') or c['lang'] == filt['lang']) and (not filt.get('tag') or filt['tag'] in c['tags'])))]
    now = int(datetime.now(timezone.utc).timestamp())
    today_num = M.day_num(today)
    crt_day = today_num - 2000
    crt = crt_day * 86400
    langs = sorted({c['lang'] for c in cards})
    deck_ids = {lang: DECK_BASE + i for i, lang in enumerate(langs)}
    decks = {'1': _deck(1, 'Default', now)}
    decks['1']['desc'] = ''
    for lang, did in deck_ids.items():
        decks[str(did)] = _deck(did, 'Háček::' + M.lang_name(lang), now)
    conf = {'schedVer': 2, 'activeDecks': [1], 'curDeck': 1, 'newSpread': 0, 'collapseTime': 1200, 'timeLim': 0, 'estTimes': True, 'dueCounts': True,
            'curModel': str(MODEL_ID), 'nextPos': len(cards) + 1, 'sortType': 'noteFld', 'sortBackwards': False, 'addToCur': True}
    fd, tmp = tempfile.mkstemp(suffix='.anki2')
    os.close(fd)
    counts = {'notes': 0, 'cards': 0, 'reviews': 0, 'carried': 0}
    try:
        db = sqlite3.connect(tmp)
        db.executescript(SCHEMA)
        db.execute('INSERT INTO col VALUES (1,?,?,?,11,0,0,0,?,?,?,?,?)', (
            crt, now * 1000, now * 1000, json.dumps(conf), json.dumps({str(MODEL_ID): _model(now)}), json.dumps(decks), json.dumps(DCONF), '{}'))
        card_ids = {}
        for i, c in enumerate(cards):
            nid = 1733900000000 + i
            front = M.esc(M.flat(c['term'])) + ('<br>' + M.esc(M.flat(c['reading'])) if c.get('reading') else '')
            back = M.esc(M.flat(c['meaning'])) + ('<br><small>' + M.esc(M.flat(c['notes'])) + '</small>' if c.get('notes') else '')
            tags = ' '.join(['hacek'] + [M.flat(t).replace(' ', '_') for t in c['tags']])
            db.execute('INSERT INTO notes VALUES (?,?,?,?,?,?,?,?,?,?,?)', (
                nid, guid_for('hacek:' + c['id']), MODEL_ID, now, -1, ' ' + tags + ' ', front + '\x1f' + back, strip_html(front), field_checksum(front), 0, ''))
            counts['notes'] += 1
            for ordinal, direction in enumerate(('recall', 'produce')):
                cid = 1733950000000 + i * 2 + ordinal
                card_ids[(c['id'], direction)] = cid
                st = (project['states'].get(c['id']) or {}).get(direction)
                ctype, queue, due, ivl, reps, lapses, data = 0, 0, i + 1, 0, 0, 0, ''
                if st and st.get('st') and st['st'] != 'new':
                    # Learning cards come back as reviews due today; reviews keep their date and memory state.
                    due_day = M.day_num(st['due']) if st['st'] == 'review' else today_num
                    ctype, queue = 2, 2
                    due = due_day - crt_day
                    ivl = max(1, int(st.get('ivl') or 0) or (M.day_num(st['due']) - M.day_num(st['last'])))
                    reps, lapses = int(st.get('reps') or 0), int(st.get('lapses') or 0)
                    data = json.dumps({'s': round(float(st['s']), 4), 'd': round(float(st['d']), 4), 'dr': project['settings'].get('retention', 0.9)}, separators=(',', ':'))
                    counts['carried'] += 1
                if c.get('suspended'):
                    queue = -1
                db.execute('INSERT INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
                    cid, nid, deck_ids[c['lang']], ordinal, now, -1, ctype, queue, due, ivl, 2500, reps, lapses, 0, 0, 0, 0, data))
                counts['cards'] += 1
        if history:
            seq = 0
            rtype = {'n': 0, 'l': 0, 'r': 1, 'x': 2}
            for e in project['log']:
                if e.get('st') == 'p':
                    continue
                key = (e['c'], 'recall' if e['d'] == 'r' else 'produce')
                if key not in card_ids:
                    continue
                seq += 1
                db.execute('INSERT INTO revlog VALUES (?,?,?,?,?,?,?,?,?)', (
                    day_start_ms(e['t'], seq), card_ids[key], -1, int(e['g']), 0, 0, 2500, 8000, rtype.get(e.get('st'), 1)))
                counts['reviews'] += 1
        db.commit()
        db.close()
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(tmp, 'collection.anki2')
            z.writestr('media', '{}')
    finally:
        os.remove(tmp)
    return counts


class ApkgError(Exception):
    pass


def read_apkg(path):
    """Notes and review history from an Anki package, as (entries, history, info).

    entries: [{term, meaning, reading, notes, tags, lang, line}] for model.finish_import
    history: [{note: index, ord, day, ease, type}] in time order
    """
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        inner = 'collection.anki21' if 'collection.anki21' in names else 'collection.anki2' if 'collection.anki2' in names else None
        if not inner:
            raise ApkgError('No collection inside ' + os.path.basename(path) + '. Is it an Anki package?')
        fd, tmp = tempfile.mkstemp(suffix='.anki2')
        os.close(fd)
        with open(tmp, 'wb') as f:
            f.write(z.read(inner))
        newer = 'collection.anki21b' in names
    db = None
    try:
        db = sqlite3.connect(tmp)
        rows = db.execute('SELECT id, flds, tags FROM notes ORDER BY id').fetchall()
        if newer and len(rows) <= 1 and (not rows or 'update' in rows[0][1].lower()):
            raise ApkgError(os.path.basename(path) + ' was exported in Anki\u2019s newer format. In Anki, export again with "Support older Anki versions" ticked.')
        decks = {}
        try:
            for did, d in json.loads(db.execute('SELECT decks FROM col').fetchone()[0] or '{}').items():
                decks[int(did)] = d.get('name', '')
        except (TypeError, ValueError):
            pass
        if not decks:
            try:
                decks = {did: name.replace('\x1f', '::') for did, name in db.execute('SELECT id, name FROM decks')}
            except sqlite3.Error:
                decks = {}
        note_deck = {}
        for nid, did in db.execute('SELECT nid, did FROM cards ORDER BY ord'):
            note_deck.setdefault(nid, did)
        entries, index = [], {}
        for i, (nid, flds, tags) in enumerate(rows):
            raw = flds.split('\x1f')
            front_raw, back_raw = raw[0], raw[1] if len(raw) > 1 else ''
            # Small print on the back is a note ("m.", "impf."), and a second line on the front
            # under Chinese characters is usually their pinyin.
            notes = []
            small = re.findall(r'<small>(.*?)</small>', back_raw, flags=re.S | re.I)
            if small:
                back_raw = re.sub(r'<small>.*?</small>', '', back_raw, flags=re.S | re.I)
                notes.extend(M.clean_field(x) for x in small)
            reading = ''
            front_parts = re.split(r'<br\s*/?>', front_raw, flags=re.I)
            if len(front_parts) > 1:
                rest = M.clean_field(' '.join(front_parts[1:]))
                if M.looks_like_pinyin(rest):
                    front_raw, reading = front_parts[0], rest
            f = [M.clean_field(front_raw), M.clean_field(back_raw)] + [M.clean_field(x) for x in raw[2:]]
            deck = decks.get(note_deck.get(nid), '')
            tag_list = [t.replace('_', ' ').split('::')[-1] for t in tags.split() if t and t.lower() != 'hacek']
            if deck and deck != 'Default':
                tag_list.append(deck.split('::')[-1])
            # The language can be any part of the deck name: "Czech::Lesson 3" or "Háček::Slovak".
            lang = next((x for x in (M.lang_from_name(part) for part in reversed(deck.split('::'))) if x and x != 'en'), None) if deck else None
            index[nid] = i
            entries.append({'term': f[0], 'meaning': f[1], 'reading': reading,
                            'notes': '; '.join(x for x in notes + f[2:] if x), 'tags': list(dict.fromkeys(tag_list)), 'lang': lang, 'line': i + 1})
        cards = {cid: (nid, ordinal) for cid, nid, ordinal in db.execute('SELECT id, nid, ord FROM cards')}
        history = []
        for rid, cid, ease, rtype in db.execute('SELECT id, cid, ease, type FROM revlog ORDER BY id'):
            if cid not in cards or ease < 1 or ease > 4 or rtype > 3:
                continue
            nid, ordinal = cards[cid]
            if nid not in index:
                continue
            day = datetime.fromtimestamp(rid / 1000, tz=timezone.utc).strftime('%Y-%m-%d')
            history.append({'note': index[nid], 'ord': ordinal, 'day': day, 'ease': int(ease), 'type': int(rtype)})
    finally:
        # Close before deleting: Windows will not delete a file that is still open.
        if db is not None:
            db.close()
        os.remove(tmp)
    return entries, history, {'notes': len(entries), 'reviews': len(history)}
