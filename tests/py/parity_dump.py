"""The Python half of the parity check: runs one case described by
tests/js/dump.js through the Python package and returns the same structure,
ready to compare with what the JavaScript printed."""

import base64
import json
import os

from pencilled import changes, checks, core, output, session
from pencilled.jscompat import json_stringify

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load(inp):
    if inp.get('path'):
        with open(os.path.join(ROOT, inp['path']), 'rb') as f:
            return f.read()
    return base64.b64decode(inp['b64'])


def summarise_source(s):
    o = {'id': s['id'], 'name': s['name'], 'kind': s.get('kind'), 'how': s.get('how') or '', 'encoding': s.get('encoding') or '',
         'error': s.get('error') or '', 'fromZip': s.get('fromZip') or '', 'role': s.get('role') or ''}
    if s.get('tables') is not None:
        o['tables'] = [{'name': t['name'], 'hidden': bool(t.get('hidden')), 'rows': t['rows']} for t in s['tables']]
    if s.get('lines') is not None:
        o['lines'] = s['lines']
    return o


def _obj(v):
    """(v || null) for an object or array, which JavaScript counts as true even when empty."""
    return v if v is not None else None


def summarise_per(p):
    o = {'layout': p['layout'], 'cells': _obj(p.get('cells')) or {}, 'columns': _obj(p.get('columns')),
         'header': p.get('header'), 'calendarBy': p.get('calendarBy') or None, 'order': p.get('order') or None,
         'codes': _obj(p.get('codes')), 'calendarNames': _obj(p.get('calendarNames'))}
    if p.get('cells') is not None:
        o['cells'] = p['cells']
    an = p.get('analysis')
    if an:
        o['analysis'] = {'order': an['order'], 'orderSure': an['orderSure'], 'layout': an['layout'], 'context': an['context'],
                         'codes': an['codes'], 'candidates': an['candidates']}
    return o


def apply_fixes(st, fixes):
    for typ, idx in fixes:
        built = session.build(st)
        f = next((x for x in built['findings'] if x['type'] == typ), None)
        if not f:
            continue
        fix_id = 'keep' if idx < 0 else (f['fixes'][idx]['id'] if 0 <= idx < len(f['fixes']) else None)
        if fix_id:
            session.apply_fix(st, built, f, fix_id)


def apply_edits(st, edits):
    ids = []
    for op in edits:
        built = session.build(st)
        if op[0] == 'add':
            ids.append(session.add_event(st, op[1]))
        elif op[0] == 'edit':
            session.edit_event(st, built, op[1], op[2])
        elif op[0] == 'revert':
            session.revert_event(st, built, op[1])
        elif op[0] == 'remove':
            session.remove_added(st, op[1])
        elif op[0] == 'fix':
            f = next((x for x in built['findings'] if x['type'] == op[1]), None)
            fix_id = None
            if f:
                fix_id = 'keep' if op[2] < 0 else (f['fixes'][op[2]]['id'] if 0 <= op[2] < len(f['fixes']) else None)
            if fix_id:
                session.apply_fix(st, built, f, fix_id)
    return ids


def rota_out(st, b):
    """The rota back out, as the Check view saves it: the first grid's people, its codes and the entries added by hand."""
    src = next((x for x in st['sources'] if x.get('role') != 'previous' and b['per'].get(x['id'])
                and b['per'][x['id']]['layout'] in ('grid-people', 'grid-dates')), None)
    if not src:
        return None
    r = b['per'][src['id']]
    evs = [e for e in b['events'] if e.get('src') and e['src'].get('sourceId') in (src['id'], 'added') and e.get('status') != 'CANCELLED']
    order = list(dict.fromkeys([e['calendar'] for e in r['events']] + [e['calendar'] for e in evs]))
    sheet = output.rota_sheet(evs, {'calendars': order, 'codes': r.get('codes'), 'tz': st['settings']['tz'], 'title': 'Checked rota'})
    grid = sheet.pop('grid')
    return {'grid': grid, 'sheet': sheet, 'csv': output.to_csv(sheet['rows']), 'xlsx': core.base64_encode(output.to_xlsx([sheet]))}


def run_case(c, today, now):
    st = session.new_state(today)
    st['settings'].update(c.get('settings') or {})
    for inp in c['inputs']:
        for src in session.sources_from_file(st, inp['name'], load(inp)):
            src['opts'].update(c.get('srcOpts') or {})
            st['sources'].append(src)
    if c.get('previous'):
        for s in session.sources_from_file(st, c['previous']['name'], load(c['previous'])):
            s['role'] = 'previous'
            st['sources'].append(s)
    if c.get('fixes'):
        apply_fixes(st, c['fixes'])
    added_ids = apply_edits(st, c['edits']) if c.get('edits') else None
    b = session.build(st)
    s = st['settings']
    events = b['events']
    out = {
        'sources': [summarise_source(x) for x in st['sources']],
        'per': {k: summarise_per(v) for k, v in b['per'].items()},
        'events': events, 'findings': b['findings'], 'calendars': b['calendars'],
        'overrides': st['overrides'], 'dismissed': st['dismissed'],
        'ics': {}, 'messages': {},
        'icsAll': output.to_ics(events, {'name': 'Everyone', 'tz': s['tz'], 'now': now, 'alarm': s['alarm'], 'withName': True,
                                         'join': s['join'], 'series': s['series']}),
        'googleCSV': output.to_google_csv(events, {'titlePrefix': s['titlePrefix']}),
        'outlookCSV': output.to_outlook_csv(events, {'alarm': s['alarm'], 'titlePrefix': s['titlePrefix']}),
        'outlookCSVmdy': output.to_outlook_csv(events, {'alarm': 90, 'dateOrder': 'mdy'}),
        'eventRows': output.event_rows(events, s['tz']),
        'eventsCSV': output.to_csv(output.event_rows(events, s['tz'])),
        'hours': {}, 'hoursCSV': {},
        'timesheet': changes.timesheet_rows(events, {'tz': s['tz']}),
        'xlsx': core.base64_encode(output.to_xlsx([output.events_sheet(events, s['tz'])])),
        'snapshot': session.snapshot(events),
        'project': session.to_project(st),
        'rota': rota_out(st, b),
        'rotaAll': output.rota_rows(events, {'tz': s['tz']}),
        'rotaWindow': output.rota_rows(events, {'tz': s['tz'], 'from': today + 12, 'to': today + 15, 'calendars': []}),
        'mine': [e['id'] for e in checks.my_events(events, s['me'])] if s.get('me') else None,
    }
    if c.get('edits'):
        out['addedIds'] = added_ids
        out['added'] = st['added']
        again = session.build(session.from_project(out['project'], today))
        out['reloaded'] = {'events': again['events'], 'findings': again['findings']}
    for cal in b['calendars']:
        evs = [e for e in events if e['calendar'] == cal['name']]
        out['ics'][cal['name']] = output.to_ics(evs, {'name': cal['name'], 'tz': s['tz'], 'now': now, 'alarm': s['alarm'],
                                                       'titlePrefix': s['titlePrefix'], 'join': s['join'], 'series': s['series'],
                                                       'describeSource': True})
        out['messages'][cal['name']] = output.person_message(cal['name'], evs, {'tz': s['tz']})
    hours_opts = {
        'calendar/week': {'by': 'calendar', 'period': 'week'},
        'title/month': {'by': 'title', 'period': 'month'},
        'category/total': {'by': 'category', 'period': 'total', 'allDayMinutes': 420,
                           'rules': [{'match': 'case', 'group': 'Casework'}, {'match': 'fernside'}]},
        'location/week': {'by': 'location', 'period': 'week', 'from': core.day_num(2027, 1, 10), 'to': core.day_num(2027, 2, 20),
                          'allDayMinutes': 60, 'countLeave': True},
    }
    for k, o in hours_opts.items():
        opts = {'tz': s['tz']}
        opts.update(o)
        summary = changes.hours_summary(events, opts)
        out['hours'][k] = summary
        out['hoursCSV'][k] = changes.hours_csv(summary)
    if c.get('previous'):
        prev = session.previous_events(st)
        diff = changes.diff_events(prev['events'], events)
        out['previous'] = {'name': prev['name'], 'events': prev['events']}
        out['diff'] = diff
        out['updates'] = {}
        out['changeMessages'] = {}
        for name in diff['calendars']:
            out['updates'][name] = changes.update_ics(diff['calendars'][name], {'tz': s['tz'], 'now': now, 'alarm': s['alarm'],
                                                                                'series': s['series'], 'name': name})
            out['changeMessages'][name] = changes.change_message(name, diff['calendars'][name])
    return json.loads(json_stringify(out))


def first_difference(js, py, where='out'):
    """The first place two JSON values differ, as a readable sentence, or None."""
    if isinstance(js, bool) or isinstance(py, bool):
        if js is not py and js != py:
            return '%s: JS %r, Python %r' % (where, js, py)
        if type(js) is not type(py):
            return '%s: JS %r (%s), Python %r (%s)' % (where, js, type(js).__name__, py, type(py).__name__)
        return None
    if isinstance(js, (int, float)) and isinstance(py, (int, float)):
        return None if js == py else '%s: JS %r, Python %r' % (where, js, py)
    if type(js) is not type(py):
        return '%s: JS %s %.200r, Python %s %.200r' % (where, type(js).__name__, js, type(py).__name__, py)
    if isinstance(js, dict):
        missing = [k for k in js if k not in py]
        extra = [k for k in py if k not in js]
        if missing or extra:
            return '%s: keys only in JS %r, only in Python %r' % (where, missing, extra)
        for k in js:
            d = first_difference(js[k], py[k], '%s.%s' % (where, k) if k.isidentifier() else '%s[%r]' % (where, k))
            if d:
                return d
        return None
    if isinstance(js, list):
        for i, (a, b) in enumerate(zip(js, py)):
            d = first_difference(a, b, '%s[%d]' % (where, i))
            if d:
                return d
        if len(js) != len(py):
            return '%s: JS has %d items, Python %d' % (where, len(js), len(py))
        return None
    if isinstance(js, str):
        if js == py:
            return None
        jl, pl = js.split('\n'), py.split('\n')
        for i, (a, b) in enumerate(zip(jl, pl)):
            if a != b:
                return '%s, line %d:\n    JS     %r\n    Python %r' % (where, i + 1, a, b)
        return '%s: JS has %d lines, Python %d (last JS line %r)' % (where, len(jl), len(pl), jl[-1] if jl else '')
    return None if js == py else '%s: JS %r, Python %r' % (where, js, py)


def run_units(u):
    """The unit-level section of the dump, computed by the Python package from the same inputs."""
    from pencilled import checks, extract, ics, layout, parse, sheets
    from pencilled.jscompat import js_round, num_str, to_fixed
    tc = sheets.text_cell
    legend = layout.find_codes([[tc('E = Early 07:00-15:00'), tc('L: Late 2pm-10pm'), tc('Middle (M) 10-6')]])
    results = []
    for s in u['strings']:
        results.append({
            'clean': core.clean(s), 'tidy': core.tidy(s), 'slug': core.slug(s), 'hash': core.hash_text(s), 'time': parse.parse_time(s),
            'range': parse.parse_time_range(s), 'tbc': parse.is_tbc(s), 'dur': parse.parse_duration(s), 'date': parse.parse_date(s),
            'dateMdy': parse.parse_date(s, 'mdy'), 'norm': parse.norm_date_text(s), 'weeks': parse.parse_weeks(s, 10),
            'wd': parse.weekday_word(s), 'month': parse.month_word(s), 'shift': layout.read_shift_cell(s, legend),
            'role': layout.role_for_heading(s), 'looks': layout.cell_looks(tc(s), 'dmy'), 'header': layout.header_date(tc(s), 'dmy'),
            'people': extract.split_people(s), 'key': extract.norm_key(s), 'first': output.first_name(s), 'esc': output.ics_escape(s),
            'fold': output.fold_line('SUMMARY:' + s + s + s + s), 'title': changes.norm_title(s), 'vcs': ics.parse_vcs_rule(s),
            'zone': ics.resolve_zone_name(s, {'My Zone': []}), 'context': parse.find_context([s, s + ' 2027'], 'dmy'),
            'csv': sheets.split_csv(s + '\n' + s, ','), 'pasted': sheets.read_pasted_text(s + '\n' + s + '\n' + s)})
    nums = []
    for v in u['numbers']:
        nums.append({'hours': core.hours_text(abs(v)), 'serialDate': sheets.serial_to_cell(abs(v) + 20000, 'date', False),
                     'serialTime': sheets.serial_to_cell(abs(v) % 1, 'time', False),
                     'serial1904': sheets.serial_to_cell(abs(v) + 30000, 'datetime', True),
                     'round': js_round(v), 'fixed': to_fixed(v, 2), 'str': num_str(v)})
    rules = []
    for x in u['rules']:
        x = x['input']
        rules.append({'input': x, 'rule': ics.parse_rrule(x['rule']),
                      'days': ics.expand_rule(ics.parse_rrule(x['rule']), x['start'], x['until'], 300),
                      'daysFrom': ics.expand_rule(ics.parse_rrule(x['rule']), x['start'], x['until'], 300, x['start'] + 45)})
    zones = []
    for z in u['zones']:
        tz, ms, day, mi = z['tz'], z['ms'], z['day'], z['min']
        zones.append({'tz': tz, 'ms': ms, 'day': day, 'min': mi, 'offset': ics.offset_at(ms, tz), 'toUtc': ics.wall_to_utc(day, mi, tz),
                      'toWall': ics.utc_to_wall(ms, tz), 'status': ics.wall_status(day, mi, tz), 'ok': ics.zone_ok(tz)})
    clocks = [{'tz': c['tz'], 'y': c['y'], 'changes': checks.clock_changes(c['y'], c['tz']), 'vtimezone': output.vtimezone(c['tz'], c['y'])}
              for c in u['clocks']]
    around = [{'tz': a['tz'], 'day': a['day'], 'min': a['min'], 'toUtc': ics.wall_to_utc(a['day'], a['min'], a['tz']),
               'status': ics.wall_status(a['day'], a['min'], a['tz'])} for a in u['around']]
    zone_names = [{'name': z['name'], 'resolved': ics.resolve_zone_name(z['name'])} for z in u['zoneNames']]
    holidays = [{'y': h['y'], 'region': h['region'], 'days': checks.bank_holidays(h['y'], h['region']), 'easter': checks.easter_sunday(h['y'])}
                for h in u['holidays']]
    names = [[a, b, checks.same_name(a, b)] for a, b, _same in u['names']]
    firsts = [[n, output.first_name(n)] for n, _first in u['firsts']]
    return json.loads(json_stringify({'strings': u['strings'], 'results': results, 'numbers': u['numbers'], 'nums': nums,
                                      'rules': rules, 'zones': zones, 'clocks': clocks, 'around': around, 'zoneNames': zone_names,
                                      'holidays': holidays, 'names': names, 'firsts': firsts}))
