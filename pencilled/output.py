"""Files out (a port of src/model/70-output.js): iCalendar for Apple, Google and
Outlook (stable IDs so a second file updates rather than duplicates, the
time zone written in full for Outlook, reminders, optional weekly repeats),
Google and Outlook CSV, a spreadsheet CSV and .xlsx, and a message per
person to paste.
"""

from .checks import clock_changes, real_minutes
from .core import (WD3, day_num, days_in_month, from_day_num, hash_text, hm, hm12, hours_text, iso_date, nth_weekday,
                   pad2, pad4, plural, short_date, uk_date, us_date, weekday)
from .jscompat import (jceil, jdiv, jfloor, jmod, js_number, js_round, js_str, join, jsslice, nz, num_str, replace,
                       rx, sort_cmp, split, str_cmp_lt_gt, test, to_fixed, truthy)
from .zipfiles import write_zip
from .zones import offset_at, wall_to_utc

NOW_DEFAULT = day_num(2027, 1, 1) * 86400000 + 12 * 3600000


def ics_escape(s):
    t = js_str(s) if truthy(s) else ''
    t = t.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return replace('\\r?\\n', t, '\\n', 'g')


def fold_line(line):
    """Fold at 75 octets without splitting a character."""
    out = []
    cur = ''
    nbytes = 0
    limit = 75
    for ch in line:
        cp = ord(ch)
        n = 1 if cp < 0x80 else 2 if cp < 0x800 else 3 if cp < 0x10000 else 4
        if nbytes + n > limit:
            out.append(cur)
            cur = ' '
            nbytes = 1
            limit = 75
        cur += ch
        nbytes += n
    out.append(cur)
    return '\r\n'.join(out)


def ics_date(dn):
    p = from_day_num(dn)
    return pad4(p.y) + pad2(p.m) + pad2(p.d)


def ics_local(dn, minutes):
    minutes = nz(minutes)
    return ics_date(dn) + 'T' + pad2(jfloor(jdiv(minutes, 60))) + pad2(jmod(minutes, 60)) + '00'


def ics_utc(ms):
    ms = nz(ms)
    d = jfloor(jdiv(ms, 86400000))
    rem = js_round((ms - d * 86400000) / 1000)
    return ics_date(d) + 'T' + pad2(jfloor(jdiv(rem, 3600))) + pad2(jfloor(jdiv(jmod(rem, 3600), 60))) + pad2(jmod(rem, 60)) + 'Z'


def fmt_offset(minutes):
    s = '-' if minutes < 0 else '+'
    a = abs(minutes)
    return s + pad2(jfloor(jdiv(a, 60))) + pad2(jmod(a, 60))


def vtimezone(tz, year):
    """VTIMEZONE written from the zone's own rules for that year."""
    if not tz or tz == 'UTC':
        return []
    jan = offset_at(day_num(year, 1, 15) * 86400000, tz)
    jul = offset_at(day_num(year, 7, 15) * 86400000, tz)
    lines = ['BEGIN:VTIMEZONE', 'TZID:' + js_str(tz)]
    names = {'std': 'GMT', 'dst': 'BST'} if tz == 'Europe/London' else None
    if jan == jul:
        lines += ['BEGIN:STANDARD', 'DTSTART:19700101T000000', 'TZOFFSETFROM:' + fmt_offset(jan), 'TZOFFSETTO:' + fmt_offset(jan)]
        lines += ['END:STANDARD', 'END:VTIMEZONE']
        return lines
    for c in clock_changes(year, tz):
        to_off = offset_at(c['ms'] + 60000, tz)
        from_off = to_off - c['delta']
        is_dst = to_off > min(jan, jul)
        p = from_day_num(c['day'])
        dim = days_in_month(p.y, p.m)
        n = -1 if p.d > dim - 7 else jceil(p.d / 7)
        wd = ['MO', 'TU', 'WE', 'TH', 'FR', 'SA', 'SU'][weekday(c['day'])]
        d1970 = nth_weekday(1970, p.m, weekday(c['day']), n)
        kind = 'DAYLIGHT' if is_dst else 'STANDARD'
        lines += ['BEGIN:' + kind, 'DTSTART:' + ics_local(d1970, c['atMin']),
                  'RRULE:FREQ=YEARLY;BYMONTH=' + js_str(p.m) + ';BYDAY=' + js_str(n) + wd,
                  'TZOFFSETFROM:' + fmt_offset(from_off), 'TZOFFSETTO:' + fmt_offset(to_off)]
        if names:
            lines.append('TZNAME:' + (names['dst'] if is_dst else names['std']))
        lines.append('END:' + kind)
    lines.append('END:VTIMEZONE')
    return lines


def uid_for(ev, series=None):
    # an event read from someone else's calendar keeps its own ID (one per occurrence)
    if ev.get('kind') == 'imported' and ev.get('uid') and test('^uid:', js_str(ev.get('key'))):
        return replace('[^\\x21-\\x7e]', ev['uid'].replace('|', '-'), '', 'g')
    return hash_text(js_str(series or '') + '|' + js_str(ev.get('key'))) + '@pencilled-in'


def event_title(ev, opts=None):
    t = ev['title']
    if ev.get('tentative') and ev.get('allDay') and not test('tbc|tba', t, 'i'):
        t += ' (time TBC)'
    if opts and opts.get('titlePrefix'):
        t = js_str(opts['titlePrefix']) + t
    if opts and opts.get('withName') and ev.get('calendar'):
        t = ev['calendar'] + ': ' + t
    return t


def join_repeats(events):
    """Group weekly repeats: same person, title, time, length and place on the same weekday."""
    groups = {}
    singles = []
    for e in events:
        if e.get('status') == 'CANCELLED' or e.get('kind') in ('leave', 'imported'):
            singles.append(e)
            continue
        k = join([e.get('calendar'), e.get('title'), 'all' if e.get('allDay') else e.get('start'),
                  '' if e.get('allDay') else (e['endDay'] - e['day']) * 1440 + nz(e.get('end')) - nz(e.get('start')),
                  e.get('location'), e.get('notes'), weekday(e['day']), e.get('status'), e.get('category')], '\u0001')
        groups.setdefault(k, []).append(e)
    series = []
    for k in groups:
        lst = sort_cmp(groups[k], lambda a, b: a['day'] - b['day'])
        # split into runs where the gaps are whole weeks, at most four
        run = [lst[0]]
        runs = []
        for i in range(1, len(lst)):
            gap = lst[i]['day'] - lst[i - 1]['day']
            if gap > 0 and gap % 7 == 0 and gap <= 28:
                run.append(lst[i])
            else:
                runs.append(run)
                run = [lst[i]]
        runs.append(run)
        for r in runs:
            steps = jdiv(r[-1]['day'] - r[0]['day'], 7) + 1
            missing = steps - len(r)
            if len(r) >= 3 and missing <= max(1, len(r) // 3):
                present = {e['day'] for e in r}
                ex = []
                d = r[0]['day']
                while d <= r[-1]['day']:
                    if d not in present:
                        ex.append(d)
                    d += 7
                series.append({'first': r[0], 'members': r, 'count': steps, 'exdates': ex})
            else:
                singles.extend(r)
    return {'series': series, 'singles': singles}


def _alarm_ok(alarm):
    if alarm is None or alarm == '':
        return False
    v = js_number(alarm) if isinstance(alarm, str) else alarm
    return v == v and v >= 0


def vevent_lines(ev, opts, extra=None):
    tz = opts.get('tz') or 'Europe/London'
    L = ['BEGIN:VEVENT']
    override = opts.get('uidOverride')
    uid = override.get(ev.get('id')) if override else None
    L.append('UID:' + (extra['uid'] if extra and extra.get('uid') else (uid if truthy(uid) else uid_for(ev, opts.get('series')))))
    L.append('DTSTAMP:' + ics_utc(opts.get('now')))
    if ev.get('allDay'):
        L.append('DTSTART;VALUE=DATE:' + ics_date(ev['day']))
        L.append('DTEND;VALUE=DATE:' + ics_date(max(ev['endDay'], ev['day'] + 1)))
    elif tz == 'UTC':
        L.append('DTSTART:' + ics_utc(wall_to_utc(ev['day'], nz(ev['start']), 'UTC')))
        L.append('DTEND:' + ics_utc(wall_to_utc(ev['endDay'], nz(ev['end']), 'UTC')))
    else:
        L.append('DTSTART;TZID=' + tz + ':' + ics_local(ev['day'], ev['start']))
        L.append('DTEND;TZID=' + tz + ':' + ics_local(ev['endDay'], ev['end']))
    if extra and extra.get('rrule'):
        L.append('RRULE:' + extra['rrule'])
    if extra and extra.get('exdates'):
        if ev.get('allDay'):
            L.append('EXDATE;VALUE=DATE:' + ','.join(ics_date(d) for d in extra['exdates']))
        elif tz == 'UTC':
            L.append('EXDATE:' + ','.join(ics_utc(wall_to_utc(d, nz(ev['start']), 'UTC')) for d in extra['exdates']))
        else:
            L.append('EXDATE;TZID=' + tz + ':' + ','.join(ics_local(d, ev['start']) for d in extra['exdates']))
    L.append('SUMMARY:' + ics_escape(event_title(ev, opts)))
    if ev.get('location'):
        L.append('LOCATION:' + ics_escape(ev['location']))
    desc = []
    if ev.get('notes'):
        desc.append(ev['notes'])
    src = ev.get('src')
    if opts.get('describeSource') and src and src.get('text') and ev.get('kind') != 'imported':
        desc.append('From the ' + (opts.get('sourceWord') or 'schedule') + ': ' + src['text'])
    if desc:
        L.append('DESCRIPTION:' + ics_escape('\n'.join(desc)))
    if ev.get('category'):
        L.append('CATEGORIES:' + ics_escape(ev['category']))
    if extra and extra.get('cancel'):
        status = 'CANCELLED'
    elif ev.get('tentative'):
        status = 'TENTATIVE'
    else:
        status = ev.get('status') or 'CONFIRMED'
    L.append('STATUS:' + status)
    L.append('TRANSP:' + ('TRANSPARENT' if ev.get('allDay') and ev.get('kind') != 'leave' else 'OPAQUE'))
    seq = extra['seq'] if extra and extra.get('seq') is not None else (ev.get('seq') if truthy(ev.get('seq')) else 0)
    L.append('SEQUENCE:' + js_str(seq))
    L.append('X-PENCILLED-KEY:' + ics_escape(ev.get('key')))
    if ev.get('calendar'):
        L.append('X-PENCILLED-CALENDAR:' + ics_escape(ev['calendar']))
    alarm = ev['alarm'] if ev.get('alarm') is not None else opts.get('alarm')
    if _alarm_ok(alarm) and not (extra and extra.get('cancel')) and not (ev.get('allDay') and opts.get('noAllDayAlarms')):
        L += ['BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + ics_escape(event_title(ev, opts)),
              'TRIGGER:-PT' + js_str(alarm) + 'M', 'END:VALARM']
    L.append('END:VEVENT')
    return L


def _by_day_start(a, b):
    return (a['day'] - b['day']) or (nz(a.get('start') or 0) - nz(b.get('start') or 0))


def to_ics(events, opts=None):
    """opts: {'name', 'tz', 'now' (ms), 'series', 'alarm' (minutes or None), 'titlePrefix',
    'join' (weekly repeats), 'cancelled': [events], 'seqFor': fn}."""
    o = {'tz': 'Europe/London', 'now': NOW_DEFAULT}
    o.update(opts or {})
    opts = o
    live = sort_cmp([e for e in events if e.get('status') != 'CANCELLED'],
                    lambda a, b: _by_day_start(a, b) or str_cmp_lt_gt(a['calendar'], b['calendar']))
    L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Pencilled in//Schedules to calendars//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    if opts.get('name'):
        L.append('X-WR-CALNAME:' + ics_escape(opts['name']))
    if opts.get('tz') != 'UTC':
        L.append('X-WR-TIMEZONE:' + js_str(opts.get('tz')))
    cancelled = opts.get('cancelled') or []
    years = [from_day_num(e['day']).y for e in live + list(cancelled)]
    year = years[0] if years else 2027
    if any(not e.get('allDay') for e in live) or any(not e.get('allDay') for e in cancelled):
        L += vtimezone(opts.get('tz'), year)
    seq_for = opts.get('seqFor') or (lambda e: e.get('seq') if truthy(e.get('seq')) else 0)
    if opts.get('join'):
        j = join_repeats(live)
        for s in j['series']:
            ev = s['first']
            # the series keeps its ID when a week is added or dropped, so a fresh copy replaces the old one
            ident = join([ev.get('calendar'), ev.get('title'), 'all' if ev.get('allDay') else ev.get('start'), WD3[weekday(ev['day'])],
                          ev.get('location'), ev['day']], '|')
            uid = hash_text(js_str(opts.get('series') or '') + '|series|' + ident) + '@pencilled-in'
            L += vevent_lines(ev, opts, {'uid': uid, 'rrule': 'FREQ=WEEKLY;COUNT=' + js_str(s['count']), 'exdates': s['exdates'],
                                         'seq': seq_for(ev)})
        for ev in sort_cmp(j['singles'], _by_day_start):
            L += vevent_lines(ev, opts, {'seq': seq_for(ev)})
    else:
        for ev in live:
            L += vevent_lines(ev, opts, {'seq': seq_for(ev)})
    for ev in cancelled:
        L += vevent_lines(ev, opts, {'cancel': True, 'seq': seq_for(ev)})
    L.append('END:VCALENDAR')
    return '\r\n'.join(fold_line(x) for x in L) + '\r\n'


# --- spreadsheets ------------------------------------------------------------------------
_CSV_QUOTE = rx('[",\\r\\n]')
_CSV_EDGE = rx('^\\s|\\s$')


def csv_field(v):
    s = '' if v is None else js_str(v)
    return '"' + s.replace('"', '""') + '"' if (_CSV_QUOTE.search(s) or _CSV_EDGE.search(s)) else s


def to_csv(rows):
    return '\r\n'.join(','.join(csv_field(v) for v in r) for r in rows) + '\r\n'


def sorted_live(events):
    return sort_cmp([e for e in events if e.get('status') != 'CANCELLED'],
                    lambda a, b: str_cmp_lt_gt(a['calendar'], b['calendar']) or (a['day'] - b['day'])
                    or (nz(a.get('start') or 0) - nz(b.get('start') or 0)))


def _hours2(mins):
    return to_fixed(jdiv(js_round(mins / 60 * 100), 100), 2)


def event_rows(events, tz=None):
    rows = [['Calendar', 'Date', 'Day', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']]
    for e in sorted_live(events):
        mins = real_minutes(e, tz or 'Europe/London')
        all_day = e.get('allDay')
        rows.append([e['calendar'], iso_date(e['day']), WD3[weekday(e['day'])], '' if all_day else hm(e['start']),
                     '' if all_day else hm(e['end']), 'yes' if e['endDay'] > e['day'] and not all_day else '',
                     '' if all_day else _hours2(mins), e['title'], e.get('location'), e.get('category'),
                     'Tentative' if e.get('tentative') else 'Confirmed', e.get('notes')])
    return rows


def to_google_csv(events, opts=None):
    opts = opts or {}
    rows = [['Subject', 'Start Date', 'Start Time', 'End Date', 'End Time', 'All Day Event', 'Description', 'Location', 'Private']]
    for e in sorted_live(events):
        all_day = e.get('allDay')
        rows.append([event_title(e, opts), us_date(e['day']), '' if all_day else hm12(e['start']),
                     us_date(max(e['day'], e['endDay'] - 1)) if all_day else us_date(e['endDay']), '' if all_day else hm12(e['end']),
                     'True' if all_day else 'False', e.get('notes') or '', e.get('location') or '', 'False'])
    return to_csv(rows)


def to_outlook_csv(events, opts=None):
    opts = opts or {}
    fmt = us_date if opts.get('dateOrder') == 'mdy' else uk_date
    rows = [['Subject', 'Start Date', 'Start Time', 'End Date', 'End Time', 'All day event', 'Reminder on/off', 'Reminder Date',
             'Reminder Time', 'Categories', 'Description', 'Location', 'Show time as']]
    alarm = opts.get('alarm')
    for e in sorted_live(events):
        all_day = e.get('allDay')
        rem = alarm is not None and alarm != '' and not all_day
        a = js_number(alarm) if alarm is not None else 0
        rem_day = e['day']
        rem_min = 0 if all_day else e['start'] - (a if truthy(a) else 0)
        while rem_min < 0:
            rem_min += 1440
            rem_day -= 1
        rows.append([event_title(e, opts), fmt(e['day']), '' if all_day else hm(e['start']) + ':00',
                     fmt(max(e['day'] + 1, e['endDay'])) if all_day else fmt(e['endDay']), '' if all_day else hm(e['end']) + ':00',
                     'True' if all_day else 'False', 'True' if rem else 'False', fmt(rem_day) if rem else '',
                     hm(rem_min) + ':00' if rem else '', e.get('category') or '', e.get('notes') or '', e.get('location') or '',
                     '0' if all_day and e.get('kind') != 'leave' else '2'])
    return to_csv(rows)


# --- a real .xlsx: dates as dates, times as times, hours as numbers, a frozen heading row ---
_XML_CTRL = rx('[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f]', 'g')


def xml_esc(s):
    t = '' if s is None else js_str(s)
    t = t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')
    return _XML_CTRL.sub('', t)


def col_name(i):
    s = ''
    i += 1
    while i:
        m = (i - 1) % 26
        s = chr(65 + m) + s
        i = (i - 1) // 26
    return s


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


_SHEET_NAME_BAD = rx('[\\\\/?*[\\]:]', 'g')


def to_xlsx(sheets):
    """sheets: [{'name', 'rows': [[value]], 'types': ['text'|'date'|'time'|'number'], 'widths'}]."""
    files = []
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    for i, _s in enumerate(sheets):
        ct.append('<Override PartName="/xl/worksheets/sheet' + str(i + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
    ct.append('</Types>')
    files.append({'name': '[Content_Types].xml', 'data': ''.join(ct)})
    files.append({'name': '_rels/.rels', 'data': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'})
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i, s in enumerate(sheets):
        nm = _SHEET_NAME_BAD.sub(' ', jsslice(s['name'], 0, 31))
        wb.append('<sheet name="' + xml_esc(nm) + '" sheetId="' + str(i + 1) + '" r:id="rId' + str(i + 1) + '"/>')
        rels.append('<Relationship Id="rId' + str(i + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet' + str(i + 1) + '.xml"/>')
    wb.append('</sheets></workbook>')
    rels.append('<Relationship Id="rId' + str(len(sheets) + 1) + '" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    files.append({'name': 'xl/workbook.xml', 'data': ''.join(wb)})
    files.append({'name': 'xl/_rels/workbook.xml.rels', 'data': ''.join(rels)})
    files.append({'name': 'xl/styles.xml', 'data': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                  '<numFmts count="3"><numFmt numFmtId="164" formatCode="ddd dd/mm/yyyy"/><numFmt numFmtId="165" formatCode="hh:mm"/><numFmt numFmtId="166" formatCode="0.00"/></numFmts>'
                  '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
                  '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
                  '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
                  '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                  '<cellXfs count="5"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
                  '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
                  '<xf numFmtId="166" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'})
    epoch = day_num(1899, 12, 30)
    for i, s in enumerate(sheets):
        x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>']
        if s.get('widths'):
            x.append('<cols>')
            for c, w in enumerate(s['widths']):
                x.append('<col min="' + str(c + 1) + '" max="' + str(c + 1) + '" width="' + js_str(w) + '" customWidth="1"/>')
            x.append('</cols>')
        x.append('<sheetData>')
        types = s.get('types')
        for r, row in enumerate(s['rows']):
            x.append('<row r="' + str(r + 1) + '">')
            for c, v in enumerate(row):
                ref = col_name(c) + str(r + 1)
                t = 'head' if r == 0 else ((types[c] if types and c < len(types) else None) or 'text')
                if v == '' or v is None:
                    continue
                if t == 'date' and _is_num(v):
                    x.append('<c r="' + ref + '" s="2"><v>' + num_str(v - epoch) + '</v></c>')
                elif t == 'time' and _is_num(v):
                    x.append('<c r="' + ref + '" s="3"><v>' + num_str(v / 1440) + '</v></c>')
                elif t == 'number' and v != '' and js_number(v) == js_number(v):
                    x.append('<c r="' + ref + '" s="4"><v>' + num_str(js_number(v)) + '</v></c>')
                else:
                    x.append('<c r="' + ref + '" t="inlineStr"' + (' s="1"' if r == 0 else '') + '><is><t xml:space="preserve">' + xml_esc(v) + '</t></is></c>')
            x.append('</row>')
        x.append('</sheetData></worksheet>')
        files.append({'name': 'xl/worksheets/sheet' + str(i + 1) + '.xml', 'data': ''.join(x)})
    return write_zip(files)


def events_sheet(events, tz=None):
    rows = [['Calendar', 'Date', 'Start', 'End', 'Ends next day', 'Hours', 'Title', 'Location', 'Category', 'Status', 'Notes']]
    for e in sorted_live(events):
        all_day = e.get('allDay')
        rows.append([e['calendar'], e['day'], '' if all_day else e['start'], '' if all_day else e['end'],
                     'yes' if e['endDay'] > e['day'] and not all_day else '',
                     '' if all_day else jdiv(js_round(real_minutes(e, tz) / 60 * 100), 100), e['title'], e.get('location'),
                     e.get('category'), 'Tentative' if e.get('tentative') else 'Confirmed', e.get('notes')])
    return {'name': 'Events', 'rows': rows, 'types': ['text', 'date', 'time', 'time', 'text', 'number', 'text', 'text', 'text', 'text', 'text'],
            'widths': [18, 16, 8, 8, 8, 8, 30, 24, 14, 11, 40]}


# --- the rota back out, corrected ---------------------------------------------------------
# People down the side, days across, one cell each: the code where the times still match
# it, the times where they do not, the leave word for leave. Built from the checked entries,
# so fixes and hand changes are in it. opts: {'calendars' (in order), 'from', 'to', 'codes', 'tz'}
def rota_rows(events, opts=None):
    opts = opts or {}
    tz = opts.get('tz') or 'Europe/London'
    live = [e for e in events if e.get('status') != 'CANCELLED']
    days = [e['day'] for e in live]
    if not days:
        return {'header': [], 'rows': [], 'days': []}
    frm = opts['from'] if opts.get('from') is not None else min(days)
    to = min(opts['to'] if opts.get('to') is not None else max(days), frm + 34)
    span = []
    d = frm
    while d <= to:
        span.append(d)
        d += 1
    order = opts.get('calendars') if truthy(opts.get('calendars')) else list(dict.fromkeys(e['calendar'] for e in live))
    codes = opts.get('codes') if truthy(opts.get('codes')) else {}

    def code_for(e):
        k = e.get('code')
        c = codes.get(k) if truthy(k) else None
        if not truthy(c):
            return None
        cs, ce = c.get('start'), c.get('end')
        if not _is_num(ce) or cs != e.get('start') or not _is_num(cs):
            return None
        if jmod(ce, 1440) == e.get('end') and (e['endDay'] > e['day']) == (ce >= 1440):
            return k
        return None
    rows = []
    for name in order:
        mine = [e for e in live if e['calendar'] == name]
        mins = 0
        cells = []
        for d in span:
            today = sort_cmp([e for e in mine if e['day'] == d], lambda a, b: (a.get('start') or 0) - (b.get('start') or 0))
            if not today:
                cells.append('')
                continue
            bits = []
            for e in today:
                if e.get('allDay'):
                    bits.append(e['title'])
                    continue
                mins += real_minutes(e, tz)
                bits.append(code_for(e) or hm(e['start']) + '-' + hm(e['end']))
            cells.append(', '.join(bits))
        rows.append({'name': name, 'cells': cells, 'minutes': mins})
    header = ['Name'] + [short_date(d) for d in span] + ['Hours']
    return {'header': header, 'rows': rows, 'days': span}


def rota_sheet(events, opts=None):
    g = rota_rows(events, opts)
    out = []
    if opts and truthy(opts.get('title')):
        out.append([opts['title']])
    out.append(g['header'])
    for r in g['rows']:
        out.append([r['name']] + r['cells'] + [jdiv(js_round(r['minutes'] / 60 * 100), 100)])
    codes = (opts.get('codes') if opts and truthy(opts.get('codes')) else None) or {}
    keys = [k for k in codes if truthy(codes[k]) and not truthy(codes[k].get('off')) and codes[k].get('start') is not None]
    if keys:
        out.append([])
        for k in keys:
            c = codes[k]
            out.append([k + ' = ' + ((c['label'] + ', ') if truthy(c.get('label')) else '') + hm(c['start']) + '-' + hm(jmod(nz(c.get('end')), 1440))])
    types = ['text'] + ['text' for _d in g['days']] + ['number']
    return {'name': 'Rota', 'rows': out, 'types': types, 'widths': [20] + [13 for _d in g['days']] + [8], 'grid': g}


# --- a message each person can be sent ----------------------------------------------------
_NOT_A_PERSON = rx('^(?:row \\d+|calendar|fixtures|timetable|not assigned)$', 'i')
_TEAMISH = rx('\\b(?:xv|xi|team|squad|1st|2nd|3rd|u\\d+s?|under|vets|ladies|men|women|club|rfc|fc|society|soc|choir|choral|committee|'
             'calendar|timetable|fixtures|rota|school|church|group|work|office|league|cup|union|association)\\b', 'i')
_HAS_DIGIT = rx('\\d')


def first_name(name):
    from .core import clean
    n = clean(name)
    if _NOT_A_PERSON.search(n):
        return ''
    if _TEAMISH.search(n) or _HAS_DIGIT.search(n) or len(split('\\s+', n)) > 3:
        return ''
    return split('\\s+', n)[0]


def person_message(name, events, opts=None):
    opts = opts or {}
    tz = opts.get('tz') or 'Europe/London'
    live = sort_cmp([e for e in events if e.get('status') != 'CANCELLED'], _by_day_start)
    if not live:
        return ''
    fn = first_name(name)
    shifts = [e for e in live if e.get('kind') == 'shift']
    if shifts and len(shifts) >= len(live) / 2:
        what = 'shifts'
    elif all(e.get('kind') == 'fixture' for e in live):
        what = 'fixtures'
    else:
        what = 'dates'
    lines = []
    if live:
        span = short_date(live[0]['day']) if live[0]['day'] == live[-1]['day'] else short_date(live[0]['day']) + ' to ' + short_date(live[-1]['day'])
    else:
        span = ''
    label = opts.get('label')
    lines.append((('Hi ' + fn + ', ') if fn else '') + ('here are your ' if fn else 'Here are the ') + what
                 + ((' for ' + js_str(label)) if label else ((' for ' + span) if span else '')) + ':')
    for e in live:
        when = ('time TBC' if e.get('tentative') else 'all day') if e.get('allDay') else hm(e['start']) + '\u2013' + hm(e['end'])
        ln = short_date(e['day']) + '  ' + when + '  ' + e['title']
        if e.get('location') and what != 'shifts':
            ln += ' (' + e['location'] + ')'
        lines.append(ln)
    if shifts:
        mins = sum(real_minutes(e, tz) for e in shifts)
        lines.append(plural(len(shifts), 'shift') + ', ' + hours_text(mins) + ' in all.')
    if opts.get('fileNote') is not False:
        lines.append('The attached calendar file adds ' + ('it' if len(live) == 1 else 'them') + ' to your phone: open it and choose Add All.')
    return '\n'.join(lines)
