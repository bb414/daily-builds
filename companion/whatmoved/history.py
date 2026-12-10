"""History across many weekly exports.

What the app cannot do with only this week and last: the bridge week by week,
how often each person's deals closed when they said, stage win rates learned
from what really happened, and a back-test of the forecast lines against what
was won. Everything is built from the model's own reading, matching and
forecast, so the numbers agree with the app's for any single week.
"""

import json
import os

from . import model as wm
from . import report
from .files import UsageError, write_text

PERIOD_MODES = ('quarter', 'month', 'half', 'year')
MIN_CLOSED = 5  # closed deals a stage needs before its win rate is trusted
LINES = [
    ('won', 'Won so far'),
    ('commit', 'Won plus commit'),
    ('weighted', 'Won plus weighted (stage table)'),
    ('learned', 'Won plus weighted (learned win rates)'),
]
WEEK_FIELDS = ['won', 'commit', 'best', 'weightedForecast']
WEEK_FIELD_LABEL = {'won': 'won to date', 'commit': 'commit', 'best': 'best case',
                    'weightedForecast': 'won plus weighted'}


def _rate(x, places=4):
    """A share rounded half up to a few decimal places, for files people read."""
    scale = 10 ** places
    return wm.round_half_up(x * scale) / scale


def _whole(x):
    """14.0 as 14, so the JSON reads as the JavaScript would write it."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _percent(x):
    return '' if x is None else wm.js_str(wm.round_half_up(x * 100)) + '%'


# ------------------------------------------------------------ reading

def analyse_history(files, settings):
    """The model's analysis of every export, oldest first, with at least two dated ones."""
    r = wm.analyse({'files': files, 'settings': settings})
    if not r['ok']:
        raise UsageError(' '.join(r['warnings']))
    dated = [s for s in r['snapshots'] if s.get('date')]
    if len(dated) < 2:
        raise UsageError('History needs at least two dated exports; found %d.' % len(dated))
    return r, dated


def thread_deals(dated, fuzzy):
    """Each deal's sightings, export by export: a list of [(date, deal), ...] per deal.

    Consecutive exports are paired with the model's match_deals, as the
    model's own history does, so a deal keeps its thread through renames.
    """
    threads, where = [], {}
    for i, s in enumerate(dated):
        if i == 0:
            for d in s['deals']:
                where[id(d)] = len(threads)
                threads.append([(s['date'], d)])
            continue
        for p in wm.match_deals(dated[i - 1]['deals'], s['deals'], fuzzy):
            if not p['b']:
                continue
            t = where.get(id(p['a'])) if p['a'] else None
            if t is None:
                t = len(threads)
                threads.append([])
            where[id(p['b'])] = t
            threads[t].append((s['date'], p['b']))
    return threads


# ------------------------------------------------------------ stage rates

def stage_rates(threads, stages, before=None):
    """For each open stage: deals ever seen in it, how they ended, the win rate and time in stage.

    With `before`, only exports dated before it are used, so a back-test never
    learns from the future. A deal last seen open in an earlier export than
    the latest one used has gone (deleted or filtered out): it counts in
    `deals` and `gone` but not in the win rate.
    """
    stats = {}
    for s in stages:
        if s['kind'] == 'open':
            stats[s['name']] = {'name': s['name'], 'order': s['openIndex'], 'prob': s['prob'], 'deals': 0, 'won': 0,
                                'lost': 0, 'open': 0, 'gone': 0, 'reached': 0, 'days': []}
    seen_threads = [[x for x in t if before is None or x[0] < before] for t in threads]
    seen_threads = [t for t in seen_threads if t]
    last_date = max((t[-1][0] for t in seen_threads), default=None)
    for t in seen_threads:
        end_date, end = t[-1]
        outcome = end['status'] if end['status'] in ('won', 'lost') else 'open' if end_date == last_date else 'gone'
        spans = {}
        for date, d in t:
            if d['status'] == 'open' and d['stageName'] in stats:
                first = spans[d['stageName']][0] if d['stageName'] in spans else date
                spans[d['stageName']] = (first, date)
        for name, (first, last) in spans.items():
            st = stats[name]
            st['deals'] += 1
            st[outcome] += 1
            st['days'].append(wm.days_between(first, last))
            if any(date > first and d['status'] == 'open' and d['stageOrder'] > st['order'] for date, d in t):
                st['reached'] += 1
    out = []
    for st in sorted(stats.values(), key=lambda x: x['order']):
        closed = st['won'] + st['lost']
        out.append({
            'name': st['name'], 'order': st['order'], 'stageProb': st['prob'], 'deals': st['deals'], 'won': st['won'],
            'lost': st['lost'], 'open': st['open'], 'gone': st['gone'], 'closed': closed,
            'winRate': st['won'] / closed if closed >= MIN_CLOSED else None,
            'reachedNext': st['reached'] / st['deals'] if st['deals'] else None,
            'medianDaysInStage': wm.median(st['days']),
        })
    return out


def rates_json(rates, dated):
    """The stage-rates file the app imports (WM.readRatesFile): name and a numeric winRate per stage."""
    stages = []
    for x in rates:
        entry = {'name': x['name']}
        if x['winRate'] is not None:
            entry['winRate'] = _rate(x['winRate'])
        entry.update({'deals': x['deals'], 'won': x['won'], 'lost': x['lost'], 'open': x['open'],
                      'reachedNext': None if x['reachedNext'] is None else _rate(x['reachedNext']),
                      'medianDaysInStage': _whole(x['medianDaysInStage'])})
        stages.append(entry)
    doc = {'app': 'what-moved', 'kind': 'stage-rates', 'made': dated[-1]['date'], 'from': dated[0]['date'],
           'to': dated[-1]['date'], 'stages': stages}
    return json.dumps(doc, indent=2, ensure_ascii=False) + '\n'


def rates_csv(rates):
    rows = [['Stage', 'Order', 'Deals seen in it', 'Won', 'Lost', 'Still open', 'Gone from the exports', 'Closed',
             'Win rate (won / closed)', 'Reached a later stage', 'Median days in stage (at least)', 'Stage table probability']]
    for x in rates:
        rows.append([x['name'], x['order'] + 1, x['deals'], x['won'], x['lost'], x['open'], x['gone'], x['closed'],
                     _percent(x['winRate']) if x['winRate'] is not None else 'too few closed (%d)' % x['closed'],
                     _percent(x['reachedNext']), '' if x['medianDaysInStage'] is None else x['medianDaysInStage'],
                     _percent(x['stageProb'])])
    return wm.to_csv(rows)


# ------------------------------------------------------------ week by week

def weeks(r, dated, settings):
    """One entry per consecutive pair: the week in its own window and in the fixed window."""
    fuzzy = r['settings'].get('fuzzy')
    fixed = {(x['from'], x['to']): x for x in r['weekly']['weeks']}
    out = []
    for i in range(1, len(dated)):
        A, B = dated[i - 1], dated[i]
        if A['date'] == B['date']:
            continue
        own_window = wm.window_for(settings, B['date'])
        own = wm.week_by_week([A, B], B['date'], own_window, fuzzy)['weeks'][0]
        out.append({'from': A['date'], 'to': B['date'], 'ownLabel': own_window['label'], 'own': own,
                    'fixed': fixed[(A['date'], B['date'])]})
    return out


def weeks_csv(week_list, fixed_label):
    head = ['From', 'To', 'Own window']
    groups = [('own', 'Own window'), ('fixed', 'Fixed window (%s)' % fixed_label)]
    for _key, prefix in groups:
        head += [prefix + ': start'] + [prefix + ': ' + wm.FLOW_LABEL[f].lower() for f in wm.FLOW_ORDER]
        head += [prefix + ': end'] + [prefix + ': ' + WEEK_FIELD_LABEL[f] for f in WEEK_FIELDS]
    rows = [head]
    for w in week_list:
        row = [w['from'], w['to'], w['ownLabel']]
        for key, _prefix in groups:
            x = w[key]
            row += [wm.pounds(x['bridge']['start'])] + [wm.pounds(x['bridge'][f]) for f in wm.FLOW_ORDER]
            row += [wm.pounds(x['bridge']['end'])] + [wm.pounds(x[f]) for f in WEEK_FIELDS]
        rows.append(row)
    return wm.to_csv(rows)


def close_dates_csv(weekly):
    """How each person's deals ended when the close date they gave fell before the next export."""
    rows = [['Owner', 'Deals due by the next export', 'Value due', 'Closed', 'Won', 'Lost', 'Pushed out',
             'Left with a past date', 'Gone from the export', 'Closed when due (hit rate)']]

    def line(name, o):
        return [name, o['due'], wm.pounds(o['dueValue']), o['closed'], o['won'], o['lost'], o['pushed'], o['overdue'],
                o['gone'], _percent(o['hitRate'])]
    for p in weekly['people']:
        rows.append(line(p['name'], p))
    rows.append(line('Total', weekly['total']))
    return wm.to_csv(rows)


# ------------------------------------------------------------ back-test

def windows_ended(settings, first, latest):
    """Every window of the period that ended on or before the latest export, from the first export's."""
    out, ref = [], first
    while True:
        w = wm.window_for(settings, ref)
        if w['end'] > latest:
            return out
        out.append(w)
        ref = wm.add_days(w['end'], 1)


def backtest(r, dated, threads, settings):
    """What each forecast line said at each export in a finished window, against what was won."""
    mode = (settings.get('window') or {}).get('mode') or 'quarter'
    mode = mode if mode in PERIOD_MODES else 'quarter'
    period = {'window': {'mode': mode}, 'fyStart': settings.get('fyStart') or 1}
    final = [t[-1][1] for t in threads]
    out = []
    for w in windows_ended(period, dated[0]['date'], dated[-1]['date']):
        actual = sum(d['pence'] for d in final
                     if d['status'] == 'won' and d.get('close') and w['start'] <= d['close'] <= w['end'])
        rows = []
        for s in dated:
            if not (w['start'] <= s['date'] <= w['end']):
                continue
            f = wm.forecast(s, w, {})['total']
            learned = {x['name']: x for x in stage_rates(threads, r['stages'], before=s['date'])}
            learned_total = f['won']
            for d in s['deals']:
                if wm.in_window(d, w) and d['fc'] != 'omitted':
                    x = learned.get(d['stageName'])
                    p = x['winRate'] if x and x['winRate'] is not None else d['prob']
                    learned_total += wm.round_half_up(d['pence'] * p)
            values = {'won': f['won'], 'commit': f['commitForecast'], 'weighted': f['weightedForecast'],
                      'learned': learned_total}
            rows.append({'date': s['date'], 'values': values, 'errors': {k: v - actual for k, v in values.items()}})
        mean = {k: (sum(abs(x['errors'][k]) for x in rows) / len(rows) if rows else None) for k, _ in LINES}
        best = min((k for k, _ in LINES), key=lambda k: mean[k]) if rows else None
        out.append({'window': w, 'actual': actual, 'rows': rows, 'meanError': mean, 'closest': best,
                    'verdict': verdict(best, mean, rows, actual, r['base'])})
    return out


def verdict(best, mean, rows, actual, base):
    if not rows:
        return 'No exports were taken in this window.'
    label = dict(LINES)[best]
    text = '%s was closest: off by %s on average over %s' % (
        label, wm.money(wm.round_half_up(mean[best]), base), wm.plural(len(rows), 'export'))
    if actual > 0:
        text += ' (%s of what was won)' % _percent(mean[best] / actual)
    return text + '.'


def backtest_csv(results, base):
    head = ['Window', 'Window start', 'Window end', 'Export', 'Actually won']
    for _k, label in LINES:
        head += [label, label + ': error', label + ': error %']
    head.append('Verdict')
    rows = [head]
    for res in results:
        w = res['window']
        for x in res['rows']:
            row = [w['label'], w['start'], w['end'], x['date'], wm.pounds(res['actual'])]
            for k, _label in LINES:
                err = x['errors'][k]
                row += [wm.pounds(x['values'][k]), wm.pounds(err),
                        _percent(err / res['actual']) if res['actual'] else '']
            rows.append(row + [''])
        avg = [w['label'], w['start'], w['end'], 'average error', wm.pounds(res['actual'])]
        for k, _label in LINES:
            m = res['meanError'][k]
            avg += ['', '' if m is None else wm.pounds(wm.round_half_up(m)),
                    _percent(m / res['actual']) if m is not None and res['actual'] else '']
        rows.append(avg + [res['verdict']])
    return wm.to_csv(rows)


# ------------------------------------------------------------ the whole run

def run(files, settings, out_dir):
    """Reads every export, writes the history files to out_dir and returns what was found."""
    r, dated = analyse_history(files, settings)
    fuzzy = r['settings'].get('fuzzy')
    threads = thread_deals(dated, fuzzy)
    rates = stage_rates(threads, r['stages'])
    week_list = weeks(r, dated, settings)
    tests = backtest(r, dated, threads, settings)
    written = []

    def put(name, text, bom=True):
        write_text(os.path.join(out_dir, name), text, bom)
        written.append(name)
    put('weeks.csv', weeks_csv(week_list, r['window']['label']))
    put('close-dates.csv', close_dates_csv(r['weekly']))
    put('stage-rates.csv', rates_csv(rates))
    put('stage-rates.json', rates_json(rates, dated), bom=False)
    put('backtest.csv', backtest_csv(tests, r['base']))
    data = {'r': r, 'dated': dated, 'rates': rates, 'weeks': week_list, 'backtest': tests}
    put('report.html', report.render(data), bom=False)
    return dict(data, written=written)
