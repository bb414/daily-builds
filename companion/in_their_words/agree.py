"""Agreement across two or more coders.

Each coder is a coding table (the columns the app's coding import reads) or a
saved project (its own coding), including a coding pack's project coded by a
colleague. Quotes are found in the reference project's
transcripts with the model's quote finder and code names are matched to its
codebook, exactly as the app does for a second coder. The units are the
participant sentences of the transcripts every coder coded.

Two measures are reported:
- Cohen's kappa for every pair of coders, code by code and pooled across
  codes, as the app's agreement view computes it for two coders (bands after
  Landis and Koch 1977);
- Krippendorff's alpha for nominal data across all coders at once, with
  each sentence and code a unit valued present or absent (Krippendorff
  2004, Content Analysis, chapter 11): alpha = 1 - (n - 1) * Do / De, where
  Do sums the off-diagonal cells of the coincidence matrix and De sums
  n_c * n_k over pairs of different values.
"""

import itertools
import os

from . import model as M
from .files import open_project, read_text_file

STATUSES = ('exact', 'near', 'paraphrase', 'missing')


def coder_from_table(p, name, text):
    """A coder from a coding table: quotes located, codes mapped by name."""
    parsed = M.parse_coding_file(text)
    code_map, segments, counts, unmapped = {}, [], dict.fromkeys(STATUSES, 0), []
    for it in parsed['items']:
        loc = M.locate_quote(p, it['quote'], M.resolve_ref(p, it['ref']))
        counts[loc['status']] += 1
        if it['code'] not in code_map:
            code_map[it['code']] = M.map_code_name(p, it['code'], it['theme'])['code']
            if code_map[it['code']] is None:
                unmapped.append(it['code'])
        code = code_map[it['code']]
        if code and loc['status'] != 'missing' and loc['tid'] is not None:
            segments.append({'tid': loc['tid'], 'from': loc['from'], 'to': loc['to'], 'code': code})
    return {'name': name, 'segments': segments, 'found': counts, 'unmapped': unmapped,
            'warnings': [w['reason'] for w in parsed['warnings']]}


def _match_transcript(p, t2):
    for t in p['transcripts']:
        if M.norm_key(t['file']) == M.norm_key(t2['file']):
            return t
    for t in p['transcripts']:
        if t['pid'] == t2.get('pid'):
            return t
    return None


def _pack_transcripts(p, q):
    """A coding pack's transcripts lined up with the study's by participant
    number, as the app's importSecondProject does; the others left out with
    a reason."""
    by_pid, tmap, warnings = {}, {}, []
    for t in p['transcripts']:
        by_pid[t['pid']] = t
    for t2 in q['transcripts']:
        t = by_pid.get(t2['pid'])
        if not t:
            warnings.append('No transcript %s in your study, so their coding of it is left out' % t2['pid'])
        elif len(t['sentences']) != len(t2['sentences']):
            warnings.append('%s has %d sentences in their copy and %d in yours, so their coding of it is left out'
                            % (t2['pid'], len(t2['sentences']), len(t['sentences'])))
        else:
            tmap[t2['id']] = (t, True)
    return tmap, warnings


def coder_from_project(p, name, q):
    """A coder from another saved project of the same study (its own coding).

    A coding pack's project (made with the pack command or the app) lines up
    by participant number and sentence, as the app's second coder import
    does. Otherwise transcripts are matched by file name (or participant
    number); where the sentences are the same, coding carries across sentence
    for sentence, otherwise each excerpt is found again with the quote finder."""
    code_map, segments, counts, unmapped, warnings = {}, [], dict.fromkeys(STATUSES, 0), [], []
    pack = bool(q.get('pack'))
    if pack:
        tmap, warnings = _pack_transcripts(p, q)
    else:
        tmap = {}
        for t2 in q['transcripts']:
            t = _match_transcript(p, t2)
            same = t is not None and [s['text'] for s in t['sentences']] == [s['text'] for s in t2['sentences']]
            tmap[t2['id']] = (t, same)
    for s in q['segments']:
        c = M.code_by_id(q, s['code'])
        if not c or (pack and s['tid'] not in tmap):
            continue
        if s['code'] not in code_map:
            th = M.theme_by_id(q, c.get('theme'))
            code_map[s['code']] = M.map_code_name(p, c['name'], th['name'] if th else '')['code']
            if code_map[s['code']] is None:
                unmapped.append(c['name'])
        code = code_map[s['code']]
        t, same = tmap.get(s['tid'], (None, False))
        if t is not None and same:
            counts['exact'] += 1
            seg = {'tid': t['id'], 'from': s['from'], 'to': s['to'], 'code': code}
        else:
            loc = M.locate_quote(p, M.segment_text(q, s, False), t['id'] if t else None)
            counts[loc['status']] += 1
            if loc['status'] == 'missing' or loc['tid'] is None:
                continue
            seg = {'tid': loc['tid'], 'from': loc['from'], 'to': loc['to'], 'code': code}
        if code:
            segments.append(seg)
    return {'name': name, 'segments': segments, 'found': counts, 'unmapped': unmapped, 'warnings': warnings}


def own_coder(p, name):
    """The reference project's own coding as a coder."""
    segs = [{'tid': s['tid'], 'from': s['from'], 'to': s['to'], 'code': s['code']} for s in p['segments']]
    return {'name': name, 'segments': segs, 'found': {'exact': len(segs), 'near': 0, 'paraphrase': 0, 'missing': 0},
            'unmapped': [], 'warnings': []}


def load_coder(p, path, project_path=None):
    """A coder from a file: a saved project (.json) or a coding table."""
    name = os.path.basename(path)
    for suffix in ('.itw.json', '.json', '.csv', '.tsv', '.txt'):
        if name.lower().endswith(suffix):
            name = name[:-len(suffix)]
            break
    if path.lower().endswith('.json'):
        if project_path and os.path.abspath(path) == os.path.abspath(project_path):
            return own_coder(p, name)
        return coder_from_project(p, name, open_project(path))
    return coder_from_table(p, name, read_text_file(path))


def _present(coder, tids):
    out = set()
    for s in coder['segments']:
        if s['tid'] in tids:
            for k in range(s['from'], s['to'] + 1):
                out.add((s['tid'], k, s['code']))
    return out


def alpha_nominal(units):
    """Krippendorff's alpha for nominal data.

    units: one list of values per unit (None where a coder gave none). Units
    with fewer than two values are not pairable and are left out. Returns
    None when every value is the same (no expected disagreement).
    """
    o = {}
    for vals in units:
        vs = [v for v in vals if v is not None]
        m = len(vs)
        if m < 2:
            continue
        for a, b in itertools.permutations(range(m), 2):
            key = (vs[a], vs[b])
            o[key] = o.get(key, 0) + 1 / (m - 1)
    n_c = {}
    for (c, _), v in o.items():
        n_c[c] = n_c.get(c, 0) + v
    n = M.fsum(n_c.values())
    d_o = M.fsum(v for (c, k), v in o.items() if c != k)
    d_e = M.fsum(n_c[c] * n_c[k] for c in n_c for k in n_c if c != k)
    if n <= 1 or d_e == 0:
        return None
    return 1 - (n - 1) * d_o / d_e


def agreement_many(p, coders):
    """Pairwise kappa and Krippendorff's alpha across all coders."""
    coded = [set(s['tid'] for s in c['segments']) for c in coders]
    tids = [t['id'] for t in p['transcripts'] if all(t['id'] in c for c in coded)]
    tidset = set(tids)
    units = []
    for tid in tids:
        t = M.transcript_by_id(p, tid)
        units += [(tid, i) for i in range(len(t['sentences'])) if M.is_participant_sentence(t, i)]
    present = [_present(c, tidset) for c in coders]
    used_any = set(x[2] for pr in present for x in pr)
    codes = [c['id'] for c in p['codebook']['codes'] if c['id'] in used_any]

    pairs = []
    for i, j in itertools.combinations(range(len(coders)), 2):
        used = set(x[2] for x in present[i] | present[j])
        per, total = {}, [0, 0, 0, 0]
        for c in codes:
            if c not in used:
                continue
            n = [0, 0, 0, 0]
            for (tid, k) in units:
                a, b = (tid, k, c) in present[i], (tid, k, c) in present[j]
                n[0 if a and b else 1 if a else 2 if b else 3] += 1
            k = M.kappa_from(*n)
            per[c] = {'kappa': k['kappa'], 'agreement': k['po'], 'label': M.kappa_label(k['kappa']), 'both': n[0],
                      'onlyFirst': n[1], 'onlySecond': n[2], 'neither': n[3]}
            total = [x + y for x, y in zip(total, n)]
        pooled = M.kappa_from(*total)
        pairs.append({'a': i, 'b': j, 'codes': per, 'pooled': pooled['kappa'], 'pooledAgreement': pooled['po'],
                      'pooledLabel': M.kappa_label(pooled['kappa'])})

    alphas, stacked = {}, []
    for c in codes:
        vals = [[1 if (tid, k, c) in pr else 0 for pr in present] for (tid, k) in units]
        stacked += vals
        a = alpha_nominal(vals)
        alphas[c] = None if a is None else M.js_round(a, 4)
    pa = alpha_nominal(stacked)
    return {'coders': [c['name'] for c in coders], 'transcripts': tids, 'units': len(units), 'codes': codes,
            'pairs': pairs, 'alpha': alphas, 'pooledAlpha': None if pa is None else M.js_round(pa, 4),
            'coded': {c: sum(1 for pr in present if any(x[2] == c for x in pr)) for c in codes}}


def _fmt(v):
    return '-' if v is None else M.to_fixed(v, 2)


def letters(n):
    return [chr(ord('A') + i) if i < 26 else 'C' + str(i + 1) for i in range(n)]


def agreement_rows(p, res):
    """Rows for the CSV and the printed table."""
    tags = letters(len(res['coders']))
    head = ['Code', 'Theme'] + ['Kappa %s v %s' % (tags[x['a']], tags[x['b']]) for x in res['pairs']] + [
        'Krippendorff alpha', 'Coders using it']
    rows = [head]
    for cid in res['codes']:
        c = M.code_by_id(p, cid)
        th = M.theme_by_id(p, c.get('theme'))
        rows.append([c['name'], th['name'] if th else ''] + [
            _fmt(x['codes'][cid]['kappa']) if cid in x['codes'] else '' for x in res['pairs']] + [
            _fmt(res['alpha'][cid]), res['coded'][cid]])
    rows.append(['All codes (pooled)', ''] + [_fmt(x['pooled']) for x in res['pairs']] + [_fmt(res['pooledAlpha']), ''])
    return rows


def agreement_csv(p, res):
    return M.to_csv(agreement_rows(p, res))


def format_table(rows, widths=None):
    """A plain text table, first column wrapped at 34 characters."""
    out = []
    widths = widths or [min(34, max(len(str(r[0])) for r in rows))] + [
        max(len(str(r[i])) for r in rows) for i in range(1, len(rows[0]))]
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            s = str(v)
            if len(s) > widths[i]:
                s = s[:widths[i] - 3] + '...'
            cells.append(s.ljust(widths[i]) if i < 2 else s.rjust(widths[i]))
        out.append('  '.join(cells).rstrip())
    return '\n'.join(out)
