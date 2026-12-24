"""Calendar files in: iCalendar (.ics) from Google, Outlook and Apple, and the
older vCalendar (.vcs) some phones still export (a port of src/model/50-ics.js).

Repeating events are expanded (RRULE, EXDATE, RDATE, moved and cancelled
occurrences), time zones are honoured, including Outlook's Windows names,
and everything is shown in the chosen time zone.
"""

from .core import (clean, cp1252_decode, day_num, days_in_month, from_day_num, hash_text, iso_date, nth_weekday,
                   utf8_decode, utf8_encode, valid_date, valid_utf8, weekday)
from .extract import make_event
from .jscompat import (INF, JSError, at, exec_, jdiv, jmod, js_keys, js_number, js_round, js_str,
                       json_stringify, jsslice, replace, rx, sort_cmp, split, test, trim, truthy)
from .zones import offset_at, proper_name, utc_to_wall, wall_status, wall_to_utc, zone_ok  # noqa: F401 (re-exported)

WINDOWS_ZONES = {
    'gmt standard time': 'Europe/London', 'greenwich standard time': 'Atlantic/Reykjavik', 'utc': 'UTC',
    'coordinated universal time': 'UTC',
    'w. europe standard time': 'Europe/Berlin', 'central europe standard time': 'Europe/Prague',
    'central european standard time': 'Europe/Warsaw',
    'romance standard time': 'Europe/Paris', 'e. europe standard time': 'Europe/Chisinau', 'gtb standard time': 'Europe/Bucharest',
    'fle standard time': 'Europe/Kiev', 'russian standard time': 'Europe/Moscow', 'eastern standard time': 'America/New_York',
    'central standard time': 'America/Chicago', 'mountain standard time': 'America/Denver',
    'pacific standard time': 'America/Los_Angeles',
    'singapore standard time': 'Asia/Singapore', 'china standard time': 'Asia/Shanghai', 'tokyo standard time': 'Asia/Tokyo',
    'india standard time': 'Asia/Kolkata', 'aus eastern standard time': 'Australia/Sydney',
    'w. australia standard time': 'Australia/Perth',
    'new zealand standard time': 'Pacific/Auckland', 'korea standard time': 'Asia/Seoul', 'taipei standard time': 'Asia/Taipei',
    'arabian standard time': 'Asia/Dubai', 'south africa standard time': 'Africa/Johannesburg',
    'israel standard time': 'Asia/Jerusalem',
    'turkey standard time': 'Europe/Istanbul', 'hong kong standard time': 'Asia/Hong_Kong',
    'malay peninsula standard time': 'Asia/Kuala_Lumpur',
}


def resolve_zone_name(tzid, vtz=None):
    if not truthy(tzid):
        return None
    t = replace('^"|"$', js_str(tzid), '', 'g')
    t = replace('^\\/+', t, '')
    # "/mozilla.org/20070129_1/Europe/London" keeps only the zone; "America/Argentina/Buenos_Aires" is a zone already
    if not zone_ok(t):
        # drop leading parts one at a time until what is left is a zone
        parts = t.split('/')
        for i in range(1, len(parts) - 1):
            tail = '/'.join(parts[i:])
            if zone_ok(tail):
                t = tail
                break
    if zone_ok(t):
        # "europe/london" is accepted, but written back with its proper capitals
        return proper_name(t)
    w = WINDOWS_ZONES.get(t.lower())
    if w:
        return w
    m = exec_('\\(UTC([+-]\\d\\d:\\d\\d)?\\)\\s*(.*)$', t, 'i')
    if m:
        g2 = m.group(2)
        if test('london|edinburgh|dublin|lisbon', g2, 'i'):
            return 'Europe/London'
        if test('amsterdam|berlin|rome|stockholm|vienna', g2, 'i'):
            return 'Europe/Berlin'
        if test('prague|bratislava|budapest', g2, 'i'):
            return 'Europe/Prague'
        if test('brussels|copenhagen|madrid|paris', g2, 'i'):
            return 'Europe/Paris'
        if test('singapore|kuala', g2, 'i'):
            return 'Asia/Singapore'
        if test('eastern time', g2, 'i'):
            return 'America/New_York'
        if test('pacific time', g2, 'i'):
            return 'America/Los_Angeles'
        if not m.group(1):
            return 'UTC'
    if isinstance(vtz, dict) and isinstance(vtz.get(js_str(tzid)), list):
        return 'vtz:' + js_str(tzid)
    return None


# --- reading the file -------------------------------------------------------------
_QP_LINE = rx('^[^:]*QUOTED-PRINTABLE[^:]*:', 'i')


def unfold_ics(text):
    raw = replace('\\r\\n?', replace('^\\ufeff', text, ''), '\n', 'g').split('\n')
    # vCalendar quoted-printable values carry on over lines that end in "="
    joined = []
    i = 0
    while i < len(raw):
        line = raw[i]
        if _QP_LINE.search(line):
            while line.endswith('=') and i + 1 < len(raw):
                i += 1
                line = line[:-1] + raw[i]
        joined.append(line)
        i += 1
    return replace('\\n[ \\t]', '\n'.join(joined), '', 'g').split('\n')


_HEX2 = rx('^[0-9A-F]{2}$', 'i')


def decode_qp(s, charset=None):
    out = bytearray()
    i = 0
    while i < len(s):
        if s[i] == '=' and _HEX2.search(s[i + 1:i + 3]):
            out.append(int(s[i + 1:i + 3], 16))
            i += 3
            continue
        out += utf8_encode(s[i])
        i += 1
    arr = bytes(out)
    cs = js_str(charset) if truthy(charset) else 'utf-8'
    return utf8_decode(arr) if test('utf-?8', cs, 'i') or valid_utf8(arr, 0) else cp1252_decode(arr)


def parse_prop_line(line):
    i = 0
    in_q = False
    n = len(line)
    while i < n:
        c = line[i]
        if c == '"':
            in_q = not in_q
        elif c == ':' and not in_q:
            break
        i += 1
    if i >= n:
        return None
    head, value = line[:i], line[i + 1:]
    parts = []
    cur = ''
    q = False
    for c in head:
        if c == '"':
            q = not q
            continue
        if c == ';' and not q:
            parts.append(cur)
            cur = ''
            continue
        cur += c
    parts.append(cur)
    name = replace('^ITEM\\d+\\.', parts.pop(0).upper(), '')
    params = {}
    for p in parts:
        e = p.find('=')
        if e < 0:
            params[p.upper()] = True  # vCalendar 1.0 bare params like QUOTED-PRINTABLE
        else:
            params[p[:e].upper()] = p[e + 1:]
    if truthy(params.get('QUOTED-PRINTABLE')):
        params['ENCODING'] = 'QUOTED-PRINTABLE'
    return {'name': name, 'params': params, 'value': value}


_UNESCAPE = rx('\\\\([\\\\;,nN])', 'g')


def unescape_text(v):
    return _UNESCAPE.sub(lambda m: '\n' if m.group(1) in 'nN' else m.group(1), v)


def parse_ics(text):
    lines = unfold_ics(text)
    root = {'type': 'ROOT', 'props': [], 'children': []}
    stack = [root]
    for line in lines:
        if not trim(line):
            continue
        p = parse_prop_line(line)
        if not p:
            continue
        if p['name'] == 'BEGIN':
            comp = {'type': trim(p['value']).upper(), 'props': [], 'children': []}
            stack[-1]['children'].append(comp)
            stack.append(comp)
            continue
        if p['name'] == 'END':
            if len(stack) > 1:
                stack.pop()
            continue
        enc = p['params'].get('ENCODING')
        if truthy(enc) and test('quoted-printable', js_str(enc), 'i'):
            p['value'] = decode_qp(p['value'], p['params'].get('CHARSET'))
        stack[-1]['props'].append(p)
    cals = [c for c in root['children'] if c['type'] == 'VCALENDAR']
    if not cals:
        raise JSError('This is not a calendar file: it has no BEGIN:VCALENDAR.')
    return cals


def prop(comp, name):
    for p in comp['props']:
        if p['name'] == name:
            return p
    return None


def props_all(comp, name):
    return [p for p in comp['props'] if p['name'] == name]


def _value(p):
    return p['value'] if p else None


_ICS_DATE = rx('^(\\d{4})(\\d{2})(\\d{2})(?:T(\\d{2})(\\d{2})(\\d{2})?(Z)?)?$')


def parse_ics_date(v):
    """"20270104", "20270104T070000", "20270104T070000Z" -> {'day', 'min' (None for a date), 'utc'}."""
    m = _ICS_DATE.search(trim(js_str(v)))
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if not valid_date(y, mo, d):
        return None
    return {'day': day_num(y, mo, d), 'min': int(m.group(4)) * 60 + int(m.group(5)) if m.group(4) is not None else None,
            'utc': bool(m.group(7))}


_ICS_DUR = rx('^([+-])?P(?:(\\d+)W)?(?:(\\d+)D)?(?:T(?:(\\d+)H)?(?:(\\d+)M)?(?:(\\d+)S)?)?$')


def parse_ics_duration(v):
    m = _ICS_DUR.search(trim(js_str(v)))
    if not m:
        return None

    def g(i):
        return int(m.group(i)) if m.group(i) else 0
    mins = g(2) * 7 * 1440 + g(3) * 1440 + g(4) * 60 + g(5) + g(6) // 60
    return -mins if m.group(1) == '-' else mins


# --- time zones defined inside the file (VTIMEZONE) --------------------------------
def parse_offset(v):
    m = exec_('^([+-])(\\d\\d)(\\d\\d)', v or '')
    return (-1 if m.group(1) == '-' else 1) * (int(m.group(2)) * 60 + int(m.group(3))) if m else 0


def read_vtimezones(cal):
    out = {}
    for vt in [c for c in cal['children'] if c['type'] == 'VTIMEZONE']:
        tzid = _value(prop(vt, 'TZID'))
        if not tzid:
            continue
        obs = []
        for o in vt['children']:
            if o['type'] not in ('STANDARD', 'DAYLIGHT'):
                continue
            rr = prop(o, 'RRULE')
            obs.append({'type': o['type'], 'start': parse_ics_date(_value(prop(o, 'DTSTART')) or '19700101T000000'),
                        'from': parse_offset(_value(prop(o, 'TZOFFSETFROM'))), 'to': parse_offset(_value(prop(o, 'TZOFFSETTO'))),
                        'rrule': parse_rrule(rr['value']) if rr else None})
        out[tzid] = obs
    return out


def _nth_weekday(y, m, wd, n):
    """nth_weekday that gives NaN, as the JS does, for a month outside 1-12."""
    if n <= 0 and days_in_month(y, m) is None:
        return float('nan')
    return nth_weekday(y, m, wd, n)


def vtz_offset_at_wall(obs, day, minutes):
    """Find the latest onset (in local wall time) at or before this moment."""
    y = from_day_num(day).y
    best, best_at = None, -INF
    for o in obs:
        onsets = []
        rr = o['rrule']
        if rr and rr.get('BYMONTH') is not None:
            for yy in (y - 1, y):
                for mo in rr['BYMONTH']:
                    for bd in rr.get('BYDAY') or []:
                        onsets.append(_nth_weekday(yy, mo, bd['wd'], bd['n'] if truthy(bd['n']) else 1) * 1440
                                      + ((o['start']['min'] or 0) if o['start'] else 0))
        elif o['start']:
            onsets.append(o['start']['day'] * 1440 + (o['start']['min'] or 0))
        for when in onsets:
            if when <= day * 1440 + minutes and when > best_at:
                best_at, best = when, o
    if not best:
        best = obs[0] if obs else None
    return best['to'] if best else 0


# --- repeating events ----------------------------------------------------------------
WD_CODES = {'MO': 0, 'TU': 1, 'WE': 2, 'TH': 3, 'FR': 4, 'SA': 5, 'SU': 6}
_WHOLE = rx('^[+-]?\\d+$')
_DIGITS = rx('^\\d+$')
_BYDAY = rx('^([+-]?\\d+)?(MO|TU|WE|TH|FR|SA|SU)$', 'i')


def parse_rrule(v):
    r = {}
    for part in js_str(v).split(';'):
        e = part.find('=')
        if e < 0:
            continue
        k, val = part[:e].upper(), part[e + 1:]
        if k == 'BYDAY':
            lst = []
            for x in val.split(','):
                m = _BYDAY.search(trim(x))
                if m:
                    lst.append({'n': js_number(m.group(1)) if m.group(1) else 0, 'wd': WD_CODES[m.group(2).upper()]})
            r['BYDAY'] = lst
        elif k in ('BYMONTH', 'BYMONTHDAY', 'BYSETPOS', 'BYYEARDAY', 'BYWEEKNO'):
            r[k] = [int(trim(x)) for x in val.split(',') if _WHOLE.search(trim(x))]
        elif k in ('COUNT', 'INTERVAL'):
            if _DIGITS.search(trim(val)):
                r[k] = int(trim(val))
        elif k == 'UNTIL':
            r['UNTIL'] = parse_ics_date(val)
        else:
            r[k] = val.upper()
    if not truthy(r.get('INTERVAL')) or r['INTERVAL'] < 1:
        r['INTERVAL'] = 1
    return r


def parse_vcs_rule(v):
    """vCalendar 1.0: "W1 MO TU #10", "D2 #0", "MD1 15 #5", "YM1 6 20271231T000000Z"."""
    m = exec_('^(D|W|MP|MD|YM|YD)(\\d+)\\s*(.*)$', trim(js_str(v)), 'i')
    if not m:
        return None
    interval = js_number(m.group(2))
    r = {'INTERVAL': interval if truthy(interval) else 1}
    kind = m.group(1).upper()
    r['FREQ'] = 'DAILY' if kind == 'D' else 'WEEKLY' if kind == 'W' else 'MONTHLY' if kind[0] == 'M' else 'YEARLY'
    toks = [t for t in split('\\s+', m.group(3)) if t]
    days, nums = [], []
    ordinal = 0
    for t in toks:
        if test('^#\\d+$', t):
            c = js_number(t[1:])
            if c > 0:
                r['COUNT'] = c
        elif test('^\\d{8}T\\d{6}Z?$', t):
            r['UNTIL'] = parse_ics_date(t)
        elif test('^[1-5][+-]$', t):
            ordinal = (-1 if t[1] == '-' else 1) * int(t[0])
        elif test('^(MO|TU|WE|TH|FR|SA|SU)$', t, 'i'):
            days.append({'n': ordinal, 'wd': WD_CODES[t.upper()]})
        elif test('^\\d+$', t):
            nums.append(js_number(t))
    if days:
        r['BYDAY'] = days
    if nums and kind == 'MD':
        r['BYMONTHDAY'] = nums
    if nums and kind == 'YM':
        r['BYMONTH'] = nums
    return r


def _num_sort(lst):
    return sort_cmp(lst, lambda a, b: a - b)


def expand_rule(rule, start_day, until_day=None, cap=None, from_day=None):
    """Expand a rule in local wall time. Returns day numbers (the time of day stays the start's).

    DTSTART is always the first occurrence and counts towards COUNT. Occurrences before
    from_day are counted but not returned, so an old daily rule still reaches this year.
    """
    out = []
    limit = cap or 2000
    sp = from_day_num(start_day)
    until_d = rule['UNTIL']['day'] if rule.get('UNTIL') else INF
    stop = min(until_d, until_day if until_day is not None else INF)
    count = rule['COUNT'] if truthy(rule.get('COUNT')) else INF
    frm = from_day if from_day is not None else -INF
    produced = [0]
    hit_window = [False]
    if start_day <= stop:
        produced[0] = 1
        if start_day >= frm:
            out.append(start_day)
    bymonth = rule.get('BYMONTH')
    byday = rule.get('BYDAY')
    bymonthday = rule.get('BYMONTHDAY')
    interval = rule['INTERVAL']

    def accept(dlist):
        _num_sort(dlist)
        if rule.get('BYSETPOS') is not None:
            n = len(dlist)
            picked = [at(dlist, p - 1) if p > 0 else at(dlist, n + p) for p in rule['BYSETPOS']]
            dlist = _num_sort([x for x in picked if x is not None])
        for d in dlist:
            if d <= start_day:
                continue
            if d > stop:
                if d <= until_d:
                    hit_window[0] = True
                return False
            if produced[0] >= count or len(out) >= limit:
                return False
            produced[0] += 1
            if d >= frm and (not out or out[-1] != d):
                out.append(d)
        return True

    def month_days(y, m):
        days = None
        dim = days_in_month(y, m)
        if bymonthday is not None:
            days = []
            for x in bymonthday:
                v = x if x > 0 else (dim + x + 1 if dim is not None else float('nan'))
                if dim is not None and 1 <= v <= dim:
                    days.append(day_num(y, m, v))
        if byday is not None:
            byd = []
            for bd in byday:
                if truthy(bd['n']):
                    dd = _nth_weekday(y, m, bd['wd'], bd['n'])
                    if from_day_num(dd).m == m:
                        byd.append(dd)
                elif dim is not None:
                    for d in range(1, dim + 1):
                        dn = day_num(y, m, d)
                        if weekday(dn) == bd['wd']:
                            byd.append(dn)
            days = [d for d in days if d in byd] if days is not None else byd
        if days is None:
            days = [day_num(y, m, sp.d)] if dim is not None and sp.d <= dim else []
        return days

    guard = 0
    freq = rule.get('FREQ')
    if freq == 'DAILY':
        d = start_day
        while guard < 50000:
            guard += 1
            p = from_day_num(d)
            if (bymonth is not None and p.m not in bymonth) or \
               (byday is not None and not any(b['wd'] == weekday(d) for b in byday)) or \
               (bymonthday is not None and p.d not in bymonthday):
                if d > stop:
                    break
                d += interval
                continue
            if not accept([d]):
                break
            d += interval
    elif freq == 'WEEKLY':
        wkst = WD_CODES.get(rule.get('WKST')) if WD_CODES.get(rule.get('WKST')) is not None else 0
        week_start = start_day - jmod(weekday(start_day) - wkst + 7, 7)
        wds = [b['wd'] for b in byday] if byday is not None else [weekday(start_day)]
        while guard < 20000:
            guard += 1
            days = [week_start + jmod(wd - wkst + 7, 7) for wd in wds]
            days = [d for d in days if bymonth is None or from_day_num(d).m in bymonth]
            if not accept(days):
                break
            if week_start > stop:
                break
            week_start += 7 * interval
    elif freq == 'MONTHLY':
        y, m = sp.y, sp.m
        while guard < 6000:
            guard += 1
            if bymonth is None or m in bymonth:
                if not accept(month_days(y, m)):
                    break
            if day_num(y, m, 1) > stop:
                break
            m += interval
            while m > 12:
                m -= 12
                y += 1
    elif freq == 'YEARLY':
        y = sp.y
        while guard < 500:
            guard += 1
            days = []
            months = bymonth if bymonth is not None else [sp.m]
            if bymonth is None and rule.get('BYYEARDAY') is not None:
                days = [day_num(y, 1, 1) + n - 1 if n > 0 else day_num(y, 12, 31) + n + 1 for n in rule['BYYEARDAY']]
            else:
                for m in months:
                    days = days + month_days(y, m)
            if not accept(days):
                break
            if day_num(y, 1, 1) > stop:
                break
            y += interval
    else:
        accept([start_day])
    capped = len(out) >= limit or (hit_window[0] and not truthy(rule.get('COUNT')) and not truthy(rule.get('UNTIL')))
    return {'days': out, 'capped': capped}


_HTMLISH = rx('<\\/?[a-z][^>]*>', 'i')
_TAGS = rx('<[^>]+>', 'g')


def ics_to_events(text, opts=None, source_id=None):
    """Turn the parsed calendar into events in the chosen time zone."""
    opts = opts or {}
    sid = js_str(source_id) if source_id is not None else 'undefined'
    view_tz = opts.get('tz') or 'Europe/London'
    cals = parse_ics(text)
    events, issues = [], []
    st = {'seq': 0, 'todos': 0, 'capped': 0, 'floating': 0}
    window_start = opts['windowStart'] if opts.get('windowStart') is not None else -INF
    if opts.get('windowEnd') is not None:
        window_end = opts['windowEnd']
    else:
        window_end = opts['ref'] + 3 * 366 if opts.get('ref') is not None else INF
    cal_names = []
    unknown_zones = {}
    for cal in cals:
        vtz = read_vtimezones(cal)
        cal_name = _value(prop(cal, 'X-WR-CALNAME'))
        if cal_name:
            cal_names.append(unescape_text(cal_name))
        file_tz = resolve_zone_name(_value(prop(cal, 'X-WR-TIMEZONE')), vtz)
        version = _value(prop(cal, 'VERSION')) or '2.0'
        st['todos'] += len([c for c in cal['children'] if c['type'] == 'VTODO'])
        vevents = [c for c in cal['children'] if c['type'] == 'VEVENT']
        overrides = {}
        for ve in vevents:
            if prop(ve, 'RECURRENCE-ID'):
                overrides.setdefault(_value(prop(ve, 'UID')) or '', []).append(ve)

        def zone_of(p, vtz=vtz, file_tz=file_tz):
            if not p:
                return view_tz
            d = parse_ics_date(p['value'])
            if d and d['utc']:
                return 'UTC'
            tzid = p['params'].get('TZID')
            if truthy(tzid):
                z = resolve_zone_name(tzid, vtz)
                if z:
                    return z
                # the JS keeps these in a plain object, where "__proto__" never becomes a key
                if js_str(tzid) != '__proto__':
                    unknown_zones[js_str(tzid)] = True
                return file_tz or view_tz
            if d and d['min'] is not None:
                st['floating'] += 1
            return file_tz or view_tz

        def to_zone_wall(ms, zone, vtz=vtz):
            """A UTC moment as wall time in the event's own zone, including zones defined in the file."""
            if zone.startswith('vtz:'):
                obs = vtz[zone[4:]]
                first = utc_to_wall(ms, 'UTC')
                off1 = vtz_offset_at_wall(obs, first['day'], first['min'])
                w1 = utc_to_wall(ms + off1 * 60000, 'UTC')
                off2 = vtz_offset_at_wall(obs, w1['day'], w1['min'])
                return utc_to_wall(ms + off2 * 60000, 'UTC')
            return utc_to_wall(ms, zone)

        def to_utc_ms(day, minutes, zone, vtz=vtz):
            if zone.startswith('vtz:'):
                off = vtz_offset_at_wall(vtz[zone[4:]], day, minutes)
                return day * 86400000 + (minutes - off) * 60000
            return wall_to_utc(day, minutes, zone)

        def instance_event(ve, start_local, zone, all_day, dur_min, uid, inst_tag, override_of, to_utc_ms=to_utc_ms):
            start = end = None
            if all_day:
                day = start_local['day']
                end_day = start_local['day'] + max(1, js_round(jdiv(dur_min, 1440)))
            else:
                s_ms = to_utc_ms(start_local['day'], start_local['min'], zone)
                a, b = utc_to_wall(s_ms, view_tz), utc_to_wall(s_ms + dur_min * 60000, view_tz)
                day, start, end_day, end = a['day'], a['min'], b['day'], b['min']

            def g(n):
                p = prop(ve, n)
                return unescape_text(p['value']) if p else ''
            cats = [x for x in (clean(c) for c in g('CATEGORIES').split(',')) if x]
            key_p = g('X-PENCILLED-KEY')
            cal2 = (g('X-PENCILLED-CALENDAR') or opts.get('calendarName') or (cal_names[0] if cal_names else None)
                    or opts.get('defaultCalendarName') or 'Calendar')
            status = (g('STATUS') or 'CONFIRMED').upper()
            tag = ('|' + inst_tag) if inst_tag else ''
            seqv = js_number(g('SEQUENCE'))
            eid = sid + ':' + str(st['seq'])
            st['seq'] += 1
            ev = make_event({'id': eid, 'key': key_p if key_p else 'uid:' + uid + tag, 'calendar': cal2,
                             'title': g('SUMMARY') or '(no title)', 'day': day, 'start': start, 'allDay': all_day,
                             'location': g('LOCATION'), 'notes': jsslice(g('DESCRIPTION'), 0, 2000),
                             'category': cats[0] if cats else '', 'kind': 'imported',
                             'status': 'CANCELLED' if status == 'CANCELLED' else ('TENTATIVE' if status == 'TENTATIVE' else 'CONFIRMED'),
                             'uid': uid + tag, 'seq': seqv if truthy(seqv) else 0,
                             'src': {'sourceId': source_id, 'uid': uid, 'text': g('SUMMARY')}})
            ev['endDay'] = end_day
            if not all_day:
                ev['end'] = end
            if status == 'TENTATIVE':
                ev['tentative'] = True
            if ev['notes'] and _HTMLISH.search(ev['notes']):
                ev['notes'] = clean(_TAGS.sub(' ', ev['notes']))
            ev['transp'] = g('TRANSP')
            if override_of:
                ev['moved'] = True
            return ev

        for ve in vevents:
            if prop(ve, 'RECURRENCE-ID'):
                continue
            uid = _value(prop(ve, 'UID')) or ('no-uid-' + hash_text(json_stringify([p['value'] for p in ve['props']])))
            ds = prop(ve, 'DTSTART')
            if not ds:
                issues.append({'type': 'unread', 'text': (_value(prop(ve, 'SUMMARY')) or 'An event') + ' has no start'})
                continue
            s = parse_ics_date(ds['value'])
            if not s:
                issues.append({'type': 'unread', 'text': 'start "' + ds['value'] + '" could not be read'})
                continue
            zone = zone_of(ds)
            all_day = s['min'] is None or ds['params'].get('VALUE') == 'DATE'
            de, du = prop(ve, 'DTEND'), prop(ve, 'DURATION')
            dur_min = 1440 if all_day else 0
            if de:
                e = parse_ics_date(de['value'])
                if e:
                    if all_day:
                        dur_min = (e['day'] - s['day']) * 1440
                    else:
                        ez = zone_of(de)
                        s_ms = to_utc_ms(s['day'], s['min'], zone)
                        e_ms = to_utc_ms(e['day'], 0 if e['min'] is None else e['min'], ez)
                        dur_min = max(0, js_round(jdiv(e_ms - s_ms, 60000)))
            elif du:
                d = parse_ics_duration(du['value'])
                if d is not None:
                    dur_min = d
            # Outlook marks some all-day events as midnight to midnight
            ms_all = _value(prop(ve, 'X-MICROSOFT-CDO-ALLDAYEVENT'))
            if not all_day and test('true', ms_all or '', 'i') and s['min'] == 0 and jmod(dur_min, 1440) == 0:
                all_day = True
            start_min = s['min'] or 0
            rr = prop(ve, 'RRULE')
            days = [s['day']]
            if rr:
                vcs = version == '1.0' or (test('^[DWMY]', rr['value']) and not test('FREQ=', rr['value'], 'i'))
                rule = parse_vcs_rule(rr['value']) if vcs else parse_rrule(rr['value'])
                if rule:
                    u = rule.get('UNTIL')
                    if u and u['utc'] and u['min'] is not None and not all_day:
                        loc = to_zone_wall(u['day'] * 86400000 + u['min'] * 60000, zone)
                        rule['UNTIL'] = {'day': loc['day'] - (1 if loc['min'] < start_min else 0)}
                    ex = expand_rule(rule, s['day'], window_end, 2000, opts['ref'] - 731 if opts.get('ref') is not None else None)
                    days = ex['days']
                    if ex['capped']:
                        st['capped'] += 1
            for p in props_all(ve, 'RDATE'):
                for v in p['value'].split(','):
                    d = parse_ics_date(v)
                    if d:
                        days.append(d['day'])
            ex_set = {}
            for p in props_all(ve, 'EXDATE'):
                for v in p['value'].split(','):
                    d = parse_ics_date(v)
                    if not d:
                        continue
                    if d['utc'] and d['min'] is not None and not all_day:
                        w = to_zone_wall(d['day'] * 86400000 + d['min'] * 60000, zone)
                        ex_set[w['day']] = True
                    else:
                        ex_set[d['day']] = True
            ovs = {}
            for o in overrides.get(uid, []):
                rd = parse_ics_date(prop(o, 'RECURRENCE-ID')['value'])
                if not rd:
                    continue
                d = rd['day']
                if rd['utc'] and rd['min'] is not None and not all_day:
                    d = to_zone_wall(rd['day'] * 86400000 + rd['min'] * 60000, zone)['day']
                ovs[d] = o
            seen = {}
            _num_sort(days)
            for d in days:
                if seen.get(d) or ex_set.get(d):
                    continue
                seen[d] = True
                if d < window_start or d > window_end:
                    continue
                inst_tag = iso_date(d) if (rr or len(days) > 1) else ''
                o = ovs.get(d)
                if o:
                    if test('CANCELLED', _value(prop(o, 'STATUS')) or '', 'i'):
                        continue
                    os_ = parse_ics_date(_value(prop(o, 'DTSTART')) or '')
                    if not os_:
                        continue
                    oz = zone_of(prop(o, 'DTSTART'))
                    o_all = os_['min'] is None
                    o_dur = dur_min
                    oe = prop(o, 'DTEND')
                    if oe:
                        e = parse_ics_date(oe['value'])
                        if e:
                            if o_all:
                                o_dur = (e['day'] - os_['day']) * 1440
                            else:
                                e_ms = to_utc_ms(e['day'], e['min'] or 0, zone_of(oe))
                                o_dur = js_round(jdiv(e_ms - to_utc_ms(os_['day'], os_['min'], oz), 60000))
                    events.append(instance_event(o, {'day': os_['day'], 'min': os_['min'] or 0}, oz, o_all, o_dur, uid, inst_tag, True))
                    continue
                events.append(instance_event(ve, {'day': d, 'min': start_min}, zone, all_day, dur_min, uid, inst_tag, False))
    for z in js_keys(unknown_zones):
        issues.append({'type': 'unknown-zone', 'text': z})
    if st['capped']:
        issues.append({'type': 'capped', 'count': st['capped']})
    if st['todos']:
        issues.append({'type': 'todos', 'count': st['todos']})
    return {'events': events, 'issues': issues, 'calendarNames': cal_names, 'floating': st['floating']}
