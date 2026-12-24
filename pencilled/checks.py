"""The checks a careful person would make before sending a schedule round
(a port of src/model/60-checks.js): days that don't match their dates,
codes with no times, clashes, too little rest between shifts, the night the
clocks change, bank holidays, copies, and years that look like typos.
"""

import functools
import unicodedata

from .core import (MONTHS, WEEKDAYS, day_num, from_day_num, hash_text, hm, hours_text, lower, monday_of, nth_weekday,
                   plural, short_date, time_range, valid_date, weekday)
from .jscompat import UNDEF, jfloor, js_keys, js_round, js_str, join, nz, rx, sort_cmp, trim, truthy
from .zones import offset_at, utc_to_wall, wall_to_utc


def easter_sunday(y):
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741 (the algorithm's own name)
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return day_num(y, month, day)


REGIONS = {'england-wales': 'England and Wales', 'scotland': 'Scotland', 'northern-ireland': 'Northern Ireland',
           'none': 'No bank holidays'}


def bank_holidays(y, region):
    """UK bank holidays by the usual rules, with the one-off changes of recent years."""
    if not region or region == 'none':
        return []
    out = []
    taken = {}

    def add(day, name):
        out.append({'day': day, 'name': name})
        taken[day] = True

    def fixed(m, d, name):
        day = day_num(y, m, d)
        while weekday(day) >= 5 or taken.get(day):
            day += 1
        add(day, name + (' (substitute day)' if day != day_num(y, m, d) else ''))
    easter = easter_sunday(y)
    fixed(1, 1, 'New Year\u2019s Day')
    if region == 'scotland':
        fixed(1, 2, '2nd January')
    if region == 'northern-ireland':
        fixed(3, 17, 'St Patrick\u2019s Day')
    add(easter - 2, 'Good Friday')
    if region != 'scotland':
        add(easter + 1, 'Easter Monday')
    special = {
        2020: {'earlyMay': [day_num(2020, 5, 8), 'Early May bank holiday (VE Day)']},
        2022: {'spring': [day_num(2022, 6, 2), 'Spring bank holiday'],
               'extra': [[day_num(2022, 6, 3), 'Platinum Jubilee bank holiday'], [day_num(2022, 9, 19), 'State Funeral of Queen Elizabeth II']]},
        2023: {'extra': [[day_num(2023, 5, 8), 'Bank holiday for the coronation of King Charles III']]},
    }.get(y) or {}
    if special.get('earlyMay'):
        add(special['earlyMay'][0], special['earlyMay'][1])
    else:
        add(nth_weekday(y, 5, 0, 1), 'Early May bank holiday')
    if special.get('spring'):
        add(special['spring'][0], special['spring'][1])
    else:
        add(nth_weekday(y, 5, 0, -1), 'Spring bank holiday')
    if region == 'northern-ireland':
        fixed(7, 12, 'Battle of the Boyne (Orangemen\u2019s Day)')
    add(nth_weekday(y, 8, 0, 1) if region == 'scotland' else nth_weekday(y, 8, 0, -1), 'Summer bank holiday')
    if region == 'scotland':
        fixed(11, 30, 'St Andrew\u2019s Day')
    for x in special.get('extra') or []:
        add(x[0], x[1])
    # Christmas and Boxing Day substitutes
    xmas, boxing = day_num(y, 12, 25), day_num(y, 12, 26)
    for d in (xmas, boxing):
        if weekday(d) < 5:
            taken[d] = True
    for d0, name in ((xmas, 'Christmas Day'), (boxing, 'Boxing Day')):
        if weekday(d0) < 5:
            add(d0, name)
            continue
        d = d0
        while weekday(d) >= 5 or taken.get(d):
            d += 1
        add(d, name + ' (substitute day)')
    return sort_cmp(out, lambda a, b: a['day'] - b['day'])


def bank_holiday_map(years, region):
    m = {}
    for y in years:
        for h in bank_holidays(y, region):
            m[h['day']] = h['name']
    return m


@functools.lru_cache(maxsize=256)
def _clock_changes(y, tz):
    if not tz or tz == 'UTC':
        return ()
    out = []
    prev_off = offset_at(day_num(y, 1, 1) * 86400000, tz)
    d = day_num(y, 1, 1)
    last = day_num(y, 12, 31)
    while d <= last:
        off = offset_at((d + 1) * 86400000, tz)
        if off != prev_off:
            # find the hour
            lo, hi = d * 86400000 - 86400000, (d + 1) * 86400000
            while hi - lo > 60000:
                mid = jfloor((lo + hi) / 2 / 60000) * 60000
                if offset_at(mid, tz) == prev_off:
                    lo = mid
                else:
                    hi = mid
            local = utc_to_wall(hi - 60000, tz)
            before_min = local['min'] + 1
            # a change at local midnight belongs to the day it starts
            out.append((local['day'] + before_min // 1440, before_min % 1440, off - prev_off, hi))
            prev_off = off
        d += 1
    return tuple(out)


def clock_changes(y, tz):
    """Clock changes in a zone during a year: [{'day', 'atMin' (local), 'delta' (+60 spring, -60 autumn), 'ms'}]."""
    return [{'day': a, 'atMin': b, 'delta': c, 'ms': dd} for a, b, c, dd in _clock_changes(y, tz)]


def real_minutes(ev, tz):
    if ev.get('allDay') or ev.get('end') is None:
        return 0
    a, b = wall_to_utc(ev['day'], ev['start'], tz), wall_to_utc(ev['endDay'], ev['end'], tz)
    return js_round((b - a) / 60000)


def finding_id(typ, extra):
    return typ + ':' + hash_text(js_str(extra))


def cell_of(e):
    if e and e.get('src') and e['src'].get('r') is not None:
        return {'sourceId': e['src'].get('sourceId'), 'r': e['src']['r'], 'c': e['src'].get('c')}
    return None


def _cells(events):
    return [c for c in (cell_of(e) for e in events) if c]


def _u(d, k):
    """d[k] as JavaScript reads it: a missing key is undefined."""
    return d[k] if k in d else UNDEF


FINDINGS_CAP = 40
_ACCENTS = rx('[\\u0300-\\u036f]', 'g')
_NAME_DOTS = rx('[-.]', 'g')
_NAME_SPACES = rx('\\s+', 'g')


def name_words(s):
    """A name for matching: accents off, hyphens and dots as spaces, only the letters and digits of any script."""
    t = _NAME_DOTS.sub(' ', _ACCENTS.sub('', unicodedata.normalize('NFD', lower(s))))
    t = ''.join(ch for ch in t if ch == ' ' or unicodedata.category(ch)[0] in 'LN')
    return trim(_NAME_SPACES.sub(' ', t))


def same_name(a, b):
    """"Priya" and "Priya Shah" are the same person; "Sam" and "Samira" are not."""
    x, y = name_words(a), name_words(b)
    if not x or not y:
        return False
    if x == y:
        return True
    return x.startswith(y + ' ') or y.startswith(x + ' ')


def my_events(events, me):
    """Everything that is yours: your own rows in rotas and lists with several people, and the whole of
    any schedule that is a calendar of its own (your timetable, your team's fixtures, a term card)."""
    if not truthy(me):
        return []
    cals_by_source = {}

    def sid(e):
        return e['src'].get('sourceId') if e.get('src') else '?'
    for e in events:
        cals_by_source.setdefault(sid(e), set()).add(e.get('calendar'))
    # entries added by hand belong to whoever they were added for
    return [e for e in events if e.get('status') != 'CANCELLED'
            and (same_name(e.get('calendar'), me) or (sid(e) != 'added' and len(cals_by_source[sid(e)]) == 1))]


def run_checks(events, extraction_issues, ctx):
    """ctx: {'tz', 'ref', 'restHours', 'region', 'sources': {id: name}, 'me'}."""
    out = []
    tz = ctx.get('tz') or 'Europe/London'

    def src_name(i):
        return (ctx.get('sources') or {}).get(i) or i
    # --- from reading -------------------------------------------------------------
    for it in extraction_issues:
        sid = it.get('sourceId')
        sid_t = js_str(_u(it, 'sourceId'))
        typ = it.get('type')
        if typ == 'unknown-code':
            people = list(dict.fromkeys(c.get('calendar') for c in it['cells']))
            out.append({'id': finding_id('code', sid_t + js_str(it['code'])), 'type': 'unknown-code', 'level': 'fix',
                        'sourceId': sid, 'code': it['code'],
                        'title': 'Code \u201c' + js_str(it['code']) + '\u201d has no times',
                        'detail': 'Used ' + plural(len(it['cells']), 'time') + ' (' + join(people[:4], ', ')
                        + (' and others' if len(people) > 4 else '')
                        + ') but the key does not say when it starts and finishes. Give it times, or count it as a day off.',
                        'cells': [{'sourceId': sid, 'r': c['r'], 'c': c['c']} for c in it['cells']],
                        'fixes': [{'id': 'code-times', 'label': 'Set its times'}, {'id': 'code-off', 'label': 'Count as a day off'}]})
        elif typ == 'unread':
            reason = it.get('reason')
            cell = {'sourceId': sid, 'r': it.get('r')}
            if 'c' in it:
                cell['c'] = it['c']
            where = (js_str(it['r']) + ',' + js_str(_u(it, 'c'))) if it.get('r') is not None else ''
            f = {'id': finding_id('unread', sid_t + where + js_str(_u(it, 'text'))),
                 'type': 'unread', 'level': 'check', 'sourceId': sid}
            if 'calendar' in it:
                f['calendar'] = it['calendar']
            f.update({'title': 'Could not read \u201c' + js_str(_u(it, 'text')) + '\u201d',
                      'detail': ((reason[0].upper() + reason[1:] + '. ') if reason else '')
                      + ('The entry is kept as an all-day one. Change the time in your file and open it again.' if truthy(it.get('kept'))
                         else 'It is left out. Change it in your file and open it again, or add the event by hand.'),
                      'cells': [cell] if it.get('r') is not None else [], 'fixes': []})
            out.append(f)
        elif typ == 'need-week':
            out.append({'id': finding_id('need-week', sid_t), 'type': 'need-week', 'level': 'fix', 'sourceId': sid,
                        'title': 'Which week is this rota for?',
                        'detail': 'The columns say only ' + js_str(it['text']) + ', with no dates and no \u201cw/c\u201d line. '
                        'It has been put in the week starting ' + short_date(monday_of(ctx['ref'] + 7), True) + '. Pick the right Monday.',
                        'cells': [], 'fixes': [{'id': 'week-start', 'label': 'Choose the week'}]})
        elif typ == 'need-term':
            out.append({'id': finding_id('need-term', sid_t), 'type': 'need-term', 'level': 'fix', 'sourceId': sid,
                        'title': 'When does week 1 start?',
                        'detail': 'This timetable gives teaching weeks and weekdays but no dates. It has been started on '
                        + short_date(monday_of(ctx['ref'] + 7), True) + '. Pick the Monday of week 1.',
                        'cells': [], 'fixes': [{'id': 'term-start', 'label': 'Choose week 1'}]})
        elif typ == 'weekday':
            wanted = it['wd']
            iday = it['day']
            back = iday - ((weekday(iday) - wanted + 7) % 7)
            fwd = iday + ((wanted - weekday(iday) + 7) % 7)
            nearer = back if (iday - back) <= (fwd - iday) else fwd
            other = fwd if nearer == back else back
            fixes = [{'id': 'move:' + js_str(nearer), 'label': 'Move to ' + short_date(nearer)},
                     {'id': 'keep', 'label': 'Keep ' + short_date(iday)}]
            if other != nearer and abs(other - iday) <= 3:
                fixes.insert(1, {'id': 'move:' + js_str(other), 'label': 'Move to ' + short_date(other)})
            # a rota column between two in order has the right date and the wrong day name; moving it would pile it on another column
            in_header = it.get('where') == 'header'
            if in_header:
                fixes = [{'id': 'keep', 'label': 'It is ' + short_date(iday)}]
            ids = it.get('ids') or [e['id'] for e in events if e.get('src') and e['src'].get('sourceId') == sid
                                    and e['src'].get('c') == it.get('c') and e['day'] == iday]
            p = from_day_num(iday)
            out.append({'id': finding_id('wd', sid_t + js_str(_u(it, 'r')) + ',' + js_str(_u(it, 'c')) + js_str(_u(it, 'text'))),
                        'type': 'weekday', 'level': 'check', 'sourceId': sid, 'ids': ids,
                        'title': '\u201c' + js_str(it['text']) + '\u201d: the day and the date disagree',
                        'detail': js_str(p.d) + ' ' + MONTHS[p.m - 1] + ' ' + js_str(p.y) + ' is a ' + WEEKDAYS[weekday(iday)]
                        + ', not a ' + WEEKDAYS[wanted] + '. '
                        + ('The columns either side run in order, so the date is most likely right and the shifts stay on it.' if in_header
                           else 'One of them is a typo. It is kept on the date for now.'),
                        'cells': [{'sourceId': sid, 'r': it['r'], 'c': it['c']}], 'fixes': fixes, 'where': it.get('where')})
        elif typ == 'invalid-date':
            out.append({'id': finding_id('invalid', sid_t + js_str(_u(it, 'r')) + js_str(_u(it, 'text'))),
                        'type': 'invalid-date', 'level': 'check', 'sourceId': sid,
                        'title': 'There is no such date as \u201c' + js_str(_u(it, 'text')) + '\u201d',
                        'detail': 'Left out. Correct it in your file and open it again.',
                        'cells': [{'sourceId': sid, 'r': it['r'], 'c': 0}] if it.get('r') is not None else [], 'fixes': []})
        elif typ == 'year-guessed':
            out.append({'id': finding_id('year', sid_t), 'type': 'year-guessed', 'level': 'note', 'sourceId': sid,
                        'title': plural(it['count'], 'date') + ' had no year',
                        'detail': 'Each was given the year that keeps the dates running on in order from about now'
                        + (', using the day of the week where one was written' if truthy(it.get('byWeekday')) else '')
                        + '. Check the first and last dates look right.', 'cells': [], 'fixes': []})
        elif typ == 'carried-date':
            out.append({'id': finding_id('carried', sid_t), 'type': 'carried-date', 'level': 'note', 'sourceId': sid,
                        'title': plural(it['count'], 'row') + ' had no date of their own',
                        'detail': 'Each was given the date from the row above, as a list grouped by day usually means.',
                        'cells': [], 'fixes': []})
        elif typ == 'unknown-zone':
            out.append({'id': finding_id('zone', sid_t + js_str(it['text'])), 'type': 'unknown-zone', 'level': 'check',
                        'sourceId': sid, 'title': 'Unknown time zone \u201c' + js_str(it['text']) + '\u201d',
                        'detail': 'Times marked with it are read in ' + tz + '. If they look an hour or more out, the file came from somewhere else.',
                        'cells': [], 'fixes': []})
        elif typ == 'capped':
            out.append({'id': finding_id('capped', sid_t), 'type': 'capped', 'level': 'note', 'sourceId': sid,
                        'title': 'Repeats with no end shown for three years',
                        'detail': ('One repeating event never stops, so it is' if it['count'] == 1
                                   else js_str(it['count']) + ' repeating events never stop, so they are')
                        + ' shown from two years ago to three years ahead.',
                        'cells': [], 'fixes': []})
        elif typ == 'todos':
            out.append({'id': finding_id('todos', sid_t), 'type': 'todos', 'level': 'note', 'sourceId': sid,
                        'title': plural(it['count'], 'to-do item') + ' left out',
                        'detail': 'Calendar files can carry tasks as well as events; tasks are not part of this job.',
                        'cells': [], 'fixes': []})
        elif typ == 'no-dates':
            out.append({'id': finding_id('nodates', sid_t), 'type': 'no-dates', 'level': 'check', 'sourceId': sid,
                        'title': 'No dates in ' + js_str(it['text']),
                        'detail': 'Nothing in it reads as a date, a day of the week or a calendar entry, so nothing was made from it. '
                        'If it is a schedule, check it has a column of dates, days across the top, or one event per line.',
                        'cells': [], 'fixes': []})
        elif typ == 'left-out':
            out.append({'id': finding_id('leftout', it['count']), 'type': 'left-out', 'level': 'note',
                        'title': plural(it['count'], 'entry', 'entries') + ' left out by you',
                        'detail': 'They are not in any calendar or count. Put them back if that was a mistake.',
                        'cells': [], 'fixes': [{'id': 'restore-dropped', 'label': 'Put them all back'}]})
        elif typ == 'no-name':
            row = js_str(it['r'] + 1)
            out.append({'id': finding_id('noname', sid_t + js_str(it['r'])), 'type': 'no-name', 'level': 'check',
                        'sourceId': sid, 'title': 'A row of shifts with no name',
                        'detail': 'Row ' + row + ' has shifts but nobody\u2019s name, so they are in a calendar called \u201cRow ' + row + '\u201d.',
                        'cells': [{'sourceId': sid, 'r': it['r'], 'c': 0}], 'fixes': []})
    live = [e for e in events if e.get('status') != 'CANCELLED']
    # --- events whose time is not settled --------------------------------------------
    tbc = [e for e in live if e.get('tentative') and e.get('allDay')]
    if tbc:
        out.append({'id': finding_id('tbc', join([e['id'] for e in tbc])), 'type': 'tbc', 'level': 'check',
                    'ids': [e['id'] for e in tbc],
                    'title': plural(len(tbc), 'event') + ' with the time to be confirmed',
                    'detail': 'Each goes in as an all-day placeholder marked tentative: '
                    + '; '.join(short_date(e['day']) + ' ' + e['title'] for e in tbc[:3]) + ('; and more' if len(tbc) > 3 else '')
                    + '. When the time is known, send an update from Changes.',
                    'cells': _cells(tbc), 'fixes': [{'id': 'drop-all', 'label': 'Leave them out for now'}]})
    for e in [e for e in live if e.get('openEnd')]:
        src_text = js_str(_u(e['src'], 'text')) if e.get('src') else 'null'
        out.append({'id': finding_id('open', js_str(e['id']) + js_str(e['key'])), 'type': 'open-end', 'level': 'check',
                    'ids': [e['id']], 'calendar': e['calendar'],
                    'title': e['calendar'] + ', ' + short_date(e['day']) + ': no finish time',
                    'detail': '\u201c' + src_text + '\u201d has no finish, so it is shown until ' + hm(e['end'])
                    + '. Change the finish if you know it.',
                    'cells': _cells([e]),
                    'fixes': [{'id': 'end:' + js_str((e['start'] + 180) % 1440), 'label': 'Finish at ' + hm((e['start'] + 180) % 1440)},
                              {'id': 'end:' + js_str((e['start'] + 360) % 1440), 'label': 'Finish at ' + hm((e['start'] + 360) % 1440)}]})
    guessed = [e for e in live if e.get('guessedEnd')]
    if guessed:
        lens = {}
        for e in guessed:
            ln = real_minutes(e, tz)
            lens[ln] = lens.get(ln, 0) + 1
        keys = sort_cmp(js_keys(lens), lambda a, b: lens[b] - lens[a])
        common = keys[0]
        out.append({'id': finding_id('guessed', js_str(len(guessed)) + ':' + js_str(common)), 'type': 'guessed-end', 'level': 'note',
                    'ids': [e['id'] for e in guessed],
                    'title': plural(len(guessed), 'event') + ' had a start but no finish',
                    'detail': 'Each is shown lasting ' + hours_text(common) + '. Change the length under \u201cHow it was read\u201d if that is wrong.',
                    'cells': [], 'fixes': []})
    # --- per person: clashes, rest, long days, hours ----------------------------------------
    by_cal = {}
    for e in live:
        by_cal.setdefault(e['calendar'], []).append(e)
    rest_min = 0 if ctx.get('restHours') == 0 and not isinstance(ctx.get('restHours'), bool) else (ctx.get('restHours') or 11) * 60
    long_shifts = []
    for cal in js_keys(by_cal):
        lst = sort_cmp([e for e in by_cal[cal] if not e.get('allDay')],
                       lambda a, b: (a['day'] - b['day']) or (nz(a['start']) - nz(b['start'])))
        for i, a in enumerate(lst):
            a_end = a['endDay'] * 1440 + nz(a['end'])
            for j in range(i + 1, len(lst)):
                b = lst[j]
                b_start = b['day'] * 1440 + nz(b['start'])
                if b_start >= a_end:
                    # a split shift on one day is not a gap between working days
                    if j == i + 1 and a.get('kind') == 'shift' and b.get('kind') == 'shift' and b['day'] > a['day']:
                        gap = js_round((wall_to_utc(b['day'], nz(b['start']), tz) - wall_to_utc(a['endDay'], nz(a['end']), tz)) / 60000)
                        if 0 < gap < rest_min:
                            out.append({'id': finding_id('rest', a['id'] + b['id']), 'type': 'short-rest', 'level': 'check',
                                        'ids': [a['id'], b['id']], 'calendar': cal,
                                        'title': cal + ': ' + hours_text(gap) + ' between shifts',
                                        'detail': 'From ' + short_date(a['endDay']) + ' ' + hm(a['end']) + ' to ' + short_date(b['day'])
                                        + ' ' + hm(b['start']) + '. Adults are normally due at least 11 hours\u2019 rest between working days (12 for under-18s).',
                                        'cells': _cells([a, b]), 'fixes': [], 'gap': gap})
                    break
                # overlap
                same = a['title'] == b['title'] and a['day'] == b['day'] and a['start'] == b['start'] and a['end'] == b['end']
                if same:
                    detail = (short_date(a['day']) + ' ' + time_range(a) + ' ' + a['title'] + ' appears twice'
                              + (', once in each file' if a.get('src') and b.get('src') and a['src'].get('sourceId') != b['src'].get('sourceId') else '') + '.')
                else:
                    detail = (short_date(a['day']) + ' ' + time_range(a) + ' ' + a['title'] + ' overlaps ' + short_date(b['day'])
                              + ' ' + time_range(b) + ' ' + b['title'] + '.')
                out.append({'id': finding_id('dup' if same else 'clash', a['id'] + b['id']), 'type': 'duplicate' if same else 'clash',
                            'level': 'check', 'ids': [a['id'], b['id']], 'calendar': cal,
                            'title': (cal + ': the same event twice') if same else (cal + ': two things at once'),
                            'detail': detail, 'cells': _cells([a, b]),
                            'fixes': [{'id': 'drop:' + b['id'], 'label': 'Keep one' if same else 'Leave out ' + b['title'] + ' ' + hm(b['start'])}]})
            mins = real_minutes(a, tz)
            if a.get('kind') == 'shift' and mins > 12 * 60:
                long_shifts.append(a)
        # all-day duplicates
        days = {}
        for e in [e for e in by_cal[cal] if e.get('allDay')]:
            k = js_str(e['day']) + '|' + lower(e['title'])
            if days.get(k):
                out.append({'id': finding_id('dupday', days[k]['id'] + e['id']), 'type': 'duplicate', 'level': 'check',
                            'ids': [days[k]['id'], e['id']], 'calendar': cal, 'title': cal + ': the same event twice',
                            'detail': short_date(e['day']) + ' ' + e['title'] + ' appears twice.', 'cells': _cells([e]),
                            'fixes': [{'id': 'drop:' + e['id'], 'label': 'Keep one'}]})
            else:
                days[k] = e
        # weekly hours over 48
        weeks = {}
        for e in [e for e in lst if e.get('kind') == 'shift']:
            w = monday_of(e['day'])
            weeks[w] = (weeks.get(w) or 0) + real_minutes(e, tz)
        for w in js_keys(weeks):
            if weeks[w] > 48 * 60:
                out.append({'id': finding_id('48', cal + js_str(w)), 'type': 'long-week', 'level': 'note', 'calendar': cal,
                            'ids': [e['id'] for e in lst if monday_of(e['day']) == w],
                            'title': cal + ': ' + hours_text(weeks[w]) + ' in the week of ' + short_date(w),
                            'detail': 'Over 48 hours. The limit is an average over 17 weeks, so one long week can be fine, unless they have opted out in writing or are under 18.',
                            'cells': [], 'fixes': []})
    if long_shifts:
        out.append({'id': finding_id('long', join([e['id'] for e in long_shifts])), 'type': 'long-shift', 'level': 'check',
                    'ids': [e['id'] for e in long_shifts],
                    'title': plural(len(long_shifts), 'shift') + ' longer than 12 hours',
                    'detail': '; '.join(e['calendar'] + ' ' + short_date(e['day']) + ' ' + time_range(e) for e in long_shifts[:3])
                    + '. Worth checking these are not typos.', 'cells': _cells(long_shifts), 'fixes': []})
    # --- your own schedules against each other ------------------------------------------------
    if truthy(ctx.get('me')):
        mine = sort_cmp([e for e in my_events(events, ctx['me']) if not e.get('allDay')],
                        lambda a, b: (a['day'] - b['day']) or (nz(a['start']) - nz(b['start'])))
        for i, a in enumerate(mine):
            a_end = a['endDay'] * 1440 + nz(a['end'])
            for j in range(i + 1, len(mine)):
                b = mine[j]
                if b['day'] * 1440 + nz(b['start']) >= a_end:
                    break
                if not a.get('src') or not b.get('src') or a['src'].get('sourceId') == b['src'].get('sourceId'):
                    continue
                out.append({'id': finding_id('mine', a['id'] + b['id']), 'type': 'my-clash', 'level': 'check',
                            'ids': [a['id'], b['id']], 'calendar': ctx['me'],
                            'title': 'Your ' + short_date(a['day']) + ': two schedules at once',
                            'detail': a['title'] + ' ' + time_range(a) + ' (' + js_str(src_name(a['src'].get('sourceId'))) + ') overlaps '
                            + b['title'] + ' ' + time_range(b) + ' (' + js_str(src_name(b['src'].get('sourceId'))) + ').',
                            'cells': _cells([a, b]), 'fixes': []})
    # --- the night the clocks change --------------------------------------------------------
    years = list(dict.fromkeys(from_day_num(e['day']).y for e in live))
    changes = []
    for y in years:
        changes.extend(clock_changes(y, tz))
    for c in changes:
        at_ = c['day'] * 1440 + c['atMin']
        hit = []
        for e in live:
            if e.get('allDay'):
                continue
            s = e['day'] * 1440 + nz(e['start'])
            en = e['endDay'] * 1440 + nz(e['end'])
            if s <= at_ + max(0, c['delta']) and en > at_:
                hit.append(e)
        if not hit:
            continue
        forward = c['delta'] > 0
        bits = []
        for e in hit[:4]:
            lead = (e['calendar'] + '\u2019s ' + time_range(e)) if e.get('kind') == 'shift' else (e['title'] + ', ' + time_range(e) + ',')
            bits.append(lead + ' is really ' + hours_text(real_minutes(e, tz)))
        out.append({'id': finding_id('clock', js_str(c['day']) + ':' + join([e['id'] for e in hit])), 'type': 'clock-change',
                    'level': 'check', 'ids': [e['id'] for e in hit],
                    'title': 'The clocks go ' + ('forward' if forward else 'back') + ' on ' + short_date(c['day'], True),
                    'detail': 'At ' + hm(c['atMin']) + ' local time. ' + '; '.join(bits)
                    + '. Calendars handle this correctly; pay and rest times should use the real hours.',
                    'cells': _cells(hit), 'fixes': []})
    # --- bank holidays -------------------------------------------------------------------------
    region = ctx.get('region')
    if region and region != 'none':
        bh = bank_holiday_map(years + [y + 1 for y in years], region)
        on_bh = [e for e in live if bh.get(e['day']) and e.get('kind') != 'leave']
        if on_bh:
            names = list(dict.fromkeys(bh[e['day']] + ' (' + short_date(e['day']) + ')' for e in on_bh))
            out.append({'id': finding_id('bh', join([e['id'] for e in on_bh])), 'type': 'bank-holiday', 'level': 'note',
                        'ids': [e['id'] for e in on_bh], 'title': plural(len(on_bh), 'event') + ' on bank holidays',
                        'detail': ', '.join(names) + ' in ' + js_str(REGIONS.get(region)) + '. Worth a second look for pay, opening hours and who is free.',
                        'cells': _cells(on_bh), 'fixes': []})
    # --- years that look like typos --------------------------------------------------------------
    by_src = {}
    for e in live:
        s = e['src'].get('sourceId') if e.get('src') else '?'
        by_src.setdefault(s, []).append(e)
    for sid in js_keys(by_src):
        lst = by_src[sid]
        if len(lst) < 4 or lst[0].get('kind') == 'imported':
            continue
        days_sorted = sort_cmp([e['day'] for e in lst], lambda a, b: a - b)
        median = days_sorted[len(days_sorted) // 2]
        for e in lst:
            if abs(e['day'] - median) > 200:
                p, mp = from_day_num(e['day']), from_day_num(median)
                fix = None
                for y in (mp.y - 1, mp.y, mp.y + 1):
                    if valid_date(y, p.m, p.d) and abs(day_num(y, p.m, p.d) - median) <= 200 and not fix:
                        fix = day_num(y, p.m, p.d)
                out.append({'id': finding_id('far', js_str(e['id']) + js_str(e['day'])), 'type': 'far-date', 'level': 'check',
                            'ids': [e['id']], 'calendar': e['calendar'], 'title': short_date(e['day'], True) + ' is far from the rest',
                            'detail': '\u201c' + e['title'] + '\u201d is ' + plural(js_round(abs(e['day'] - median) / 30), 'month')
                            + ' away from the other dates in ' + js_str(src_name(sid)) + '. The year may be a typo.',
                            'cells': _cells([e]),
                            'fixes': [{'id': 'move:' + js_str(fix), 'label': 'Move to ' + short_date(fix, True)},
                                      {'id': 'keep', 'label': 'It is right'}] if fix else []})
    # --- in the past -------------------------------------------------------------------------------
    past = [e for e in live if (e['endDay'] <= ctx['ref'] if e.get('allDay') else e['endDay'] < ctx['ref']) and e.get('kind') != 'imported']
    if past and len(past) < len(live):
        out.append({'id': finding_id('past', len(past)), 'type': 'past', 'level': 'note', 'ids': [e['id'] for e in past],
                    'title': plural(len(past), 'event') + ' already over',
                    'detail': 'Before today (' + short_date(ctx['ref'], True) + '). They are still included; leave them out under Send if nobody needs them.',
                    'cells': [], 'fixes': []})
    cancelled = [e for e in events if e.get('status') == 'CANCELLED']
    if cancelled:
        out.append({'id': finding_id('cancelled', len(cancelled)), 'type': 'cancelled', 'level': 'note',
                    'ids': [e['id'] for e in cancelled], 'title': plural(len(cancelled), 'event') + ' marked cancelled',
                    'detail': 'They are kept out of the calendars and the hours.', 'cells': [], 'fixes': []})
    rank = {'fix': 0, 'check': 1, 'note': 2}
    sort_cmp(out, lambda a, b: rank[a['level']] - rank[b['level']])
    # a calendar full of double bookings should not bury everything else: at most 40 of a kind
    seen, kept, extra = {}, [], {}
    for f in out:
        seen[f['type']] = seen.get(f['type'], 0) + 1
        if seen[f['type']] <= FINDINGS_CAP:
            kept.append(f)
        else:
            x = extra.setdefault(f['type'], {'n': 0, 'level': f['level'], 'ids': []})
            x['n'] += 1
            x['ids'].extend(f.get('ids') or [])
    for t, x in extra.items():
        kept.append({'id': finding_id('more', t + js_str(x['n'])), 'type': 'more', 'level': 'note', 'ids': x['ids'][:2000],
                     'title': 'And ' + plural(x['n'], 'more finding') + ' like those above',
                     'detail': 'Only the first ' + js_str(FINDINGS_CAP) + ' of each kind are listed. Fix the ones above, or check the file itself if there are this many.',
                     'cells': [], 'fixes': []})
    return kept
