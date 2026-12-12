"""Dates. Internally every date is an ISO string, YYYY-MM-DD, as in the model."""
import calendar
import datetime as _dt
import math

from .jscompat import S, js_round, js_trim, jsre
from .money import clean, pad2

MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9,
          'oct': 10, 'nov': 11, 'dec': 12}
DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
MON = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
       'November', 'December']
DAY_MS = 86400000
_EPOCH_ORD = _dt.date(1970, 1, 1).toordinal()


def utc_ms(y, mon0, d, h=0, mi=0):
    """Date.UTC(y, mon0, d, h, mi): months, days, hours and minutes may overflow."""
    y += mon0 // 12
    mon0 %= 12
    days = _dt.date(y, mon0 + 1, 1).toordinal() - _EPOCH_ORD + d - 1
    return days * DAY_MS + h * 3600000 + mi * 60000


def ms_to_datetime(ms):
    return _dt.datetime(1970, 1, 1) + _dt.timedelta(milliseconds=ms)


def ms_to_iso(ms):
    """new Date(ms).toISOString().slice(0, 10)"""
    return _dt.date.fromordinal(_EPOCH_ORD + math.floor(ms / DAY_MS)).isoformat()


def days_in_month(y, m):
    return calendar.monthrange(y, m)[1]


def ymd(y, m, d):
    if y < 100:
        y += 2000
    if m < 1 or m > 12 or d < 1:
        return None
    if d > days_in_month(y, m):
        return None
    return S(y) + '-' + pad2(m) + '-' + pad2(d)


_ISO = jsre(r'^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ][\d:.]+(?:Z|[+-]\d\d:?\d\d)?)?$')
_COMPACT = jsre(r'^(\d{4})(\d{2})(\d{2})(?:T\d{4,6}Z?)?$')
_YMD_SLASH = jsre(r'^(\d{4})\/(\d{1,2})\/(\d{1,2})$')
_DMY = jsre(r'^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2}|\d{4})(?:\s+[\d:]+(?:\s*[ap]m)?)?$', 'i')
_ORDINAL = jsre(r'(\d)(st|nd|rd|th)\b')
_WS_RUN = jsre(r'\s+')
_DAY_NAME = jsre(r'^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s+')
_D_MON_Y = jsre(r'^(\d{1,2})[\s\-]([a-z]{3,9})\.?[\s\-](\d{2,4})$')
_MON_D_Y = jsre(r'^([a-z]{3,9})\.?\s(\d{1,2})\s(\d{4})$')
_SERIAL = jsre(r'^(\d{5})(\.\d+)?$')


def month_number(word):
    """MONTHS[w.slice(0, 4)] || MONTHS[w.slice(0, 3)]"""
    return MONTHS.get(word[:4]) or MONTHS.get(word[:3])


def parse_date(v, prefer=None):
    """Read a date as people and payroll systems write it. Returns ISO or None."""
    if v is None:
        return None
    s = clean(v)
    if not s:
        return None
    m = _ISO.search(s)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _COMPACT.search(s)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _YMD_SLASH.search(s)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _DMY.search(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if prefer == 'us' and a <= 12:
            return ymd(y, a, b)
        if b > 12 and a <= 12:
            return ymd(y, a, b)
        return ymd(y, b, a)
    t = s.lower().replace(',', ' ')
    t = js_trim(_WS_RUN.sub(' ', _ORDINAL.sub(r'\1', t)))
    t = _DAY_NAME.sub('', t, count=1)
    m = _D_MON_Y.search(t)
    if m:
        mo = month_number(m.group(2))
        if mo:
            return ymd(int(m.group(3)), mo, int(m.group(1)))
    m = _MON_D_Y.search(t)
    if m:
        mo2 = month_number(m.group(1))
        if mo2:
            return ymd(int(m.group(3)), mo2, int(m.group(2)))
    m = _SERIAL.search(s)
    if m:
        serial = int(m.group(1))
        if 30000 < serial < 70000:
            return (_dt.date(1899, 12, 30) + _dt.timedelta(days=serial)).isoformat()
    return None


def to_utc(iso):
    p = iso.split('-')
    return utc_ms(int(p[0]), int(p[1]) - 1, int(p[2]))


def add_days(iso, n):
    return ms_to_iso(to_utc(iso) + n * DAY_MS)


def days_between(a, b):
    diff = to_utc(b) - to_utc(a)
    return diff // DAY_MS if diff % DAY_MS == 0 else js_round(diff / DAY_MS)


def add_months(iso, n):
    p = iso.split('-')
    y, m, d = int(p[0]), int(p[1]) - 1 + n, int(p[2])
    y += m // 12
    m = ((m % 12) + 12) % 12
    dim = days_in_month(y, m + 1)
    return S(y) + '-' + pad2(m + 1) + '-' + pad2(min(d, dim))


def dow(iso):
    """Day of the week, 0 = Sunday, as getUTCDay() gives it."""
    ms = to_utc(iso)
    return (_dt.date.fromordinal(_EPOCH_ORD + ms // DAY_MS).weekday() + 1) % 7


def nice_date(iso, long=False, year=True, day=False):
    """'2026-11-25' -> '25 Nov 2026'."""
    if not iso:
        return ''
    p = iso.split('-')
    s = S(int(p[2])) + ' ' + MON[int(p[1]) - 1][:12 if long else 3]
    if year:
        s += ' ' + p[0]
    if day:
        s = DOW[dow(iso)][:3] + ' ' + s
    return s


def tax_year_key(iso):
    """Tax year of a date: the year starting on 6 April, as '2026-27'."""
    if not iso:
        return None
    y = int(iso[:4])
    sy = y if iso >= S(y) + '-04-06' else y - 1
    return S(sy) + '-' + pad2((sy + 1) % 100)


def year_start(key):
    return key[:4] + '-04-06'


def year_end(key):
    return S(int(key[:4]) + 1) + '-04-05'


def tax_week(iso):
    d = days_between(year_start(tax_year_key(iso)), iso)
    return min(d // 7 + 1, 54)


def tax_month(iso):
    m, d = int(iso[5:7]), int(iso[8:10])
    idx = (m - 4 + 12) % 12
    if d < 6:
        idx = (idx + 11) % 12
    return idx + 1


def period_for(freq, iso):
    """The period number payroll uses for a pay date and frequency."""
    return tax_month(iso) if freq == 'monthly' else tax_week(iso)


def age_on(dob, iso):
    if not dob or not iso:
        return None
    a = int(iso[:4]) - int(dob[:4])
    if iso[5:] < dob[5:]:
        a -= 1
    return a


def _last_sunday_ms(y, mon0):
    last = utc_ms(y, mon0 + 1, 0)
    return last - dow(ms_to_iso(last)) * DAY_MS


def uk_offset_minutes(utc):
    """British Summer Time runs from 01:00 UTC on the last Sunday in March to
    01:00 UTC on the last Sunday in October."""
    y = ms_to_datetime(utc).year
    s = _last_sunday_ms(y, 2) + 3600000
    e = _last_sunday_ms(y, 9) + 3600000
    return 60 if s <= utc < e else 0
