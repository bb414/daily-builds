"""Jobs the browser app does not do: merging a folder of exports, reviews due, a sensitivity table and a folder of time logs.

Each job takes plain Python values and returns plain values, so the command line (cli.py) and the tests can share them.
"""

import copy
import glob
import os
import re

from . import model as m

_RX_PILOT_IN_NAME = re.compile(r'(?:^|[^A-Za-z0-9])(I[0-9]{1,6})(?:[^0-9]|$)')


def read_text(path):
    """A file's text as the browser reads it: UTF-8 (a byte order mark is dropped), UTF-16 with a byte order mark,
    and otherwise Windows-1252, which older spreadsheets save a CSV in."""
    with open(path, 'rb') as fh:
        raw = fh.read()
    return decode_bytes(raw)


def decode_bytes(raw):
    if raw[:2] == b'\xff\xfe':
        return raw[2:].decode('utf-16-le', errors='replace')
    if raw[:2] == b'\xfe\xff':
        return raw[2:].decode('utf-16-be', errors='replace')
    try:
        return raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        # As browsers do, the five bytes Windows-1252 leaves undefined stand for themselves.
        return ''.join(chr(b) if b in (0x81, 0x8d, 0x8f, 0x90, 0x9d) else bytes([b]).decode('cp1252') for b in raw)


def list_tables(folder):
    """CSV, TSV and TXT files in a folder, in name order."""
    out = []
    for pattern in ('*.csv', '*.tsv', '*.txt'):
        out.extend(glob.glob(os.path.join(folder, pattern)))
    return sorted(set(out), key=lambda p: os.path.basename(p).lower())


# ------------------------------------------------------------------ merge a folder of form exports


def merge_folder(folder, org='', date='', auto_merge=False):
    """Read every export in a folder into one project. Exact repeats across files are skipped; near-duplicates are
    listed, and with auto_merge each later idea is merged into the earlier one. Returns {project, files, duplicates, merged}."""
    project = m.new_project()
    project['settings']['org'] = org
    files = []
    for path in list_tables(folder):
        name = os.path.basename(path)
        res = m.read_ideas(read_text(path), name)
        info = {'name': name, 'rows': res['rows'], 'error': res['error'], 'added': 0, 'repeats': 0,
                'problems': [x['text'] for x in res['messages'] if x['level'] == 'error'],
                'notes': [x['text'] for x in res['messages'] if x['level'] != 'error'], 'repeatMessages': []}
        if not res['error']:
            add = m.add_ideas(project, res, date)
            info['added'] = len(add['added'])
            info['repeats'] = add['repeats']
            info['repeatMessages'] = add['messages']
        files.append(info)
    duplicates = m.find_duplicates(project)
    merged = []
    if auto_merge:
        while True:
            dups = m.find_duplicates(project)
            if not dups:
                break
            d = dups[0]
            merged.append(m.merge_ideas(project, d['a'], d['b']))
    return {'project': project, 'files': files, 'duplicates': duplicates, 'merged': merged}


def merge_report(result):
    """A plain-text account of a folder merge."""
    p = result['project']
    out = ['Merged %d files into %d ideas.' % (len(result['files']), len(p['ideas'])), '']
    for f in result['files']:
        if f['error']:
            out.append('%s: could not be read: %s' % (f['name'], f['error']))
            continue
        out.append('%s: %s, %s added, %s skipped, %s.' % (f['name'], m.plural(f['rows'], 'row'), m.plural(f['added'], 'idea'), m.plural(f['repeats'], 'repeat'),
                                                         m.plural(len(f['problems']), 'problem')))
        for x in f['problems']:
            out.append('    ' + x)
        for x in f['repeatMessages']:
            out.append('    ' + x)
    out.append('')
    if result['merged']:
        out.append('Near-duplicates merged:')
        for x in result['merged']:
            out.append('    ' + x)
    elif result['duplicates']:
        out.append('Possible near-duplicates (not merged; use --merge to merge each later idea into the earlier one):')
        for d in result['duplicates']:
            a, b = m.find_idea(p, d['a']), m.find_idea(p, d['b'])
            out.append('    %s %s  <->  %s %s: %s' % (d['a'], a['title'], d['b'], b['title'], d['why']))
    else:
        out.append('No near-duplicates found.')
    return '\n'.join(out) + '\n'


# ------------------------------------------------------------------ reviews due


def due_text(project, today, days):
    rows = m.reviews_due(project, today, days)
    if not rows:
        return 'No pilot reviews due in the next %d days (as of %s).\n' % (days, m.date_text(today))
    out = ['Pilot reviews due in the next %d days, as of %s:' % (days, m.date_text(today)), '']
    an = m.analyse(project)
    for r in rows:
        v = an['verdicts'].get(r['ideaId'])
        when = '%d days overdue' % -r['daysAway'] if r['overdue'] else ('today' if r['daysAway'] == 0 else 'in %d days' % r['daysAway'])
        out.append('  %s  %-38s %s (%s), owner %s; the rule says: %s' % (r['ideaId'], r['title'][:38], m.date_short(m.from_iso(r['review'])), when, r['owner'],
                                                                       m.VERDICT_WORDS[v['verdict']].lower() if v else 'no evidence yet'))
    return '\n'.join(out) + '\n'


# ------------------------------------------------------------------ sensitivity: which single estimate would flip each choice

DRIVERS = [('volume', 'times a month', 'value'), ('minutes', 'minutes each', 'value'), ('share', 'share of time saved', 'value'),
           ('errRate', 'mistake rate', 'value'), ('errCost', 'cost of a mistake', 'value'), ('revenue', 'extra sales', 'value'),
           ('effort', 'pilot effort', 'cost'), ('spend', 'pilot spend', 'cost')]


def _scaled(project, ident, key, pct):
    p = copy.deepcopy(project)
    idea = m.find_idea(p, ident)
    if key in ('effort', 'spend'):
        s = m.score_idea(idea, p['settings'])
        base = s[key]
        idea['set'][key] = max(1 if key == 'effort' else 0, (base * pct + 50) // 100)
    else:
        t = idea[key]
        caps = {'volume': 1000000, 'minutes': 100000, 'share': 100, 'errRate': 1000, 'errCost': 10000000, 'revenue': 1000000000}
        idea[key] = [None if x is None else min(caps[key], (x * pct + 50) // 100) for x in t]
    return p


def in_plan(project, ident):
    scored = m.score_all(project)
    pf = m.choose_portfolio(project, scored, explain=False)
    return any(c['id'] == ident for c in pf['chosen'])


def _flip_point(project, ident, key, base_in, towards):
    """The nearest whole percentage of the estimate at which the idea's place in the plan flips, or None within the range."""
    if towards == 'down':
        grid = list(range(95, 0, -5))
    else:
        grid = list(range(105, 305, 5))
    prev = 100
    for pct in grid:
        if in_plan(_scaled(project, ident, key, pct), ident) != base_in:
            lo, hi = (pct, prev) if towards == 'down' else (prev, pct)
            # Narrow down to the whole percent.
            while hi - lo > 1:
                mid = (lo + hi) // 2
                flipped = in_plan(_scaled(project, ident, key, mid), ident) != base_in
                if towards == 'down':
                    if flipped:
                        lo = mid
                    else:
                        hi = mid
                else:
                    if flipped:
                        hi = mid
                    else:
                        lo = mid
            return lo if towards == 'down' else hi
        prev = pct
    return None


def sensitivity(project, limit=12):
    """For the chosen pilots and the closest runners-up: how far each estimate would have to move, on its own, to change
    whether the idea is in the plan. Returns rows ready for a table or CSV."""
    an = m.analyse(project)
    chosen = [c['id'] for c in an['portfolio']['chosen']]
    eligible = [x['id'] for x in an['portfolio']['left'] if x['eligible']]
    ids = chosen + eligible[:max(0, limit - len(chosen))]
    rows = []
    for ident in ids:
        idea = m.find_idea(project, ident)
        base_in = ident in chosen
        cells = []
        for key, label, kind in DRIVERS:
            if kind == 'value' and not idea[key]:
                continue
            if kind == 'value':
                towards = 'down' if base_in else 'up'
            else:
                towards = 'up' if base_in else 'down'
            pct = _flip_point(project, ident, key, base_in, towards)
            cells.append({'driver': key, 'label': label, 'flipsAt': pct, 'change': None if pct is None else pct - 100})
        closest = None
        for c in cells:
            if c['change'] is not None and (closest is None or abs(c['change']) < abs(closest['change'])):
                closest = c
        rows.append({'id': ident, 'title': idea['title'], 'inPlan': base_in, 'cells': cells, 'closest': closest})
    pilots = []
    for p in project['pilots']:
        v = an['verdicts'][p['ideaId']]
        if not v['saving']:
            continue
        s = v['saving']
        if p['measure'] == 'sales':
            mm = p['salesMinimum']
            f = m.gbp_pence
            if v['verdict'] == 'scale':
                text = 'Scales while the minimum worthwhile extra sales stay at or below %s a site a day (it is %s).' % (f(s['lo']), f(mm))
            elif v['verdict'] == 'stop':
                text = 'Stops unless the high end of the interval rises above %s a site a day (it is %s).' % (f(mm), f(s['hi']))
            else:
                text = 'Would scale if the low end of the interval rose by %s to reach %s a site a day; would stop if the high end fell by %s.' % (
                    f(mm - s['lo']), f(mm), f(s['hi'] - mm))
            pilots.append({'id': p['ideaId'], 'title': p['title'], 'verdict': v['verdict'], 'text': text})
            continue
        mm = p['minimum'] * 100
        if v['verdict'] == 'scale':
            text = 'Scales while the minimum worthwhile result stays at or below %s (it is %d%%); the low end of the interval has %s to spare.' % (
                m.pct_bp(s['lo']), p['minimum'], m.pct_bp(s['lo'] - mm))
        elif v['verdict'] == 'stop':
            text = 'Stops unless the high end of the interval rises above %d%% (it is %s).' % (p['minimum'], m.pct_bp(s['hi']))
        else:
            text = 'Would scale if the low end of the interval rose by %s to reach %d%%; would stop if the high end fell by %s.' % (
                m.pct_bp(mm - s['lo']), p['minimum'], m.pct_bp(s['hi'] - mm))
        pilots.append({'id': p['ideaId'], 'title': p['title'], 'verdict': v['verdict'], 'text': text})
    return {'ideas': rows, 'pilots': pilots}


def sensitivity_csv(result):
    rows = [['ID', 'Idea', 'In the plan', 'Estimate', 'Flips at % of the estimate', 'Change needed %', 'Closest flip']]
    for r in result['ideas']:
        for c in r['cells']:
            rows.append([r['id'], r['title'], 'yes' if r['inPlan'] else 'no', c['label'], '' if c['flipsAt'] is None else c['flipsAt'],
                         '' if c['change'] is None else c['change'], 'yes' if r['closest'] is c else ''])
    return m.to_csv(rows)


def sensitivity_text(result):
    out = ['Which single estimate would change the plan', '']
    for r in result['ideas']:
        head = '%s %s: %s' % (r['id'], r['title'], 'in the plan' if r['inPlan'] else 'left out')
        if r['closest'] is None:
            out.append(head + '; no single estimate within the range tried changes that.')
            continue
        c = r['closest']
        out.append('%s; the closest call is %s at %d%% of the estimate (%+d%%).' % (head, c['label'], c['flipsAt'], c['change']))
        others = ['%s %+d%%' % (x['label'], x['change']) for x in r['cells'] if x is not c and x['change'] is not None]
        if others:
            out.append('    also: ' + ', '.join(others))
    if result['pilots']:
        out.append('')
        out.append('How close each judged pilot is to a different verdict')
        out.append('')
        for p in result['pilots']:
            out.append('%s %s (%s): %s' % (p['id'], p['title'], m.VERDICT_WORDS[p['verdict']].lower(), p['text']))
    return '\n'.join(out) + '\n'


# ------------------------------------------------------------------ a folder of pilot time logs


def logs_folder(folder, project, pilot_id=''):
    """Read each time log in a folder against its pilot's charter (found from an idea ID such as I07 in the file name,
    or the one given). Returns rows with the saving, its interval and the verdict the log would give."""
    rows = []
    for path in list_tables(folder):
        name = os.path.basename(path)
        mt = _RX_PILOT_IN_NAME.search(name)
        ident = pilot_id or (mt.group(1) if mt else '')
        p = m.find_pilot(project, ident) if ident else None
        row = {'file': name, 'pilot': ident, 'title': p['title'] if p else '', 'measure': 'time', 'error': '', 'rowsRead': 0, 'nBefore': 0, 'nAfter': 0, 'excluded': 0,
               'meanBefore': None, 'meanAfter': None, 'saving': None, 'verdict': '', 'messages': []}
        if not p:
            row['error'] = 'no agreed pilot matches this file (name it with the idea ID, for example I07-timelog.csv)'
            rows.append(row)
            continue
        c = copy.deepcopy(p)
        c['evidence'] = dict(c['evidence'])
        c['evidence']['saleslog' if c['measure'] == 'sales' else 'timelog'] = {'name': name, 'text': read_text(path)}
        v = m.judge_pilot(c)
        log = v['sales'] if c['measure'] == 'sales' else v['log']
        if log is None or log['error']:
            row['error'] = log['error'] if log else v['reasons'][0]
            rows.append(row)
            continue
        if c['measure'] == 'sales':
            row.update({'rowsRead': log['rows'], 'nBefore': len(log['pilotBefore']), 'nAfter': len(log['pilotAfter']), 'excluded': log['closed'], 'messages': log['messages'],
                        'measure': 'sales'})
        else:
            row.update({'rowsRead': log['rows'], 'nBefore': len(log['before']), 'nAfter': len(log['after']), 'excluded': len(log['excluded']), 'messages': log['messages']})
        if v['time']:
            row['meanBefore'] = v['time']['meanBefore']
            row['meanAfter'] = v['time']['meanAfter']
        row['saving'] = v['saving']
        row['verdict'] = v['verdict']
        rows.append(row)
    return rows


def logs_csv(rows):
    out = [['File', 'Pilot', 'Title', 'Measure', 'Rows', 'Before (timings or site-days)', 'During', 'Left out (outliers or closed days)', 'Mean before', 'Mean during',
            'Result', 'Interval low', 'Interval high', 'Unit', 'Verdict with this log', 'Problem']]
    for r in rows:
        s = r['saving']
        sales = r['measure'] == 'sales'

        def mean(x):
            if x is None:
                return ''
            return m.decimal(x, 2) if sales else m.seconds_text(x)
        out.append([r['file'], r['pilot'], r['title'], 'extra sales' if sales else 'time saved', r['rowsRead'], r['nBefore'], r['nAfter'], r['excluded'],
                    mean(r['meanBefore']), mean(r['meanAfter']),
                    '' if not s else m.decimal(s['point'], 2), '' if not s else m.decimal(s['lo'], 2), '' if not s else m.decimal(s['hi'], 2),
                    '' if not s else ('GBP a site a day' if sales else '% less time a task'),
                    m.VERDICT_WORDS.get(r['verdict'], '') if r['verdict'] else '', r['error']])
    return m.to_csv(out)
