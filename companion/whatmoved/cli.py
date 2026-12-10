"""Command line for What moved.

    PYTHONPATH=companion python -m whatmoved compare data/sample/weekly --targets data/sample/targets-2026-q4.csv

Reads the exports the same way the app does, prints the headline and the
bridge, and writes the CSV exports, a summary, a calendar of follow-ups, a
note per owner and (with --agreed) the check on last review's promises to --out.
"""

import argparse
import os
import re
import sys
from datetime import datetime, timezone

from . import model as wm

EXPORT_EXTENSIONS = ('.csv', '.tsv', '.xlsx', '.xlsm')
WINDOWS = ['quarter', 'next-quarter', 'month', 'half', 'year', 'all', 'custom']


class UsageError(Exception):
    """A problem with the command line or the files given, reported without a traceback."""


def expand_paths(paths):
    """Files as given; folders become the CSV, TSV and XLSX files inside them, by name."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            names = sorted(n for n in os.listdir(p)
                           if n.lower().endswith(EXPORT_EXTENSIONS) and not n.startswith(('.', '~$')))
            if not names:
                raise UsageError('%s has no CSV, TSV or XLSX files in it.' % p)
            out.extend(os.path.join(p, n) for n in names)
        elif os.path.isfile(p):
            out.append(p)
        else:
            raise UsageError('%s: no such file or folder.' % p)
    return out


def _saved_on(path):
    """The local date the file was last saved, as the app takes it from the browser."""
    return datetime.fromtimestamp(os.path.getmtime(path)).strftime('%Y-%m-%d')


def load_file(path, problems):
    """One file on disk as the app's file entries (an .xlsx gives one per sheet)."""
    name = os.path.basename(path)
    lower = name.lower()
    with open(path, 'rb') as f:
        data = f.read()
    saved = _saved_on(path)
    if lower.endswith(('.xlsx', '.xlsm')):
        try:
            sheets = wm.read_xlsx(data)
        except ValueError as e:
            problems.append('%s: %s' % (name, e))
            return []
        if not sheets:
            problems.append(name + ' has no sheets with anything in them.')
            return []
        stem = re.sub(r'\.xlsx?m?\Z', '', name, flags=re.IGNORECASE)
        return [{'name': stem + ' (' + s['name'] + ').xlsx' if len(sheets) > 1 else name, 'rows': s['rows'],
                 'lastModified': saved} for s in sheets]
    if lower.endswith('.xls'):
        problems.append(name + ' is an old .xls file. Open it in Excel or Sheets and save it as .xlsx or CSV.')
        return []
    text = wm.decode_text(data)
    if not wm.js_trim(text):
        problems.append(name + ' is empty.')
        return []
    return [{'name': name, 'text': text, 'lastModified': saved}]


def _iso(value, flag):
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value or '') or not wm.iso_of(*map(int, value.split('-'))):
        raise UsageError('%s needs a date written YYYY-MM-DD, not %r.' % (flag, value))
    return value


def _rates(pairs):
    rates = {}
    for p in pairs:
        m = re.fullmatch(r'\s*([A-Za-z]{3})\s*=\s*([0-9]*\.?[0-9]+)\s*', p)
        if not m or float(m.group(2)) <= 0:
            raise UsageError('--rate needs a currency and a positive rate, such as USD=0.79, not %r.' % p)
        rates[m.group(1).upper()] = float(m.group(2))
    return rates


def build_settings(args):
    mode = args.window
    if (args.start or args.end) and mode is None:
        mode = 'custom'
    mode = mode or 'quarter'
    window = {'mode': mode, 'start': None, 'end': None}
    if mode == 'custom':
        if not (args.start and args.end):
            raise UsageError('--window custom needs both --start and --end.')
        window['start'], window['end'] = _iso(args.start, '--start'), _iso(args.end, '--end')
        if window['start'] > window['end']:
            raise UsageError('--start must be on or before --end.')
    elif args.start or args.end:
        raise UsageError('--start and --end only apply with --window custom.')
    if not 1 <= args.fy_start <= 12:
        raise UsageError('--fy-start is the month the financial year starts, 1 to 12.')
    settings = {'window': window, 'fyStart': args.fy_start, 'rates': _rates(args.rate)}
    if args.base:
        if not re.fullmatch(r'[A-Za-z]{3}', args.base):
            raise UsageError('--base needs a three-letter currency code, such as GBP.')
        settings['base'] = args.base.upper()
    if args.from_name:
        settings['from'] = os.path.basename(args.from_name)
    if args.to_name:
        settings['to'] = os.path.basename(args.to_name)
    if args.pipeline:
        settings['pipelines'] = list(args.pipeline)
    if args.keep_owner:
        settings['ownerKeep'] = list(args.keep_owner)
    return settings


def load_agreed(path):
    """The `agreed` part of a project saved from the app."""
    if not os.path.isfile(path):
        raise UsageError('%s: no such file.' % path)
    with open(path, 'rb') as f:
        text = wm.decode_text(f.read())
    try:
        return wm.read_project(text)['agreed']
    except ValueError as e:
        raise UsageError('%s: %s' % (os.path.basename(path), e))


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


def _write_text(path, text, bom=False):
    with open(path, 'wb') as f:
        f.write(wm.utf8_bytes(('\ufeff' if bom else '') + text))


def write_outputs(r, out_dir, agreed=None, stamp=None):
    """Writes every export into out_dir and returns the file names written."""
    os.makedirs(out_dir, exist_ok=True)
    written = []

    def put(name, text, bom=False):
        _write_text(os.path.join(out_dir, name), text, bom)
        written.append(name)
    # A byte order mark, as the app adds, so Excel reads the pound signs correctly.
    put('movements.csv', wm.movements_csv(r), bom=True)
    put('checks.csv', wm.issues_csv(r, {}), bom=True)
    put('forecast.csv', wm.forecast_csv(r), bom=True)
    put('deals.csv', wm.deals_csv(r['B']), bom=True)
    put('summary.md', wm.summary_markdown(r, {}))
    if r['promises']:
        put('promises.csv', promises_csv(r), bom=True)
    ics = wm.follow_ups_ics(r, agreed or {}, stamp or _utc_stamp())['ics']
    with open(os.path.join(out_dir, 'follow-ups.ics'), 'wb') as f:
        f.write(wm.utf8_bytes(ics))
    written.append('follow-ups.ics')
    subject = 'Pipeline review ' + r['window']['label'] + ': deals to look at'
    taken = set()
    for owner in r['owners']:
        slug = owner_slug(owner, taken)
        body = wm.owner_message(r, owner, {})
        put('note-%s.txt' % slug, body + '\n')
        with open(os.path.join(out_dir, 'note-%s.eml' % slug), 'wb') as f:
            f.write(wm.eml_draft('', subject, body).encode('utf-8'))
        written.append('note-%s.eml' % slug)
    return written


def print_report(r, out=None):
    """The headline sentence and the bridge, for the terminal."""
    out = out or sys.stdout
    cur, b, counts, w = r['base'], r['cmp']['bridge'], r['cmp']['counts'], r['window']
    A, B = r['A'], r['B']
    if A:
        print('Comparing %s (%s) with %s (%s)' % (A['name'], wm.fmt_date(A['date']), B['name'], wm.fmt_date(B['date'])),
              file=out)
    else:
        print('Only one export (%s), so every deal in the window shows as new.' % B['name'], file=out)
    print('Window: %s (%s)' % (w['label'], w['span']), file=out)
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
    f = r['forecastB']['total']
    print('', file=out)
    line = 'Forecast: %s won, %s won plus commit, %s weighted' % (
        wm.money(f['won'], cur), wm.money(f['commitForecast'], cur), wm.money(f['weightedForecast'], cur))
    if f['target'] is not None:
        line += ', against a target of %s' % wm.money(f['targetPence'], cur)
    print(line + '.', file=out)
    high = len([i for i in r['issues'] if i['severity'] == 'high'])
    print('Checks: %s, %d high.' % (wm.plural(len(r['issues']), 'check'), high), file=out)
    if r['promises']:
        counts = {}
        for it in r['promises']:
            counts[it['status']] = counts.get(it['status'], 0) + 1
        print('Agreed last time: ' + ', '.join('%d %s' % (n, s) for s, n in counts.items()) + '.', file=out)
    if r['merges']:
        print('Owners taken as one person: ' + '; '.join(
            '%s as %s (%s)' % (m['from'], m['to'], m['how']) for m in r['merges']) + '.', file=out)
    if len(r['pipelines']) > 1 or not all(p['on'] for p in r['pipelines']):
        print('Pipelines: ' + ', '.join('%s (%s, %s)' % (p['name'], wm.plural(p['deals'], 'row'),
                                                          'included' if p['on'] else 'left out')
                                        for p in r['pipelines']) + '.', file=out)
    for warning in r['warnings']:
        print('Note: ' + warning, file=out)


def compare_command(args):
    problems = []
    files = []
    for path in expand_paths(args.files):
        files.extend(load_file(path, problems))
    if args.targets:
        if not os.path.isfile(args.targets):
            raise UsageError('%s: no such file.' % args.targets)
        target_files = load_file(args.targets, problems)
        for f in target_files:
            if wm.read_table(f)['kind'] != 'targets':
                raise UsageError('%s does not look like a targets file: it needs Owner and Target columns.' % f['name'])
        files.extend(target_files)
    for p in problems:
        print('Skipped: ' + p, file=sys.stderr)
    settings = build_settings(args)
    agreed = load_agreed(args.agreed) if args.agreed else {}
    r = wm.analyse({'files': files, 'settings': settings, 'agreed': agreed})
    if not r['ok']:
        for t in r['tables']:
            for note in t['notes']:
                print('%s: %s' % (t['name'], note), file=sys.stderr)
        for warning in r['warnings']:
            print(warning, file=sys.stderr)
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


def make_parser():
    parser = argparse.ArgumentParser(prog='whatmoved', description='Compare weekly CRM exports: what moved in the pipeline.')
    sub = parser.add_subparsers(dest='command', metavar='command')
    c = sub.add_parser('compare', help='compare this week\'s export with last week\'s',
                       description='Compare two or more CRM exports. The latest is "this week", the one before it "last week".')
    c.add_argument('files', nargs='+', metavar='FILE', help='CSV, TSV or XLSX exports, or folders of them')
    c.add_argument('--from', dest='from_name', metavar='NAME', help='file name of the earlier export to compare from')
    c.add_argument('--to', dest='to_name', metavar='NAME', help='file name of the later export to compare to')
    c.add_argument('--targets', metavar='FILE', help='a CSV with Owner and Target columns')
    c.add_argument('--window', choices=WINDOWS, help='close-date window (default: the quarter of the later export)')
    c.add_argument('--start', metavar='YYYY-MM-DD', help='start of a custom window')
    c.add_argument('--end', metavar='YYYY-MM-DD', help='end of a custom window')
    c.add_argument('--fy-start', type=int, default=1, metavar='N', help='month the financial year starts (1 to 12)')
    c.add_argument('--base', metavar='CUR', help='base currency for totals (default: the most common one in the files)')
    c.add_argument('--rate', action='append', default=[], metavar='CUR=RATE',
                   help='exchange rate into the base currency, such as USD=0.79 (repeat for more)')
    c.add_argument('--agreed', metavar='FILE', help='a project saved from the app: what the last review agreed is checked')
    c.add_argument('--pipeline', action='append', default=[], metavar='NAME',
                   help='only deals in this pipeline (repeat for more; deals with no pipeline always count)')
    c.add_argument('--keep-owner', action='append', default=[], metavar='NAME',
                   help='an owner name not to merge with a similar full name, such as Tom (repeat for more)')
    c.add_argument('--out', default='whatmoved-out', metavar='DIR', help='folder for the exports (default: whatmoved-out)')
    return parser


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        try:
            sys.stdout.reconfigure(errors='replace')
        except (ValueError, OSError):
            pass
    parser = make_parser()
    args = parser.parse_args(argv)
    if args.command != 'compare':
        parser.print_help()
        return 2
    try:
        return compare_command(args)
    except UsageError as e:
        print('whatmoved: ' + str(e), file=sys.stderr)
        return 2
