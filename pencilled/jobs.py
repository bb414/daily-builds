"""The jobs behind the command-line tool: reading files into a session,
writing one calendar per person, and merging a folder of schedules.

These sit on top of the ported model and add nothing to it: every event,
finding and file still comes from the same functions the browser app uses.
"""

import datetime
import functools
import os
import re

from . import changes, checks, core, output, session
from .jscompat import err_message, jslen

LAYOUT_WORDS = {
    'grid-people': 'a rota with people down the side and days across',
    'grid-dates': 'a rota with days down the side and people across',
    'list': 'one event per row',
    'timetable': 'a timetable with times down the side and weekdays across',
    'lines': 'one event per line (a fixture list, say)',
    'calendar': 'calendar entries',
    'none': 'nothing it recognised',
}
LEVEL_ORDER = {'fix': 0, 'check': 1, 'note': 2}


def day_from_iso(text):
    """'2027-01-04' -> a day number. Raises ValueError for anything else."""
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})\Z', text or '')
    if not m or not core.valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))):
        raise ValueError('Dates are written YYYY-MM-DD, for example 2027-01-04; "%s" is not one.' % text)
    return core.day_num(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def today_day():
    d = datetime.date.today()
    return core.day_num(d.year, d.month, d.day)


def noon_utc(day):
    """The DTSTAMP the tool writes: noon UTC on the reference day, so the same
    input on the same day gives the same bytes."""
    return day * 86400000 + 12 * 3600000


def make_state(today, tz='Europe/London', region='england-wales', alarm=60, prefix='', join=False):
    st = session.new_state(today)
    st['settings'].update({'tz': tz, 'region': region, 'alarm': alarm, 'titlePrefix': prefix or '', 'join': bool(join)})
    return st


def open_problem(path, err):
    """Why a file named on the command line could not be opened, in words that say where it was looked for."""
    if isinstance(err, FileNotFoundError):
        return 'there is no such file in ' + (os.path.dirname(os.path.abspath(path)) or os.sep)
    if isinstance(err, IsADirectoryError):
        return 'it is a folder, not a file (name the files in it, or use batch or watch for a whole folder)'
    if isinstance(err, PermissionError):
        return 'you are not allowed to read it'
    return err.strerror or str(err)


def add_files(st, paths):
    """Read files into the state. Returns [(path, message)] for files that could not be opened."""
    missing = []
    for p in paths:
        try:
            with open(p, 'rb') as f:
                data = f.read()
        except OSError as err:
            missing.append((p, open_problem(p, err)))
            continue
        for s in session.sources_from_file(st, os.path.basename(p), data):
            s['path'] = p
            st['sources'].append(s)
    return missing


def unreadable(st, missing=()):
    """[(name, reason)] for files that could not be opened or read as anything."""
    out = [(os.path.basename(p), msg) for p, msg in missing]
    for s in st['sources']:
        if s.get('kind') == 'error':
            name = s['name'] + (' (in %s)' % s['fromZip'] if s.get('fromZip') else '')
            out.append((name, s.get('error') or 'could not be read'))
    return out


def events_by_calendar(events):
    groups = {}
    for e in events:
        groups.setdefault(e['calendar'], []).append(e)
    return groups


def unique_names(names, taken=()):
    """A file stem per calendar from the model's slug(), with -2, -3 added on a clash."""
    used = set(taken)
    out = {}
    for n in names:
        base = core.slug(n)
        stem_ = base
        k = 2
        while stem_ in used:
            stem_ = '%s-%d' % (base, k)
            k += 1
        used.add(stem_)
        out[n] = stem_
    return out


def write_text(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def write_bytes(path, data):
    with open(path, 'wb') as f:
        f.write(data)


def describe_calendar(cal):
    """'5 events, 4 shifts, 32 hours, Mon 4 Jan to Fri 8 Jan'."""
    bits = [core.plural(cal['count'], 'event')]
    if cal['shifts']:
        bits.append(core.plural(cal['shifts'], 'shift') + ', ' + core.hours_text(cal['minutes']))
    if cal['count']:
        bits.append(core.short_date(cal['first'], True) if cal['first'] == cal['last']
                    else core.short_date(cal['first']) + ' to ' + core.short_date(cal['last'], True))
    return ', '.join(bits)


def split(st, out_dir, built=None):
    """One .ics per calendar, everyone.ics and messages.txt. Returns [(file name, summary)]."""
    built = built or session.build(st)
    s = st['settings']
    now = noon_utc(s['ref'])
    os.makedirs(out_dir, exist_ok=True)
    groups = events_by_calendar(built['events'])
    cals = [c for c in built['calendars'] if c['count']]
    stems = unique_names([c['name'] for c in cals], taken={'everyone', 'messages'})
    written = []
    messages = []
    for c in cals:
        evs = groups.get(c['name'], [])
        fn = stems[c['name']] + '.ics'
        write_text(os.path.join(out_dir, fn), output.to_ics(evs, {
            'name': c['name'], 'tz': s['tz'], 'now': now, 'alarm': s['alarm'], 'titlePrefix': s['titlePrefix'],
            'join': s['join'], 'series': s['series'], 'describeSource': True}))
        written.append((fn, c['name'] + ': ' + describe_calendar(c)))
        messages.append('To ' + c['name'] + ' (attach ' + fn + ')\n\n' + output.person_message(c['name'], evs, {'tz': s['tz']}))
    live = [e for e in built['events'] if e.get('status') != 'CANCELLED']
    write_text(os.path.join(out_dir, 'everyone.ics'), output.to_ics(built['events'], {
        'name': 'Everyone', 'tz': s['tz'], 'now': now, 'alarm': s['alarm'], 'titlePrefix': s['titlePrefix'],
        'join': s['join'], 'series': s['series'], 'withName': True, 'describeSource': True}))
    written.append(('everyone.ics', 'everyone together: ' + core.plural(len(live), 'event') + ' in '
                    + core.plural(len(cals), 'calendar')))
    sep = '\n\n' + '-' * 60 + '\n\n'
    write_text(os.path.join(out_dir, 'messages.txt'), sep.join(messages) + '\n' if messages else 'Nothing to send.\n')
    written.append(('messages.txt', core.plural(len(messages), 'message') + ' to paste into an email or a chat'))
    return written


# --- a folder of schedules --------------------------------------------------------------------
def _natural_key(name):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', name)]


def schedule_files(folder, order='name'):
    """The schedule files in a folder (by extension), in the order later files win."""
    names = []
    for n in os.listdir(folder):
        p = os.path.join(folder, n)
        if os.path.isfile(p) and not n.startswith('.') and core.file_ext(n) in session.SHEET_EXT and core.file_ext(n) != 'json':
            names.append(p)
    if order == 'mtime':
        names.sort(key=lambda p: (os.stat(p).st_mtime_ns, _natural_key(os.path.basename(p))))
    else:
        names.sort(key=lambda p: _natural_key(os.path.basename(p)))
    return names


def merge_sources(st, replace_covered=False):
    """Read every source in the state and merge the events per person.

    Sources are taken in the order they were added; when the same calendar
    and key appear in two of them the later one wins. With replace_covered,
    a later source also replaces everything an earlier source said about the
    days it covers (from its first date to its last), when the two share at
    least one calendar: a revised rota then drops the shifts it no longer
    has, while a fixture list in the same folder is left alone. Returns a build-like
    {'events', 'findings', 'calendars', 'per', 'replaced'}.
    """
    settings = st['settings']
    per, issues, names = {}, [], {}
    merged = {}
    from_src = {}
    cals_of = {}
    order = []
    replaced = 0
    for src in st['sources']:
        names[src['id']] = src['name']
        if src.get('excluded') or src.get('role') == 'previous':
            continue
        try:
            r = session.read_source(src, settings)
        except Exception as err:
            r = {'layout': 'none', 'events': [], 'issues': [{'type': 'unread', 'text': src['name'], 'reason': err_message(err)}], 'cells': {}}
        per[src['id']] = r
        for i in r['issues']:
            it = {'sourceId': src['id']}
            it.update(i)
            issues.append(it)
        if replace_covered and r['events']:
            # the days a source covers include the dates in its headings, so a day marked "off" counts
            days = [e['day'] for e in r['events']]
            days += [c['day'] for c in (r.get('cells') or {}).values() if isinstance(c, dict) and c.get('day') is not None]
            lo, hi = min(days), max(days)
            mine = {e['calendar'] for e in r['events']}
            overlapping = {sid for sid, cals in cals_of.items() if cals & mine}
            for k in [k for k in order if k in merged and from_src[k] in overlapping and lo <= merged[k]['day'] <= hi]:
                del merged[k]
                replaced += 1
            order = [k for k in order if k in merged]
        cals_of[src['id']] = {e['calendar'] for e in r['events']}
        for e in r['events']:
            k = (e['calendar'], e['key'])
            if k in merged:
                replaced += 1
            else:
                order.append(k)
            merged[k] = e
            from_src[k] = src['id']
    events = [merged[k] for k in order]
    events.sort(key=functools.cmp_to_key(lambda a, b: (a['day'] - b['day']) or ((a.get('start') or 0) - (b.get('start') or 0))))
    findings = checks.run_checks(events, issues, {'tz': settings['tz'], 'ref': settings['ref'], 'restHours': settings['restHours'],
                                                  'region': settings['region'], 'sources': names, 'me': settings.get('me')})
    return {'events': events, 'findings': findings, 'calendars': session.summarise_calendars(events, settings['tz']),
            'per': per, 'replaced': replaced}


def batch(folder, out_dir, today, tz='Europe/London', region='england-wales', alarm=60, prefix='', join=False, order='name',
          replace_covered=False):
    """Read a folder of schedules, write one .ics per person and report.html."""
    from . import report
    files = schedule_files(folder, order)
    st = make_state(today, tz, region, alarm, prefix, join)
    missing = add_files(st, files)
    built = merge_sources(st, replace_covered)
    built['calendars'].sort(key=lambda c: _natural_key(c['name']))
    s = st['settings']
    now = noon_utc(today)
    os.makedirs(out_dir, exist_ok=True)
    groups = events_by_calendar(built['events'])
    cals = [c for c in built['calendars'] if c['count']]
    stems = unique_names([c['name'] for c in cals], taken={'report'})
    written = []
    for c in cals:
        fn = stems[c['name']] + '.ics'
        write_text(os.path.join(out_dir, fn), output.to_ics(groups[c['name']], {
            'name': c['name'], 'tz': tz, 'now': now, 'alarm': s['alarm'], 'titlePrefix': s['titlePrefix'], 'join': s['join'],
            'series': s['series'], 'describeSource': True}))
        written.append((fn, c['name'] + ': ' + describe_calendar(c)))
    html = report.batch_report(st, built, files, stems, unreadable(st, missing))
    write_text(os.path.join(out_dir, 'report.html'), html)
    written.append(('report.html', 'the report: ' + core.plural(len(cals), 'person', 'people') + ', '
                    + core.plural(len(built['findings']), 'finding')))
    return {'files': files, 'written': written, 'built': built, 'state': st, 'missing': missing}


def hours(st, by='calendar', period='week', day_from=None, day_to=None, rules=None, all_day_minutes=None, count_leave=False):
    built = session.build(st)
    opts = {'tz': st['settings']['tz'], 'by': by, 'period': period, 'rules': rules or []}
    if day_from is not None:
        opts['from'] = day_from
    if day_to is not None:
        opts['to'] = day_to
    if all_day_minutes:
        opts['allDayMinutes'] = all_day_minutes
    if count_leave:
        opts['countLeave'] = True
    return built, changes.hours_summary(built['events'], opts)


# --- the rota back out, with every fix in it ---------------------------------------------------
def series_label(st, built):
    """What the schedules are called, as the web page's title for them: the heading of a rota,
    the one calendar of a list, or the file name."""
    src = next((s for s in st['sources'] if s.get('role') != 'previous' and s.get('kind') != 'error'), None)
    if not src:
        return 'Calendars'
    r = built['per'].get(src['id'])
    if r and r.get('cells') and r['layout'] in ('grid-people', 'grid-dates'):
        keys = [k for k, c in r['cells'].items() if isinstance(c, dict) and c.get('role') == 'title']
        tables = src.get('tables') or []
        ti = src.get('tableIndex') or 0
        t = tables[ti] if 0 <= ti < len(tables) else None
        if keys and t:
            rr, cc = (int(x) for x in str(keys[0]).split(','))
            row = t['rows'][rr] if rr < len(t['rows']) else None
            text = row[cc]['text'] if row and cc < len(row) and row[cc] else ''
            if text and jslen(text) <= 60:
                return text
    if r and r['events'] and r['layout'] in ('lines', 'list', 'timetable', 'calendar'):
        if len({e['calendar'] for e in r['events']}) == 1:
            return r['events'][0]['calendar']
    return session.calendar_name_for(src)


def rota_source(st, built):
    """The first schedule read as a rota (people down the side and days across, or the other way round)."""
    return next((s for s in st['sources'] if s.get('role') != 'previous' and built['per'].get(s['id'])
                 and built['per'][s['id']]['layout'] in ('grid-people', 'grid-dates')), None)


def rota(st, built, title=None, day_from=None, day_to=None):
    """The checked rota as a sheet: the rota's people in its order, its codes where the times still
    match them, and the entries added by hand. Returns (sheet, source) or (None, None)."""
    src = rota_source(st, built)
    if not src:
        return None, None
    r = built['per'][src['id']]
    evs = [e for e in built['events'] if e.get('src') and e['src'].get('sourceId') in (src['id'], 'added') and e.get('status') != 'CANCELLED']
    order = list(dict.fromkeys([e['calendar'] for e in r['events']] + [e['calendar'] for e in evs]))
    opts = {'calendars': order, 'codes': r.get('codes'), 'tz': st['settings']['tz']}
    if title is None:
        title = series_label(st, built) + ' (checked ' + core.short_date(st['settings']['ref'], True) + ')'
    if title:
        opts['title'] = title
    if day_from is not None:
        opts['from'] = day_from
    if day_to is not None:
        opts['to'] = day_to
    return output.rota_sheet(evs, opts), src


def sorted_findings(findings):
    return sorted(findings, key=lambda f: LEVEL_ORDER.get(f['level'], 3))
