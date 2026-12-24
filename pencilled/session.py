"""A working session (a port of src/model/90-session.js): the schedules you
opened, how each was read, the fixes you made, and what you sent last time.
build() runs the whole job from files to events to checks.
"""

import json

from .changes import live_only  # noqa: F401 (kept beside the session helpers)
from .checks import real_minutes, run_checks
from .core import base64_decode, base64_encode, base_name, clean, day_num, decode_text, file_ext, stem
from .extract import extract_grid, extract_lines, extract_list, extract_timetable, make_event
from .ics import ics_to_events
from .jscompat import UNDEF, JSError, err_message, jmod, js_number, js_str, json_stringify, jsslice, replace, rx, split, test, truthy
from .layout import analyse_table, find_codes, transpose
from .sheets import decode_entities, read_docx, read_html_tables, read_ods, read_pasted_text, read_xlsx
from .zipfiles import is_zip, read_zip, zip_entry


def default_settings(today=None):
    return {'tz': 'Europe/London', 'ref': today if today is not None else day_num(2027, 1, 1), 'restHours': 11,
            'region': 'england-wales', 'includeLeave': True, 'alarm': 60, 'titlePrefix': '', 'join': False, 'series': '',
            'startAtMeet': False, 'me': '', 'defaultMinutes': {'fixture': 120, 'event': 120, 'class': 60}, 'openEndMinutes': 240}


def new_state(today=None):
    return {'sources': [], 'settings': default_settings(today), 'overrides': {}, 'dismissed': {}, 'previous': None,
            'sent': None, 'hoursRules': [], 'added': [], 'nextId': 1}


SHEET_EXT = {'csv', 'tsv', 'txt', 'text', 'xlsx', 'xlsm', 'ods', 'docx', 'html', 'htm', 'ics', 'ical', 'ifb', 'vcs', 'zip', 'json',
             'tab', 'prn'}


def _next_id(state):
    i = state['nextId']
    state['nextId'] += 1
    return 's' + str(i)


def sources_from_file(state, name, data, depth=0):
    """Turn one file into one or more sources. Never raises: problems come back as a source with an error."""
    depth = depth or 0
    out = []

    def mk(o):
        s = {'id': _next_id(state), 'name': base_name(name), 'opts': {}}
        s.update(o)
        out.append(s)
        return s
    try:
        if not data:
            mk({'kind': 'error', 'error': 'The file is empty.'})
            return out
        data = bytes(data)
        if is_zip(data):
            entries = read_zip(data)
            if zip_entry(entries, 'xl/workbook.xml'):
                sheets = read_xlsx(entries)
                mk({'kind': 'sheet', 'tables': sheets, 'how': 'Excel workbook', 'bytes': data})
                return out
            if zip_entry(entries, 'content.xml') and zip_entry(entries, 'mimetype'):
                mk({'kind': 'sheet', 'tables': read_ods(entries), 'how': 'OpenDocument spreadsheet', 'bytes': data})
                return out
            if zip_entry(entries, 'word/document.xml'):
                # a Word document: its tables if they hold a schedule, otherwise its lines of text
                doc = read_docx(entries)
                lines = [ln for ln in doc['lines'] if clean(ln)]
                st = {'ref': state['settings']['ref'] if state.get('settings') else None}
                useful = []
                for t in doc['tables']:
                    an = analyse_table(t, st)
                    if an['pick'] and an['pick']['score'] >= 0.5:
                        useful.append(t)
                if useful:
                    mk({'kind': 'sheet', 'tables': useful, 'how': 'tables in a Word document', 'bytes': data, 'docLines': lines})
                elif lines:
                    mk({'kind': 'lines', 'lines': doc['lines'], 'how': 'lines of a Word document', 'bytes': data})
                else:
                    mk({'kind': 'error', 'error': 'This Word document has no tables or text with dates in it.'})
                return out
            if depth > 1:
                mk({'kind': 'error', 'error': 'A zip inside a zip inside a zip: unzip it first.'})
                return out
            inner = [e for e in entries if not test('(^|\\/)(__MACOSX|\\.)', e['name']) and file_ext(e['name']) in SHEET_EXT]
            if not inner:
                mk({'kind': 'error', 'error': 'This zip has no schedules or calendar files in it.'})
                return out
            for e in inner:
                try:
                    b = e['bytes']()
                except Exception as err:  # the JS reports err.message
                    mk({'kind': 'error', 'name': base_name(e['name']), 'error': err_message(err)})
                    continue
                for s in sources_from_file(state, e['name'], b, depth + 1):
                    s['fromZip'] = base_name(name)
                    out.append(s)
            return out
        if data[:4].decode('latin-1').startswith('%PDF'):
            mk({'kind': 'error', 'error': 'This is a PDF. Open it, select the table or the list of dates, copy it and paste it into the box here; the columns are worked out from the copied text.'})
            return out
        if len(data) >= 4 and data[0] == 0xd0 and data[1] == 0xcf and data[2] == 0x11 and data[3] == 0xe0:
            mk({'kind': 'error', 'error': 'This is an old Excel .xls file (or another old Office file). Open it and save it as .xlsx or CSV, then open that here.'})
            return out
        dec = decode_text(data)
        return out + sources_from_text(state, name, dec['text'], dec['encoding'])
    except Exception as err:
        msg = err_message(err)
        mk({'kind': 'error', 'error': msg if msg else 'This file could not be read.'})
        return out


def sources_from_text(state, name, text, encoding=''):
    ext = file_ext(name)
    s = {'id': _next_id(state), 'name': base_name(name), 'opts': {}, 'encoding': encoding or ''}
    if test('BEGIN:VCALENDAR', jsslice(text, 0, 2000), 'i'):
        s['kind'] = 'ics'
        s['text'] = text
        s['how'] = 'vCalendar 1.0 file' if test('VERSION:1\\.0', text) else 'calendar file'
        return [s]
    if test('^\\s*\\{', text) and test('"app"\\s*:\\s*"pencilled-in"', jsslice(text, 0, 400)):
        s['kind'] = 'project'
        s['text'] = text
        return [s]
    if ext in ('html', 'htm') or test('^\\s*(<!doctype html|<html)', jsslice(text, 0, 500), 'i'):
        tables = read_html_tables(text)
        if tables:
            s.update({'kind': 'sheet', 'tables': tables, 'how': 'tables in a web page', 'text': text})
            return [s]
        t = replace('<(script|style)[\\s\\S]*?<\\/\\1>', text, '', 'gi')
        t = replace('<br\\s*\\/?>|<\\/(p|div|li|tr|h\\d)>', t, '\n', 'gi')
        t = replace('<[^>]+>', t, ' ', 'g')
        s.update({'kind': 'lines', 'lines': [decode_entities(ln) for ln in t.split('\n')], 'how': 'text of a web page', 'text': text})
        return [s]
    pasted = read_pasted_text(text)
    if pasted['kind'] == 'table':
        s.update({'kind': 'sheet', 'tables': [{'name': stem(name) or 'Pasted table', 'rows': pasted['rows']}], 'how': pasted['how'], 'text': text})
        return [s]
    if pasted['kind'] == 'lines':
        s.update({'kind': 'lines', 'lines': pasted['lines'], 'how': 'lines of text', 'text': text})
        return [s]
    s['kind'] = 'error'
    s['error'] = 'There is nothing in this file.'
    return [s]


def best_table(src, settings):
    best, best_score = 0, -1
    for i, t in enumerate(src.get('tables') or []):
        if t.get('hidden'):
            continue
        an = analyse_table(t, {'ref': settings['ref']})
        sc = an['pick']['score'] + min(0.2, len(t['rows']) / 500) if an['pick'] else 0
        if sc > best_score:
            best_score, best = sc, i
    return best


def calendar_name_for(src):
    t = replace('[-_]+', stem(src['name']), ' ', 'g')
    t = replace('\\(\\d+\\)', t, ' ', 'g')
    t = replace('^(?:\\s*copy of\\s+)+', t, '', 'i')
    t = clean(replace('\\b(?:v\\d+|final|draft|revised|copy|new|latest|updated|pasted|export|exported|saved|download|downloaded|from email)\\b', t, '', 'gi'))
    return t[0].upper() + t[1:] if t else 'Calendar'


def read_source(src, settings):
    """Read one source with its own options. Returns {'layout', 'analysis', 'events', 'issues', 'cells', ...}."""
    o = src.get('opts') or {}
    base = {'ref': settings['ref'], 'includeLeave': settings.get('includeLeave'), 'defaultMinutes': settings.get('defaultMinutes'),
            'openEndMinutes': settings.get('openEndMinutes'), 'startAtMeet': settings.get('startAtMeet'),
            'calendarName': o.get('calendarName'), 'defaultCalendarName': calendar_name_for(src), 'sourceName': src.get('name'), 'order': o.get('order'),
            'weekStart': o.get('weekStart'), 'termStart': o.get('termStart'), 'termWeeks': o.get('termWeeks'),
            'codes': o.get('codes'), 'calendarBy': o.get('calendarBy'), 'homeVenue': o.get('homeVenue'), 'tz': settings.get('tz')}
    kind = src.get('kind')
    if kind in ('error', 'project'):
        return {'layout': 'none', 'events': [], 'issues': [], 'cells': {}}
    if kind == 'ics':
        r = ics_to_events(src['text'], {'tz': settings.get('tz'), 'ref': settings['ref'], 'calendarName': o.get('calendarName'),
                                        'defaultCalendarName': calendar_name_for(src)}, src['id'])
        return {'layout': 'calendar', 'events': r['events'], 'issues': r['issues'], 'cells': {}, 'calendarNames': r['calendarNames']}
    if kind == 'lines':
        r = extract_lines(src['lines'], base, src['id'])
        return {'layout': 'lines', 'events': r['events'], 'issues': r['issues'], 'cells': r['cells'], 'order': r['order']}
    if src.get('tableIndex') is None:
        src['tableIndex'] = best_table(src, settings)
    tables = src.get('tables') or []
    ti = src['tableIndex']
    table = (tables[ti] if isinstance(ti, int) and 0 <= ti < len(tables) else None) or (tables[0] if tables else None)
    # a web page's table caption names the calendar better than the file name does
    if not o.get('calendarName') and src.get('how') == 'tables in a web page' and table and table.get('name') and table['name'] != 'Table':
        base['defaultCalendarName'] = clean(split(':|\\s[\\u2013-]\\s', table['name'])[0])
    if not table or not table['rows']:
        return {'layout': 'none', 'events': [], 'issues': [{'type': 'unread', 'text': 'this sheet is empty'}], 'cells': {}}
    an = analyse_table(table, {'order': o.get('order'), 'ref': settings['ref']})
    layout = o.get('layout') or an['layout']
    # text lined up with spaces and no headings is usually a list of lines (a fixture list copied from a page)
    if not o.get('layout') and src.get('how') == 'columns lined up with spaces' and layout == 'list' and an['pick'] and an['pick']['header'] < 0:
        layout = 'lines'
    # a Word document's first line ("Open day volunteers: ...") names entries that have no title of their own
    if src.get('docLines'):
        base['titleFallback'] = jsslice(clean(split(':|\\s[\\u2013-]\\s', src['docLines'][0])[0]), 0, 60)
    if layout == 'grid-people':
        r = extract_grid(table['rows'], an, base, src['id'])
    elif layout == 'grid-dates':
        t = transpose(table['rows'])
        an2 = dict(an)
        an2['codes'] = find_codes(table['rows'])
        r = extract_grid(t, an2, base, src['id'], lambda rr, cc: {'r': cc, 'c': rr})
    elif layout == 'timetable':
        r = extract_timetable(table['rows'], an, base, src['id'])
    elif layout == 'list':
        b2 = dict(base)
        b2.update({'roles': o.get('roles'), 'header': o.get('header')})
        r = extract_list(table['rows'], an, b2, src['id'])
    elif layout == 'lines':
        lines = src.get('lines')
        if lines is None and src.get('text') and src.get('how') == 'columns lined up with spaces':
            lines = replace('\\r\\n?', src['text'], '\n', 'g').split('\n')
        if lines is None:
            lines = ['  '.join(c['text'] for c in row if c.get('text')) for row in table['rows']]
        r = extract_lines(lines, base, src['id'])
        # map line numbers back to rows
        r['cells'] = dict(r['cells'])
    else:
        # nothing recognised: try it as lines of text before giving up
        lines = ['  '.join(c['text'] for c in row if c.get('text')) for row in table['rows']]
        r = extract_lines(lines, base, src['id'])
        if r['events']:
            layout = 'lines'
        else:
            return {'layout': 'none', 'analysis': an, 'events': [], 'issues': [{'type': 'no-dates', 'text': src['name']}], 'cells': {}}
    out = {'layout': layout, 'analysis': an, 'table': table}
    out.update(r)
    return out


def apply_override(e, ov):
    if not ov:
        return e
    if ov.get('drop'):
        return None
    x = dict(e)
    if ov.get('day') is not None:
        shift = ov['day'] - e['day']
        x['day'] = ov['day']
        x['endDay'] = e['endDay'] + shift
        x['movedDay'] = True
    if ov.get('allDay') is True:
        x['allDay'] = True
        x['start'] = None
        x['end'] = None
        x['endDay'] = x['day'] + 1
        x['tentative'] = False
    elif ov.get('start') is not None:
        # a time set by hand: the entry is timed and certain from now on
        x['allDay'] = False
        x['tentative'] = False
        x['guessedEnd'] = False
        x['openEnd'] = False
        x['start'] = ov['start']
        end = ov['end'] if ov.get('end') is not None else (e['end'] if e.get('end') is not None else ov['start'] + 60)
        x['end'] = jmod(end, 1440)
        x['endDay'] = x['day'] + 1 if end <= ov['start'] else x['day']
        if x.get('status') == 'TENTATIVE':
            x['status'] = 'CONFIRMED'
    elif ov.get('end') is not None and x.get('start') is not None:
        x['end'] = ov['end']
        x['endDay'] = x['day'] + 1 if ov['end'] <= x['start'] else x['day']
        x['openEnd'] = False
    if truthy(ov.get('title')):
        x['title'] = ov['title']
    if ov.get('location') is not None:
        x['location'] = ov['location']
    if truthy(ov.get('calendar')):
        x['calendar'] = ov['calendar']
    x['fixed'] = True
    if truthy(ov.get('byHand')):
        x['byHand'] = True
    return x


# --- entries added by hand ----------------------------------------------------------------
# They live in the session (and the project file), keyed so they keep their IDs.
def _js_le(a, b):
    """a <= b as JavaScript compares numbers: undefined is NaN, null is 0."""
    if a is UNDEF or b is UNDEF:
        return False
    return (a or 0) <= (b or 0)


def added_events(state):
    out = []
    for a in state.get('added') or []:
        all_day = truthy(a.get('allDay'))
        a_end, a_start = a.get('end', UNDEF), a.get('start', UNDEF)
        if all_day:
            end = None
        elif _js_le(a_end, a_start):
            end = (a_end or 0) + 1440
        else:
            end = None if a_end is UNDEF else a_end
        ev = make_event({'id': 'added:' + js_str(a.get('n')), 'key': 'added|' + js_str(a.get('n')), 'calendar': a.get('calendar'),
                         'title': a.get('title'), 'day': a.get('day'), 'start': None if all_day else a.get('start'), 'end': end,
                         'allDay': all_day, 'location': a.get('location'), 'notes': a.get('notes'), 'kind': a.get('kind') or 'event',
                         'src': {'sourceId': 'added', 'text': 'added by hand'}})
        ev['byHand'] = True
        out.append(ev)
    return out


def add_event(state, a):
    state['added'] = state.get('added') or []
    # numbers are never reused, so a fix made to a removed entry cannot land on a new one
    n = max([state.get('addedNext') or 1, 1] + [x['n'] + 1 for x in state['added']])
    state['addedNext'] = n + 1
    item = {'n': n}
    item.update(a)
    state['added'].append(item)
    return 'added:' + js_str(n)


def remove_added(state, eid):
    state['added'] = [a for a in (state.get('added') or []) if 'added:' + js_str(a.get('n')) != eid]


def edit_event(state, built, eid, changes):
    k = key_of_id(built, eid)
    if not k:
        return
    if k.startswith('added#'):
        a = next((x for x in (state.get('added') or []) if 'added:' + js_str(x.get('n')) == eid), None)
        if a:
            for c in changes:
                if c != 'byHand':
                    a[c] = changes[c]
        return
    ov = dict(state['overrides'].get(k) or {})
    ov.update(changes)
    ov['byHand'] = True
    state['overrides'][k] = ov


def revert_event(state, built, eid):
    k = key_of_id(built, eid)
    if k:
        state['overrides'].pop(k, None)


def build(state):
    settings = state['settings']
    per = {}
    all_events, issues = [], []
    names = {}
    for src in state['sources']:
        names[src['id']] = src['name']
        if src.get('excluded') or src.get('role') == 'previous':
            continue
        try:
            r = read_source(src, settings)
        except Exception as err:
            r = {'layout': 'none', 'events': [], 'issues': [{'type': 'unread', 'text': src['name'], 'reason': err_message(err)}], 'cells': {}}
        per[src['id']] = r
        all_events.extend(r['events'])
        for i in r['issues']:
            it = {'sourceId': src['id']}
            it.update(i)
            issues.append(it)
    renames = settings.get('renames') or {}
    events = []
    all_events.extend(added_events(state))
    names['added'] = 'added by hand'
    for e in all_events:
        ov = state['overrides'].get(override_key(e))
        x = apply_override(e, ov)
        if not x:
            continue
        if renames.get(x['calendar']):
            x['calendar'] = renames[x['calendar']]
        events.append(x)
    # entries left out by hand can all be put back from Check
    dropped = len([k for k, v in state['overrides'].items() if _dropped(v)])
    if dropped:
        issues.append({'type': 'left-out', 'count': dropped})
    fixed_ids = {e['id'] for e in events if e.get('fixed') and e.get('movedDay')}
    findings = [f for f in run_checks(events, issues, {'tz': settings.get('tz'), 'ref': settings['ref'], 'restHours': settings.get('restHours'),
                                                     'region': settings.get('region'), 'sources': names, 'me': settings.get('me')})
                if not state['dismissed'].get(f['id'])]
    # a day that was moved to match its weekday is settled
    findings = [f for f in findings if not (f['type'] == 'weekday' and f.get('ids') and all(i in fixed_ids for i in f['ids']))]
    calendars = summarise_calendars(events, settings.get('tz'))
    return {'events': events, 'findings': findings, 'calendars': calendars, 'per': per}


def summarise_calendars(events, tz):
    order, m = [], {}
    for e in events:
        if e.get('status') == 'CANCELLED':
            continue
        cal = e['calendar']
        if not m.get(cal):
            m[cal] = {'name': cal, 'count': 0, 'minutes': 0, 'shifts': 0, 'first': e['day'], 'last': e['day'], 'kinds': {}}
            order.append(cal)
        c = m[cal]
        c['count'] += 1
        c['kinds'][e['kind']] = c['kinds'].get(e['kind'], 0) + 1
        if e.get('kind') == 'shift':
            c['shifts'] += 1
            c['minutes'] += real_minutes(e, tz)
        if e['day'] < c['first']:
            c['first'] = e['day']
        last_day = max(e['day'], e['endDay'] - 1) if e.get('allDay') else e['endDay']
        if last_day > c['last']:
            c['last'] = last_day
    return [m[n] for n in order]


# --- fixes from the Check view -------------------------------------------------------------
def override_key(e):
    """(e.src ? e.src.sourceId : '') + '#' + e.key, as the JS joins it."""
    src = e.get('src')
    sid = (js_str(src['sourceId']) if 'sourceId' in src else 'undefined') if src else ''
    return sid + '#' + js_str(e.get('key'))


def key_of_id(built, eid):
    e = next((x for x in built['events'] if x['id'] == eid), None)
    return override_key(e) if e else None


def apply_fix(state, built, finding, fix_id):
    ids = finding.get('ids') or []
    if fix_id == 'keep':
        state['dismissed'][finding['id']] = True
        return
    m = rx('^move:(-?\\d+)$').search(fix_id)
    if m:
        day = int(m.group(1))
        for i in ids:
            k = key_of_id(built, i)
            if k:
                ov = dict(state['overrides'].get(k) or {})
                ov['day'] = day
                state['overrides'][k] = ov
        return
    m = rx('^drop:(.+)$').search(fix_id)
    if m:
        k = key_of_id(built, m.group(1))
        if k:
            state['overrides'][k] = {'drop': True}
        return
    if fix_id == 'drop-all':
        for i in ids:
            k = key_of_id(built, i)
            if k:
                state['overrides'][k] = {'drop': True}
        return
    m = rx('^end:(\\d+)$').search(fix_id)
    if m:
        for i in ids:
            k = key_of_id(built, i)
            if k:
                ov = dict(state['overrides'].get(k) or {})
                ov['end'] = int(m.group(1))
                state['overrides'][k] = ov
        return
    if fix_id == 'code-off' and finding.get('sourceId'):
        set_code(state, finding['sourceId'], finding.get('code'), {'off': True})
        return
    if fix_id == 'restore-dropped':
        for k in [k for k, v in state['overrides'].items() if _dropped(v)]:
            del state['overrides'][k]


def _dropped(ov):
    """state.overrides[k] && state.overrides[k].drop, as the JS tests it."""
    return truthy(ov) and isinstance(ov, dict) and truthy(ov.get('drop'))


def source_by_id(state, sid):
    return next((s for s in state['sources'] if s['id'] == sid), None)


def set_code(state, source_id, code, definition):
    s = source_by_id(state, source_id)
    if not s:
        return
    codes = dict(s['opts'].get('codes') or {})
    codes[js_str(code).upper()] = definition
    s['opts']['codes'] = codes


def set_source_opt(state, source_id, key, value):
    s = source_by_id(state, source_id)
    if not s:
        return
    if value is None or value == '':
        s['opts'].pop(key, None)
    else:
        s['opts'][key] = value


# --- what was sent, for next time's Changes -------------------------------------------------
def snapshot(events):
    return [{'key': e['key'], 'calendar': e['calendar'], 'title': e['title'], 'day': e['day'], 'start': e.get('start'),
             'end': e.get('end'), 'endDay': e['endDay'], 'allDay': e.get('allDay'), 'location': e.get('location'),
             'tentative': e.get('tentative'), 'seq': e.get('seq') or 0, 'kind': e.get('kind'), 'id': 'sent:' + js_str(e['id']),
             'notes': e.get('notes'), 'category': e.get('category')}
            for e in events if e.get('status') != 'CANCELLED']


def previous_events(state):
    prev = next((s for s in state['sources'] if s.get('role') == 'previous'), None)
    if prev:
        try:
            r = read_source(prev, state['settings'])
            evs = []
            for e in r['events']:
                x = dict(e)
                x['id'] = 'prev:' + js_str(e['id'])
                evs.append(x)
            return {'name': prev['name'], 'events': evs, 'source': prev}
        except Exception as err:
            return {'name': prev['name'], 'events': [], 'error': err_message(err)}
    if state.get('sent'):
        evs = []
        for e in state['sent']['events']:
            x = {'status': 'CONFIRMED', 'flags': []}
            x.update(e)
            evs.append(x)
        return {'name': 'what you saved on ' + js_str(state['sent'].get('label')), 'events': evs}
    return None


# --- the project file ---------------------------------------------------------------------
def to_project(state):
    sources = []
    for s in state['sources']:
        if s.get('kind') == 'error':
            continue
        o = {'id': s['id'], 'name': s['name'], 'kind': s.get('kind'), 'opts': s.get('opts'), 'role': s.get('role') or '',
             'excluded': bool(s.get('excluded'))}
        if s.get('tableIndex') is not None:
            o['tableIndex'] = s['tableIndex']
        if s.get('bytes'):
            o['b64'] = base64_encode(s['bytes'])
        elif s.get('text') is not None:
            o['text'] = s['text']
        elif s.get('lines'):
            o['text'] = '\n'.join(s['lines'])
        sources.append(o)
    return json_stringify({'app': 'pencilled-in', 'version': 1, 'settings': state['settings'], 'overrides': state['overrides'],
                           'dismissed': state['dismissed'], 'hoursRules': state['hoursRules'], 'sent': state.get('sent'),
                           'added': state.get('added') or [], 'addedNext': state.get('addedNext') or 1, 'sources': sources}, 1)


def from_project(text, today=None):
    j = json.loads(text)
    if not isinstance(j, dict) or j.get('app') != 'pencilled-in':
        raise JSError('This is not a Pencilled in project file.')
    st = new_state(today)
    settings = default_settings(today)
    settings.update(j.get('settings') or {})
    st['settings'] = settings
    if today is not None:
        st['settings']['ref'] = today
    st['overrides'] = j.get('overrides') or {}
    st['dismissed'] = j.get('dismissed') or {}
    st['hoursRules'] = j.get('hoursRules') or []
    st['sent'] = j.get('sent') or None
    st['added'] = j.get('added') or []
    st['addedNext'] = j.get('addedNext') or 1
    for s in j.get('sources') or []:
        if s.get('b64'):
            made = sources_from_file(st, s['name'], base64_decode(s['b64']))
        else:
            made = sources_from_text(st, s['name'], s.get('text') or '', '')
        for m in made:
            m['id'] = s['id']
            m['opts'] = s.get('opts') or {}
            if s.get('role'):
                m['role'] = s['role']
            m['excluded'] = bool(s.get('excluded'))
            if s.get('tableIndex') is not None:
                m['tableIndex'] = s['tableIndex']
            st['sources'].append(m)
    max_id = 0
    for s in st['sources']:
        digits = ''.join(ch for ch in js_str(s['id']) if ch.isdigit() and ch.isascii())
        n = js_number(digits)
        if n > max_id:
            max_id = n
    st['nextId'] = max_id + 1
    return st
