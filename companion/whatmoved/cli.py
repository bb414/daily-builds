"""Command line for What moved.

    PYTHONPATH=companion python -m whatmoved compare data/sample/weekly --targets data/sample/targets-2026-q4.csv
    PYTHONPATH=companion python -m whatmoved history data/sample/weekly
    PYTHONPATH=companion python -m whatmoved rebuild data/sample/history/opportunity-history.csv
    PYTHONPATH=companion python -m whatmoved merge uk.csv eu.xlsx --out deals-2026-12-07.csv --rate EUR=0.85
    PYTHONPATH=companion python -m whatmoved weekly ~/Exports

compare reads exports the way the app does, prints the headline and the
bridge, and writes the CSV exports, a summary, a calendar of follow-ups, a
note per owner and (with --agreed) the check on last review's promises.
history, rebuild, merge and weekly are the companion's own: see each
command's --help.
"""

import argparse
import os
import re
import sys
from datetime import datetime, timezone

from . import history as hist
from . import merge as merging
from . import model as wm
from . import rebuild as rebuilding
from .files import (UsageError, apply_dates, export_names, iso_arg, load_agreed, load_file, load_paths, parse_dates,
                    parse_rates, read_agreed, saved_on, write_text)

SHOW_AT_MOST = 10  # possible duplicates listed in the terminal
WINDOWS = ['quarter', 'next-quarter', 'month', 'half', 'year', 'all', 'custom']


# ------------------------------------------------------------ compare

def build_settings(args):
    mode = args.window
    if (getattr(args, 'start', None) or getattr(args, 'end', None)) and mode is None:
        mode = 'custom'
    mode = mode or 'quarter'
    window = {'mode': mode, 'start': None, 'end': None}
    start, end = getattr(args, 'start', None), getattr(args, 'end', None)
    if mode == 'custom':
        if not (start and end):
            raise UsageError('--window custom needs both --start and --end.')
        window['start'], window['end'] = iso_arg(start, '--start'), iso_arg(end, '--end')
        if window['start'] > window['end']:
            raise UsageError('--start must be on or before --end.')
    elif start or end:
        raise UsageError('--start and --end only apply with --window custom.')
    if not 1 <= args.fy_start <= 12:
        raise UsageError('--fy-start is the month the financial year starts, 1 to 12.')
    settings = {'window': window, 'fyStart': args.fy_start, 'rates': parse_rates(getattr(args, 'rate', []))}
    if getattr(args, 'base', None):
        if not re.fullmatch(r'[A-Za-z]{3}', args.base):
            raise UsageError('--base needs a three-letter currency code, such as GBP.')
        settings['base'] = args.base.upper()
    if getattr(args, 'from_name', None):
        settings['from'] = os.path.basename(args.from_name)
    if getattr(args, 'to_name', None):
        settings['to'] = os.path.basename(args.to_name)
    if getattr(args, 'pipeline', None):
        settings['pipelines'] = list(args.pipeline)
    if getattr(args, 'keep_owner', None):
        settings['ownerKeep'] = list(args.keep_owner)
    return settings


def _utc_stamp():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def promise_missing(item, cur):
    """The "What is missing" column: what still has to reach the CRM, or why nothing does."""
    if item['status'] in ('not yet', 'partly'):
        return wm.promise_text(item, cur).split(': ', 1)[1]
    if item['status'] == 'gone':
        return 'The deal is not in this export.'
    if item['status'] == 'closed':
        return 'Nothing: the deal is now ' + item['deal']['status'] + '.'
    return ''


def promises_csv(r):
    rows = [['Deal', 'Owner', 'Agreed on', 'Status', 'What is missing']]
    for it in r['promises']:
        rows.append([it['name'], it['owner'], it['on'], it['status'], promise_missing(it, r['base'])])
    return wm.to_csv(rows)


def owner_slug(owner, taken):
    """A file-name-safe version of an owner's name, unique within this run."""
    slug = re.sub('[^a-z0-9]+', '-', owner.lower()).strip('-') or 'owner'
    base, n = slug, 2
    while slug in taken:
        slug = '%s-%d' % (base, n)
        n += 1
    taken.add(slug)
    return slug


def write_outputs(r, out_dir, agreed=None, stamp=None):
    """Writes every export into out_dir and returns the file names written."""
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def put(name, text, bom=False):
        write_text(os.path.join(out_dir, name), text, bom)
        written.append(name)
    # A byte order mark, as the app adds, so Excel reads the pound signs correctly.
    put('movements.csv', wm.movements_csv(r), bom=True)
    put('checks.csv', wm.issues_csv(r, {}), bom=True)
    put('forecast.csv', wm.forecast_csv(r), bom=True)
    put('deals.csv', wm.deals_csv(r['B']), bom=True)
    put('summary.md', wm.summary_markdown(r, {}))
    if r['promises']:
        put('promises.csv', promises_csv(r), bom=True)
    put('follow-ups.ics', wm.follow_ups_ics(r, agreed or {}, stamp or _utc_stamp())['ics'])
    subject = 'Pipeline review ' + r['window']['label'] + ': deals to look at'
    taken = set()
    for owner in r['owners']:
        slug = owner_slug(owner, taken)
        body = wm.owner_message(r, owner, {})
        put('note-%s.txt' % slug, body + '\n')
        put('note-%s.eml' % slug, wm.eml_draft('', subject, body))
    return written


def print_report(r, out=None):
    """The headline sentence and the bridge, for the terminal."""
    out = out or sys.stdout
    cur, b, counts, w = r['base'], r['cmp']['bridge'], r['cmp']['counts'], r['window']
    A, B = r['A'], r['B']
    for t in r['tables']:
        if t.get('kind') == 'snapshot' and not t.get('deals'):
            why = ', '.join(t.get('missing') or []) or 'deal rows'
            print('Not read as an export: %s has no deals (no column found for %s).' % (t['name'], why), file=out)
        elif t.get('kind') == 'empty':
            print('Not read as an export: %s has nothing in it.' % t['name'], file=out)
    if A:
        print('Comparing %s (%s) with %s (%s)' % (A['name'], wm.fmt_date(A['date']), B['name'], wm.fmt_date(B['date'])),
              file=out)
    else:
        print('Only one export (%s), so every deal in the window shows as new.' % B['name'], file=out)
    print('Window: %s (%s)' % (w['label'], w['span']), file=out)
    for warning in r['warnings']:
        print('Note: ' + warning, file=out)
    print('', file=out)
    h = wm.headline(r)
    if h:
        print(h['text'], file=out)
        print('', file=out)
    rows = [('Start', wm.money(b['start'], cur), '')]
    for f in wm.FLOW_ORDER:
        sign = ('+' if wm.FLOW_SIGN[f] > 0 else '-') if b[f] else ''
        rows.append((wm.FLOW_LABEL[f], sign + wm.money(b[f], cur), wm.plural(counts[f], 'deal') if counts[f] else ''))
    rows.append(('End', wm.money(b['end'], cur), ''))
    width = max(len(v) for _, v, _ in rows)
    for label, value, note in rows:
        print((('  %-12s %' + str(width) + 's  %s') % (label, value, note)).rstrip(), file=out)
    if not b['balanced']:
        print('  (the bridge does not balance: please report this)', file=out)
    print('', file=out)
    print(forecast_line(r) + '.', file=out)
    print('Checks: %s, %d high.' % (wm.plural(len(r['issues']), 'check'), high_count(r)), file=out)
    if r['promises']:
        print('Agreed last time: %s.' % promise_counts(r), file=out)
    if r['merges']:
        print('Owners taken as one person: ' + '; '.join(
            '%s as %s (%s)' % (m['from'], m['to'], m['how']) for m in r['merges']) + '.', file=out)
    if len(r['pipelines']) > 1 or not all(p['on'] for p in r['pipelines']):
        print('Pipelines: ' + ', '.join('%s (%s, %s)' % (p['name'], wm.plural(p['deals'], 'row'),
                                                          'included' if p['on'] else 'left out')
                                        for p in r['pipelines']) + '.', file=out)


def forecast_line(r):
    f, cur = r['forecastB']['total'], r['base']
    line = 'Forecast: %s won, %s won plus commit, %s weighted' % (
        wm.money(f['won'], cur), wm.money(f['commitForecast'], cur), wm.money(f['weightedForecast'], cur))
    if f['target'] is not None:
        line += ', against a target of %s' % wm.money(f['targetPence'], cur)
    return line


def high_count(r):
    return len([i for i in r['issues'] if i['severity'] == 'high'])


def promise_counts(r):
    counts = {}
    for it in r['promises']:
        counts[it['status']] = counts.get(it['status'], 0) + 1
    return ', '.join('%d %s' % (n, s) for s, n in counts.items())


def analyse_or_explain(files, settings, agreed):
    """The model's analysis, or the reasons it could not run (on stderr) and None."""
    r = wm.analyse({'files': files, 'settings': settings, 'agreed': agreed})
    if r['ok']:
        return r
    for t in r['tables']:
        for note in t['notes']:
            print('%s: %s' % (t['name'], note), file=sys.stderr)
    for warning in r['warnings']:
        print(warning, file=sys.stderr)
    return None


def set_dates(files, pairs):
    """Applies --date FILE=YYYY-MM-DD options, saying which named no file."""
    for name in apply_dates(files, parse_dates(pairs)):
        print('Note: --date names %s, but no export is called that.' % name, file=sys.stderr)


def targets_files(path, problems):
    if not os.path.isfile(path):
        raise UsageError('%s: no such file.' % path)
    found = load_file(path, problems)
    for f in found:
        if wm.read_table(f)['kind'] != 'targets':
            raise UsageError('%s does not look like a targets file: it needs Owner and Target columns.' % f['name'])
    return found


def compare_command(args):
    problems = []
    files = load_paths(args.files, problems)
    if args.targets:
        files.extend(targets_files(args.targets, problems))
    set_dates(files, args.date)
    for p in problems:
        print('Skipped: ' + p, file=sys.stderr)
    settings = build_settings(args)
    agreed = load_agreed(args.agreed) if args.agreed else {}
    r = analyse_or_explain(files, settings, agreed)
    if r is None:
        return 1
    for name in (settings.get('from'), settings.get('to')):
        if name and not any(s['name'] == name and s['date'] for s in r['snapshots']):
            print('Note: no dated export is called %s, so it was not used.' % name, file=sys.stderr)
    found = [p['name'] for p in r['pipelines']]
    for name in settings.get('pipelines') or []:
        if name not in found:
            print('Note: no deal is in a pipeline called %s.' % name, file=sys.stderr)
    print_report(r)
    written = write_outputs(r, args.out, agreed)
    print('')
    print('Wrote %d files to %s' % (len(written), args.out))
    return 0


# ------------------------------------------------------------ history

def history_command(args):
    if not os.path.isdir(args.folder):
        raise UsageError('%s: no such folder.' % args.folder)
    problems = []
    files = load_paths([args.folder], problems)
    if args.targets:
        files.extend(targets_files(args.targets, problems))
    set_dates(files, args.date)
    for p in problems:
        print('Skipped: ' + p, file=sys.stderr)
    settings = build_settings(args)
    res = hist.run(files, settings, args.out)
    dated = res['dated']
    print('History of %s, %s to %s.' % (wm.plural(len(dated), 'export'), wm.fmt_date(dated[0]['date']),
                                        wm.fmt_date(dated[-1]['date'])))
    for x in res['rates']:
        rate = '%d%%' % wm.round_half_up(x['winRate'] * 100) if x['winRate'] is not None else 'too few closed'
        print('  %-28s win rate %-15s (won %d, lost %d, %d still open)' % (x['name'], rate, x['won'], x['lost'], x['open']))
    for t in res['backtest']:
        print('Back-test %s: %s' % (t['window']['label'], t['verdict']))
    print('Wrote %d files to %s' % (len(res['written']), args.out))
    return 0


# ------------------------------------------------------------ rebuild

def rebuild_command(args):
    if not os.path.isfile(args.history):
        raise UsageError('%s: no such file.' % args.history)
    clock = rebuilding.valid_time(args.time)
    if not clock:
        raise UsageError('--time needs a 24-hour time such as 08:30, not %r.' % args.time)
    start = iso_arg(args.from_date, '--from') if args.from_date else None
    end = iso_arg(args.to_date, '--to') if args.to_date else None
    if start and end and start > end:
        raise UsageError('--from must be on or before --to.')
    problems = []
    found = load_file(args.history, problems)
    if not found:
        raise UsageError('; '.join(problems))
    try:
        history = rebuilding.read_history(found[0])
    except ValueError as e:
        raise UsageError(str(e))
    moments = rebuilding.cutoffs(history, args.day, clock, start, end)
    if not moments:
        raise UsageError('No %s falls between the dates given.' % args.day.capitalize())
    weeks = rebuilding.rebuild(history, moments)
    for day, text in weeks.items():
        write_text(os.path.join(args.out, 'deals-%s.csv' % day), text, bom=True)
    last = moments[-1][0]
    print('Rebuilt %s from %s, %s to %s at %s; %s in the last one.' % (
        wm.plural(len(weeks), 'weekly export'), os.path.basename(args.history), moments[0][0], last, clock,
        wm.plural(weeks[last].count('\r\n') - 1, 'deal')))
    for s in history['skipped']:
        print('Skipped row %d: %s.' % (s['line'], s['reason']), file=sys.stderr)
    print('Wrote %d files to %s' % (len(weeks), args.out))
    return 0


# ------------------------------------------------------------ merge

def merge_command(args):
    problems = []
    files = load_paths(args.files, problems)
    tables = []
    for f in files:
        t = wm.read_table(f)
        if t['kind'] != 'snapshot' or not t['deals']:
            problems.append('%s has no deals in it.' % f['name'])
            continue
        tables.append(t)
    for p in problems:
        print('Skipped: ' + p, file=sys.stderr)
    if not tables:
        raise UsageError('No deals to merge.')
    date = iso_arg(args.date, '--date') if args.date else None
    dates = sorted({t['date'] for t in tables if t['date']})
    if not date and dates:
        date = dates[-1]
    if len(dates) > 1 or (args.date and dates and dates != [args.date]):
        print('Note: the exports were taken on different days (%s).' % ', '.join(dates), file=sys.stderr)
    base = args.base.upper() if args.base else None
    if base and not re.fullmatch('[A-Z]{3}', base):
        raise UsageError('--base needs a three-letter currency code, such as GBP.')
    res = merging.merge(tables, base, parse_rates(args.rate))
    out = args.out
    if os.path.isdir(out):
        out = os.path.join(out, 'deals-%s.csv' % (date or 'merged'))
    write_text(out, res['csv'], bom=True)
    print('Merged %s from %s into %s (amounts in %s).' % (
        wm.plural(res['rows'], 'deal'), wm.plural(len(tables), 'export'), out, res['base']))
    for d in res['dropped']:
        print('Dropped %s (%s) from %s: the same deal is already in %s.' % (d['id'], d['name'], d['source'], d['kept']))
    for c in res['clashes']:
        print('Note: ID %s is "%s" in %s but "%s" in %s; both kept, the second as %s.' % (
            c['id'], c['name'], c['source'], c['other'], c['otherSource'], c['newId']))
    for s in res['similar'][:SHOW_AT_MOST]:
        print('Possible duplicate: "%s" (%s) and "%s" (%s) at %s.' % (s['a'], s['sourceA'], s['b'], s['sourceB'],
                                                                     s['account'] or 'no company'))
    if len(res['similar']) > SHOW_AT_MOST:
        print('... and %s more.' % wm.plural(len(res['similar']) - SHOW_AT_MOST, 'possible duplicate'))
    for cur, n in sorted(res['unconverted'].items()):
        print('Note: %s left in %s; add --rate %s=... to convert.' % (wm.plural(n, 'deal'), cur, cur))
    if date and not wm.snapshot_date_from_name(os.path.basename(out)):
        print('Note: the app reads the date from the file name, so call it something like deals-%s.csv.' % date)
    return 0


# ------------------------------------------------------------ weekly

def find_reviews(folder):
    """Saved reviews (project or agreed-changes JSON) in a folder, oldest first: [(date, name, agreed)]."""
    out = []
    for n in sorted(os.listdir(folder)):
        if not n.lower().endswith('.json') or n.startswith('.'):
            continue
        path = os.path.join(folder, n)
        with open(path, 'rb') as f:
            found = read_agreed(wm.decode_text(f.read()))
        if found is not None:
            out.append((found['date'] or wm.snapshot_date_from_name(n) or saved_on(path), n, found['agreed']))
    return sorted(out, key=lambda x: (x[0], x[1]))


def weekly_command(args):
    folder = args.folder
    if not os.path.isdir(folder):
        raise UsageError('%s: no such folder.' % folder)
    problems = []
    files = []
    for n in export_names(folder):
        files.extend(load_file(os.path.join(folder, n), problems))
    set_dates(files, args.date)
    snaps, targets = [], []
    for f in files:
        t = wm.read_table(f)
        entry = {'name': f['name'], 'table': t}
        if t['kind'] == 'targets':
            targets.append(entry)
        elif t['kind'] == 'snapshot' and t['deals'] and t['date']:
            snaps.append(entry)
    for p in problems:
        print('Skipped: ' + p, file=sys.stderr)
    snaps.sort(key=lambda e: (e['table']['date'], e['name']))
    if len(snaps) < 2:
        raise UsageError('%s needs at least two dated exports; found %d.' % (folder, len(snaps)))
    A, B = snaps[-2], snaps[-1]
    reviews = find_reviews(folder)
    review = reviews[-1] if reviews else None
    settings = {'from': A['name'], 'to': B['name']}
    r = analyse_or_explain(snaps + targets[-1:], settings, review[2] if review else {})
    if r is None:
        return 1
    out_dir = os.path.join(args.out, r['B']['date'])
    written = write_outputs(r, out_dir, review[2] if review else {})
    h = wm.headline(r)
    checks = 'Checks: %s, %d high' % (wm.plural(len(r['issues']), 'check'), high_count(r))
    if review:
        checks += '; agreed in %s: %s' % (review[1], promise_counts(r) or 'nothing to check yet')
    print('What moved: %s (%s) to %s (%s), %s.' % (r['A']['name'], wm.fmt_date(r['A']['date']), r['B']['name'],
                                                    wm.fmt_date(r['B']['date']), r['window']['label']))
    print(h['text'] if h else 'No earlier export to compare with.')
    print(forecast_line(r) + ('.' if not targets else ' (targets from %s).' % targets[-1]['name']))
    print(checks + '.')
    print('Wrote %d files to %s' % (len(written), out_dir))
    return 2 if high_count(r) else 0


# ------------------------------------------------------------ parser

def _date_option(p):
    p.add_argument('--date', action='append', default=[], metavar='FILE=YYYY-MM-DD',
                   help='the day an export was taken, when its name and contents do not say (repeat for more)')


def _window_options(p):
    p.add_argument('--window', choices=WINDOWS, help='close-date window (default: the quarter of the later export)')
    p.add_argument('--fy-start', type=int, default=1, metavar='N', help='month the financial year starts (1 to 12)')


def make_parser():
    parser = argparse.ArgumentParser(prog='whatmoved', description='Compare weekly CRM exports: what moved in the pipeline.')
    sub = parser.add_subparsers(dest='command', metavar='command')
    c = sub.add_parser('compare', help='compare this week\'s export with last week\'s',
                       description='Compare two or more CRM exports. The latest is "this week", the one before it "last week".')
    c.add_argument('files', nargs='+', metavar='FILE', help='CSV, TSV or XLSX exports, or folders of them')
    c.add_argument('--from', dest='from_name', metavar='NAME', help='file name of the earlier export to compare from')
    c.add_argument('--to', dest='to_name', metavar='NAME', help='file name of the later export to compare to')
    c.add_argument('--targets', metavar='FILE', help='a CSV with Owner and Target columns')
    _window_options(c)
    c.add_argument('--start', metavar='YYYY-MM-DD', help='start of a custom window')
    c.add_argument('--end', metavar='YYYY-MM-DD', help='end of a custom window')
    c.add_argument('--base', metavar='CUR', help='base currency for totals (default: the most common one in the files)')
    c.add_argument('--rate', action='append', default=[], metavar='CUR=RATE',
                   help='exchange rate into the base currency, such as USD=0.79 (repeat for more)')
    c.add_argument('--agreed', metavar='FILE', help='a review saved from the app: what it agreed is checked')
    c.add_argument('--pipeline', action='append', default=[], metavar='NAME',
                   help='only deals in this pipeline (repeat for more; deals with no pipeline always count)')
    c.add_argument('--keep-owner', action='append', default=[], metavar='NAME',
                   help='an owner name not to merge with a similar full name, such as Tom (repeat for more)')
    _date_option(c)
    c.add_argument('--out', default='whatmoved-out', metavar='DIR', help='folder for the exports (default: whatmoved-out)')

    h = sub.add_parser('history', help='every week at once: weekly bridges, stage win rates, a forecast back-test',
                       description='Read every dated export in a folder and write weeks.csv, close-dates.csv, '
                                   'stage-rates.csv and .json (for the app), backtest.csv and report.html.')
    h.add_argument('folder', metavar='FOLDER', help='a folder of weekly exports')
    _window_options(h)
    h.add_argument('--targets', metavar='FILE', help='a CSV with Owner and Target columns')
    _date_option(h)
    h.add_argument('--out', default='whatmoved-history', metavar='DIR', help='folder for the results (default: whatmoved-history)')

    rb = sub.add_parser('rebuild', help='weekly exports rebuilt from a field-history export',
                        description='Turn a field-history export (one row per change) into one deals-YYYY-MM-DD.csv '
                                    'per week, each deal as it stood at that weekday and time.')
    rb.add_argument('history', metavar='HISTORY.csv', help='the field-history export')
    rb.add_argument('--day', default='monday', choices=rebuilding.DAYS, help='weekday to rebuild (default: monday)')
    rb.add_argument('--time', default='08:30', metavar='HH:MM', help='time of day (default: 08:30)')
    rb.add_argument('--from', dest='from_date', metavar='YYYY-MM-DD', help='first date (default: the first change)')
    rb.add_argument('--to', dest='to_date', metavar='YYYY-MM-DD', help='last date (default: just after the last change)')
    rb.add_argument('--out', default='whatmoved-rebuilt', metavar='DIR', help='folder for the files (default: whatmoved-rebuilt)')

    m = sub.add_parser('merge', help='one export from several taken the same day',
                       description='Combine exports from different CRMs or teams into one file in the app\'s template '
                                   'layout, with a Source column.')
    m.add_argument('files', nargs='+', metavar='FILE', help='CSV, TSV or XLSX exports, or folders of them')
    m.add_argument('--out', required=True, metavar='FILE', help='the merged CSV (or a folder for deals-DATE.csv)')
    m.add_argument('--base', metavar='CUR', help='currency to convert to (default: the most common one)')
    m.add_argument('--rate', action='append', default=[], metavar='CUR=RATE',
                   help='exchange rate into the base currency, such as USD=0.8 (repeat for more)')
    m.add_argument('--date', metavar='YYYY-MM-DD', help='the day the exports were taken (default: from the files)')

    wk = sub.add_parser('weekly', help='the Monday routine: compare the newest two exports in a folder',
                        description='Compare the newest two dated exports in a folder, with its targets file and the '
                                    'newest saved review if there are any. Exits with 2 when there are high checks.')
    wk.add_argument('folder', metavar='FOLDER', help='the folder the exports are saved in')
    _date_option(wk)
    wk.add_argument('--out', default='whatmoved-out', metavar='DIR', help='results go in DIR/<newest date> (default: whatmoved-out)')
    return parser


COMMANDS = {'compare': compare_command, 'history': history_command, 'rebuild': rebuild_command, 'merge': merge_command,
            'weekly': weekly_command}


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(errors='replace')
        except (ValueError, OSError):
            pass
    parser = make_parser()
    args = parser.parse_args(argv)
    if args.command not in COMMANDS:
        parser.print_help()
        return 2
    try:
        return COMMANDS[args.command](args)
    except UsageError as e:
        print('whatmoved: ' + str(e), file=sys.stderr)
        return 1 if args.command == 'weekly' else 2
