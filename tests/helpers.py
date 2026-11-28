"""Shared helpers for the tests: paths, sample files, the JavaScript bridge, the Python side of every bridge job and a readable diff."""

import json
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'data')
COMPANION = os.path.join(ROOT, 'companion')
BRIDGE = os.path.join(ROOT, 'tests', 'js_bridge.js')
NODE = shutil.which('node')

if COMPANION not in sys.path:
    sys.path.insert(0, COMPANION)

import proofofvalue.model as m  # noqa: E402  (needs the path above)


def sample_text(name):
    """A sample file's text, exactly as the browser would read it (byte order mark and all)."""
    with open(os.path.join(DATA, name), encoding='utf-8', newline='') as fh:
        return fh.read()


def run_bridge(jobs):
    """Run the browser model on a list of jobs and return its answers."""
    proc = subprocess.run([NODE, BRIDGE], input=json.dumps({'jobs': jobs}), capture_output=True, encoding='utf-8')
    if proc.returncode != 0:
        raise AssertionError('The JavaScript bridge failed:\n' + proc.stderr)
    return json.loads(proc.stdout)['results']


def plain(value):
    """Python data as the JSON it would become, so it compares like for like with the bridge's answers."""
    return json.loads(json.dumps(value))


def run_python(job):
    """The Python side of one bridge job."""
    op = job['op']
    if op == 'readIdeas':
        return plain(m.read_ideas(job['text'], job.get('name'), job.get('override')))
    if op == 'build':
        p = m.read_project(job['project'])['project'] if job.get('project') else m.new_project()
        reads = []
        for f in job.get('files') or []:
            r = m.read_ideas(f['text'], f.get('name'), f.get('override'))
            reads.append({'read': r, 'add': m.add_ideas(p, r, job.get('date') or '2026-11-28')})
        merges = [m.merge_ideas(p, a, b) for a, b in job.get('merges') or []]
        for e in job.get('edits') or []:
            idea = m.find_idea(p, e['id'])
            if not idea:
                continue
            for k, v in (e.get('fields') or {}).items():
                idea[k] = v
            for k, v in (e.get('set') or {}).items():
                idea['set'][k] = v
        for k, v in (job.get('settings') or {}).items():
            p['settings'][k] = v
        for k, v in (job.get('round') or {}).items():
            p['round'][k] = v
        agreed = []
        for ag in job.get('agree') or []:
            agreed.append(m.agree_pilot(p, m.analyse(p), ag['id'], ag['date']))
        if job.get('snapshot'):
            m.take_snapshot(p, m.analyse(p), m.from_iso(job['snapshot']))
        for ev in job.get('evidence') or []:
            pl = m.find_pilot(p, ev['id'])
            if pl:
                pl['evidence'] = ev['evidence']
        decided = [m.decide(p, d['id'], d['verdict'], d['date'], d['by'], d['note']) for d in job.get('decide') or []]
        later = [m.add_ideas(p, m.read_ideas(f['text'], f.get('name'), None), '2026-11-27') for f in job.get('later') or []]
        a = m.analyse(p)
        changes = m.changes_since(p, a)
        stamp = m.from_iso(job.get('stamp') or '2026-11-28')
        charters = a['drafts'] + p['pilots']
        return plain({
            'reads': reads, 'merges': merges, 'agreed': agreed, 'decided': decided, 'later': later, 'changes': changes, 'changesText': m.changes_text(changes),
            'analysis': {'scored': a['scored'], 'portfolio': a['portfolio'], 'drafts': a['drafts'], 'verdicts': a['verdicts'], 'duplicates': a['duplicates'],
                         'missing': a['missing']},
            'files': {'register': m.register_csv(p), 'scored': m.scored_csv(a), 'portfolio': m.portfolio_csv(a), 'decisions': m.decisions_csv(p),
                      'charters': m.charters_markdown(charters, p['settings']['org']), 'ics': m.ics_file(charters, stamp), 'project': m.project_json(p, stamp)},
            'due': m.reviews_due(p, stamp, 60),
            'whatMore': m.what_more(p, a['scored']),
            'checks': [m.charter_checks(c, stamp) for c in a['drafts'] + p['pilots']],
        })
    if op == 'readProject':
        r = m.read_project(job['text'])
        return plain({'messages': r['messages'], 'json': m.project_json(r['project'], None) if r['project'] else None})
    if op == 'parseWhen':
        return plain([m.parse_when(v) for v in job['values']])
    if op == 'readers':
        return plain([{'volume': m.read_volume(v), 'minutes': m.read_minutes(v), 'share': m.read_share(v), 'rate': m.read_rate(v),
                       'money': m.read_money(v, False, 10000000), 'yes': m.yes_no(v), 'dept': m.normalise_dept(v), 'where': m.where_category(v),
                       'duration': m.read_duration(v, 'min'), 'words': m.key_words(v)} for v in job['values']])
    if op == 'bootstrap':
        return plain(m.bootstrap_saving(job['before'], job['after'], job['level'], job['seed']))
    if op == 'search':
        return plain(m.search_best(job['items'], job['cap'], job['budget'], job['maxN']))
    if op == 'csv':
        return plain({'table': m.read_table(job['text']), 'csv': m.to_csv(job.get('rows') or [])})
    if op == 'judge':
        return plain(m.judge_pilot(job['charter']))
    if op == 'ratings':
        p = m.read_project(job['project'])['project']
        template = m.ratings_template(p)
        reads = [m.read_ratings(sh['text'], p, sh['name']) for sh in job['sheets']]
        allr = [x for r in reads for x in r['ratings']]
        summary = m.combine_ratings(p, allr)
        return plain({'template': template, 'reads': reads, 'summary': summary, 'csv': m.ratings_csv(summary), 'analysis': m.analyse(p)['scored'], 'project': m.project_json(p, None)})
    if op == 'templates':
        return {'template': m.template_csv(), 'questions': m.form_questions()}
    raise ValueError('Unknown op ' + op)


def first_difference(a, b, where='$'):
    """The path and values of the first place two JSON values differ, or None when they are the same."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return '%s.%s: only in %s' % (where, k, 'Python' if k in a else 'JavaScript')
            found = first_difference(a[k], b[k], '%s.%s' % (where, k))
            if found:
                return found
        if list(a) != list(b):
            return '%s: keys in a different order' % where
        return None
    if isinstance(a, list) and isinstance(b, list):
        for i, (x, y) in enumerate(zip(a, b)):
            found = first_difference(x, y, '%s[%d]' % (where, i))
            if found:
                return found
        if len(a) != len(b):
            return '%s: %d items in Python, %d in JavaScript' % (where, len(a), len(b))
        return None
    if a != b or isinstance(a, bool) != isinstance(b, bool) or (a is None) != (b is None) or type(a) is not type(b) and not (
            isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool)):
        return '%s: Python %r, JavaScript %r' % (where, a, b)
    return None


def sample_build_job():
    """The bakery's saved project, re-analysed with every file written."""
    return {'op': 'build', 'project': sample_text('sample-project.json'), 'stamp': '2026-11-28'}
