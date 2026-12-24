"""The command-line tool: python -m pencilled COMMAND ...

  read     show how each file was read, the calendars and the findings
  split    one .ics per person or team, everyone.ics and messages.txt
  batch    a folder of schedules (a term of weekly rotas) merged per person
  publish  keep a folder of subscribed calendar feeds up to date
  hours    hours worked or booked, from schedules or calendar files
  check    the findings only, with an exit status for scripts
  watch    split each schedule dropped into a folder, as it arrives
  rota     the rota back out as a spreadsheet, as checked
"""

import argparse
import json
import os
import signal
import sys
import textwrap
import time

from . import core, jobs, output, report, session, zones
from .jscompat import json_stringify

REGIONS = ['england-wales', 'scotland', 'northern-ireland', 'none']
FILES_HELP = 'schedules or calendar files: .xlsx, .ods, .docx, .csv, .txt, .html, .ics, .vcs, or a .zip of them'
FOLDER_HELP = 'a folder of such files'
WATCH_STATE = '.pencilled-watch.json'


class UsageError(Exception):
    pass


# --- argument types ---------------------------------------------------------------------------
def _alarm(text):
    t = text.strip().lower()
    if t in ('none', 'off', 'no', ''):
        return None
    if t.isdigit():
        return int(t)
    raise argparse.ArgumentTypeError('give the reminder in minutes before the start, such as 30, or "none" for no reminder')


def _date(text):
    try:
        return jobs.day_from_iso(text)
    except ValueError as err:
        raise argparse.ArgumentTypeError(str(err))


def _rule(text):
    if '=' in text:
        match, group = text.split('=', 1)
    else:
        match, group = text, ''
    if not match.strip():
        raise argparse.ArgumentTypeError('a rule is written "words to look for=group name", for example "Coombe=Coombe Cycles"')
    return {'match': match.strip(), 'group': group.strip()} if group.strip() else {'match': match.strip()}


def _seconds(text):
    try:
        v = float(text)
    except ValueError:
        v = -1
    if v <= 0:
        raise argparse.ArgumentTypeError('the interval is a number of seconds above nought, such as 5')
    return v


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--today', type=_date, metavar='YYYY-MM-DD',
                        help='the day to read from (default: today). Dates written without a year are placed near it, '
                             'and a rota with no dates is put in the week after it.')
    common.add_argument('--tz', default='Europe/London', metavar='ZONE',
                        help='the time zone times are read and written in (default: Europe/London)')
    common.add_argument('--region', choices=REGIONS, default='england-wales',
                        help='whose bank holidays to check against (default: england-wales)')
    writing = argparse.ArgumentParser(add_help=False)
    writing.add_argument('--alarm', type=_alarm, default=60, metavar='MIN',
                         help='a reminder this many minutes before each event, or "none" (default: 60)')
    writing.add_argument('--prefix', default='', metavar='TEXT', help='text put in front of every event title, such as "Shop: "')
    mine = argparse.ArgumentParser(add_help=False)
    mine.add_argument('--me', default='', metavar='NAME',
                      help='your name as the schedules write it ("Priya" finds "Priya Shah" too): your own rows, and every '
                           'schedule that is a calendar of its own, are checked against each other for times that overlap')

    p = argparse.ArgumentParser(
        prog='python -m pencilled',
        description='Turn schedules (staff rotas, fixture lists, society term cards, lecture timetables, saved web pages '
                    'and calendar files) into checked calendar files, one per person.',
        epilog='Run "python -m pencilled COMMAND --help" for the options of each command. '
               'The reading and checking are the same as in the Pencilled in web page.')
    sub = p.add_subparsers(dest='command', metavar='COMMAND')

    sp = sub.add_parser('read', parents=[common, mine], help='show how each file was read, the calendars and the findings',
                        description='Show how each file was read, the calendars found in it and anything worth checking.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--json', action='store_true', help='print the events, findings and calendars as JSON instead')

    sp = sub.add_parser('split', parents=[common, writing], help='write one .ics per person or team, plus everyone.ics and messages.txt',
                        description='Write one calendar file per person or team (named from the calendar), everyone.ics with '
                                    'all of them together, and messages.txt with a message for each person to paste. '
                                    'Files are stamped at noon UTC on --today, so the same input on the same day gives '
                                    'the same bytes.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--out', required=True, metavar='DIR', help='the folder to write to (made if it does not exist)')
    sp.add_argument('--join-repeats', action='store_true', help='write events that repeat weekly as one repeating event')

    sp = sub.add_parser('batch', parents=[common, writing], help='merge a folder of schedules per person, with a report',
                        description='Read every schedule in a folder (all the weekly rotas of a term, say), merge each '
                                    'person\'s events across the files in date order, and write one .ics per person '
                                    'covering the whole period, plus report.html. When the same event appears in two '
                                    'files the later file wins.')
    sp.add_argument('folder', metavar='FOLDER', help=FOLDER_HELP)
    sp.add_argument('--out', required=True, metavar='DIR', help='the folder to write to')
    sp.add_argument('--join-repeats', action='store_true', help='write events that repeat weekly as one repeating event')
    sp.add_argument('--order', choices=['name', 'mtime'], default='name',
                    help='which files count as later: by name, with numbers in order (week 2 before week 10), '
                         'or by when they were last changed (default: name)')
    sp.add_argument('--replace-covered', action='store_true',
                    help='let a later file replace everything earlier files said about the days it covers; use this '
                         'when the folder holds revised versions of the same week, so a dropped shift is dropped')

    sp = sub.add_parser('publish', parents=[common, writing], help='keep a folder of subscribed calendar feeds up to date',
                        description='Keep a living calendar feed: DIR holds one .ics per person and feed-state.json. '
                                    'Each run updates the files in place: changed events get a higher sequence number, '
                                    'events that have gone are sent as cancelled (and kept for 30 days after their date), '
                                    'and changes.txt says what changed for each person. People subscribe to their file '
                                    'once, on a shared drive or a web folder, and every run updates their calendar '
                                    'without duplicates.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--feed', required=True, metavar='DIR', help='the feed folder')

    sp = sub.add_parser('hours', parents=[common], help='count hours from schedules or calendar files',
                        description='Count hours from one or more schedules or calendar files, by calendar, title, '
                                    'category or place, week by week, month by month or in total.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--by', choices=['calendar', 'title', 'category', 'location'], default='calendar', help='how to group (default: calendar)')
    sp.add_argument('--period', choices=['week', 'month', 'total'], default='week', help='the columns (default: week)')
    sp.add_argument('--from', dest='day_from', type=_date, metavar='YYYY-MM-DD', help='leave out events before this day')
    sp.add_argument('--to', dest='day_to', type=_date, metavar='YYYY-MM-DD', help='leave out events after this day')
    sp.add_argument('--rule', action='append', type=_rule, default=[], metavar='"MATCH=GROUP"',
                    help='put events whose title, place, category or notes contain MATCH into GROUP; give it more than once')
    sp.add_argument('--all-day-hours', type=float, metavar='H', help='count each all-day event as this many hours (default: leave them out)')
    sp.add_argument('--count-leave', action='store_true', help='with --all-day-hours, count holiday and sick days too')
    sp.add_argument('--csv', metavar='OUT', help='also write the table as CSV')
    sp.add_argument('--html', metavar='OUT', help='also write a report page')

    sp = sub.add_parser('check', parents=[common, mine], help='print the findings, with an exit status for scripts',
                        description='Print the findings. Exit status: 0 when there is nothing to fix or check, 1 when '
                                    'something needs checking (or anything at all, with --strict), 2 when something '
                                    'needs fixing or a file could not be read.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--strict', action='store_true', help='notes count too')

    sp = sub.add_parser('watch', parents=[common, writing], help='split each schedule that arrives in a folder',
                        description='Watch a folder. Whenever a schedule file is added or changed (going by its size and '
                                    'the time it was changed), split it into DIR/<file name>/. What has been done is '
                                    'remembered in DIR, so a restart only does the new work.')
    sp.add_argument('folder', metavar='FOLDER', help=FOLDER_HELP)
    sp.add_argument('--out', required=True, metavar='DIR', help='the folder to write to')
    sp.add_argument('--interval', type=_seconds, default=5.0, metavar='SECONDS', help='how often to look (default: 5)')
    sp.add_argument('--once', action='store_true', help='deal with what is there now and stop')
    sp.add_argument('--join-repeats', action='store_true', help='write events that repeat weekly as one repeating event')

    sp = sub.add_parser('rota', parents=[common], help='write the rota back out as a spreadsheet, as checked',
                        description='Write the first rota among the files (people down the side and days across, or the '
                                    'other way round) back out as a spreadsheet: one row per person, one column per day, '
                                    'the code where the times still match the key, the times where they do not, the leave '
                                    'word for leave, and the hours. Up to 35 days are shown, from the first day of the rota '
                                    'or from --from.')
    sp.add_argument('files', nargs='+', metavar='FILE', help=FILES_HELP)
    sp.add_argument('--out', metavar='OUT.xlsx', help='write the rota as an .xlsx workbook')
    sp.add_argument('--csv', metavar='OUT.csv', help='write the rota as CSV')
    sp.add_argument('--title', metavar='TEXT',
                    help='the line above the table (default: the rota\'s own heading and the day it was checked); "" for none')
    sp.add_argument('--from', dest='day_from', type=_date, metavar='YYYY-MM-DD', help='the first day to show')
    sp.add_argument('--to', dest='day_to', type=_date, metavar='YYYY-MM-DD', help='the last day to show')
    return p


# --- printing -------------------------------------------------------------------------------
def _wrap(text, indent):
    return textwrap.fill(text, width=100, initial_indent=indent, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)


def print_findings(findings, out):
    if not findings:
        out.write('Nothing to fix or check.\n')
        return
    counts = {'fix': 0, 'check': 0, 'note': 0}
    for f in findings:
        counts[f['level']] = counts.get(f['level'], 0) + 1
    bits = []
    if counts['fix']:
        bits.append('%d to fix' % counts['fix'])
    if counts['check']:
        bits.append('%d to check' % counts['check'])
    if counts['note']:
        bits.append(core.plural(counts['note'], 'note'))
    out.write('Findings (%s)\n' % ', '.join(bits))
    for f in jobs.sorted_findings(findings):
        out.write('  %-6s %s\n' % (f['level'], f['title']))
        out.write(_wrap(f['detail'], ' ' * 9) + '\n')


def print_sources(st, built, missing, out):
    for p, msg in missing:
        out.write('%s\n  could not be opened: %s\n' % (p, msg))
    for s in st['sources']:
        name = s['name'] + (' (in %s)' % s['fromZip'] if s.get('fromZip') else '')
        out.write(name + '\n')
        if s.get('kind') == 'error':
            out.write(_wrap('not read: ' + (s.get('error') or ''), '  ') + '\n')
            continue
        if s.get('role') == 'previous':
            out.write('  kept as the previous version\n')
            continue
        r = built['per'].get(s['id']) or {'layout': 'none', 'events': []}
        how = s.get('how') or s.get('kind')
        extra = ''
        if r.get('table') and r['table'].get('name') and len(s.get('tables') or []) > 1:
            extra = ', table "%s"' % r['table']['name']
        enc = (', ' + s['encoding']) if s.get('encoding') and s['encoding'] != 'UTF-8' else ''
        out.write('  %s%s%s, read as %s: %s\n' % (how, enc, extra, jobs.LAYOUT_WORDS.get(r['layout'], r['layout']),
                                                  core.plural(len(r['events']), 'event')))


def print_calendars(calendars, out):
    cals = [c for c in calendars if c['count']]
    if not cals:
        out.write('No calendars: nothing was read as an event.\n')
        return
    out.write('Calendars\n')
    width = min(30, max(len(c['name']) for c in cals))
    for c in cals:
        out.write('  %-*s  %s\n' % (width, c['name'], jobs.describe_calendar(c)))


# --- the commands -----------------------------------------------------------------------------
def _settings(args):
    if not zones.zone_ok(args.tz):
        raise UsageError('Unknown time zone "%s". Use a name such as Europe/London or America/New_York.' % args.tz)
    today = args.today if args.today is not None else jobs.today_day()
    return today


SAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'samples', 'rota-w-c-4-jan-2027.xlsx')


def none_opened(missing):
    """The error when no file named on the command line could be opened, naming each one."""
    if len(missing) == 1:
        p, msg = missing[0]
        text = ('There is no file called "%s" in %s.' % (os.path.basename(p), os.path.dirname(os.path.abspath(p)))
                if not os.path.lexists(p) else 'Could not open "%s": %s.' % (p, msg))
    else:
        text = 'None of the files could be opened:\n' + '\n'.join('  %s: %s' % (p, msg) for p, msg in missing)
    if any(not os.path.lexists(p) for p, _ in missing) and os.path.isfile(SAMPLE):
        try:
            sample = os.path.relpath(SAMPLE)
        except ValueError:  # another drive, on Windows
            sample = SAMPLE
        if sample.startswith(os.pardir):
            sample = SAMPLE
        text += ('\nCheck the name and the folder. The examples in the README stand for your own files; to try a '
                 'command first, give it a sample, such as: python -m pencilled read ' + sample)
    return text


def _state_for(args, files):
    today = _settings(args)
    st = jobs.make_state(today, args.tz, args.region, getattr(args, 'alarm', 60), getattr(args, 'prefix', ''),
                         getattr(args, 'join_repeats', False))
    st['settings']['me'] = (getattr(args, 'me', '') or '').strip()
    missing = jobs.add_files(st, files)
    if missing and len(missing) == len(files):
        raise UsageError(none_opened(missing))
    return st, missing


def print_mine(st, built, out):
    """Which calendars count as yours with --me, so a clash that was not found can be explained."""
    me = st['settings'].get('me')
    if not me:
        return
    from . import checks
    names = list(dict.fromkeys(e['calendar'] for e in checks.my_events(built['events'], me)))
    if names:
        out.write(_wrap('Yours (--me %s): %s.' % (me, ', '.join(names)), '') + '\n\n')
    else:
        out.write(_wrap('Yours (--me %s): nothing. No calendar is called that, and every schedule has more than one '
                        'calendar in it.' % me, '') + '\n\n')


def cmd_read(args, out):
    st, missing = _state_for(args, args.files)
    built = session.build(st)
    if args.json:
        out.write(json_stringify({'events': built['events'], 'findings': built['findings'], 'calendars': built['calendars']}, 1) + '\n')
        return 0
    out.write('Times in %s; reading from %s.\n\n' % (args.tz, core.long_date(st['settings']['ref'])))
    print_sources(st, built, missing, out)
    out.write('\n')
    print_calendars(built['calendars'], out)
    out.write('\n')
    print_mine(st, built, out)
    print_findings(built['findings'], out)
    return 2 if missing else 0


def cmd_split(args, out):
    st, missing = _state_for(args, args.files)
    built = session.build(st)
    written = jobs.split(st, args.out, built)
    for p, msg in missing:
        out.write('skipped %s: %s\n' % (p, msg))
    for name, what in jobs.unreadable(st):
        out.write('skipped %s: %s\n' % (name, what))
    for fn, what in written:
        out.write('wrote %s (%s)\n' % (os.path.join(args.out, fn), what))
    n = len(built['findings'])
    if n:
        out.write('%s: run "check" on the same files to see %s.\n' % (core.plural(n, 'finding'), 'it' if n == 1 else 'them'))
    return 2 if missing else 0


def cmd_batch(args, out):
    today = _settings(args)
    if not os.path.isdir(args.folder):
        raise UsageError('There is no folder called "%s".' % args.folder)
    res = jobs.batch(args.folder, args.out, today, args.tz, args.region, args.alarm, args.prefix, args.join_repeats, args.order,
                     args.replace_covered)
    if not res['files']:
        out.write('No schedule files in %s.\n' % args.folder)
    else:
        out.write('Read %s, in this order:\n' % core.plural(len(res['files']), 'file'))
        for p in res['files']:
            out.write('  %s\n' % os.path.basename(p))
    for name, what in jobs.unreadable(res['state'], res['missing']):
        out.write('skipped %s: %s\n' % (name, what))
    if res['built']['replaced']:
        out.write('%s replaced by a later file.\n' % core.plural(res['built']['replaced'], 'event'))
    for fn, what in res['written']:
        out.write('wrote %s (%s)\n' % (os.path.join(args.out, fn), what))
    return 0


def cmd_publish(args, out):
    from . import feed
    today = _settings(args)
    res = feed.publish(args.files, args.feed, today, args.tz, args.region, args.alarm, args.prefix)
    if res.get('refused'):
        if res['missing'] and len(res['missing']) == len(args.files):
            raise UsageError(none_opened(res['missing']) + '\nNothing was published.')
        raise UsageError('Nothing was published, because '
                         + '; '.join('%s could not be read (%s)' % (name, what) for name, what in res['refused'])
                         + '. Publishing without it would cancel its entries for everyone who subscribes. '
                         'Fix the file, or leave it off the command.')
    for name, fn, c in res['calendars']:
        bits = ['%d new' % c['new'], '%d changed' % c['changed'], '%d cancelled' % c['cancelled'], '%d unchanged' % c['unchanged']]
        if c['dropped']:
            bits.append(core.plural(c['dropped'], 'old cancellation') + ' dropped')
        out.write('updated %s (%s: %s)\n' % (os.path.join(args.feed, fn), name, ', '.join(bits)))
    out.write('wrote %s\n' % os.path.join(args.feed, 'changes.txt'))
    out.write('wrote %s\n' % os.path.join(args.feed, 'feed-state.json'))
    return 0


def _hours_table(summary, out):
    labels = [p['label'] for p in summary['periods']]
    head = ['Group'] + labels + ['Total', 'Events']
    rows = [[r['group']] + [report.hours2(c) or '-' for c in r['cells']] + [report.hours2(r['total']) or '0.00', str(r['count'])]
            for r in summary['rows']]
    rows.append(['Total'] + [report.hours2(t) or '-' for t in summary['totals']] + [report.hours2(summary['grand']) or '0.00', str(summary['counted'])])
    widths = [max(len(x[i]) for x in [head] + rows) for i in range(len(head))]
    widths[0] = min(widths[0], 40)

    def line(cells):
        first = cells[0][:40]
        return '  '.join([first.ljust(widths[0])] + [c.rjust(widths[i + 1]) for i, c in enumerate(cells[1:])]).rstrip()
    out.write(line(head) + '\n')
    out.write('  '.join('-' * w for w in widths) + '\n')
    for r in rows[:-1]:
        out.write(line(r) + '\n')
    out.write('  '.join('-' * w for w in widths) + '\n')
    out.write(line(rows[-1]) + '\n')


def cmd_hours(args, out):
    from . import changes
    st, missing = _state_for(args, args.files)
    adm = int(round(args.all_day_hours * 60)) if args.all_day_hours else None
    built, summary = jobs.hours(st, args.by, args.period, args.day_from, args.day_to, args.rule, adm, args.count_leave)
    for p, msg in missing:
        out.write('skipped %s: %s\n' % (p, msg))
    for name, what in jobs.unreadable(st):
        out.write('skipped %s: %s\n' % (name, what))
    if not summary['rows']:
        out.write('No hours to count in these files.\n')
    else:
        _hours_table(summary, out)
    if summary['skippedAllDay']:
        out.write('%s left out (use --all-day-hours to count them).\n' % core.plural(summary['skippedAllDay'], 'all-day event'))
    if args.csv:
        jobs.write_text(args.csv, changes.hours_csv(summary))
        out.write('wrote %s\n' % args.csv)
    if args.html:
        note = ''
        if args.day_from is not None or args.day_to is not None:
            note = 'Events from %s to %s.' % (core.short_date(args.day_from, True) if args.day_from is not None else 'the start',
                                              core.short_date(args.day_to, True) if args.day_to is not None else 'the end')
        names = ', '.join(os.path.basename(f) for f in args.files)
        jobs.write_text(args.html, report.hours_report(summary, 'Hours from ' + names, note))
        out.write('wrote %s\n' % args.html)
    # a file that could not be opened or read leaves its hours out, which a script should hear about
    return 2 if jobs.unreadable(st, missing) else 0


def cmd_check(args, out):
    st, missing = _state_for(args, args.files)
    built = session.build(st)
    bad = jobs.unreadable(st, missing)
    for name, why in bad:
        out.write('could not read %s: %s\n' % (name, why))
    if bad and not any(s.get('kind') != 'error' for s in st['sources']):
        out.write('Nothing was checked: none of the files could be read.\n')
    elif bad and not built['findings']:
        out.write('Nothing to fix or check in the files that could be read.\n')
    else:
        print_findings(built['findings'], out)
    levels = {f['level'] for f in built['findings']}
    if bad or 'fix' in levels:
        return 2
    if 'check' in levels or (args.strict and built['findings']):
        return 1
    return 0


def cmd_rota(args, out):
    if not args.out and not args.csv:
        raise UsageError('Say where to write the rota: --out rota.xlsx, --csv rota.csv, or both.')
    st, missing = _state_for(args, args.files)
    built = session.build(st)
    sheet, src = jobs.rota(st, built, args.title, args.day_from, args.day_to)
    for p, msg in missing:
        out.write('skipped %s: %s\n' % (p, msg))
    for name, what in jobs.unreadable(st):
        out.write('skipped %s: %s\n' % (name, what))
    if not sheet:
        raise UsageError('None of these files is a rota with people and days: "rota" writes one of those back out. '
                         'Run "read" on them to see how each was read.')
    grid = sheet.pop('grid')
    days = grid['days']
    what = '%s, %s' % (core.plural(len(grid['rows']), 'person', 'people'),
                       (core.short_date(days[0]) + ' to ' + core.short_date(days[-1], True)) if days else 'no days')
    if args.out:
        jobs.write_bytes(args.out, output.to_xlsx([sheet]))
        out.write('wrote %s (%s, from %s)\n' % (args.out, what, src['name']))
    if args.csv:
        jobs.write_text(args.csv, output.to_csv(sheet['rows']))
        out.write('wrote %s (%s, from %s)\n' % (args.csv, what, src['name']))
    n = len(built['findings'])
    if n:
        out.write('%s: run "check" on the same files to see %s.\n' % (core.plural(n, 'finding'), 'it' if n == 1 else 'them'))
    return 2 if missing else 0


def _signature(path):
    st = os.stat(path)
    return [st.st_mtime_ns, st.st_size]


def watch_scan(args, today, seen, pending, out, settle):
    """One look at the folder.

    seen: {file name: {'sig': [mtime_ns, size], 'dir': folder, 'files': [names written]}} for files done;
    pending: {file name: signature} for files seen changing once, waiting to settle.
    Returns how many files were dealt with.
    """
    done = 0
    present = {os.path.basename(p): p for p in jobs.schedule_files(args.folder)}
    for name in sorted(set(seen) - set(present)):
        out.write('%s was removed; its files in %s are left as they were.\n' % (name, seen[name].get('dir', '')))
        del seen[name]
    for name, p in sorted(present.items(), key=lambda kv: jobs._natural_key(kv[0])):
        try:
            sig = _signature(p)
        except OSError:
            continue
        if name in seen and seen[name].get('sig') == sig:
            pending.pop(name, None)
            continue
        if settle and pending.get(name) != sig:
            # wait one more look until the file has stopped changing (it may still be copying in)
            pending[name] = sig
            continue
        pending.pop(name, None)
        what = 'changed' if name in seen else 'new'
        st = jobs.make_state(today, args.tz, args.region, args.alarm, args.prefix, args.join_repeats)
        missing = jobs.add_files(st, [p])
        dest = os.path.join(args.out, core.stem(name) or name)
        bad = jobs.unreadable(st, missing)
        written = []
        if bad and not any(s.get('kind') != 'error' for s in st['sources']):
            out.write('%s (%s) could not be read: %s\n' % (name, what, bad[0][1]))
        else:
            built = session.build(st)
            written = [fn for fn, _ in jobs.split(st, dest, built)]
            # calendars that were in the last version of this file but are not now
            for old in (seen.get(name) or {}).get('files', []):
                if old not in written and os.path.isfile(os.path.join(dest, old)):
                    os.remove(os.path.join(dest, old))
            n = len([e for e in built['events'] if e.get('status') != 'CANCELLED'])
            out.write('%s (%s): %s, wrote %s to %s\n' % (name, what, core.plural(n, 'event'), core.plural(len(written), 'file'), dest))
        seen[name] = {'sig': sig, 'dir': dest, 'files': written}
        done += 1
    return done


def cmd_watch(args, out):
    today = _settings(args)
    if not os.path.isdir(args.folder):
        raise UsageError('There is no folder called "%s".' % args.folder)
    os.makedirs(args.out, exist_ok=True)
    state_path = os.path.join(args.out, WATCH_STATE)
    seen = {}
    if os.path.exists(state_path):
        try:
            with open(state_path, encoding='utf-8') as f:
                seen = {k: v for k, v in json.load(f).get('files', {}).items() if isinstance(v, dict)}
        except (OSError, ValueError, AttributeError):
            seen = {}
    pending = {}

    def save():
        jobs.write_text(state_path + '.tmp', json.dumps({'app': 'pencilled-in-watch', 'folder': os.path.abspath(args.folder),
                                                         'files': seen}, indent=1) + '\n')
        os.replace(state_path + '.tmp', state_path)
    if args.once:
        n = watch_scan(args, today, seen, pending, out, settle=False)
        save()
        if not n:
            out.write('Nothing new in %s.\n' % args.folder)
        return 0
    out.write('Watching %s every %g seconds; press Ctrl+C to stop.\n' % (args.folder, args.interval))
    out.flush()

    def stop(signum, frame):
        raise KeyboardInterrupt
    try:
        signal.signal(signal.SIGTERM, stop)
    except (ValueError, AttributeError):  # not in the main thread, or no SIGTERM here
        pass
    try:
        while True:
            day = args.today if args.today is not None else jobs.today_day()
            if watch_scan(args, day, seen, pending, out, settle=True):
                save()
            out.flush()
            if getattr(out, 'broken', False):  # nobody is reading any more ("watch ... | head")
                save()
                return 0
            time.sleep(args.interval)
    except KeyboardInterrupt:
        save()
        out.write('Stopped.\n')
    return 0


COMMANDS = {'read': cmd_read, 'split': cmd_split, 'batch': cmd_batch, 'publish': cmd_publish, 'hours': cmd_hours,
            'check': cmd_check, 'watch': cmd_watch, 'rota': cmd_rota}


class QuietOut:
    """Standard output that goes quiet when the reader goes away ("... | head"): the rest of the
    output is dropped and the command finishes with the status it would have had."""

    def __init__(self, stream):
        self.stream = stream
        self.broken = False

    def write(self, text):
        if not self.broken:
            try:
                self.stream.write(text)
            except BrokenPipeError:
                self.broken = True
        return len(text)

    def flush(self):
        if not self.broken:
            try:
                self.stream.flush()
            except BrokenPipeError:
                self.broken = True

    def __getattr__(self, name):  # encoding, isatty and the rest, as the stream has them
        return getattr(self.stream, name)


def _silence_stdout():
    """Point standard output at the null device, so nothing more is written to the closed pipe
    (not even Python's last flush on the way out)."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        os.close(devnull)
    except (OSError, ValueError, AttributeError):
        pass


def main(argv=None, out=None):
    own = out is None
    quiet = QuietOut(sys.stdout if own else out)
    saved = sys.stdout
    if own:
        sys.stdout = quiet  # argparse writes --help and --version here
    try:
        return _run(argv, quiet)
    finally:
        if own:
            quiet.flush()
            sys.stdout = saved
            if quiet.broken:
                _silence_stdout()


def _run(argv, out):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.print_help(out)
        return 2
    try:
        return COMMANDS[args.command](args, out)
    except UsageError as err:
        sys.stderr.write('pencilled: %s\n' % err)
        return 2
    except BrokenPipeError:
        return 0
    except OSError as err:
        sys.stderr.write('pencilled: %s: %s\n' % (getattr(err, 'filename', '') or '', err.strerror or err))
        return 2
