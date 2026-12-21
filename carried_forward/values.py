"""Reading the small things on a statement: amounts (with their CR, DR, D and
OD marks, brackets, trailing minus signs, pound signs, and thousands grouped
as in 1,234.56, 1.234,56 or 1 234,56), dates in all the ways banks print
them, and the period a statement covers. Money is kept in whole pence
throughout so nothing drifts.
"""

from .jscompat import js_round, jsre, lower, squash, test, trim, upper

MONTH_NAMES = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']
MONTH_RE = ('(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?'
            '|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)')


def month_index(s):
    m = lower(s[:3])
    return MONTH_NAMES.index(m) if m in MONTH_NAMES else -1


MINUS = '[-\\u2212\\u2013]'
AMOUNT_UK = jsre('^(\\()?\\s*(' + MINUS + ')?\\s*(?:[\\u00a3$\\u20ac]|GBP|EUR|USD)?\\s*(' + MINUS
                 + ')?\\s*(\\d{1,3}(?:,\\d{3})+|\\d+)\\.(\\d{2})\\s*(' + MINUS
                 + ')?\\s*(\\))?\\s*(CR|DR|OD|D|C)?\\.?$', 'i')
AMOUNT_EU = jsre('^(\\()?\\s*(' + MINUS + ')?\\s*(?:[\\u00a3$\\u20ac]|GBP|EUR|USD)?\\s*(' + MINUS
                 + ')?\\s*(\\d{1,3}(?:[.\\s\\u00a0]\\d{3})+|\\d+),(\\d{2})\\s*(' + MINUS
                 + ')?\\s*(\\))?\\s*(CR|DR|OD|D|C)?\\.?$', 'i')
_DIGIT = jsre('\\d')
_NOT_DIGIT = jsre('[^0-9]')


def parse_amount(s, style='uk'):
    """Parses one amount. Returns {'pence', 'neg', 'mark'} or None. pence is
    the size; neg is True for a minus sign or brackets; mark is CR, DR or ''
    (D and OD count as DR, C as CR)."""
    if not s:
        return None
    s = trim(squash(s))
    if not test(_DIGIT, s) or len(s) > 32:
        return None
    m = (AMOUNT_EU if style == 'eu' else AMOUNT_UK).search(s)
    if not m:
        return None
    if m.group(1) and not m.group(7):
        return None
    whole = int(_NOT_DIGIT.sub('', m.group(4)))
    if whole > 9999999999:
        return None
    pence = whole * 100 + int(m.group(5))
    mark = upper(m.group(8) or '')
    if mark in ('D', 'OD'):
        mark = 'DR'
    if mark == 'C':
        mark = 'CR'
    return {'pence': pence, 'neg': bool(m.group(1) or m.group(2) or m.group(3) or m.group(6)), 'mark': mark}


_MARK_AT_END = jsre('\\s*(CR|DR|D|OD)$', 'i')
_SIGNS_AT_EDGES = jsre('^[(\\-\\u2212\\u00a3$\\u20ac]+|[)\\-\\u2212]+$')
_UK_SHAPE = jsre('^\\d{1,3}(,\\d{3})*\\.\\d{2}$|^\\d+\\.\\d{2}$')
_EU_SHAPE = jsre('^\\d{1,3}([. \\u00a0\\u202f]\\d{3})*,\\d{2}$|^\\d+,\\d{2}$')


def decimal_style(texts):
    """Which decimal style a document uses: 'uk' (1,234.56) or 'eu' (1.234,56),
    counting only words shaped like a whole amount (so dates such as
    01.09.2026 do not count)."""
    uk = eu = 0
    for t0 in texts:
        t = _SIGNS_AT_EDGES.sub('', _MARK_AT_END.sub('', t0, count=1))
        if test(_UK_SHAPE, t):
            uk += 1
        elif test(_EU_SHAPE, t):
            eu += 1
    return 'eu' if eu > uk * 2 and eu > 3 else 'uk'


_THOUSANDS = jsre('\\B(?=(\\d{3})+(?!\\d))')


def money(pence, plain=False, plus=False):
    """Formats pence with thousands commas: -1,234.56."""
    neg = pence < 0
    p = abs(js_round(pence))
    p = int(p)
    whole = str(p // 100)
    if not plain:
        whole = _THOUSANDS.sub(',', whole)
    s = whole + '.' + str(p % 100).rjust(2, '0')
    if neg:
        return '-' + s
    return ('+' if plus and p else '') + s


# ---- dates ------------------------------------------------------------------------

def yr(s):
    n = int(s)
    if len(s) == 4:
        return n
    return 1900 + n if n > 70 else 2000 + n


DATE_PATTERNS = [
    # 01 Sep, 1 Sept 2026, 01-Sep-26, 01SEP26, 1st September 2026
    (jsre('^(\\d{1,2})(?:st|nd|rd|th)?[\\s\\-./]*' + MONTH_RE + '\\.?(?:[\\s\\-./,]*(\\d{4}|\\d{2}))?$', 'i'),
     lambda m: {'d': int(m.group(1)), 'm': month_index(m.group(2)) + 1, 'y': yr(m.group(3)) if m.group(3) else None}),
    # Sep 01, September 1 2026, Sep 1, 2026
    (jsre('^' + MONTH_RE + '\\.?[\\s\\-./]*(\\d{1,2})(?:st|nd|rd|th)?(?:[\\s,]+(\\d{4}))?$', 'i'),
     lambda m: {'d': int(m.group(2)), 'm': month_index(m.group(1)) + 1, 'y': int(m.group(3)) if m.group(3) else None}),
    # 2026-09-01
    (jsre('^(\\d{4})[-./](\\d{1,2})[-./](\\d{1,2})$'),
     lambda m: {'d': int(m.group(3)), 'm': int(m.group(2)), 'y': int(m.group(1))}),
    # 01/09/2026, 1.9.26, 01-09-26
    (jsre('^(\\d{1,2})[/.\\-](\\d{1,2})[/.\\-](\\d{4}|\\d{2})$'),
     lambda m: {'a': int(m.group(1)), 'b': int(m.group(2)), 'y': yr(m.group(3)), 'numeric': True}),
    # 01/09 (no year)
    (jsre('^(\\d{1,2})[/.](\\d{1,2})$'),
     lambda m: {'a': int(m.group(1)), 'b': int(m.group(2)), 'y': None, 'numeric': True}),
]


def parse_date(s, order='dmy'):
    """Parses a date cell. order is 'dmy' (UK, the default) or 'mdy' for
    numeric dates. Returns {'d', 'm', 'y'} with y possibly None, or None."""
    if not s:
        return None
    s = squash(trim(s))
    if len(s) > 24:
        return None
    for regex, build in DATE_PATTERNS:
        m = regex.search(s)
        if not m:
            continue
        r = build(m)
        if r.get('numeric'):
            dmy = order != 'mdy'
            r['d'] = r['a'] if dmy else r['b']
            r['m'] = r['b'] if dmy else r['a']
        if r['m'] < 1 or r['m'] > 12 or r['d'] < 1 or r['d'] > 31:
            return None
        return {'d': r['d'], 'm': r['m'], 'y': r['y']}
    return None


_NUMERIC_DATE = jsre('^(\\d{1,2})[/.\\-](\\d{1,2})(?:[/.\\-]\\d{2,4})?$')


def date_order(texts):
    """Decides between day-first and month-first for numeric dates."""
    dmy = mdy = 0
    for t in texts:
        m = _NUMERIC_DATE.search(trim(t))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b <= 12:
            dmy += 1
        if b > 12 and a <= 12:
            mdy += 1
    return 'mdy' if mdy > dmy else 'dmy'


def iso(y, m, d):
    return str(y).rjust(4, '0') + '-' + str(m).rjust(2, '0') + '-' + str(d).rjust(2, '0')


def _days_from_civil(y, m, d):
    y -= m <= 2
    era = (y if y >= 0 else y - 399) // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return y + (m <= 2), m, d


def utc_day(y, m0, d):
    """Date.UTC(y, m0, d) in days: months and days may run over, and years 0
    to 99 mean 1900 to 1999, as in JavaScript."""
    if 0 <= y <= 99:
        y += 1900
    y += m0 // 12
    m0 %= 12
    return _days_from_civil(y, m0 + 1, 1) + d - 1


_ISO_START = jsre('^(\\d{4})-(\\d{2})-(\\d{2})')


def day_number(s):
    """Days since 1 January 1970 for an ISO date, or None."""
    m = _ISO_START.search(s or '')
    if not m:
        return None
    return utc_day(int(m.group(1)), int(m.group(2)) - 1, int(m.group(3)))


def from_day_number(n):
    y, m, d = _civil_from_days(n)
    return iso(y, m, d)


def valid_date(y, m, d):
    yy, mm, dd = _civil_from_days(utc_day(y, m - 1, d))
    return yy == y and mm == m and dd == d


LONG_DATE = ('(\\d{1,2}(?:st|nd|rd|th)?\\s+' + MONTH_RE + '\\.?(?:,?\\s+\\d{4})?|' + MONTH_RE
             + '\\.?\\s+\\d{1,2}(?:st|nd|rd|th)?,?(?:\\s+\\d{4})?'
             + '|\\d{1,2}[/.\\-]\\d{1,2}[/.\\-]\\d{2,4}|\\d{4}-\\d{2}-\\d{2})')
_RANGE = jsre('(?:from\\s+|period[:\\s]+|between\\s+)?' + LONG_DATE + '\\s*(?:to|until|-|\\u2013|and)\\s*'
              + LONG_DATE, 'i')
_SINGLE = jsre('(?:statement date|statement as at|as at|date of statement|statement issued|closing date)[:\\s]+'
               + LONG_DATE, 'i')


def find_period(t, order='dmy'):
    """Finds the period a statement covers in its words. Returns {'start',
    'end', 'how'} with ISO dates, or None."""
    t = squash(t)
    found = []
    for m in _RANGE.finditer(t):
        a = parse_date(m.group(1).replace(',', ''), order)
        b = parse_date(m.group(4).replace(',', ''), order)
        if not a or not b:
            continue
        if b['y'] is None:
            continue
        if a['y'] is None:
            a['y'] = b['y'] - 1 if (a['m'] > b['m'] or (a['m'] == b['m'] and a['d'] > b['d'])) else b['y']
        if not valid_date(a['y'], a['m'], a['d']) or not valid_date(b['y'], b['m'], b['d']):
            continue
        s = iso(a['y'], a['m'], a['d'])
        e = iso(b['y'], b['m'], b['d'])
        span = day_number(e) - day_number(s)
        if span < 0 or span > 400:
            continue
        found.append({'start': s, 'end': e, 'how': 'range', 'span': span})
    if found:
        return found[0]
    m = _SINGLE.search(t)
    if m:
        b = parse_date(m.group(1).replace(',', ''), order)
        if b and b['y'] is not None and valid_date(b['y'], b['m'], b['d']):
            return {'start': None, 'end': iso(b['y'], b['m'], b['d']), 'how': 'statement date'}
    return None


def place_year(p, period, anchor):
    """Gives a year to a row date that was printed without one, using the
    statement period (or the latest date seen) as the anchor."""
    if p['y'] is not None:
        return p['y']
    end = period['end'] if period and period.get('end') else anchor
    if not end:
        return None
    ey = int(end[:4])
    end_n = day_number(end)
    for y in (ey, ey - 1, ey + 1):
        if not valid_date(y, p['m'], p['d']):
            continue
        n = day_number(iso(y, p['m'], p['d']))
        start_n = day_number(period['start']) if period and period.get('start') else end_n - 62
        if start_n - 40 <= n <= end_n + 10:
            return y
    return ey
