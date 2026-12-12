"""Shifts: timesheet exports, calendar (.ics) files and pasted rota lines."""
import math
import random
import re

from .csvio import NL_SPLIT, find_header, first_filled_row, parse_csv
from .dates import days_between, month_number, ms_to_datetime, nice_date, parse_date, uk_offset_minutes, utc_ms, ymd
from .jscompat import S, is_num, js_round, js_string, js_trim, jsre, test, to_fixed
from .money import clean, lc, pad2, parse_number
from .payslips import DATE_RE, header_key

_WS_RUN = jsre(r'\s+')
_T_AMPM = jsre(r'^(\d{1,2})(?:[:.](\d{2}))?(?::\d{2})?(am|pm|a|p)$')
_T_CLOCK = jsre(r'^(\d{1,2})[:.](\d{2})(?::\d{2})?$')
_T_DIGITS = jsre(r'^(\d{2})(\d{2})$')
_STARTS_P = jsre(r'^p')
_D_HM = jsre(r'^(\d+)\s*h(?:rs?|ours?)?\s*(?:(\d+)\s*m(?:ins?|inutes?)?)?$')
_D_M = jsre(r'^(\d+)\s*m(?:ins?|inutes?)?$')
_D_CLOCK = jsre(r'^(\d{1,2}):(\d{2})(?::\d{2})?$')
_D_DEC_H = jsre(r'^(\d*\.\d+)\s*h(?:rs?|ours?)?$')
# A break written in a rota line or calendar entry: "30 min break", "(1 hr break)", "break 45", "break: 1h".
_BREAK_SRC = (r'(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)\b\.?\s*(?:unpaid\s*)?break|break\s*:?\s*'
              r'(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m)?\b')
_BREAK = jsre(_BREAK_SRC, 'i')
_BREAK_ALL = jsre(_BREAK_SRC, 'ig')


def parse_break(text):
    """Minutes of break in a piece of text, or None."""
    m = _BREAK.search(js_string(text or ''))
    if not m:
        return None
    n = float(m.group(1) or m.group(3))
    unit = (m.group(2) or m.group(4) or '').lower()
    return js_round(n * 60) if unit.startswith('h') else js_round(n)
_DOT = jsre(r'\.')
_TRAILING_ZERO = jsre(r'0$')


def parse_time(v):
    """'18:00', '6pm', '1800', 'noon' -> minutes after midnight."""
    s = _WS_RUN.sub('', lc(v))
    if not s:
        return None
    m = _T_AMPM.search(s)
    if m:
        h, mi = int(m.group(1)) % 12, int(m.group(2) or 0)
        if test(_STARTS_P, m.group(3)):
            h += 12
        return h * 60 + mi
    m = _T_CLOCK.search(s)
    if m and int(m.group(1)) <= 24 and int(m.group(2)) < 60:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = _T_DIGITS.search(s)
    if m and int(m.group(1)) <= 24 and int(m.group(2)) < 60:
        return int(m.group(1)) * 60 + int(m.group(2))
    if s == 'midnight':
        return 24 * 60
    if s in ('noon', 'midday'):
        return 12 * 60
    return None


def parse_duration(v, unit_hint=None):
    """'7h 30m', '45 mins', '6:30', '6.5' -> minutes."""
    s = lc(v)
    if not s:
        return None
    m = _D_HM.search(s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2) or 0)
    m = _D_DEC_H.search(s)
    if m:
        return js_round(float(m.group(1)) * 60)
    m = _D_M.search(s)
    if m:
        return int(m.group(1))
    m = _D_CLOCK.search(s)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    n = parse_number(s)
    if n is None:
        return None
    if unit_hint == 'hours':
        return js_round(n * 60)
    if unit_hint == 'minutes':
        return js_round(n)
    return js_round(n * 60) if n <= 4 and test(_DOT, s) else js_round(n)


def fmt_time(minutes):
    minutes = ((minutes % 1440) + 1440) % 1440
    return pad2(math.floor(minutes / 60)) + ':' + pad2(minutes % 60)


def fmt_hours(h):
    """16.5 -> '16.5 h', 3.25 -> '3.25 h'."""
    if not is_num(h):
        return ''
    r = js_round(h * 100) / 100
    return (S(r) if math.fmod(r, 1) == 0 else _TRAILING_ZERO.sub('', to_fixed(r, 2), count=1)) + ' h'


_shift_seq = 0


def bump_shift_seq(ids):
    """Keep new shift ids clear of ids already in a loaded project (h<number>-<random>_<date>)."""
    global _shift_seq
    for i in ids:
        head = js_string(i).split('_')[0].split('-')[0]
        if head[:1] == 'h' and head[1:].isdigit():
            _shift_seq = max(_shift_seq, int(head[1:]))


def make_shift(o):
    global _shift_seq
    _shift_seq += 1
    suffix = ''.join(random.choice('0123456789abcdefghijklmnopqrstuvwxyz') for _ in range(4))
    sh = {'id': 'h' + S(_shift_seq) + '-' + suffix + '_' + (o.get('date') or '').replace('-', ''), 'jobId': o.get('jobId') or None,
          'employer': o.get('employer') or None, 'date': o.get('date'), 'start': o.get('start'), 'end': o.get('end'),
          'breakMins': o.get('breakMins') or 0, 'hours': None, 'source': o.get('source') or '', 'note': o.get('note') or ''}
    if is_num(o.get('start')) and is_num(o.get('end')):
        end = o['end'] + 1440 if o['end'] <= o['start'] else o['end']
        sh['end'] = end
        sh['hours'] = max(0, end - o['start'] - sh['breakMins']) / 60
    if is_num(o.get('hours')):
        if sh['hours'] is not None and abs(sh['hours'] - o['hours']) > 0.05:
            sh['note'] = ((sh['note'] + ' ') if sh['note'] else '') + 'Timesheet says ' + fmt_hours(o['hours']) \
                + '; times give ' + fmt_hours(sh['hours']) + '. The timesheet figure is used.'
        sh['hours'] = o['hours']
    return sh


SHIFT_COLS = [
    ('date', jsre(r'^(date|shift\s*date|day|work\s*date|start\s*date)$')),
    ('start', jsre(r'^(start(\s*time)?|clock(ed)?\s*in|time\s*in|in|from|shift\s*start)$')),
    ('end', jsre(r'^(end(\s*time)?|finish(\s*time)?|clock(ed)?\s*out|time\s*out|out|to|until|till|shift\s*end)$')),
    ('breakMins', jsre(r'^(break(\s*\(?mins?\)?|\s*minutes|\s*length|\s*duration)?|unpaid\s*break|meal\s*break|breaks)$')),
    ('breakHours', jsre(r'^(break\s*\(?h(ou)?rs?\)?)$')),
    ('hours', jsre(r'^(hours|total\s*hours|paid\s*hours|hours\s*worked|duration|length|total|worked)$')),
    ('employer', jsre(r'^(employer|company|location|site|venue|area|department|job|workplace|team|business)$')),
    ('employee', jsre(r'^(employee|name|staff|staff\s*member|person|worker)$')),
    ('status', jsre(r'^(status|approved|state)$')),
    ('role', jsre(r'^(role|position|shift\s*type|type)$')),
]
_TOTAL_ROW = jsre(r'^(total|totals)$', 'i')
_SKIP_STATUS = jsre(r'declin|cancel|reject|deleted|absent|no[\s-]?show', 'i')
_DATE_AND_TIME = jsre(r'^(.+?)[\sT]+(\d{1,2}[:.]\d{2}(?::\d{2})?\s*(?:am|pm)?)$', 'i')


def import_shifts_csv(text, name=None, employer=None, columns=None):
    rows = parse_csv(text)['rows']
    problems, shifts = [], []
    hi = find_header(rows, lambda c: bool(header_key(c, SHIFT_COLS)), 2)
    chosen = columns if columns else None
    if hi < 0:
        hi = first_filled_row(rows)
        if hi < 0:
            return {'shifts': [], 'problems': [{'row': 0, 'reason': 'The file is empty.'}], 'columns': []}
        if not chosen:
            return {'shifts': [], 'problems': [{'row': hi + 1, 'reason': 'Could not tell which column is which. Pick what'
                                                ' each column holds under "Columns" and the file is read again.'}],
                    'columns': [{'name': clean(h), 'key': None} for h in rows[hi]], 'headerRow': hi + 1,
                    'needsMapping': True}
    if chosen:
        keys = [(chosen[i] if i < len(chosen) else None) or None for i in range(len(rows[hi]))]
    else:
        keys = [header_key(h, SHIFT_COLS) for h in rows[hi]]
    cols = [{'name': clean(h), 'key': keys[i]} for i, h in enumerate(rows[hi])]
    if 'date' not in keys and 'start' not in keys:
        return {'shifts': [], 'problems': [{'row': hi + 1, 'reason': 'No column holds the date. Pick it under'
                                            ' "Columns".'}], 'columns': cols, 'headerRow': hi + 1, 'needsMapping': True}
    for r in range(hi + 1, len(rows)):
        row = rows[r]
        if not any(clean(c) for c in row):
            continue
        rec = {}
        for i, k in enumerate(keys):
            if k and rec.get(k) is None:
                rec[k] = row[i] if i < len(row) else None
        row_no = r + 1
        if test(_TOTAL_ROW, clean(row[0])):
            continue
        if rec.get('status') and test(_SKIP_STATUS, rec['status']):
            problems.append({'row': row_no, 'reason': 'Shift marked "' + clean(rec['status']) + '": skipped.'})
            continue
        date_txt, start_txt, end_txt = clean(rec.get('date')), clean(rec.get('start')), clean(rec.get('end'))
        date = parse_date(date_txt)
        dt_s = _DATE_AND_TIME.search(start_txt)
        if dt_s and parse_date(dt_s.group(1)):
            date = date or parse_date(dt_s.group(1))
            st = parse_time(dt_s.group(2))
        else:
            st = parse_time(start_txt)
        dt_e = _DATE_AND_TIME.search(end_txt)
        en = parse_time(dt_e.group(2)) if dt_e and parse_date(dt_e.group(1)) else parse_time(end_txt)
        if not date:
            problems.append({'row': row_no, 'reason': ('Date "' + date_txt + '" could not be read.') if date_txt
                             else 'No date.'})
            continue
        if rec.get('breakHours') is not None and clean(rec['breakHours']):
            br = parse_duration(rec['breakHours'], 'hours')
        elif rec.get('breakMins') is not None and clean(rec['breakMins']):
            br = parse_duration(rec['breakMins'])
        else:
            br = 0
        hrs_txt, hrs = clean(rec.get('hours')), None
        if hrs_txt:
            dm = parse_duration(hrs_txt, 'hours')
            hrs = dm / 60 if dm is not None else None
        if (st is None or en is None) and hrs is None:
            problems.append({'row': row_no, 'reason': 'No start and end times or hours for ' + nice_date(date) + '.'})
            continue
        shifts.append(make_shift({'date': date, 'start': st, 'end': en, 'breakMins': br or 0, 'hours': hrs,
                                  'employer': clean(rec.get('employer')) or employer or None,
                                  'source': (name or 'Timesheet') + ' row ' + S(row_no)}))
    return {'shifts': shifts, 'problems': problems, 'columns': cols, 'headerRow': hi + 1}


_FOLD_CRLF = jsre(r'\r\n[ \t]')
_FOLD_LF = jsre(r'\n[ \t]')
_ICS_DT = jsre(r'^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2})?(Z)?)?$')
_ICS_LINE = jsre(r'^([A-Z-]+)((?:;[^:]*)?):(.*)$', 'i')
_ICS_NEWLINE = jsre(r'\\n', 'i')
_BEGIN_EVENT = jsre(r'^BEGIN:VEVENT', 'i')
_END_EVENT = jsre(r'^END:VEVENT', 'i')
_CANCELLED = jsre(r'CANCELLED', 'i')
_WORK_WORDS = jsre(r'shift|work|rota|clock')
_SHIFT_WORD = jsre(r'\b(shift|rota)\b', 'ig')


def ics_date_time(val, params):
    m = _ICS_DT.search(val)
    if not m:
        return None
    y, mo, d = m.group(1), m.group(2), m.group(3)
    if not m.group(4):
        return {'date': y + '-' + mo + '-' + d, 'allDay': True}
    if m.group(7):
        utc = utc_ms(int(y), int(mo) - 1, int(d), int(m.group(4)), int(m.group(5)))
        local = ms_to_datetime(utc + uk_offset_minutes(utc) * 60000)
        return {'date': local.date().isoformat(), 'min': local.hour * 60 + local.minute}
    return {'date': y + '-' + mo + '-' + d, 'min': int(m.group(4)) * 60 + int(m.group(5)), 'tz': params}


def parse_ics(text, name=None, keywords=None):
    """Shifts from a calendar file. Times in UTC (ending Z) are moved to UK time."""
    unfolded = _FOLD_LF.sub('', _FOLD_CRLF.sub('', js_string(text) if text else ''))
    events, ev, problems = [], None, []
    for l in NL_SPLIT.split(unfolded):
        if test(_BEGIN_EVENT, l):
            ev = {}
        elif test(_END_EVENT, l):
            if ev is not None:
                events.append(ev)
            ev = None
        elif ev is not None:
            m = _ICS_LINE.search(l)
            if m:
                ev[m.group(1).upper()] = {'params': m.group(2),
                                          'value': _ICS_NEWLINE.sub(' ', m.group(3)).replace('\\,', ',').replace('\\;', ';')
                                          .replace('\\\\', '\\')}
    shifts, skipped = [], 0
    kw = [k for k in (lc(x) for x in (keywords or [])) if k]
    for i, e in enumerate(events):
        if 'DTSTART' not in e:
            continue
        s = ics_date_time(e['DTSTART']['value'], e['DTSTART']['params'])
        en = ics_date_time(e['DTEND']['value'], e['DTEND']['params']) if 'DTEND' in e else None
        summary = clean(e['SUMMARY']['value']) if 'SUMMARY' in e else ''
        where = clean(e['LOCATION']['value']) if 'LOCATION' in e else ''
        hay = lc(summary + ' ' + where + ' ' + (e['DESCRIPTION']['value'] if 'DESCRIPTION' in e else ''))
        if not s:
            problems.append({'row': i + 1, 'reason': 'Event "' + summary + '" has a start this tool cannot read.'})
            continue
        if s.get('allDay'):
            skipped += 1
            continue
        if 'STATUS' in e and test(_CANCELLED, e['STATUS']['value']):
            skipped += 1
            continue
        if kw and not any(k in hay for k in kw):
            skipped += 1
            continue
        if not kw and not test(_WORK_WORDS, hay):
            skipped += 1
            continue
        br = parse_break(hay) or 0
        end_min = None
        if en:
            start_of_end = en['min'] if 'min' in en else math.nan
            end_min = start_of_end + (1440 * days_between(s['date'], en['date']) if en['date'] > s['date'] else 0)
        shifts.append(make_shift({'date': s['date'], 'start': s['min'], 'end': end_min, 'breakMins': br,
                                  'employer': where or js_trim(_SHIFT_WORD.sub('', summary)) or None,
                                  'source': (name or 'Calendar') + ': ' + (summary or 'event'), 'note': ''}))
    for sh in shifts:
        if is_num(sh['end']) and sh['end'] > 1440 * 2:
            sh['note'] = 'Very long shift: check it.'
    return {'shifts': shifts, 'problems': problems, 'skipped': skipped, 'events': len(events)}


_ROTA_TIMES = jsre(r'(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)\s*(?:-|–|to|until)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)', 'i')
_DIGIT = jsre(r'\d')
_ROTA_DAY = jsre(r'^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?,?\s*', 'i')
_ROTA_DAY_MONTH = jsre(r'(\d{1,2})(?:st|nd|rd|th)?[\s\/.\-]+([a-z]{3,9}|\d{1,2})', 'i')
_ALL_DIGITS = jsre(r'^\d+$')
_PM_END = jsre(r'pm$', 'i')
_AM_PM = jsre(r'am|pm', 'i')
_EMP_PUNCT = jsre(r'[()\-,]')
_EMP_WORD = jsre(r'\bbreak\b', 'ig')


def parse_rota_text(text, as_of=None, employer=None):
    """Pasted rota lines such as 'Fri 6 Nov 18:00-00:30 (30 min break)'."""
    ref = as_of or '2026-12-12'
    shifts, problems = [], []
    for i, line in enumerate(NL_SPLIT.split(js_string(text) if text else '')):
        l = clean(line)
        if not l:
            continue
        tm = _ROTA_TIMES.search(l)
        if not tm:
            if test(_DIGIT, l):
                problems.append({'row': i + 1, 'reason': 'No times found in "' + l + '".'})
            continue
        before = js_trim(l[:tm.start()])
        after = js_trim(l[tm.start() + len(tm.group(0)):])
        date = None
        dm = DATE_RE.search(before)
        if dm:
            date = parse_date(dm.group(1))
        if not date:
            m2 = _ROTA_DAY_MONTH.search(_ROTA_DAY.sub('', before, count=1))
            if m2:
                mo = int(m2.group(2)) if test(_ALL_DIGITS, m2.group(2)) else month_number(m2.group(2).lower())
                if mo:
                    y = int(ref[:4])
                    cand = ymd(y, mo, int(m2.group(1)))
                    if cand and days_between(ref, cand) > 120:
                        cand = ymd(y - 1, mo, int(m2.group(1)))
                    date = cand
        if not date:
            problems.append({'row': i + 1, 'reason': 'No date found in "' + l + '".'})
            continue
        st, en = parse_time(tm.group(1)), parse_time(tm.group(2))
        if st is None and re.fullmatch(r'\d{1,2}', js_trim(tm.group(1))) and int(js_trim(tm.group(1))) <= 24:
            st = int(js_trim(tm.group(1))) * 60
        if en is None and re.fullmatch(r'\d{1,2}', js_trim(tm.group(2))) and int(js_trim(tm.group(2))) <= 24:
            en = int(js_trim(tm.group(2))) * 60
        if st is None or en is None:
            problems.append({'row': i + 1, 'reason': 'Times in "' + l + '" could not be read.'})
            continue
        if test(_PM_END, js_trim(tm.group(2))) and not test(_AM_PM, tm.group(1)) and st < 12 * 60 and st + 720 < en:
            st += 720
        br = parse_break(after) or 0
        emp = js_trim(_WS_RUN.sub(' ', _EMP_WORD.sub('', _EMP_PUNCT.sub(' ', _BREAK_ALL.sub(' ', after)))))
        shifts.append(make_shift({'date': date, 'start': st, 'end': en, 'breakMins': br, 'employer': emp or employer or None,
                                  'source': 'Pasted rota line ' + S(i + 1)}))
    return {'shifts': shifts, 'problems': problems}
