"""Whole-deck jobs for the companion: folders of exports, Anki packages, merging decks from two devices.

The schedule is always rebuilt from the answer log with the same FSRS function
the browser uses, so a merged or imported deck is scheduled exactly as if every
answer had been given in one place.
"""
import os
import zipfile
from pathlib import Path

from . import model as M
from .anki import ApkgError, read_apkg

READABLE = ('.txt', '.csv', '.tsv', '.tab', '.md', '.xml', '.xlsx', '.ods', '.apkg', '.colpkg', '.json')


def replay(project):
    """Recompute every card's memory state from the log, in date order."""
    order = sorted(range(len(project['log'])), key=lambda i: (project['log'][i]['t'], i))
    states = {}
    for i in order:
        e = project['log'][i]
        if e.get('st') == 'p':
            continue
        direction = 'recall' if e['d'] == 'r' else 'produce'
        prev = (states.get(e['c']) or {}).get(direction)
        nxt = M.review_state(M.to_days(prev), int(e['g']), M.day_num(e['t']), project['settings'].get('retention', 0.9))
        states.setdefault(e['c'], {})[direction] = M.to_iso(nxt)
    project['states'] = states
    project['log'] = [project['log'][i] for i in order]
    return project


def files_in(paths):
    """Every readable file under the given files and folders, in a stable order."""
    out = []
    for p in paths:
        p = Path(p)
        if p.is_dir():
            # Saved decks in a folder are left alone; name one to merge it.
            out.extend(sorted(x for x in p.rglob('*') if x.is_file() and x.suffix.lower() in READABLE and not x.name.startswith('.')
                              and not x.name.lower().endswith('.hacek.json')))
        elif p.is_file():
            out.append(p)
        else:
            raise FileNotFoundError(str(p))
    return out


def read_xlsx(path):
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n).decode('utf-8') for n in z.namelist()
                 if n in ('xl/workbook.xml', 'xl/sharedStrings.xml', 'xl/_rels/workbook.xml.rels') or (n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))}
    if 'xl/workbook.xml' not in parts:
        raise ValueError(os.path.basename(path) + ' is not an Excel workbook.')
    return M.xlsx_sheets(parts)


def read_ods(path):
    with zipfile.ZipFile(path) as z:
        if 'content.xml' not in z.namelist():
            raise ValueError(os.path.basename(path) + ' is not an OpenDocument spreadsheet.')
        return M.ods_sheets(z.read('content.xml').decode('utf-8'))


def import_apkg(project, path, today, lang=None):
    """Words from an Anki package, with Anki's review history turned into Háček answers."""
    entries, history, info = read_apkg(path)
    name = os.path.basename(path)
    read = {'name': name, 'format': 'apkg', 'label': 'Anki package (.apkg)', 'entries': entries, 'problems': [], 'columns': [],
            'swapped': False, 'notes': [], 'changes': {}}
    for i, e in enumerate(entries):
        if not e['term'] or not e['meaning']:
            read['problems'].append({'line': i + 1, 'reason': 'Note without a front or back field', 'text': (e['term'] or '') + ' | ' + (e['meaning'] or '')})
    read['entries'] = [e for e in entries if e['term'] and e['meaning']]
    before = {c['id'] for c in project['cards']}
    res = M.finish_import(project, read, {'today': today, 'lang': lang})
    by_line = {}
    for c in project['cards']:
        if c.get('source') == name:
            by_line.setdefault(c['line'], c['id'])
    known = {(e['t'], e['c'], e['d'], e['g']) for e in project['log']}
    added = 0
    seen_first = set()
    for h in history:
        cid = by_line.get(h['note'] + 1)
        if not cid:
            continue
        d = 'r' if h['ord'] == 0 else 'p'
        key = (cid, d)
        st = 'n' if key not in seen_first and h['type'] == 0 else {0: 'l', 1: 'r', 2: 'x', 3: 'r'}[h['type']]
        seen_first.add(key)
        entry = {'t': h['day'], 'c': cid, 'd': d, 'g': h['ease'], 'v': 'anki', 'st': st}
        if (entry['t'], cid, d, entry['g']) in known and cid not in before:
            continue
        project['log'].append(entry)
        added += 1
    replay(project)
    res['report']['answers'] = added
    res['report']['notes'] = (res['report'].get('notes') or []) + ([str(added) + ' answers from Anki’s review log were kept, and the schedule was rebuilt from them.'] if added else [])
    return res


def _n(n, one, many=None):
    return f'{n} {one if n == 1 else (many or one + "s")}'


# What was decided while reading a file, in the same words the browser app uses.
CHANGE_TEXT = {
    'swapped': lambda n: 'The second column held the words, so it was used as the word column',
    'swappedRows': lambda n: _n(n, 'line') + ' written meaning first, turned round',
    'langSplit': lambda n: _n(n, 'word') + ' filed under another language because of their letters',
    'grammar': lambda n: _n(n, 'grammar note') + ' (gender, aspect) moved out of the word into its notes',
    'pinyin': lambda n: _n(n, 'pinyin reading') + ' changed from tone numbers to tone marks',
    'trad': lambda n: _n(n, 'traditional form') + ' kept in the notes',
    'html': lambda n: _n(n, 'row') + ' with formatting, line breaks or sound tags cleaned',
    'numbering': lambda n: _n(n, 'numbered or bulleted line') + ' tidied',
    'duplicates': lambda n: _n(n, 'repeated row') + ' in the file counted once',
    'readingSplit': lambda n: _n(n, 'pinyin line') + ' split off from the meaning',
    'notesSplit': lambda n: _n(n, 'extra line') + ' on the back kept as notes, not as meanings',
    'mojibake': lambda n: 'Accents garbled by the wrong text encoding were repaired',
    'joinedCells': lambda n: _n(n, 'row') + ' had a comma inside the meaning without quotes; the meaning was kept whole',
}


def decided(report):
    out = []
    if report.get('encoding') and report['encoding'] not in ('UTF-8', 'Excel workbook', 'OpenDocument spreadsheet'):
        out.append('read as ' + report['encoding'])
    for k, n in (report.get('changes') or {}).items():
        if k in CHANGE_TEXT:
            ex = (report.get('examples') or {}).get(k)
            out.append(CHANGE_TEXT[k](n) + (' (' + '; '.join(ex[:2]) + ')' if ex else ''))
    out.extend(report.get('notes') or [])
    for p in (report.get('problems') or [])[:5]:
        out.append(f'line {p["line"]} not read: {p["reason"]}')
    return out


def import_paths(project, paths, today, lang=None, log=print):
    """Bring a list of files and folders into a deck. Returns the import reports."""
    reports = []
    for path in files_in(paths):
        suffix = path.suffix.lower()
        try:
            if suffix in ('.apkg', '.colpkg'):
                res = import_apkg(project, str(path), today, lang)
            elif suffix == '.xlsx':
                res = M.import_sheets(project, path.name, read_xlsx(path), {'today': today, 'lang': lang})
                res['report']['encoding'] = 'Excel workbook'
            elif suffix == '.ods':
                res = M.import_sheets(project, path.name, read_ods(path), {'today': today, 'lang': lang, 'format': 'ods'})
                res['report']['encoding'] = 'OpenDocument spreadsheet'
            else:
                dec = M.decode_bytes(path.read_bytes())
                if suffix == '.json' and '"hacek-project"' in dec['text'][:4000]:
                    other = M.parse_project(dec['text'])
                    stats = merge(project, other)
                    log(f'  {path.name}: merged a saved deck ({stats["cards"]} new words, {stats["answers"]} new answers)')
                    continue
                res = M.import_text(project, path.name, dec['text'], {'today': today, 'encoding': dec['encoding'], 'lang': lang})
            r = res['report']
            reports.append(r)
            log(f'  {path.name}: {r["label"]}, {M.lang_name(r["lang"])}, {r["read"]} read, {r["added"]} new'
                + (f', {len(r["problems"])} not read' if r['problems'] else ''))
            for line in decided(r):
                log('    - ' + line)
        except (ApkgError, ValueError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
            log(f'  {path.name}: skipped ({exc})')
    return reports


def merge(base, other):
    """Add another deck's words and answers to base (for example your phone's and your laptop's)."""
    keys = {M.card_key(c): c for c in base['cards']}
    ids = {c['id'] for c in base['cards']}
    remap = {}
    new_cards = 0
    for c in other['cards']:
        k = M.card_key(c)
        if k in keys:
            have = keys[k]
            remap[c['id']] = have['id']
            for t in c['tags']:
                if t not in have['tags']:
                    have['tags'].append(t)
        else:
            card = dict(c)
            if card['id'] in ids:
                card['id'] = M.new_id(card, ids)
            ids.add(card['id'])
            remap[c['id']] = card['id']
            base['cards'].append(card)
            keys[k] = card
            new_cards += 1
    # The same answer can honestly happen twice in a day (a word you are still learning), so answers
    # are matched by count: only as many as this deck does not already have are added.
    from collections import Counter
    have = Counter((e['t'], e['c'], e['d'], e['g'], e.get('a', ''), e.get('v')) for e in base['log'])
    new_answers = 0
    for e in other['log']:
        e2 = dict(e)
        e2['c'] = remap.get(e['c'], e['c'])
        key = (e2['t'], e2['c'], e2['d'], e2['g'], e2.get('a', ''), e2.get('v'))
        if have[key] > 0:
            have[key] -= 1
            continue
        base['log'].append(e2)
        new_answers += 1
    names = {s['name'] for s in base['sources']}
    base['sources'].extend(s for s in other['sources'] if s['name'] not in names)
    if other.get('asAt') and (not base.get('asAt') or other['asAt'] > base['asAt']):
        base['asAt'] = other['asAt']
    replay(base)
    return {'cards': new_cards, 'answers': new_answers}


def coverage(project, text, lang):
    """Which words in a text you are about to read are not in your deck yet (see model.words_in_text)."""
    res = M.words_in_text(project, text, lang)
    return {'known': [(x['word'], x['n']) for x in res['known']], 'unknown': [(x['word'], x['n']) for x in res['unknown']],
            'tokens': res['tokens'], 'details': res}


def kindle_words(db_path, lang=None, project=None):
    """Words you looked up on a Kindle (Vocabulary Builder's vocab.db), ready to give meanings and bring in.

    Kindle keeps the dictionary form (stem), the sentence you met it in and the book, but not a meaning
    you can drill, so the result is a list to fill in. Words already in the deck are left out.
    """
    import sqlite3
    try:
        db = sqlite3.connect('file:' + str(db_path) + '?mode=ro', uri=True)
        rows = db.execute(
            'SELECT w.stem, w.word, w.lang, l.usage, b.title, w.category FROM WORDS w '
            'LEFT JOIN LOOKUPS l ON l.word_key = w.id LEFT JOIN BOOK_INFO b ON b.id = l.book_key '
            'ORDER BY w.timestamp, l.timestamp').fetchall()
        db.close()
    except sqlite3.Error as exc:
        raise ValueError(f'{os.path.basename(str(db_path))} is not a Kindle vocab.db ({exc}).') from None
    have = set()
    if project:
        for c in project['cards']:
            for t in M.term_alts(c['term']):
                have.add((c['lang'], M.lower(t)))
    out = {}
    for stem, word, wlang, usage, title, category in rows:
        code = (wlang or '').split('-')[0].lower()
        if lang and code != lang:
            continue
        term = M.squash(stem or word or '')
        if not term or (code, M.lower(term)) in have:
            continue
        key = (code, M.lower(term))
        e = out.get(key)
        if not e:
            e = out[key] = {'word': term, 'lang': code, 'n': 0, 'usage': M.squash(usage or ''), 'book': M.squash(title or ''), 'mastered': category == 100}
        e['n'] += 1
    return sorted(out.values(), key=lambda e: (-e['n'], e['word']))
