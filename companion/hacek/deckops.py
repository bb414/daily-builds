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

READABLE = ('.txt', '.csv', '.tsv', '.tab', '.md', '.xlsx', '.apkg', '.colpkg', '.json')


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
            out.extend(sorted(x for x in p.rglob('*') if x.is_file() and x.suffix.lower() in READABLE and not x.name.startswith('.')))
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
    """Which words in a text you are about to read are not in your deck yet.

    Czech and Slovak words change their endings, so a word counts as known when
    it shares its first letters with a word in your deck (a rough match, shown as such).
    Mandarin text is split by the longest words your deck knows; the rest is listed
    character by character.
    """
    import re
    from collections import Counter
    known = [c for c in project['cards'] if c['lang'] == lang]
    if lang == 'zh':
        words = {t for c in known for t in M.term_alts(c['term']) if re.search('[㐀-鿿]', t)}
        longest = max((len(w) for w in words), default=1)
        found, unknown = Counter(), Counter()
        for run in re.findall('[㐀-鿿]+', text):
            i = 0
            while i < len(run):
                for n in range(min(longest, len(run) - i), 0, -1):
                    if run[i:i + n] in words:
                        found[run[i:i + n]] += 1
                        i += n
                        break
                else:
                    unknown[run[i]] += 1
                    i += 1
        return {'known': found.most_common(), 'unknown': unknown.most_common(), 'tokens': sum(found.values()) + sum(unknown.values())}
    stems = set()
    for c in known:
        for t in M.term_alts(c['term']):
            for w in re.findall(r'\w+', t.lower()):
                stems.add(M.strip_marks(w)[:5] if len(w) > 5 else M.strip_marks(w))
    counts = Counter(w.lower() for w in re.findall(r'[^\W\d_]+', text) if len(w) > 1)
    known_hits, unknown = Counter(), Counter()

    def is_known(key):
        # "vlakem" is "vlak" with an ending; "nádraží" matches on its first five letters.
        if key in stems:
            return True
        return any(key[:k] in stems for k in range(min(5, len(key)), 2, -1) if len(key) - k <= 4)
    for w, n in counts.items():
        key = M.strip_marks(w)
        if is_known(key):
            known_hits[w] += n
        else:
            unknown[w] += n
    return {'known': known_hits.most_common(), 'unknown': unknown.most_common(), 'tokens': sum(counts.values())}
