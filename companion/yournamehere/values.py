"""Dates and numbers: reading them the ways people write them, and formatting them."""
import datetime
import math

from .jslike import fixed, number_text, rx, round_half_up, sub, sub1, test, trim, units

MONTHS = ['january', 'february', 'march', 'april', 'may', 'june', 'july', 'august', 'september', 'october',
          'november', 'december']
DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']


class Date:
    """A calendar date with a time that may be midnight."""

    def __init__(self, y, m, d, H=0, M=0, S=0):
        self.y, self.m, self.d, self.H, self.M, self.S = y, m, d, H, M, S

    def weekday(self):
        return datetime.date(self.y, self.m, self.d).isoweekday() % 7

    def stamp(self):
        return datetime.date(self.y, self.m, self.d).toordinal() * 86400 + self.H * 3600 + self.M * 60 + self.S


def valid_date(y, m, d):
    if not (1 <= m <= 12 and 1 <= d <= 31 and 1000 <= y <= 9999):
        return False
    leap = (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
    return d <= [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]


def month_index(word):
    w = sub1(r'\.$', '', word.lower())
    if len(w) < 3:
        return 0
    return next((i + 1 for i, m in enumerate(MONTHS) if m.startswith(w) or (w == 'sept' and m == 'september')), 0)


_TIME = (r'[ T,]+(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?\s*(am|pm)?'
         r'(?:\s*(?:Z|[+-]\d{2}:?\d{2}|GMT|BST|UTC))?$')
_YEAR_FIRST = r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$'
_NUMBERS = r'^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2}|\d{4})$'
_DAY_MONTH = r'^(?:[A-Za-z]+,?\s+)?(\d{1,2})(?:st|nd|rd|th)?(?:\s+of)?[\s\-]+([A-Za-z.]+)[\s\-,]+(\d{4})$'
_MONTH_DAY = r'^(?:[A-Za-z]+,?\s+)?([A-Za-z.]+)\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$'


def parse_date(s, order=None):
    """Read a date as spreadsheets and forms write it: day first unless order is 'mdy'. None if it is not one."""
    s = trim(s or '')
    if not s or units(s) > 40:
        return None
    H = M = S = 0
    tm = rx(_TIME, 'i').search(s)
    if tm:
        H, M, S = int(tm[1]), int(tm[2]), int(tm[3] or 0)
        half = (tm[4] or '').lower()
        if half == 'pm' and H < 12:
            H += 12
        if half == 'am' and H == 12:
            H = 0
        s = trim(s[:tm.start()])
    if m := rx(_YEAR_FIRST).search(s):
        y, mo, d = int(m[1]), int(m[2]), int(m[3])
    elif m := rx(_NUMBERS).search(s):
        a, b = int(m[1]), int(m[2])
        y = 2000 + int(m[3]) if len(m[3]) == 2 else int(m[3])
        mo, d = (a, b) if order == 'mdy' else (b, a)
        if mo > 12 and d <= 12:
            mo, d = d, mo
    elif m := rx(_DAY_MONTH).search(s):
        d, mo, y = int(m[1]), month_index(m[2]), int(m[3])
    elif m := rx(_MONTH_DAY).search(s):
        mo, d, y = month_index(m[1]), int(m[2]), int(m[3])
    else:
        return None
    return Date(y, mo, d, H, M, S) if valid_date(y, mo, d) else None


_DATE_PARTS = {
    'dddd': lambda t: DAYS[t.weekday()], 'ddd': lambda t: DAYS[t.weekday()][:3],
    'dd': lambda t: f'{t.d:02}', 'd': lambda t: str(t.d),
    'MMMM': lambda t: MONTHS[t.m - 1].capitalize(), 'MMM': lambda t: MONTHS[t.m - 1][:3].capitalize(),
    'MM': lambda t: f'{t.m:02}', 'M': lambda t: str(t.m),
    'yyyy': lambda t: str(t.y), 'yy': lambda t: f'{t.y % 100:02}',
    'HH': lambda t: f'{t.H:02}', 'H': lambda t: str(t.H),
    'hh': lambda t: f'{t.H % 12 or 12:02}', 'h': lambda t: str(t.H % 12 or 12),
    'mm': lambda t: f'{t.M:02}', 'm': lambda t: str(t.M),
    'ss': lambda t: f'{t.S:02}', 's': lambda t: str(t.S),
    'AM/PM': lambda t: 'AM' if t.H < 12 else 'PM', 'am/pm': lambda t: 'am' if t.H < 12 else 'pm',
}


def format_date(date, picture):
    """Format a date with a Word-style picture such as d MMMM yyyy, dd/MM/yyyy or dddd d MMMM.

    When a picture has no hours, a lower-case m means month too. DD/MM/YYYY in
    capitals means the same as dd/MM/yyyy.
    """
    picture = sub(r"""'[^']*'|"[^"]*"|[DY]""", lambda m: m.group().lower() if len(m.group()) == 1 else m.group(), picture)
    has_hours = test(r'[hH]', sub(r"""'[^']*'|"[^"]*\"""", '', picture))
    out = []
    for m in rx(r"""'[^']*'|"[^"]*"|dddd|ddd|dd|d|MMMM|MMM|MM|M|mmmm|mmm|yyyy|yy|HH|H|hh|h|mm|m|ss|s|AM\/PM|am\/pm|[\s\S]""").finditer(picture):
        tok = m.group()
        key = tok.upper() if not has_hours and tok in ('mmmm', 'mmm', 'mm', 'm') else tok
        if key in _DATE_PARTS:
            out.append(_DATE_PARTS[key](date))
        else:
            out.append(tok[1:-1] if tok[0] in '\'"' else tok)
    return ''.join(out)


def excel_date(serial, date1904=False):
    """An Excel day number as yyyy-mm-dd, with hh:mm when it has a time, or hh:mm for a time on its own."""
    clock = round_half_up(math.fmod(serial, 1) * 86400)
    if 0 <= serial < 1:
        return f'{clock // 3600 % 24:02}:{clock // 60 % 60:02}'
    ms = round_half_up(((serial + 1462 if date1904 else serial) - 25569) * 86400000)
    if not math.isfinite(ms) or abs(ms) > 8.64e15:
        return 'NaN-NaN-NaN' if clock in (0, 86400) else 'NaN-NaN-NaN NaN:NaN'
    days, rest = divmod(int(ms), 86400000)
    # days to a civil date, for any year at all
    z = days + 719468
    era, doe = divmod(z, 146097)
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d, m = doy - (153 * mp + 2) // 5 + 1, mp + 3 if mp < 10 else mp - 9
    day = f'{yoe + era * 400 + (m <= 2)}-{m:02}-{d:02}'
    if clock in (0, 86400):
        return day
    return f'{day} {rest // 3600000:02}:{rest // 60000 % 60:02}'


# ---------------------------------------------------------------- numbers

def parse_number(s):
    """Read an amount: £1,250.50, (30), 1.234,56 or 12 % (0.12). None if it is not a number."""
    v = sub(r'[£$€¥\u00A0]|GBP|EUR|USD|CZK|K[čČ]', '', trim(s or ''), 'i')
    v = sub(r'\s+', '', v)
    if not v:
        return None
    if v.endswith('%'):
        n = parse_number(v[:-1])
        return None if n is None else n / 100
    neg = False
    if test(r'^\(.*\)$', v):
        neg, v = True, v[1:-1]
    if v.startswith('-'):
        neg, v = True, v[1:]
    if test(r'^\d{1,3}(\.\d{3}){2,}$', v) or test(r'^\d{1,3}(\.\d{3})+,\d+$', v) or test(r'^\d+,\d{1,2}$', v):
        v = v.replace('.', '').replace(',', '.', 1)
    else:
        v = v.replace(',', '')
    if not test(r'^\d*\.?\d+$', v):
        return None
    n = float(v)
    return -n if neg else n


def round_half_away(n, places):
    f = 10.0 ** places
    r = round_half_up(abs(n) * f + 1e-9) / f
    return -r if n < 0 else r


def format_number(n, picture):
    """Format a number with a Word or Excel style picture: £#,##0.00, #,##0, 0.0%, 000."""
    picture = sub(r"""^["']|["']$""", '', picture)
    m = rx(r'[#0][#0,]*(\.[#0]+)?').search(picture)
    if not m:
        return number_text(n)
    prefix = picture[:m.start()].replace("'", '')
    suffix = picture[m.end():].replace("'", '')
    whole, _, decimal = m.group().partition('.')
    rounded = round_half_away(n * 100 if '%' in suffix else n, len(decimal))
    ip, _, dp = fixed(abs(rounded), len(decimal)).partition('.')
    while len(dp) > decimal.count('0') and dp.endswith('0'):
        dp = dp[:-1]
    ip = ip.rjust(whole.count('0'), '0')
    if ',' in whole:
        ip = sub(r'\B(?=(\d{3})+(?!\d))', ',', ip)
    return ('-' if rounded < 0 else '') + prefix + ip + ('.' + dp if dp else '') + suffix


def ordinal(n):
    v = math.fmod(abs(n), 100)
    return number_text(n) + ('th' if 11 <= v <= 13 else {1: 'st', 2: 'nd', 3: 'rd'}.get(v % 10, 'th'))
