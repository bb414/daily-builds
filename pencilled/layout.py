"""Working out what kind of schedule a table is (a port of src/model/40-layout.js).

  grid-people  people down the side, days across (the usual staff rota)
  grid-dates   days down the side, people across
  list         one event per row (term cards, fixture tables, exports)
  timetable    times down the side, weekdays across (a class timetable)
  lines        a fixture list as lines of text
"""

from .core import clean, day_num, from_day_num, lower, weekday
from .jscompat import at, jslen, nz, replace, replace_first, rx, sort_cmp, test, trim
from .parse import (find_context, is_tbc, parse_date, parse_duration, parse_time, parse_time_range, parse_weeks,
                    resolve_year, vote_order, weekday_word)
from .sheets import blank_cell, serial_to_cell

OFF_RE = rx('^(?:off|o|x|-|rest|rd|r|day off|n\\/a|na|nw|not working|not in|-+|\\/|unavailable)$', 'i')
LEAVE_WORDS = [
    (rx('^(?:h|hol|hols|holiday|holidays|al|a\\/l|annual leave|leave|vac|vacation)$', 'i'), 'Holiday'),
    (rx('^(?:bh|b\\/h|bank hol|bank holiday)$', 'i'), 'Bank holiday'),
    (rx('^(?:sick|s\\/l|off sick|ill)$', 'i'), 'Off sick'),
    (rx('^(?:toil|lieu|day in lieu)$', 'i'), 'Day in lieu'),
    (rx('^(?:trn|training|course)$', 'i'), 'Training'),
]
TOTAL_RE = rx('^(?:total|totals|hours|hrs|sum|subtotal|grand total|weekly hours|total hours|staff on|cover|notes?)\\b', 'i')


def leave_label(t):
    for r, label in LEAVE_WORDS:
        if r.search(t):
            return label
    return None


def cell_str(cell):
    return (cell.get('text') or '') if cell else ''


# --- the key to shift codes -------------------------------------------------------
_CODE_OK = rx('^[A-Z][A-Z0-9/]{0,4}$')
_CODE_RANGE = rx('(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm|a\\.m\\.|p\\.m\\.)?\\s*(?:-|\\u2013|to|till|until)\\s*\\d{1,2}'
                 '(?:[:.]\\d{2})?\\s*(?:am|pm|a\\.m\\.|p\\.m\\.)?)', 'i')
_CODE_CELL_A = rx('^([A-Za-z][A-Za-z0-9/]{0,4})\\s*(?:=|:|-|\\u2013)\\s*(.+)$')
_CODE_CELL_B = rx('^([A-Za-z][A-Za-z ]{1,20}?)\\s*\\(([A-Za-z][A-Za-z0-9]{0,3})\\)\\s*(.+)$')
# a code across cells is one letter, or capitals as written ("LD"); "Ann | 9-5" is a person
_CODE_SHORT = rx('^(?:[A-Za-z]|[A-Z][A-Z0-9/]{1,3})$')
_CODE_LINE = rx('^\\s*([A-Za-z][A-Za-z0-9/]{0,4})\\s*(?:=|:|-|\\u2013)\\s*(.+)$')


def find_codes(rows, lines=None):
    """Reads "E = 07:00-15:00", "L: Late 2pm-10pm", "Early (E) 7-3" and two- or three-cell legends."""
    codes = {}

    def add(code, rest, where):
        c = replace('[()]', clean(code).upper(), '', 'g')
        # a code the key gives times to is a shift, even one ("O") that would otherwise mean off
        if not _CODE_OK.search(c) or c == 'OFF':
            return False
        rm = _CODE_RANGE.search(rest)
        if not rm:
            return False
        r = parse_time_range(rm.group(1))
        if not r or r['openEnd']:
            return False
        # the label is the words before the times, without any note in brackets: "Late, 14:00-22:00 (we close...)" -> Late
        no_notes = replace('\\([^)]*\\)', rest, ' ', 'g')
        label = replace_first(no_notes, rm.group(1), '\u0000').split('\u0000')[0]
        if not clean(replace('[,;:=\\u2013-]', label, '', 'g')):
            label = replace_first(no_notes, rm.group(1), ' ')
        label = replace('\\bshift\\b', replace('[,;:=()\\u2013-]+', label, ' ', 'g'), '', 'i')
        label = ' '.join(clean(label).split(' ')[:3])
        if label.upper() == c or test('^\\d', label):
            label = ''
        if c not in codes:
            codes[c] = {'start': r['start'], 'end': r['end'], 'label': (label[0].upper() + label[1:]) if label else '',
                        'where': where}
        return True

    for ri, row in enumerate(rows or []):
        for ci, cell in enumerate(row):
            t = cell_str(cell)
            m = _CODE_CELL_A.search(t)
            if m and add(m.group(1), m.group(2), {'r': ri, 'c': ci}):
                continue
            m = _CODE_CELL_B.search(t)
            if m and add(m.group(2), m.group(1) + ' ' + m.group(3), {'r': ri, 'c': ci}):
                continue
        # legend across cells: "E" | "Early" | "07:00-15:00"  or "E" | "07:00-15:00"
        ci = 0
        while ci + 1 < len(row):
            a = cell_str(row[ci])
            if not _CODE_SHORT.search(a):
                ci += 1
                continue
            b = cell_str(row[ci + 1])
            c = cell_str(row[ci + 2]) if ci + 2 < len(row) else ''
            filled = len([x for x in row if x and x.get('text')])
            # "E | Early | 06:30 | 14:30" and "E | 06:30 | 14:30": the times in cells of their own
            d = cell_str(row[ci + 3]) if ci + 3 < len(row) else ''
            ta, tb, tc = parse_time(b), parse_time(c), parse_time(d)
            if filled <= 3 and ta and tb and not parse_time_range(b):
                add(a, b + '-' + c, {'r': ri, 'c': ci})
                ci += 1
                continue
            if filled <= 4 and _LEGEND_WORD.search(b) and not OFF_RE.search(b) and tb and tc and not parse_time_range(c):
                add(a, b + ' ' + c + '-' + d, {'r': ri, 'c': ci})
                ci += 1
                continue
            if filled <= 2 and parse_time_range(b):
                add(a, b, {'r': ri, 'c': ci})
            elif filled <= 3 and c and _LEGEND_WORD.search(b) and not OFF_RE.search(b) and parse_time_range(c):
                add(a, b + ' ' + c, {'r': ri, 'c': ci})
            ci += 1
    for li, line in enumerate(lines or []):
        m = _CODE_LINE.search(line)
        if m:
            add(m.group(1), m.group(2), {'line': li})
    return codes


_CODE_JOIN = rx('\\s*[/+&,]\\s*')
_PIECES = rx('\\s*(?:,|&|\\+|\\band\\b|\\s\\/\\s|;|\\n)\\s*', 'i')
_RANGE_NOTE = rx('^(.*?\\d[\\d:.]*\\s*(?:am|pm)?\\s*(?:-|\\u2013|to|till|until)\\s*(?:\\d[\\d:.]*\\s*(?:am|pm)?|late|close))\\b\\s*(.*)$', 'i')
_SHORT_CODE = rx('^[A-Za-z]{1,4}\\d?$')
_HALF_GIVEN = rx('am|pm|:\\d\\d|^\\s*0', 'i')
_LEGEND_WORD = rx('^[A-Za-z][A-Za-z ]+$')


def read_shift_cell(text, codes):
    """One rota cell -> {'status', 'shifts': [{'start', 'end', 'label', 'code'}], 'leave', 'note'}."""
    t = trim(replace('\\*+$', clean(text), ''))
    if not t:
        return {'status': 'blank'}
    up = t.upper()
    if codes and codes.get(up):
        k = codes[up]
        if k.get('off'):
            return {'status': 'off'}
        return {'status': 'shift', 'shifts': [{'start': k.get('start'), 'end': k.get('end'), 'label': k.get('label'), 'code': up}]}
    if OFF_RE.search(t):
        return {'status': 'off'}
    lv = leave_label(t)
    if lv:
        return {'status': 'leave', 'leave': lv}
    if is_tbc(t):
        return {'status': 'unread', 'reason': 'says "' + t + '" with no time'}
    # codes joined: "E/L", "E + L"
    code_parts = _CODE_JOIN.split(up)
    if len(code_parts) > 1 and codes and all(codes.get(p) and not codes[p].get('off') for p in code_parts):
        return {'status': 'shift', 'shifts': [{'start': codes[p].get('start'), 'end': codes[p].get('end'),
                                                'label': codes[p].get('label'), 'code': p} for p in code_parts]}
    # one or more time ranges, perhaps with a note: "7-11, 5-10", "9-5 Dover", "10-6 (till)"
    pieces = [p for p in _PIECES.split(t) if p]
    shifts = []
    note = ''
    for p in pieces:
        r = parse_time_range(p)
        if not r:
            m = _RANGE_NOTE.search(p)
            if m:
                r = parse_time_range(m.group(1))
                if r:
                    note = clean(replace('^[(\\s]+|[)\\s]+$', note + ' ' + m.group(2), '', 'g'))
        if not r:
            k = codes.get(p.upper()) if codes else None
            if k and not k.get('off'):
                shifts.append({'start': k.get('start'), 'end': k.get('end'), 'label': k.get('label'), 'code': p.upper()})
                continue
            if shifts:
                note = clean(note + ' ' + p)
                continue
            short = bool(_SHORT_CODE.search(t))
            return {'status': 'unread', 'reason': ('code "' + t + '" is not in the key') if short else ('could not read "' + t + '" as a time'),
                    'code': up if short else None}
        # "9-5 and 6-8": the second part comes after the first, so 6-8 is the evening
        prev = shifts[-1] if shifts else None
        if prev and r['start'] < 720 and not _HALF_GIVEN.search(p):
            pe, rs, re_ = nz(prev.get('end')), r['start'], nz(r['end'])
            if rs < pe and rs + 720 >= pe and re_ + 720 - rs <= 1440:
                r = {'start': rs + 720, 'end': re_ + 720 if re_ + 720 > rs + 720 else re_ + 1440, 'openEnd': r['openEnd'], 'notes': r['notes']}
        shifts.append({'start': r['start'], 'end': r['end'], 'openEnd': r['openEnd'], 'label': '', 'notes': r['notes']})
    return {'status': 'shift', 'shifts': shifts, 'note': note}


# --- dates in headers -----------------------------------------------------------------
_SHIFTISH = rx('^\\d{1,2}(?:[:.]\\d{2})?\\s*-\\s*\\d{1,2}(?:[:.]\\d{2})?$')


def header_date(cell, order):
    if not cell:
        return None
    if cell['kind'] in ('date', 'datetime'):
        return {'day': cell.get('day'), 'wd': None, 'full': True}
    if cell['kind'] == 'number' and 20000 < cell['num'] < 80000 and int(cell['num']) == cell['num']:
        c = serial_to_cell(cell['num'], 'date', False)
        return {'day': c['day'], 'wd': None, 'full': True, 'serial': True}
    t = cell_str(cell)
    if not t or jslen(t) > 40:
        return None
    # "9-5" and "4-9" are shifts, not the 9th of May or the 4th of September
    if _SHIFTISH.search(t) or parse_time_range(t):
        return None
    p = parse_date(t, order)
    if not p or p.get('invalid'):
        return None
    if p.get('rest') and test('[a-z]{3,}', p['rest'], 'i') and not test('^\\(?\\s*(?:bank hol|bh)', p['rest'], 'i'):
        return None
    if p.get('weekdayOnly'):
        return {'wd': p['wd'], 'dom': p['dayOfMonth'], 'partial': True}
    if p['y'] is None:
        return {'m': p['m'], 'd': p['d'], 'wd': p['wd'], 'partial': True}
    return {'day': day_num(p['y'], p['m'], p['d']), 'wd': p['wd'], 'full': True, 'y': p['y']}


def settle_header_dates(hdrs, ctx):
    """Fill in the actual days for a header of dates, weekday names or year-less dates.

    hdrs: [{'c', 'h', 'text'}] in column order. ctx: {'weekStartDay', 'ref', 'fallbackWeek'}.
    """
    out = []
    prev = None
    need_week = False
    for x in hdrs:
        h = x['h']
        day = None
        mismatch = None
        if h.get('full'):
            day = h['day']
        elif h.get('m'):
            ry = resolve_year(h['m'], h['d'], h.get('wd'), {'ref': ctx.get('ref'), 'prev': prev if prev is not None else ctx.get('weekStartDay')})
            if ry:
                day = day_num(ry['y'], h['m'], h['d'])
        elif h.get('wd') is not None:
            base = prev + 1 if prev is not None else ctx.get('weekStartDay')
            if base is None:
                need_week = True
                base = ctx.get('fallbackWeek')
            day = base + ((h['wd'] - weekday(base) + 7) % 7)
            if h.get('dom') is not None and from_day_num(day).d != h['dom']:
                # "Mon 4": find the nearest day with that weekday and day of the month
                for k in range(-21, 22, 7):
                    if from_day_num(day + k).d == h['dom']:
                        day = day + k
                        break
        if day is not None and h.get('wd') is not None and weekday(day) != h['wd']:
            mismatch = h['wd']
        if day is not None:
            prev = day
        out.append({'c': x['c'], 'day': day, 'wdMismatch': mismatch, 'text': x.get('text')})
    return {'cols': out, 'needWeek': need_week, 'notes': []}


def enough_dates(row, hits):
    """Three day columns make a header; two do when nothing else but a name heading is in the row."""
    if len(hits) >= 3:
        return True
    if len(hits) < 2:
        return False
    cols = {h['c'] for h in hits}
    others = [c for i, c in enumerate(row) if c and c.get('text') and i not in cols]
    return len(others) <= 1


def dateish_row(row, order):
    hits = []
    for c, cell in enumerate(row):
        h = header_date(cell, order)
        if h:
            hits.append({'c': c, 'h': h, 'text': cell_str(cell)})
    return hits


# --- detecting the layout ------------------------------------------------------------------
ROLE_WORDS = [
    ('date', rx('^(?:date|dates|day\\/date|date\\/day|when|fixture date|match date|event date|date of event|start date|session date|shift date|on)$')),
    ('day', rx('^(?:day|weekday|day of week)$')),
    ('range', rx('^(?:times?|hours|shift|shift times?|session times?|timing|time slot|slot)$')),
    ('start', rx('^(?:start|start time|from|begins?|starts?|kick ?off|ko|k\\.o\\.?|time from|meet|start at)$')),
    ('end', rx('^(?:end|end time|finish|finish time|to|until|ends?|time to|end at)$')),
    ('end-date', rx('^(?:end date|finish date|until date|to date)$')),
    ('opponent', rx('^(?:opponents?|opposition|versus|vs\\.?|v|against|playing)$')),
    ('title', rx('^(?:event|events|title|subject|what|activity|fixture|session|module|course|match|description of event|name of event|item|class|lecture|meeting|occasion|summary|event name|activity name|module title)$')),
    ('location', rx('^(?:venue|location|where|room|place|ground|address|pitch|site|building|meeting point)$')),
    ('homeaway', rx('^(?:h\\/a|home\\/away|ha|h or a|home or away|h\\/a\\/n)$')),
    ('who', rx('^(?:who|name|names|person|people|staff|employee|driver|lead|leads|assigned to|host|organiser|organizer|responsible|volunteer|player|attendees|owner)$')),
    ('category', rx('^(?:team|category|type|group|squad|competition|comp|league|kind|calendar|tag|module code|code|activity type)$')),
    ('notes', rx('^(?:notes?|details|comments?|info|information|description|remarks|extra|kit|other)$')),
    ('weeks', rx('^(?:weeks?|wks|teaching weeks|week pattern|weeks taught)$')),
    ('duration', rx('^(?:duration|length|mins|minutes|hours long|how long)$')),
    ('allday', rx('^(?:all day|all-day|all day event)$')),
    ('datetime', rx('^(?:start date\\/time|date\\/time|date and time|date & time|datetime|start datetime|when \\(date and time\\))$')),
    ('status', rx('^(?:status|confirmed\\??|state)$')),
]


def role_for_heading(t):
    h = trim(replace('\\s*\\(.*\\)$', replace('[:*?#]+$', lower(t), ''), ''))
    for role, r in ROLE_WORDS:
        if r.search(h):
            return role
    if test('\\bdate\\b', h) and test('\\btime\\b', h):
        return 'datetime'
    if test('\\bdate\\b', h):
        return 'date'
    if test('\\b(?:start|kick)\\b', h) and test('\\btime\\b', h):
        return 'start'
    if test('\\b(?:end|finish)\\b', h):
        return 'end'
    if test('\\btime\\b', h):
        return 'range'
    if test('\\b(?:venue|location|room)\\b', h):
        return 'location'
    if test('\\bnotes?\\b', h):
        return 'notes'
    return None


_HOMEAWAY = rx('^(?:h|a|n|home|away|neutral)$', 'i')


def cell_looks(cell, order):
    t = cell_str(cell)
    if not t:
        return 'blank'
    kind = cell['kind']
    if kind in ('date', 'datetime'):
        return kind
    if kind == 'time':
        return 'time'
    if kind == 'number':
        if 20000 < cell['num'] < 80000:
            return 'date'
        if 0 <= cell['num'] < 1:
            return 'time'
        return 'number'
    if is_tbc(t):
        return 'tbc'
    if _HOMEAWAY.search(t):
        return 'homeaway'
    if test('^\\d{1,2}\\s*-\\s*\\d{1,2}\\s*[,;]', clean(t)) and parse_weeks(t):
        return 'weeks'
    if _SHIFTISH.search(clean(t)) and parse_time_range(t):
        return 'range'
    p = parse_date(t, order)
    if p and not p.get('invalid'):
        if p.get('weekdayOnly'):
            return 'weekday'
        if p.get('rest') and parse_time(p['rest']):
            return 'datetime'
        if p.get('rest') and parse_time_range(p['rest']):
            return 'datetime'
        if not p.get('rest'):
            return 'date'
    if parse_time_range(t):
        return 'range'
    if parse_time(t) and test('[:.]|am|pm', t, 'i'):
        return 'time'
    if test('^\\d{1,2}$', t):
        return 'number'
    if parse_weeks(t) and test('[-,]|wk|week', t, 'i'):
        return 'weeks'
    if parse_duration(t) is not None:
        return 'duration'
    return 'text'


def analyse_table(table, opts=None):
    opts = opts or {}
    rows = table['rows']
    all_text = [c['text'] for r in rows[:400] for c in r if c.get('text')]
    order = opts.get('order') or vote_order(all_text)['order']
    order_sure = True if opts.get('order') else vote_order(all_text)['sure']
    ctx_text = [c['text'] for r in rows[:6] for c in r if c.get('text')]
    ctx_text.append(table.get('name') or '')
    context = find_context(ctx_text + (opts.get('extraContext') or []), order)
    codes = find_codes(rows)
    cands = []

    # grid with dates across
    best = None
    for r, row in enumerate(rows[:30]):
        hits = [h for h in dateish_row(row, order) if h['c'] > 0]
        if enough_dates(row, hits) and (not best or len(hits) > len(best['hits'])):
            best = {'r': r, 'hits': hits}
    if best:
        score = grid_score(rows, best['r'], [h['c'] for h in best['hits']], codes, False)
        cands.append({'layout': 'grid-people', 'score': score, 'header': best['r']})
    # grid with dates down the side
    cols = max([len(r) for r in rows] or [0])
    best_col = None
    for c in range(min(cols, 4)):
        n, first_r = 0, -1
        for r in range(len(rows)):
            if header_date(at(rows[r], c), order):
                n += 1
                if first_r < 0:
                    first_r = r
        if (n >= 3 or (n == 2 and len(rows) <= 6)) and (not best_col or n > best_col['n']):
            best_col = {'c': c, 'n': n, 'firstR': first_r}
    if best_col and best_col['firstR'] > 0:
        hr = best_col['firstR'] - 1
        name_cols = []
        for c in range(best_col['c'] + 1, cols):
            cell = at(rows[hr], c)
            t = cell_str(cell)
            if t and not role_for_heading(t) and cell_looks(cell, order) == 'text':
                name_cols.append(c)
        if len(name_cols) >= 2:
            score = grid_score(transpose(rows), best_col['c'], [], codes, True, name_cols, best_col['c'], hr)
            cands.append({'layout': 'grid-dates', 'score': score, 'header': hr, 'dateCol': best_col['c'], 'nameCols': name_cols})
    # class timetable: weekdays across, times down
    for r, row in enumerate(rows[:15]):
        wds = [{'c': ci, 'w': w} for ci, w in ((ci, weekday_word(cell_str(c))) for ci, c in enumerate(row)) if w is not None and ci > 0]
        if len(wds) < 3:
            continue
        times = texts = times_cells = 0
        for rr in range(r + 1, len(rows)):
            c0 = at(rows[rr], 0)
            first = cell_str(c0)
            if parse_time(first) or parse_time_range(first) or (c0 and c0['kind'] == 'time'):
                times += 1
            for x in wds:
                k = cell_looks(at(rows[rr], x['c']) or blank_cell(), order)
                if k == 'text':
                    texts += 1
                if k in ('range', 'time'):
                    times_cells += 1
        if times >= 3 and texts > times_cells:
            cands.append({'layout': 'timetable', 'score': 0.75 + min(0.2, texts / 200), 'header': r, 'dayCols': wds})
    # a list: one event per row
    lst = list_roles(rows, order)
    if lst:
        cands.append({'layout': 'list', 'score': lst['score'], 'header': lst['header'], 'roles': lst['roles']})
    sort_cmp(cands, lambda a, b: b['score'] - a['score'])
    return {'order': order, 'orderSure': order_sure, 'context': context, 'codes': codes, 'candidates': cands,
            'layout': cands[0]['layout'] if cands else 'none', 'pick': cands[0] if cands else None}


def transpose(rows):
    cols = max([len(r) for r in rows] or [0])
    return [[at(rows[r], c) or blank_cell() for r in range(len(rows))] for c in range(cols)]


def grid_score(rows, header_row, date_cols, codes, transposed, name_cols=None, date_col=None, hr=None):
    good = total = 0
    if transposed:
        # rows here are columns of the original; name_cols index into them
        for c in name_cols:
            col = at(rows, c) or []
            for r in range(hr + 1, len(col)):
                t = cell_str(col[r])
                if not t:
                    continue
                total += 1
                k = read_shift_cell(t, codes)
                if k['status'] != 'unread' or test('^[A-Za-z]{1,3}$', t):
                    good += 1
    else:
        for r in range(header_row + 1, len(rows)):
            for c in date_cols:
                t = cell_str(at(rows[r], c))
                if not t:
                    continue
                total += 1
                k = read_shift_cell(t, codes)
                if k['status'] != 'unread' or test('^[A-Za-z]{1,3}$', t):
                    good += 1
    if not total:
        return 0.2
    return 0.4 + 0.6 * good / total



def list_roles(rows, order):
    header, best_hits = -1, 0
    for r in range(min(len(rows), 12)):
        hits = len([c for c in rows[r] if c.get('text') and role_for_heading(c['text'])])
        if hits > best_hits:
            best_hits, header = hits, r
    if best_hits < 2:
        header = -1
    cols = max([len(r) for r in rows] or [0])
    roles = []
    used = {}
    body = [r for r in rows[header + 1:] if any(c.get('text') for c in r)]
    if not body:
        return None
    for c in range(cols):
        head = cell_str(at(rows[header], c)) if header >= 0 else ''
        role = role_for_heading(head) if head else None
        looks = {}
        n = 0
        for r in body[:200]:
            k = cell_looks(at(r, c) or blank_cell(), order)
            if k == 'blank':
                continue
            looks[k] = looks.get(k, 0) + 1
            n += 1

        def share(k):
            return looks.get(k, 0) / n if n else 0
        if role == 'range' and share('time') > 0.6 and share('range') < 0.3:
            role = 'end' if used.get('start') else 'start'
        if role == 'date' and share('datetime') > 0.5:
            role = 'datetime'
        if role == 'title' and share('homeaway') > 0.8:
            role = 'homeaway'
        if role == 'title' and used.get('title'):
            role = 'subtitle'
        if not role and n:
            if share('date') + share('tbc') > 0.6 and not used.get('date'):
                role = 'date'
            elif share('datetime') > 0.6 and not used.get('datetime'):
                role = 'datetime'
            elif share('weekday') > 0.6 and not used.get('day'):
                role = 'day'
            elif share('range') > 0.6 and not used.get('range'):
                role = 'range'
            elif share('time') + share('tbc') > 0.6:
                role = 'end' if used.get('start') else 'start'
            elif share('homeaway') > 0.8:
                role = 'homeaway'
            elif share('weeks') > 0.6:
                role = 'weeks'
            elif share('duration') > 0.6:
                role = 'duration'
            elif share('text') > 0.5:
                role = 'notes' if used.get('title') else 'title'
        if role and used.get(role) and role != 'notes':
            role = 'notes' if role == 'title' else None
        if role:
            used[role] = True
        roles.append({'c': c, 'role': role or 'ignore', 'header': head})
    has_when = used.get('date') or used.get('datetime') or (used.get('day') and (used.get('weeks') or used.get('start') or used.get('range')))
    if not has_when:
        return None
    if not used.get('title') and not used.get('opponent'):
        first_text = [x for x in roles if x['role'] in ('notes', 'category', 'location', 'who')]
        if first_text and first_text[0]['role'] == 'notes':
            first_text[0]['role'] = 'title'
    score = 0.5 + (0.25 if header >= 0 else 0) + min(0.2, best_hits * 0.04)
    return {'header': header, 'roles': roles, 'score': score}


ROLE_NAMES = [r for r, _ in ROLE_WORDS]
