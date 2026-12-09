"""The parity summary: the same canonical JSON as tests/dump_model.js.

`python -m in_their_words dump FOLDER` and `node tests/dump_model.js FOLDER`
must print JSON that is equal after parsing; tests/test_parity.py checks it.
"""

import json
import re

from . import model as M
from .files import read_folder_exact
from .jsutil import plain, u16


def summary(p):
    pid_of = {t['id']: t['pid'] for t in p['transcripts']}
    out = {}
    out['transcripts'] = [{
        'pid': t['pid'], 'file': t['file'], 'name': t['name'], 'format': t['format'], 'reader': t['reader'],
        'speakers': [{'label': s['label'], 'aliases': s['aliases'], 'role': s['role'], 'words': s['words'],
                      'turns': s['turns']} for s in t['speakers']],
        'turns': [{'speaker': u['speaker'], 'start': u['start'], 'text': u['text'], 's0': u['s0'], 'n': u['n']}
                  for u in t['turns']],
        'sentences': [s['text'] for s in t['sentences']],
        'skipped': [s['text'] for s in t['skipped']], 'warnings': [w['reason'] for w in t['warnings']],
        'decisions': t['decisions'], 'noise': t['noise'], 'lastTime': t['lastTime'], 'words': t['words'],
        'attrs': t['attrs']} for t in p['transcripts']]
    out['redactions'] = [{'text': r['text'], 'kind': r['kind'], 'replacement': r['replacement'], 'on': r['on'],
                          'count': r['count']} for r in p['redactions']]
    out['codebook'] = p['codebook']
    out['segments'] = [{'pid': pid_of.get(s['tid']), 'from': s['from'], 'to': s['to'], 'code': s['code'],
                        'origin': s['origin'], 'memo': s['memo']} for s in p['segments']]
    cs = M.code_stats(p)
    out['codeStats'] = {k: {'segments': v['segments'], 'caseCount': v['caseCount'], 'sentences': v['sentences'],
                            'words': v['words']} for k, v in cs.items()}
    ts = M.theme_stats(p)
    out['themeStats'] = {k: {'segments': v['segments'], 'caseCount': v['caseCount'], 'codes': v['codes']}
                         for k, v in ts.items()}
    m = M.matrix(p, 'theme')
    cells = {}
    for k in sorted(m['cells'], key=u16):
        tid, col = k.split('|')[:2]
        cells[str(pid_of.get(tid)) + '|' + col] = len(m['cells'][k])
    out['matrix'] = {'rows': [pid_of.get(r) for r in m['rows']], 'cells': cells}
    out['cooccurrence'] = M.cooccurrence(p)
    out['groups'] = [M.group_compare(p, a) for a in p['attributes']['names']]
    sat = M.saturation(p)
    sat['order'] = [pid_of.get(t) for t in sat['order']]
    sat['per'] = [{'pid': pid_of.get(x['tid']), 'codes': x['codes'], 'fresh': x['fresh'], 'cumulative': x['cumulative']}
                  for x in sat['per']]
    out['saturation'] = sat
    checks = []
    for t in p['transcripts']:
        c = M.interview_checks(p, t)
        checks.append({'pid': t['pid'], 'interviewerWords': c['interviewerWords'],
                       'participantWords': c['participantWords'], 'interviewerShare': c['interviewerShare'],
                       'questions': c['questions'], 'closed': c['closed'], 'closedShare': c['closedShare'],
                       'leading': [x['s'] for x in c['leading']], 'doubles': [x['s'] for x in c['doubles']],
                       'longTurns': c['longTurns'], 'minutes': c['minutes'], 'flags': c['flags']})
    out['checks'] = checks
    out['suggestions'] = [{'pid': pid_of.get(s['tid']), 's': s['s'], 'code': s['code'], 'terms': s['terms']}
                          for s in M.suggestions(p)]
    if p.get('second'):
        sec = p['second']
        out['second'] = {
            'name': sec['name'], 'codeMap': sec['codeMap'],
            'items': [{'line': it['line'], 'ref': it['ref'], 'refPid': pid_of.get(it['refTid']) if it['refTid'] else None,
                       'theirCode': it['theirCode'], 'status': it['status'], 'score': it['score'],
                       'pid': pid_of.get(it['tid']) if it['tid'] else None, 'from': it['from'], 'to': it['to'],
                       'elsewhere': it['elsewhere']} for it in sec['items']],
            'quoteCheck': M.quote_check(p),
            'codeNames': sec['codeNames'],
            'before': {'pooled': sec['before']['pooled'], 'pooledLabel': sec['before']['pooledLabel'],
                       'units': sec['before']['units'], 'disagreements': len(sec['before']['disagreements'])}}
        ag = M.agreement(p)
        out['agreement'] = {
            'transcripts': [pid_of.get(t) for t in ag['transcripts']], 'units': ag['units'], 'codes': ag['codes'],
            'pooled': ag['pooled'], 'pooledAgreement': ag['pooledAgreement'], 'meanKappa': ag['meanKappa'],
            'disagreements': [{'pid': pid_of.get(d['tid']), 'from': d['from'], 'to': d['to'], 'code': d['code'],
                               'kind': d['kind']} for d in ag['disagreements']],
            'open': ag['open'], 'excerpts': ag['excerpts']}
    out['findings'] = [{'id': th['id'], 'cases': th['cases'], 'segments': th['segments'], 'prevalence': th['prevalence'],
                        'codes': th['codes'],
                        'quotes': [{'text': q['text'], 'who': q['who'], 'time': q['time'], 'code': q['code']}
                                   for q in th['quotes']]} for th in M.findings(p)]
    out['guide'] = p['guide']
    cov = M.guide_coverage(p)
    out['guideCoverage'] = {
        'questions': [{'id': q['id'], 'asked': q['asked'], 'of': q['of'], 'missing': [pid_of.get(t) for t in q['missing']]}
                      for q in cov['questions']],
        'cases': [{'pid': pid_of.get(c['tid']), 'asked': c['asked'], 'missing': c['missing'], 'outOfOrder': c['outOfOrder'],
                   'matches': c['matches']} for c in cov['cases']]}
    out['questionCodes'] = M.question_codes(p)
    out['answers'] = [[{'pid': pid_of.get(a['tid']), 'asked': a['asked'], 'question': a['question'], 'answer': a['answer'],
                        'codes': a['codes']} for a in M.answers_to(p, q['id'], True)] for q in (p.get('guide') or [])]
    out['search'] = []
    for q in ('budget funding', '"business case"', 'measur*', 'data', 'trust OR "the board"'):
        r = M.search(p, q, {})
        out['search'].append({'q': q, 'terms': r['terms'], 'cases': r['cases'],
                              'hits': [{'pid': pid_of.get(h['tid']), 's': h['s'], 'spans': h['spans'], 'terms': h['terms'],
                                        'codes': h['codes'], 'kwic': M.kwic(p, h, True, 40)['parts']} for h in r['hits']]})
    out['map'] = M.thematic_map(p, {'data': True})
    out['methods'] = M.methods_paragraph(p)
    files = {'segments.csv': M.segments_csv(p), 'codebook.csv': M.codebook_csv(p), 'matrix.csv': M.matrix_csv(p),
             'agreement.csv': M.agreement_csv(p), 'guide.csv': M.guide_csv(p),
             'search.csv': M.search_csv(p, 'budget funding', {'interviewer': True}), 'quote-check.csv': M.quote_check_csv(p),
             'findings.md': M.findings_markdown(p)}
    for t in p['transcripts']:
        files[t['pid'] + '.txt'] = M.transcript_text(p, t, True)
    files['map.svg'] = M.thematic_map(p)
    out['files'] = files
    out['progress'] = M.progress(p)
    # A coding pack, and a colleague's coding of it coming back as the second coder.
    a = M.anonymised_copy(p)
    out['pack'] = {'name': a['name'], 'transcripts': [{'pid': t['pid'], 'file': t['file'],
                                                        'speakers': [s['label'] for s in t['speakers']],
                                                        'turns': [u['text'] for u in t['turns']]} for t in a['transcripts']],
                   'codebook': M.codebook_csv(a)}
    even = [t for i, t in enumerate(a['transcripts']) if i % 2 == 1]
    for i, s in enumerate(p['segments']):
        pid = pid_of.get(s['tid'])
        t = next((x for x in even if x['pid'] == pid), None)
        if t and i % 3:
            a['segments'].append({'tid': t['id'], 'from': s['from'], 'to': s['to'], 'code': s['code'], 'memo': '',
                                  'star': False, 'origin': 'me'})
    M.import_second_project(p, json.dumps(plain(a)), 'Colleague')
    ag = M.agreement(p)
    out['colleague'] = {'items': [{'pid': pid_of.get(it['tid']), 'from': it['from'], 'to': it['to'],
                                   'theirCode': it['theirCode'], 'quote': it['quote']} for it in p['second']['items']],
                        'warnings': p['second']['warnings'], 'pooled': ag['pooled'],
                        'transcripts': [pid_of.get(t) for t in ag['transcripts']]}
    return out


_RE_LONE_SURROGATE = re.compile('[\ud800-\udfff]')


def to_js_json(obj):
    """JSON.stringify(obj, null, 1): lone surrogates escaped, everything else as is."""
    s = json.dumps(plain(obj), indent=1, ensure_ascii=False)
    return _RE_LONE_SURROGATE.sub(lambda m: '\\u%04x' % ord(m.group(0)), s)


def dump_folder(folder, second=None):
    p = M.build_from_files(read_folder_exact(folder, second), 'Study')
    return to_js_json(summary(p)) + '\n'
