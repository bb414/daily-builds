"""Proof of value: the model, mirrored from the browser app (src/model.js) function for function.

Both versions must give identical answers and byte-identical files; tests/test_agreement.py runs the browser model
in Node and this module on the same inputs and compares everything.

Units: money in whole pence, dates as whole day numbers (days since 1970-01-01), shares in whole percents or basis
points, mistake rates per thousand tasks, task times in tenths of a minute (estimates) or whole seconds (time logs).
Rounding is floor(x + 0.5) or integer division, never round(). Where JavaScript multiplies in floating point, this
module converts the first operand to float so every intermediate result rounds the same way.
"""

import json
import math
import re
from functools import cmp_to_key

APP = 'proof-of-value'
VERSION = 1

# ------------------------------------------------------------------ integers and rounding


def idiv(a, b):
    return a // b


def round_div(n, d):
    return (2 * n + d) // (2 * d)


def ceil_div(n, d):
    return -((-n) // d)


def rnd(x):
    return int(math.floor(x + 0.5))


def clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def is_int(x):
    if isinstance(x, bool):
        return False
    if isinstance(x, int):
        return True
    return isinstance(x, float) and math.isfinite(x) and x == math.floor(x)


# ------------------------------------------------------------------ strings

WS = ' \t\r\n\f\v\u00a0\ufeff'
SEPS = '\u00a0\ufeff\u2013\u2014\u2018\u2019\u201c\u201d\u2026\u00a3\u2022\u00b7'


def is_ws(c):
    return c in WS


def trim(s):
    a, b = 0, len(s)
    while a < b and s[a] in WS:
        a += 1
    while b > a and s[b - 1] in WS:
        b -= 1
    return s[a:b]


def squash(s):
    out = []
    sp = False
    for c in s:
        if c in WS:
            if out:
                sp = True
            continue
        if sp:
            out.append(' ')
            sp = False
        out.append(c)
    return ''.join(out)


_LOWER = {i: i + 32 for i in range(65, 91)}


def lower_ascii(s):
    return s.translate(_LOWER)


def has(s, part):
    return part in s


def starts_with(s, part):
    return s[:len(part)] == part


def cmp_str(a, b):
    return (a > b) - (a < b)


def pad(n, w):
    s = str(n)
    while len(s) < w:
        s = '0' + s
    return s


def words(s):
    low = lower_ascii(s)
    out = []
    cur = []
    for ch in low:
        c = ord(ch)
        w = (97 <= c <= 122) or (48 <= c <= 57) or (c >= 128 and ch not in SEPS)
        if w:
            cur.append(ch)
        elif cur:
            out.append(''.join(cur))
            cur = []
    if cur:
        out.append(''.join(cur))
    return out


def ordinal(n):
    t, u = n % 100, n % 10
    if 11 <= t <= 13:
        return '%dth' % n
    return '%d%s' % (n, 'st' if u == 1 else 'nd' if u == 2 else 'rd' if u == 3 else 'th')


def plural(n, one, many=None):
    return fmt_int(n) + ' ' + (one if n == 1 else (many or one + 's'))


def list_text(items):
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def utf16_len(s):
    return len(s.encode('utf-16-le')) // 2


# ------------------------------------------------------------------ number formats


def fmt_int(n):
    neg = n < 0
    s = str(abs(n))
    out = ''
    while len(s) > 3:
        out = ',' + s[-3:] + out
        s = s[:-3]
    return ('-' if neg else '') + s + out


def gbp_pence(p):
    return ('-' if p < 0 else '') + '\u00a3' + decimal(abs(p), 2)


def gbp(p):
    v = round_div(abs(p), 100)
    return ('-' if p < 0 and v > 0 else '') + '\u00a3' + fmt_int(v)


def decimal(n, places):
    neg = n < 0
    a = abs(n)
    base = 10 ** places
    whole = a // base
    frac = a - whole * base
    return ('-' if neg else '') + str(whole) + ('.' + pad(frac, places) if places else '')


def tenths(n):
    return str(n // 10) if n % 10 == 0 else decimal(n, 1)


def pct_bp(b):
    return fmt_int(round_div(b, 100)) + '%'


def minutes_text(t):
    return tenths(t) + ' min'


def seconds_text(s):
    m = s // 60
    r = s - m * 60
    return '%d:%s' % (m, pad(r, 2))


def per_hundred(pm):
    return tenths(pm)


def months_text(t):
    return 'never' if t is None else tenths(t) + ' months'


# ------------------------------------------------------------------ dates

MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']


def days_from_civil(y, m, d):
    y -= 1 if m <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    mp = (m + 9) % 12
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return [y + 1 if m <= 2 else y, m, d]


def month_days(y, m):
    if m == 2:
        return 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28
    return 30 if m in (4, 6, 9, 11) else 31


def valid_ymd(y, m, d):
    return 1900 <= y <= 2200 and 1 <= m <= 12 and 1 <= d <= month_days(y, m)


def iso(day):
    c = civil_from_days(day)
    return pad(c[0], 4) + '-' + pad(c[1], 2) + '-' + pad(c[2], 2)


_RX_ISO_DAY = re.compile(r'([0-9]{4})-([0-9]{2})-([0-9]{2})\Z')


def from_iso(s):
    m = _RX_ISO_DAY.match(s or '')
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return days_from_civil(y, mo, d) if valid_ymd(y, mo, d) else None


def weekday(day):
    return ((day + 3) % 7 + 7) % 7


def date_text(day):
    c = civil_from_days(day)
    return '%s %d %s %d' % (DAYS[weekday(day)], c[2], MONTHS[c[1] - 1], c[0])


def date_short(day):
    c = civil_from_days(day)
    return '%d %s %d' % (c[2], MONTHS[c[1] - 1], c[0])


def month_index(word):
    w = word[:3]
    for i in range(12):
        if lower_ascii(MONTHS[i]) == w:
            return i + 1
    return 0


def clock_secs(h, mi, s, ap):
    if ap == 'pm' and h < 12:
        h += 12
    if ap == 'am' and h == 12:
        h = 0
    if h > 23 or mi > 59 or s > 59:
        return None
    return h * 3600 + mi * 60 + s


RX_ISO = re.compile(r'([0-9]{4})[-/.]([0-9]{1,2})[-/.]([0-9]{1,2})(?:[ t]([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?)?(?:z|[+-][0-9]{2}:?[0-9]{2})?\Z')
RX_DMY = re.compile(r'(?:[a-z]{3,9},? )?([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4}|[0-9]{2}),?(?: ([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?)?\Z')
RX_TEXT = re.compile(r'(?:[a-z]{3,9},? )?([0-9]{1,2})(?:st|nd|rd|th)? ([a-z]{3,9})\.?,? ([0-9]{4}),?(?: ([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?)?\Z')
RX_SERIAL = re.compile(r'([0-9]{5})(?:\.([0-9]+))?\Z')
RX_CLOCK = re.compile(r'([0-9]{1,2})[:.]([0-9]{2})(?:[:.]([0-9]{2}))? ?(am|pm)?\Z')


def _g(m, i):
    v = m.group(i)
    return v if v is not None else ''


def date_order(rows, col):
    """'mdy' when some dates in a column only make sense month first (3/14/2027) and none only day first; otherwise 'dmy'."""
    if col is None:
        return 'dmy'
    mdy = False
    for r in rows:
        m = RX_DMY.match(lower_ascii(squash(r['cells'][col] if col < len(r['cells']) else '')))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b <= 12:
            return 'dmy'
        if b > 12 and a <= 12:
            mdy = True
    return 'mdy' if mdy else 'dmy'


MDY_NOTE = 'The dates are read month first (as in 3/14/2027), because some of them only make sense that way.'


def parse_when(text, order=None):
    s = lower_ascii(squash(text or ''))
    if not s:
        return None
    secs = None
    m = RX_ISO.match(s)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if _g(m, 4) != '':
            secs = clock_secs(int(m.group(4)), int(m.group(5)), int(m.group(6)) if _g(m, 6) else 0, '')
    else:
        m = RX_DMY.match(s)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if len(m.group(3)) == 2:
                y += 2000
            if (d <= 12) if order == 'mdy' else (mo > 12 and d <= 12):
                d, mo = mo, d
            if _g(m, 4) != '':
                secs = clock_secs(int(m.group(4)), int(m.group(5)), int(m.group(6)) if _g(m, 6) else 0, _g(m, 7))
        else:
            m = RX_TEXT.match(s)
            if m:
                d, mo, y = int(m.group(1)), month_index(m.group(2)), int(m.group(3))
                if _g(m, 4) != '':
                    secs = clock_secs(int(m.group(4)), int(m.group(5)), int(m.group(6)) if _g(m, 6) else 0, _g(m, 7))
            else:
                m = RX_SERIAL.match(s)
                if m:
                    serial = int(m.group(1))
                    if serial < 20000 or serial > 80000:
                        return None
                    day = serial - 25569
                    if _g(m, 2):
                        secs = rnd(float('0.' + m.group(2)) * 86400) % 86400
                    return {'day': day, 'secs': secs}
                return None
    if not valid_ymd(y, mo, d):
        return None
    return {'day': days_from_civil(y, mo, d), 'secs': secs}


def parse_clock(text):
    s = lower_ascii(squash(text or ''))
    if not s:
        return None
    m = RX_CLOCK.match(s)
    if m:
        return clock_secs(int(m.group(1)), int(m.group(2)), int(m.group(3)) if _g(m, 3) else 0, _g(m, 4))
    w = parse_when(s)
    return w['secs'] if w and w['secs'] is not None else None


# ------------------------------------------------------------------ CSV


def looks_binary(text):
    if text[:4] == 'PK\u0003\u0004':
        return 'This looks like a spreadsheet workbook (.xlsx), not a CSV. Save or export it as CSV first.'
    if '\u0000' in text:
        return 'This does not look like a text file. Export it as CSV first.'
    bad = text[:4000].count('\ufffd')
    if bad > 20:
        return 'This file has a lot of characters that could not be read as text. Export it as CSV (UTF-8) first.'
    return ''


def parse_records(text, delim, limit, info=None):
    """Quote-aware CSV reader. info (optional) gets unclosed: the row where a quote mark opened and was never closed."""
    q_rec = 0
    out = []
    row = []
    field = []
    q = False
    i = 0
    n = len(text)
    rec = 1
    was_quoted = False
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field.append('"')
                    i += 2
                    continue
                q = False
                i += 1
                continue
            field.append(c)
            i += 1
            continue
        if c == '"' and not field and not was_quoted:
            q = True
            was_quoted = True
            q_rec = rec
            i += 1
            continue
        if c == delim:
            row.append(''.join(field))
            field = []
            was_quoted = False
            i += 1
            continue
        if c == '\r' or c == '\n':
            row.append(''.join(field))
            field = []
            was_quoted = False
            out.append({'cells': row, 'rec': rec})
            rec += 1
            row = []
            if c == '\r' and i + 1 < n and text[i + 1] == '\n':
                i += 1
            i += 1
            if limit and len(out) >= limit:
                return out
            continue
        field.append(c)
        i += 1
    if field or row or was_quoted:
        row.append(''.join(field))
        out.append({'cells': row, 'rec': rec})
    if info is not None:
        info['unclosed'] = q_rec if q else 0
    return out


def unclosed_text(rec):
    return 'A quote mark opened on row ' + str(rec) + ' is never closed, so everything after it was read as one cell; check that row in the file.'


def blank_row(cells):
    for c in cells:
        if trim(c) != '':
            return False
    return True


def detect_delimiter(text):
    best, best_score = ',', -1
    for cand in [',', '\t', ';']:
        recs = parse_records(text, cand, 25)
        counts = {}
        mode, mode_n = 0, 0
        for r in recs:
            if blank_row(r['cells']):
                continue
            w = len(r['cells'])
            if w < 2:
                continue
            counts[w] = counts.get(w, 0) + 1
            if counts[w] > mode_n or (counts[w] == mode_n and w > mode):
                mode, mode_n = w, counts[w]
        score = mode * mode_n
        if score > best_score:
            best, best_score = cand, score
    return best


def read_table(text):
    res = {'error': '', 'delim': ',', 'headerRec': 0, 'headers': [], 'rows': [], 'blank': 0, 'unclosed': 0}
    if text[:1] == '\ufeff':
        text = text[1:]
    b = looks_binary(text)
    if b:
        res['error'] = b
        return res
    if trim(text) == '':
        res['error'] = 'The file is empty.'
        return res
    delim = detect_delimiter(text)
    info = {'unclosed': 0}
    recs = parse_records(text, delim, 0, info)
    res['unclosed'] = info['unclosed']
    res['delim'] = delim
    maxw, seen = 0, 0
    for r in recs:
        if seen >= 10:
            break
        if blank_row(r['cells']):
            continue
        seen += 1
        filled = sum(1 for x in r['cells'] if trim(x) != '')
        if filled > maxw:
            maxw = filled
    h = -1
    for i, r in enumerate(recs):
        if blank_row(r['cells']):
            continue
        f = sum(1 for x in r['cells'] if trim(x) != '')
        if f * 10 >= maxw * 6 and f >= 2:
            h = i
            break
        if maxw < 2:
            h = i
            break
    if h < 0:
        res['error'] = 'Could not find a header row.'
        return res
    res['headerRec'] = recs[h]['rec']
    res['headers'] = [squash(x) for x in recs[h]['cells']]
    for r in recs[h + 1:]:
        if blank_row(r['cells']):
            res['blank'] += 1
            continue
        res['rows'].append(r)
    return res


_RX_PLAIN_NEGATIVE = re.compile(r'-[0-9][0-9.,]*%?\Z')


def csv_cell(v):
    s = '' if v is None else (v if isinstance(v, str) else str(v))
    if s and (s[0] in ('=', '+', '@', '\t', '\r') or (s[0] == '-' and len(s) > 1 and not _RX_PLAIN_NEGATIVE.match(s))):
        s = "'" + s
    if ',' in s or '"' in s or '\n' in s or '\r' in s:
        s = '"' + s.replace('"', '""') + '"'
    return s


def to_csv(rows):
    return ''.join(','.join(csv_cell(c) for c in row) + '\r\n' for row in rows)


# ------------------------------------------------------------------ the idea form

FIELDS = [
    ['submitted', 'Submitted', 'Timestamp'],
    ['name', 'Raised by', 'Your name'],
    ['email', 'Email', 'Email address'],
    ['dept', 'Team', 'Which team are you in?'],
    ['site', 'Site', 'Which site are you based at?'],
    ['title', 'Idea', 'Give your idea a short name'],
    ['process', 'Task today', 'What task or process would AI help with? Describe what happens today.'],
    ['help', 'Kind of help', 'What kind of help do you have in mind? (tick all that apply)'],
    ['volume', 'Times a month', 'Roughly how many times a month is this task done (across the whole business)?'],
    ['minutes', 'Minutes each', 'Roughly how many minutes does it take each time?'],
    ['share', 'Time AI could save', 'How much of that time could AI save?'],
    ['errRate', 'Mistakes per 100', 'How often does it go wrong today? (mistakes per 100 times)'],
    ['errCost', 'Cost of a mistake', 'Roughly what does one mistake cost to put right? (\u00a3)'],
    ['revenue', 'Extra sales a month', 'Could it bring in extra sales? If so, roughly how much a month (\u00a3)?'],
    ['dataOwner', 'Data owner', 'Who owns or looks after the data it would need?'],
    ['dataWhere', 'Where the data lives', 'Where does that data live today?'],
    ['systems', 'Systems', 'Which systems would it need to work with? (tick all that apply)'],
    ['customer', 'Customers see it', 'Would customers see it or talk to it?'],
    ['personal', 'Personal data', 'Would it use personal information about customers or staff?'],
    ['people', 'Decisions about people', 'Would it help make decisions about people (for example hiring, rotas, pay or refunds)?'],
    ['owner', 'Pilot owner', 'Who would be willing to run a small pilot?'],
    ['notes', 'Notes', 'Anything else we should know?'],
]
FIELD_KEYS = [f[0] for f in FIELDS]


def field_label(key):
    for f in FIELDS:
        if f[0] == key:
            return f[1]
    return key


HELP_OPTIONS = ['Draft or write text', 'Summarise or read documents', 'Answer questions', 'Pull details out of documents or forms',
                'Sort, tag or route things', 'Forecast or plan', 'Spot patterns or problems', 'Check images or photos', 'Turn speech into notes', 'Something else']
SHARE_OPTIONS = ['A little (under a quarter)', 'About a quarter to a half', 'Half or more', 'Not sure']
WHERE_OPTIONS = ['In one system', 'Spread across spreadsheets or emails', 'Mostly on paper', 'Not sure']
SYSTEM_OPTIONS = ['Till and sales', 'Ordering and stock', 'Accounts', 'Rota and payroll', 'Email', 'Website or online shop',
                  'Production or job sheets', 'Customer records', 'None']
YESNO_OPTIONS = ['Yes', 'No', 'Not sure']


def form_questions():
    o = ['AI ideas: questions to paste into your own form', '',
         'Keep the wording close to this and Proof of value will recognise every column of the export by itself.',
         'Questions marked * are the ones scoring needs. Multiple-choice answers can be ticked more than once where it says so.', '']
    opts = {'help': HELP_OPTIONS, 'share': SHARE_OPTIONS, 'dataWhere': WHERE_OPTIONS, 'systems': SYSTEM_OPTIONS,
            'customer': YESNO_OPTIONS, 'personal': YESNO_OPTIONS, 'people': YESNO_OPTIONS}
    need = ('title', 'process', 'dept', 'volume', 'minutes', 'errRate', 'dataOwner')
    n = 0
    for f in FIELDS:
        k = f[0]
        if k in ('submitted', 'email'):
            continue
        n += 1
        o.append('%d. %s%s' % (n, f[2], ' *' if k in need else ''))
        if k in opts:
            o.append('   Options: ' + '; '.join(opts[k]))
        elif k == 'volume':
            o.append('   A number, a range such as 200-300, or "50 a week" are all fine.')
        elif k == 'minutes':
            o.append('   A number of minutes; "2 hours" or "90 seconds" are fine too.')
        elif k == 'errRate':
            o.append('   For example 2, "2 in 100" or "1 in 50". Leave blank if you have no idea.')
    o.append('')
    o.append('Most forms tools add a timestamp column to the export on their own; keep it.')
    return '\n'.join(o) + '\n'


def template_csv():
    head = [f[2] for f in FIELDS]
    ex = ['2026-07-14 09:12', 'Sam Example', 'sam@example.org', 'Shops', 'High Street', 'Next-day order from leftovers',
          "Each evening the shop manager counts what is left, writes it on the waste sheet and works out tomorrow's order by hand.",
          'Forecast or plan; Pull details out of documents or forms', '300', '25', 'Half or more', '4', '15', '',
          'Area manager', 'In one system', 'Till and sales; Ordering and stock', 'No', 'No', 'No', 'Sam Example', 'Happy to try it in my shop first.']
    return to_csv([head, ex])


# ------------------------------------------------------------------ reading an export: which column is which

RULES = [
    ['submitted', ['timestamp', 'submitted', 'submission', 'completion time', 'start time', 'date'], ['update', 'review', 'pilot']],
    ['email', ['email', 'e-mail'], []],
    ['name', ['your name', 'full name', 'name'], ['idea', 'short name', 'system', 'tool', 'who owns', 'who would', 'owner', 'looks after', 'process', 'task', 'pilot']],
    ['dept', ['which team', 'your team', 'team', 'department', 'dept', 'part of the business', 'part of the practice', 'part of the organisation', 'part of the firm',
              'part of the company', 'business area', 'area do you work', 'do you work in', 'service line', 'function'], ['who would', 'pilot', 'help']],
    ['site', ['which shop', 'which site', 'based at', 'site', 'branch', 'location', 'store'], ['data']],
    ['title', ['idea name', 'short name', 'name your idea', 'idea title', 'give your idea', 'your idea', 'title', 'idea'], ['describe', 'anything else', 'how did you hear', 'pilot']],
    ['process', ['what task', 'which task', 'what process', 'what happens today', 'describe', 'problem', 'process', 'task'],
     ['how many', 'minutes', 'mins', 'how long', 'who would', 'owns', 'systems', 'data', 'per month', 'per task', 'save']],
    ['help', ['kind of help', 'type of help', 'type of ai', 'what could ai do', 'how could ai help', 'kind of ai', 'ai could do', 'kinds of help', 'kinds of ai',
              'types of help', 'types of ai', 'sort of help', 'what help', 'ai help'], []],
    ['volume', ['how many times', 'times a month', 'times per month', 'tasks per month', 'tasks per', 'per month', 'a month', 'volume', 'how often is', 'how often do', 'frequency'],
     ['minute', 'mins', 'how long', '\u00a3', 'cost', 'mistake', 'error', 'wrong', 'sales', 'revenue']],
    ['minutes', ['how many minutes', 'minutes', 'mins', 'how long', 'time taken', 'duration', 'time per task', 'time each'], ['save', 'saving']],
    ['share', ['how much of that time', 'could ai save', 'could it save', 'time saved', 'saving', 'save', 'how much of that', 'take off you', 'could ai take',
               'free up'], []],
    ['errRate', ['go wrong', 'mistakes per', 'errors per', 'error rate', 'mistake rate', 'how often', 'mistakes', 'errors'], ['cost', '\u00a3', 'put right', 'fix']],
    ['errCost', ['cost to put right', 'cost of a mistake', 'cost per mistake', 'cost per error', 'put right', 'mistake cost', 'error cost', 'cost to fix'], []],
    ['revenue', ['extra sales', 'more sales', 'bring in', 'revenue', 'sales'], ['till and sales']],
    ['dataOwner', ['who owns', 'owns the data', 'data owner', 'looks after the data', 'who looks after', 'responsible for the data'], []],
    ['dataWhere', ['where does', 'data live', 'where the data', 'where is the data', 'where is that data', 'data kept', 'kept today', 'stored', 'data is held',
                   'data held', 'is held', 'held today', 'kept'], []],
    ['systems', ['which systems', 'systems', 'software', 'work with', 'connect to', 'integrat'], []],
    ['customer', ['customers see', 'customer-facing', 'customer facing', 'talk to it', 'customers use', 'customers interact', 'clients see', 'client-facing',
                  'client facing', 'clients use', 'would clients', 'would customers', 'would patients', 'would members', 'would students', 'would the public',
                  'public see', 'patients see', 'students see', 'members see', 'see the output', 'tenants see', 'residents see', 'would tenants',
                  'would residents', 'service users', 'would parents', 'would pupils', 'would guests', 'guests see'], ['personal', 'decision']],
    ['personal', ['personal information', 'personal data', 'personal details', 'about customers or staff', 'personal', 'confidential', 'sensitive',
                  'special category', 'client data', 'patient data'], []],
    ['people', ['decisions about people', 'decide about people', 'about people', 'decisions about staff', 'hiring', 'decisions about clients',
                'decisions about customers', 'decisions about individuals', 'decisions about', 'decide things about', 'who gets'], []],
    ['owner', ['run a small pilot', 'willing to run', 'run a pilot', 'lead the pilot', 'pilot owner', 'pilot lead', 'who would lead', 'who would run', 'owner',
               'willing to lead', 'lead a small pilot', 'lead a pilot', 'champion', 'would lead', 'be willing', 'help test', 'test it', 'try it out', 'volunteer'],
     ['data']],
    ['notes', ['anything else', 'other comments', 'comments', 'notes', 'other information'], []],
]


def header_score(header, rule):
    h = lower_ascii(squash(header))
    best = 0
    if not h:
        return 0
    for x in rule[2]:
        if x in h:
            return 0
    for p in rule[1]:
        if p in h:
            w = 2 + min(4, len(p.split(' '))) + (1 if h == p else 0)
            if w > best:
                best = w
    return best


_RX_EMAIL = re.compile(r'[^@ ]+@[^@ ]+\.[^@ ]+\Z')


def column_shape(rows, col):
    n = emails = dates = 0
    for r in rows[:200]:
        cells = r['cells']
        v = trim(cells[col] if col < len(cells) else '')
        if not v:
            continue
        n += 1
        if _RX_EMAIL.match(v):
            emails += 1
        if parse_when(v):
            dates += 1
    return {'n': n, 'emails': emails, 'dates': dates}


def map_columns(headers, rows):
    cand = []
    for c in range(len(headers)):
        shape = column_shape(rows, c)
        for f, rule in enumerate(RULES):
            s = header_score(headers[c], rule)
            key = rule[0]
            if key == 'email' and shape['n'] and shape['emails'] * 10 >= shape['n'] * 6:
                s = max(s, 5) + 1
            if key == 'submitted' and shape['n'] and shape['dates'] * 10 >= shape['n'] * 8:
                s = max(s, 4) + 1
            if s >= 3:
                cand.append({'col': c, 'f': f, 'score': s})
    cand.sort(key=lambda k: (-k['score'], k['col'], k['f']))
    used_col, used_field = set(), set()
    out = [{'col': c, 'header': headers[c], 'field': '', 'score': 0} for c in range(len(headers))]
    for k in cand:
        fk = RULES[k['f']][0]
        if k['col'] in used_col or fk in used_field:
            continue
        used_col.add(k['col'])
        used_field.add(fk)
        out[k['col']]['field'] = fk
        out[k['col']]['score'] = k['score']
    return out


# ------------------------------------------------------------------ reading answers

UNKNOWN_WORDS = ['?', '??', 'dont know', "don't know", 'do not know', 'unknown', 'not sure', 'no idea', 'tbc', 'tbd', 'idk', 'unsure', 'n/a', 'na',
                 'not applicable', 'x', 'varies', 'it varies', 'depends']
ZERO_WORDS = ['0', 'none', 'nothing', 'zero', 'nil', 'no', 'never', '-', 'not really', 'unlikely', 'no extra sales', 'no sales']
NUM_WORDS = [['once', '1'], ['twice', '2'], ['a dozen', '12'], ['dozen', '12'], ['a couple of', '2'], ['a couple', '2'], ['couple of', '2'], ['twelve', '12'],
             ['eleven', '11'], ['ten', '10'], ['nine', '9'], ['eight', '8'], ['seven', '7'], ['six', '6'], ['five', '5'], ['four', '4'], ['three', '3'],
             ['two', '2'], ['one', '1'], ['a hundred', '100'], ['hundred', '100']]
FILLERS = ['approximately', 'approx.', 'approx', 'roughly', 'around', 'about', 'circa', 'maybe', 'perhaps', 'probably', 'at least', 'up to', 'over',
           'under', 'nearly', 'almost', 'more than', 'less than', 'c.', '~', '+', 'ish', 'or so']


def _is_az(c):
    return 'a' <= c <= 'z'


def replace_word(s, word, rep):
    if word not in s:
        return s
    out = []
    i = 0
    n = len(word)
    while i < len(s):
        if s[i:i + n] == word:
            before = ' ' if i == 0 else s[i - 1]
            after = ' ' if i + n >= len(s) else s[i + n]
            if not _is_az(before) and not _is_az(after):
                out.append(rep)
                i += n
                continue
        out.append(s[i])
        i += 1
    return ''.join(out)


_RX_NUM = re.compile(r'[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?k?|\.[0-9]+k?')


def number_tokens(s):
    out = []
    for m in _RX_NUM.finditer(s):
        t = m.group(0)
        k = 1
        if t[-1] == 'k':
            k = 1000
            t = t[:-1]
        out.append({'v': float(t.replace(',', '')) * k, 'at': m.start(), 'end': m.end()})
    return out


_RX_DECIMAL_COMMA = re.compile(r'([0-9]),([0-9]{1,2})(?![0-9])')


def clean_answer(raw):
    s = ' ' + lower_ascii(squash(raw)) + ' '
    s = _RX_DECIMAL_COMMA.sub(r'\1.\2', s)
    s = s.replace('\u2013', '-').replace('\u2014', '-').replace('\u00a3', ' ')
    for w, r in NUM_WORDS:
        s = replace_word(s, w, r)
    for f in FILLERS:
        s = s.replace(f, ' ')
    return squash(s)


_RX_JOIN = re.compile(r' ?(?:-|to|or|and|/) ?\Z')


def range_of(s):
    toks = number_tokens(s)
    if not toks:
        return None
    if len(toks) == 1:
        return [toks[0]['v']]
    if len(toks) == 2:
        mid = s[toks[0]['end']:toks[1]['at']]
        if _RX_JOIN.match(mid):
            a, b = toks[0]['v'], toks[1]['v']
            return [a, b] if a <= b else [b, a]
    return 'many'


def tri(lo, hi):
    if lo == hi:
        return [None, lo, None]
    return [lo, round_div(lo + hi, 2), hi]


_RX_DAY = re.compile(r'(?:a|per|each|every) ?day|daily|a night|per night|nightly|per shift|a shift')
_RX_WEEK = re.compile(r'(?:a|per|each|every) ?week|weekly|\bpw\b|a wk|per wk', re.ASCII)
_RX_YEAR = re.compile(r'(?:a|per|each|every) ?year|annual|yearly|\bpa\b|a yr|per yr', re.ASCII)


FREQ_WORDS = [['daily', '1 a day'], ['every day', '1 a day'], ['each day', '1 a day'], ['every working day', '1 a day'], ['weekly', '1 a week'],
              ['every week', '1 a week'], ['each week', '1 a week'], ['fortnightly', '26 a year'], ['every two weeks', '26 a year'], ['monthly', '1 a month'],
              ['every month', '1 a month'], ['each month', '1 a month'], ['quarterly', '4 a year'], ['every quarter', '4 a year'], ['yearly', '1 a year'],
              ['annually', '1 a year'], ['every year', '1 a year']]


def read_volume(raw):
    s = clean_answer(raw)
    said = ''
    if not s:
        return {'v': None}
    for word, rep in FREQ_WORDS:
        if s == word:
            said, s = s, rep
            break
    if s in UNKNOWN_WORDS or s in ZERO_WORDS:
        return {'v': None, 'err': 'no number given'}
    r = range_of(s)
    if r is None:
        return {'v': None, 'err': 'not a number'}
    if r == 'many':
        return {'v': None, 'err': 'more than one number'}
    unit = 'month'
    note = ''
    if _RX_DAY.search(s):
        unit = 'day'
    elif _RX_WEEK.search(s):
        unit = 'week'
    elif _RX_YEAR.search(s):
        unit = 'year'

    def conv(v):
        if unit == 'day':
            return rnd(v * 30)
        if unit == 'week':
            return rnd(v * 52 / 12)
        if unit == 'year':
            return rnd(v / 12)
        return rnd(v)
    lo = conv(r[0])
    hi = conv(r[1] if len(r) > 1 else r[0])
    if unit == 'day':
        note = 'read as a daily figure and multiplied by 30'
    if unit == 'week':
        note = 'read as a weekly figure and multiplied by 52 then divided by 12'
    if unit == 'year':
        note = 'read as a yearly figure and divided by 12'
    if said:
        note = 'read "' + said + '" as ' + s + (', ' + note if note else '')
    if hi == 0 and (r[1] if len(r) > 1 else r[0]) > 0:
        return {'v': None, 'err': 'fewer than one a month, which rounds to none; give a monthly figure'}
    capped = False
    if hi > 1000000:
        hi = 1000000
        capped = True
    if lo > hi:
        lo = hi
    return {'v': tri(lo, hi), 'note': note, 'capped': capped}


_RX_HMS = re.compile(r'([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?\Z')
_RX_HALF = re.compile(r'(?:a |an |1 )?half (?:an |a )?hour')
_RX_HOUR = re.compile(r'(?:an|a|1) hour\Z')
_RX_AMIN = re.compile(r'(?:a|1) (?:min|minute)\Z')
_RX_HM = re.compile(r'([0-9]+(?:\.[0-9]+)?) ?(?:h|hr|hrs|hour|hours) ?(?:and )?([0-9]+) ?(?:m|min|mins|minute|minutes)?\Z')
_RX_HOURS = re.compile(r'[0-9. ](?:h|hr|hrs|hour|hours)\b', re.ASCII)
_RX_SECS = re.compile(r'[0-9. ](?:s|sec|secs|second|seconds)\b', re.ASCII)
_RX_DAYS = re.compile(r'[0-9. ](?:day|days)\b', re.ASCII)
_RX_WEEKS = re.compile(r'[0-9. ](?:week|weeks|wk|wks)\b', re.ASCII)


def read_minutes(raw):
    s = clean_answer(raw)
    if not s:
        return {'v': None}
    if s in UNKNOWN_WORDS or s in ZERO_WORDS:
        return {'v': None, 'err': 'no number given'}
    m = _RX_HMS.match(s)
    note = ''
    if m:
        if _g(m, 3):
            t = int(m.group(1)) * 600 + int(m.group(2)) * 10 + int(m.group(3)) // 6
        else:
            t = int(m.group(1)) * 600 + int(m.group(2)) * 10
        return {'v': tri(t, t), 'note': 'read ' + s + ' as hours and minutes'}
    if _RX_HALF.match(s):
        return {'v': tri(300, 300), 'note': 'read as 30 minutes'}
    if _RX_HOUR.match(s):
        return {'v': tri(600, 600), 'note': 'read as 60 minutes'}
    if _RX_AMIN.match(s):
        return {'v': tri(10, 10)}
    hm = _RX_HM.match(s)
    if hm:
        th = rnd(float(hm.group(1)) * 600) + int(hm.group(2)) * 10
        return {'v': tri(th, th), 'note': 'read as hours and minutes'}
    r = range_of(s)
    if r is None:
        return {'v': None, 'err': 'not a number'}
    if r == 'many':
        return {'v': None, 'err': 'more than one number'}
    unit = 'min'
    if _RX_DAYS.search(s + ' ') and 'min' not in s and 'hour' not in s:
        unit = 'day'
    elif _RX_WEEKS.search(s + ' ') and 'min' not in s and 'hour' not in s:
        unit = 'week'
    elif _RX_HOURS.search(s + ' ') and 'min' not in s:
        unit = 'hour'
    elif _RX_SECS.search(s + ' ') and 'min' not in s:
        unit = 'sec'

    def conv(v):
        if unit == 'day':
            return rnd(v * 4500)
        if unit == 'week':
            return rnd(v * 22500)
        if unit == 'hour':
            return rnd(v * 60 * 10)
        if unit == 'sec':
            return rnd(v * 10 / 60)
        return rnd(v * 10)
    if unit == 'day':
        note = 'read as working days of 7.5 hours'
    if unit == 'week':
        note = 'read as working weeks of 37.5 hours'
    if unit == 'hour':
        note = 'read as hours'
    if unit == 'sec':
        note = 'read as seconds'
    lo = conv(r[0])
    hi = conv(r[1] if len(r) > 1 else r[0])
    capped = False
    if hi > 100000:
        hi = 100000
        capped = True
    if lo > hi:
        lo = hi
    if hi <= 0:
        return {'v': None, 'err': 'zero minutes'}
    return {'v': tri(lo, hi), 'note': note, 'capped': capped}


SHARE_BANDS = [
    ['half or more', [40, 60, 80]], ['more than half', [40, 60, 80]], ['over half', [40, 60, 80]], ['most', [40, 60, 80]],
    ['quarter to a half', [20, 35, 50]], ['quarter to half', [20, 35, 50]],
    ['under a quarter', [5, 15, 25]], ['less than a quarter', [5, 15, 25]], ['a little', [5, 15, 25]], ['little', [5, 15, 25]], ['small', [5, 15, 25]],
    ['nearly all', [60, 80, 95]], ['almost all', [60, 80, 95]], ['all of it', [60, 80, 95]], ['a lot', [40, 60, 80]], ['lots', [40, 60, 80]],
    ['a quarter', [20, 35, 50]], ['some', [20, 35, 50]],
    ['not sure', [10, 30, 60]], ["don't know", [10, 30, 60]], ['dont know', [10, 30, 60]], ['unsure', [10, 30, 60]],
    ['half', [None, 50, None]],
]


def read_share(raw):
    s = lower_ascii(squash(raw))
    if not s:
        return {'v': None}
    nums = range_of(clean_answer(raw))
    if nums is not None and nums != 'many':
        lo = rnd(nums[0])
        hi = rnd(nums[1] if len(nums) > 1 else nums[0])
        if hi > 100:
            return {'v': None, 'err': 'more than 100%'}
        return {'v': tri(lo, hi)}
    for phrase, b in SHARE_BANDS:
        if phrase in s:
            return {'v': [b[0], b[1], b[2]], 'note': 'not sure, so a wide 10% to 60% was used' if b[0] == 10 and b[2] == 60 else ''}
    return {'v': None, 'err': 'not a share of time'}


_RX_RATE = re.compile(r'([0-9]+(?:\.[0-9]+)?) ?(?:in|out of|per|/) ?([0-9]+(?:,[0-9]{3})*)\Z')


RARE_WORDS = ['rarely', 'very rarely', 'hardly ever', 'almost never', 'seldom', 'not often']


def read_rate(raw):
    s = clean_answer(raw)
    if not s:
        return {'v': None}
    if s in ZERO_WORDS:
        return {'v': [0, 0, 0]}
    if s in UNKNOWN_WORDS:
        return {'v': None, 'err': 'no number given'}
    if s in RARE_WORDS:
        return {'v': [0, 10, 20], 'note': 'read "' + s + '" as about 1 in 100 (0 to 2)'}
    m = _RX_RATE.match(s)
    if m:
        a = float(m.group(1))
        b = float(m.group(2).replace(',', ''))
        if b <= 0 or a > b:
            return {'v': None, 'err': 'not a rate'}
        pm = rnd(a * 1000 / b)
        return {'v': tri(pm, pm), 'note': 'read ' + s + ' as ' + tenths(pm) + ' in 100' if b != 100 else ''}
    r = range_of(s)
    if r is None:
        return {'v': None, 'err': 'not a number'}
    if r == 'many':
        return {'v': None, 'err': 'more than one number'}
    lo = rnd(r[0] * 10)
    hi = rnd((r[1] if len(r) > 1 else r[0]) * 10)
    if hi > 1000:
        return {'v': None, 'err': 'more than 100 in 100'}
    return {'v': tri(lo, hi)}


def read_money(raw, optional, cap):
    s = clean_answer(raw)
    if not s:
        return {'v': None}
    if s in UNKNOWN_WORDS:
        return {'v': None, 'err': 'no amount given'}
    if s in ZERO_WORDS or starts_with(s, 'no '):
        return {'v': None if optional else [0, 0, 0], 'zero': True}
    r = range_of(s)
    if r is None:
        return {'v': None, 'err': 'not an amount'}
    if r == 'many':
        return {'v': None, 'err': 'more than one amount'}
    lo = rnd(r[0] * 100)
    hi = rnd((r[1] if len(r) > 1 else r[0]) * 100)
    capped = False
    if hi > cap:
        hi = cap
        capped = True
    if lo > hi:
        lo = hi
    return {'v': tri(lo, hi), 'capped': capped}


def yes_no(raw):
    s = lower_ascii(squash(raw))
    while s and s[-1] in '.!?':
        s = s[:-1]
    if not s:
        return ''
    for u in ['not sure', 'unsure', 'maybe', 'possibly', "don't know", 'dont know', 'perhaps', 'depends', 'partly', 'potentially', 'unknown', 'not yet known']:
        if starts_with(s, u):
            return 'unsure'
    if s == 'y' or starts_with(s, 'yes') or s == 'true' or s == '1':
        return 'yes'
    if s == 'n' or starts_with(s, 'no') or s == 'false' or s == '0' or starts_with(s, 'none'):
        return 'no'
    return 'unsure'


DEPTS = [
    ['Customer service', ['customer service', 'customer services', 'customer care', 'cs', 'complaints', 'contact centre', 'orders desk', 'customer support']],
    ['Shops', ['shop', 'shops', 'retail', 'store', 'stores', 'counter', 'front of house', 'branch', 'branches', 'shop floor']],
    ['Production', ['production', 'bakery', 'bakehouse', 'kitchen', 'night bakery', 'despatch', 'dispatch', 'packing', 'manufacturing', 'warehouse']],
    ['Finance', ['finance', 'accounts', 'accounting', 'payroll', 'purchasing', 'bookkeeping']],
    ['HR', ['hr', 'human resources', 'people', 'people team', 'personnel', 'training', 'recruitment']],
    ['Marketing', ['marketing', 'social media', 'social', 'brand', 'comms', 'communications', 'digital']],
    ['Operations', ['operations', 'ops', 'head office', 'office', 'admin', 'administration', 'logistics']],
    ['IT', ['it', 'tech', 'technology', 'systems', 'data']],
]


def title_case(s):
    out = []
    for x in squash(s).split(' '):
        if not x:
            continue
        c = ord(x[0])
        out.append((chr(c - 32) if 97 <= c <= 122 else x[0]) + x[1:])
    return ' '.join(out)


def normalise_dept(raw):
    """The team name as it was typed, tidied: spaces squashed, and a capital first letter when it was typed all in lower case."""
    t = squash(raw)
    if not t:
        return ''
    c = ord(t[0])
    if lower_ascii(t) == t and 97 <= c <= 122:
        t = chr(c - 32) + t[1:]
    return t


def team_group(dept):
    """The kind of team a name belongs to, used only for default rates, team sizes and counting teams."""
    t = squash(dept or '')
    if not t:
        return ''
    wl = ' ' + ' '.join(words(t)) + ' '
    for name, aliases in DEPTS:
        for a in aliases:
            if ' ' + a + ' ' in wl:
                return name
    return ''


def same_team(a, b):
    if not a or not b:
        return False
    return (team_group(a) or lower_ascii(squash(a))) == (team_group(b) or lower_ascii(squash(b)))


_RX_MULTI = re.compile(r'[;|\n]')


def split_multi(raw, options):
    s = squash(raw)
    if not s:
        return []
    if _RX_MULTI.search(raw):
        parts = _RX_MULTI.split(raw)
    else:
        parts = [s]
        low = lower_ascii(s)
        pieces = []
        pos = 0
        ok = True
        while pos < len(low) and ok:
            ok = False
            for opt in options:
                o = lower_ascii(opt)
                if low[pos:pos + len(o)] == o and (pos + len(o) == len(low) or low[pos + len(o):pos + len(o) + 2] == ', '):
                    pieces.append(opt)
                    pos += len(o) + 2
                    ok = True
                    break
        if ok and len(pieces) > 1:
            parts = pieces
    out = []
    for part in parts:
        p = squash(part)
        if not p:
            continue
        lp = lower_ascii(p)
        for opt in options:
            if lower_ascii(opt) == lp:
                p = opt
                break
        if p not in out:
            out.append(p)
    return out


def where_category(raw):
    low = lower_ascii(squash(raw))
    if not low:
        return ''

    def any_of(lst):
        return any(x in low for x in lst)
    if any_of(['not sure', "don't know", 'dont know', 'unknown', 'no idea']):
        return 'unknown'
    if any_of(['paper', 'notebook', 'whiteboard', 'heads', "'s head", 'in my head', 'in their head', 'memory', 'handwritten', 'clipboard', 'printed', 'in people']):
        return 'paper'
    if any_of(['one system', 'one place', 'single system', 'in one']):
        return 'one'
    if any_of(['spreadsheet', 'several', 'email', 'different', 'spread', 'excel', 'shared drive', 'various', 'multiple']):
        return 'several'
    if any_of(['system', 'till', 'database', 'software', 'app', 'platform', 'crm']):
        return 'one'
    return 'unknown'


def new_idea():
    return {
        'id': '', 'n': 0, 'title': '', 'dept': '', 'process': '', 'submitted': '', 'raisedBy': [], 'email': '', 'site': '', 'help': [],
        'volume': None, 'minutes': None, 'share': None, 'errRate': None, 'errCost': None, 'revenue': None,
        'dataOwner': '', 'dataWhere': '', 'dataWhereText': '', 'systems': [], 'customer': '', 'personal': '', 'people': '',
        'owner': '', 'notes': '', 'source': '', 'mergedFrom': [], 'status': 'idea', 'set': {},
    }


def title_from(process):
    w = squash(process).split(' ')
    t = ' '.join(w[:7])
    while t and t[-1] in ',.;:':
        t = t[:-1]
    return t + ('...' if len(w) > 7 else '')


_RX_OWNER_YES = re.compile(r'(?:y|yes|yep|yeah|sure|me|happy to(?: help)?|i would|i will|i can|willing)(?:[ ,-]+(?:me|happy to help|i would|i will|i can|definitely|please|of course))*\Z')
_RX_OWNER_NO = re.compile(r'(?:n|no|nope|no thanks|not me|not really|none|-)\Z')


def owner_from(raw, name):
    """"Yes", "Me" or "Happy to" in the pilot question means the person who sent the idea in; "No" means nobody yet."""
    t = squash(raw)
    s = lower_ascii(t)
    while s and s[-1] in '.!':
        s = s[:-1]
    if _RX_OWNER_YES.match(s):
        return name
    if _RX_OWNER_NO.match(s):
        return ''
    return t


def normalise_row(cells, order=None):
    idea = new_idea()
    notes = []

    def get(k):
        return cells.get(k, '')

    def note(k, text, level='error'):
        notes.append({'field': k, 'text': text, 'level': level})
    w = parse_when(get('submitted'), order)
    if w:
        idea['submitted'] = iso(w['day'])
    elif squash(get('submitted')):
        note('submitted', '"' + squash(get('submitted')) + '" is not a date, so the submission date is blank')
    name = squash(get('name'))
    if name:
        idea['raisedBy'] = [name]
    idea['email'] = squash(get('email'))
    idea['dept'] = normalise_dept(get('dept'))
    idea['site'] = squash(get('site'))
    idea['title'] = squash(get('title'))
    idea['process'] = squash(get('process'))
    if not idea['title'] and idea['process']:
        idea['title'] = title_from(idea['process'])
        note('title', 'no short name, so one was made from the description', 'note')
    idea['help'] = split_multi(get('help'), HELP_OPTIONS)
    nums = [['volume', read_volume(get('volume'))], ['minutes', read_minutes(get('minutes'))], ['share', read_share(get('share'))],
            ['errRate', read_rate(get('errRate'))], ['errCost', read_money(get('errCost'), False, 10000000)],
            ['revenue', read_money(get('revenue'), True, 1000000000)]]
    for k, r in nums:
        raw = squash(get(k))
        idea[k] = r['v']
        if r.get('err'):
            note(k, '"' + raw + '" could not be read (' + r['err'] + '), so this is blank')
        elif r.get('note'):
            note(k, '"' + raw + '": ' + r['note'], 'note')
        if r.get('capped'):
            note(k, '"' + raw + '" is beyond the largest figure this tool handles, so it was capped', 'note')
    idea['dataOwner'] = squash(get('dataOwner'))
    idea['dataWhereText'] = squash(get('dataWhere'))
    idea['dataWhere'] = where_category(get('dataWhere'))
    clean = []
    for x in split_multi(get('systems'), SYSTEM_OPTIONS):
        if lower_ascii(x) in ('none', 'no', 'n/a', 'nothing'):
            continue
        clean.append(x)
    idea['systems'] = clean
    idea['customer'] = yes_no(get('customer'))
    idea['personal'] = yes_no(get('personal'))
    idea['people'] = yes_no(get('people'))
    idea['owner'] = owner_from(get('owner'), name)
    idea['notes'] = squash(get('notes'))
    return {'idea': idea, 'notes': notes}


def short_header(h):
    w = squash(h).split(' ')
    return ' '.join(w[:9]) + '...' if len(w) > 9 else squash(h)


def read_ideas(text, file_name=None, override=None):
    t = read_table(text)
    res = {'name': file_name or 'pasted table', 'error': t['error'], 'headers': t['headers'], 'mapping': [], 'rows': len(t['rows']),
           'blank': t['blank'], 'ideas': [], 'messages': [], 'extras': []}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append({'row': t['unclosed'], 'field': '', 'level': 'error', 'text': unclosed_text(t['unclosed'])})
    mapping = map_columns(t['headers'], t['rows'])
    if override:
        for c in range(len(mapping)):
            if c < len(override) and override[c] is not None:
                mapping[c]['field'] = override[c]
                mapping[c]['score'] = 9 if override[c] else 0
        seen = set()
        for c in range(len(mapping)):
            fk = mapping[c]['field']
            if not fk:
                continue
            if fk in seen:
                res['messages'].append({'row': 0, 'field': fk, 'level': 'error', 'text': 'Two columns were set to ' + field_label(fk) + '; only the first is used.'})
                mapping[c]['field'] = ''
            seen.add(fk)
    res['mapping'] = mapping
    mapped = {}
    for c in range(len(mapping)):
        if mapping[c]['field']:
            mapped[mapping[c]['field']] = c
    for c in range(len(mapping)):
        if not mapping[c]['field'] and mapping[c]['header']:
            res['extras'].append(mapping[c]['header'])
    if 'title' not in mapped and 'process' not in mapped:
        res['error'] = 'Could not tell which column holds the ideas themselves. Choose the idea column by hand.'
        return res
    nh = len(t['headers'])
    d_order = date_order(t['rows'], mapped.get('submitted'))
    if d_order == 'mdy':
        res['messages'].append({'row': 0, 'field': 'submitted', 'level': 'note', 'text': MDY_NOTE})
    for rec in t['rows']:
        cl = rec['cells']
        cells = {}
        for key, col in mapped.items():
            cells[key] = cl[col] if col < len(cl) else ''
        if len(cl) > nh:
            res['messages'].append({'row': rec['rec'], 'field': '', 'level': 'note',
                                    'text': 'Row %d has %d more cells than the header; the extra cells were ignored.' % (rec['rec'], len(cl) - nh)})
        out = normalise_row(cells, d_order)
        idea = out['idea']
        if not idea['title'] and not idea['process']:
            res['messages'].append({'row': rec['rec'], 'field': '', 'level': 'error',
                                    'text': 'Row %d has no idea in it (no name or description), so it was skipped.' % rec['rec']})
            continue
        idea['source'] = res['name'] + ' row ' + str(rec['rec'])
        extra = []
        for c in range(len(mapping)):
            if mapping[c]['field'] or not mapping[c]['header']:
                continue
            v = squash(cl[c] if c < len(cl) else '')
            if v:
                extra.append(short_header(mapping[c]['header']) + ': ' + v)
        if idea['site']:
            extra.insert(0, 'Site: ' + idea['site'])
        if extra:
            idea['notes'] = idea['notes'] + ' | ' + ' | '.join(extra) if idea['notes'] else ' | '.join(extra)
        for nt in out['notes']:
            header = t['headers'][mapped[nt['field']]] if nt['field'] in mapped else field_label(nt['field'])
            res['messages'].append({'row': rec['rec'], 'field': nt['field'], 'level': nt['level'],
                                    'text': 'Row %d, "%s": %s.' % (rec['rec'], short_header(header), nt['text'])})
        res['ideas'].append(idea)
    if res['ideas']:
        # Questions that scoring or the governance flags rely on: say plainly when none of the columns answers them.
        for wk, consequence in WATCH:
            if wk not in mapped:
                res['messages'].append({'row': 0, 'field': wk, 'level': 'error', 'text': 'No column was matched to "' + field_label(wk) + '", so ' + consequence +
                                        '. If your form asked it, choose that column under Which column is which.'})
                continue
            if all(x[wk] is None or x[wk] == '' for x in res['ideas']):
                res['messages'].append({'row': 0, 'field': wk, 'level': 'error', 'text': 'The "' + short_header(t['headers'][mapped[wk]]) +
                                        '" column is empty in every row, so ' + consequence + '.'})
        for mp in mapping:
            if mp['field'] or not looks_like_question(mp['header']):
                continue
            res['messages'].append({'row': 0, 'field': '', 'level': 'note', 'text': 'The column "' + short_header(mp['header']) +
                                    "\" was not matched to any question, so its answers are kept only in each idea's notes. If it answers one of the questions, choose it under Which column is which."})
    if not res['ideas'] and not res['error']:
        res['error'] = 'No ideas could be read from this file.'
    return res


WATCH = [['dept', 'every idea has no team and is valued at the default hourly rate'], ['volume', 'no idea can be valued until it has how many times a month'],
         ['minutes', 'no idea can be valued until it has minutes per task'], ['customer', 'no idea is flagged for customers or clients seeing it'],
         ['personal', 'no idea is flagged for using personal data'], ['people', 'no idea is flagged for helping make decisions about people']]


def looks_like_question(h):
    s = squash(h)
    return s != '' and (s[-1] == '?' or len(s.split(' ')) >= 5)


# ------------------------------------------------------------------ the project

SET_KEYS = ['feasData', 'feasIntegration', 'feasSkills', 'feasChange', 'effort', 'spend', 'runCost', 'scaleCost', 'users', 'pilotUsers', 'prevent',
            'hourly', 'start', 'weeks', 'target', 'minimum', 'adoptionMin', 'measure', 'salesMinimum']


def default_settings():
    return {
        'org': '',
        'weights': {'value': 50, 'ease': 30, 'speed': 20},
        'easeWeights': {'data': 30, 'integration': 25, 'skills': 20, 'change': 25},
        'fullMarks': 2000000,
        'hourly': [['Shops', 1420], ['Production', 1560], ['Finance', 2350], ['HR', 2200], ['Marketing', 2100], ['Customer service', 1640], ['Other', 1800]],
        'weekCost': 90000,
        'spread': 25,
        'prevent': [25, 50, 75],
        'governanceWeeks': 3,
        'riskPenalty': 0,
        'valueLine': 1000000,
        'effortLine': 6,
        'pilotWeeks': 6,
        'baselineWeeks': 2,
        'extendWeeks': 4,
        'cv': 40,
        'level': 90,
        'paybackLimit': 12,
        'adoptionMin': 60,
        'errorGuard': 10,
        'toolCost': 30000,
        'connectCost': 40000,
        'userCost': 1200,
        'systemRunCost': 2500,
        'margin': 50,
        'longestWeeks': 12,
    }


def default_round():
    return {'name': 'Next round', 'start': '', 'capacity': 16, 'budget': 600000, 'maxPilots': 3, 'objective': 'score', 'includeFlagged': True,
            'pinned': [], 'excluded': []}


def new_project():
    return {'app': APP, 'version': VERSION, 'saved': '', 'settings': default_settings(), 'round': default_round(), 'ideas': [], 'notDuplicates': [],
            'mergedKeys': [], 'pilots': [], 'decisions': [], 'imports': [], 'snapshot': None}


def idea_key(idea):
    return lower_ascii(squash((idea['raisedBy'][0] if idea['raisedBy'] else '') + '|' + idea['title'] + '|' + idea['process'] + '|' + idea['submitted']))


_RX_ID = re.compile(r'I([0-9]+)\Z')


def next_number(project):
    n = 0
    for x in project['ideas']:
        if x['n'] > n:
            n = x['n']
    for p in project['pilots']:
        m = _RX_ID.match(p['ideaId'])
        if m and int(m.group(1)) > n:
            n = int(m.group(1))
    return n + 1


MAX_IDEAS = 5000


def add_ideas(project, read, date=''):
    keys = {}
    out = {'added': [], 'repeats': 0, 'capped': 0, 'messages': []}
    for x in project['ideas']:
        keys[idea_key(x)] = x['id']
    # Rows merged into another idea are remembered, so reading the same export again does not bring them back.
    merged = set()
    for mk in project['mergedKeys']:
        if not keys.get(mk['key']):
            keys[mk['key']] = mk['id']
            merged.add(mk['key'])
    n = next_number(project)
    for idea in read['ideas']:
        key = idea_key(idea)
        if keys.get(key):
            out['repeats'] += 1
            out['messages'].append(idea['source'] + (' was merged into ' + keys[key] + ' before' if key in merged else ' repeats ' + keys[key] + ' word for word') +
                                   ', so it was not added again.')
            continue
        if len(project['ideas']) >= MAX_IDEAS:
            out['capped'] += 1
            continue
        idea['n'] = n
        idea['id'] = 'I' + pad(n, 2)
        n += 1
        keys[key] = idea['id']
        project['ideas'].append(idea)
        out['added'].append(idea['id'])
    if out['capped']:
        out['messages'].append('The tray holds up to ' + fmt_int(MAX_IDEAS) + ' ideas, so ' + plural(out['capped'], 'more idea') + ' from ' + read['name'] +
                               (' was' if out['capped'] == 1 else ' were') + ' not added. Shortlist the ideas first, or split the file across projects.')
    project['imports'].append({'name': read['name'], 'date': date or '', 'rows': read['rows'], 'added': len(out['added']), 'repeats': out['repeats'],
                               'problems': sum(1 for m in read['messages'] if m['level'] == 'error')})
    return out


def idea_index(project):
    """ID to idea, keeping the first idea with each ID (as find_idea does), for loops over every idea."""
    out = {}
    for idea in project['ideas']:
        out.setdefault(idea['id'], idea)
    return out


def find_idea(project, ident):
    for x in project['ideas']:
        if x['id'] == ident:
            return x
    return None


def find_pilot(project, ident):
    for p in project['pilots']:
        if p['ideaId'] == ident:
            return p
    return None


# ------------------------------------------------------------------ checks: duplicates and gaps

STOP = ['a', 'an', 'the', 'and', 'or', 'of', 'to', 'for', 'in', 'on', 'at', 'by', 'with', 'from', 'into', 'it', 'its', 'is', 'are', 'be', 'was',
        'we', 'our', 'us', 'i', 'my', 'me', 'you', 'your', 'they', 'them', 'their', 'this', 'that', 'these', 'those', 'so', 'as', 'do', 'does', 'did',
        'can', 'could', 'would', 'should', 'will', 'may', 'might', 'have', 'has', 'had', 'get', 'gets', 'got', 'make', 'makes', 'use', 'using', 'used',
        'ai', 'help', 'helps', 'tool', 'automatically', 'auto', 'each', 'every', 'all', 'any', 'some', 'more', 'less', 'much', 'many', 'time', 'times',
        'then', 'than', 'when', 'what', 'which', 'who', 'how', 'out', 'up', 'not', 'no', 'just', 'also', 'one', 'by', 'via', 'per', 'day', 'week', 'month',
        'today', 'currently', 'now', 'way', 'lot', 'lots', 'need', 'needs', 'someone', 'staff', 'team', 'there', 'about', 'if', 'but', 'over', 'way']
STOP_SET = set(STOP)


CONSONANTS = 'bcdfghjklmnpqrstvwxyz'


def stem(w):
    """A light stemmer: "code", "codes", "coded" and "coding" all become "cod"; "plan" and "planning" both "plan"."""
    s = w
    if utf16_len(s) > 5 and s[-3:] == 'ing':
        s = s[:-3]
    elif utf16_len(s) > 4 and s[-2:] == 'ed' and s[-3:] != 'eed':
        s = s[:-2]
    elif utf16_len(s) > 4 and s[-3:] == 'ies':
        return s[:-3] + 'y'
    elif utf16_len(s) > 3 and s[-1:] == 's' and s[-2:] not in ('ss', 'us', 'is'):
        s = s[:-1]
    if utf16_len(s) > 3 and s[-1:] == 'e':
        s = s[:-1]
    if utf16_len(s) > 3 and s[-1:] in CONSONANTS and s[-1:] != '' and s[-1:] == s[-2:-1]:
        s = s[:-1]
    return s


def key_words(text):
    out = []
    for w in words(text):
        if w in STOP_SET or utf16_len(w) < 2:
            continue
        s = stem(w)
        if s in STOP_SET:
            continue
        if s not in out:
            out.append(s)
    return out


def overlap(a, b):
    bs = set(b)
    shared = [x for x in a if x in bs]
    return {'shared': shared, 'union': len(a) + len(b) - len(shared)}


def pair_key(a, b):
    return a + '|' + b if a < b else b + '|' + a


def find_duplicates(project):
    ideas = [x for x in project['ideas'] if x['status'] != 'merged']
    kw, tw, index, groups = [], [], {}, {}
    for i, x in enumerate(ideas):
        kw.append(key_words(x['title'] + ' ' + x['process']))
        tw.append(key_words(x['title']))
        gk = ' '.join(kw[i])
        if gk:
            groups.setdefault(gk, []).append(i)
        for w in kw[i]:
            index.setdefault(w, []).append(i)
    limit = max(200, len(ideas) // 10)
    nots = set(project['notDuplicates'])
    out = []
    for i in range(len(ideas)):
        cand = set()
        for w in kw[i]:
            lst = index[w]
            if len(lst) > limit:
                continue
            for q in lst:
                if q > i:
                    cand.add(q)
        group = groups.get(' '.join(kw[i]))
        if group and group[0] == i:
            cand.update(group[1:])
        for j in sorted(cand):
            a, b = ideas[i], ideas[j]
            if pair_key(a['id'], b['id']) in nots:
                continue
            al = overlap(kw[i], kw[j])
            tt = overlap(tw[i], tw[j])
            same = same_team(a['dept'], b['dept'])
            sh = len(al['shared'])
            short = min(len(kw[i]), len(kw[j]))
            sim = (100 * sh) // short if short else 0
            tsim = (100 * len(tt['shared'])) // tt['union'] if tt['union'] else 0
            hit = (sh >= 3 and ((same and 100 * sh >= 40 * short) or 100 * sh >= 60 * short)) or \
                (len(tt['shared']) >= 2 and 100 * len(tt['shared']) >= 60 * tt['union'])
            if not hit:
                continue
            why = 'Shares %d of the %d key words in the shorter description (%s)' % (sh, short, ', '.join(al['shared'][:6])) + ('; both from ' + a['dept'] if same else '')
            out.append({'a': a['id'], 'b': b['id'], 'similarity': sim, 'titleSimilarity': tsim, 'sameTeam': same, 'why': why})
            if len(out) >= 500:
                return out
    return out


def merge_tri(a, b):
    if not a:
        return list(b) if b else None
    if not b:
        return list(a)
    lo = min(a[1] if a[0] is None else a[0], b[1] if b[0] is None else b[0])
    hi = max(a[1] if a[2] is None else a[2], b[1] if b[2] is None else b[2])
    if lo == a[1] and hi == a[1]:
        return list(a)
    return [lo, a[1], hi]


def merge_ideas(project, keep_id, drop_id):
    keep = find_idea(project, keep_id)
    drop = find_idea(project, drop_id)
    if not keep or not drop or keep is drop:
        return ''
    filled = []
    keep_key, drop_key, mk = idea_key(keep), idea_key(drop), project['mergedKeys']
    for p in drop['raisedBy']:
        if p not in keep['raisedBy']:
            keep['raisedBy'].append(p)
    for k in ['dept', 'process', 'submitted', 'email', 'site', 'dataOwner', 'dataWhereText', 'dataWhere', 'customer', 'personal', 'people', 'owner']:
        if not keep[k] and drop[k]:
            keep[k] = drop[k]
            filled.append(k)
    if drop['notes']:
        keep['notes'] = keep['notes'] + ' | ' + drop['notes'] if keep['notes'] else drop['notes']
    for k in ['customer', 'personal', 'people']:
        if drop[k] == 'yes' or (drop[k] == 'unsure' and keep[k] == 'no'):
            keep[k] = drop[k]
    for k in ['help', 'systems']:
        for v in drop[k]:
            if v not in keep[k]:
                keep[k].append(v)
    for k in ['volume', 'minutes', 'share', 'errRate', 'errCost', 'revenue']:
        if not keep[k] and drop[k]:
            filled.append(k)
        keep[k] = merge_tri(keep[k], drop[k])
    keep['mergedFrom'].append(drop['id'] + ' ' + drop['title'])
    keep['mergedFrom'].extend(drop['mergedFrom'])
    # Remember both rows as they were read, so next quarter's export does not add them back.
    for x in mk:
        if x['id'] == drop['id']:
            x['id'] = keep['id']
    if idea_key(keep) != keep_key and not any(x['key'] == keep_key for x in mk):
        mk.append({'key': keep_key, 'id': keep['id']})
    if not any(x['key'] == drop_key for x in mk):
        mk.append({'key': drop_key, 'id': keep['id']})
    project['ideas'] = [x for x in project['ideas'] if x['id'] != drop['id']]
    r = project['round']
    r['pinned'] = [x for x in r['pinned'] if x != drop['id']]
    r['excluded'] = [x for x in r['excluded'] if x != drop['id']]
    labels = [field_label(k) for k in filled]
    return 'Merged ' + drop['id'] + ' into ' + keep['id'] + ' (now raised by ' + plural(len(keep['raisedBy']), 'person', 'people') + ')' + \
        ('; filled in ' + list_text(labels) + ' from ' + drop['id'] if labels else '') + '.'


NEEDED = [['volume', 'how many times a month'], ['minutes', 'minutes per task'], ['dataOwner', 'who owns the data'], ['errRate', 'the current mistake rate']]


def missing_for(idea):
    out = []
    for k, _ in NEEDED:
        v = idea.get(k)
        if v is None or v == '':
            out.append(k)
    return out


def missing_text(keys):
    return list_text([t for k, t in NEEDED if k in keys])


# ------------------------------------------------------------------ scoring

USERS = [['Shops', 12], ['Production', 8], ['Customer service', 6]]


def rate_for(settings, dept):
    """The team's own rate ('own'), else the rate for its kind of team ('like'), else the default ('default')."""
    other, low, group, like = 1800, lower_ascii(squash(dept or '')), team_group(dept), None
    for name, v in settings['hourly']:
        if name == 'Other':
            other = v
            continue
        if low and lower_ascii(name) == low:
            return {'pence': v, 'source': 'own', 'like': ''}
        if group and name == group and like is None:
            like = v
    if like is not None:
        return {'pence': like, 'source': 'like', 'like': group}
    return {'pence': other, 'source': 'default', 'like': ''}


def hourly_for(settings, dept):
    return rate_for(settings, dept)['pence']


def users_for(dept):
    g = team_group(dept)
    for name, v in USERS:
        if name == g:
            return v
    return 4


def spread_tri(t, spread, cap):
    if not t:
        return None
    mid = t[1]
    lo = t[0] if t[0] is not None else round_div(mid * (100 - spread), 100)
    hi = t[2] if t[2] is not None else round_div(mid * (100 + spread), 100)
    if cap and hi > cap:
        hi = cap
    if lo < 0:
        lo = 0
    if lo > mid:
        lo = mid
    if hi < mid:
        hi = mid
    return [lo, mid, hi]


def skill_score(help_list):
    if not help_list:
        return 3
    best = 5
    for x in help_list:
        h = lower_ascii(x)
        s = 3
        if 'draft' in h or 'write' in h or 'summar' in h:
            s = 4
        elif 'forecast' in h or 'predict' in h or 'pattern' in h or 'spot' in h or 'image' in h or 'photo' in h:
            s = 2
        if s < best:
            best = s
    return best


def risk_flags(idea):
    out = []

    def add(k, yes, text):
        if idea[k] == 'yes':
            out.append({'key': k, 'text': yes})
        elif idea[k] == 'unsure':
            out.append({'key': k, 'text': text + ' (answered not sure, so counted until checked)'})
    add('personal', 'uses personal data', 'may use personal data')
    add('customer', 'customers would see it', 'customers may see it')
    add('people', 'helps decide things about people', 'may help decide things about people')
    return out


def set_val(idea, key, fallback):
    v = idea['set'].get(key)
    return fallback if v is None else v


def score_idea(idea, settings):
    sp = settings['spread']
    s = {'id': idea['id'], 'n': idea['n'], 'title': idea['title'], 'dept': idea['dept'], 'status': idea['status'], 'missing': missing_for(idea), 'notes': []}
    volume = spread_tri(idea['volume'], sp, 1000000)
    minutes = spread_tri(idea['minutes'], sp, 100000)
    share = spread_tri(idea['share'], sp, 100) if idea['share'] else [10, 30, 60]
    if not idea['share']:
        s['notes'].append('no share of time given, so 10% to 60% (likely 30%) was assumed')
    err_rate = spread_tri(idea['errRate'], sp, 1000)
    err_cost = spread_tri(idea['errCost'], sp, 0)
    revenue = spread_tri(idea['revenue'], sp, 0)
    prevent = set_val(idea, 'prevent', settings['prevent'])
    hourly = clamp(set_val(idea, 'hourly', hourly_for(settings, idea['dept'])), 0, 50000)
    singles = [k for k in ['volume', 'minutes', 'share', 'errRate', 'errCost', 'revenue'] if idea[k] and (idea[k][0] is None or idea[k][2] is None)]
    if singles:
        s['notes'].append('one number was given for ' + list_text([field_label(k) for k in singles]) + ', so low and high are ' + str(sp) + '% either side')
    s['drivers'] = {'volume': volume, 'minutes': minutes, 'share': share, 'errRate': err_rate, 'prevent': prevent, 'errCost': err_cost, 'revenue': revenue, 'hourly': hourly}
    time, err, rev, min_saved, err_avoided = [0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0], [0, 0, 0]
    for k in range(3):
        if volume and minutes:
            min_saved[k] = round_div(volume[k] * minutes[k] * share[k], 1000)
            time[k] = round_div(min_saved[k] * hourly, 60)
        if volume and err_rate and err_cost:
            err_avoided[k] = round_div(volume[k] * err_rate[k] * prevent[k], 10000)
            err[k] = round_div(err_avoided[k] * err_cost[k], 10)
        if revenue:
            rev[k] = round_div(revenue[k] * settings['margin'], 100)
    s['monthly'] = {'time': time, 'errors': err, 'revenue': rev, 'total': [time[0] + err[0] + rev[0], time[1] + err[1] + rev[1], time[2] + err[2] + rev[2]]}
    s['hoursYear'] = [round_div(min_saved[0], 5), round_div(min_saved[1], 5), round_div(min_saved[2], 5)]
    s['mistakesYear'] = [round_div(err_avoided[0] * 12, 10), round_div(err_avoided[1] * 12, 10), round_div(err_avoided[2] * 12, 10)]
    s['annual'] = [s['monthly']['total'][0] * 12, s['monthly']['total'][1] * 12, s['monthly']['total'][2] * 12]
    s['expected'] = round_div(s['annual'][0] + 4 * s['annual'][1] + s['annual'][2], 6)
    s['complete'] = bool((volume and minutes) or revenue or (volume and err_rate and err_cost))
    s['valueScore'] = min(100, round_div(100 * s['expected'], settings['fullMarks'])) if settings['fullMarks'] > 0 else 0
    dw = idea['dataWhere']
    d = 5 if dw == 'one' else 3 if dw == 'several' else 1 if dw == 'paper' else 2
    if not idea['dataOwner'] and d > 1:
        d -= 1
    nsys = len(idea['systems'])
    integ = 5 if nsys == 0 else 4 if nsys == 1 else 3 if nsys == 2 else 2 if nsys == 3 else 1
    sk = skill_score(idea['help'])
    ch = 4 - (1 if team_group(idea['dept']) in ('Shops', 'Production') else 0) - (1 if idea['customer'] in ('yes', 'unsure') else 0)
    s['easeFrom'] = {'data': d, 'integration': integ, 'skills': sk, 'change': ch}
    s['ease'] = {'data': clamp(set_val(idea, 'feasData', d), 1, 5), 'integration': clamp(set_val(idea, 'feasIntegration', integ), 1, 5),
                 'skills': clamp(set_val(idea, 'feasSkills', sk), 1, 5), 'change': clamp(set_val(idea, 'feasChange', ch), 1, 5)}
    ew = settings['easeWeights']
    ew_sum = ew['data'] + ew['integration'] + ew['skills'] + ew['change']
    e = s['ease']
    s['easeScore'] = round_div((ew['data'] * (e['data'] - 1) + ew['integration'] * (e['integration'] - 1) + ew['skills'] * (e['skills'] - 1) +
                                ew['change'] * (e['change'] - 1)) * 25, ew_sum) if ew_sum > 0 else 0
    s['effortFrom'] = 2 + (5 - e['data']) + (5 - e['integration']) + (5 - e['skills']) + (5 - e['change']) // 2
    s['effort'] = max(1, set_val(idea, 'effort', s['effortFrom']))
    s['spend'] = set_val(idea, 'spend', settings['toolCost'] + settings['connectCost'] * nsys)
    s['users'] = max(1, set_val(idea, 'users', users_for(idea['dept'])))
    s['runCost'] = set_val(idea, 'runCost', settings['userCost'] * s['users'] + settings['systemRunCost'] * nsys)
    s['flags'] = risk_flags(idea)
    s['governance'] = len(s['flags']) > 0
    s['setupWeeks'] = (5 - e['data']) + (5 - e['integration'])
    s['ttv'] = s['setupWeeks'] + settings['pilotWeeks'] + (settings['governanceWeeks'] if s['governance'] else 0)
    s['speedScore'] = clamp(100 - (s['ttv'] - 4) * 5, 0, 100)
    w = settings['weights']
    w_sum = w['value'] + w['ease'] + w['speed']
    base = round_div(w['value'] * s['valueScore'] + w['ease'] * s['easeScore'] + w['speed'] * s['speedScore'], w_sum) if w_sum > 0 else 0
    s['priority'] = clamp(base - settings['riskPenalty'] * len(s['flags']), 0, 100)
    hi_v = s['expected'] >= settings['valueLine']
    lo_e = s['effort'] <= settings['effortLine']
    s['quadrant'] = ('Quick win' if lo_e else 'Big bet') if hi_v else ('Fill-in' if lo_e else 'Hard going')
    m = s['monthly']
    s['mainDriver'] = 'time' if m['time'][1] >= m['errors'][1] and m['time'][1] >= m['revenue'][1] else ('errors' if m['errors'][1] >= m['revenue'][1] else 'revenue')
    return s


def rank_compare(a, b):
    if a['complete'] != b['complete']:
        return -1 if a['complete'] else 1
    return (b['priority'] - a['priority']) or (b['expected'] - a['expected']) or (a['effort'] - b['effort']) or (a['n'] - b['n'])


EASE_LABELS = [['data', 'data readiness'], ['integration', 'connecting systems'], ['skills', 'the AI skills needed'], ['change', 'the change for staff']]


def driver_text(s):
    if s['mainDriver'] == 'time':
        return 'staff time (about ' + fmt_int(s['hoursYear'][1]) + ' hours a year)'
    if s['mainDriver'] == 'errors':
        return 'fewer mistakes (about ' + fmt_int(s['mistakesYear'][1]) + ' a year)'
    return 'extra sales'


def reason_for(s, prev, settings):
    if not s['complete']:
        return 'Not ranked with the others yet: it needs ' + missing_text([k for k in s['missing'] if k in ('volume', 'minutes')]) + \
            ' before it can be valued. Fill these in and it takes its place.'
    parts = ['Expected ' + gbp(s['expected']) + ' a year (likely ' + gbp(s['annual'][1]) + ', range ' + gbp(s['annual'][0]) + ' to ' + gbp(s['annual'][2]) + '), mostly from ' + driver_text(s)]
    low = None
    for key, label in EASE_LABELS:
        v = s['ease'][key]
        if v <= 2 and (low is None or v < s['ease'][low[0]]):
            low = [key, label]
    parts.append('held back by ' + low[1] + ' (' + str(s['ease'][low[0]]) + ' out of 5)' if low else
                 'straightforward to set up (ease ' + str(s['easeScore']) + ' out of 100)')
    parts.append('first value in about ' + str(s['ttv']) + ' weeks')
    text = '; '.join(parts) + '.'
    if s['governance']:
        text += ' Needs a governance review first: ' + list_text([f['text'] for f in s['flags']]) + '.'
    if prev and prev['complete']:
        w = settings['weights']
        gaps = [['value', w['value'] * (prev['valueScore'] - s['valueScore'])], ['ease', w['ease'] * (prev['easeScore'] - s['easeScore'])],
                ['speed', w['speed'] * (prev['speedScore'] - s['speedScore'])],
                ['flags', settings['riskPenalty'] * (len(s['flags']) - len(prev['flags'])) * (w['value'] + w['ease'] + w['speed'])]]
        top = gaps[0]
        for g in gaps[1:]:
            if g[1] > top[1]:
                top = g
        if top[1] <= 0:
            why = 'level on score; the tie is broken by likely value, then effort'
        elif top[0] == 'value':
            why = 'mainly on value (' + gbp(prev['expected']) + ' against ' + gbp(s['expected']) + ' a year)'
        elif top[0] == 'ease':
            why = 'mainly on ease (' + str(prev['easeScore']) + ' against ' + str(s['easeScore']) + ' out of 100)'
        elif top[0] == 'speed':
            why = 'mainly on speed (' + str(prev['ttv']) + ' against ' + str(s['ttv']) + ' weeks to first value)'
        else:
            why = 'mainly on governance flags'
        text += ' Behind ' + prev['title'] + ' (' + str(prev['priority']) + ') ' + why + '.'
    return text


def score_all(project):
    lst = [score_idea(x, project['settings']) for x in project['ideas']]
    lst.sort(key=cmp_to_key(rank_compare))
    for i, s in enumerate(lst):
        s['rank'] = i + 1
        s['reason'] = ordinal(i + 1) + ', score ' + str(s['priority']) + '. ' + reason_for(s, lst[i - 1] if i > 0 else None, project['settings'])
    return lst


# ------------------------------------------------------------------ choosing the pilots

SEARCH_LIMIT = 2000000
SEARCH_MAX = 60


class _Cut(Exception):
    pass


def search_best(items, cap, budget, max_n):
    n = len(items)
    prefix = [0]
    for it in items:
        prefix.append(prefix[-1] + it['obj'])
    state = {'best_obj': -1, 'best_pick': [], 'nodes': 0, 'cut': False}
    pick = []

    def dfs(at, obj, weeks, spend):
        state['nodes'] += 1
        if state['nodes'] > SEARCH_LIMIT:
            state['cut'] = True
            return
        if obj > state['best_obj']:
            state['best_obj'] = obj
            state['best_pick'] = list(pick)
        slots = max_n - len(pick)
        if at >= n or slots <= 0:
            return
        bound = prefix[min(n, at + slots)] - prefix[at]
        if obj + bound <= state['best_obj']:
            return
        it = items[at]
        if weeks + it['weeks'] <= cap and spend + it['spend'] <= budget:
            pick.append(at)
            dfs(at + 1, obj + it['obj'], weeks + it['weeks'], spend + it['spend'])
            pick.pop()
            if state['cut']:
                return
        dfs(at + 1, obj, weeks, spend)
    dfs(0, 0, 0, 0)
    return {'obj': state['best_obj'], 'pick': state['best_pick'], 'nodes': state['nodes'], 'proven': not state['cut']}


_RX_TIME_WARN = re.compile(r'time-saving|task time')


def what_more(project, scored):
    r = project['round']
    cache = {}
    base = choose_portfolio(project, scored, explain=False, cache=cache)
    by_id = {s['id']: s for s in scored}
    cases = [['weeks', 4, 'With 4 more people-weeks'], ['budget', 100000, 'With \u00a31,000 more budget'], ['places', 1, 'With one more pilot place'],
             ['weeks', -4, 'With 4 fewer people-weeks']]
    out = []
    base_ids = [c['id'] for c in base['chosen']]
    for kind, change, label in cases:
        saved = (r['capacity'], r['budget'], r['maxPilots'])
        if kind == 'weeks':
            r['capacity'] = max(0, r['capacity'] + change)
        elif kind == 'budget':
            r['budget'] = r['budget'] + change
        else:
            r['maxPilots'] = r['maxPilots'] + change
        alt = choose_portfolio(project, scored, explain=False, cache=cache)
        r['capacity'], r['budget'], r['maxPilots'] = saved
        if change < 0 and saved[0] == 0:
            continue
        ids = [c['id'] for c in alt['chosen']]
        added = [x for x in ids if x not in base_ids]
        dropped = [x for x in base_ids if x not in ids]
        value = sum(by_id[x]['annual'][1] for x in added) - sum(by_id[x]['annual'][1] for x in dropped)
        if not added and not dropped:
            text = label + ': the plan would not change.'
        else:
            parts = []
            if added:
                parts.append('add ' + list_text([by_id[x]['title'] for x in added]))
            if dropped:
                parts.append(('lose ' if change < 0 else 'drop ') + list_text([by_id[x]['title'] for x in dropped]))
            delta = alt['obj'] - base['obj']
            text = label + ': ' + ' and '.join(parts) + ' (' + ('+' if delta >= 0 else '') + fmt_int(delta) + (' pence' if r['objective'] == 'value' else ' points') + \
                ', ' + ('+' if value >= 0 else '-') + gbp(abs(value)) + ' a year likely).'
        out.append({'kind': kind, 'change': change, 'added': added, 'dropped': dropped, 'objDelta': alt['obj'] - base['obj'], 'valueDelta': value, 'text': text})
    return out


def charter_checks(c, today, longest=None):
    out = []
    d = charter_dates(c)
    if longest is None:
        longest = 12

    def add(level, text):
        out.append({'level': level, 'text': text})
    if not c['owner'] or c['owner'] == 'To be agreed':
        add('fix', 'Name an owner: someone has to keep the log going and bring the evidence to the review.')
    if c['measure'] == 'sales':
        if c['baselineWeeks'] < 2:
            add('fix', 'A sales baseline shorter than two weeks catches too few trading days; make it at least two weeks.')
    elif c['volume'] > 0 and weeks_to_time(c) > longest:
        add('fix', 'At about ' + fmt_int(c['volume']) + ' tasks a month it would take ' + plural(weeks_to_time(c), 'week') + ' to time the ' + fmt_int(c['samples']) +
            ' tasks needed, before the pilot and again during it, longer than the ' + plural(longest, 'week') +
            ' this project allows. Pilot it on a busier task, judge it another way, or accept a much wider interval.')
    elif c['volume'] > 0:
        per_week = c['volume'] * 7
        in_base = (per_week * c['baselineWeeks']) // 30
        in_pilot = (per_week * c['weeks']) // 30
        if in_base < c['samples']:
            weeks_needed = ceil_div(c['samples'] * 30, per_week)
            add('fix', 'At about ' + fmt_int(c['volume']) + ' tasks a month, ' + plural(c['baselineWeeks'], 'week') + ' of baseline gives about ' + fmt_int(in_base) +
                ' tasks to time, fewer than the %d needed. Make the baseline ' % c['samples'] + plural(weeks_needed, 'week') + ', or accept a wider interval.')
        if in_pilot < c['samples']:
            add('fix', 'At about ' + fmt_int(c['volume']) + ' tasks a month, the %d-week pilot gives about ' % c['weeks'] + fmt_int(in_pilot) +
                ' tasks to time, fewer than the %d needed. Run it for ' % c['samples'] + plural(ceil_div(c['samples'] * 30, per_week), 'week') + '.')
    else:
        add('fix', 'There is no task volume, so the number of timings cannot be checked.')
    if c['pilotUsers'] < 3:
        add('note', 'With ' + plural(c['pilotUsers'], 'pilot user') + ', adoption can only be ' + ('0% or 100%' if c['pilotUsers'] == 1 else '0%, 50% or 100%') +
            "; one person's holiday decides it.")
    if d:
        if today is not None and d['baselineStart'] < today and c['status'] == 'draft':
            nxt = today + (7 - weekday(today)) % 7 + 7 * c['baselineWeeks']
            add('fix', 'The baseline would have started on ' + date_short(d['baselineStart']) + ', which has passed. Start the pilot on ' + date_text(nxt) + ' or later.')
        if weekday(d['start']) >= 5:
            add('note', 'The pilot starts on a ' + ('Saturday' if weekday(d['start']) == 5 else 'Sunday') + '; a Monday start keeps the weeks clean.')
    if c['flags']:
        add('fix', 'Book the governance review before the baseline starts (' + list_text(c['flags']) + ').')
    if c['measure'] != 'sales' and c['target'] - c['minimum'] < 10 and c['target'] >= c['minimum']:
        add('note', 'The target is only %d points above the minimum, so even a pilot that goes as hoped may end up being extended.' % (c['target'] - c['minimum']))
    return out


def weeks_to_time(c):
    """Weeks of tasks needed to time the charter's sample before the pilot (and as many again during it); 0 when unknown."""
    return 0 if c['measure'] == 'sales' or not c['volume'] > 0 or not c['samples'] > 0 else ceil_div(c['samples'] * 30, c['volume'] * 7)


def not_worth(c, settings=None):
    if c['measure'] == 'sales':
        if c['salesMinimum'] > c['salesTarget']:
            return 'not worth piloting as estimated: the likely extra sales (' + gbp_pence(c['salesTarget']) + ' a site a day) are below the ' + \
                gbp_pence(c['salesMinimum']) + ' it needs to pay back'
        if c['payback'] is None:
            return 'not worth piloting as estimated: running it at scale would cost more than its likely value'
        return ''
    if c['minimum'] >= 100:
        return 'not worth piloting as estimated: even saving all the time would not pay back scaling it up'
    if c['target'] < c['minimum']:
        return 'not worth piloting as estimated: the likely saving (%d%%) is below the %d%% it needs to pay back' % (c['target'], c['minimum'])
    if c['payback'] is None:
        return 'not worth piloting as estimated: running it at scale would cost more than its likely value'
    longest = settings['longestWeeks'] if settings else 12
    wk = weeks_to_time(c)
    if wk > longest:
        return 'cannot be measured in a sensible time: at about ' + fmt_int(c['volume']) + ' tasks a month it would take ' + plural(wk, 'week') + ' to time the ' + \
            fmt_int(c['samples']) + ' tasks needed, before the pilot and again during it (this project allows ' + plural(longest, 'week') + \
            '); pilot it on a busier task or judge it another way'
    return ''


def status_text(st):
    return {'pilot': 'under glass', 'scaled': 'planted out', 'stopped': 'composted', 'parked': 'parked'}.get(st, 'idea')


def choose_portfolio(project, scored, explain=True, cache=None):
    """The pilots to run this round. explain=False skips the reasons for the ideas left out (the companion's sensitivity
    job calls this many times). cache (optional) keeps each idea's eligibility between calls that change only the
    capacity, budget or places."""
    r = project['round']
    ideas = None
    res = {'chosen': [], 'left': [], 'weeks': 0, 'spend': 0, 'obj': 0, 'nodes': 0, 'proven': True, 'searched': 0, 'messages': [], 'objective': r['objective'],
           'committed': [], 'committedWeeks': 0, 'committedSpend': 0}

    def obj_of(s):
        return s['expected'] if r['objective'] == 'value' else s['priority']
    elig, forced = [], []
    for s in scored:
        why = ''
        if cache is not None and s['id'] in cache:
            why = cache[s['id']]
        elif s['status'] != 'idea':
            why = 'parked by you' if s['status'] == 'parked' else 'already piloted (' + status_text(s['status']) + ')'
        elif not s['complete']:
            why = 'cannot be valued yet: it needs ' + missing_text([k for k in s['missing'] if k in ('volume', 'minutes')])
        elif s['id'] in r['excluded']:
            why = 'left out by you'
        elif s['governance'] and not r['includeFlagged']:
            why = 'needs a governance review before it can be piloted, and this round leaves those out'
        else:
            if ideas is None:
                ideas = idea_index(project)
            why = not_worth(charter_for(s, ideas.get(s['id']), project), project['settings'])
        if cache is not None:
            cache[s['id']] = why
        if why:
            res['left'].append({'id': s['id'], 'title': s['title'], 'why': why, 'eligible': False})
            continue
        item = {'id': s['id'], 'title': s['title'], 'obj': obj_of(s), 'weeks': s['effort'], 'spend': s['spend'], 'rank': s['rank']}
        if s['id'] in r['pinned']:
            forced.append(item)
        else:
            elig.append(item)
    elig.sort(key=lambda a: (-a['obj'], a['weeks'], a['rank']))
    if len(elig) > SEARCH_MAX:
        for it in elig[SEARCH_MAX:]:
            res['left'].append({'id': it['id'], 'title': it['title'], 'why': 'outside the %d best-scoring ideas the search looks at' % SEARCH_MAX, 'eligible': False})
        res['messages'].append('Only the %d best-scoring eligible ideas were searched.' % SEARCH_MAX)
        elig = elig[:SEARCH_MAX]
    # Pilots already agreed for this round (starting on or after its start; any agreed pilot when the round has no start)
    # use up its people-weeks, budget and places before anything else is chosen.
    cap_left, bud_left, slots = r['capacity'], r['budget'], r['maxPilots']
    fixed = []
    r_start = from_iso(r['start'])
    for pl in project['pilots']:
        ps = from_iso(pl['start'])
        if (pl['status'] != 'agreed') if r_start is None else (ps is None or ps < r_start):
            continue
        res['committed'].append({'id': pl['ideaId'], 'title': pl['title'], 'weeks': pl['effort'], 'spend': pl['spend'], 'status': pl['status']})
        res['committedWeeks'] += pl['effort']
        res['committedSpend'] += pl['spend']
        cap_left -= pl['effort']
        bud_left -= pl['spend']
        slots -= 1
    if cap_left < 0 or bud_left < 0 or slots < 0:
        res['messages'].append('The pilots already agreed for this round use ' + plural(res['committedWeeks'], 'people-week') + ', ' + gbp(res['committedSpend']) + ' and ' +
                               plural(len(res['committed']), 'place') + ', more than the round allows, so nothing more can be added.')
        cap_left, bud_left, slots = max(0, cap_left), max(0, bud_left), max(0, slots)
    after = 'the pilots already agreed' if res['committed'] else ''
    # Pinned ideas go in next, in rank order, while they fit.
    forced.sort(key=lambda a: a['rank'])
    for f in forced:
        if slots > 0 and f['weeks'] <= cap_left and f['spend'] <= bud_left:
            fixed.append(f)
            cap_left -= f['weeks']
            bud_left -= f['spend']
            slots -= 1
        else:
            res['left'].append({'id': f['id'], 'title': f['title'], 'why': 'pinned by you, but it does not fit alongside ' + (after + ' and ' if after else '') +
                                'the earlier pinned ideas', 'eligible': False})
    if fixed:
        after = after + ' and the pinned ideas' if after else 'the pinned ideas'
    fixed_obj = sum(f['obj'] for f in fixed)
    best = search_best(elig, cap_left, bud_left, slots)
    res['nodes'] = best['nodes']
    res['proven'] = best['proven']
    res['searched'] = len(elig)
    in_plan = set()
    for f in fixed:
        res['chosen'].append(f)
        in_plan.add(f['id'])
    for i in best['pick']:
        res['chosen'].append(elig[i])
        in_plan.add(elig[i]['id'])
    res['chosen'].sort(key=lambda a: a['rank'])
    for c in res['chosen']:
        res['weeks'] += c['weeks']
        res['spend'] += c['spend']
        res['obj'] += c['obj']
    if not best['proven']:
        res['messages'].append('The search stopped after ' + fmt_int(SEARCH_LIMIT) + ' steps, so this is the best plan found, not one proven best.')

    def obj_text(v):
        return gbp(v) + ' a year' if r['objective'] == 'value' else fmt_int(v) + ' points'
    fixed_ids = set(f['id'] for f in fixed)
    for it in elig:
        if it['id'] in in_plan:
            continue
        if not explain:
            res['left'].append({'id': it['id'], 'title': it['title'], 'why': '', 'eligible': True})
            continue
        if it['weeks'] > r['capacity']:
            w = 'needs %d people-weeks, more than the whole round (%d)' % (it['weeks'], r['capacity'])
        elif it['spend'] > r['budget']:
            w = 'needs ' + gbp(it['spend']) + ', more than the whole budget (' + gbp(r['budget']) + ')'
        elif slots <= 0:
            w = 'no pilot places left after ' + after if after else 'the round has no pilot places'
        elif it['weeks'] > cap_left or it['spend'] > bud_left:
            w = 'does not fit next to ' + after
        else:
            rest = [x for x in elig if x is not it]
            alt = search_best(rest, cap_left - it['weeks'], bud_left - it['spend'], slots - 1)
            alt_obj = alt['obj'] + it['obj'] + fixed_obj
            alt_ids = set(rest[j]['id'] for j in alt['pick'])
            dropped = [c['title'] for c in res['chosen'] if c['id'] not in alt_ids and c['id'] not in fixed_ids]
            if alt_obj == res['obj']:
                w = 'a tie: an equally good plan swaps it in for ' + (list_text(dropped) if dropped else 'nothing') + '; the higher-ranked plan was kept'
            else:
                w = 'fitting it in means dropping ' + (list_text(dropped) if dropped else 'nothing') + ', and the plan would total ' + obj_text(alt_obj) + \
                    ' instead of ' + obj_text(res['obj'])
        res['left'].append({'id': it['id'], 'title': it['title'], 'why': w, 'eligible': True})
    order = {s['id']: s['rank'] for s in scored}
    res['left'].sort(key=lambda a: order[a['id']])
    return res


# ------------------------------------------------------------------ charters

POWER = [[80, 902], [90, 1237], [95, 1570]]


def power_k(level):
    for lv, k in POWER:
        if lv == level:
            return k
    return 1237


def charter_for(s, idea, project):
    st, r = project['settings'], project['round']
    start = from_iso(set_val(idea, 'start', r['start']))
    weeks = max(1, set_val(idea, 'weeks', st['pilotWeeks']))
    dr = s['drivers']
    c = {
        'ideaId': idea['id'], 'title': idea['title'], 'dept': idea['dept'], 'process': idea['process'],
        'owner': idea['owner'] or (idea['raisedBy'][0] if idea['raisedBy'] else '') or 'To be agreed',
        'status': 'draft', 'agreedOn': '', 'start': '' if start is None else iso(start), 'weeks': weeks, 'baselineWeeks': st['baselineWeeks'], 'extensions': 0,
        'extendWeeks': st['extendWeeks'], 'review': '' if start is None else iso(start + 7 * weeks + 7),
        'volume': dr['volume'][1] if dr['volume'] else 0, 'minutes': dr['minutes'][1] if dr['minutes'] else 0, 'hourly': dr['hourly'],
        'errRate': dr['errRate'][1] if dr['errRate'] else 0, 'errCost': dr['errCost'][1] if dr['errCost'] else 0,
        'users': s['users'], 'pilotUsers': 0, 'target': dr['share'][1], 'minimum': 0, 'adoptionMin': set_val(idea, 'adoptionMin', st['adoptionMin']),
        'errorGuard': st['errorGuard'], 'level': st['level'], 'cv': st['cv'], 'measure': set_val(idea, 'measure', 'sales' if s['mainDriver'] == 'revenue' else 'time'),
        'salesTarget': 0, 'salesMinimum': 0, 'margin': st['margin'], 'samples': 0, 'effort': s['effort'], 'spend': s['spend'], 'pilotCost': 0, 'scaleCost': 0,
        'runCost': s['runCost'], 'annual': list(s['annual']), 'monthly': s['monthly']['total'][1], 'payback': None, 'flags': [f['text'] for f in s['flags']],
        'reason': s['reason'], 'warnings': [], 'evidence': {'timelog': None, 'errorlog': None, 'usage': None, 'saleslog': None},
    }
    c['pilotUsers'] = max(1, set_val(idea, 'pilotUsers', s['users'] if s['users'] <= 4 else ceil_div(s['users'], 3)))
    c['pilotCost'] = s['effort'] * st['weekCost'] + s['spend']
    c['scaleCost'] = set_val(idea, 'scaleCost', s['spend'] + st['weekCost'])
    need = c['runCost'] + ceil_div(c['scaleCost'], max(1, st['paybackLimit'])) - s['monthly']['errors'][1] - s['monthly']['revenue'][1]
    denom = c['volume'] * c['minutes'] * c['hourly']
    if need <= 0:
        m = 5
        c['warnings'].append('The estimated mistakes avoided and extra sales pay for it on their own, so the time-saving floor is set at 5%.')
    elif denom <= 0:
        m = 100
        c['warnings'].append('With no task time to save, a time-saving pilot cannot pay back; judge it on mistakes or sales instead.')
    else:
        m = clamp(ceil_div(need * 60000, denom), 5, 100)
    c['minimum'] = set_val(idea, 'minimum', m)
    c['target'] = set_val(idea, 'target', c['target'])
    if c['measure'] == 'sales':
        units = max(1, c['users']) * 30
        c['salesTarget'] = round_div(dr['revenue'][1], units) if dr['revenue'] else 0
        need_sales = c['runCost'] + ceil_div(c['scaleCost'], max(1, st['paybackLimit'])) - s['monthly']['time'][1] - s['monthly']['errors'][1]
        if need_sales <= 0:
            c['salesMinimum'] = 0
        else:
            c['salesMinimum'] = ceil_div(need_sales * 100, c['margin'] * units) if c['margin'] > 0 else 1000000000
        c['salesMinimum'] = set_val(idea, 'salesMinimum', c['salesMinimum'])
        c['warnings'] = [w for w in c['warnings'] if not _RX_TIME_WARN.search(w)]
        if c['salesMinimum'] > c['salesTarget']:
            c['warnings'].append('The likely extra sales (' + gbp_pence(c['salesTarget']) + ' a site a day) are below the ' + gbp_pence(c['salesMinimum']) +
                                 ' needed to pay back scaling up: think again before starting.')
        c['samples'] = 14 * c['pilotUsers']
    else:
        if c['minimum'] >= 100:
            c['warnings'].append('Even saving all the time would not pay back within %d months.' % st['paybackLimit'])
        elif c['target'] < c['minimum']:
            c['warnings'].append('The likely saving (%d%%) is below the minimum worthwhile result (%d%%): think again before starting.' % (c['target'], c['minimum']))
        gap = max(5, c['target'] - c['minimum'])
        c['samples'] = max(20, ceil_div(power_k(c['level']) * c['cv'] * c['cv'], 100 * gap * gap))
    net = c['monthly'] - c['runCost']
    c['payback'] = ceil_div(10 * (c['pilotCost'] + c['scaleCost']), net) if net > 0 else None
    if net <= 0:
        c['warnings'].append('At the likely estimate the running cost is more than the value, so it never pays back.')
    if start is None:
        c['warnings'].append('No start date yet: set one for the round or for this pilot.')
    return c


def charter_dates(c):
    start = from_iso(c['start'])
    if start is None:
        return None
    end = start + 7 * c['weeks'] - 1 + 7 * c['extendWeeks'] * c['extensions']
    return {'baselineStart': start - 7 * c['baselineWeeks'], 'baselineEnd': start - 1, 'start': start, 'end': end, 'review': from_iso(c['review'])}


def md_cell(s):
    return str(s).replace('|', '\\|')


def charter_markdown(c, org=''):
    o = []
    d = charter_dates(c)
    o.append('# Pilot charter: ' + c['title'])
    o.append('')
    if c['status'] == 'draft':
        state = 'Draft, not yet agreed'
    else:
        ad = from_iso(c['agreedOn'])
        state = 'Agreed on ' + (c['agreedOn'] if ad is None else date_short(ad)) + ('; scaled' if c['status'] == 'scaled' else '; stopped' if c['status'] == 'stopped' else '')
    o.append(('**' + org + '** \u00b7 ' if org else '') + (c['dept'] or 'No team given') + ' \u00b7 Idea ' + c['ideaId'] + ' \u00b7 ' + state)
    o.append('')
    o.append('| | |')
    o.append('|---|---|')
    o.append('| Owner | ' + md_cell(c['owner']) + ' |')
    if d:
        o.append('| Baseline | ' + date_text(d['baselineStart']) + ' to ' + date_text(d['baselineEnd']) + ' |')
        o.append('| Pilot runs | ' + date_text(d['start']) + ' to ' + date_text(d['end']) + ' (' + plural(c['weeks'] + c['extendWeeks'] * c['extensions'], 'week') +
                 (', extended ' + plural(c['extensions'], 'time') if c['extensions'] else '') + ') |')
        o.append('| Review date | ' + ('to be set' if d['review'] is None else date_text(d['review'])) + ' |')
    else:
        o.append('| Pilot runs | ' + plural(c['weeks'], 'week') + ', start date to be set |')
    o.append('| Pilot users | %d of %d at full scale |' % (c['pilotUsers'], c['users']))
    o.append('')
    o.append('## The task today')
    o.append('')
    o.append(c['process'] or c['title'])
    o.append('')
    o.append('## Baseline to measure before starting')
    o.append('')
    if c['measure'] == 'sales':
        o.extend(sales_criteria(c))
    else:
        _time_criteria(c, o)
    o.append('')
    o.append('## Cost, value and payback')
    _charter_tail(c, o)
    return '\n'.join(o) + '\n'


def _time_criteria(c, o):
    o.append('- **What:** minutes per task from start to finish, mistakes found per 100 tasks, and weekly active users of the tool once it starts.')
    o.append('- **How:** time each task with the time-log template (date, person, minutes, mistake yes or no) for the ' + plural(c['baselineWeeks'], 'week') +
             ' before the start, spread across people, sites and days of the week. Keep logging the same way during the pilot.')
    o.append('- **How many:** at least %d timed tasks before and %d during the pilot: enough to show the saving clears the %d%% minimum at the %d%% level if it is really near the %d%% target and task times vary by about %d%%.'
             % (c['samples'], c['samples'], c['minimum'], c['level'], c['target'], c['cv']))
    o.append('- **Estimate to check:** about ' + minutes_text(c['minutes']) + ' a task, ' + fmt_int(c['volume']) + ' tasks a month, ' + per_hundred(c['errRate']) + ' mistakes per 100.')
    o.append('')
    o.append('## Success criteria, agreed before the start')
    o.append('')
    o.append('- **Target:** %d%% less time per task.' % c['target'])
    o.append('- **Minimum worthwhile result:** %d%% less time per task. Below this, scaling up does not pay back its cost and running costs within the payback limit.' % c['minimum'])
    o.append('- **Adoption:** at least %d%% of the %d pilot users active in the last two weeks.' % (c['adoptionMin'], c['pilotUsers']))
    o.append('- **Guardrail:** mistakes may not rise by more than ' + per_hundred(c['errorGuard']) + ' per 100 tasks.')
    o.append('')
    o.append('## Stop, extend or scale')
    o.append('')
    o.append('- **Scale** if the whole %d%% interval for the time saving is at or above %d%%, adoption reaches %d%% and mistakes have not risen by more than the guardrail.'
             % (c['level'], c['minimum'], c['adoptionMin']))
    o.append('- **Stop** if the whole interval is below %d%%, or mistakes are clearly up (the whole interval for the change above the guardrail).' % c['minimum'])
    o.append('- **Extend** by ' + plural(c['extendWeeks'], 'week') + ' otherwise, once only. At the next review, scale if the central estimate clears %d%% with the interval above zero, adoption is met and mistakes are within the guardrail; otherwise stop.' % c['minimum'])
    o.append('- Timings more than four times, or under a quarter of, the median of their period are left out and listed.')


def _charter_tail(c, o):
    o.append('')
    o.append('| | |')
    o.append('|---|---|')
    o.append('| Pilot cost | ' + gbp(c['pilotCost']) + ' (' + plural(c['effort'], 'people-week') + ' plus ' + gbp(c['spend']) + ' spend) |')
    o.append('| Cost to scale | ' + gbp(c['scaleCost']) + ' |')
    o.append('| Running cost at scale | ' + gbp(c['runCost']) + ' a month |')
    o.append('| Likely value at scale | ' + gbp(c['annual'][1]) + ' a year (' + gbp(c['annual'][0]) + ' to ' + gbp(c['annual'][2]) + ') |')
    o.append('| Payback at scale | ' + ('does not pay back at the likely estimate' if c['payback'] is None else months_text(c['payback']) + ', counting the pilot and scale-up') + ' |')
    o.append('')
    o.append('## Governance')
    o.append('')
    if c['flags']:
        o.append('Needs a governance review before the start: ' + list_text(c['flags']) + '. This is a prompt to check, not legal advice.')
    else:
        o.append('No governance flags were raised in the answers.')
    if c['warnings']:
        o.append('')
        o.append('## Check before agreeing')
        o.append('')
        for w in c['warnings']:
            o.append('- ' + w)
    o.append('')
    o.append('_Estimates, not promises._')


def sales_criteria(c):
    o = []
    pc = gbp_pence
    o.append('- **What:** sales of the lines it affects (or add-on sales) for each pilot site each trading day, and weekly active users of the tool once it starts.')
    o.append("- **How:** record each day's sales for the " + plural(c['baselineWeeks'], 'week') + ' before the start and during the pilot with the sales-log template. If you can, log the same days for a few sites that are not in the pilot, so a busy or quiet season is not mistaken for the tool.')
    o.append('- **How many:** at least %d site-days before and %d during (14 trading days in each of the %d pilot sites).' % (c['samples'], c['samples'], c['pilotUsers']))
    o.append('- **Estimate to check:** about ' + pc(c['salesTarget']) + ' of extra sales a site a day (' + gbp(c['salesTarget'] * c['users'] * 30) + ' a month across %d sites).' % c['users'])
    o.append('')
    o.append('## Success criteria, agreed before the start')
    o.append('')
    o.append('- **Target:** ' + pc(c['salesTarget']) + ' more sales a site a day.')
    o.append('- **Minimum worthwhile result:** ' + pc(c['salesMinimum']) + ' more a site a day. Below this, at a %d%% margin, scaling up does not pay back its cost and running costs within the payback limit.' % c['margin'])
    o.append('- **Adoption:** at least %d%% of the %d pilot users active in the last two weeks.' % (c['adoptionMin'], c['pilotUsers']))
    o.append('')
    o.append('## Stop, extend or scale')
    o.append('')
    o.append('- **Scale** if the whole %d%% interval for the extra sales a site a day is at or above ' % c['level'] + pc(c['salesMinimum']) + ' and adoption reaches %d%%.' % c['adoptionMin'])
    o.append('- **Stop** if the whole interval is below ' + pc(c['salesMinimum']) + '.')
    o.append('- **Extend** by ' + plural(c['extendWeeks'], 'week') + ' otherwise, once only. At the next review, scale if the central estimate clears ' + pc(c['salesMinimum']) +
             ' with the interval above zero and adoption is met; otherwise stop.')
    o.append('- With sites outside the pilot in the log, the extra sales are the change in the pilot sites less the change in the others over the same weeks. Days with no sales (closed) are left out.')
    return o


def charters_markdown(lst, org=''):
    return '\n---\n\n'.join(charter_markdown(c, org) for c in lst)


def ics_escape(s):
    return str(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def utf8_len(ch):
    c = ord(ch)
    return 1 if c < 0x80 else 2 if c < 0x800 else 3 if c < 0x10000 else 4


def ics_fold(line):
    out = []
    cur = ''
    ln = 0
    for ch in line:
        b = utf8_len(ch)
        if ln + b > 75:
            out.append(cur)
            cur = ' '
            ln = 1
        cur += ch
        ln += b
    out.append(cur)
    return '\r\n'.join(out)


def ics_file(charters, stamp_day):
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Proof of value//Pilot reviews//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    stamp = iso(stamp_day).replace('-', '') + 'T000000Z'
    for c in charters:
        d = charter_dates(c)
        if not d or c['status'] in ('scaled', 'stopped'):
            continue
        sales = c['measure'] == 'sales'
        bar = gbp_pence(c['salesMinimum']) + ' a site a day' if sales else '%d%%' % c['minimum']
        evs = [['baseline', d['baselineStart'], 'Baseline starts: ' + c['title'],
                'Start logging daily sales in the pilot sites (and a few others) with the sales-log template.' if sales else
                'Start timing %d tasks with the time-log template before the pilot begins.' % c['samples']],
               ['start', d['start'], 'Pilot starts: ' + c['title'], 'Owner: ' + c['owner'] + '. ' +
                ('Target ' + gbp_pence(c['salesTarget']) + ' more sales a site a day' if sales else 'Target %d%% less time' % c['target']) + '; minimum worthwhile ' + bar + '.']]
        if d['review'] is not None:
            evs.append(['review', d['review'], 'Review: ' + c['title'] + ' (scale, extend or stop)',
                        'Judge the pilot against the rule agreed up front: scale if the whole %d%% interval is at or above ' % c['level'] + bar +
                        ', stop if it is all below, otherwise extend once.'])
        for kind, day, summary, desc in evs:
            if day < stamp_day:
                # A review that is overdue goes in on the day the file is made; anything else already past is left out.
                if kind != 'review' or c['status'] != 'agreed':
                    continue
                kind, day, summary = 'review', stamp_day, 'Overdue review: ' + c['title'] + ' (due ' + date_short(day) + ')'
            lines.append('BEGIN:VEVENT')
            lines.append('UID:' + c['ideaId'] + '-' + kind + '-' + iso(day) + '@proof-of-value')
            lines.append('DTSTAMP:' + stamp)
            lines.append('DTSTART;VALUE=DATE:' + iso(day).replace('-', ''))
            lines.append('DTEND;VALUE=DATE:' + iso(day + 1).replace('-', ''))
            lines.append('SUMMARY:' + ics_escape(summary))
            lines.append('DESCRIPTION:' + ics_escape(desc))
            lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return ''.join(ics_fold(x) + '\r\n' for x in lines)


# ------------------------------------------------------------------ evidence: time logs, mistakes and usage

TL_RULES = [
    ['duration', ['time taken', 'duration', 'minutes', 'mins', 'seconds', 'secs', 'elapsed', 'how long', 'length', 'time spent', 'spent', 'hours', 'hrs',
                  'h:mm', 'mm:ss', 'time on task', 'task time'], []],
    ['date', ['date', 'day', 'when', 'logged'], ['update']],
    ['start', ['started', 'start time', 'start', 'from', 'began', 'clock in'], []],
    ['end', ['finished', 'end time', 'finish', 'end', 'stopped', 'until', 'clock out'], []],
    ['phase', ['phase', 'period', 'stage', 'baseline or pilot', 'before or after', 'condition', 'with ai', 'group', 'trial', 'ai used', 'used ai', 'using ai',
               'used the ai'], []],
    ['errors', ['mistake', 'error', 'correction', 'wrong', 'redo', 'rework', 'needed fixing', 'needed correcting'], []],
    ['person', ['staff', 'user', 'person', 'who', 'name', 'initials', 'logged by', 'colleague'], []],
    ['site', ['shop', 'site', 'branch', 'location', 'store'], []],
]


def map_log(headers, rules):
    used = set()
    out = {}
    for rule in rules:
        best_c, best = -1, 0
        for c in range(len(headers)):
            if c in used:
                continue
            s = header_score(headers[c], rule)
            if s > best:
                best, best_c = s, c
        if best_c >= 0:
            out[rule[0]] = best_c
            used.add(best_c)
    return out


def duration_unit(header):
    h = lower_ascii(header)
    if 'h:mm:ss' in h or 'hh:mm:ss' in h:
        return 'hms'
    if 'h:mm' in h or 'hh:mm' in h:
        return 'hm'
    if 'mm:ss' in h or 'm:ss' in h:
        return 'ms'
    if 'second' in h or 'secs' in h:
        return 'sec'
    if 'hour' in h or 'hrs' in h:
        return 'hour'
    return 'min'


_RX_D3 = re.compile(r'([0-9]+):([0-9]{1,2}):([0-9]{1,2})\Z')
_RX_D2 = re.compile(r'([0-9]+):([0-9]{1,2})\Z')
_RX_DU = re.compile(r'(?:([0-9]+(?:\.[0-9]+)?) ?(?:h|hr|hrs|hour|hours))? ?(?:([0-9]+(?:\.[0-9]+)?) ?(?:m|min|mins|minute|minutes))? ?(?:([0-9]+(?:\.[0-9]+)?) ?(?:s|sec|secs|second|seconds))?\Z')
_RX_DN = re.compile(r'([0-9]+(?:\.[0-9]+)?)\Z')


def read_duration(raw, unit):
    s = lower_ascii(squash(raw))
    if not s:
        return None
    m = _RX_D3.match(s)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    m = _RX_D2.match(s)
    if m:
        if unit in ('hm', 'hour'):
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60
        return int(m.group(1)) * 60 + int(m.group(2))
    m = _RX_DU.match(s)
    if m and (m.group(1) or m.group(2) or m.group(3)):
        return rnd((float(m.group(1)) * 3600 if m.group(1) else 0) + (float(m.group(2)) * 60 if m.group(2) else 0) + (float(m.group(3)) if m.group(3) else 0))
    m = _RX_DN.match(s.replace(',', '.'))
    if m:
        v = float(m.group(1))
        if unit == 'sec':
            return rnd(v)
        if unit == 'hour':
            return rnd(v * 3600)
        return rnd(v * 60)
    return None


def is_ai_column(header):
    """A column such as "With AI?" or "AI used" answered yes or no: yes means during the pilot."""
    w = words(header)
    return 'ai' in w and any(x in w for x in ('with', 'using', 'used', 'use', 'assisted'))


def phase_of(raw, ai=False):
    s = lower_ascii(squash(raw))
    if not s:
        return ''
    if ai:
        t = s
        while t and t[-1] in '.!?':
            t = t[:-1]
        if t in ('y', 'true', '1') or starts_with(t, 'yes'):
            return 'after'
        if t in ('n', 'no', 'false', '0') or starts_with(t, 'no '):
            return 'before'
    for b in ['before', 'baseline', 'pre', 'without', 'old', 'manual', 'control', 'current', 'no ai', 'by hand', 'usual', 'normal', 'existing', 'as is', 'as-is']:
        if starts_with(s, b):
            return 'before'
    for a in ['after', 'pilot', 'during', 'in pilot', 'with', 'post', 'trial', 'new', 'ai', 'test', 'live', 'assisted']:
        if starts_with(s, a):
            return 'after'
    return '?'


_RX_COUNT = re.compile(r'[0-9]{1,4}\Z')


def count_of(raw):
    s = lower_ascii(squash(raw))
    if not s:
        return {'v': 0, 'blank': True}
    if s == 'y' or starts_with(s, 'yes') or s == 'true' or s == 'x':
        return {'v': 1}
    if s == 'n' or starts_with(s, 'no') or s == 'false' or s == 'none' or s == '-':
        return {'v': 0}
    if _RX_COUNT.match(s):
        return {'v': int(s)}
    return {'v': None}


def median2(sorted_list):
    n = len(sorted_list)
    if not n:
        return 0
    return 2 * sorted_list[n // 2] if n % 2 else sorted_list[n // 2 - 1] + sorted_list[n // 2]


def read_time_log(text, charter, file_name=None):
    t = read_table(text)
    res = {'name': file_name or 'time log', 'error': t['error'], 'rows': len(t['rows']), 'before': [], 'after': [], 'errBefore': None, 'errAfter': None,
           'messages': [], 'excluded': [], 'hasErrors': False, 'columns': {}, 'people': {'before': [], 'after': []}}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append(unclosed_text(t['unclosed']))
    cols = map_log(t['headers'], TL_RULES)
    res['columns'] = {k: t['headers'][v] for k, v in cols.items()}
    if 'duration' not in cols and ('start' not in cols or 'end' not in cols):
        res['error'] = 'Could not find a duration column (or start and finish times). Name one "Minutes" or "Duration".'
        return res
    if 'phase' not in cols and 'date' not in cols:
        res['error'] = 'Could not tell before from during the pilot: add a "Phase" column (before or pilot) or a "Date" column.'
        return res
    start_day = from_iso(charter['start'])
    unit = duration_unit(t['headers'][cols['duration']]) if 'duration' in cols else 'min'
    d_order = date_order(t['rows'], cols.get('date'))
    ai_phase = 'phase' in cols and is_ai_column(t['headers'][cols['phase']])
    if d_order == 'mdy':
        res['messages'].append(MDY_NOTE)
    if 'phase' not in cols and start_day is None:
        res['error'] = 'This log has no phase column and the pilot has no start date, so before and after cannot be told apart.'
        return res
    res['hasErrors'] = 'errors' in cols
    eb, ea = {'tasks': 0, 'errors': 0}, {'tasks': 0, 'errors': 0}
    blank_err = 0
    rows = []
    for rec in t['rows']:
        cl = rec['cells']

        def cell(k):
            if k not in cols:
                return ''
            return cl[cols[k]] if cols[k] < len(cl) else ''
        secs = None
        why = ''
        if 'duration' in cols and squash(cell('duration')):
            secs = read_duration(cell('duration'), unit)
            if secs is None:
                why = 'the time "' + squash(cell('duration')) + '" is not a duration'
        elif 'start' in cols and 'end' in cols:
            a = parse_clock(cell('start'))
            b = parse_clock(cell('end'))
            if a is None or b is None:
                why = 'the start or finish time could not be read'
            else:
                secs = b - a if b >= a else b + 86400 - a
        else:
            why = 'there is no time in it'
        if secs is not None and secs <= 0:
            why = 'the time is zero'
            secs = None
        if secs is not None and secs > 86400:
            why = 'the time is longer than a day'
            secs = None
        ph = phase_of(cell('phase'), ai_phase) if 'phase' in cols else ''
        if ph == '?':
            if not why:
                why = 'the phase "' + squash(cell('phase')) + '" is neither before nor during the pilot'
            ph = ''
        if not ph and not why:
            w = parse_when(cell('date'), d_order)
            if not w:
                why = 'there is no phase' if 'date' not in cols else 'the date "' + squash(cell('date')) + '" could not be read'
            elif start_day is None:
                why = 'the pilot has no start date to compare the date with'
            else:
                ph = 'before' if w['day'] < start_day else 'after'
        if why:
            res['messages'].append('Row %d: %s, so it was left out.' % (rec['rec'], why))
            continue
        if 'date' in cols and squash(cell('date')) and not parse_when(cell('date'), d_order):
            res['messages'].append('Row %d: the date "%s" could not be read; the phase column said %s the pilot, so the row still counts.' %
                                   (rec['rec'], squash(cell('date')), 'before' if ph == 'before' else 'during'))
        ec = {'v': 0, 'blank': True}
        if res['hasErrors']:
            ec = count_of(cell('errors'))
            if ec['v'] is None:
                res['messages'].append('Row %d: the mistakes entry "%s" could not be read, so it counts as none.' % (rec['rec'], squash(cell('errors'))))
                ec = {'v': 0}
            if ec.get('blank'):
                blank_err += 1
        rows.append({'rec': rec['rec'], 'secs': secs, 'phase': ph, 'errors': ec['v'], 'person': squash(cell('person'))})
    if blank_err:
        res['messages'].append(plural(blank_err, 'row') + ' had no mistakes entry; ' + ('it counts' if blank_err == 1 else 'they count') + ' as no mistake.')
    med = {}
    for ph in ['before', 'after']:
        med[ph] = median2(sorted(x['secs'] for x in rows if x['phase'] == ph))
    for row in rows:
        m2 = med[row['phase']]
        if row['secs'] > 2 * m2:
            res['excluded'].append({'row': row['rec'], 'secs': row['secs'], 'phase': row['phase'], 'why': 'over four times the median'})
            continue
        if 8 * row['secs'] < m2:
            res['excluded'].append({'row': row['rec'], 'secs': row['secs'], 'phase': row['phase'], 'why': 'under a quarter of the median'})
            continue
        target = res['before'] if row['phase'] == 'before' else res['after']
        et = eb if row['phase'] == 'before' else ea
        pp = res['people'][row['phase']]
        target.append(row['secs'])
        et['tasks'] += 1
        et['errors'] += row['errors']
        if row['person'] and row['person'] not in pp:
            pp.append(row['person'])
    for ex in res['excluded']:
        res['messages'].append('Row %d: %s is %s of its period, so it was left out as an outlier.' % (ex['row'], seconds_text(ex['secs']), ex['why']))
    if res['hasErrors']:
        res['errBefore'] = eb
        res['errAfter'] = ea
    return res


EL_RULES = [
    ['checked', ['checked', 'tasks', 'orders', 'labels', 'items', 'count', 'total', 'done', 'processed', 'volume'], ['error', 'mistake']],
    ['errors', ['mistake', 'error', 'correction', 'wrong', 'redo', 'rework', 'complaint'], []],
    ['phase', ['phase', 'period', 'stage', 'baseline or pilot', 'before or after', 'with ai'], []],
    ['date', ['date', 'week', 'day', 'month', 'when'], []],
]
_RX_INT7 = re.compile(r'[0-9]{1,7}\Z')
_RX_INT6 = re.compile(r'[0-9]{1,6}\Z')


def read_error_log(text, charter, file_name=None):
    t = read_table(text)
    res = {'name': file_name or 'mistakes log', 'error': t['error'], 'rows': len(t['rows']), 'before': None, 'after': None, 'messages': []}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append(unclosed_text(t['unclosed']))
    cols = map_log(t['headers'], EL_RULES)
    ai_phase = 'phase' in cols and is_ai_column(t['headers'][cols['phase']])
    d_order = date_order(t['rows'], cols.get('date'))
    if d_order == 'mdy':
        res['messages'].append(MDY_NOTE)
    if 'checked' not in cols or 'errors' not in cols:
        res['error'] = 'A mistakes log needs a count of tasks checked and a count of mistakes.'
        return res
    start_day = from_iso(charter['start'])
    b, a = {'tasks': 0, 'errors': 0}, {'tasks': 0, 'errors': 0}
    for rec in t['rows']:
        cl = rec['cells']

        def get(k):
            if k not in cols:
                return ''
            return cl[cols[k]] if cols[k] < len(cl) else ''
        n = int(squash(get('checked'))) if _RX_INT7.match(squash(get('checked'))) else None
        e = int(squash(get('errors'))) if _RX_INT7.match(squash(get('errors'))) else None
        if n is None or e is None or e > n:
            res['messages'].append('Row %d: the counts could not be read (or there are more mistakes than tasks), so it was left out.' % rec['rec'])
            continue
        ph = phase_of(get('phase'), ai_phase) if 'phase' in cols else ''
        if not ph or ph == '?':
            w = parse_when(get('date'), d_order)
            if w and start_day is not None:
                ph = 'before' if w['day'] < start_day else 'after'
            else:
                res['messages'].append('Row %d: could not tell whether it is before or during the pilot, so it was left out.' % rec['rec'])
                continue
        x = b if ph == 'before' else a
        x['tasks'] += n
        x['errors'] += e
    res['before'] = b
    res['after'] = a
    return res


US_RULES = [
    ['date', ['timestamp', 'date', 'time', 'last active', 'day', 'when', 'week'], []],
    ['user', ['user', 'email', 'name', 'person', 'member', 'staff', 'who', 'account'], []],
    ['count', ['events', 'actions', 'sessions', 'count', 'uses', 'prompts', 'messages', 'queries', 'requests', 'activity'], []],
]


def read_usage(text, charter, file_name=None):
    t = read_table(text)
    res = {'name': file_name or 'usage export', 'error': t['error'], 'rows': len(t['rows']), 'users': 0, 'active': 0, 'adoption': None, 'weeks': [],
           'windowEnd': '', 'messages': [], 'uses': 0}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append(unclosed_text(t['unclosed']))
    cols = map_log(t['headers'], US_RULES)
    d_order = date_order(t['rows'], cols.get('date'))
    if d_order == 'mdy':
        res['messages'].append(MDY_NOTE)
    if 'date' not in cols or 'user' not in cols:
        res['error'] = 'A usage export needs a date column and a user column.'
        return res
    d = charter_dates(charter)
    events = []
    last = None
    users = {}
    for rec in t['rows']:
        cl = rec['cells']

        def get(k):
            if k not in cols:
                return ''
            return cl[cols[k]] if cols[k] < len(cl) else ''
        w = parse_when(get('date'), d_order)
        u = lower_ascii(squash(get('user')))
        if 'count' not in cols:
            cnt = 1
        else:
            cnt = int(squash(get('count'))) if _RX_INT6.match(squash(get('count'))) else None
        if not w or not u or cnt is None:
            res['messages'].append('Row %d: the date, user or count could not be read, so it was left out.' % rec['rec'])
            continue
        if cnt == 0:
            continue
        events.append({'day': w['day'], 'user': u, 'count': cnt})
        if last is None or w['day'] > last:
            last = w['day']
        users[u] = True
    if not events:
        res['error'] = 'No usage rows could be read.'
        return res
    end = last
    if d and d['end'] < end:
        end = d['end']
    res['windowEnd'] = iso(end)
    active = {}
    week_map = {}
    week_keys = []
    for ev in events:
        if end - 14 < ev['day'] <= end:
            active[ev['user']] = True
        if ev['day'] > end:
            continue
        res['uses'] += ev['count']
        wk = ev['day'] - weekday(ev['day'])
        if wk not in week_map:
            week_map[wk] = {'users': {}, 'uses': 0}
            week_keys.append(wk)
        week_map[wk]['users'][ev['user']] = True
        week_map[wk]['uses'] += ev['count']
    week_keys.sort()
    for wk in week_keys:
        res['weeks'].append({'week': iso(wk), 'users': len(week_map[wk]['users']), 'uses': week_map[wk]['uses']})
    res['users'] = len(users)
    res['active'] = len(active)
    res['adoption'] = (100 * res['active']) // max(1, charter['pilotUsers'])
    return res


SL_RULES = [
    ['amount', ['add-on sales', 'sales', 'takings', 'revenue', 'turnover', 'amount', 'value', 'total', '\u00a3', 'gbp'], ['count', 'qty', 'quantity', 'items', 'transactions', 'number of']],
    ['date', ['date', 'trading day', 'day', 'when'], []],
    ['group', ['group', 'pilot site', 'in the pilot', 'pilot?', 'arm', 'condition', 'control', 'trial'], []],
    ['site', ['shop', 'site', 'branch', 'store', 'till', 'location'], []],
]


def group_of(raw):
    s = lower_ascii(squash(raw))
    if not s:
        return ''
    for p in ['pilot', 'yes', 'y', 'trial', 'test', 'with', 'ai', 'treatment']:
        if s == p or starts_with(s, p + ' '):
            return 'pilot'
    for p in ['control', 'no', 'n', 'comparison', 'without', 'not', 'other', 'rest']:
        if s == p or starts_with(s, p + ' '):
            return 'control'
    return '?'


def read_sales_log(text, charter, file_name=None):
    t = read_table(text)
    res = {'name': file_name or 'sales log', 'error': t['error'], 'rows': len(t['rows']), 'pilotBefore': [], 'pilotAfter': [], 'controlBefore': [], 'controlAfter': [],
           'hasControl': False, 'closed': 0, 'messages': [], 'sites': {'pilot': [], 'control': []}}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append(unclosed_text(t['unclosed']))
    cols = map_log(t['headers'], SL_RULES)
    d_order = date_order(t['rows'], cols.get('date'))
    if d_order == 'mdy':
        res['messages'].append(MDY_NOTE)
    if 'amount' not in cols or 'date' not in cols:
        res['error'] = 'A sales log needs a date column and a sales column (in pounds).'
        return res
    start_day = from_iso(charter['start'])
    if start_day is None:
        res['error'] = 'The pilot has no start date, so before and during cannot be told apart.'
        return res
    for rec in t['rows']:
        cl = rec['cells']

        def get(k):
            if k not in cols:
                return ''
            return cl[cols[k]] if cols[k] < len(cl) else ''
        w = parse_when(get('date'), d_order)
        if not w:
            res['messages'].append('Row %d: the date "%s" could not be read, so it was left out.' % (rec['rec'], squash(get('date'))))
            continue
        mv = read_money(get('amount'), False, 1000000000)
        if mv['v'] is not None and mv['v'][1] == 0:
            res['closed'] += 1
            continue
        if mv['v'] is None or mv.get('err') or mv['v'][0] is not None:
            res['messages'].append('Row %d: the sales figure "%s" could not be read, so it was left out.' % (rec['rec'], squash(get('amount'))))
            continue
        amount = mv['v'][1]
        g = 'pilot' if 'group' not in cols else group_of(get('group'))
        if g in ('', '?'):
            res['messages'].append('Row %d: "%s" is neither a pilot site nor a comparison site, so it was left out.' % (rec['rec'], squash(get('group'))))
            continue
        after = w['day'] >= start_day
        if g == 'pilot':
            lst = res['pilotAfter'] if after else res['pilotBefore']
        else:
            lst = res['controlAfter'] if after else res['controlBefore']
        lst.append(amount)
        site = squash(get('site'))
        if site and site not in res['sites'][g]:
            res['sites'][g].append(site)
    if res['closed']:
        res['messages'].append(plural(res['closed'], 'day') + ' with no sales (closed) ' + ('was' if res['closed'] == 1 else 'were') + ' left out.')
    res['hasControl'] = len(res['controlBefore']) >= 2 and len(res['controlAfter']) >= 2
    if not res['hasControl'] and (res['controlBefore'] or res['controlAfter']):
        res['messages'].append('Too few days from comparison sites before and during, so they were not used.')
    return res


def mean_of(xs):
    t = 0
    for x in xs:
        t += x
    return t / len(xs)


def bootstrap_gain(groups, level, seed):
    def stat(ms):
        return ms[0] - ms[1] if len(ms) == 2 else (ms[0] - ms[1]) - (ms[2] - ms[3])
    total = sum(len(g) for g in groups)
    point = stat([mean_of(g) for g in groups])
    big_b = clamp(4000000 // total, 200, 2000)
    rng = Mulberry32(seed)
    stats = []
    for _ in range(big_b):
        ms = []
        for xs in groups:
            n = len(xs)
            t = 0
            for _i in range(n):
                t += xs[(rng() * n) >> 32]
            ms.append(t / n)
        stats.append(stat(ms))
    stats.sort()
    lo = ((100 - level) * big_b) // 200
    hi = big_b - 1 - lo
    return {'point': rnd(point), 'lo': rnd(stats[lo]), 'hi': rnd(stats[hi]), 'B': big_b, 'seed': seed}


def judge_sales(c, v):
    ev = c.get('evidence') or {}
    if not ev.get('saleslog'):
        v['reasons'].append('No sales log yet: add the daily sales from before and during the pilot.')
        return v
    log = read_sales_log(ev['saleslog']['text'], c, ev['saleslog']['name'])
    v['sales'] = log
    if log['error']:
        v['reasons'].append('The sales log could not be used: ' + log['error'])
        return v
    if len(log['pilotBefore']) < 2 or len(log['pilotAfter']) < 2:
        v['reasons'].append('The sales log needs at least two trading days from pilot sites before and two during (it has %d and %d).' % (len(log['pilotBefore']), len(log['pilotAfter'])))
        return v
    groups = [log['pilotAfter'], log['pilotBefore'], log['controlAfter'], log['controlBefore']] if log['hasControl'] else [log['pilotAfter'], log['pilotBefore']]
    v['time'] = {'nBefore': len(log['pilotBefore']), 'nAfter': len(log['pilotAfter']), 'meanBefore': rnd(mean_of(log['pilotBefore'])), 'meanAfter': rnd(mean_of(log['pilotAfter'])),
                 'controlChange': rnd(mean_of(log['controlAfter']) - mean_of(log['controlBefore'])) if log['hasControl'] else None}
    s = bootstrap_gain(groups, c['level'], fnv1a(c['ideaId'] + '|' + c['start'] + '|sales'))
    v['saving'] = s
    if ev.get('usage'):
        us = read_usage(ev['usage']['text'], c, ev['usage']['name'])
        v['usage'] = us
        if us['error']:
            v['cautions'].append('The usage export could not be used: ' + us['error'])
    adoption = v['usage']['adoption'] if v['usage'] and not v['usage']['error'] else None
    adopt_ok = adoption is None or adoption >= c['adoptionMin']
    m = c['salesMinimum']
    if adoption is None:
        v['cautions'].append("Adoption was not measured: add the tool's usage export before scaling.")
    if not log['hasControl']:
        v['cautions'].append("No comparison sites in the log, so a change in the season or the weather counts as the tool's doing.")
    if min(len(log['pilotBefore']), len(log['pilotAfter'])) < c['samples']:
        v['cautions'].append('Fewer site-days than the charter asked for (%d before and %d during, against %d each), so the interval is wider.' % (
            len(log['pilotBefore']), len(log['pilotAfter']), c['samples']))
    span = 'the %d%% interval for extra sales runs from ' % c['level'] + gbp_pence(s['lo']) + ' to ' + gbp_pence(s['hi']) + ' a site a day (central ' + gbp_pence(s['point']) + ')'
    if s['hi'] < m:
        v['verdict'] = 'stop'
        v['reasons'].append('The extra sales are too small to be worth it: ' + span + ', all below the minimum worthwhile ' + gbp_pence(m) + '.')
    elif s['lo'] >= m and adopt_ok:
        v['verdict'] = 'scale'
        v['reasons'].append('The extra sales clear the bar: ' + span + ', all at or above the minimum worthwhile ' + gbp_pence(m) + '.')
        if adoption is not None:
            v['reasons'].append('Adoption is %d%% of the %d pilot users, against %d%% needed.' % (adoption, c['pilotUsers'], c['adoptionMin']))
    elif v['final']:
        ok = s['point'] >= m and s['lo'] > 0 and adopt_ok
        v['verdict'] = 'scale' if ok else 'stop'
        v['reasons'].append('This is the review after the one extension, so the rule decides on what there is: ' + span + '.')
        if ok:
            v['reasons'].append('The central estimate clears ' + gbp_pence(m) + ' and the interval is above zero.')
        elif s['point'] < m:
            v['reasons'].append('The central estimate is below the minimum worthwhile ' + gbp_pence(m) + '.')
        elif not adopt_ok:
            v['reasons'].append('Adoption is %d%%, short of %d%%.' % (adoption, c['adoptionMin']))
        else:
            v['reasons'].append('The interval reaches zero, so extra sales are not shown.')
    else:
        v['verdict'] = 'extend'
        if s['lo'] < m:
            v['reasons'].append('Not settled yet: ' + span + ', which straddles the minimum worthwhile ' + gbp_pence(m) + '.')
            gap = abs(s['point'] - m)
            nn = min(len(log['pilotBefore']), len(log['pilotAfter']))
            if gap > 0:
                v['more'] = max(0, ceil_div(nn * (s['hi'] - s['lo']) * (s['hi'] - s['lo']), 4 * gap * gap) - nn)
                v['reasons'].append('The central estimate is so close to the minimum that more days are unlikely to settle it soon.' if v['more'] > 20 * nn else
                                    'Roughly ' + fmt_int(v['more']) + ' more site-days in each period would narrow the interval enough to decide, if the gain holds.')
            else:
                v['reasons'].append('The central estimate sits exactly on the minimum, so more days may not settle it.')
        else:
            v['reasons'].append('The extra sales clear the bar: ' + span + ', all at or above the minimum worthwhile ' + gbp_pence(m) + '; but:')
        if not adopt_ok:
            v['reasons'].append('Adoption is %d%% of the %d pilot users, short of the %d%% agreed.' % (adoption, c['pilotUsers'], c['adoptionMin']))
        v['reasons'].append('Extend by ' + plural(c['extendWeeks'], 'week') + ', once, and judge again.')
    v['value'] = value_at_scale(c, v, adoption)
    return v


def fnv1a(s):
    h = 0x811c9dc5
    data = s.encode('utf-16-le')
    for i in range(0, len(data), 2):
        h ^= data[i] | (data[i + 1] << 8)
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


class Mulberry32:
    def __init__(self, seed):
        self.a = seed & 0xFFFFFFFF

    def __call__(self):
        self.a = (self.a + 0x6D2B79F5) & 0xFFFFFFFF
        a = self.a
        t = ((a ^ (a >> 15)) * (1 | a)) & 0xFFFFFFFF
        t = ((t + (((t ^ (t >> 7)) * (61 | t)) & 0xFFFFFFFF)) & 0xFFFFFFFF) ^ t
        return (t ^ (t >> 14)) & 0xFFFFFFFF


def bp(x):
    return int(math.floor(x * 10000 + 0.5))


def bootstrap_saving(before, after, level, seed):
    nb, na = len(before), len(after)
    sb, sa = sum(before), sum(after)
    point = 1 - (sa / na) / (sb / nb)
    big_b = clamp(4000000 // (nb + na), 200, 2000)
    rng = Mulberry32(seed)
    stats = []
    for _ in range(big_b):
        xb = 0
        xa = 0
        for _i in range(nb):
            xb += before[(rng() * nb) >> 32]
        for _i in range(na):
            xa += after[(rng() * na) >> 32]
        stats.append(1 - (xa / na) / (xb / nb))
    stats.sort()
    lo = ((100 - level) * big_b) // 200
    hi = big_b - 1 - lo
    return {'point': bp(point), 'lo': bp(stats[lo]), 'hi': bp(stats[hi]), 'B': big_b, 'seed': seed}


Z = [[80, 1.2816], [90, 1.6449], [95, 1.96]]


def z_for(level):
    for lv, z in Z:
        if lv == level:
            return z
    return 1.6449


def error_change(eb, ea, level):
    if not eb or not ea or eb['tasks'] < 1 or ea['tasks'] < 1:
        return None
    pb = eb['errors'] / eb['tasks']
    pa = ea['errors'] / ea['tasks']
    se = math.sqrt(pb * (1 - pb) / eb['tasks'] + pa * (1 - pa) / ea['tasks'])
    z = z_for(level)
    return {'before': rnd(pb * 1000), 'after': rnd(pa * 1000), 'diff': rnd((pa - pb) * 1000), 'lo': rnd((pa - pb - z * se) * 1000),
            'hi': rnd((pa - pb + z * se) * 1000), 'tasksBefore': eb['tasks'], 'tasksAfter': ea['tasks'], 'errorsBefore': eb['errors'], 'errorsAfter': ea['errors']}


def judge_pilot(c):
    v = {'verdict': 'waiting', 'measure': c['measure'], 'reasons': [], 'cautions': [], 'time': None, 'errors': None, 'usage': None, 'log': None, 'errLog': None, 'sales': None,
         'saving': None, 'more': 0, 'value': None, 'final': c['extensions'] >= 1}
    if c['measure'] == 'sales':
        return judge_sales(c, v)
    ev = c.get('evidence') or {}
    if not ev.get('timelog'):
        v['reasons'].append('No time log yet: add the timings from before and during the pilot.')
        return v
    log = read_time_log(ev['timelog']['text'], c, ev['timelog']['name'])
    v['log'] = log
    if log['error']:
        v['reasons'].append('The time log could not be used: ' + log['error'])
        return v
    if len(log['before']) < 2 or len(log['after']) < 2:
        v['reasons'].append('The time log needs at least two usable timings before and two during the pilot (it has %d and %d).' % (len(log['before']), len(log['after'])))
        return v
    sb, sa = sum(log['before']), sum(log['after'])
    sorted_b, sorted_a = sorted(log['before']), sorted(log['after'])
    v['time'] = {'nBefore': len(log['before']), 'nAfter': len(log['after']), 'meanBefore': rnd(sb / len(log['before'])), 'meanAfter': rnd(sa / len(log['after'])),
                 'medianBefore': median2(sorted_b) // 2, 'medianAfter': median2(sorted_a) // 2}
    s = bootstrap_saving(log['before'], log['after'], c['level'], fnv1a(c['ideaId'] + '|' + c['start']))
    v['saving'] = s
    eb, ea = log['errBefore'], log['errAfter']
    if ev.get('errorlog'):
        el = read_error_log(ev['errorlog']['text'], c, ev['errorlog']['name'])
        v['errLog'] = el
        if el['error']:
            v['cautions'].append('The mistakes log could not be used: ' + el['error'])
        else:
            eb, ea = el['before'], el['after']
    v['errors'] = error_change(eb, ea, c['level'])
    if ev.get('usage'):
        us = read_usage(ev['usage']['text'], c, ev['usage']['name'])
        v['usage'] = us
        if us['error']:
            v['cautions'].append('The usage export could not be used: ' + us['error'])
    adoption = v['usage']['adoption'] if v['usage'] and not v['usage']['error'] else None
    m = c['minimum'] * 100
    g = c['errorGuard']
    low_n = min(len(log['before']), len(log['after'])) < c['samples']
    if low_n:
        v['cautions'].append('Fewer timings than the charter asked for (%d before and %d during, against %d each), so the interval is wider.'
                             % (len(log['before']), len(log['after']), c['samples']))
    clearly_worse = v['errors'] is not None and v['errors']['lo'] > g
    not_worse = v['errors'] is None or v['errors']['diff'] <= g
    adopt_ok = adoption is None or adoption >= c['adoptionMin']
    span = 'the %d%% interval runs from %s to %s (central %s)' % (c['level'], pct_bp(s['lo']), pct_bp(s['hi']), pct_bp(s['point']))
    if v['errors'] is None:
        v['cautions'].append('No mistake counts, so the guardrail was not checked.')
    if adoption is None:
        v['cautions'].append("Adoption was not measured: add the tool's usage export before scaling.")
    er = v['errors']
    if clearly_worse:
        v['verdict'] = 'stop'
        v['reasons'].append('Mistakes are clearly up: ' + per_hundred(er['before']) + ' per 100 before against ' + per_hundred(er['after']) +
                            ' during, more than the guardrail of ' + per_hundred(g) + ' per 100 allows.')
    elif s['hi'] < m:
        v['verdict'] = 'stop'
        v['reasons'].append('The time saving is too small to be worth it: ' + span + ', all below the minimum worthwhile %d%%.' % c['minimum'])
    elif s['lo'] >= m and adopt_ok and not_worse:
        v['verdict'] = 'scale'
        v['reasons'].append('The time saving clears the bar: ' + span + ', all at or above the minimum worthwhile %d%%.' % c['minimum'])
        if adoption is not None:
            v['reasons'].append('Adoption is %d%% of the %d pilot users, against %d%% needed.' % (adoption, c['pilotUsers'], c['adoptionMin']))
        if er is not None:
            v['reasons'].append('Mistakes went from ' + per_hundred(er['before']) + ' to ' + per_hundred(er['after']) + ' per 100 tasks, within the guardrail of ' + per_hundred(g) + '.')
    elif v['final']:
        ok = s['point'] >= m and s['lo'] > 0 and adopt_ok and not_worse
        v['verdict'] = 'scale' if ok else 'stop'
        v['reasons'].append('This is the review after the one extension, so the rule decides on what there is: ' + span + '.')
        if ok:
            v['reasons'].append('The central estimate clears %d%% and the interval is above zero.' % c['minimum'])
        elif s['point'] < m:
            v['reasons'].append('The central estimate is below the minimum worthwhile %d%%.' % c['minimum'])
        elif not adopt_ok:
            v['reasons'].append('Adoption is %d%%, short of %d%%.' % (adoption, c['adoptionMin']))
        elif not not_worse:
            v['reasons'].append('Mistakes are up by more than the guardrail.')
        else:
            v['reasons'].append('The interval reaches zero, so a saving is not shown.')
    else:
        v['verdict'] = 'extend'
        if s['lo'] < m:
            v['reasons'].append('Not settled yet: ' + span + ', which straddles the minimum worthwhile %d%%.' % c['minimum'])
            gap = abs(s['point'] - m)
            nn = min(len(log['before']), len(log['after']))
            if gap > 0:
                needed = ceil_div(nn * (s['hi'] - s['lo']) * (s['hi'] - s['lo']), 4 * gap * gap)
                v['more'] = max(0, needed - nn)
                v['reasons'].append('The central estimate is so close to the minimum that more timings are unlikely to settle it soon.' if v['more'] > 20 * nn else
                                    'Roughly ' + fmt_int(v['more']) + ' more timings in each period would narrow the interval enough to decide, if the saving holds.')
            else:
                v['reasons'].append('The central estimate sits exactly on the minimum, so more timings may not settle it.')
        else:
            v['reasons'].append('The time saving clears the bar: ' + span + ', all at or above the minimum worthwhile %d%%; but:' % c['minimum'])
        if not adopt_ok:
            v['reasons'].append('Adoption is %d%% of the %d pilot users, short of the %d%% agreed.' % (adoption, c['pilotUsers'], c['adoptionMin']))
        if not not_worse:
            v['reasons'].append('Mistakes look up: ' + per_hundred(er['before']) + ' per 100 before against ' + per_hundred(er['after']) + ' during, more than the guardrail of ' +
                                per_hundred(g) + ' allows, though not clearly (the change could be anywhere from ' + per_hundred(er['lo']) + ' to ' + per_hundred(er['hi']) + ' per 100).')
        v['reasons'].append('Extend by ' + plural(c['extendWeeks'], 'week') + ', once, and judge again.')
    v['value'] = value_at_scale(c, v, adoption)
    return v


def value_at_scale(c, v, adoption):
    mean_b = v['time']['meanBefore']
    adopt = 100 if adoption is None else min(100, adoption)

    def f(x):
        if c['measure'] == 'sales':
            return rnd(float(x) * c['users'] * 30 * adopt * c['margin'] / 10000)
        return rnd(float(mean_b) * c['volume'] * x * adopt * c['hourly'] / 3600000000)
    err_monthly = 0
    if v['errors'] is not None:
        err_monthly = rnd(float(v['errors']['before'] - v['errors']['after']) * c['volume'] * adopt * c['errCost'] / 100000)
    out = {'adoption': adopt, 'adoptionAssumed': adoption is None, 'gainPoint': f(v['saving']['point']), 'gainLow': f(v['saving']['lo']), 'errors': err_monthly,
           'runCost': c['runCost'], 'scaleCost': c['scaleCost'], 'pilotCost': c['pilotCost']}
    out['netPoint'] = out['gainPoint'] + err_monthly - c['runCost']
    out['netLow'] = out['gainLow'] + err_monthly - c['runCost']
    out['paybackPoint'] = ceil_div(10 * c['scaleCost'], out['netPoint']) if out['netPoint'] > 0 else None
    out['paybackLow'] = ceil_div(10 * c['scaleCost'], out['netLow']) if out['netLow'] > 0 else None
    out['annualPoint'] = 12 * out['netPoint']
    out['annualLow'] = 12 * out['netLow']
    return out


VERDICT_WORDS = {'scale': 'Scale', 'extend': 'Extend', 'stop': 'Stop', 'waiting': 'Waiting for evidence'}


# ------------------------------------------------------------------ pilots and decisions


def agree_pilot(project, analysis, ident, date):
    idea = find_idea(project, ident)
    s = analysis['byId'].get(ident)
    if not idea or not s or find_pilot(project, ident):
        return ''
    c = charter_for(s, idea, project)
    if not c['start']:
        return 'Set a start date before agreeing the charter.'
    c['status'] = 'agreed'
    c['agreedOn'] = date
    project['pilots'].append(c)
    idea['status'] = 'pilot'
    project['round']['pinned'] = [x for x in project['round']['pinned'] if x != ident]
    return 'Agreed the charter for ' + idea['title'] + ' on ' + date_short(from_iso(date)) + '. Its criteria are now fixed.'


def decide(project, ident, verdict, date, by, note):
    p = find_pilot(project, ident)
    if not p:
        return None
    j = judge_pilot(p)
    sv = j['saving']
    entry = {'date': date, 'ideaId': ident, 'title': p['title'], 'verdict': verdict, 'ruleSaid': j['verdict'], 'measure': p['measure'],
             'saving': sv['point'] if sv else None, 'low': sv['lo'] if sv else None, 'high': sv['hi'] if sv else None,
             'adoption': j['usage']['adoption'] if j['usage'] and not j['usage']['error'] else None,
             'errorChange': j['errors']['diff'] if j['errors'] else None, 'by': by, 'reasons': ' '.join(j['reasons']), 'note': note}
    project['decisions'].append(entry)
    idea = find_idea(project, ident)
    if verdict == 'scale':
        p['status'] = 'scaled'
        if idea:
            idea['status'] = 'scaled'
    elif verdict == 'stop':
        p['status'] = 'stopped'
        if idea:
            idea['status'] = 'stopped'
    elif verdict == 'extend':
        p['extensions'] += 1
        rv = from_iso(p['review'])
        if rv is not None:
            p['review'] = iso(rv + 7 * p['extendWeeks'])
    return entry


# ------------------------------------------------------------------ workshop estimates from several people

RT_FIELDS = [['volume', 'Times a month'], ['minutes', 'Minutes each'], ['share', 'Time AI could save %'], ['errRate', 'Mistakes per 100'],
             ['errCost', 'Cost of a mistake GBP'], ['revenue', 'Extra sales GBP a month']]
RT_EASE = [['feasData', 'Data readiness (1-5)'], ['feasIntegration', 'Connecting systems (1-5)'], ['feasSkills', 'AI skills needed (1-5)'], ['feasChange', 'Change for staff (1-5)']]
RT_RULES = [
    ['title', ['idea', 'title', 'name of the idea'], ['rater']],
    ['rater', ['rater', 'your name', 'estimated by', 'person', 'name', 'who'], ['idea']],
    ['volume', ['times a month', 'per month', 'volume', 'how many times', 'tasks a month'], ['minute', 'mistake', 'sales', '\u00a3', 'gbp']],
    ['minutes', ['minutes each', 'minutes', 'mins', 'how long'], ['save']],
    ['share', ['could save', 'time saved', 'saving', 'share', 'save'], []],
    ['errRate', ['mistakes per', 'mistake rate', 'errors per', 'go wrong'], ['cost']],
    ['errCost', ['cost of a mistake', 'cost per mistake', 'mistake cost', 'put right'], []],
    ['revenue', ['extra sales', 'sales', 'revenue'], []],
    ['feasData', ['data readiness', 'data ready', 'data'], ['owner']],
    ['feasIntegration', ['connecting systems', 'systems', 'integration'], []],
    ['feasSkills', ['skills', 'ai skills', 'how hard'], []],
    ['feasChange', ['change for staff', 'change'], []],
]
_RX_SCORE = re.compile(r'[1-5]\Z')


def ratings_template(project):
    head = ['Idea ID', 'Idea', 'Rater'] + [f[1] for f in RT_FIELDS] + [f[1] for f in RT_EASE]
    rows = [head]
    for x in project['ideas']:
        if x['status'] != 'idea':
            continue
        rows.append([x['id'], x['title'], ''] + [''] * (len(RT_FIELDS) + len(RT_EASE)))
    return to_csv(rows)


def match_idea(project, ident, title):
    if ident:
        by_id = find_idea(project, ident)
        if by_id:
            return by_id
    t = lower_ascii(squash(title))
    if not t:
        return None
    for x in project['ideas']:
        if lower_ascii(x['title']) == t:
            return x
    kw = key_words(title)
    best, best_share = None, 0
    for x in project['ideas']:
        other = key_words(x['title'])
        o = overlap(kw, other)
        short = min(len(kw), len(other))
        sh = len(o['shared'])
        if sh >= 2 and 100 * sh >= 60 * short and 100 * sh > best_share * short:
            best = x
            best_share = (100 * sh) // short
    return best


def read_ratings(text, project, file_name=None):
    t = read_table(text)
    res = {'name': file_name or 'estimates', 'error': t['error'], 'rows': len(t['rows']), 'ratings': [], 'messages': []}
    if t['error']:
        return res
    if t['unclosed']:
        res['messages'].append(unclosed_text(t['unclosed']))
    id_heads = ['id', 'idea id', 'ref', 'idea ref', 'reference', 'idea number', '#']
    heads = list(t['headers'])
    id_col = -1
    for k in range(len(heads)):
        if lower_ascii(squash(heads[k])) in id_heads:
            id_col = k
            heads[k] = ''
            break
    cols = map_log(heads, RT_RULES)
    if id_col >= 0:
        cols['id'] = id_col
    if 'id' not in cols and 'title' not in cols:
        res['error'] = 'An estimates sheet needs an idea ID or idea name column.'
        return res
    if not any(f[0] in cols for f in RT_FIELDS) and not any(f[0] in cols for f in RT_EASE):
        res['error'] = 'No estimate columns were found (times a month, minutes each and so on).'
        return res
    readers = {'volume': read_volume, 'minutes': read_minutes, 'share': read_share, 'errRate': read_rate,
               'errCost': lambda v: read_money(v, False, 10000000), 'revenue': lambda v: read_money(v, True, 1000000000)}
    for rec in t['rows']:
        cl = rec['cells']

        def get(key):
            if key not in cols:
                return ''
            return cl[cols[key]] if cols[key] < len(cl) else ''
        id_text = squash(get('id'))
        idea = match_idea(project, id_text if _RX_PILOT_ID.match(id_text) else '', get('title'))
        if not idea:
            res['messages'].append('Row %d: no idea in the project matches "%s", so it was left out.' % (rec['rec'], id_text or squash(get('title'))))
            continue
        rater = squash(get('rater')) or 'Row %d' % rec['rec']
        values, ease, n = {}, {}, 0
        for f, label in RT_FIELDS:
            raw = squash(get(f))
            if f not in cols or not raw:
                continue
            got = readers[f](raw)
            if got.get('err') or not got['v']:
                if got.get('err'):
                    res['messages'].append('Row %d, %s: "%s" could not be read (%s).' % (rec['rec'], label, raw, got['err']))
                continue
            values[f] = got['v']
            n += 1
        for e, label in RT_EASE:
            raw_e = squash(get(e))
            if e not in cols or not raw_e:
                continue
            if _RX_SCORE.match(raw_e):
                ease[e] = int(raw_e)
                n += 1
            else:
                res['messages'].append('Row %d, %s: "%s" is not a score from 1 to 5.' % (rec['rec'], label, raw_e))
        if not n:
            continue
        res['ratings'].append({'id': idea['id'], 'rater': rater, 'values': values, 'ease': ease})
    return res


def median_int(xs):
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else round_div(s[n // 2 - 1] + s[n // 2], 2)


def field_text(f, v):
    if f == 'minutes':
        return tenths(v) + ' min'
    if f == 'share':
        return '%d%%' % v
    if f == 'errRate':
        return tenths(v) + ' per 100'
    if f in ('errCost', 'revenue'):
        return gbp(v)
    return fmt_int(v)


def combine_ratings(project, ratings):
    by_idea, order = {}, []
    for r in ratings:
        if r['id'] not in by_idea:
            by_idea[r['id']] = []
            order.append(r['id'])
        by_idea[r['id']].append(r)
    out = []
    ideas = idea_index(project)
    for ident in order:
        rs = by_idea[ident]
        idea = ideas[ident]
        row = {'id': ident, 'title': idea['title'], 'raters': [], 'fields': [], 'flags': []}
        for r in rs:
            if r['rater'] not in row['raters']:
                row['raters'].append(r['rater'])
        for f, label in RT_FIELDS:
            got = [{'rater': r['rater'], 'v': r['values'][f]} for r in rs if f in r['values']]
            if not got:
                continue
            los = [g['v'][1] if g['v'][0] is None else g['v'][0] for g in got]
            mids = [g['v'][1] for g in got]
            his = [g['v'][1] if g['v'][2] is None else g['v'][2] for g in got]
            lo, mid, hi = min(los), median_int(mids), max(his)
            if len(got) == 1:
                combined = list(got[0]['v'])
            elif lo == mid == hi:
                combined = [None, mid, None]
            else:
                combined = [lo, mid, hi]
            idea[f] = combined
            min_mid, max_mid = min(mids), max(mids)
            wide = len(got) >= 2 and (max_mid >= 3 * min_mid if min_mid > 0 else max_mid > 0)
            row['fields'].append({'field': f, 'label': label, 'people': [[g['rater'], g['v'][1]] for g in got], 'combined': combined, 'wide': wide})
            if wide:
                row['flags'].append(label + ': the likely figures run from ' + field_text(f, min_mid) + ' to ' + field_text(f, max_mid) + ' (' +
                                    ', '.join(g['rater'] + ' ' + field_text(f, g['v'][1]) for g in got) + ')')
        for e, label in RT_EASE:
            who = [[r['rater'], r['ease'][e]] for r in rs if e in r['ease']]
            if not who:
                continue
            scores = [w[1] for w in who]
            med = median_int(scores)
            idea['set'][e] = med
            spread = max(scores) - min(scores) >= 3
            row['fields'].append({'field': e, 'label': label, 'people': who, 'combined': [None, med, None], 'wide': spread})
            if spread:
                row['flags'].append(label + ': scores run from %d to %d (' % (min(scores), max(scores)) + ', '.join('%s %d' % (w[0], w[1]) for w in who) + ')')
        out.append(row)
    return out


def ratings_csv(summary):
    rows = [['Idea ID', 'Idea', 'Estimate', 'People', 'Each person (likely)', 'Combined low', 'Combined likely', 'Combined high', 'Talk it through']]
    for r in summary:
        for f in r['fields']:
            ease = f['field'][:4] == 'feas'

            def show(v):
                if v is None:
                    return ''
                return str(v) if ease else field_text(f['field'], v)
            rows.append([r['id'], r['title'], f['label'], len(f['people']), '; '.join(p[0] + ': ' + show(p[1]) for p in f['people']),
                         show(f['combined'][0]), show(f['combined'][1]), show(f['combined'][2]), 'yes' if f['wide'] else ''])
    return to_csv(rows)


# ------------------------------------------------------------------ next quarter: what changed since the last save


def take_snapshot(project, analysis, day):
    ranks = [{'id': s['id'], 'title': s['title'], 'rank': s['rank'], 'score': s['priority'], 'value': s['expected'], 'status': s['status']} for s in analysis['scored']]
    plan = [c['id'] for c in analysis['portfolio']['chosen']]
    project['snapshot'] = {'date': iso(day), 'ideas': len(project['ideas']), 'decisions': len(project['decisions']), 'ranks': ranks, 'plan': plan}
    return project['snapshot']


def changes_since(project, analysis):
    snap = project.get('snapshot')
    if not snap:
        return None
    prev = {r['id']: r for r in snap['ranks']}
    out = {'since': snap['date'], 'newIdeas': [], 'moved': [], 'gone': [], 'planIn': [], 'planOut': [], 'decided': [], 'statusChanged': []}
    now = set(s['id'] for s in analysis['scored'])
    pos_now = {}
    for s in analysis['scored']:
        if s['id'] in prev:
            pos_now[s['id']] = len(pos_now) + 1
    old = sorted([r for r in snap['ranks'] if r['id'] in now], key=lambda r: (r['rank'], r['id']))
    pos_prev = {r['id']: i + 1 for i, r in enumerate(old)}
    for s in analysis['scored']:
        p = prev.get(s['id'])
        if not p:
            out['newIdeas'].append({'id': s['id'], 'title': s['title'], 'rank': s['rank'], 'score': s['priority'], 'value': s['expected']})
            continue
        if abs(pos_prev[s['id']] - pos_now[s['id']]) >= 3:
            out['moved'].append({'id': s['id'], 'title': s['title'], 'from': p['rank'], 'to': s['rank'], 'score': s['priority'], 'was': p['score']})
        if p['status'] != s['status']:
            out['statusChanged'].append({'id': s['id'], 'title': s['title'], 'from': p['status'], 'to': s['status']})
    for r in snap['ranks']:
        if r['id'] not in now:
            out['gone'].append({'id': r['id'], 'title': r['title']})
    out['moved'].sort(key=lambda a: (-abs(a['from'] - a['to']), a['to']))
    chosen = [c['id'] for c in analysis['portfolio']['chosen']]
    for ident in chosen:
        if ident not in snap['plan']:
            out['planIn'].append({'id': ident, 'title': analysis['byId'][ident]['title']})
    for ident in snap['plan']:
        if ident in chosen:
            continue
        sc = analysis['byId'].get(ident)
        why = ('now ' + status_text(sc['status']) if sc['status'] != 'idea' else 'no longer in the best plan') if sc else 'no longer in the tray'
        out['planOut'].append({'id': ident, 'title': sc['title'] if sc else ident, 'why': why})
    for d in project['decisions']:
        if d['date'] > snap['date']:
            out['decided'].append({'id': d['ideaId'], 'title': d['title'], 'verdict': d['verdict'], 'date': d['date']})
    return out


def changes_text(ch):
    if not ch:
        return []
    o = []
    since = ch['since'] if from_iso(ch['since']) is None else date_short(from_iso(ch['since']))

    def names(lst, n):
        t = [x['title'] + ' (' + x['id'] + ')' for x in lst[:n]]
        if len(lst) > n:
            t.append(plural(len(lst) - n, 'more'))
        return list_text(t)
    if not (ch['newIdeas'] or ch['moved'] or ch['gone'] or ch['planIn'] or ch['planOut'] or ch['decided'] or ch['statusChanged']):
        return ['Nothing has changed since the save on ' + since + '.']
    if ch['newIdeas']:
        best = sorted(ch['newIdeas'], key=lambda a: a['rank'])[0]
        o.append(plural(len(ch['newIdeas']), 'new idea') + ' since ' + since + ': ' + names(ch['newIdeas'], 4) + '. The highest, ' + best['title'] + ', ranks ' +
                 ordinal(best['rank']) + '.')
    for d in ch['decided']:
        o.append(d['title'] + ' was decided on ' + date_short(from_iso(d['date'])) + ': ' + VERDICT_WORDS[d['verdict']].lower() + '.')
    for sc in ch['statusChanged']:
        if sc['to'] in ('scaled', 'stopped') or (sc['to'] == 'pilot' and sc['from'] == 'idea'):
            if any(x['id'] == sc['id'] for x in ch['decided']):
                continue
            o.append(sc['title'] + ' is now ' + status_text(sc['to']) + ' (it was ' + status_text(sc['from']) + ').')
    if ch['moved']:
        o.append('Moved most: ' + '; '.join(x['title'] + ' from ' + ordinal(x['from']) + ' to ' + ordinal(x['to']) for x in ch['moved'][:3]) + '.')
    if ch['planIn']:
        o.append('Now in the plan: ' + names(ch['planIn'], 4) + '.')
    if ch['planOut']:
        o.append('Out of the plan: ' + '; '.join(x['title'] + ' (' + x['why'] + ')' for x in ch['planOut'][:4]) + '.')
    if ch['gone']:
        o.append('No longer in the tray (merged or removed): ' + names(ch['gone'], 4) + '.')
    return o


def reviews_due(project, today, days):
    out = []
    for p in project['pilots']:
        if p['status'] != 'agreed':
            continue
        rv = from_iso(p['review'])
        if rv is None:
            continue
        if rv <= today + days:
            out.append({'ideaId': p['ideaId'], 'title': p['title'], 'owner': p['owner'], 'review': p['review'], 'daysAway': rv - today, 'overdue': rv < today})
    out.sort(key=lambda x: (x['review'], x['ideaId']))
    return out


# ------------------------------------------------------------------ the whole analysis


def analyse(project):
    scored = score_all(project)
    by_id = {s['id']: s for s in scored}
    portfolio = choose_portfolio(project, scored)
    drafts = [charter_for(by_id[c['id']], find_idea(project, c['id']), project) for c in portfolio['chosen']]
    verdicts = {p['ideaId']: judge_pilot(p) for p in project['pilots']}
    dups = find_duplicates(project)
    missing = [{'id': s['id'], 'title': s['title'], 'missing': s['missing']} for s in scored if s['missing'] and s['status'] == 'idea']
    return {'scored': scored, 'byId': by_id, 'portfolio': portfolio, 'drafts': drafts, 'verdicts': verdicts, 'duplicates': dups, 'missing': missing}


# ------------------------------------------------------------------ files out


def tri_cells(t, scale):
    if not t:
        return ['', '', '']

    def f(x):
        if x is None:
            return ''
        if scale == 'tenths':
            return tenths(x)
        if scale == 'pence':
            return decimal(x, 2)
        return str(x)
    return [f(t[0]), f(t[1]), f(t[2])]


def register_csv(project):
    head = ['ID', 'Submitted', 'Team', 'Idea', 'Task today', 'Raised by', 'Kind of help',
            'Times a month (low)', 'Times a month (likely)', 'Times a month (high)', 'Minutes each (low)', 'Minutes each (likely)', 'Minutes each (high)',
            'Time AI could save % (low)', 'Time AI could save % (likely)', 'Time AI could save % (high)', 'Mistakes per 100 (low)', 'Mistakes per 100 (likely)',
            'Mistakes per 100 (high)', 'Cost of a mistake GBP (low)', 'Cost of a mistake GBP (likely)', 'Cost of a mistake GBP (high)',
            'Extra sales GBP a month (low)', 'Extra sales GBP a month (likely)', 'Extra sales GBP a month (high)',
            'Data owner', 'Where the data lives', 'Systems', 'Customers see it', 'Personal data', 'Decisions about people', 'Pilot owner', 'Missing', 'Status',
            'Notes', 'Source', 'Merged from']
    rows = [head]
    for x in project['ideas']:
        rows.append([x['id'], x['submitted'], x['dept'], x['title'], x['process'], '; '.join(x['raisedBy']), '; '.join(x['help'])] +
                    tri_cells(x['volume'], '') + tri_cells(x['minutes'], 'tenths') + tri_cells(x['share'], '') + tri_cells(x['errRate'], 'tenths') +
                    tri_cells(x['errCost'], 'pence') + tri_cells(x['revenue'], 'pence') +
                    [x['dataOwner'], x['dataWhereText'], '; '.join(x['systems']), x['customer'], x['personal'], x['people'], x['owner'],
                     missing_text(missing_for(x)), status_text(x['status']), x['notes'], x['source'], '; '.join(x['mergedFrom'])])
    return to_csv(rows)


def scored_csv(analysis):
    rows = [['Rank', 'ID', 'Idea', 'Team', 'Status', 'Score', 'Quadrant', 'Value a year GBP (low)', 'Value a year GBP (likely)', 'Value a year GBP (high)',
             'Expected value a year GBP', 'Value score', 'Hours saved a year (likely)', 'Mistakes avoided a year (likely)', 'Data readiness', 'Connecting systems',
             'Skills', 'Change for staff', 'Ease score', 'Pilot people-weeks', 'Pilot spend GBP', 'Running cost a month GBP', 'Weeks to first value', 'Speed score',
             'Governance review', 'Flags', 'Missing', 'Reason']]
    for s in analysis['scored']:
        rows.append([s['rank'], s['id'], s['title'], s['dept'], status_text(s['status']), s['priority'], s['quadrant'] if s['complete'] else '',
                     decimal(s['annual'][0], 2), decimal(s['annual'][1], 2), decimal(s['annual'][2], 2), decimal(s['expected'], 2), s['valueScore'],
                     s['hoursYear'][1], s['mistakesYear'][1], s['ease']['data'], s['ease']['integration'], s['ease']['skills'], s['ease']['change'], s['easeScore'],
                     s['effort'], decimal(s['spend'], 2), decimal(s['runCost'], 2), s['ttv'], s['speedScore'], 'yes' if s['governance'] else 'no',
                     '; '.join(f['text'] for f in s['flags']), missing_text(s['missing']), s['reason']])
    return to_csv(rows)


def portfolio_csv(analysis):
    p = analysis['portfolio']
    rows = [['Rank', 'ID', 'Idea', 'In the plan', 'Expected value a year GBP' if p['objective'] == 'value' else 'Score', 'People-weeks', 'Spend GBP', 'Why']]
    chosen = set(c['id'] for c in p['chosen'])
    for s in analysis['scored']:
        why = ''
        if s['id'] in chosen:
            why = "chosen: part of the best plan within the round's capacity and budget"
        else:
            for x in p['left']:
                if x['id'] == s['id']:
                    why = x['why']
        rows.append([s['rank'], s['id'], s['title'], 'yes' if s['id'] in chosen else 'no', decimal(s['expected'], 2) if p['objective'] == 'value' else s['priority'],
                     s['effort'], decimal(s['spend'], 2), why])
    return to_csv(rows)


def decisions_csv(project):
    rows = [['Date', 'ID', 'Pilot', 'Decision', 'The rule said', 'Measure', 'Result', 'Interval low', 'Interval high', 'Unit', 'Adoption %', 'Mistakes change per 100',
             'Decided by', 'Reasons', 'Note']]

    def pc(x):
        return '' if x is None else decimal(x, 2)
    for d in project['decisions']:
        sales = d['measure'] == 'sales'
        rows.append([d['date'], d['ideaId'], d['title'], VERDICT_WORDS.get(d['verdict'], d['verdict']), VERDICT_WORDS.get(d['ruleSaid'], d['ruleSaid']),
                     'extra sales' if sales else 'time saved', pc(d['saving']), pc(d['low']), pc(d['high']),
                     '' if d['saving'] is None else ('GBP a site a day' if sales else '% less time a task'), '' if d['adoption'] is None else d['adoption'],
                     '' if d['errorChange'] is None else tenths(d['errorChange']), d['by'], d['reasons'], d['note']])
    return to_csv(rows)


# ------------------------------------------------------------------ project files


def project_json(project, saved_day=None):
    p = clean_project(project)['project']
    if saved_day is not None:
        p['saved'] = iso(saved_day)
    return json.dumps(p, indent=2, ensure_ascii=False) + '\n'


_RX_INTSTR = re.compile(r'-?[0-9]{1,15}\Z')


def as_int(v, dflt, lo, hi):
    if isinstance(v, str) and _RX_INTSTR.match(v):
        v = int(v)
    if not is_int(v):
        return dflt
    return clamp(int(v), lo, hi)


def as_str(v):
    if isinstance(v, str):
        return v
    if is_int(v) and abs(v) < 1e15:
        return str(int(v))
    return ''


def as_tri(v, hi):
    if not isinstance(v, list) or len(v) != 3:
        return None
    m = as_int(v[1], None, 0, hi)
    if m is None:
        return None
    a = None if v[0] is None else as_int(v[0], None, 0, hi)
    b = None if v[2] is None else as_int(v[2], None, 0, hi)
    if a is not None and a > m:
        a = m
    if b is not None and b < m:
        b = m
    return [a, m, b]


def as_list(v):
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        if isinstance(x, str) and x != '' and x not in out:
            out.append(x)
    return out


CAPS = [['volume', 1000000], ['minutes', 100000], ['share', 100], ['errRate', 1000], ['errCost', 10000000], ['revenue', 1000000000]]
_RX_IDEA_ID = re.compile(r'I([0-9]{1,6})\Z')
_RX_PILOT_ID = re.compile(r'I[0-9]{1,6}\Z')


def _obj(v):
    return v if isinstance(v, dict) else {}


def clean_idea(x, msgs):
    d = new_idea()
    ident = as_str(x.get('id'))
    m = _RX_IDEA_ID.match(ident)
    if not m:
        msgs.append('An idea without a proper ID was dropped.')
        return None
    d['id'] = ident
    d['n'] = int(m.group(1))
    for k in ['title', 'dept', 'process', 'email', 'site', 'dataOwner', 'dataWhereText', 'owner', 'notes', 'source']:
        d[k] = as_str(x.get(k))
    d['submitted'] = '' if from_iso(as_str(x.get('submitted'))) is None else as_str(x.get('submitted'))
    d['raisedBy'] = as_list(x.get('raisedBy'))
    d['help'] = as_list(x.get('help'))
    d['systems'] = as_list(x.get('systems'))
    d['mergedFrom'] = as_list(x.get('mergedFrom'))
    for k, cap in CAPS:
        d[k] = as_tri(x.get(k), cap)
    d['dataWhere'] = x.get('dataWhere') if _in(x.get('dataWhere'), ['one', 'several', 'paper', 'unknown']) else ''
    for k in ['customer', 'personal', 'people']:
        d[k] = x.get(k) if _in(x.get(k), ['yes', 'no', 'unsure']) else ''
    d['status'] = x.get('status') if _in(x.get('status'), ['idea', 'pilot', 'scaled', 'stopped', 'parked']) else 'idea'
    st = x.get('set') if isinstance(x.get('set'), dict) else {}
    for key in SET_KEYS:
        v = st.get(key)
        if v is None:
            continue
        if key == 'prevent':
            tv = as_tri(v, 100)
            if tv and tv[0] is not None and tv[2] is not None:
                d['set']['prevent'] = tv
        elif key == 'start':
            if from_iso(as_str(v)) is not None:
                d['set']['start'] = as_str(v)
        elif key == 'measure':
            if v in ('time', 'sales') and isinstance(v, str):
                d['set']['measure'] = v
        elif key in ('feasData', 'feasIntegration', 'feasSkills', 'feasChange'):
            f = as_int(v, None, 1, 5)
            if f is not None:
                d['set'][key] = f
        else:
            n = as_int(v, None, 0, 1000000000)
            if n is not None:
                d['set'][key] = n
    if not d['title'] and not d['process']:
        msgs.append('Idea ' + ident + ' had no name or description and was dropped.')
        return None
    if not d['title']:
        d['title'] = title_from(d['process'])
    return d


def _in(v, options):
    return isinstance(v, str) and v in options


def clean_evidence(e):
    if not isinstance(e, dict) or not isinstance(e.get('text'), str):
        return None
    return {'name': as_str(e.get('name')) or 'file', 'text': e['text']}


def clean_pilot(x, msgs):
    c = {'ideaId': as_str(x.get('ideaId'))}
    if not _RX_PILOT_ID.match(c['ideaId']):
        msgs.append('A pilot without a proper idea ID was dropped.')
        return None
    c['title'] = as_str(x.get('title')) or c['ideaId']
    c['dept'] = as_str(x.get('dept'))
    c['process'] = as_str(x.get('process'))
    c['owner'] = as_str(x.get('owner')) or 'To be agreed'
    c['status'] = x.get('status') if _in(x.get('status'), ['agreed', 'scaled', 'stopped']) else 'agreed'
    c['agreedOn'] = '' if from_iso(as_str(x.get('agreedOn'))) is None else as_str(x.get('agreedOn'))
    c['start'] = '' if from_iso(as_str(x.get('start'))) is None else as_str(x.get('start'))
    if not c['start']:
        msgs.append('The pilot ' + c['ideaId'] + ' had no readable start date and was dropped.')
        return None
    c['weeks'] = as_int(x.get('weeks'), 6, 1, 104)
    c['baselineWeeks'] = as_int(x.get('baselineWeeks'), 2, 0, 52)
    c['extensions'] = as_int(x.get('extensions'), 0, 0, 10)
    c['extendWeeks'] = as_int(x.get('extendWeeks'), 4, 1, 52)
    c['review'] = iso(from_iso(c['start']) + 7 * c['weeks'] + 7) if from_iso(as_str(x.get('review'))) is None else as_str(x.get('review'))
    c['volume'] = as_int(x.get('volume'), 0, 0, 1000000)
    c['minutes'] = as_int(x.get('minutes'), 0, 0, 100000)
    c['hourly'] = as_int(x.get('hourly'), 1800, 0, 50000)
    c['errRate'] = as_int(x.get('errRate'), 0, 0, 1000)
    c['errCost'] = as_int(x.get('errCost'), 0, 0, 1000000000)
    c['users'] = as_int(x.get('users'), 1, 1, 1000000)
    c['pilotUsers'] = as_int(x.get('pilotUsers'), 1, 1, 1000000)
    c['target'] = as_int(x.get('target'), 30, 0, 100)
    c['minimum'] = as_int(x.get('minimum'), 10, 1, 100)
    c['adoptionMin'] = as_int(x.get('adoptionMin'), 60, 0, 100)
    c['errorGuard'] = as_int(x.get('errorGuard'), 10, 0, 1000)
    c['level'] = int(x.get('level')) if is_int(x.get('level')) and x.get('level') in (80, 90, 95) else 90
    c['cv'] = as_int(x.get('cv'), 40, 1, 500)
    c['measure'] = 'sales' if x.get('measure') == 'sales' else 'time'
    c['salesTarget'] = as_int(x.get('salesTarget'), 0, 0, 1000000000)
    c['salesMinimum'] = as_int(x.get('salesMinimum'), 0, 0, 1000000000)
    c['margin'] = as_int(x.get('margin'), 50, 0, 100)
    c['samples'] = as_int(x.get('samples'), 20, 2, 1000000)
    c['effort'] = as_int(x.get('effort'), 1, 0, 10000)
    c['spend'] = as_int(x.get('spend'), 0, 0, 1000000000)
    c['pilotCost'] = as_int(x.get('pilotCost'), 0, 0, 10 ** 12)
    c['scaleCost'] = as_int(x.get('scaleCost'), 0, 0, 10 ** 12)
    c['runCost'] = as_int(x.get('runCost'), 0, 0, 10 ** 12)
    an = x.get('annual') if isinstance(x.get('annual'), list) and len(x.get('annual')) == 3 else [0, 0, 0]
    c['annual'] = [as_int(an[0], 0, 0, 10 ** 15), as_int(an[1], 0, 0, 10 ** 15), as_int(an[2], 0, 0, 10 ** 15)]
    c['monthly'] = as_int(x.get('monthly'), 0, 0, 10 ** 15)
    c['payback'] = None if x.get('payback', 0) is None else as_int(x.get('payback'), None, 0, 10 ** 9)
    c['flags'] = as_list(x.get('flags'))
    c['reason'] = as_str(x.get('reason'))
    c['warnings'] = as_list(x.get('warnings'))
    ev = x.get('evidence') if isinstance(x.get('evidence'), dict) else {}
    c['evidence'] = {'timelog': clean_evidence(ev.get('timelog')), 'errorlog': clean_evidence(ev.get('errorlog')), 'usage': clean_evidence(ev.get('usage')),
                     'saleslog': clean_evidence(ev.get('saleslog'))}
    return c


def clean_decision(x):
    def n(v):
        return None if v is None else as_int(v, None, -1000000, 1000000)
    return {'date': '' if from_iso(as_str(x.get('date'))) is None else as_str(x.get('date')), 'ideaId': as_str(x.get('ideaId')), 'title': as_str(x.get('title')),
            'verdict': x.get('verdict') if _in(x.get('verdict'), ['scale', 'extend', 'stop']) else 'extend',
            'ruleSaid': x.get('ruleSaid') if _in(x.get('ruleSaid'), ['scale', 'extend', 'stop', 'waiting']) else 'waiting',
            'measure': 'sales' if x.get('measure') == 'sales' else 'time', 'saving': n(x.get('saving')), 'low': n(x.get('low')), 'high': n(x.get('high')), 'adoption': n(x.get('adoption')), 'errorChange': n(x.get('errorChange')),
            'by': as_str(x.get('by')), 'reasons': as_str(x.get('reasons')), 'note': as_str(x.get('note'))}


def clean_project(raw):
    msgs = []
    p = new_project()
    if not isinstance(raw, dict):
        return {'project': p, 'messages': ['This is not a project file.']}
    if raw.get('app') != APP:
        msgs.append('This file was not saved by Proof of value; reading what it can.')
    p['saved'] = '' if from_iso(as_str(raw.get('saved'))) is None else as_str(raw.get('saved'))
    s = _obj(raw.get('settings'))
    d = p['settings']
    d['org'] = as_str(s.get('org'))
    w = _obj(s.get('weights'))
    ew = _obj(s.get('easeWeights'))
    d['weights'] = {'value': as_int(w.get('value'), 50, 0, 1000), 'ease': as_int(w.get('ease'), 30, 0, 1000), 'speed': as_int(w.get('speed'), 20, 0, 1000)}
    d['easeWeights'] = {'data': as_int(ew.get('data'), 30, 0, 1000), 'integration': as_int(ew.get('integration'), 25, 0, 1000),
                        'skills': as_int(ew.get('skills'), 20, 0, 1000), 'change': as_int(ew.get('change'), 25, 0, 1000)}
    if isinstance(s.get('hourly'), list):
        hl = []
        for h in s['hourly']:
            if isinstance(h, list) and len(h) == 2 and isinstance(h[0], str) and h[0]:
                v = as_int(h[1], None, 0, 50000)
                if v is not None and not any(z[0] == h[0] for z in hl):
                    hl.append([h[0], v])
        if not any(z[0] == 'Other' for z in hl):
            hl.append(['Other', 1800])
        d['hourly'] = hl
    ints = [['fullMarks', 1, 10 ** 12], ['weekCost', 0, 10 ** 9], ['spread', 0, 90], ['governanceWeeks', 0, 52], ['riskPenalty', 0, 100], ['valueLine', 0, 10 ** 12],
            ['effortLine', 0, 1000], ['pilotWeeks', 1, 104], ['baselineWeeks', 0, 52], ['extendWeeks', 1, 52], ['cv', 1, 500], ['paybackLimit', 1, 120],
            ['adoptionMin', 0, 100], ['errorGuard', 0, 1000], ['toolCost', 0, 10 ** 9], ['connectCost', 0, 10 ** 9], ['userCost', 0, 10 ** 9], ['systemRunCost', 0, 10 ** 9],
            ['margin', 0, 100], ['longestWeeks', 2, 104]]
    for k, lo, hi in ints:
        d[k] = as_int(s.get(k), d[k], lo, hi)
    d['level'] = int(s.get('level')) if is_int(s.get('level')) and s.get('level') in (80, 90, 95) else 90
    pv = as_tri(s.get('prevent'), 100)
    if pv and pv[0] is not None and pv[2] is not None:
        d['prevent'] = pv
    r = _obj(raw.get('round'))
    rd = p['round']
    rd['name'] = as_str(r.get('name')) or rd['name']
    rd['start'] = '' if from_iso(as_str(r.get('start'))) is None else as_str(r.get('start'))
    rd['capacity'] = as_int(r.get('capacity'), rd['capacity'], 0, 100000)
    rd['budget'] = as_int(r.get('budget'), rd['budget'], 0, 10 ** 12)
    rd['maxPilots'] = as_int(r.get('maxPilots'), rd['maxPilots'], 0, 50)
    rd['objective'] = 'value' if r.get('objective') == 'value' else 'score'
    rd['includeFlagged'] = r.get('includeFlagged') is not False
    seen = set()
    for x in raw.get('ideas') if isinstance(raw.get('ideas'), list) else []:
        if not isinstance(x, dict):
            continue
        idea = clean_idea(x, msgs)
        if not idea:
            continue
        if idea['id'] in seen:
            msgs.append('A second idea with the ID ' + idea['id'] + ' was dropped.')
            continue
        seen.add(idea['id'])
        p['ideas'].append(idea)
    rd['pinned'] = [i for i in as_list(r.get('pinned')) if i in seen]
    rd['excluded'] = [i for i in as_list(r.get('excluded')) if i in seen]
    p['notDuplicates'] = as_list(raw.get('notDuplicates'))
    for mkx in raw.get('mergedKeys') if isinstance(raw.get('mergedKeys'), list) else []:
        if isinstance(mkx, dict) and isinstance(mkx.get('key'), str) and mkx['key'] and isinstance(mkx.get('id'), str) and _RX_ID.match(mkx['id']) and \
                not any(z['key'] == mkx['key'] for z in p['mergedKeys']):
            p['mergedKeys'].append({'key': mkx['key'], 'id': mkx['id']})
    pseen = set()
    for x in raw.get('pilots') if isinstance(raw.get('pilots'), list) else []:
        if not isinstance(x, dict):
            continue
        c = clean_pilot(x, msgs)
        if not c or c['ideaId'] in pseen:
            continue
        pseen.add(c['ideaId'])
        p['pilots'].append(c)
    for x in raw.get('decisions') if isinstance(raw.get('decisions'), list) else []:
        if isinstance(x, dict):
            p['decisions'].append(clean_decision(x))
    for im in raw.get('imports') if isinstance(raw.get('imports'), list) else []:
        if not isinstance(im, dict):
            continue
        p['imports'].append({'name': as_str(im.get('name')), 'date': as_str(im.get('date')), 'rows': as_int(im.get('rows'), 0, 0, 10 ** 9),
                             'added': as_int(im.get('added'), 0, 0, 10 ** 9), 'repeats': as_int(im.get('repeats'), 0, 0, 10 ** 9),
                             'problems': as_int(im.get('problems'), 0, 0, 10 ** 9)})
    p['snapshot'] = clean_snapshot(raw.get('snapshot'))
    return {'project': p, 'messages': msgs}


def clean_snapshot(x):
    if not isinstance(x, dict) or from_iso(as_str(x.get('date'))) is None or not isinstance(x.get('ranks'), list):
        return None
    out = {'date': as_str(x.get('date')), 'ideas': as_int(x.get('ideas'), 0, 0, 10 ** 9), 'decisions': as_int(x.get('decisions'), 0, 0, 10 ** 9), 'ranks': [], 'plan': []}
    seen = set()
    for r in x['ranks'][:100000]:
        if not isinstance(r, dict) or not _RX_PILOT_ID.match(as_str(r.get('id'))) or r.get('id') in seen:
            continue
        seen.add(r['id'])
        out['ranks'].append({'id': as_str(r.get('id')), 'title': as_str(r.get('title')), 'rank': as_int(r.get('rank'), 0, 0, 10 ** 9),
                             'score': as_int(r.get('score'), 0, 0, 100), 'value': as_int(r.get('value'), 0, 0, 10 ** 15),
                             'status': r.get('status') if _in(r.get('status'), ['idea', 'pilot', 'scaled', 'stopped', 'parked']) else 'idea'})
    out['plan'] = [i for i in as_list(x.get('plan')) if _RX_PILOT_ID.match(i)]
    return out


def _no_constants(name):
    raise ValueError('not JSON: ' + name)


def read_project(text):
    if text[:1] == '\ufeff':
        text = text[1:]
    try:
        raw = json.loads(text, parse_constant=_no_constants)
    except ValueError:
        return {'project': None, 'messages': ['This is not a project file: it is not valid JSON.']}
    out = clean_project(raw)
    if not isinstance(raw, dict):
        return {'project': None, 'messages': out['messages']}
    return out
