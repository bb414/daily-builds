"""The Order day model, ported from the browser app's JavaScript (src/model/01 to 04).

Every function here mirrors one in the JavaScript model, under the same name in
snake_case, and gives the same answers to the last digit: the same numbers, the
same sentences and the same exported files. The dictionaries use the same keys as
the JavaScript objects, so a result can be checked against the app field by field.

Where JavaScript behaves differently from Python (rounding halves, writing numbers
as text, regular expressions, white space, truthiness), the helpers in the first
section reproduce the JavaScript behaviour, and the rest of the port uses them.
"""

import json
import math
import re
import struct
from decimal import ROUND_HALF_UP, Decimal
from functools import cmp_to_key

# ---------------------------------------------------------------------------
# JavaScript behaviour the port has to reproduce.
# ---------------------------------------------------------------------------

# The characters JavaScript's String.prototype.trim and the regex class \s treat as
# white space. Python's str.strip and \s use a slightly different set (they leave
# U+FEFF but take U+001C to U+001F and U+0085).
JS_SPACE = ('\t\n\x0b\x0c\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009'
            '\u200a\u2028\u2029\u202f\u205f\u3000\ufeff')
_SPACE_CLASS = '\\t\\n\\x0b\\x0c\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff'
# JavaScript's . matches anything but a line terminator.
_JS_DOT = '[^\\n\\r\\u2028\\u2029]'


def js_re(source, flags=''):
    """Compile a JavaScript regular expression (its source as written in the app).

    \\s becomes JavaScript's white space class, . stops at line terminators as it
    does in JavaScript, and $ means the very end of the text (in Python $ also
    matches before a final newline). \\d, \\w and \\b match ASCII only, and the i
    flag folds ASCII letters only, as they do in JavaScript without the u flag.
    The g flag is honoured by the caller (sub for every match, count=1 for one).
    """
    out = []
    in_class = False
    i = 0
    while i < len(source):
        ch = source[i]
        if ch == '\\':
            nxt = source[i + 1]
            if nxt == 's':
                out.append(_SPACE_CLASS if in_class else '[' + _SPACE_CLASS + ']')
            else:
                out.append(ch + nxt)
            i += 2
            continue
        if in_class:
            if ch == ']':
                in_class = False
            out.append(ch)
        elif ch == '[':
            in_class = True
            out.append(ch)
        elif ch == '$':
            out.append('\\Z')
        elif ch == '.':
            out.append(_JS_DOT)
        else:
            out.append(ch)
        i += 1
    return re.compile(''.join(out), re.ASCII | (re.IGNORECASE if 'i' in flags else 0))


def js_trim(s):
    """String.prototype.trim."""
    return s.strip(JS_SPACE)


def js_truthy(v):
    """JavaScript truthiness: 0, NaN, '', null and false are false; lists and objects are true."""
    if v is None or v is False:
        return False
    if isinstance(v, (list, dict)):
        return True
    if isinstance(v, float) and v != v:
        return False
    return bool(v)


def js_is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def js_str(x):
    """A number written as JavaScript's String(x) writes it.

    Whole numbers have no ".0" (3.0 is "3"), other numbers use the shortest digits
    that read back to the same value (0.1 + 0.2 is "0.30000000000000004"), and very
    small or very large numbers use JavaScript's exponent form ("1e-7", "1e+21").
    """
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
        return str(x)
    if x != x:
        return 'NaN'
    if x in (math.inf, -math.inf):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 2 ** 53:
        return str(int(x))
    r = repr(x)
    sign = ''
    if r[0] == '-':
        sign, r = '-', r[1:]
    mant, _, exp = r.partition('e')
    ip, _, fp = mant.partition('.')
    all_digits = ip + fp
    digits = all_digits.lstrip('0')
    # the value is 0.<digits> times 10 to the power n
    n = len(ip) - (len(all_digits) - len(digits)) + (int(exp) if exp else 0)
    digits = digits.rstrip('0')
    k = len(digits)
    if k <= n <= 21:
        out = digits + '0' * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        out = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))
    return sign + out


def js_string(v):
    """String(v) for the values the model handles."""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, bool) or js_is_number(v):
        return js_str(v)
    if isinstance(v, list):
        return ','.join('' if x is None else js_string(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def js_round(x):
    """Math.round: halves go up, towards +infinity (Math.round(-2.5) is -2).

    Python's round() sends halves to the even neighbour, so it cannot be used.
    floor(x + 0.5) is close but wrong for 0.49999999999999994, so the half is
    measured from the floor instead, which is exact.
    """
    if isinstance(x, int):
        return x
    if not _small_enough_to_round(x):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def _small_enough_to_round(x):
    """False for NaN, the infinities and numbers of 2**52 or more, which are whole already.

    Those are returned as they are, so they stay floats and are written as JavaScript
    writes them ("1e+21", not the exact digits of a Python int).
    """
    return math.isfinite(x) and abs(x) < 4503599627370496.0


def js_max(a, b):
    """Math.max(a, b): NaN if either is NaN (Python's max would quietly pick the other)."""
    if a != a or b != b:
        return math.nan
    if b > a or (a == 0 and b == 0 and math.copysign(1, a) < 0):
        return b
    return a


def js_min(a, b):
    """Math.min(a, b): NaN if either is NaN."""
    if a != a or b != b:
        return math.nan
    if b < a or (a == 0 and b == 0 and math.copysign(1, b) < 0):
        return b
    return a


def js_sqrt(x):
    """Math.sqrt: NaN for a negative number, where Python's math.sqrt raises an error."""
    return math.nan if x < 0 else math.sqrt(x)


# Math.exp in V8 is fdlibm's exp (FreeBSD msun e_exp.c). The C library's exp, which
# Python's math.exp uses, is more often correctly rounded, so the two can differ in the
# last bit. This is the fdlibm algorithm step for step, in the same double arithmetic.
_EXP_HALF = (0.5, -0.5)
_EXP_O_THRESHOLD = 7.09782712893383973096e+02
_EXP_U_THRESHOLD = -7.45133219101941108420e+02
_EXP_LN2_HI = (6.93147180369123816490e-01, -6.93147180369123816490e-01)
_EXP_LN2_LO = (1.90821492927058770002e-10, -1.90821492927058770002e-10)
_EXP_INV_LN2 = 1.44269504088896338700e+00
_EXP_P1 = 1.66666666666666019037e-01
_EXP_P2 = -2.77777777770155933842e-03
_EXP_P3 = 6.61375632143793436117e-05
_EXP_P4 = -1.65339022054652515390e-06
_EXP_P5 = 4.13813679705723846039e-08
_EXP_E = 2.718281828459045


def js_exp(x):
    """Math.exp as V8 works it out, to the last bit."""
    if x != x:
        return x
    hx = struct.unpack('<Q', struct.pack('<d', x))[0] >> 32
    xsb = (hx >> 31) & 1  # sign bit of x
    hx &= 0x7fffffff  # high word of |x|
    # non-finite and very large arguments
    if hx >= 0x40862E42:
        if hx >= 0x7ff00000:
            return x if xsb == 0 else 0.0  # exp(+-inf) = inf, 0
        if x > _EXP_O_THRESHOLD:
            return math.inf
        if x < _EXP_U_THRESHOLD:
            return 0.0
    # argument reduction
    hi = 0.0
    lo = 0.0
    k = 0
    if hx > 0x3FD62E42:  # |x| > 0.5 ln2
        if hx < 0x3FF0A2B2:  # and |x| < 1.5 ln2
            if x == 1.0:
                return _EXP_E  # V8 returns e itself here
            hi = x - _EXP_LN2_HI[xsb]
            lo = _EXP_LN2_LO[xsb]
            k = 1 - xsb - xsb
        else:
            k = int(_EXP_INV_LN2 * x + _EXP_HALF[xsb])  # truncated towards zero, as a C cast is
            t = float(k)
            hi = x - t * _EXP_LN2_HI[0]  # t * ln2 hi is exact here
            lo = t * _EXP_LN2_LO[0]
        x = hi - lo
    elif hx < 0x3e300000:  # |x| < 2**-28
        return 1.0 + x
    # x is now in the primary range
    t = x * x
    c = x - t * (_EXP_P1 + t * (_EXP_P2 + t * (_EXP_P3 + t * (_EXP_P4 + t * _EXP_P5))))
    if k == 0:
        return 1.0 - ((x * c) / (c - 2.0) - x)
    y = 1.0 - ((lo - (x * c) / (2.0 - c)) - hi)
    if k >= -1021:
        if k == 1024:
            return y * 2.0 * 8.988465674311579539e307  # 2**1023
        return y * math.ldexp(1.0, k)
    return y * math.ldexp(1.0, k + 1000) * 9.33263618503218878990e-302  # 2**-1000


def js_floor(x):
    """Math.floor, passing NaN and infinities through instead of raising an error."""
    return math.floor(x) if isinstance(x, int) or _small_enough_to_round(x) else x


def js_ceil(x):
    """Math.ceil, passing NaN and infinities through instead of raising an error."""
    return math.ceil(x) if isinstance(x, int) or _small_enough_to_round(x) else x


def to_fixed1(x):
    """Number.prototype.toFixed(1).

    The model only uses it on values already rounded to one place with js_round, so no
    half-way case reaches it; even so it follows the specification: the exact value,
    halves away from zero, -0 as "0.0", and String(x) from 1e21 up.
    """
    if not math.isfinite(x) or abs(x) >= 1e21:
        return js_str(x)
    sign = '-' if x < 0 else ''
    return sign + str(Decimal(abs(x)).quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


_FLOAT_PREFIX = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)', re.ASCII)


def js_parse_float(s):
    """parseFloat: the longest number at the start of the text ("12.3,4" is 12.3), else NaN."""
    m = _FLOAT_PREFIX.match(js_string(s).lstrip(JS_SPACE))
    if not m:
        return math.nan
    t = m.group(0)
    if t.endswith('Infinity'):
        return -math.inf if t[0] == '-' else math.inf
    return float(t)


_NUMBER_TEXT = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?', re.ASCII)


def js_num(v):
    """Unary plus: +v as JavaScript converts a value to a number."""
    if v is None:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if js_is_number(v):
        return v
    if isinstance(v, list):
        return js_num(js_string(v))
    if isinstance(v, str):
        t = js_trim(v)
        if t == '':
            return 0
        if t in ('Infinity', '+Infinity'):
            return math.inf
        if t == '-Infinity':
            return -math.inf
        for prefix, base in (('0x', 16), ('0o', 8), ('0b', 2)):
            if t[:2].lower() == prefix:
                try:
                    return int(t[2:], base)
                except ValueError:
                    return math.nan
        if _NUMBER_TEXT.fullmatch(t):
            return float(t)
    return math.nan


def js_is_integer(n):
    """Number.isInteger: true for 3 and for 3.0."""
    if isinstance(n, bool):
        return False
    if isinstance(n, int):
        return True
    return isinstance(n, float) and math.isfinite(n) and n.is_integer()


_ARRAY_INDEX = re.compile(r'(?:0|[1-9][0-9]*)\Z', re.ASCII)


def js_keys(obj):
    """Object.keys order: whole-number keys in ascending order, then the rest as added."""
    ints = []
    rest = []
    for k in obj:
        sk = k if isinstance(k, str) else js_string(k)
        if _ARRAY_INDEX.match(sk) and int(sk) < 4294967295:
            ints.append(k)
        else:
            rest.append(k)
    ints.sort(key=lambda k: int(k if isinstance(k, str) else js_string(k)))
    return ints + rest


def _utf16_units(s, limit):
    """The first `limit` UTF-16 code units of s, as JavaScript's charCodeAt sees them."""
    if not any(ord(c) > 0xffff for c in s[:limit]):
        return [ord(c) for c in s[:limit]]
    b = s[:limit].encode('utf-16-le', 'surrogatepass')[:2 * limit]
    return [b[i] | (b[i + 1] << 8) for i in range(0, len(b), 2)]


def js_prefix(s, n):
    """s.slice(0, n), counting UTF-16 code units as JavaScript does."""
    if not any(ord(c) > 0xffff for c in s[:n]):
        return s[:n]
    return s[:n].encode('utf-16-le', 'surrogatepass')[:2 * n].decode('utf-16-le', 'surrogatepass')


def _cmp(a, b):
    """(a < b ? -1 : a > b ? 1 : 0)"""
    return -1 if a < b else (1 if a > b else 0)


# ---------------------------------------------------------------------------
# Part 1: dates, numbers, text and CSV.
# Every date is held as a whole day number (days since 1 January 1970), so
# the arithmetic is exact and identical in the browser app.
# ---------------------------------------------------------------------------

VERSION = 1
WEEKDAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
WD_SHORT = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September',
          'October', 'November', 'December']
MONTH_KEYS = {
    'jan': 1, 'january': 1, 'feb': 2, 'february': 2, 'mar': 3, 'march': 3, 'apr': 4, 'april': 4, 'may': 5,
    'jun': 6, 'june': 6, 'jul': 7, 'july': 7, 'aug': 8, 'august': 8, 'sep': 9, 'sept': 9, 'september': 9,
    'oct': 10, 'october': 10, 'nov': 11, 'november': 11, 'dec': 12, 'december': 12,
}
# ln(1000): a run of no sales is treated as a stock-out when chance alone would give it
# less than 1 time in 1,000 (expected sales over the run above 6.9).
LN1000 = 6.907755278982137


def floor_div(a, b):
    """Math.floor(a / b); for whole day numbers this is Python's a // b, negatives included."""
    return a // b


def day_number(y, m, d):
    yy = y - (1 if m <= 2 else 0)
    era = floor_div(yy, 400)
    yoe = yy - era * 400
    doy = floor_div(153 * (m + (-3 if m > 2 else 9)) + 2, 5) + d - 1
    doe = yoe * 365 + floor_div(yoe, 4) - floor_div(yoe, 100) + doy
    return era * 146097 + doe - 719468


def civil(z):
    zz = z + 719468
    era = floor_div(zz, 146097)
    doe = zz - era * 146097
    yoe = floor_div(doe - floor_div(doe, 1460) + floor_div(doe, 36524) - floor_div(doe, 146096), 365)
    doy = doe - (365 * yoe + floor_div(yoe, 4) - floor_div(yoe, 100))
    mp = floor_div(5 * doy + 2, 153)
    d = doy - floor_div(153 * mp + 2, 5) + 1
    m = mp + (3 if mp < 10 else -9)
    return {'y': yoe + era * 400 + (1 if m <= 2 else 0), 'm': m, 'd': d}


def valid_day(y, m, d):
    if not (1900 <= y <= 2200 and 1 <= m <= 12 and 1 <= d <= 31):
        return None
    z = day_number(y, m, d)
    c = civil(z)
    return z if c['y'] == y and c['m'] == m and c['d'] == d else None


def weekday(z):  # 0 = Sunday
    return ((z % 7) + 7 + 4) % 7


def pad2(n):
    return ('0' if n < 10 else '') + js_str(n)


def iso_day(z):
    c = civil(z)
    return js_str(c['y']) + '-' + pad2(c['m']) + '-' + pad2(c['d'])


def uk_day(z):
    c = civil(z)
    return pad2(c['d']) + '/' + pad2(c['m']) + '/' + js_str(c['y'])


def long_day(z):  # Thursday 3 December 2026
    c = civil(z)
    return WEEKDAYS[weekday(z)] + ' ' + js_str(c['d']) + ' ' + MONTHS[c['m'] - 1] + ' ' + js_str(c['y'])


def short_day(z):  # Thu 3 Dec
    c = civil(z)
    return WD_SHORT[weekday(z)] + ' ' + js_str(c['d']) + ' ' + MONTHS[c['m'] - 1][:3]


_ISO_DAY = js_re(r'^(\d{4})-(\d{2})-(\d{2})$')


def parse_iso_day(s):
    m = _ISO_DAY.search(js_trim(js_string(s) if js_truthy(s) else ''))
    return valid_day(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


# ----- dates in files -------------------------------------------------------

_SERIAL = js_re(r'^\d{5}(\.\d+)?$')
_TIME_PART = js_re(r'[T ]\d{1,2}:\d{2}(:\d{2}(\.\d+)?)?\s*(z|utc|gmt|[ap]m)?\s*([+-]\d{2}:?\d{2})?$', 'i')
_SPACES = js_re(r'\s+', 'g')
_YMD = js_re(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$')
_XY_YEAR = js_re(r'^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$')
_DAY_NAME = js_re(r'^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*\.?\s+', 'i')
_XY = js_re(r'^(\d{1,2})[-/.](\d{1,2})$')
_D_MONTH = js_re(r'^(\d{1,2})(st|nd|rd|th)?[\s\-/.]+([a-z]{3,9})\.?([\s\-/.]+(\d{2}|\d{4}))?$', 'i')
_MONTH_D = js_re(r'^([a-z]{3,9})\.?[\s\-/.]+(\d{1,2})(st|nd|rd|th)?([\s\-/.]+(\d{2}|\d{4}))?$', 'i')


# Split a date cell into its parts without deciding the day/month order yet.
def date_parts(raw):
    s = js_trim('' if raw is None else js_string(raw))
    if not s:
        return None
    # Excel serial numbers (from spreadsheets saved without a date format).
    if _SERIAL.search(s):
        n = math.floor(js_parse_float(s))
        if 30000 <= n <= 80000:
            return {'kind': 'serial', 'z': n - 25569}
        return None
    # Drop a time and anything after it: 2026-11-03T14:22:05Z, 03/11/2026 14:22, 2026-11-03 14:22:05 +0000
    s = js_trim(_TIME_PART.sub('', s, count=1))
    s = js_trim(_SPACES.sub(' ', s.replace(',', ' ')))
    m = _YMD.search(s)
    if m:
        return {'kind': 'ymd', 'y': int(m.group(1)), 'a': int(m.group(2)), 'b': int(m.group(3))}
    m = _XY_YEAR.search(s)
    if m:
        return {'kind': 'xy', 'a': int(m.group(1)), 'b': int(m.group(2)), 'y': full_year(int(m.group(3)), len(m.group(3)))}
    # Day names are dropped: "Thu 03/11/2026", "Tuesday 3 November 2026".
    s = _DAY_NAME.sub('', s, count=1)
    m = _XY_YEAR.search(s)
    if m:
        return {'kind': 'xy', 'a': int(m.group(1)), 'b': int(m.group(2)), 'y': full_year(int(m.group(3)), len(m.group(3)))}
    m = _XY.search(s)
    if m:
        return {'kind': 'xy', 'a': int(m.group(1)), 'b': int(m.group(2)), 'y': None}
    # 3 Nov 2026, 3-Nov-26, 3rd November
    m = _D_MONTH.search(s)
    if m and MONTH_KEYS.get(m.group(3).lower()):
        return {'kind': 'dmy', 'd': int(m.group(1)), 'm': MONTH_KEYS[m.group(3).lower()],
                'y': full_year(int(m.group(5)), len(m.group(5))) if m.group(5) else None}
    # Nov 3 2026, November 3rd
    m = _MONTH_D.search(s)
    if m and MONTH_KEYS.get(m.group(1).lower()):
        return {'kind': 'dmy', 'd': int(m.group(2)), 'm': MONTH_KEYS[m.group(1).lower()],
                'y': full_year(int(m.group(5)), len(m.group(5))) if m.group(5) else None}
    return None


def full_year(y, digits):
    if digits == 4:
        return y
    return 2000 + y if y < 70 else 1900 + y


# Decide whether numeric dates in a column are day-first or month-first.
def date_order_for(values):
    day_first = 0
    month_first = 0
    ambiguous = 0
    for v in values:
        p = date_parts(v)
        if not p or p['kind'] != 'xy':
            continue
        if p['a'] > 12 and p['b'] <= 12:
            day_first += 1
        elif p['b'] > 12 and p['a'] <= 12:
            month_first += 1
        else:
            ambiguous += 1
    if month_first > 0 and day_first == 0:
        return {'order': 'mdy', 'note': 'Dates read month first (US order), because some have a month above 12 otherwise.'}
    if day_first == 0 and month_first == 0 and ambiguous > 0:
        return {'order': 'dmy', 'note': 'Dates like 03/11/2026 read day first (UK order): 3 November.'}
    return {'order': 'dmy', 'note': ''}


# Turn a date cell into a day number. year_hint fills in dates written without a year.
def parse_date(raw, order, year_hint=None):
    p = date_parts(raw)
    if not p:
        return None
    if p['kind'] == 'serial':
        return p['z']
    if p['kind'] == 'ymd':
        return valid_day(p['y'], p['a'], p['b'])
    y = p['y']
    if p['kind'] == 'dmy':
        mo, d = p['m'], p['d']
    elif order == 'mdy':
        mo, d = p['a'], p['b']
    else:
        d, mo = p['a'], p['b']
    if y is None:
        if year_hint is None:
            return None
        # the most recent such date on or before the hint day
        hc = civil(year_hint)
        y = hc['y']
        z = valid_day(y, mo, d)
        if z is not None and z > year_hint:
            y -= 1
    return valid_day(y, mo, d)


# ----- numbers --------------------------------------------------------------

WORD_NUMBERS = {'zero': 0, 'none': 0, 'nil': 0, 'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6,
                'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'eleven': 11, 'twelve': 12, 'dozen': 12}

_BRACKETED = js_re(r'^\(.*\)$')
_DASHES = js_re('[\u2212\u2012\u2013]', 'g')
_CURRENCY_BEFORE = js_re(r'^(gbp|sgd|usd|eur|s\$|us\$)\s*', 'i')
_CURRENCY_AFTER = js_re(r'\s*(gbp|sgd|usd|eur)$', 'i')
_CURRENCY_SIGNS = js_re('[\u00a3$\u20ac\u00a5]', 'g')
_QTY_WORDS = js_re(r'^(?:x\s*)?(\d+(?:[.,]\d+)?)\s*(?:x\s*\d+(?:[.,]\d+)?|x|units?|pcs?|pieces?|items?|each|ea|cases?|packs?|bags?|kg|g)?$', 'i')
_PACK_OF = js_re(r'^(?:pack|case|box)\s+of\s+(\d+)$', 'i')
_THREE_AFTER_POINT = js_re(r'[.,]\d{3}')
_NUMBER_CHARS = js_re(r'^[0-9.,]+$')
_A_DIGIT = js_re(r'[0-9]')
_COMMA_THOUSANDS = js_re(r'^\d{1,3}(,\d{3})+$')
_COMMA_DECIMAL_2 = js_re(r'^\d+,\d{1,2}$')
_COMMA_DECIMAL = js_re(r'^\d+,\d+$')
_DOT_THOUSANDS = js_re(r'^\d{1,3}(\.\d{3}){2,}$')
_DOT_DECIMAL = js_re(r'^\d*\.\d+$|^\d+\.$')


# Parse a number written the way people write them in spreadsheets:
# "£1,234.50", "1.234,50", "(3)", "-2", "12 x 1", "x6", "6x", "1 234".
def parse_number(raw):
    if raw is None:
        return None
    if js_is_number(raw):
        return raw if math.isfinite(raw) else None
    s = js_trim(js_string(raw))
    if not s:
        return None
    neg = False
    if _BRACKETED.search(s):
        neg = True
        s = js_trim(s[1:-1])
    s = _DASHES.sub('-', s)
    s = _CURRENCY_AFTER.sub('', _CURRENCY_BEFORE.sub('', s, count=1), count=1)
    s = js_trim(_CURRENCY_SIGNS.sub('', s))
    if s.startswith('-'):
        neg = not neg
        s = js_trim(s[1:])
    if s.endswith('-'):
        neg = not neg
        s = js_trim(s[:-1])
    # "12 x 1", "12x", "x12", "pack of 12", "12 units", "6 cases"
    m = _QTY_WORDS.search(s)
    if not m:
        m = _PACK_OF.search(s)
    if m and not _THREE_AFTER_POINT.search(m.group(1)):
        s = m.group(1)
    if WORD_NUMBERS.get(s.lower()) is not None:
        return None  # words are flagged, not guessed
    s = _SPACES.sub('', s)
    if not _NUMBER_CHARS.search(s) or not _A_DIGIT.search(s):
        return None
    last_dot = s.rfind('.')
    last_comma = s.rfind(',')
    if last_dot >= 0 and last_comma >= 0:
        if last_comma > last_dot:
            s = s.replace('.', '').replace(',', '.', 1)
        else:
            s = s.replace(',', '')
    elif last_comma >= 0:
        if _COMMA_THOUSANDS.search(s):
            s = s.replace(',', '')
        elif _COMMA_DECIMAL_2.search(s):
            s = s.replace(',', '.', 1)
        elif _COMMA_DECIMAL.search(s):
            s = s.replace(',', '.', 1)
        else:
            return None
    elif last_dot >= 0:
        if _DOT_THOUSANDS.search(s):
            s = s.replace('.', '')
        elif not _DOT_DECIMAL.search(s):
            return None
    n = js_parse_float(s)
    if not math.isfinite(n):
        return None
    return -n if neg else n


def word_number(raw):
    s = js_trim(js_string(raw) if js_truthy(raw) else '').lower()
    return WORD_NUMBERS[s] if WORD_NUMBERS.get(s) is not None else None


# Money as whole pence, so totals add up exactly.
def to_pence(x):
    return None if x is None else js_round(x * 100)


_THOUSANDS = js_re(r'\B(?=(\d{3})+(?!\d))', 'g')


def money(p, symbol=None):
    if p is None:
        return ''
    sym = '\u00a3' if symbol is None else symbol
    neg = p < 0
    a = abs(p)
    pounds = js_floor(a / 100)
    pence = a - pounds * 100
    with_commas = _THOUSANDS.sub(',', js_str(pounds))
    return ('-' if neg else '') + js_string(sym) + with_commas + '.' + pad2(pence)


def plain_money(p):  # 1234.50 for CSV files
    if p is None:
        return ''
    neg = p < 0
    a = abs(p)
    return ('-' if neg else '') + js_str(js_floor(a / 100)) + '.' + pad2(a % 100)


def round1(x):
    return js_round(x * 10) / 10


def round2(x):
    return js_round(x * 100) / 100


def fmt_units(x):  # whole numbers stay whole; fractions to one place
    if x is None:
        return ''
    r = js_round(x * 10) / 10
    return js_str(js_round(r)) if r == js_round(r) else to_fixed1(r)


def count(n):  # 3796 -> 3,796
    return _THOUSANDS.sub(',', js_str(n)) if js_is_integer(n) else js_str(n)


def plural(n, one, many=None):
    return count(n) + ' ' + (one if n == 1 else (many or one + 's'))


# ----- text -----------------------------------------------------------------

_NOT_HEADER_CHARS = js_re(r'[^a-z0-9%]+', 'g')


def norm_header(s):
    return js_trim(_NOT_HEADER_CHARS.sub(' ', ('' if s is None else js_string(s)).lower()))


STOP_WORDS = {'and', 'the', 'of', 'with', 'a', 'n', 'in', 'x'}
GENERIC_WORDS = {'bar', 'box', 'bag', 'pack', 'tin', 'jar', 'can', 'net', 'slice', 'bottle', 'tub',
                 'each', 'single', 'pcs', 'pc', 'piece', 'pieces', 'loose'}
EXPANSIONS = {'choc': 'chocolate', 'chocs': 'chocolates', 'mill': 'millionaires', 'millionaire': 'millionaires',
              'bisc': 'biscuit', 'biscs': 'biscuits', 'van': 'vanilla', 'straw': 'strawberry', 'rasp': 'raspberry',
              'pist': 'pistachio', 'ging': 'gingerbread', 'brownies': 'brownie', 'macaron': 'macarons',
              'lemon': 'lemons', 'bonbon': 'bonbons', 'humbug': 'humbugs', 'cube': 'cubes', 'drop': 'drops',
              'cane': 'canes', 'coin': 'coins', 'biscuits': 'biscuit'}

_QUOTES = js_re('[\'\u2019`]', 'g')
_NUMBER_UNIT = js_re(r'(\d+(?:\.\d+)?)\s*(kg|g|gr|grams?|ml|cl|l|litres?|oz)\b', 'g')
# letters beyond English (Czech, Chinese and so on) count as letters too
_NOT_TOKEN = js_re(r'[^a-z0-9.\u00c0-\u1fff\u2070-\uffff]+')
_SIZE = js_re(r'^\d+(\.\d+)?(kg|g|ml|cl|l|oz)$')


def _unit_joined(m):
    n, u = m.group(1), m.group(2)
    unit = 'g' if u.startswith('gr') else ('l' if u.startswith('litre') else u)
    return ' ' + n + unit + ' '


# Split a product name into its distinctive words and its size (150g, 330ml, 6).
def name_tokens(name):
    s = ('' if name is None else js_string(name)).lower()
    s = _QUOTES.sub('', s.replace('&', ' and ')).replace('+', ' and ')
    # join numbers to their units: "150 g" -> "150g"
    s = _NUMBER_UNIT.sub(_unit_joined, s)
    s = s.replace('%', ' ')
    raw = [t.strip('.') for t in _NOT_TOKEN.split(s) if t]
    raw = [t for t in raw if t]
    words = []
    sizes = []
    for t0 in raw:
        t = EXPANSIONS.get(t0) or t0
        if _SIZE.search(t):
            sizes.append(t)
            continue
        if t in STOP_WORDS or t in GENERIC_WORDS:
            continue
        words.append(t)
    return {'words': words, 'sizes': sizes}


def norm_name(name):
    t = name_tokens(name)
    return ' '.join(sorted(t['words'])) + (' |' + ' '.join(sorted(t['sizes'])) if t['sizes'] else '')


# Damerau-Levenshtein distance capped at 2 (enough for typos like "vanila").
def edit_distance(a, b):
    if a == b:
        return 0
    if abs(len(a) - len(b)) > 2:
        return 3
    prev2 = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i]
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, prev2[j - 2] + 1)
            cur.append(v)
        prev2 = list(prev)
        prev = cur
    return prev[len(b)]


def tokens_close(a, b):
    if a == b:
        return 2
    if len(a) >= 4 and len(b) >= 4 and edit_distance(a, b) <= 1:
        return 1
    if len(a) >= 5 and len(b) >= 5 and (a.startswith(b) or b.startswith(a)):
        return 1
    return 0


# How well a written name matches a known product: 1 is the same words,
# 0.92 a typo away, at least 0.8 one name inside the other, otherwise the share of words in common.
def name_score(ta, tb):
    if ta['sizes'] and tb['sizes'] and ','.join(sorted(ta['sizes'])) != ','.join(sorted(tb['sizes'])):
        return 0
    A = ta['words']
    B = tb['words']
    if not A or not B:
        return 0
    used = [False] * len(B)
    exact = 0
    fuzzy = 0
    for a in A:
        best = -1
        best_kind = 0
        for j in range(len(B)):
            if used[j]:
                continue
            k = tokens_close(a, B[j])
            if k > best_kind:
                best_kind = k
                best = j
                if k == 2:
                    break
        if best >= 0:
            used[best] = True
            if best_kind == 2:
                exact += 1
            else:
                fuzzy += 1
    matched = exact + fuzzy
    if matched == len(A) and matched == len(B):
        return 0.92 if fuzzy else 1
    dice = (2 * matched) / (len(A) + len(B))
    if matched == min(len(A), len(B)):
        return max(dice, 0.8)
    return dice


def similar_text(a, b):
    return name_score(name_tokens(a), name_tokens(b))


# ----- shop names -----------------------------------------------------------

SHOP_GENERIC = {'road', 'rd', 'street', 'st', 'shop', 'store', 'branch', 'the', 'outlet', 'unit', 'site',
                'and', 'ave', 'avenue', 'lane', 'ln', 'kiosk'}
STOCKROOM_WORDS = ['stockroom', 'stock room', 'store room', 'storeroom', 'warehouse', 'back room', 'backroom',
                   'depot', 'central', 'hq', 'head office', 'distribution', 'stores']

SHOP_ABBREVIATIONS = {'mkt': 'market', 'mkts': 'markets', 'sq': 'square', 'stn': 'station', 'ctr': 'centre',
                      'cntr': 'centre', 'center': 'centre', 'hse': 'house', 'nth': 'north', 'sth': 'south',
                      'pk': 'park', 'gdns': 'gardens', 'univ': 'university', 'uni': 'university'}

_SHOP_QUOTES = js_re('[\'\u2019]', 'g')
_NOT_ALNUM = js_re(r'[^a-z0-9\u00c0-\u1fff\u2070-\uffff]+')
_NOT_LETTERS = js_re(r'[^a-z]+', 'g')


def shop_key(name):
    s = _SHOP_QUOTES.sub('', ('' if name is None else js_string(name)).lower().replace('&', ' and '))
    words = [SHOP_ABBREVIATIONS.get(w) or w for w in _NOT_ALNUM.split(s)]
    words = [w for w in words if w and w not in SHOP_GENERIC]
    return ' '.join(words) or js_trim(s)


# Two shop names are the same place when the words of one are all in the other.
def same_shop_key(a, b):
    if not a or not b:
        return False
    if a == b:
        return True
    x = a.split(' ')
    y = b.split(' ')
    small = x if len(x) <= len(y) else y
    big = y if len(x) <= len(y) else x
    return all(w in big for w in small)


def looks_like_stockroom(name):
    s = ' ' + _NOT_LETTERS.sub(' ', (js_string(name) if js_truthy(name) else '').lower()) + ' '
    return any((' ' + w + ' ') in s for w in STOCKROOM_WORDS)


# ----- CSV ------------------------------------------------------------------

_LINE_BREAK = js_re(r'\r\n|\n|\r')


def detect_delimiter(text):
    lines = [l for l in _LINE_BREAK.split(text) if js_trim(l)][:30]
    cands = [',', ';', '\t', '|']
    best = ','
    best_score = -1
    for c in cands:
        counts = [count_outside_quotes(l, c) for l in lines]
        with_it = [n for n in counts if n > 0]
        if not with_it:
            continue
        # the delimiter that splits most lines into the same number of fields
        freq = {}
        for n in with_it:
            freq[n] = freq.get(n, 0) + 1
        mode_count = 0
        mode = 0
        for k in sorted(freq):  # Object.keys gives whole-number keys in ascending order
            if freq[k] > mode_count or (freq[k] == mode_count and k > mode):
                mode_count = freq[k]
                mode = k
        score = mode_count * 1000 + mode
        if score > best_score:
            best_score = score
            best = c
    return best


def count_outside_quotes(line, c):
    n = 0
    q = False
    for ch in line:
        if ch == '"':
            q = not q
        elif ch == c and not q:
            n += 1
    return n


def parse_csv(text, delimiter=None):
    """Read CSV text into rows of trimmed cells, as the app's parseCSV does.

    The JavaScript walks the text one character at a time; this walks from one
    quote, delimiter or line break to the next, which gives the same rows faster.
    """
    s = '' if text is None else js_string(text)
    if s[:1] == '\ufeff':
        s = s[1:]
    d = delimiter or detect_delimiter(s)
    special = re.compile('["\\r\\n' + re.escape(d) + ']')
    rows = []
    row = []
    field = ''
    q = False
    i = 0
    n = len(s)
    while i < n:
        if q:
            k = s.find('"', i)
            if k < 0:
                field += s[i:]
                i = n
                continue
            field += s[i:k]
            if k + 1 < n and s[k + 1] == '"':
                field += '"'
                i = k + 2
                continue
            q = False
            i = k + 1
            continue
        m = special.search(s, i)
        if not m:
            field += s[i:]
            i = n
            continue
        j = m.start()
        field += s[i:j]
        ch = s[j]
        if ch == '"' and js_trim(field) == '':
            field = ''
            q = True
            i = j + 1
            continue
        if ch == d:
            row.append(field)
            field = ''
            i = j + 1
            continue
        if ch == '\r' or ch == '\n':
            row.append(field)
            rows.append(row)
            row = []
            field = ''
            if ch == '\r' and j + 1 < n and s[j + 1] == '\n':
                j += 1
            i = j + 1
            continue
        field += ch  # a quote inside a field is kept as it is
        i = j + 1
    if field != '' or row:
        row.append(field)
        rows.append(row)
    return {'rows': [[js_trim(c) for c in r] for r in rows], 'delimiter': d}


_CSV_NEEDS_QUOTES = js_re(r'[",\r\n]')
_CSV_EDGE_SPACE = js_re(r'^\s|\s$')


def csv_cell(v):
    s = '' if v is None else js_string(v)
    return '"' + s.replace('"', '""') + '"' if _CSV_NEEDS_QUOTES.search(s) or _CSV_EDGE_SPACE.search(s) else s


def to_csv(rows):
    return '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


def is_blank_row(r):
    return r is None or all(js_trim('' if c is None else js_string(c)) == '' for c in r)


def looks_binary(text):
    units = _utf16_units(js_string(text) if js_truthy(text) else '', 2000)
    if not units:
        return False
    bad = 0
    for c in units:
        if c == 0xfffd or (c < 32 and c != 9 and c != 10 and c != 13):
            bad += 1
    return bad / len(units) > 0.05


# ----- statistics -----------------------------------------------------------

# z for the service levels offered (the share of order cycles that should not run out).
Z_TABLE = [[0.8, 0.8416], [0.85, 1.0364], [0.9, 1.2816], [0.95, 1.6449], [0.975, 1.96], [0.98, 2.0537],
           [0.99, 2.3263], [0.995, 2.5758]]


def z_for(level):
    best = Z_TABLE[0]
    for row in Z_TABLE:
        if abs(row[0] - level) < abs(best[0] - level):
            best = row
    return best[1]


def normal_cdf(x):  # Abramowitz and Stegun 7.1.26
    sign = -1 if x < 0 else 1
    a = abs(x) / math.sqrt(2)
    t = 1 / (1 + 0.3275911 * a)
    y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - 0.284496736) * t + 0.254829592) * t * js_exp(-a * a)
    return 0.5 * (1 + sign * y)


# ---------------------------------------------------------------------------
# Part 2: reading the files people actually have.
# Each file is recognised by its column headings, whatever they are called and
# in whatever order, then read row by row. Every row that cannot be used is
# kept with the reason, so the person can see exactly what was left out.
# ---------------------------------------------------------------------------

KINDS = {
    'sales': 'Sales',
    'stock': 'Stock count',
    'products': 'Product list',
    'suppliers': 'Supplier list',
    'adjustments': 'Calendar changes',
    'delivery': 'Delivery note',
}

# Column names people use, best first. Matching ignores case and punctuation.
ROLE_ALIASES = {
    'date': ['date', 'sale date', 'sales date', 'transaction date', 'business date', 'trading date', 'date sold',
             'created at', 'paid at', 'order date', 'day', 'datetime', 'date time', 'timestamp', 'time stamp'],
    'qty': ['qty', 'quantity', 'units sold', 'qty sold', 'quantity sold', 'units', 'items sold', 'sold',
            'lineitem quantity', 'line item quantity', 'item quantity', 'no sold', 'number sold', 'sales qty',
            'sales units', 'unit sales', 'volume'],
    'product': ['product', 'item', 'item name', 'product name', 'lineitem name', 'line item name', 'description',
                'product description', 'item description', 'title', 'product title', 'article', 'name'],
    'sku': ['sku', 'item code', 'product code', 'lineitem sku', 'line item sku', 'variant sku', 'code', 'plu',
            'barcode', 'ean', 'upc', 'item id', 'product id', 'article number', 'ref', 'reference', 'stock code'],
    'shop': ['store', 'shop', 'location', 'outlet', 'branch', 'site', 'store name', 'shop name', 'location name',
             'outlet name', 'venue', 'store location', 'deliver to', 'delivery address'],
    'variant': ['variant', 'variant name', 'price point name', 'option', 'option1 value', 'size'],
    'type': ['receipt type', 'transaction type', 'event type', 'line type', 'sale type', 'financial status', 'status',
             'type'],
    'receipt': ['receipt number', 'receipt no', 'receipt', 'transaction id', 'order id', 'order number', 'order',
                'invoice', 'ticket', 'name'],
    'cancelled': ['cancelled at', 'canceled at', 'voided', 'void', 'cancelled'],
    'onhand': ['on hand', 'in stock', 'stock on hand', 'soh', 'qty on hand', 'quantity on hand', 'current stock',
               'stock level', 'closing stock', 'counted qty', 'count', 'stock', 'available', 'inventory', 'qty',
               'quantity', 'units'],
    'expiry': ['best before', 'best before date', 'bbe', 'bb', 'expiry', 'expiry date', 'expires', 'use by',
               'sell by', 'date code'],
    'onorder': ['on order', 'incoming', 'ordered', 'due in', 'in transit', 'on the way', 'expected', 'pending'],
    'due': ['due', 'due date', 'arrives', 'arriving', 'delivery date', 'eta', 'expected date'],
    'counted': ['counted', 'count date', 'counted on', 'stock date', 'date counted', 'as of', 'as at',
                'stocktake date', 'date'],
    'category': ['category', 'department', 'product type', 'group', 'section', 'range', 'type'],
    'supplier': ['supplier', 'supplier name', 'vendor', 'vendor name', 'wholesaler', 'supplied by', 'source'],
    'casesize': ['case size', 'case qty', 'case quantity', 'pack size', 'pack qty', 'units per case', 'per case',
                 'units per pack', 'outer', 'outer qty', 'order multiple', 'multiple', 'case', 'pack', 'inner'],
    'cost': ['cost price', 'unit cost', 'cost', 'buy price', 'cost per unit', 'trade price', 'wholesale price',
             'purchase price', 'cost ex vat', 'unit price'],
    'price': ['sell price', 'selling price', 'retail price', 'rrp', 'sale price', 'price'],
    'shelflife': ['shelf life days', 'shelf life', 'best before days', 'life days', 'days life', 'shelf days',
                  'expiry days', 'life'],
    'minshelf': ['min on shelf', 'min stock', 'minimum stock', 'min display', 'display min', 'facings', 'par',
                 'min qty', 'minimum', 'min'],
    'status': ['status', 'range status', 'lifecycle', 'active', 'state'],
    'email': ['email', 'e mail', 'order email', 'email address', 'contact email'],
    'orderdays': ['order days', 'order day', 'ordering days', 'order on', 'order schedule', 'when to order', 'days',
                  'schedule'],
    'leadtime': ['lead time days', 'lead time', 'lead days', 'lead', 'days to deliver', 'delivery days'],
    'minorder': ['minimum order', 'min order', 'minimum order value', 'min order value', 'mov', 'minimum spend',
                 'minimum'],
    'deliversto': ['delivers to', 'deliver to', 'delivered to', 'delivery to', 'delivery point', 'ship to', 'drop',
                   'delivery'],
    'deliverydays': ['delivers on', 'delivery days', 'delivery weekdays', 'deliveries on', 'delivery day', 'delivers'],
    'contact': ['contact', 'contact name', 'rep'],
    'notes': ['notes', 'note', 'comments', 'comment'],
    'from': ['from', 'start', 'start date', 'from date', 'begins', 'date'],
    'to': ['to', 'end', 'end date', 'to date', 'until', 'ends'],
    'target': ['applies to', 'product', 'category', 'what', 'item', 'scope', 'products'],
    'change': ['change', 'uplift', 'multiplier', 'adjustment', 'effect', 'factor', 'percent'],
    'label': ['note', 'notes', 'reason', 'label', 'event', 'description'],
    'delivered': ['qty delivered', 'quantity delivered', 'delivered', 'qty received', 'received', 'qty shipped', 'shipped',
                  'despatched', 'dispatched', 'qty despatched', 'picked', 'supplied', 'qty supplied', 'cases', 'qty',
                  'quantity', 'units'],
    'uom': ['uom', 'unit of measure', 'unit', 'units of', 'pack type', 'sold as', 'per'],
    'charged': ['unit price', 'price each', 'unit cost', 'net price', 'price', 'cost', 'case price', 'price per case',
                'rate'],
}

# Which roles each kind of file uses, in the order they claim columns.
KIND_ROLES = {
    'sales': ['date', 'qty', 'sku', 'product', 'shop', 'variant', 'type', 'receipt', 'cancelled'],
    'stock': ['shop', 'sku', 'product', 'onhand', 'expiry', 'onorder', 'due', 'counted'],
    'products': ['sku', 'product', 'category', 'supplier', 'casesize', 'cost', 'price', 'shelflife', 'minshelf',
                 'status'],
    'suppliers': ['supplier', 'email', 'orderdays', 'leadtime', 'minorder', 'deliversto', 'deliverydays', 'contact',
                  'notes'],
    'adjustments': ['from', 'to', 'shop', 'target', 'change', 'label'],
    'delivery': ['sku', 'product', 'delivered', 'uom', 'charged', 'shop', 'expiry'],
}

ROLE_LABELS = {
    'date': 'Date', 'qty': 'Units sold', 'product': 'Product', 'sku': 'SKU or code', 'shop': 'Shop',
    'variant': 'Variant', 'type': 'Sale or refund', 'receipt': 'Receipt or order', 'cancelled': 'Cancelled',
    'onhand': 'On hand', 'expiry': 'Best before', 'onorder': 'On order', 'due': 'Due', 'counted': 'Counted on',
    'category': 'Category', 'supplier': 'Supplier', 'casesize': 'Case size', 'cost': 'Cost price',
    'price': 'Sell price', 'shelflife': 'Shelf life (days)', 'minshelf': 'Min on shelf', 'status': 'Status',
    'email': 'Email', 'orderdays': 'Order days', 'leadtime': 'Lead time (days)', 'minorder': 'Minimum order',
    'deliversto': 'Delivers to', 'deliverydays': 'Delivers on', 'contact': 'Contact', 'notes': 'Notes',
    'from': 'From', 'to': 'To', 'target': 'Applies to', 'change': 'Change', 'label': 'Note', 'delivered': 'Delivered',
    'uom': 'Cases or units', 'charged': 'Price charged',
}

REQUIRED = {
    'sales': [['date'], ['qty'], ['product', 'sku']],
    'stock': [['onhand'], ['product', 'sku']],
    'products': [['product', 'sku']],
    'suppliers': [['supplier']],
    'adjustments': [['from'], ['change']],
    'delivery': [['delivered'], ['product', 'sku']],
}


def alias_rank(header, role):
    h = norm_header(header)
    if not h:
        return None
    lst = ROLE_ALIASES[role]
    for i in range(len(lst)):
        if h == lst[i]:
            return i
    # header contains a whole alias, e.g. "Qty (units)" or "Store location name"
    for i in range(len(lst)):
        a = lst[i]
        if len(a) >= 3 and (' ' + a + ' ') in (' ' + h + ' '):
            return 100 + i
    return None


# Give each role the column that matches it best; each column is used once.
def map_columns(header, kind):
    roles = KIND_ROLES[kind]
    cands = []
    for c in range(len(header)):
        for r in range(len(roles)):
            rank = alias_rank(header[c], roles[r])
            if rank is not None:
                cands.append({'col': c, 'role': roles[r], 'rank': rank, 'order': r})
    cands.sort(key=cmp_to_key(lambda a, b: (a['rank'] - b['rank']) or (a['order'] - b['order']) or (a['col'] - b['col'])))
    mapping = {}
    used_cols = set()
    for x in cands:
        if mapping.get(x['role']) is not None or x['col'] in used_cols:
            continue
        mapping[x['role']] = x['col']
        used_cols.add(x['col'])
    return mapping


def has_required(mapping, kind):
    return all(any(mapping.get(r) is not None for r in alts) for alts in REQUIRED[kind])


def date_header_count(row):
    n = 0
    for c in row:
        p = date_parts(c)
        if p and p['kind'] != 'serial':
            n += 1
    return n


# Scores a header row for each kind; distinctive columns count for more.
DISTINCTIVE = {
    'sales': {'date': 2, 'qty': 2, 'receipt': 2, 'type': 1, 'variant': 1, 'cancelled': 1},
    'stock': {'onhand': 3, 'expiry': 2, 'onorder': 2, 'due': 1, 'counted': 1},
    'products': {'casesize': 3, 'cost': 2, 'supplier': 1, 'shelflife': 2, 'minshelf': 1, 'price': 1, 'category': 1,
                 'status': 1},
    'suppliers': {'supplier': 1, 'orderdays': 3, 'leadtime': 3, 'minorder': 2, 'deliversto': 2, 'email': 1},
    'adjustments': {'from': 1, 'to': 1, 'change': 3, 'target': 1, 'label': 1},
    'delivery': {'delivered': 1, 'charged': 1, 'uom': 1},
}


def _at(row, col):
    """row[col] in JavaScript: undefined (None) outside the row; 2.0 and "2" also mean 2."""
    if type(col) is not int:
        if isinstance(col, float) and col.is_integer():
            col = int(col)
        elif isinstance(col, str) and _ARRAY_INDEX.match(col):
            col = int(col)
        else:
            return None
    if col < 0 or col >= len(row):
        return None
    return row[col]


def score_header(row, kind):
    mapping = map_columns(row, kind)
    if not has_required(mapping, kind):
        return {'score': 0, 'mapping': mapping}
    s = 0
    for role in mapping:
        w = DISTINCTIVE[kind].get(role) or 0.5
        rank = alias_rank(_at(row, mapping[role]), role)
        exact = (rank if rank is not None else 0) < 100
        s += w if exact else w * 0.6
    if kind == 'suppliers' and mapping.get('orderdays') is None and mapping.get('leadtime') is None and \
            mapping.get('minorder') is None and mapping.get('deliversto') is None:
        s = 0
    if kind == 'products' and mapping.get('casesize') is None and mapping.get('cost') is None and \
            mapping.get('supplier') is None and mapping.get('shelflife') is None:
        s = 0
    if kind == 'stock':
        rank = alias_rank(_at(row, mapping.get('onhand')), 'onhand')
        if (rank if rank is not None else 0) >= ROLE_ALIASES['onhand'].index('qty') and \
                mapping.get('expiry') is None and mapping.get('onorder') is None and \
                mapping.get('counted') is None and mapping.get('shop') is None:
            s *= 0.5
    if kind == 'adjustments' and alias_rank(_at(row, mapping.get('change')), 'change') is None:
        s = 0
    return {'score': s, 'mapping': mapping}


# Look at a parsed table and work out what it is and where its header row is.
def detect_table(rows):
    top = min(len(rows), 15)
    best = {'kind': None, 'score': 0, 'headerRow': -1, 'mapping': {}, 'layout': 'long'}
    for i in range(top):
        r = rows[i]
        if is_blank_row(r) or len([c for c in r if c != '']) < 2:
            continue
        # a sheet with one column per day
        dates = date_header_count(r)
        if dates >= 5:
            score = 10 + dates / 100
            if score > best['score']:
                best = {'kind': 'sales', 'score': score, 'headerRow': i, 'mapping': wide_mapping(r), 'layout': 'wide'}
            continue
        for kind in KIND_ROLES:
            if kind == 'delivery':
                continue  # delivery notes are only read when the person loads one as such
            sc = score_header(r, kind)
            if sc['score'] > best['score']:
                best = {'kind': kind, 'score': sc['score'], 'headerRow': i, 'mapping': sc['mapping'], 'layout': 'long'}
    if not best['kind']:
        # one column per shop: a product column and several number columns
        wide = detect_wide_stock(rows)
        if wide:
            return wide
    return best


_TOTAL_COLUMN = js_re(r'^(total|sum|week total|grand total|average|avg)$')


def wide_mapping(header):
    mapping = {'dates': []}
    for c in range(len(header)):
        p = date_parts(header[c])
        if p and p['kind'] != 'serial':
            mapping['dates'].append(c)
            continue
        h = norm_header(header[c])
        if mapping.get('sku') is None and alias_rank(header[c], 'sku') is not None:
            mapping['sku'] = c
            continue
        if mapping.get('shop') is None and alias_rank(header[c], 'shop') is not None:
            mapping['shop'] = c
            continue
        if _TOTAL_COLUMN.search(h):
            continue
        if mapping.get('product') is None and h:
            mapping['product'] = c
    return mapping


_NOT_A_SHOP_COLUMN = js_re(r'^(total|sum|notes?|comments?)$')


def detect_wide_stock(rows):
    for i in range(min(len(rows), 10)):
        r = rows[i]
        if is_blank_row(r):
            continue
        product_col = None
        sku_col = None
        for c in range(len(r)):
            if sku_col is None and alias_rank(r[c], 'sku') is not None:
                sku_col = c
            elif product_col is None and alias_rank(r[c], 'product') is not None:
                product_col = c
        if product_col is None and sku_col is None:
            continue
        shop_cols = []
        for c in range(len(r)):
            if c == product_col or c == sku_col or not r[c]:
                continue
            h = norm_header(r[c])
            if _NOT_A_SHOP_COLUMN.search(h):
                continue
            numeric = 0
            filled = 0
            for k in range(i + 1, min(len(rows), i + 40)):
                v = _at(rows[k] or [], c)
                if v is None or v == '':
                    continue
                filled += 1
                if parse_number(v) is not None:
                    numeric += 1
            if filled == 0 or numeric / filled >= 0.8:
                shop_cols.append(c)
        if len(shop_cols) >= 1:
            return {'kind': 'stock', 'score': 1, 'headerRow': i, 'layout': 'wide',
                    'mapping': {'product': product_col, 'sku': sku_col, 'shops': shop_cols}}
    return None


# Pasted notes such as "salted caramel fudge - 7" or "Brownies x6".
def looks_like_pasted_list(rows):
    filled = [r for r in rows if not is_blank_row(r)]
    if not filled:
        return False
    single = len([r for r in filled if len([c for c in r if c != '']) <= 1])
    return single / len(filled) >= 0.8


_PASTED_X = js_re('^(.*?)[\\s:=\\-\u2013,]*\\bx\\s*(\\d+(?:\\.\\d+)?)\\s*$', 'i')
_PASTED_AFTER = js_re('^(.*?\\D)[\\s:=\\-\u2013,]+(\\d+(?:\\.\\d+)?)\\s*(units?|pcs?|bags?|boxes?|tins?)?\\s*$', 'i')
_PASTED_TAIL = js_re('[\\s:=\\-\u2013,]+$')
_PASTED_BEFORE = js_re(r'^(\d+(?:\.\d+)?)\s*(x\s+|\s+)(.+)$', 'i')


def split_pasted_line(line):
    s = js_trim(js_string(line) if js_truthy(line) else '')
    if not s:
        return None
    m = _PASTED_X.search(s)
    if m and js_trim(m.group(1)):
        return {'name': js_trim(m.group(1)), 'qty': js_parse_float(m.group(2))}
    m = _PASTED_AFTER.search(s)
    if m and js_trim(m.group(1)):
        return {'name': js_trim(_PASTED_TAIL.sub('', m.group(1), count=1)), 'qty': js_parse_float(m.group(2))}
    m = _PASTED_BEFORE.search(s)
    if m:
        return {'name': js_trim(m.group(3)), 'qty': js_parse_float(m.group(1))}
    return {'name': s, 'qty': None}


def cell(row, col):
    if col is None or not row:
        return ''
    v = _at(row, col)
    return '' if v is None else js_trim(js_string(v))


SKIP_NAMES = js_re(r'^(total|totals|grand total|sub ?total|subtotal|sum|summary|net total|report total)\b', 'i')


def problem(lst, row, reason, text):
    lst.append({'row': row, 'reason': reason, 'text': '' if text is None else js_prefix(js_string(text), 120)})


# Read one file. The kind and mapping options come from the person's choices in the app.
def read_file(name, text, opts=None):
    o = opts or {}
    out = {'name': name, 'kind': None, 'layout': 'long', 'mapping': {}, 'header': [], 'headerRow': -1,
           'records': [], 'problems': [], 'notes': [], 'rowsRead': 0, 'rowsUsed': 0, 'shopHint': '',
           'dateOrder': 'dmy', 'delimiter': ','}
    if looks_binary(text):
        out['error'] = ('This does not look like a text or CSV file. Save it from your spreadsheet as CSV '
                        '(comma separated) and try again.')
        return out
    parsed = parse_csv(text)
    out['delimiter'] = parsed['delimiter']
    rows = parsed['rows']
    while rows and is_blank_row(rows[-1]):
        rows.pop()
    if not rows:
        out['error'] = 'The file is empty.'
        return out
    out['shopHint'] = name
    kind = o.get('kind')
    if kind == 'stock-list' or (not js_truthy(kind) and looks_like_pasted_list(rows)):
        return read_pasted_stock(out, rows, o)
    det = detect_table(rows)
    if js_truthy(kind) and kind != det['kind']:
        # the person says what the file is: find the best header row for that kind
        det = {'kind': kind, 'score': 0, 'headerRow': -1, 'mapping': {}, 'layout': 'long'}
        for i in range(min(len(rows), 15)):
            if kind == 'sales' and date_header_count(rows[i]) >= 5:
                det = {'kind': 'sales', 'score': 9, 'headerRow': i, 'mapping': wide_mapping(rows[i]), 'layout': 'wide'}
                break
            sc = score_header(rows[i], kind)
            loose = map_columns(rows[i], kind)
            n = len(loose)
            if sc['score'] > det['score'] or (det['headerRow'] < 0 and n >= 1):
                det = {'kind': kind, 'score': sc['score'] or n / 100, 'headerRow': i, 'mapping': loose,
                       'layout': 'long'}
        if det['headerRow'] < 0 and kind == 'stock':
            wide = detect_wide_stock(rows)
            if wide:
                det = wide
        if det['headerRow'] < 0:
            # nothing matched: take the first row with two filled cells as the header and let the person map it
            for i in range(js_min(len(rows), 15)):
                if len([c for c in rows[i] if c != '']) >= 2:
                    det = {'kind': kind, 'score': 0, 'headerRow': i, 'mapping': {}, 'layout': 'long'}
                    break
    if not det['kind'] or det['headerRow'] < 0:
        out['error'] = ('Could not recognise this file. It needs a header row with columns such as Date, Product '
                        'and Units sold (sales), Product and On hand (a stock count), or SKU, Supplier and Case '
                        'size (a product list). You can download a template from this page.')
        return out
    out['kind'] = det['kind']
    out['layout'] = det['layout']
    out['headerRow'] = det['headerRow']
    out['header'] = rows[det['headerRow']]
    om = o.get('mapping')
    out['mapping'] = strip_meta(om) if isinstance(om, dict) and om.get('__layout') == det['layout'] else det['mapping']
    # a title above the header often names the shop, e.g. "Market Hall daily sales"
    titles = [t for t in (' '.join(c for c in r if c) for r in rows[:det['headerRow']]) if t]
    if titles:
        out['shopHint'] = ' '.join(titles) + ' ' + name
    body = rows[det['headerRow'] + 1:]
    first_row = det['headerRow'] + 2  # 1-based row numbers as a spreadsheet shows them
    if not any(not is_blank_row(r) for r in body):
        out['error'] = 'There is nothing under the headings in this file.'
        return out
    if not has_required(out['mapping'], out['kind']) and out['layout'] == 'long':
        missing = [' or '.join(ROLE_LABELS[r] for r in alts) for alts in REQUIRED[out['kind']]
                   if not any(out['mapping'].get(r) is not None for r in alts)]
        out['error'] = 'Missing a column for ' + ', '.join(missing) + '. Choose which column holds it below.'
        out['needsMapping'] = True
        return out
    if out['kind'] == 'sales' and out['layout'] == 'wide':
        return read_wide_sales(out, body, first_row, o)
    if out['kind'] == 'sales':
        return read_sales(out, body, first_row, o)
    if out['kind'] == 'stock' and out['layout'] == 'wide':
        return read_wide_stock(out, body, first_row, o)
    if out['kind'] == 'stock':
        return read_stock(out, body, first_row, o)
    if out['kind'] == 'products':
        return read_products(out, body, first_row)
    if out['kind'] == 'suppliers':
        return read_suppliers(out, body, first_row)
    if out['kind'] == 'adjustments':
        return read_adjustments(out, body, first_row, o)
    if out['kind'] == 'delivery':
        return read_delivery(out, body, first_row, o)
    return out


def strip_meta(m):
    return {k: m[k] for k in js_keys(m) if k != '__layout'}


_VOID = js_re('void|cancel')
_REFUND = js_re('refund|return')
_PLAIN_VARIANT = js_re(r'^(regular|default|default title|standard|none|-)$', 'i')


def read_sales(out, body, first_row, o):
    mp = out['mapping']
    date_values = [v for v in (cell(r, mp.get('date')) for r in body) if v][:2000]
    ord_ = date_order_for(date_values)
    out['dateOrder'] = ord_['order']
    if ord_['note']:
        out['notes'].append(ord_['note'])
    last_receipt = None
    carried = {}
    refunds = 0
    year_hint = o.get('yearHint')
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        # order-level fields are often only on the first line of an order: carry them down
        receipt = cell(r, mp.get('receipt'))
        if receipt and receipt != last_receipt:
            carried = {}
            last_receipt = receipt

        def get(role):
            v = cell(r, mp.get(role))
            if v:
                if receipt:
                    carried[role] = v
                return v
            return carried[role] if receipt and carried.get(role) else ''

        name0 = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        first = cell(r, 0)
        if SKIP_NAMES.search(name0) or SKIP_NAMES.search(first):
            problem(out['problems'], row_no, 'A total row, not a sale', ' '.join(r))
            continue
        if not name0 and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        cancelled = get('cancelled')
        if cancelled:
            problem(out['problems'], row_no, 'Cancelled, so not counted', name0 or sku)
            continue
        typ = get('type').lower()
        if _VOID.search(typ):
            problem(out['problems'], row_no, 'Voided, so not counted', name0 or sku)
            continue
        day = parse_date(get('date'), out['dateOrder'], year_hint)
        if day is None:
            problem(out['problems'], row_no, 'Could not read the date "' + get('date') + '"', name0 or sku)
            continue
        q_raw = cell(r, mp.get('qty'))
        qty = parse_number(q_raw)
        if qty is None:
            w = word_number(q_raw)
            problem(out['problems'], row_no,
                    ('Could not read the quantity "' + q_raw + '"' +
                     (' (written as a word: type ' + js_str(w) + ' instead)' if w is not None else ''))
                    if q_raw else 'No quantity', name0 or sku)
            continue
        if _REFUND.search(typ) and qty > 0:
            qty = -qty
            refunds += 1
        elif qty < 0:
            refunds += 1
        name = name0
        variant = cell(r, mp.get('variant'))
        if variant and not _PLAIN_VARIANT.search(variant) and variant.lower() not in name.lower():
            name = name + ' ' + variant
        shop = cell(r, mp.get('shop'))
        out['records'].append({'day': day, 'shop': shop, 'sku': sku, 'name': name, 'qty': qty, 'row': row_no})
        out['rowsUsed'] += 1
    if refunds:
        out['notes'].append(plural(refunds, 'refund') + ' taken off the sales.')
    if mp.get('shop') is None:
        out['notes'].append('No shop column: every sale is put against one shop, chosen below.')
    return finish_sales(out)


def finish_sales(out):
    if out['records']:
        lo = out['records'][0]['day']
        hi = lo
        for r in out['records']:
            if r['day'] < lo:
                lo = r['day']
            if r['day'] > hi:
                hi = r['day']
        out['firstDay'] = lo
        out['lastDay'] = hi
    return out


def read_wide_sales(out, body, first_row, o):
    mp = out['mapping']
    header = out['header']
    ord_ = date_order_for([_at(header, c) for c in mp['dates']])
    out['dateOrder'] = ord_['order']
    if ord_['note']:
        out['notes'].append(ord_['note'])
    days = [parse_date(_at(header, c), out['dateOrder'], o.get('yearHint')) for c in mp['dates']]
    bad_cols = [c for k, c in enumerate(mp['dates']) if days[k] is None]
    if bad_cols:
        out['notes'].append(plural(len(bad_cols), 'date column') + ' could not be read and were left out.')
    # a column that is blank all the way down is a day the shop was shut
    shut = []
    for k, c in enumerate(mp['dates']):
        if days[k] is None:
            continue
        any_ = any(not is_blank_row(r) and not SKIP_NAMES.search(cell(r, mp.get('product'))) and cell(r, c) != ''
                   for r in body)
        if not any_ and days[k] not in shut:
            shut.append(days[k])
    if shut:
        out['notes'].append(plural(len(shut), 'day') + ' with every cell blank read as closed.')
    out['closedDays'] = sorted(shut)
    shut_set = set(shut)
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        if SKIP_NAMES.search(name) or SKIP_NAMES.search(sku):
            problem(out['problems'], row_no, 'A total row, not a product', name)
            continue
        if not name and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        used = False
        for k, c in enumerate(mp['dates']):
            z = days[k]
            if z is None or z in shut_set:
                continue
            v = cell(r, c)
            if v == '':
                continue
            q = parse_number(v)
            if q is None:
                problem(out['problems'], row_no, 'Could not read "' + v + '" for ' + short_day(z), name or sku)
                continue
            out['records'].append({'day': z, 'shop': cell(r, mp.get('shop')), 'sku': sku, 'name': name, 'qty': q,
                                   'row': row_no})
            used = True
        if used:
            out['rowsUsed'] += 1
    return finish_sales(out)


def read_stock(out, body, first_row, o):
    mp = out['mapping']
    exp_vals = ([v for v in (cell(r, mp.get('expiry')) for r in body) if v] +
                [v for v in (cell(r, mp.get('due')) for r in body) if v] +
                [v for v in (cell(r, mp.get('counted')) for r in body) if v])
    ord_ = date_order_for(exp_vals)
    out['dateOrder'] = ord_['order']
    year_hint = o.get('yearHint')
    negatives = 0
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        if SKIP_NAMES.search(name) or SKIP_NAMES.search(cell(r, 0)):
            problem(out['problems'], row_no, 'A total row, not a product', name)
            continue
        if not name and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        q_raw = cell(r, mp.get('onhand'))
        qty = None if q_raw == '' else parse_number(q_raw)
        if qty is None:
            problem(out['problems'], row_no, 'Could not read the count "' + q_raw + '"' if q_raw else 'No count',
                    name or sku)
            continue
        if qty < 0:
            negatives += 1
            qty = 0
        exp_raw = cell(r, mp.get('expiry'))
        expiry = None
        if exp_raw:
            expiry = parse_date(exp_raw, out['dateOrder'], year_hint)
            if expiry is None:
                problem(out['problems'], row_no, 'Could not read the best-before date "' + exp_raw +
                        '", so it is treated as undated', name or sku)
        oo_raw = cell(r, mp.get('onorder'))
        on_order = 0
        if oo_raw:
            v = parse_number(oo_raw)
            if v is None:
                problem(out['problems'], row_no, 'Could not read the on-order quantity "' + oo_raw + '"', name or sku)
            else:
                on_order = max(0, v)
        due = parse_date(cell(r, mp.get('due')), out['dateOrder'], year_hint) if cell(r, mp.get('due')) else None
        counted = parse_date(cell(r, mp.get('counted')), out['dateOrder'], year_hint) \
            if cell(r, mp.get('counted')) else None
        out['records'].append({'shop': cell(r, mp.get('shop')), 'sku': sku, 'name': name, 'qty': qty,
                               'expiry': expiry, 'onOrder': on_order, 'due': due, 'counted': counted, 'row': row_no})
        out['rowsUsed'] += 1
    if negatives:
        out['notes'].append(plural(negatives, 'negative count') + ' (sold before it was booked in) counted as none.')
    if mp.get('shop') is None:
        out['notes'].append('No shop column: the count is put against one shop, chosen below.')
    return out


def read_wide_stock(out, body, first_row, o=None):
    mp = out['mapping']
    out['notes'].append('One column per shop: ' + ', '.join(js_string(_at(out['header'], c)) if _at(out['header'], c)
                                                             is not None else '' for c in mp['shops']) + '.')
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        if SKIP_NAMES.search(name):
            problem(out['problems'], row_no, 'A total row, not a product', name)
            continue
        if not name and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        used = False
        for c in mp['shops']:
            v = cell(r, c)
            if v == '':
                continue
            q = parse_number(v)
            if q is None:
                problem(out['problems'], row_no, 'Could not read "' + v + '" for ' + js_string(_at(out['header'], c)),
                        name or sku)
                continue
            out['records'].append({'shop': _at(out['header'], c), 'sku': sku, 'name': name, 'qty': max(0, q),
                                   'expiry': None, 'onOrder': 0, 'due': None, 'counted': None, 'row': row_no})
            used = True
        if used:
            out['rowsUsed'] += 1
    out['notes'].append('Blank cells are left out rather than counted as none.')
    return out


_HEADING_LINE = js_re('count|stock|shop|store', 'i')
_HEADING_WORDS = js_re(r'\b(count|counts|counted|stock|stocktake|wed|weds|wednesday|mon|monday|tue|tues|tuesday|thu|thur|thurs|thursday|fri|friday|sat|saturday|sun|sunday|night|morning|evening|am|pm|close|closing|open|opening|end|start|of|day|today|tonight|after|before)\b', 'gi')
_HEADING_NUMBERS = js_re(r'[\d/:.]+', 'g')


def read_pasted_stock(out, rows, o):
    out['kind'] = 'stock'
    out['layout'] = 'list'
    out['mapping'] = {}
    shop = ''
    for i in range(len(rows)):
        r = rows[i]
        if is_blank_row(r):
            continue
        line = ' '.join(c for c in r if c != '')
        out['rowsRead'] += 1
        parts = split_pasted_line(line)
        if not parts:
            continue
        if parts['qty'] is None:
            # a heading line such as "High St count Wed night" names the shop
            if i == 0 or _HEADING_LINE.search(line):
                shop = js_trim(_SPACES.sub(' ', _HEADING_NUMBERS.sub(' ', _HEADING_WORDS.sub(' ', line))))
                if not out['shopHint'] or out['shopHint'] == out['name']:
                    out['shopHint'] = line + ' ' + out['name']
                out['rowsRead'] -= 1  # a heading, not a row of stock
                continue
            problem(out['problems'], i + 1, 'No count on this line', line)
            continue
        out['records'].append({'shop': shop, 'sku': '', 'name': parts['name'], 'qty': max(0, parts['qty']),
                               'expiry': None, 'onOrder': 0, 'due': None, 'counted': None, 'row': i + 1})
        out['rowsUsed'] += 1
    out['notes'].append('Read as a pasted list: one product and its count per line.')
    return out


_DISCONTINUED = js_re('discontinu|delist|stopped|inactive|no longer|^no$|^false$|^0$|dead')
_ENDING = js_re('end of season|seasonal end|last order|run ?down|run out|clear|finish')


def parse_status(s):
    t = (js_string(s) if js_truthy(s) else '').lower()
    if not t:
        return 'active'
    if _DISCONTINUED.search(t):
        return 'discontinued'
    if _ENDING.search(t):
        return 'ending'
    return 'active'


_DIGITS = js_re(r'(\d+)')


def read_products(out, body, first_row):
    mp = out['mapping']
    seen = set()
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        if not name and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        key = 'sku:' + sku.lower() if sku else 'name:' + norm_name(name)
        if key in seen:
            problem(out['problems'], row_no, 'Listed twice: the first one is used', name or sku)
            continue
        seen.add(key)
        case_raw = cell(r, mp.get('casesize'))
        case_size = parse_number(case_raw) if case_raw else None
        if case_raw and case_size is None:
            m = _DIGITS.search(case_raw)
            case_size = int(m.group(1)) if m else None
        if case_size is not None:
            case_size = js_round(case_size)
        if case_size is not None and case_size < 1:
            case_size = None
        if case_size is None:
            problem(out['problems'], row_no,
                    'Could not read the case size "' + case_raw + '": ordered in single units' if case_raw
                    else 'No case size: ordered in single units', name or sku)
        cost_raw = cell(r, mp.get('cost'))
        cost = parse_number(cost_raw) if cost_raw else None
        if cost_raw and cost is None:
            problem(out['problems'], row_no, 'Could not read the cost "' + cost_raw + '"', name or sku)
        life = parse_number(cell(r, mp.get('shelflife'))) if cell(r, mp.get('shelflife')) else None
        min_shelf = parse_number(cell(r, mp.get('minshelf'))) if cell(r, mp.get('minshelf')) else None
        price = parse_number(cell(r, mp.get('price'))) if cell(r, mp.get('price')) else None
        out['records'].append({
            'sku': sku, 'name': name or sku, 'category': cell(r, mp.get('category')) or 'Other',
            'supplier': cell(r, mp.get('supplier')), 'caseSize': case_size or 1, 'caseKnown': case_size is not None,
            'costP': to_pence(cost) if cost is not None and cost >= 0 else None,
            'priceP': to_pence(price) if price is not None else None,
            'shelfLife': js_round(life) if life is not None and life > 0 else None,
            'minShelf': min_shelf if min_shelf is not None and min_shelf > 0 else 0,
            'status': parse_status(cell(r, mp.get('status'))), 'row': row_no})
        out['rowsUsed'] += 1
    return out


_ANY_DAY = js_re(r'^(any|anytime|any day|daily|every day|everyday|all|all days|7 days)$')
_WEEKDAYS_ONLY = js_re(r'^(weekdays|week days|working days|business days)$')
_DAY_RANGE = js_re('([a-z]{3,9})\\s*(?:-|\u2013|to)\\s*([a-z]{3,9})', 'g')
_NOT_A_TO_Z = js_re(r'[^a-z]+')
_DAY_STARTS = [['sun', 0], ['mon', 1], ['tue', 2], ['wed', 3], ['thu', 4], ['fri', 5], ['sat', 6]]


# "Mon, Thu", "Mon/Thu", "Monday and Thursday", "Mon-Sat", "Weekdays", "Daily"
def parse_order_days(raw):
    s = js_trim((js_string(raw) if js_truthy(raw) else '').lower())
    if not s or _ANY_DAY.search(s):
        return {'days': [0, 1, 2, 3, 4, 5, 6], 'assumed': not s}
    if _WEEKDAYS_ONLY.search(s):
        return {'days': [1, 2, 3, 4, 5], 'assumed': False}

    def find(tok):
        for n, i in _DAY_STARTS:
            if tok.startswith(n):
                return i
        return None

    days = []  # a Set in the app: insertion order, no repeats
    rest = s
    for m in _DAY_RANGE.finditer(s):
        a = find(m.group(1))
        b = find(m.group(2))
        if a is not None and b is not None:
            d = a
            for _ in range(7):
                if d not in days:
                    days.append(d)
                if d == b:
                    break
                d = (d + 1) % 7
            rest = rest.replace(m.group(0), ' ', 1)
    for tok in _NOT_A_TO_Z.split(rest):
        if len(tok) < 2:
            continue
        d = find(tok)
        if d is not None and d not in days:
            days.append(d)
    if not days:
        return {'days': [0, 1, 2, 3, 4, 5, 6], 'assumed': True}
    return {'days': sorted(days), 'assumed': False}


_WORKING_DAYS = js_re('working|business|week ?day')
_SAME_DAY = js_re('same day')
_NEXT_DAY = js_re('next (working |business )?day|overnight|tomorrow')
_HOURS = js_re(r'(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours)\b')
_WEEKS = js_re(r'(\d+(?:\.\d+)?)\s*(w|wk|wks|week|weeks)\b')
_A_NUMBER = js_re(r'(\d+(?:\.\d+)?)')


# "2", "next day", "48 hours", "3 working days", "1 week"
def parse_lead_time(raw):
    s = js_trim((js_string(raw) if js_truthy(raw) else '').lower())
    if not s:
        return {'days': 2, 'assumed': True}
    working = bool(_WORKING_DAYS.search(s))
    if _SAME_DAY.search(s):
        return {'days': 0, 'assumed': False}
    if _NEXT_DAY.search(s):
        return {'days': 1, 'assumed': False, 'working': working}
    if working:
        w = _DIGITS.search(s)
        if w:
            return {'days': int(w.group(1)), 'assumed': False, 'working': True}
    m = _HOURS.search(s)
    if m:
        return {'days': max(0, math.ceil(js_parse_float(m.group(1)) / 24)), 'assumed': False}
    m = _WEEKS.search(s)
    if m:
        return {'days': js_round(js_parse_float(m.group(1)) * 7), 'assumed': False}
    m = _A_NUMBER.search(s)
    if m:
        return {'days': js_round(js_parse_float(m.group(1))), 'assumed': False}
    return {'days': 2, 'assumed': True}


_TO_EACH_SHOP = js_re(r'\b(each|every|all|direct|shops|branches|outlets)\b', 'i')


def parse_delivers_to(raw):
    s = js_trim(js_string(raw) if js_truthy(raw) else '')
    if not s:
        return {'mode': 'each', 'assumed': True}
    if looks_like_stockroom(s):
        return {'mode': 'stockroom', 'assumed': False}
    return {'mode': 'each', 'assumed': not _TO_EACH_SHOP.search(s)}


def read_suppliers(out, body, first_row):
    mp = out['mapping']
    seen = set()
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('supplier'))
        if not name:
            problem(out['problems'], row_no, 'No supplier name', ' '.join(r))
            continue
        key = name.lower()
        if key in seen:
            problem(out['problems'], row_no, 'Listed twice: the first one is used', name)
            continue
        seen.add(key)
        od = parse_order_days(cell(r, mp.get('orderdays')))
        lt = parse_lead_time(cell(r, mp.get('leadtime')))
        min_raw = cell(r, mp.get('minorder'))
        mn = parse_number(min_raw) if min_raw else None
        if min_raw and mn is None:
            problem(out['problems'], row_no, 'Could not read the minimum order "' + min_raw + '"', name)
        dt = parse_delivers_to(cell(r, mp.get('deliversto')))
        dd = parse_order_days(cell(r, mp.get('deliverydays'))) if cell(r, mp.get('deliverydays')) else None
        out['records'].append({
            'name': name, 'email': cell(r, mp.get('email')), 'orderDays': od['days'], 'orderDaysAssumed': od['assumed'],
            'leadDays': lt['days'], 'leadAssumed': lt['assumed'], 'leadWorking': bool(lt.get('working')),
            'deliveryDays': dd['days'] if dd and not dd['assumed'] else None,
            'minOrderP': to_pence(mn) if mn is not None and mn > 0 else 0,
            'deliversTo': dt['mode'], 'deliversToAssumed': dt['assumed'],
            'deliversToText': cell(r, mp.get('deliversto')), 'contact': cell(r, mp.get('contact')),
            'notes': cell(r, mp.get('notes')), 'row': row_no})
        out['rowsUsed'] += 1
    return out


_CLOSED = js_re('closed|shut|no trade|no sales')
_DOUBLE = js_re('double|twice')
_HALF = js_re('half')
_PERCENT = js_re(r'^([+-]?)\s*(\d+(?:\.\d+)?)\s*%$')
_TIMES_BEFORE = js_re('^[x\u00d7*]\\s*(\\d+(?:\\.\\d+)?)$')
_TIMES_AFTER = js_re('^(\\d+(?:\\.\\d+)?)\\s*[x\u00d7]$')
_PLAIN = js_re(r'^(\d+(?:\.\d+)?)$')


# "+30%", "-20%", "x1.3", "1.3", "closed", "double", "half"
def parse_change(raw):
    s = js_trim((js_string(raw) if js_truthy(raw) else '').lower())
    if not s:
        return None
    if _CLOSED.search(s):
        return 0
    if _DOUBLE.search(s):
        return 2
    if _HALF.search(s):
        return 0.5
    m = _PERCENT.search(s)
    if m:
        v = js_parse_float(m.group(2)) / 100
        mult = 1 - v if m.group(1) == '-' else 1 + v
        return mult if mult >= 0 else None
    m = _TIMES_BEFORE.search(s) or _TIMES_AFTER.search(s) or _PLAIN.search(s)
    if m:
        return js_parse_float(m.group(1))
    return None


_ALL_SHOPS = js_re(r'^(all|any|every|all shops|)$', 'i')
_ALL_PRODUCTS = js_re(r'^(all|any|everything|all products|)$', 'i')


# ----- delivery notes ------------------------------------------------------
# What a supplier says it delivered: quantities in cases or units, and the price charged.

_CASES_HEADER = re.compile(r'\b(cases?|outers?|cs|ctns?|cartons?)\b')
_CASE_PRICE = re.compile(r'\bcase|outer|carton\b')
_CHARGE_ROW = re.compile(r'^(delivery|carriage|postage|vat|discount)\b', re.I)
_CASES_UOM = re.compile(r'^(cases?|cs|ctns?|cartons?|outers?|boxes|box)\b')


def read_delivery(out, body, first_row, o):
    mp = out['mapping']
    qty_header = norm_header(out['header'][mp['delivered']])
    price_header = norm_header(out['header'][mp['charged']]) if mp.get('charged') is not None else ''
    cases_column = bool(_CASES_HEADER.search(qty_header))
    price_per_case = bool(_CASE_PRICE.search(price_header))
    exp_vals = [v for v in (cell(r, mp.get('expiry')) for r in body) if v]
    out['dateOrder'] = date_order_for(exp_vals)['order']
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        name = cell(r, mp.get('product'))
        sku = cell(r, mp.get('sku'))
        if SKIP_NAMES.search(name) or SKIP_NAMES.search(cell(r, 0)) or _CHARGE_ROW.search(name):
            problem(out['problems'], row_no, 'A total or charge row, not a product', ' '.join(r))
            continue
        if not name and not sku:
            problem(out['problems'], row_no, 'No product name or code', ' '.join(r))
            continue
        q_raw = cell(r, mp.get('delivered'))
        q = parse_number(q_raw)
        if q is None:
            problem(out['problems'], row_no, 'Could not read the quantity "' + q_raw + '"' if q_raw else 'No quantity',
                    name or sku)
            continue
        uom = cell(r, mp.get('uom')).lower()
        in_cases = bool(_CASES_UOM.search(uom)) if uom else cases_column
        p_raw = cell(r, mp.get('charged'))
        price = parse_number(p_raw) if p_raw else None
        if p_raw and price is None:
            problem(out['problems'], row_no, 'Could not read the price "' + p_raw + '"', name or sku)
        exp_raw = cell(r, mp.get('expiry'))
        out['records'].append({'sku': sku, 'name': name, 'qty': max(0, q), 'inCases': in_cases,
                               'priceP': to_pence(price) if price is not None else None,
                               'pricePerCase': price_per_case, 'shop': cell(r, mp.get('shop')),
                               'expiry': parse_date(exp_raw, out['dateOrder'], o.get('yearHint')) if exp_raw else None,
                               'row': row_no})
        out['rowsUsed'] += 1
    out['notes'].append('Quantities read as cases where the note says so.'
                        if cases_column or any(x['inCases'] for x in out['records']) else
                        'Quantities read as single units.')
    return out


def read_adjustments(out, body, first_row, o):
    mp = out['mapping']
    vals = [v for v in [cell(r, mp.get('from')) for r in body] + [cell(r, mp.get('to')) for r in body] if v]
    ord_ = date_order_for(vals)
    out['dateOrder'] = ord_['order']
    year_hint = o.get('yearHint')
    for i in range(len(body)):
        r = body[i]
        row_no = first_row + i
        if is_blank_row(r):
            continue
        out['rowsRead'] += 1
        frm = parse_date(cell(r, mp.get('from')), out['dateOrder'], year_hint)
        if frm is None:
            problem(out['problems'], row_no, 'Could not read the start date "' + cell(r, mp.get('from')) + '"',
                    ' '.join(r))
            continue
        to_raw = cell(r, mp.get('to'))
        to = parse_date(to_raw, out['dateOrder'], year_hint) if to_raw else frm
        if to is None:
            problem(out['problems'], row_no, 'Could not read the end date "' + to_raw + '"', ' '.join(r))
            continue
        mult = parse_change(cell(r, mp.get('change')))
        if mult is None:
            problem(out['problems'], row_no, 'Could not read the change "' + cell(r, mp.get('change')) +
                    '": write it like +30%, -20%, x1.5 or closed', ' '.join(r))
            continue
        shop = cell(r, mp.get('shop'))
        target = cell(r, mp.get('target'))
        out['records'].append({
            'from': min(frm, to), 'to': max(frm, to), 'shop': '' if _ALL_SHOPS.search(shop) else shop,
            'target': '' if _ALL_PRODUCTS.search(target) else target, 'mult': mult,
            'label': cell(r, mp.get('label')) or ('Closed' if mult == 0 else ''), 'row': row_no})
        out['rowsUsed'] += 1
    return out


# Turn typed rows from the app's own form into adjustments.
def adjustment_from_form(f):
    frm = parse_iso_day(f.get('from'))
    to = parse_iso_day(f.get('to') if js_truthy(f.get('to')) else f.get('from'))
    mult = parse_change(f.get('change'))
    if frm is None or to is None or mult is None:
        return None
    return {'from': min(frm, to), 'to': max(frm, to), 'shop': f.get('shop') or '', 'target': f.get('target') or '',
            'mult': mult, 'label': f.get('label') or '', 'row': 0}


# ---------------------------------------------------------------------------
# Part 3: putting the files together and working out the order.
# ---------------------------------------------------------------------------

DEFAULTS = {
    'planDate': '',  # blank: the day after the last sale in the files
    'historyWeeks': 8,
    'recency': 'normal',  # steady | normal | quick
    'serviceLevel': 0.95,
    'categoryService': {},  # e.g. {'Fresh': 0.85}
    'roundUpShare': 0.25,  # round up to a whole case when at least this share of one is needed
    'sellByMargin': 0,  # stop selling this many days before the best-before date
    'moves': True,
    'minMove': 3,  # smallest move between shops worth a trip
    'vanDays': 'Mon, Thu',  # when the stockroom sends stock out to the shops
    'topUp': True,  # add cases to reach a supplier's minimum order
    'budgetP': None,  # optional cap on the total spend, in pence
    'detectStockouts': True,
    'signature': '',
    'currency': '\u00a3',
}

RECENCY = {'steady': 0, 'normal': 0.25, 'quick': 0.6}
NO_SUPPLIER = '(No supplier given)'


def with_defaults(s):
    out = {}
    for k in DEFAULTS:
        v = s.get(k) if s else None
        out[k] = v if s and v is not None and not (isinstance(v, str) and v == '') else DEFAULTS[k]
    if s and 'budgetP' in s and s['budgetP'] is None:
        out['budgetP'] = None
    out['categoryService'] = (s.get('categoryService') if s else None) or {}
    return out


def words_in(text):
    s = _SHOP_QUOTES.sub('', (js_string(text) if js_truthy(text) else '').lower().replace('&', ' and '))
    return set(w for w in _NOT_ALNUM.split(s) if w)


_EXTENSION = js_re(r'\.[a-z0-9]+$', 'i')
_DASH_UNDERSCORE_DOT = js_re(r'[-_.]+', 'g')
_DASH_UNDERSCORE = js_re(r'[-_]+', 'g')
_FILE_WORDS = js_re(r'\b(sales|export|items?|daily|weekly|summary|sheet|count|stock|report)\b', 'gi')


# ----- assembling the files -------------------------------------------------

def assemble(files, choices=None):
    ch = choices or {}
    shop_for = ch.get('shopFor') or {}
    shop_aliases = ch.get('shopAliases') or {}
    matches = ch.get('productMatches') or {}
    stockroom_choice = ch.get('stockrooms') or {}
    warnings = []
    good = [f for f in files if f and not f.get('error') and f.get('kind') and not f.get('ignored')]

    # Shops: named in stock counts first, then sales.
    shops = []
    shop_by_key = {}
    shop_cache = {}

    def add_shop(raw, source):
        name = js_trim(js_string(raw) if js_truthy(raw) else '')
        if not name:
            return -1
        ck = source + '\u0000' + name
        if ck in shop_cache:
            return shop_cache[ck]
        idx = add_shop_once(name, source)
        shop_cache[ck] = idx
        return idx

    def add_shop_once(name, source):
        aliased = shop_aliases.get(name)
        nm = aliased if js_truthy(aliased) and aliased != name else name
        key = shop_key(nm)
        if shop_by_key.get(key) is not None:
            s = shops[shop_by_key[key]]
            if source == 'sales':
                s['inSales'] = True
            else:
                s['inStock'] = True
            if name not in s['spellings']:
                s['spellings'].append(name)
            return shop_by_key[key]
        # "Station" and "Station Rd" are the same shop
        kw = key.split(' ')
        for i in range(len(shops)):
            ow = shops[i]['key'].split(' ')
            small = kw if len(kw) <= len(ow) else ow
            big = ow if len(kw) <= len(ow) else kw
            if small and all(w in big for w in small):
                shop_by_key[key] = i
                if source == 'sales':
                    shops[i]['inSales'] = True
                else:
                    shops[i]['inStock'] = True
                if name not in shops[i]['spellings']:
                    shops[i]['spellings'].append(name)
                return i
        shops.append({'name': nm, 'key': key, 'spellings': [name], 'inSales': source == 'sales',
                      'inStock': source != 'sales', 'isStockroom': False, 'counted': False})
        shop_by_key[key] = len(shops) - 1
        return len(shops) - 1

    def source_of(f):
        return 'sales' if f['kind'] == 'sales' else 'stock'

    ordered = [f for f in good if f['kind'] == 'stock'] + [f for f in good if f['kind'] == 'sales']
    for f in ordered:
        for r in f['records']:
            if r['shop']:
                add_shop(r['shop'], source_of(f))
    # Files without a shop column: from the person's choice, the title or the file name.
    file_shop = {}
    for f in ordered:
        if not any(not r['shop'] for r in f['records']):
            continue
        idx = -1
        how = ''
        if js_truthy(shop_for.get(f['name'])):
            idx = add_shop(shop_for[f['name']], source_of(f))
            how = 'chosen by you'
        else:
            hint = words_in(f['shopHint'] + ' ' + _DASH_UNDERSCORE_DOT.sub(' ', f['name']))
            best = -1
            best_len = 0
            for i, s in enumerate(shops):
                kw = s['key'].split(' ')
                if all(w in hint for w in kw) and len(s['key']) > best_len:
                    best = i
                    best_len = len(s['key'])
            if best >= 0:
                idx = best
                how = 'from the file\'s title or name'
            elif len(shops) == 1:
                idx = 0
                how = 'the only shop in your files'
            else:
                base = _EXTENSION.sub('', f['name'], count=1)
                base = _DASH_UNDERSCORE.sub(' ', base)
                base = js_trim(_SPACES.sub(' ', _FILE_WORDS.sub(' ', base)))
                nm = base[0].upper() + base[1:] if base else 'Shop'
                idx = add_shop(nm, source_of(f))
                how = 'named after the file (choose the right shop if this is wrong)'
        file_shop[f['name']] = {'shop': idx, 'how': how}
        shop = shops[idx] if 0 <= idx < len(shops) else None
        if shop:
            if f['kind'] == 'sales':
                shop['inSales'] = True
            else:
                shop['inStock'] = True
        f['assignedShop'] = shop['name'] if shop else ''
        f['assignedHow'] = how

    def shop_of(f, r):
        if r['shop']:
            return add_shop(r['shop'], source_of(f))
        return file_shop[f['name']]['shop'] if f['name'] in file_shop else -1

    # Products: the product list is the catalogue; without one, products come from the sales and counts.
    products = []
    by_sku = {}
    by_norm = {}

    def add_product(p):
        products.append(p)
        i = len(products) - 1
        if p['sku']:
            by_sku[p['sku'].lower()] = i
        n = norm_name(p['name'])
        if by_norm.get(n) is None:
            by_norm[n] = i
        p['tokens'] = name_tokens(p['name'])
        return i

    product_files = [f for f in good if f['kind'] == 'products']
    for f in product_files:
        shared = 0
        first_file = ''
        for r in f['records']:
            if r['sku'] and by_sku.get(r['sku'].lower()) is not None:
                at = by_sku[r['sku'].lower()]
            elif not r['sku'] and by_norm.get(norm_name(r['name'])) is not None:
                at = by_norm[norm_name(r['name'])]
            else:
                at = -1
            if at < 0:
                p = {'inCatalogue': True, 'listedIn': f['name']}
                p.update(r)
                add_product(p)
                continue
            # listed again in a later file: keep the first details and fill any gaps from this one
            p = products[at]
            shared += 1
            first_file = p['listedIn']
            if (not p['category'] or p['category'] == 'Other') and r['category'] and r['category'] != 'Other':
                p['category'] = r['category']
            if not p['supplier'] and r['supplier']:
                p['supplier'] = r['supplier']
            if not p['caseKnown'] and r['caseKnown']:
                p['caseSize'] = r['caseSize']
                p['caseKnown'] = True
            if p['costP'] is None and r['costP'] is not None:
                p['costP'] = r['costP']
            if p['priceP'] is None and r['priceP'] is not None:
                p['priceP'] = r['priceP']
            if p['shelfLife'] is None and r['shelfLife'] is not None:
                p['shelfLife'] = r['shelfLife']
            if not p['minShelf'] and r['minShelf']:
                p['minShelf'] = r['minShelf']
        if shared:
            warnings.append({'level': 'note', 'text': plural(shared, 'product') + ' in ' + f['name'] + ' ' +
                             ('is' if shared == 1 else 'are') + ' also in ' + first_file + ': the details in ' +
                             first_file + ' are used, with any gaps filled from ' + f['name'] + '.'})
    has_catalogue = len(products) > 0
    unmatched = {}
    matched_by = {}

    def match_key(r):
        return 'sku:' + r['sku'].lower() if r['sku'] else 'name:' + norm_name(r['name'])

    resolve_cache = {}

    def resolve(r, f):
        ck = (r['sku'] or '') + '\u0000' + (r['name'] or '')
        if ck in resolve_cache:
            hit = resolve_cache[ck]
            if hit == -1:
                u = unmatched.get(match_key(r))
                if u:
                    u['rows'] += 1
                    if f['name'] not in u['files']:
                        u['files'].append(f['name'])
            return hit
        v = resolve_once(r, f)
        resolve_cache[ck] = v
        return v

    def by_sku_of(v):
        return by_sku.get(js_string(v).lower())

    def resolve_once(r, f):
        mk = match_key(r)
        if matches.get(mk) == 'ignore':
            return -2
        if js_truthy(matches.get(mk)) and by_sku_of(matches[mk]) is not None:
            return by_sku_of(matches[mk])
        if r['sku'] and by_sku.get(r['sku'].lower()) is not None:
            return by_sku[r['sku'].lower()]
        nk = 'name:' + norm_name(r['name'])
        if r['sku'] and js_truthy(matches.get(nk)) and by_sku_of(matches[nk]) is not None:
            return by_sku_of(matches[nk])
        if r['name'] and by_norm.get(norm_name(r['name'])) is not None:
            return by_norm[norm_name(r['name'])]
        if not r['name'] and not has_catalogue:
            return -1
        if r['name']:
            t = name_tokens(r['name'])
            best = -1
            best_s = 0
            second = 0
            for i in range(len(products)):
                if not products[i]['inCatalogue']:
                    continue
                sc = name_score(t, products[i]['tokens'])
                if sc > best_s:
                    second = best_s
                    best_s = sc
                    best = i
                elif sc > second:
                    second = sc
            if best >= 0 and best_s >= 0.8 and (best_s == 1 or best_s - second >= 0.08):
                matched_by[mk] = {'to': best, 'score': best_s, 'name': r['name']}
                return best
            if not has_catalogue or not product_files:
                return add_product({'sku': r['sku'], 'name': r['name'], 'category': 'Other', 'supplier': '',
                                    'caseSize': 1, 'caseKnown': False, 'costP': None, 'priceP': None,
                                    'shelfLife': None, 'minShelf': 0, 'status': 'active', 'inCatalogue': False})
            u = unmatched.get(mk)
            if not u:
                u = unmatched[mk] = {'key': mk, 'name': r['name'], 'sku': r['sku'], 'rows': 0, 'files': [],
                                     'suggestion': None, 'score': 0}
            u['rows'] += 1
            if f['name'] not in u['files']:
                u['files'].append(f['name'])
            if best >= 0 and best_s >= 0.6:
                u['suggestion'] = products[best]['sku'] or products[best]['name']
                u['score'] = best_s
            return -1
        if not product_files:
            return add_product({'sku': r['sku'], 'name': r['sku'], 'category': 'Other', 'supplier': '',
                                'caseSize': 1, 'caseKnown': False, 'costP': None, 'priceP': None, 'shelfLife': None,
                                'minShelf': 0, 'status': 'active', 'inCatalogue': False})
        u = unmatched.get(mk)
        if not u:
            u = unmatched[mk] = {'key': mk, 'name': r['sku'], 'sku': r['sku'], 'rows': 0, 'files': [],
                                 'suggestion': None, 'score': 0}
        u['rows'] += 1
        if f['name'] not in u['files']:
            u['files'].append(f['name'])
        return -1

    # Sales by shop, product and day.
    sales = {}  # "s|p" -> {day: qty}
    shop_days = {}  # s -> {day: total}
    shop_closed = {}  # s -> set of days
    first_sale = {}  # "s|p" -> first day with a sale
    first_day = None
    last_day = None
    shop_range = {}
    # Weekly exports often overlap. When two sales files cover the same shop on the same day,
    # that day is taken from one of them only: the one whose dates end latest (the newer
    # export, which has any late refunds), then the one that starts later, then by name.
    sales_files = [x for x in good if x['kind'] == 'sales']
    cover = []
    for f in sales_files:
        c = {}
        for r in f['records']:
            s = shop_of(f, r)
            if s < 0:
                continue
            x = c.get(s)
            if x is None:
                x = c[s] = {'first': r['day'], 'last': r['day']}
            if r['day'] < x['first']:
                x['first'] = r['day']
            if r['day'] > x['last']:
                x['last'] = r['day']
        cover.append(c)

    def prefer(i, j, s):
        a = cover[i][s]
        b = cover[j][s]
        if a['last'] != b['last']:
            return a['last'] > b['last']
        if a['first'] != b['first']:
            return a['first'] > b['first']
        return sales_files[i]['name'] > sales_files[j]['name']

    overlapping = [[] for _ in sales_files]
    for i in range(len(sales_files)):
        for j in range(i + 1, len(sales_files)):
            for s in sorted(cover[i].keys()):
                b = cover[j].get(s)
                if not b:
                    continue
                a = cover[i][s]
                lo = max(a['first'], b['first'])
                hi = min(a['last'], b['last'])
                if lo > hi:
                    continue
                win = i if prefer(i, j, s) else j
                lose = j if win == i else i
                overlapping[lose].append({'shop': s, 'from': lo, 'to': hi})
                warnings.append({'level': 'note', 'text': shops[s]['name'] + ': ' + plural(hi - lo + 1, 'day') + ' (' +
                                 short_day(lo) + ' to ' + short_day(hi) + ') ' + ('is' if hi == lo else 'are') +
                                 ' in both ' + sales_files[i]['name'] + ' and ' + sales_files[j]['name'] + ', so ' +
                                 ('it is' if hi == lo else 'each is') + ' counted once, from ' +
                                 sales_files[win]['name'] + ' (the newer export).'})
    for i, f in enumerate(sales_files):
        f['overlapDays'] = sum(o['to'] - o['from'] + 1 for o in overlapping[i])

    def dropped(fi, s, d):
        return any(o['shop'] == s and o['from'] <= d <= o['to'] for o in overlapping[fi])

    for fi, f in enumerate(sales_files):
        for r in f['records']:
            s = shop_of(f, r)
            if s < 0:
                continue
            if overlapping[fi] and dropped(fi, s, r['day']):
                continue
            sd = shop_days.setdefault(s, {})
            sd[r['day']] = (sd.get(r['day']) or 0) + r['qty']
            rg = shop_range.get(s)
            if rg is None:
                rg = shop_range[s] = {'first': r['day'], 'last': r['day']}
            if r['day'] < rg['first']:
                rg['first'] = r['day']
            if r['day'] > rg['last']:
                rg['last'] = r['day']
            if first_day is None or r['day'] < first_day:
                first_day = r['day']
            if last_day is None or r['day'] > last_day:
                last_day = r['day']
            p = resolve(r, f)
            if p < 0:
                continue
            k = js_str(s) + '|' + js_str(p)
            m = sales.setdefault(k, {})
            m[r['day']] = (m.get(r['day']) or 0) + r['qty']
            if r['qty'] > 0 and (first_sale.get(k) is None or r['day'] < first_sale[k]):
                first_sale[k] = r['day']
        if f.get('closedDays'):
            if f['name'] in file_shop:
                s = file_shop[f['name']]['shop']
            else:
                s = shop_of(f, f['records'][0]) if f['records'] else -1
            if s >= 0:
                st = shop_closed.setdefault(s, set())
                for d in f['closedDays']:
                    st.add(d)

    # Stock counts: a later file that counts the same shop replaces the earlier count.
    stock = {}  # "s|p" -> {batches: [{qty, expiry}], onOrder: [{qty, due}], counted}
    counted_in = {}
    for f in [x for x in good if x['kind'] == 'stock']:
        file_shops = []  # a Set in the app: insertion order, no repeats
        for r in f['records']:
            s = shop_of(f, r)
            if s >= 0 and s not in file_shops:
                file_shops.append(s)
        for s in file_shops:
            if counted_in.get(s) and counted_in[s] != f['name']:
                warnings.append({'level': 'note', 'text': shops[s]['name'] + ' is counted in both ' + counted_in[s] +
                                 ' and ' + f['name'] + ': the count in ' + f['name'] + ' is used.'})
                for k in list(stock):
                    if k.split('|')[0] == js_str(s):
                        del stock[k]
            counted_in[s] = f['name']
            shops[s]['counted'] = True
        for r in f['records']:
            s = shop_of(f, r)
            if s < 0:
                continue
            p = resolve(r, f)
            if p < 0:
                continue
            k = js_str(s) + '|' + js_str(p)
            st = stock.get(k)
            if st is None:
                st = stock[k] = {'batches': [], 'onOrder': [], 'counted': None}
            if r['qty'] > 0:
                st['batches'].append({'qty': r['qty'], 'expiry': r['expiry']})
            if r['onOrder'] > 0:
                st['onOrder'].append({'qty': r['onOrder'], 'due': r['due']})
            if r['counted'] is not None and (st['counted'] is None or r['counted'] > st['counted']):
                st['counted'] = r['counted']

    # Stockrooms: named like one, or counted but never selling anything.
    # A stockroom is a place named like one. A place that is counted but sells nothing is only
    # taken for the stockroom when it is the only one; otherwise its sales are probably missing.
    any_sales = any(s['inSales'] for s in shops)
    quiet = [s for s in shops if any_sales and not s['inSales'] and s['inStock'] and not looks_like_stockroom(s['name'])]
    named = any(looks_like_stockroom(s['name']) for s in shops)
    for i, s in enumerate(shops):
        auto = looks_like_stockroom(s['name']) or (len(quiet) == 1 and not named and quiet[0] is s)
        if any_sales and not s['inSales'] and s['inStock'] and not auto and stockroom_choice.get(s['name']) is None:
            warnings.append({'level': 'warn', 'text': s['name'] + ' is in the stock count but has no sales in your '
                             'files, so nothing is ordered for it. Add its sales export, join it to the shop it belongs '
                             'to, or tick it as the stockroom, under Shops on the Files page.'})
        choice = stockroom_choice.get(s['name'])
        s['isStockroom'] = js_truthy(choice) if choice is not None else auto
        s['autoStockroom'] = auto
        s['first'] = shop_range[i]['first'] if i in shop_range else None
        s['last'] = shop_range[i]['last'] if i in shop_range else None

    # Suppliers: from the supplier list, plus any named only in the product list.
    suppliers = []
    sup_by_key = {}
    for f in [x for x in good if x['kind'] == 'suppliers']:
        for r in f['records']:
            k = js_trim(r['name'].lower())
            if sup_by_key.get(k) is not None:
                continue
            sup = {'listed': True}
            sup.update(r)
            suppliers.append(sup)
            sup_by_key[k] = len(suppliers) - 1

    def find_supplier(name):
        k = js_trim((js_string(name) if js_truthy(name) else '').lower())
        if not k:
            return -1
        if sup_by_key.get(k) is not None:
            return sup_by_key[k]
        best = -1
        best_s = 0
        for i, s in enumerate(suppliers):
            if not s['listed']:
                continue
            sc = similar_text(s['name'], name)
            if sc > best_s:
                best_s = sc
                best = i
        if best >= 0 and best_s >= 0.85:
            sup_by_key[k] = best
            return best
        suppliers.append({'name': js_trim(js_string(name)), 'email': '', 'orderDays': [0, 1, 2, 3, 4, 5, 6],
                          'orderDaysAssumed': True, 'leadDays': 2, 'leadAssumed': True, 'minOrderP': 0,
                          'deliversTo': 'each', 'deliversToAssumed': True, 'contact': '', 'notes': '',
                          'listed': False})
        sup_by_key[k] = len(suppliers) - 1
        return sup_by_key[k]

    for p in products:
        p['supplierIdx'] = find_supplier(p['supplier']) if p['supplier'] else -1
    # "Delivers to" may name the stockroom as it is called in the counts, such as "Back store"
    for sup in suppliers:
        if not sup.get('deliversToText') or sup['deliversTo'] == 'stockroom':
            continue
        k = shop_key(sup['deliversToText'])
        if any(s['isStockroom'] and same_shop_key(s['key'], k) for s in shops):
            sup['deliversTo'] = 'stockroom'
            sup['deliversToAssumed'] = False
    if any(p['supplierIdx'] < 0 for p in products):
        suppliers.append({'name': NO_SUPPLIER, 'email': '', 'orderDays': [0, 1, 2, 3, 4, 5, 6],
                          'orderDaysAssumed': True, 'leadDays': 2, 'leadAssumed': True, 'minOrderP': 0,
                          'deliversTo': 'each', 'deliversToAssumed': True, 'contact': '', 'notes': '',
                          'listed': False, 'placeholder': True})
        ns = len(suppliers) - 1
        for p in products:
            if p['supplierIdx'] < 0:
                p['supplierIdx'] = ns

    adjustments = []
    for f in [x for x in good if x['kind'] == 'adjustments']:
        for r in f['records']:
            adjustments.append(r)

    unmatched_list = [unmatched[k] for k in sorted(unmatched)]
    matched_list = [{'key': k, 'name': matched_by[k]['name'],
                     'to': products[matched_by[k]['to']]['sku'] or products[matched_by[k]['to']]['name'],
                     'toName': products[matched_by[k]['to']]['name'], 'score': matched_by[k]['score']}
                    for k in sorted(matched_by)]
    return {'shops': shops, 'products': products, 'suppliers': suppliers, 'sales': sales, 'shopDays': shop_days,
            'shopClosed': shop_closed, 'firstSale': first_sale, 'stock': stock, 'adjustments': adjustments,
            'unmatched': unmatched_list, 'matchedByName': matched_list, 'firstDay': first_day, 'lastDay': last_day,
            'warnings': warnings, 'hasCatalogue': len(product_files) > 0,
            'hasSuppliers': any(f['kind'] == 'suppliers' for f in good)}


# ----- demand ---------------------------------------------------------------

def shop_pattern(data, s, P, H):
    sd = data['shopDays'].get(s) or {}
    shop = data['shops'][s]
    closed = data['shopClosed'].get(s) or set()
    start = js_max(P - 7 * H, P if shop['first'] is None else shop['first'])
    end = js_min(P - 1, P - 1 if shop['last'] is None else shop['last'])
    open_n = [0, 0, 0, 0, 0, 0, 0]
    shut_n = [0, 0, 0, 0, 0, 0, 0]
    sum_u = [0, 0, 0, 0, 0, 0, 0]
    open_days = []
    for d in range(start, end + 1):
        wd = weekday(d)
        tot = sd.get(d)
        if tot is not None and tot != 0 and d not in closed:
            open_n[wd] += 1
            sum_u[wd] += tot
            open_days.append(d)
        else:
            shut_n[wd] += 1
    closed_wd = []
    tot_u = 0
    tot_n = 0
    for wd in range(7):
        # a weekday the shop is open on fewer than a quarter of the weeks counts as a closing day
        closed_wd.append(open_n[wd] == 0 or open_n[wd] / (open_n[wd] + shut_n[wd]) < 0.25)
        if not closed_wd[wd]:
            tot_u += sum_u[wd]
            tot_n += open_n[wd]
    overall = tot_u / tot_n if tot_n else 0
    factor = []
    for wd in range(7):
        if closed_wd[wd]:
            factor.append(0)
        elif open_n[wd] >= 2 and overall > 0:
            factor.append((sum_u[wd] / open_n[wd]) / overall)
        else:
            factor.append(1)
    return {'start': start, 'end': end, 'openDays': open_days, 'openSet': set(open_days), 'factor': factor,
            'closedWd': closed_wd, 'openN': open_n}


def adjustments_for(data, s, p):
    shop = data['shops'][s]
    prod = data['products'][p]
    out = []
    for a in data['adjustments']:
        if a['shop']:
            k = shop_key(a['shop'])
            kw = k.split(' ')
            sw = shop['key'].split(' ')
            small = kw if len(kw) <= len(sw) else sw
            big = sw if len(kw) <= len(sw) else kw
            if not (k == shop['key'] or (small and all(w in big for w in small))):
                continue
        if a['target']:
            t = js_trim(a['target'].lower())
            is_cat = (js_string(prod['category']) if js_truthy(prod['category']) else '').lower() == t
            is_sku = bool(prod['sku']) and prod['sku'].lower() == t
            is_name = not is_cat and not is_sku and similar_text(a['target'], prod['name']) >= 0.8
            any_cat = any((js_string(q['category']) if js_truthy(q['category']) else '').lower() == t
                          for q in data['products'])
            if not (is_cat or is_sku or (not any_cat and is_name)):
                continue
        out.append(a)
    return out


def line_demand(data, s, p, P, settings, pattern, current_stock):
    key = js_str(s) + '|' + js_str(p)
    m = data['sales'].get(key) or {}
    start0 = data['firstSale'].get(key)
    recency = settings['recency']
    c = RECENCY[recency] if isinstance(recency, str) and recency in RECENCY else RECENCY['normal']
    res = {'days': [], 'units': [], 'stockout': [], 'outlier': [], 'rate': 0, 'phi': 2, 'n': 0, 'recent': 0,
           'earlier': 0, 'firstSale': start0, 'last7': 0, 'flags': []}
    if start0 is None:
        res['flags'].append('nosales')
        return res
    used = [d for d in pattern['openDays'] if d >= start0]
    if not used:
        res['flags'].append('nosales')
        return res
    F = pattern['factor']
    u = [m.get(d) or 0 for d in used]
    res['days'] = used
    res['units'] = u
    for i in range(len(used)):
        if used[i] >= P - 7:
            res['last7'] += u[i]
    excluded = [False] * len(used)

    def sum_rate():
        a = 0
        b = 0
        for i in range(len(used)):
            if excluded[i]:
                continue
            a += u[i]
            b += F[weekday(used[i])]
        return a / b if b > 0 else 0

    # Runs of zero sales that are too long to be chance are treated as days it was out of stock.
    if js_truthy(settings['detectStockouts']):
        for _ in range(2):
            lam = sum_rate()
            if lam <= 0:
                break
            i = 0
            while i < len(used):
                if u[i] > 0:
                    i += 1
                    continue
                j = i
                fsum = 0
                while j < len(used) and u[j] <= 0:
                    fsum += F[weekday(used[j])]
                    j += 1
                length = j - i
                trailing = j == len(used)
                if length >= 2 and lam * fsum > LN1000 and (not trailing or current_stock <= 0):
                    for k in range(i, j):
                        excluded[k] = True
                i = j
    for i in range(len(used)):
        if excluded[i]:
            res['stockout'].append(used[i])
    # Days far above normal (a party order or a promotion) are counted at a capped level.
    lam0 = sum_rate()
    capped = list(u)
    for i in range(len(used)):
        if excluded[i]:
            continue
        e = lam0 * F[weekday(used[i])]
        # flagged when well over twice a normal day; counted as a busy but ordinary day
        limit = 2 * e + 4 * js_sqrt(e) + 3
        counted = e + 3 * js_sqrt(e) + 1
        if u[i] >= 8 and u[i] > limit:
            capped[i] = counted
            res['outlier'].append({'day': used[i], 'units': u[i], 'counted': counted})
    num = 0
    den = 0
    n = 0
    for i in range(len(used)):
        if excluded[i]:
            continue
        k = floor_div(P - 1 - used[i], 7)
        w = 1 / (1 + c * k)
        num += w * capped[i]
        den += w * F[weekday(used[i])]
        n += 1
    res['rate'] = js_max(0, num / den) if den > 0 else 0
    res['n'] = n
    # How much the daily sales swing compared with a steady rate (1 = as steady as chance allows).
    if n >= 7 and res['rate'] > 0:
        ss = 0
        se = 0
        for i in range(len(used)):
            if excluded[i]:
                continue
            e = res['rate'] * F[weekday(used[i])]
            ss += (capped[i] - e) * (capped[i] - e)
            se += e
        mean_e = se / n
        res['phi'] = js_min(8, js_max(1, (ss / (n - 1)) / mean_e)) if mean_e > 0 else 1
    else:
        res['phi'] = 2
        res['flags'].append('short')
    # Last four weeks against the four before, for information.
    a = 0
    fa = 0
    b = 0
    fb = 0
    for i in range(len(used)):
        if excluded[i]:
            continue
        d = used[i]
        if d >= P - 28:
            a += capped[i]
            fa += F[weekday(d)]
        elif d >= P - 56:
            b += capped[i]
            fb += F[weekday(d)]
    res['recent'] = a / fa if fa > 0 else 0
    res['earlier'] = b / fb if fb > 0 else 0
    if start0 > P - 21:
        res['flags'].append('new')
    if res['stockout']:
        res['flags'].append('stockout')
    if res['outlier']:
        res['flags'].append('outlier')
    return res


# ----- stock over time ------------------------------------------------------

def _last_or_late(b):
    return 1e9 if b['last'] is None else b['last']


# Expected stock day by day: old batches sell first, out-of-date stock is thrown away.
# batches: [{qty, last}] where last is the last day it can be sold (None if it keeps).
def simulate(batches0, arrivals, fday, frm, to):
    batches = [{'qty': b['qty'], 'last': b['last']} for b in batches0]
    arr = sorted(arrivals, key=lambda a: a['day'])
    ai = 0
    wasted = 0
    wasted_batches = []
    unmet = {}
    unmet_total = 0
    served = 0
    batches.sort(key=_last_or_late)
    for d in range(frm, to):
        added = False
        while ai < len(arr) and arr[ai]['day'] <= d:
            batches.append({'qty': arr[ai]['qty'], 'last': arr[ai]['last']})
            ai += 1
            added = True
        if added:
            batches.sort(key=_last_or_late)
        keep = []
        for b in batches:
            if b['last'] is not None and b['last'] < d:
                if b['qty'] > 1e-9:
                    wasted += b['qty']
                    wasted_batches.append({'qty': b['qty'], 'last': b['last']})
            else:
                keep.append(b)
        batches = keep
        need = fday(d)
        for b in batches:
            if need <= 0:
                break
            take = js_min(b['qty'], need)
            b['qty'] -= take
            need -= take
            served += take
        batches = [b for b in batches if b['qty'] > 1e-9]
        if need > 1e-9:
            unmet[d] = need
            unmet_total += need
    while ai < len(arr) and arr[ai]['day'] < to:
        batches.append({'qty': arr[ai]['qty'], 'last': arr[ai]['last']})
        ai += 1
    left = 0
    for b in batches:
        left += b['qty']
    return {'batches': batches, 'left': left, 'wasted': wasted, 'wastedBatches': wasted_batches, 'unmet': unmet,
            'unmetTotal': unmet_total, 'served': served}


def sum_unmet(sim, a, b):
    t = 0
    unmet = sim['unmet']
    for d in range(a, b):
        v = unmet.get(d)
        if v:
            t += v
    return t


def run_out_day(batches, arrivals, fday, frm, limit):
    sim = simulate(batches, arrivals, fday, frm, frm + limit)
    # the first day half a unit or more has gone unsold for want of stock, counted up
    # across days so that slow sellers run out too
    first = None
    short = 0
    for d in range(frm, frm + limit):
        v = sim['unmet'].get(d)
        if v:
            short += v
        if short >= 0.5:
            first = d
            break
    return first


# ----- suppliers' calendars -------------------------------------------------

def next_day_in(days, frm):
    for k in range(14):
        if weekday(frm + k) in days:
            return frm + k
    return frm


# The day an order placed on day D arrives: the lead time in calendar or working days,
# then the supplier's next delivery day if it only delivers on some days.
def arrives(sup, D):
    d = D
    if sup.get('leadWorking'):
        left = sup['leadDays']
        while left > 0:
            d += 1
            wd = weekday(d)
            if wd != 0 and wd != 6:
                left -= 1
    else:
        d = D + sup['leadDays']
    if sup.get('deliveryDays'):
        d = next_day_in(sup['deliveryDays'], d)
    return d


def schedule(sup, P):
    D1 = next_day_in(sup['orderDays'], P)
    D2 = next_day_in(sup['orderDays'], D1 + 1)
    return {'orderDay': D1, 'delivery': arrives(sup, D1), 'nextOrderDay': D2,
            'nextDelivery': arrives(sup, D2), 'today': D1 == P}


# ----- the plan -------------------------------------------------------------

def _units_in(batches):
    t = 0
    for b in batches:
        t += b['qty']
    return t


def _make_fday(rate, pat, adj):
    """Expected sales on a future day: the rate, the weekday pattern and any calendar changes."""
    cache = {}

    def fday(d):
        hit = cache.get(d)
        if hit is not None:
            return hit
        wd = weekday(d)
        v = 0
        if not pat['closedWd'][wd]:
            v = rate * pat['factor'][wd]
            for a in adj:
                if a['from'] <= d <= a['to']:
                    v *= a['mult']
        cache[d] = v
        return v

    return fday


def plan(data, settings_in=None):
    st = with_defaults(settings_in)
    warnings = list(data['warnings'])
    P = parse_iso_day(st['planDate'])
    today = settings_in.get('today') if settings_in and settings_in.get('today') is not None else None
    if P is None:
        P = data['lastDay'] + 1 if data['lastDay'] is not None else (today if today is not None else 0)
    hw = js_num(st['historyWeeks'])
    H = js_max(2, js_min(26, js_round(hw if js_truthy(hw) else 8)))
    sm = js_num(st['sellByMargin'])
    margin = js_max(0, js_round(sm if js_truthy(sm) else 0))
    mm = js_num(st['minMove'])
    min_move = js_max(1, js_round(mm if js_truthy(mm) else 3))
    van_days = parse_order_days(st['vanDays'])['days']
    shops = data['shops']
    products = data['products']
    sell_shops = []
    rooms = []
    for i, s in enumerate(shops):
        if s['isStockroom']:
            rooms.append(i)
        else:
            sell_shops.append(i)
    room = rooms[0] if rooms else -1
    if len(rooms) > 1:
        warnings.append({'level': 'note', 'text': 'More than one stockroom: ' +
                         ' and '.join(shops[i]['name'] for i in rooms) + ' are treated as one.'})

    patterns = {}
    for s in sell_shops:
        patterns[s] = shop_pattern(data, s, P, H)
        sh = shops[s]
        if sh['last'] is not None and sh['last'] < P - 7:
            warnings.append({'level': 'warn', 'text': 'Sales for ' + sh['name'] + ' stop on ' + short_day(sh['last']) +
                             ', more than a week before the order date. Add a newer export so its demand is up to date.'})
        if sh['last'] is None:
            warnings.append({'level': 'warn', 'text': sh['name'] +
                             ' has no sales in your files, so nothing is planned for it.'})
        if not sh['counted']:
            warnings.append({'level': 'warn', 'text': sh['name'] + ' has no stock count, so nothing is ordered for it. '
                             'Add its count to plan its order.'})

    # a category's own level wins; otherwise lines that keep a week or less aim a little lower,
    # since spare stock of those goes in the bin
    def level_for(p):
        cat = products[p]['category']
        if cat and st['categoryService'].get(cat) is not None:
            return js_num(st['categoryService'][cat])
        life = products[p]['shelfLife']
        if js_truthy(life) and life <= 7:
            return js_min(js_num(st['serviceLevel']), 0.9)
        return js_num(st['serviceLevel'])

    # stock after any sales made since the count
    def stock_of(s, p):
        k = js_str(s) + '|' + js_str(p)
        x = data['stock'].get(k)
        batches = [{'qty': b['qty'], 'last': None if b['expiry'] is None else b['expiry'] - margin}
                   for b in x['batches']] if x else []
        on_order = [{'qty': o['qty'], 'due': o['due']} for o in x['onOrder']] if x else []
        counted = x['counted'] if x and x['counted'] is not None else None
        sold_since = 0
        if counted is not None and counted < P - 1:
            m = data['sales'].get(k) or {}
            for d in range(counted + 1, P):
                if m.get(d):
                    sold_since += m[d]
            left = sold_since
            batches.sort(key=_last_or_late)
            for b in batches:
                t = js_min(b['qty'], left)
                b['qty'] -= t
                left -= t
        return {'batches': [b for b in batches if b['qty'] > 1e-9], 'onOrder': on_order, 'counted': counted,
                'soldSince': sold_since, 'known': bool(shops[s]['counted']),
                'missing': not x and bool(shops[s]['counted'])}

    lines = []
    line_at = {}
    moves = []
    sends = []
    order_lines = []
    expiry = []
    sup_sched = [schedule(sup, P) for sup in data['suppliers']]

    # Build every shop line: demand, stock and forecast.
    for p in range(len(products)):
        prod = products[p]
        sup = data['suppliers'][prod['supplierIdx']]
        sch = sup_sched[prod['supplierIdx']]
        z = z_for(level_for(p))
        for s in sell_shops:
            k = js_str(s) + '|' + js_str(p)
            has_sales = data['firstSale'].get(k) is not None
            stk = stock_of(s, p)
            on_hand0 = _units_in(stk['batches'])
            if not has_sales and on_hand0 <= 0 and not stk['onOrder']:
                continue
            dem = line_demand(data, s, p, P, st, patterns[s], on_hand0)
            adj = adjustments_for(data, s, p)
            pat = patterns[s]
            rate = dem['rate']
            line = {'shop': s, 'product': p, 'supplier': prod['supplierIdx'], 'z': z, 'level': level_for(p),
                    'demand': dem, 'rate': rate, 'phi': dem['phi'], 'fday': _make_fday(rate, pat, adj), 'adj': adj,
                    'stock': stk, 'onHand': on_hand0, 'moveIn': 0, 'moveOut': 0, 'sendIn': 0, 'reasons': [],
                    'flags': list(dem['flags']), 'cases': 0, 'units': 0, 'status': 'ok', 'sched': sch,
                    'direct': sup['deliversTo'] != 'stockroom' or room < 0}
            lines.append(line)
            line_at[k] = line

    def mu(line, a, b):
        t = 0
        fday = line['fday']
        for d in range(a, b):
            t += fday(d)
        return t

    def arrivals_of(line):
        prod = products[line['product']]
        out = []
        for o in line['stock']['onOrder']:
            day = P if o['due'] is None or o['due'] < P else o['due']
            out.append({'day': day, 'qty': o['qty'],
                        'last': day + prod['shelfLife'] - 1 - margin if prod['shelfLife'] else None})
        return out

    def on_order_split(line):
        before = 0
        later = 0
        for o in line['stock']['onOrder']:
            if o['due'] is None or o['due'] <= line['sched']['delivery']:
                before += o['qty']
            elif o['due'] < line['sched']['nextDelivery']:
                later += o['qty']
        return {'before': before, 'later': later}

    # the numbers an order is based on, from the line's current stock
    def evaluate(line):
        sch = line['sched']
        A1 = sch['delivery']
        A2 = sch['nextDelivery']
        prod = products[line['product']]
        arr = arrivals_of(line)
        sell_days = life_that_matters(prod, margin, A2 - A1)
        horizon = js_max(A2, A1 + sell_days if sell_days else A2)
        sim = simulate(line['stock']['batches'], arr, line['fday'], P, horizon)
        mu_pre = mu(line, P, A1)
        mu_cycle = mu(line, A1, A2)
        mu_all = mu_pre + mu_cycle
        sd = js_sqrt(line['phi'] * mu_all)
        ss = line['z'] * sd
        floor = js_max(ss, prod['minShelf'] or 0)
        sim_a2 = simulate(line['stock']['batches'], arr, line['fday'], P, A2)
        unmet_pre = sum_unmet(sim, P, A1)
        unmet_cycle = sum_unmet(sim, A1, A2)
        left_at_a2 = sim_a2['left']
        qraw = js_max(0, unmet_cycle + js_max(0, floor - left_at_a2))
        cap = sum_unmet(sim, A1, A1 + sell_days) + (js_max(0, floor - left_at_a2) if sell_days > A2 - A1 else 0) \
            if sell_days else None
        split = on_order_split(line)
        avail = _units_in(line['stock']['batches']) + split['before']
        sd_pre = js_sqrt(line['phi'] * mu_pre)
        if mu_pre <= 0:
            p_short = 0
        elif sd_pre > 0:
            p_short = 1 - normal_cdf((avail - mu_pre + 0.5) / sd_pre)
        else:
            p_short = 1 if avail < mu_pre else 0
        urgent = js_max(0, mu_pre + line['z'] * sd_pre - avail)
        return {'A1': A1, 'A2': A2, 'muPre': mu_pre, 'muCycle': mu_cycle, 'ss': ss, 'floor': floor,
                'unmetPre': unmet_pre, 'unmetCycle': unmet_cycle, 'leftAtA2': left_at_a2, 'qraw': qraw,
                'cover': unmet_cycle, 'cap': cap, 'pShort': p_short, 'urgent': urgent,
                'wasteBeforeA2': sim_a2['wasted'], 'sellDays': sell_days, 'spare': js_max(0, left_at_a2 - floor)}

    # Take units out of a shop's stock and give them to another shop. 'oldest' moves the
    # nearest best-before dates first; 'freshest' moves the latest, never anything that
    # would go out of date before good_until.
    def transfer(frm, to, qty, prefer, good_until):
        left = qty
        moved = []
        frm['stock']['batches'].sort(key=_last_or_late)
        order = list(reversed(frm['stock']['batches'])) if prefer == 'freshest' else frm['stock']['batches']
        for b in order:
            if left <= 0:
                break
            if good_until is not None and b['last'] is not None and b['last'] < good_until:
                continue
            t = js_min(b['qty'], left)
            b['qty'] -= t
            left -= t
            moved.append({'qty': t, 'last': b['last']})
        frm['stock']['batches'] = [b for b in frm['stock']['batches'] if b['qty'] > 1e-9]
        for m in moved:
            to['stock']['batches'].append(m)
        frm['moveOut'] += qty - left
        to['moveIn'] += qty - left
        return qty - left

    # units a shop could still sell by a date, beyond all the stock it already has
    def room_by(line, last_day):
        sim = simulate(line['stock']['batches'], arrivals_of(line), line['fday'], P, last_day + 1)
        return js_floor(sum_unmet(sim, P, last_day + 1) + 1e-9)

    def last_plus_two(batches):
        m = P
        for b in batches:
            if b['last'] is not None and b['last'] + 2 > m:
                m = b['last'] + 2
        return m

    def waste_of(line):
        end = last_plus_two(line['stock']['batches'])
        if end <= P + 1:
            return []
        # simulate to the day after the last best-before date, when anything left is thrown away
        return simulate(line['stock']['batches'], arrivals_of(line), line['fday'], P, end)['wastedBatches']

    # a count far above what a line sells, or far above every other shop's count, may be a
    # slip of the finger: it is flagged, and not used to send stock to other shops
    for l in lines:
        if l['rate'] <= 0:
            continue
        others = [x['onHand'] for x in lines if x['product'] == l['product'] and x is not l and x['stock']['known']]
        max_other = -math.inf if others else 0
        for v in others:
            max_other = js_max(max_other, v)
        if l['onHand'] > js_max(50, l['rate'] * 140):
            l['suspect'] = 'weeks'
        elif (l['onHand'] >= 20 and l['onHand'] > l['rate'] * 42 and max_other >= 1
              and l['onHand'] > 3 * max_other):
            l['suspect'] = 'others'

    # ----- moves between shops before buying -----
    # Three kinds, in this order: stock that would go out of date where it is; shops that
    # would run out before their delivery; and spare stock used instead of buying more.
    # A product never moves both ways, and a shop that receives it does not also send it.
    by_product = {}
    for l in lines:
        by_product.setdefault(l['product'], []).append(l)
    product_ids = sorted(by_product)
    if js_truthy(st['moves']):
        for p in product_ids:
            group = [l for l in by_product[p] if l['stock']['known'] and products[p]['status'] == 'active']
            if len(group) < 2:
                continue
            prod = products[p]
            gave = set()
            got = set()

            def value_of(q, prod=prod):
                return js_round(q * prod['costP']) if prod['costP'] is not None else None

            # a second move of the same product between the same two shops joins the first
            def record(frm, to, qty, kind, reason, p=p, gave=gave, got=got, value_of=value_of):
                gave.add(frm['shop'])
                got.add(to['shop'])
                same = next((m for m in moves if m['product'] == p and m['from'] == frm['shop']
                             and m['to'] == to['shop']), None)
                if same:
                    same['qty'] += qty
                    same['valueP'] = value_of(same['qty'])
                    same['reason'] += ' Then ' + fmt_units(qty) + ' more. ' + reason
                    return
                moves.append({'product': p, 'from': frm['shop'], 'to': to['shop'], 'qty': qty, 'kind': kind,
                              'valueP': value_of(qty), 'reason': reason})

            # 1. stock that would go out of date where it is, to a shop that would sell it in time
            waste_by = {id(l): waste_of(l) for l in group}
            for donor in group:
                if donor.get('suspect'):
                    continue
                for wb in waste_by[id(donor)]:
                    at_risk = js_floor(wb['qty'] + 1e-9)
                    if at_risk < 2 or wb['last'] <= P:
                        continue  # nothing to gain moving stock that has to sell today
                    takers = [{'line': l, 'room': room_by(l, wb['last'])} for l in group
                              if l is not donor and l['shop'] not in gave and not waste_by[id(l)]]
                    takers = [t for t in takers if t['room'] >= 2]
                    takers.sort(key=cmp_to_key(lambda a, b: (b['room'] - a['room']) or (a['line']['shop'] - b['line']['shop'])))
                    for t in takers:
                        if at_risk < 2:
                            break
                        q = js_min(at_risk, t['room'])
                        b = next((x for x in donor['stock']['batches']
                                  if x['last'] == wb['last'] and x['qty'] >= q - 1e-9), None)
                        if not b:
                            break
                        b['qty'] -= q
                        donor['stock']['batches'] = [x for x in donor['stock']['batches'] if x['qty'] > 1e-9]
                        t['line']['stock']['batches'].append({'qty': q, 'last': wb['last']})
                        donor['moveOut'] += q
                        t['line']['moveIn'] += q
                        at_risk -= q
                        record(donor, t['line'], q, 'expiry', 'Best before ' + short_day(wb['last'] + margin) + ': ' +
                               shops[donor['shop']]['name'] + ' would not sell them in time, ' +
                               shops[t['line']['shop']]['name'] + ' should.')
            # 2. shops that will run short before the delivery, from shops with more than they need
            ev = {id(l): evaluate(l) for l in group}
            needy = [l for l in group if l['shop'] not in gave and ev[id(l)]['urgent'] >= 1]
            needy.sort(key=cmp_to_key(lambda a, b: (ev[id(b)]['urgent'] - ev[id(a)]['urgent']) or (a['shop'] - b['shop'])))
            for n in needy:
                want = js_ceil(ev[id(n)]['urgent'] - 1e-9)
                donors = [l for l in group if l is not n and l['shop'] not in got and not l.get('suspect')
                          and ev[id(l)]['spare'] >= min_move]
                donors.sort(key=cmp_to_key(lambda a, b: (ev[id(b)]['spare'] - ev[id(a)]['spare']) or (a['shop'] - b['shop'])))
                for d in donors:
                    if want < 1:
                        break
                    q = js_floor(js_min(want, ev[id(d)]['spare']) + 1e-9)
                    if q < min_move:
                        continue
                    done = transfer(d, n, q, 'oldest', P + 1)
                    if done > 0:
                        record(d, n, done, 'urgent', shops[n['shop']]['name'] +
                               ' would likely run out before the delivery on ' + short_day(n['sched']['delivery']) +
                               '; ' + shops[d['shop']]['name'] + ' has more than it needs until ' +
                               short_day(d['sched']['nextDelivery']) + '.')
                        want -= done
                        ev[id(d)] = evaluate(d)
                        ev[id(n)] = evaluate(n)
            # 3. use spare stock before buying more (only where the supplier delivers to each shop)
            if by_product[p][0]['direct']:
                ev = {id(l): evaluate(l) for l in group}
                buyers = [l for l in group if l['shop'] not in gave and ev[id(l)]['qraw'] >= min_move]
                buyers.sort(key=cmp_to_key(lambda a, b: (ev[id(b)]['qraw'] - ev[id(a)]['qraw']) or (a['shop'] - b['shop'])))
                for n in buyers:
                    want = js_floor(ev[id(n)]['qraw'] + 1e-9)
                    donors = [l for l in group if l is not n and l['shop'] not in got and not l.get('suspect')
                              and ev[id(l)]['spare'] >= min_move]
                    donors.sort(key=cmp_to_key(lambda a, b: (ev[id(b)]['spare'] - ev[id(a)]['spare']) or (a['shop'] - b['shop'])))
                    for d in donors:
                        if want < min_move:
                            break
                        q = js_floor(js_min(want, ev[id(d)]['spare']) + 1e-9)
                        if q < min_move:
                            continue
                        # only stock that will still be good at the delivery after next
                        done = transfer(d, n, q, 'freshest', n['sched']['nextDelivery'])
                        if done > 0:
                            record(d, n, done, 'spare', shops[d['shop']]['name'] + ' has ' + fmt_units(done) +
                                   ' more than it needs until ' + short_day(d['sched']['nextDelivery']) + ', so ' +
                                   shops[n['shop']]['name'] + ' can use them instead of buying more.')
                            want -= done
                            ev[id(d)] = evaluate(d)
                            ev[id(n)] = evaluate(n)

    # ----- the numbers for every line after the moves -----
    for line in lines:
        e = evaluate(line)
        line['ev'] = e
        line['onHandAfterMoves'] = _units_in(line['stock']['batches'])
        line['runOut'] = run_out_day(line['stock']['batches'], arrivals_of(line), line['fday'], P, 60)

    # ----- stockroom: send stock out to the shops, then order for everything together -----
    room_stock = {}
    if room >= 0:
        for p in product_ids + [i for i in range(len(products)) if i not in by_product]:
            x = stock_of(room, p)
            if x['batches'] or x['onOrder']:
                room_stock[p] = x
    V1 = next_day_in(van_days, P)
    V2 = next_day_in(van_days, V1 + 1)

    if room < 0:
        for si, sup in enumerate(data['suppliers']):
            if sup['deliversTo'] == 'stockroom' and any(l['supplier'] == si for l in lines):
                warnings.append({'level': 'warn', 'text': sup['name'] + ' delivers to a stockroom, but there is no '
                                 'stockroom in your stock counts. Its products are ordered for each shop instead.'})

    # ----- orders, supplier by supplier -----
    orders = [{'supplier': si, 'name': sup['name'], 'email': sup['email'], 'sched': sup_sched[si],
               'deliversTo': 'each' if sup['deliversTo'] == 'stockroom' and room < 0 else sup['deliversTo'], 'minOrderP': sup['minOrderP'], 'lines': [], 'totalP': 0, 'units': 0,
               'cases': 0, 'notes': [], 'status': 'none', 'placeholder': bool(sup.get('placeholder'))}
              for si, sup in enumerate(data['suppliers'])]

    round_up_share = st['roundUpShare']

    def round_cases(qraw, cover, cap, size, reasons):
        if qraw <= 1e-9 and cover <= 1e-9:
            return 0
        x = qraw / size
        c = js_floor(x + 1e-9)
        frac = x - c
        if frac > 1e-9:
            if frac >= js_num(round_up_share):
                c += 1
                if size > 1:
                    reasons.append('Rounded up to ' + plural(c, 'case') + ' of ' + js_str(size) + '.')
            elif size > 1:
                reasons.append('Rounded down to ' + plural(c, 'case') + ' of ' + js_str(size) +
                               ': the part case was only for the spare stock.')
        if c * size < cover - 1e-9:
            c = js_ceil(cover / size - 1e-9)
            reasons.append('Rounded up so it lasts until the next delivery.')
        if cap is not None and c > 0 and c * size > cap + 0.5 * size:
            c2 = js_max(0, js_floor((cap + 0.5 * size) / size + 1e-9))
            if c2 < c:
                reasons.append('Cut back to ' + plural(c2, 'case') + ': more would pass its best-before date before it sells.')
                c = c2
        return c

    # direct suppliers: one line per shop
    for line in lines:
        prod = products[line['product']]
        e = line['ev']
        pat = patterns[line['shop']]
        reasons = line['reasons']
        reasons.append('Sells about ' + to_fixed1(round1(line['rate'])) + ' a day' + best_day_note(pat) + '.')
        if line['demand']['stockout']:
            reasons.append(plural(len(line['demand']['stockout']), 'day') +
                           ' with no sales looked like it was out of stock, so they were left out of the average.')
        if line['demand']['outlier']:
            reasons.append(plural(len(line['demand']['outlier']), 'unusually big day') + ' (' +
                           ', '.join(short_day(o['day']) + ': ' + fmt_units(o['units']) for o in line['demand']['outlier']) +
                           ') counted at a normal busy level.')
        in_play = [a for a in line['adj'] if a['to'] >= P and a['from'] < line['sched']['nextDelivery']]
        if in_play:
            reasons.append('Calendar changes allowed for: ' + ', '.join(
                (a['label'] or 'change') + ' (' + describe_mult(a['mult']) +
                (' on ' + short_day(a['from']) if a['from'] == a['to'] else ' from ' + short_day(a['from'])) + ')'
                for a in in_play) + '.')
        if line['stock']['missing'] and line['rate'] > 0:
            reasons.append('It has no line in the stock count, so it is counted as none. If there are some on the '
                           'shelf, add them to the count.')
        if line['stock']['soldSince'] > 0:
            reasons.append(fmt_units(line['stock']['soldSince']) + ' sold since the count on ' +
                           short_day(line['stock']['counted']) + ' taken off.')
        if prod['status'] != 'active':
            line['status'] = 'stopped'
            reasons.append('Marked as discontinued, so it is not reordered.' if prod['status'] == 'discontinued'
                           else 'Marked as end of season, so it is not reordered.')
            continue
        if not line['stock']['known']:
            line['status'] = 'nocount'
            reasons.append('No stock count for this shop, so nothing is ordered.')
            continue
        if 'nosales' in line['demand']['flags'] or line['rate'] <= 0:
            line['status'] = 'dead' if line['onHandAfterMoves'] > 0 else 'ok'
            if line['onHandAfterMoves'] > 0:
                reasons.append('No sales in the last ' + js_str(H) + ' weeks, but ' +
                               fmt_units(line['onHandAfterMoves']) + ' in stock.')
            continue
        if not line['direct']:
            continue  # stockroom lines are ordered together below
        reasons.append(on_hand_sentence(line, e, P))
        if e['qraw'] > 1e-9 or e['cover'] > 1e-9:
            reasons.append('Needs ' + fmt_units(e['muCycle']) + ' to last from ' + short_day(e['A1']) +
                           ' to the delivery after on ' + short_day(e['A2']) + ', plus ' + fmt_units(e['floor']) +
                           ' spare: ' + fmt_units(e['qraw']) + ' to buy.')
        else:
            reasons.append('Enough until the delivery after next (' + short_day(e['A2']) + '): nothing to order.')
        c = round_cases(e['qraw'], e['cover'], e['cap'], prod['caseSize'], reasons)
        line['qraw'] = e['qraw']
        line['cases'] = c
        line['units'] = c * prod['caseSize']
        if e['cap'] is not None and e['sellDays'] < e['A2'] - e['A1'] and e['cover'] > e['cap'] + 0.5:
            line['flags'].append('lifeShort')
            reasons.append('Its shelf life (' + js_str(prod['shelfLife']) +
                           ' days) is shorter than the gap between deliveries, so it will likely run short before ' +
                           short_day(e['A2']) + '. Order more often if you can.')
        if c > 0:
            order_lines.append({'order': line['supplier'], 'line': line, 'shop': line['shop'],
                                'product': line['product'], 'cases': c, 'units': c * prod['caseSize'],
                                'reasons': reasons, 'auto': c})

    # stockroom suppliers: send to shops now, order the total
    for p in range(len(products)):
        prod = products[p]
        sup = data['suppliers'][prod['supplierIdx']]
        if sup['deliversTo'] != 'stockroom' or room < 0:
            continue
        group = [l for l in by_product.get(p, []) if l['stock']['known']]
        rs = room_stock.get(p) or {'batches': [], 'onOrder': []}
        if not group and not rs['batches']:
            continue
        room_batches = [{'qty': b['qty'], 'last': b['last']} for b in rs['batches']]
        room_units0 = _units_in(room_batches)
        # sends on the next van day, to cover each shop until the van after
        send_plan = []
        for l in group:
            if l['rate'] <= 0 and products[p]['minShelf'] <= 0:
                continue
            sim_v = simulate(l['stock']['batches'], arrivals_of(l), l['fday'], P, V2)
            usable_at_v1 = simulate(l['stock']['batches'], arrivals_of(l), l['fday'], P, V1)['left']
            need = mu(l, V1, V2) + js_max(l['z'] * js_sqrt(l['phi'] * mu(l, V1, V2)), prod['minShelf'] or 0)
            want = js_ceil(need - usable_at_v1 - 1e-9)
            days_cover = usable_at_v1 / js_max(0.01, l['rate']) if l['rate'] > 0 else 99
            if want >= 1 and prod['status'] == 'active':
                send_plan.append({'line': l, 'want': want, 'daysCover': days_cover,
                                  'unmetBefore': sum_unmet(sim_v, P, V1)})
        send_plan.sort(key=cmp_to_key(lambda a, b: (a['daysCover'] - b['daysCover']) or (a['line']['shop'] - b['line']['shop'])))
        avail = js_floor(room_units0 + 1e-9)
        for sp in send_plan:
            q = js_min(sp['want'], avail)
            if q >= 1:
                # take from the stockroom, oldest first
                left = q
                room_batches.sort(key=_last_or_late)
                for b in room_batches:
                    if left <= 0:
                        break
                    t = js_min(b['qty'], left)
                    if t <= 0:
                        continue
                    b['qty'] -= t
                    left -= t
                    sp['line']['stock']['batches'].append({'qty': t, 'last': b['last']})
                sp['line']['sendIn'] += q
                avail -= q
                sends.append({'product': p, 'to': sp['line']['shop'], 'qty': q, 'day': V1,
                              'valueP': js_round(q * prod['costP']) if prod['costP'] is not None else None,
                              'reason': 'Enough to last until the van on ' + short_day(V2) +
                              (' (wanted ' + js_str(sp['want']) + ', the stockroom only has ' + js_str(q) + ')'
                               if sp['want'] > q else '') + '.'})
            if sp['want'] > q:
                sp['line']['flags'].append('roomShort')
                sp['line']['reasons'].append('The stockroom cannot send all it needs before the delivery on ' +
                                             short_day(sup_sched[prod['supplierIdx']]['delivery']) + '.')
        for l in group:
            l['onHandAfterMoves'] = _units_in(l['stock']['batches'])
            l['runOut'] = run_out_day(l['stock']['batches'], arrivals_of(l), l['fday'], P, 60)
            l['ev'] = evaluate(l)
            if l['status'] in ('stopped', 'dead') or l['rate'] <= 0:
                continue
            t = fmt_units(l['onHandAfterMoves'] - l['sendIn']) + ' on the shelf'
            if l['sendIn']:
                t += ', plus ' + fmt_units(l['sendIn']) + ' from the stockroom on ' + short_day(V1)
            t += (': it will likely run out by ' + short_day(l['runOut']) + '.'
                  if l['runOut'] is not None and l['runOut'] < V2 else ': enough until the van on ' + short_day(V2) + '.')
            l['reasons'].append(t)
            l['reasons'].append('Ordered for all the shops together from ' + sup['name'] + ' (delivered to the stockroom).')
        if prod['status'] != 'active':
            continue
        # pooled: everything in the shops and the stockroom against all the shops' demand
        sch = sup_sched[prod['supplierIdx']]
        A1 = sch['delivery']
        A2 = sch['nextDelivery']
        # stock delivered to the stockroom reaches the shops on the next van, so the order is
        # measured from the first van on or after each delivery
        VA1 = next_day_in(van_days, A1)
        VA2 = next_day_in(van_days, A2)

        def fpool(d, group=group):
            t = 0
            for l in group:
                t += l['fday'](d)
            return t

        pooled = [{'qty': b['qty'], 'last': b['last']} for b in room_batches if b['qty'] > 1e-9]
        for l in group:
            for b in l['stock']['batches']:
                pooled.append({'qty': b['qty'], 'last': b['last']})
        arr = []
        for l in group:
            for a in arrivals_of(l):
                arr.append(a)
        for o in rs['onOrder']:
            day = P if o['due'] is None or o['due'] < P else o['due']
            arr.append({'day': day, 'qty': o['qty'],
                        'last': day + prod['shelfLife'] - 1 - margin if prod['shelfLife'] else None})
        sell_days = life_that_matters(prod, margin, VA2 - VA1)
        horizon = js_max(VA2, A1 + sell_days if sell_days else VA2)
        sim = simulate(pooled, arr, fpool, P, horizon)
        sim_a2 = simulate(pooled, arr, fpool, P, VA2)
        var_sum = 0
        mu_cycle = 0
        min_shelf = 0
        for l in group:
            var_sum += l['phi'] * mu(l, P, VA2)
            mu_cycle += mu(l, VA1, VA2)
            if l['rate'] > 0:
                min_shelf += prod['minShelf'] or 0
        z = z_for(level_for(p))
        ss = z * js_sqrt(var_sum)
        floor = js_max(ss, min_shelf)
        unmet_cycle = sum_unmet(sim, VA1, VA2)
        qraw = js_max(0, unmet_cycle + js_max(0, floor - sim_a2['left']))
        cap = sum_unmet(sim, VA1, A1 + sell_days) + (js_max(0, floor - sim_a2['left']) if A1 + sell_days > VA2 else 0) \
            if sell_days else None
        reasons = []
        total_rate = 0
        for l in group:
            total_rate = total_rate + l['rate']
        if total_rate <= 0 and qraw <= 0:
            continue
        reasons.append('All shops together sell about ' + to_fixed1(round1(total_rate)) + ' a day. ' +
                       fmt_units(_units_in(pooled)) + ' in the shops and the stockroom' +
                       (' (' + fmt_units(room_units0) + ' in the stockroom before today\'s sends)'
                        if rs['batches'] else '') + '.')
        reasons.append('Needs ' + fmt_units(mu_cycle) + ' to last from ' + short_day(VA1) + ' to ' + short_day(VA2) +
                       ', plus ' + fmt_units(floor) + ' spare across the shops: ' + fmt_units(qraw) + ' to buy.' +
                       (' (Delivered to the stockroom on ' + short_day(A1) + ', it reaches the shops on the van on ' +
                        short_day(VA1) + '.)' if VA1 != A1 else ''))
        c = round_cases(qraw, unmet_cycle, cap, prod['caseSize'], reasons)
        pseudo = {'shop': room, 'product': p, 'supplier': prod['supplierIdx'], 'pooled': True, 'rate': total_rate,
                  'ev': {'A1': A1, 'A2': A2, 'muCycle': mu_cycle, 'floor': floor, 'qraw': qraw, 'cover': unmet_cycle,
                         'cap': cap, 'leftAtA2': sim_a2['left']}}
        if c > 0:
            order_lines.append({'order': prod['supplierIdx'], 'line': pseudo, 'shop': room if room >= 0 else None,
                                'product': p, 'cases': c, 'units': c * prod['caseSize'], 'reasons': reasons,
                                'auto': c, 'pooled': True})

    # ----- overrides typed by the person -----
    ov = (settings_in.get('overrides') if settings_in else None) or {}

    def product_label(p):
        return products[p]['sku'] or products[p]['name']

    for ol in order_lines:
        key = data['suppliers'][ol['order']]['name'] + '|' + ('*' if ol.get('pooled') else shops[ol['shop']]['name']) + \
            '|' + product_label(ol['product'])
        ol['key'] = key
        if ov.get(key) is not None:
            ol['cases'] = js_max(0, js_round(js_num(ov[key])))
            ol['units'] = ol['cases'] * products[ol['product']]['caseSize']
            ol['overridden'] = True
    # lines the person added that the plan did not suggest
    for key in js_keys(ov):
        if any(ol.get('key') == key for ol in order_lines):
            continue
        parts = key.split('|')
        part = parts + [None] * (3 - len(parts))
        si = next((i for i, s in enumerate(data['suppliers']) if s['name'] == part[0]), -1)
        p = next((i for i, x in enumerate(products) if (x['sku'] or x['name']) == part[2]), -1)
        if si < 0 or p < 0 or js_num(ov[key]) <= 0:
            continue
        if part[1] == '*':
            shop_idx = room if room >= 0 else None
        else:
            shop_idx = next((i for i, s in enumerate(shops) if s['name'] == part[1]), -1)
        if shop_idx == -1:
            continue
        cases = js_round(js_num(ov[key]))
        order_lines.append({'order': si, 'line': None, 'shop': shop_idx, 'product': p, 'cases': cases,
                            'units': cases * products[p]['caseSize'], 'reasons': ['Added by you.'], 'auto': 0,
                            'overridden': True, 'pooled': part[1] == '*', 'key': key})

    def line_cost(ol):
        cost = products[ol['product']]['costP']
        return ol['units'] * cost if cost is not None else 0

    # days of selling the line would hold at the delivery after next, with this order
    def cover_days_after(ol):
        r = ol['line']['rate'] if ol['line'] else 0
        if not ol['line'] or r <= 0:
            return 999
        return (js_max(0, ol['line']['ev']['leftAtA2']) + ol['units']) / r

    def total_cost(ols):
        t = 0
        for ol in ols:
            t = t + line_cost(ol)
        return t

    # ----- minimum order values -----
    for o in orders:
        ls = [ol for ol in order_lines if ol['order'] == o['supplier'] and ol['cases'] > 0]
        total = total_cost(ls)
        if not ls or not o['minOrderP'] or total >= o['minOrderP']:
            continue
        all_spare = all(not ol['line'] or (ol['line'].get('ev') and ol['line']['ev']['cover'] <= 1e-9) for ol in ls)
        if js_truthy(st['topUp']):
            before = total
            guard = 0
            while total < o['minOrderP'] and guard < 500:
                guard += 1
                # add a case to the line that would run out soonest, never past its best-before date
                cands = []
                for ol in order_lines:
                    size = products[ol['product']]['caseSize']
                    cost = products[ol['product']]['costP']
                    if ol['order'] == o['supplier'] and ol['line'] and not ol.get('overridden') and \
                            cost is not None and cost > 0 and \
                            (ol['line']['ev']['cap'] is None or (ol['cases'] + 1) * size <= ol['line']['ev']['cap'] + 0.5 * size):
                        cands.append(ol)
                if not cands:
                    break
                cands.sort(key=cmp_to_key(lambda a, b: (cover_days_after(a) - cover_days_after(b)) or
                                          (a['product'] - b['product']) or ((a['shop'] or 0) - (b['shop'] or 0))))
                pick = cands[0]
                pick['cases'] += 1
                pick['units'] = pick['cases'] * products[pick['product']]['caseSize']
                pick['toppedUp'] = (pick.get('toppedUp') or 0) + 1
                total = total_cost([ol for ol in order_lines if ol['order'] == o['supplier'] and ol['cases'] > 0])
            for ol in order_lines:
                if ol['order'] == o['supplier'] and ol.get('toppedUp'):
                    ol['reasons'].append('Added ' + plural(ol['toppedUp'], 'case') + ' to reach the ' +
                                         money(o['minOrderP'], st['currency']) + ' minimum order.')
            if total < o['minOrderP']:
                o['notes'].append('Still under the ' + money(o['minOrderP'], st['currency']) + ' minimum: nothing else '
                                  'can be added without it going out of date. Ask the supplier, or add it to the next order.')
            else:
                o['notes'].append('Topped up from ' + money(before, st['currency']) + ' to reach the ' +
                                  money(o['minOrderP'], st['currency']) + ' minimum order.')
        else:
            o['notes'].append('Under the ' + money(o['minOrderP'], st['currency']) + ' minimum order.')
        if all_spare:
            o['notes'].append('Nothing in this order runs out before ' + short_day(o['sched']['nextOrderDay']) +
                              ', so you could skip it and order then instead.')

    # ----- budget -----
    budget = st['budgetP']
    if isinstance(budget, str):
        budget = js_num(budget)  # JavaScript compares and formats a typed budget as a number
    if budget is not None and budget > 0:
        total = total_cost(order_lines)
        guard = 0
        trimmed = {}
        while total > budget and guard < 2000:
            guard += 1
            cands = [ol for ol in order_lines if ol['cases'] > 0 and ol['line'] and not ol.get('overridden') and
                     (ol['cases'] - 1) * products[ol['product']]['caseSize'] >= (ol['line']['ev']['cover'] or 0) - 1e-9]
            if not cands:
                break
            cands.sort(key=cmp_to_key(lambda a, b: (cover_days_after(b) - cover_days_after(a)) or
                                      (a['product'] - b['product']) or ((a['shop'] or 0) - (b['shop'] or 0))))
            pick = cands[0]
            pick['cases'] -= 1
            pick['units'] = pick['cases'] * products[pick['product']]['caseSize']
            trimmed[pick['key']] = (trimmed.get(pick['key']) or 0) + 1
            total = total_cost(order_lines)
        for ol in order_lines:
            if trimmed.get(ol['key']):
                ol['reasons'].append('Cut by ' + plural(trimmed[ol['key']], 'case') + ' to keep within your budget of ' +
                                     money(budget, st['currency']) + ' (it still lasts until the next delivery).')
        if total > budget:
            warnings.append({'level': 'warn', 'text': 'The orders come to ' + money(total, st['currency']) +
                             ', over your budget of ' + money(budget, st['currency']) +
                             ', even after cutting everything that is only spare stock.'})

    # ----- finish the orders -----
    for ol in order_lines:
        prod = products[ol['product']]
        o = orders[ol['order']]
        # a line cut to nothing by the budget or by hand is no longer on the order
        if ol['line'] and not ol.get('pooled'):
            ol['line']['cases'] = js_max(0, ol['cases'])
            ol['line']['units'] = js_max(0, ol['units'])
        if ol['cases'] <= 0:
            continue
        cost_p = prod['costP']
        o['lines'].append({'shop': ol['shop'],
                           'shopName': shops[ol['shop']]['name'] if ol['shop'] is not None and ol['shop'] >= 0 else 'Shops',
                           'product': ol['product'], 'sku': prod['sku'], 'name': prod['name'], 'cases': ol['cases'],
                           'caseSize': prod['caseSize'], 'units': ol['units'], 'costP': cost_p,
                           'lineP': ol['units'] * cost_p if cost_p is not None else None, 'reasons': ol['reasons'],
                           'overridden': bool(ol.get('overridden')), 'auto': ol['auto'], 'key': ol['key'],
                           'pooled': bool(ol.get('pooled')), 'toppedUp': ol.get('toppedUp') or 0})
    for o in orders:
        o['lines'].sort(key=cmp_to_key(lambda a, b: _cmp(a['shopName'], b['shopName']) or _cmp(a['name'], b['name'])))
        total_p = 0
        units = 0
        cases = 0
        for l in o['lines']:
            total_p = total_p + (l['lineP'] or 0)
            units = units + l['units']
            cases = cases + l['cases']
        o['totalP'] = total_p
        o['units'] = units
        o['cases'] = cases
        o['missingCost'] = len([l for l in o['lines'] if l['costP'] is None])
        if o['lines']:
            if o['placeholder']:
                o['status'] = 'nosupplier'
            elif o['minOrderP'] and o['totalP'] < o['minOrderP']:
                o['status'] = 'undermin'
            else:
                o['status'] = 'ready'
        else:
            o['status'] = 'none'
        if o['lines'] and not o['sched']['today']:
            o['notes'].insert(0, 'Not due today: the next order day is ' + long_day(o['sched']['orderDay']) +
                              '. This is what to order then, based on today\'s stock.')
        if o['missingCost']:
            o['notes'].append(plural(o['missingCost'], 'line') + ' with no cost price, so the total is too low.')
        sup = data['suppliers'][o['supplier']]
        if sup['orderDaysAssumed'] and not sup.get('placeholder'):
            o['notes'].append('No order days given: assumed any day.')
        if sup['leadAssumed'] and not sup.get('placeholder'):
            o['notes'].append('No lead time given: assumed 2 days.')

    # ----- statuses and the expiry watch -----
    for line in lines:
        if line['status'] in ('stopped', 'nocount', 'dead'):
            continue
        e = line.get('ev')
        if not e:
            continue
        prod = products[line['product']]
        # what still goes out of date after the moves
        last_any = last_plus_two(line['stock']['batches'])
        if last_any > P + 1:
            sim = simulate(line['stock']['batches'], arrivals_of(line), line['fday'], P, last_any)
            for wb in sim['wastedBatches']:
                q = js_floor(wb['qty'] + 1e-9)
                if q >= 1:
                    expiry.append({'shop': line['shop'], 'product': line['product'], 'qty': q, 'last': wb['last'],
                                   'bestBefore': wb['last'] + margin,
                                   'valueP': q * prod['costP'] if prod['costP'] is not None else None})
        at_risk = 0
        for x in expiry:
            if x['shop'] == line['shop'] and x['product'] == line['product']:
                at_risk = at_risk + x['qty']
        line['atRisk'] = at_risk
        # a shop supplied from the stockroom only has to last until the next van
        until = e['A1'] if line['direct'] else V2
        line['shortUntil'] = until
        if line['onHandAfterMoves'] <= 0 and line['rate'] > 0:
            line['status'] = 'out'
        elif line['runOut'] is not None and line['runOut'] < until:
            line['status'] = 'short'
        elif line['direct'] and e['pShort'] >= 0.5 and line['rate'] > 0:
            line['status'] = 'short'
        elif at_risk >= 1:
            line['status'] = 'over'
        elif line['cases'] > 0 or line['sendIn'] > 0:
            line['status'] = 'order'
        elif line['rate'] > 0 and e['leftAtA2'] > e['floor'] + js_max(4, mu(line, e['A1'], e['A2']) * 3):
            line['status'] = 'over'
        else:
            line['status'] = 'ok'
    expiry.sort(key=cmp_to_key(lambda a, b: (a['last'] - b['last']) or (a['shop'] - b['shop']) or (a['product'] - b['product'])))

    # products in the files with no supplier or not on the product list
    no_supplier_lines = [o for o in orders if o['placeholder'] and o['lines']]
    if no_supplier_lines:
        warnings.append({'level': 'warn', 'text': plural(len(no_supplier_lines[0]['lines']), 'line') +
                         ' to buy have no supplier: add a product list with a Supplier column to turn them into orders.'})
    if data['unmatched']:
        warnings.append({'level': 'warn', 'text': plural(len(data['unmatched']), 'product name') +
                         ' in your sales or counts are not on your product list, so they are left out. '
                         'Match them on the Files page.'})
    if not data['hasCatalogue']:
        warnings.append({'level': 'warn', 'text': 'No product list loaded: case sizes, costs and suppliers are unknown, '
                         'so everything is ordered in single units.'})
    if P <= (P - 1 if data['lastDay'] is None else data['lastDay']):
        warnings.append({'level': 'note', 'text': 'The order date is on or before the last day of sales in your files; '
                         'sales from that day on are ignored for the forecast.'})

    checks = build_checks(data, orders, lines, by_product, P, room)
    summary = summarise(orders, moves, sends, expiry, lines, P, st)
    summary['checks'] = len([c for c in checks if c['level'] == 'warn'])
    return {'planDate': P, 'settings': st, 'checks': checks, 'shops': shops, 'sellShops': sell_shops, 'room': room, 'products': products,
            'suppliers': data['suppliers'], 'lines': lines, 'orders': orders, 'moves': moves, 'sends': sends,
            'expiry': expiry, 'warnings': warnings, 'summary': summary, 'patterns': patterns,
            'van': {'first': V1, 'next': V2}, 'historyWeeks': H}


# Shelf life only limits an order when it is short compared with the gap between deliveries;
# long-life stock (a few months) is treated as keeping.
def build_checks(data, orders, lines, by_product, P, room):
    """Things to look at before sending: quantities that look too big, counts that look like
    typos or are old, sales that have suddenly jumped, products missing from a count, and
    suppliers with no email address."""
    shops = data['shops']
    products = data['products']
    out = []
    # stock in the stockroom that no supplier route ever sends out to the shops
    if room >= 0:
        by_sup = {}
        for p in range(len(products)):
            si = products[p]['supplierIdx']
            sup = data['suppliers'][si] if js_is_number(si) and 0 <= si < len(data['suppliers']) else None
            if not sup or sup['deliversTo'] == 'stockroom' or products[p]['status'] != 'active':
                continue
            x = data['stock'].get(js_str(room) + '|' + js_str(p))
            units = 0
            if x:
                for b in x['batches']:
                    units = units + b['qty']
            if units > 0:
                by_sup.setdefault(si, []).append({'p': p, 'units': units})
        for si in sorted(by_sup):
            sup = data['suppliers'][si]
            lst = by_sup[si]
            first = lst[0]
            out.append({'level': 'warn', 'kind': 'room', 'supplier': sup['name'],
                        'text': shops[room]['name'] + ' holds ' + fmt_units(first['units']) + ' ' +
                        products[first['p']]['name'] +
                        (' and ' + plural(len(lst) - 1, 'more product') if len(lst) > 1 else '') +
                        ' from ' + sup['name'] + ', which delivers to each shop, so the plan does not send any of it '
                        'out. If the van takes it to the shops, set ' + sup['name'] + ' to deliver to ' +
                        shops[room]['name'] + '.'})

    def line_for(shop, product):
        for x in lines:
            if x['shop'] == shop and x['product'] == product:
                return x
        return None
    for o in orders:
        for l in o['lines']:
            if l['pooled']:
                rate = 0
                for x in by_product.get(l['product'], []):
                    rate = rate + x['rate']
            else:
                found = line_for(l['shop'], l['product'])
                rate = (found['rate'] if found else 0) or 0
            where = l['name'] + ('' if l['pooled'] else ' for ' + l['shopName'])
            if rate > 0 and l['units'] > rate * 28 and l['units'] > products[l['product']]['caseSize']:
                weeks = js_round(l['units'] / (rate * 7))
                out.append({'level': 'warn', 'kind': 'big', 'supplier': o['name'], 'key': l['key'],
                            'shop': None if l['pooled'] else l['shop'], 'product': l['product'],
                            'text': where + ': ' + plural(l['units'], 'unit') + ' is about ' + plural(weeks, 'week') +
                            ' of sales' + (' (a quantity you set)' if l['overridden'] else '') +
                            '. Check it before you send the order.'})
            elif rate <= 0 and l['units'] > 0:
                out.append({'level': 'warn', 'kind': 'big', 'supplier': o['name'], 'key': l['key'],
                            'shop': None if l['pooled'] else l['shop'], 'product': l['product'],
                            'text': where + ': ' + plural(l['units'], 'unit') + ' on the order, but no recent sales. '
                            'Check it is wanted.'})
        if o['lines'] and not o['placeholder'] and not o['email']:
            out.append({'level': 'note', 'kind': 'email', 'supplier': o['name'],
                        'text': o['name'] + ' has no email address in your supplier list, so its email draft has no '
                        '"To" address.'})
    for line in lines:
        p = products[line['product']]
        s = shops[line['shop']]
        if line.get('suspect') == 'weeks':
            out.append({'level': 'warn', 'kind': 'count', 'shop': line['shop'], 'product': line['product'],
                        'text': p['name'] + ' at ' + s['name'] + ': ' + fmt_units(line['onHand']) + ' counted is over '
                        '20 weeks of sales. Check the count: a slip of the finger here holds back the order, so none '
                        'of it is moved to other shops until it is fixed.'})
        elif line.get('suspect') == 'others':
            out.append({'level': 'warn', 'kind': 'count', 'shop': line['shop'], 'product': line['product'],
                        'text': p['name'] + ' at ' + s['name'] + ': ' + fmt_units(line['onHand']) + ' counted is about ' +
                        plural(js_round(line['onHand'] / (line['rate'] * 7)), 'week') + ' of sales and over three '
                        'times any other shop\'s count. Check the count: none of it is moved to other shops until it '
                        'is fixed.'})
        usual_week = line['rate'] * 7
        last7 = line['demand']['last7']
        if last7 >= 10 and usual_week > 0 and last7 >= 2 * usual_week:
            out.append({'level': 'note', 'kind': 'jump', 'shop': line['shop'], 'product': line['product'],
                        'text': p['name'] + ' at ' + s['name'] + ': ' + fmt_units(last7) + ' sold in the last week, '
                        'about ' + js_str(js_round(last7 / usual_week * 10) / 10) + ' times its usual. If that will '
                        'last, add to the order: the plan follows a jump only part of the way.'})
    for i, s in enumerate(shops):
        if s['isStockroom'] or not s['counted']:
            continue
        missing = [l for l in lines if l['shop'] == i and l['stock']['missing'] and l['rate'] > 0
                   and products[l['product']]['status'] == 'active']
        if missing:
            names = ', '.join(products[l['product']]['name'] for l in missing[:4]) + \
                (' and ' + js_str(len(missing) - 4) + ' more' if len(missing) > 4 else '')
            one = len(missing) == 1
            out.append({'level': 'warn', 'kind': 'missing', 'shop': i,
                        'text': s['name'] + ': ' + plural(len(missing), 'product') + ' that ' +
                        ('sells' if one else 'sell') + ' there ' + ('is' if one else 'are') + ' not in its count, so ' +
                        ('it is' if one else 'they are') + ' counted as none: ' + names + '. Add ' +
                        ('it' if one else 'them') + ' if there are some on the shelf.'})
        counted = None
        for k in list(data['stock'].keys()):
            if int(k.split('|')[0]) != i:
                continue
            c = data['stock'][k]['counted']
            if c is not None and (counted is None or c > counted):
                counted = c
        if counted is not None and counted < P - 3:
            out.append({'level': 'note', 'kind': 'old', 'shop': i,
                        'text': s['name'] + ' was counted on ' + _YEAR_AT_END.sub('', long_day(counted), count=1) + ', ' +
                        plural(P - counted, 'day') + ' before the order. Sales since then are taken off, but a fresh '
                        'count is safer.'})
    out.sort(key=lambda c: 0 if c['level'] == 'warn' else 1)
    return out


def life_that_matters(prod, margin, cycle):
    if not prod['shelfLife']:
        return None
    days = js_max(1, prod['shelfLife'] - margin)
    return None if days > 3 * cycle + 28 else days


def best_day_note(pat):
    if not pat:
        return ''
    best = -1
    best_f = 0
    for wd in range(7):
        if pat['factor'][wd] > best_f:
            best_f = pat['factor'][wd]
            best = wd
    if best < 0 or best_f < 1.25:
        return ''
    return ', most on ' + WEEKDAYS[best] + 's'


def describe_mult(m):
    if m == 0:
        return 'closed'
    pct = js_round((m - 1) * 100)
    return ('+' if pct >= 0 else '') + js_str(pct) + '%'


def on_hand_sentence(line, e, P):
    have = fmt_units(line['onHandAfterMoves'])
    s = have + ' on the shelf'
    if line['moveIn']:
        s += ' after ' + fmt_units(line['moveIn']) + ' moved in'
    if line['moveOut']:
        s += ' after ' + fmt_units(line['moveOut']) + ' moved out'
    if line['runOut'] is not None and line['runOut'] < e['A1']:
        s += ' will likely run out by ' + short_day(line['runOut']) + ', before the delivery on ' + short_day(e['A1']) + '.'
    else:
        s += ' should last until the delivery on ' + short_day(e['A1']) + '.'
    return s[:1].upper() + s[1:]


def _sum(values):
    """[...].reduce((a, x) => a + x, 0): added in order, as the app does."""
    t = 0
    for v in values:
        t = t + v
    return t


def summarise(orders, moves, sends, expiry, lines, P, st):
    real = [o for o in orders if o['lines'] and not o['placeholder']]
    today = [o for o in real if o['sched']['today']]
    total_p = _sum(o['totalP'] for o in real)
    moved_units = _sum(m['qty'] for m in moves)
    moved_value = _sum(m['valueP'] or 0 for m in moves)
    short = [l for l in lines if l['status'] in ('short', 'out')]
    risk = _sum(x['qty'] for x in expiry)
    risk_value = _sum(x['valueP'] or 0 for x in expiry)
    return {'orders': len(real), 'ordersToday': len(today), 'totalP': total_p,
            'todayP': _sum(o['totalP'] for o in today), 'moves': len(moves), 'movedUnits': moved_units,
            'movedValueP': moved_value, 'sends': len(sends), 'sentUnits': _sum(x['qty'] for x in sends),
            'shortLines': len(short), 'atRiskUnits': risk, 'atRiskValueP': risk_value, 'lines': len(lines),
            'cases': _sum(o['cases'] for o in real)}


# One sentence for the top of the page.
def headline(result):
    s = result['summary']
    cur = result['settings']['currency']
    no_supplier = sum(len(o['lines']) for o in result['orders'] if o['placeholder'])
    tail = (' ' + plural(no_supplier, 'line') + ' to buy ' + ('has' if no_supplier == 1 else 'have') +
            ' no supplier yet.') if no_supplier else ''
    if not s['orders']:
        return ('No orders yet.' if no_supplier else
                'Nothing needs ordering: every shop has enough until its next deliveries.') + tail
    t = ('One order' if s['orders'] == 1 else number_word(s['orders']) + ' orders') + ' worth ' + \
        money(s['totalP'], cur) + ' keep ' + \
        ('the shop' if len(result['sellShops']) == 1 else number_word(len(result['sellShops'])).lower() + ' shops') + \
        ' stocked to the next deliveries'
    if s['movedUnits'] > 0:
        t += ', and ' + fmt_units(s['movedUnits']) + ' units move between shops instead of being bought'
    return t + '.' + tail


_YEAR_AT_END = js_re(r' \d{4}$')


def _esc(x):
    return js_string(x).replace('&', '&amp;').replace('<', '&lt;')


# The one-line result under the big headline, as plain text and with the figures marked up.
def hero_line(result):
    cur = result['settings']['currency']
    real = [o for o in result['orders'] if o['lines'] and not o['placeholder']]
    today = [o for o in real if o['sched']['today']]
    later = [o for o in real if not o['sched']['today']]
    moved = result['summary']['movedUnits']
    parts = []
    html = []
    lead = 'On ' + _YEAR_AT_END.sub('', long_day(result['planDate']), count=1) + ': '
    no_supplier = sum(len(o['lines']) for o in result['orders'] if o['placeholder'])
    if not real and not no_supplier:
        t = lead + 'nothing needs ordering; every shop has enough until its next deliveries.'
        return {'fact': t, 'html': _esc(t)}
    if no_supplier:
        t = plural(no_supplier, 'line') + ' to buy with no supplier yet'
        parts.append(t)
        html.append('<strong>' + _esc(t) + '</strong>')
    if today:
        t = number_word(len(today)).lower() + ' ' + ('order' if len(today) == 1 else 'orders') + \
            ' to send today worth ' + money(_sum(o['totalP'] for o in today), cur)
        parts.append(t)
        html.append('<strong>' + _esc(t) + '</strong>')
    if later:
        last = 0
        for o in later:
            last = js_max(last, o['sched']['orderDay'])
        t = (number_word(len(later)).lower() + ' more' if today else
             number_word(len(later)).lower() + (' order' if len(later) == 1 else ' orders')) + \
            ' due by ' + WEEKDAYS[weekday(last)]
        parts.append(t)
        html.append(_esc(t))
    if moved > 0:
        t = fmt_units(moved) + ' units to move between shops first'
        parts.append(t)
        html.append('<strong>' + _esc(t) + '</strong>')

    # a; a and b; a, b and c
    def join(arr):
        return ''.join(arr) if len(arr) < 2 else ', '.join(arr[:-1]) + ' and ' + arr[-1]

    return {'fact': lead + join(parts) + '.', 'html': _esc(lead) + join(html) + '.'}


def number_word(n):
    w = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve']
    return w[n] if n < len(w) else js_str(n)


# The whole job in one call: read the files, put them together, plan.
def run(files, settings=None, choices=None, file_options=None, today=None, overrides=None):
    """Read the files, put them together and plan, as the app's run(fileInputs, opts) does.

    files is a list of {'name', 'text'}; settings, choices and file_options are the
    app's settings, choices and fileOptions; today is a day number or None.
    """
    settings = settings or {}
    file_options = file_options or {}
    year_hint = parse_iso_day(settings.get('planDate')) or today or None
    read = []
    for f in files:
        fo = file_options.get(f['name']) or {}
        r = read_file(f['name'], f['text'], {'kind': fo.get('kind'), 'mapping': fo.get('mapping'), 'yearHint': year_hint})
        if js_truthy(fo.get('ignored')):
            r['ignored'] = True
        read.append(r)
    data = assemble(read, choices or {})
    # calendar changes typed into the app rather than loaded from a file
    for x in settings.get('extraAdjustments') or []:
        a = adjustment_from_form(x)
        if a:
            a['typed'] = True
            data['adjustments'].append(a)
    plan_settings = dict(settings)
    plan_settings['today'] = today
    plan_settings['overrides'] = settings.get('overrides') if js_truthy(settings.get('overrides')) else overrides
    result = plan(data, plan_settings)
    result['files'] = read
    result['data'] = data
    return result


# ---------------------------------------------------------------------------
# Part 4: what you take away. Purchase orders as CSV, email drafts and text,
# the moves as a pick list, the full working, a calendar and a plan file.
# ---------------------------------------------------------------------------

_NOT_SLUG = js_re(r'[^a-z0-9]+', 'g')


def slug(s):
    return _NOT_SLUG.sub('-', (js_string(s) if js_truthy(s) else '').lower()).strip('-') or 'order'


def order_file_name(result, o, ext):
    return 'order-' + slug(o['name']) + '-' + iso_day(o['sched']['orderDay']) + '.' + ext


def deliver_to_name(result, o):
    if o['deliversTo'] == 'stockroom' and result['room'] >= 0:
        return result['shops'][result['room']]['name']
    if o['deliversTo'] == 'stockroom':
        return 'Stockroom'
    return 'Each shop'


def order_rows(result, o):
    rows = []
    for l in o['lines']:
        rows.append([o['name'], iso_day(o['sched']['orderDay']), iso_day(o['sched']['delivery']),
                     deliver_to_name(result, o) if l['pooled'] else l['shopName'], l['sku'], l['name'], l['cases'],
                     l['caseSize'], l['units'], plain_money(l['costP']), plain_money(l['lineP'])])
    return rows


ORDER_HEADER = ['Supplier', 'Order day', 'Delivery day', 'Deliver to', 'SKU', 'Product', 'Cases', 'Case size',
                'Units', 'Unit cost', 'Line cost']


def order_csv(result, o):
    return to_csv([ORDER_HEADER] + order_rows(result, o))


def all_orders_csv(result):
    rows = [ORDER_HEADER]
    for o in result['orders']:
        if o['lines']:
            rows = rows + order_rows(result, o)
    return to_csv(rows)


def group_by_shop(o):
    groups = []
    at = {}
    for l in o['lines']:
        k = '*' if l['pooled'] else l['shopName']
        if at.get(k) is None:
            at[k] = len(groups)
            groups.append({'name': None if l['pooled'] else l['shopName'], 'lines': []})
        groups[at[k]]['lines'].append(l)
    return groups


def pad_right(s, n):
    s = js_string(s)
    while len(s) < n:
        s += ' '
    return s


# The order written out, ready to paste into an email or a supplier's portal.
def order_text(result, o):
    cur = result['settings']['currency']
    sig = js_trim(js_string(result['settings']['signature']) if js_truthy(result['settings']['signature']) else '')
    out = []
    out.append('Hello,')
    out.append('')
    out.append('Please could we order the following for delivery on ' + long_day(o['sched']['delivery']) + '.')
    out.append('')
    for g in group_by_shop(o):
        out.append('Deliver to: ' + (g['name'] or deliver_to_name(result, o)))
        for l in g['lines']:
            qty = js_str(l['cases']) + ' x case of ' + js_str(l['caseSize']) if l['caseSize'] > 1 else js_str(l['units']) + ' x'
            out.append('  ' + pad_right(qty, 16) + ' ' + l['name'] + (' (' + l['sku'] + ')' if l['sku'] else ''))
        out.append('')
    out.append('Total: ' + plural(o['cases'], 'case') + ', ' + plural(o['units'], 'unit') +
               (', ' + money(o['totalP'], cur) + ' at our list prices' if o['totalP'] else '') + '.')
    out.append('')
    out.append('Thank you,')
    if sig:
        out.append(sig)
    return '\n'.join(out) + '\n'


# An email draft that opens in Outlook, Apple Mail or Thunderbird ready to send.
def order_eml(result, o):
    headers = []
    if o['email']:
        headers.append('To: ' + o['email'])
    headers.append('Subject: Order for delivery on ' + long_day(o['sched']['delivery']))
    headers.append('X-Unsent: 1')
    headers.append('MIME-Version: 1.0')
    headers.append('Content-Type: text/plain; charset=utf-8')
    headers.append('Content-Transfer-Encoding: 8bit')
    return '\r\n'.join(headers) + '\r\n\r\n' + order_text(result, o).replace('\n', '\r\n')


def moves_csv(result):
    rows = [['Day', 'From', 'To', 'SKU', 'Product', 'Units', 'Why', 'Cost value']]
    for m in result['moves']:
        p = result['products'][m['product']]
        rows.append([iso_day(result['planDate']), result['shops'][m['from']]['name'], result['shops'][m['to']]['name'],
                     p['sku'], p['name'], fmt_units(m['qty']), m['reason'], plain_money(m['valueP'])])
    for s in result['sends']:
        p = result['products'][s['product']]
        rows.append([iso_day(s['day']), result['shops'][result['room']]['name'] if result['room'] >= 0 else 'Stockroom',
                     result['shops'][s['to']]['name'], p['sku'], p['name'], fmt_units(s['qty']), s['reason'],
                     plain_money(s['valueP'])])
    return to_csv(rows)


# A pick list for whoever drives the van, grouped by where it is collected from.
def moves_text(result):
    out = []
    groups = {}
    order = []

    def add(frm, to, line, day):
        k = js_str(day) + '|' + frm + '|' + to
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(line)

    for m in result['moves']:
        p = result['products'][m['product']]
        add(result['shops'][m['from']]['name'], result['shops'][m['to']]['name'],
            fmt_units(m['qty']) + ' x ' + p['name'], result['planDate'])
    for s in result['sends']:
        p = result['products'][s['product']]
        add(result['shops'][result['room']]['name'] if result['room'] >= 0 else 'Stockroom',
            result['shops'][s['to']]['name'], fmt_units(s['qty']) + ' x ' + p['name'], s['day'])
    if not order:
        return 'No stock to move.\n'

    def by_day(a, b):
        da = js_num(a.split('|')[0])
        db = js_num(b.split('|')[0])
        return (da - db) or _cmp(a, b)

    order.sort(key=cmp_to_key(by_day))
    last_day = None
    for k in order:
        parts = k.split('|') + [None, None]
        day, frm, to = parts[0], parts[1], parts[2]
        if day != last_day:
            if last_day is not None:
                out.append('')
            out.append('Stock to move on ' + long_day(int(js_num(day))))
            last_day = day
        out.append('')
        out.append(js_string(frm) + ' to ' + js_string(to) + ':')
        for l in groups[k]:
            out.append('  ' + l)
    return '\n'.join(out) + '\n'


def expiry_csv(result):
    rows = [['Shop', 'SKU', 'Product', 'Units likely to go out of date', 'Best before', 'Cost value']]
    for x in result['expiry']:
        p = result['products'][x['product']]
        rows.append([result['shops'][x['shop']]['name'], p['sku'], p['name'], x['qty'], iso_day(x['bestBefore']),
                     plain_money(x['valueP'])])
    return to_csv(rows)


STATUS_WORDS = {
    'out': 'Out of stock', 'short': 'Runs out before the delivery', 'order': 'On this order', 'ok': 'Enough',
    'over': 'More than needed', 'dead': 'Not selling', 'stopped': 'Not reordered', 'nocount': 'Not counted',
}


# Every line with the numbers behind it, for checking in a spreadsheet.
def plan_csv(result):
    rows = [['Shop', 'SKU', 'Product', 'Supplier', 'Status', 'Sells a day', 'Days used', 'Out-of-stock days left out',
             'On hand now', 'Moved in', 'Moved out', 'From stockroom', 'Runs out', 'Next delivery', 'Delivery after',
             'Needed between deliveries', 'Spare kept', 'To buy (units)', 'Cases on this order',
             'Units on this order', 'Likely out of date', 'Why']]
    products = result['products']
    srt = sorted(result['lines'], key=cmp_to_key(
        lambda a, b: (a['shop'] - b['shop']) or _cmp(products[a['product']]['name'], products[b['product']]['name'])))
    for l in srt:
        p = products[l['product']]
        e = l.get('ev') or {}
        rows.append([result['shops'][l['shop']]['name'], p['sku'], p['name'], result['suppliers'][l['supplier']]['name'],
                     STATUS_WORDS.get(l['status']) or l['status'], round2(l['rate']), l['demand']['n'],
                     len(l['demand']['stockout']), fmt_units(l['onHandAfterMoves']), fmt_units(l['moveIn']),
                     fmt_units(l['moveOut']), fmt_units(l['sendIn']),
                     iso_day(l['runOut']) if l['runOut'] is not None else '',
                     iso_day(e['A1']) if e.get('A1') is not None else '',
                     iso_day(e['A2']) if e.get('A2') is not None else '',
                     round1(e['muCycle']) if e.get('muCycle') is not None else '',
                     round1(e['floor']) if e.get('floor') is not None else '',
                     round1(e['qraw']) if l['direct'] and e.get('qraw') is not None else '',
                     l['cases'] if l['direct'] else '', l['units'] if l['direct'] else '', l.get('atRisk') or 0,
                     ' '.join(l['reasons'])])
    return to_csv(rows)


def ics_text(s):
    return js_string(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,') \
        .replace('\r\n', '\\n').replace('\n', '\\n')


def utf8_len(ch):
    c = ord(ch)
    return 1 if c < 0x80 else (2 if c < 0x800 else (3 if c < 0x10000 else 4))


# Calendar lines longer than 75 bytes continue on the next line after a space.
def fold_line(line):
    parts = []
    cur = ''
    nbytes = 0
    for ch in line:
        n = utf8_len(ch)
        limit = 74 if parts else 75
        if nbytes + n > limit:
            parts.append(cur)
            cur = ''
            nbytes = 0
        cur += ch
        nbytes += n
    parts.append(cur)
    return '\r\n '.join(parts)


def ics_date(z):
    return iso_day(z).replace('-', '')


# Order days and deliveries as all-day calendar events.
def calendar_ics(result):
    cur = result['settings']['currency']
    stamp = ics_date(result['planDate']) + 'T000000Z'
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Order day//Purchase orders//EN', 'CALSCALE:GREGORIAN',
             'METHOD:PUBLISH', 'X-WR-CALNAME:Orders and deliveries']

    def ev(day, uid, summary, desc):
        lines.append('BEGIN:VEVENT')
        lines.append('UID:' + uid + '@order-day.local')
        lines.append('DTSTAMP:' + stamp)
        lines.append('DTSTART;VALUE=DATE:' + ics_date(day))
        lines.append('DTEND;VALUE=DATE:' + ics_date(day + 1))
        lines.append(fold_line('SUMMARY:' + ics_text(summary)))
        if desc:
            lines.append(fold_line('DESCRIPTION:' + ics_text(desc)))
        lines.append('TRANSP:TRANSPARENT')
        lines.append('END:VEVENT')

    for o in result['orders']:
        if not o['lines'] or o['placeholder']:
            continue
        what = plural(o['cases'], 'case') + (', ' + money(o['totalP'], cur) if o['totalP'] else '')
        ev(o['sched']['orderDay'], iso_day(o['sched']['orderDay']) + '-order-' + slug(o['name']),
           'Order from ' + o['name'] + ' (' + what + ')',
           'Send the order to ' + o['name'] + (' (' + o['email'] + ')' if o['email'] else '') +
           ' for delivery on ' + long_day(o['sched']['delivery']) + '.')
        listing = '\n'.join(js_str(l['cases']) + ' x ' + l['name'] + ('' if l['pooled'] else ' for ' + l['shopName'])
                            for l in o['lines'])
        ev(o['sched']['delivery'], iso_day(o['sched']['delivery']) + '-delivery-' + slug(o['name']),
           'Delivery from ' + o['name'] + ' (' + what + ')', 'Check it against the order:\n' + listing)
    if result['moves']:
        ev(result['planDate'], iso_day(result['planDate']) + '-moves',
           'Move stock between shops (' + plural(len(result['moves']), 'line') + ')', js_trim(moves_text(result)))
    if result['sends']:
        d = result['sends'][0]['day']
        ev(d, iso_day(d) + '-van', 'Van from the stockroom (' + plural(len(result['sends']), 'line') + ')', '')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


# A checklist for when the delivery arrives.
def receiving_text(result, o):
    out = ['Delivery from ' + o['name'] + ' due ' + long_day(o['sched']['delivery']), '']
    for g in group_by_shop(o):
        out.append((g['name'] or deliver_to_name(result, o)) + ':')
        for l in g['lines']:
            out.append('  [ ] ' + js_str(l['cases']) + ' x ' + l['name'] +
                       (' (' + js_str(l['units']) + ' units)' if l['caseSize'] > 1 else '') +
                       '   received: ____   best before: ________')
        out.append('')
    out.append('Short, damaged or swapped items: note them here and ask for a credit.')
    return '\n'.join(out) + '\n'


# ----- plan files ------------------------------------------------------------

_SURROGATE = re.compile('[\ud800-\udfff]')


def _json_text(s):
    """A JSON string as JSON.stringify writes it (non-ASCII kept, lone surrogates escaped)."""
    return _SURROGATE.sub(lambda m: '\\u%04x' % ord(m.group(0)), json.dumps(s, ensure_ascii=False))


def js_json_stringify(value, indent=None):
    """JSON.stringify(value, null, indent) for plain values: with no indent, JSON.stringify(value)."""
    pad = ' ' * (indent or 0)
    nl = '\n' if indent else ''
    colon = ': ' if indent else ':'

    def write(v, level):
        if v is None:
            return 'null'
        if v is True or v is False:
            return 'true' if v else 'false'
        if js_is_number(v):
            return js_str(v) if math.isfinite(v) else 'null'
        if isinstance(v, str):
            return _json_text(v)
        inner = nl + pad * (level + 1)
        if isinstance(v, (list, tuple)):
            if not v:
                return '[]'
            return '[' + ','.join(inner + write(x, level + 1) for x in v) + nl + pad * level + ']'
        if isinstance(v, dict):
            keys = js_keys(v)
            if not keys:
                return '{}'
            return '{' + ','.join(inner + _json_text(js_string(k)) + colon + write(v[k], level + 1)
                                  for k in keys) + nl + pad * level + '}'
        return _json_text(js_string(v))

    return write(value, 0)


def project_json(state):
    return js_json_stringify({
        'app': 'order-day', 'version': VERSION, 'savedAt': state.get('savedAt') or '',
        'files': [{'name': f['name'], 'text': f['text'],
                   'kind': f.get('kind') if js_truthy(f.get('kind')) else None,
                   'mapping': f.get('mapping') if js_truthy(f.get('mapping')) else None,
                   'ignored': js_truthy(f.get('ignored'))}
                  for f in state['files']],
        'choices': state.get('choices') if js_truthy(state.get('choices')) else {},
        'settings': state.get('settings') if js_truthy(state.get('settings')) else {}}, 1)


def _reject_constant(name):
    raise ValueError(name)


def read_project(text):
    try:
        obj = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, TypeError):
        return {'error': 'This is not an Order day plan file (it is not valid JSON).'}
    if not isinstance(obj, dict) or obj.get('app') != 'order-day' or not isinstance(obj.get('files'), list):
        return {'error': 'This is not an Order day plan file.'}
    version = obj.get('version')
    if (js_is_number(version) or isinstance(version, str)) and js_num(version) > VERSION:
        return {'error': 'This plan file was saved by a newer version of Order day.'}

    def or_default(v, d):
        return v if js_truthy(v) else d

    return {'files': [f for f in obj['files'] if js_truthy(f) and isinstance(f, dict) and
                      isinstance(f.get('name'), str) and isinstance(f.get('text'), str)],
            'choices': or_default(obj.get('choices'), {}), 'settings': or_default(obj.get('settings'), {}),
            'savedAt': or_default(obj.get('savedAt'), '')}


TEMPLATES = {
    'sales': 'Date,Shop,SKU,Product,Units sold\r\n02/12/2026,High Street,TF-SC150,Salted caramel fudge 150g,6\r\n',
    'stock': 'Shop,SKU,Product,On hand,Best before,On order\r\nHigh Street,TF-SC150,Salted caramel fudge 150g,7,29/12/2026,\r\n',
    'products': 'SKU,Product,Category,Supplier,Case size,Cost price,Shelf life (days),Min on shelf,Status\r\n'
                'TF-SC150,Salted caramel fudge 150g,Fudge,Tollgate Fudge Kitchen,12,2.10,35,4,Active\r\n',
    'suppliers': 'Supplier,Email,Order days,Lead time (days),Minimum order,Delivers to\r\n'
                 'Tollgate Fudge Kitchen,orders@example.com,"Mon, Thu",2,120,Each shop\r\n',
    'adjustments': 'From,To,Shop,Applies to,Change,Note\r\n12/12/2026,24/12/2026,All,All,+30%,Christmas rush\r\n',
}


# Everything the plan decided, in a fixed shape, so this port can be checked
# against the app's model number for number.
def canonical(result):
    def r9(x):
        return None if x is None else js_round(x * 1e9) / 1e9

    def pn(i):
        return result['products'][i]['sku'] or result['products'][i]['name']

    shops = result['shops']
    return {
        'planDate': iso_day(result['planDate']),
        'shops': [{'name': s['name'], 'stockroom': s['isStockroom'], 'counted': s['counted']} for s in shops],
        'lines': [{'shop': shops[l['shop']]['name'], 'product': pn(l['product']), 'status': l['status'],
                   'rate': r9(l['rate']), 'phi': r9(l['phi']), 'onHand': r9(l['onHandAfterMoves']),
                   'moveIn': r9(l['moveIn']), 'moveOut': r9(l['moveOut']), 'sendIn': r9(l['sendIn']),
                   'runOut': None if l['runOut'] is None else iso_day(l['runOut']), 'cases': l['cases'],
                   'atRisk': l.get('atRisk') or 0, 'stockout': [iso_day(d) for d in l['demand']['stockout']],
                   'outliers': [iso_day(o['day']) for o in l['demand']['outlier']], 'reasons': l['reasons']}
                  for l in result['lines']],
        'orders': [{'supplier': o['name'], 'orderDay': iso_day(o['sched']['orderDay']),
                    'delivery': iso_day(o['sched']['delivery']), 'totalP': o['totalP'], 'status': o['status'],
                    'notes': o['notes'],
                    'lines': [{'shop': l['shopName'], 'product': l['sku'] or l['name'], 'cases': l['cases'],
                               'units': l['units'], 'lineP': l['lineP'], 'reasons': l['reasons']} for l in o['lines']]}
                   for o in result['orders'] if o['lines']],
        'moves': [{'product': pn(m['product']), 'from': shops[m['from']]['name'], 'to': shops[m['to']]['name'],
                   'qty': r9(m['qty']), 'kind': m['kind'], 'reason': m['reason']} for m in result['moves']],
        'sends': [{'product': pn(x['product']), 'to': shops[x['to']]['name'], 'qty': r9(x['qty']),
                   'day': iso_day(x['day'])} for x in result['sends']],
        'expiry': [{'shop': shops[x['shop']]['name'], 'product': pn(x['product']), 'qty': x['qty'],
                    'bestBefore': iso_day(x['bestBefore'])} for x in result['expiry']],
        'warnings': [w['text'] for w in result['warnings']],
        'checks': [c['level'] + ': ' + c['text'] for c in result['checks']],
        'suppliers': [{'name': s['name'], 'deliversTo': s['deliversTo'], 'leadDays': s['leadDays'],
                       'leadWorking': bool(s.get('leadWorking')), 'deliveryDays': s.get('deliveryDays') or None}
                      for s in result['suppliers']],
        'summary': result['summary'],
        'unmatched': [{'key': u['key'], 'rows': u['rows'], 'suggestion': u['suggestion']}
                      for u in result['data']['unmatched']],
        'files': [{'name': f['name'], 'kind': f['kind'], 'layout': f['layout'], 'rowsRead': f['rowsRead'],
                   'rowsUsed': f['rowsUsed'], 'problems': len(f['problems']), 'error': f.get('error') or None}
                  for f in result['files']],
    }


# ----- Excel workbooks ------------------------------------------------------
# The app and the companion each unzip an .xlsx file themselves; this turns the XML
# parts inside it into CSV text, one per sheet with anything in it, so every reader
# above works on spreadsheets too. Cells formatted as dates become ISO dates.

_XML_ENTITY = re.compile(r'&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-fA-F]+);')


def xml_decode(s):
    def one(m):
        e = m.group(1)
        if e == 'lt':
            return '<'
        if e == 'gt':
            return '>'
        if e == 'amp':
            return '&'
        if e == 'quot':
            return '"'
        if e == 'apos':
            return "'"
        code = int(e[2:], 16) if e[1] == 'x' else int(e[1:], 10)
        return chr(code)
    return _XML_ENTITY.sub(one, str(s or ''))


def xml_attr(tag, name):
    m = re.search(r'\s' + re.escape(name) + r'="([^"]*)"', tag)
    return xml_decode(m.group(1)) if m else None


_XML_T = re.compile(r'<t\b([^>]*?)(/>|>([\s\S]*?)</t>)')


def xml_texts(xml):
    """All the <t> text runs inside a piece of XML, joined."""
    return ''.join(xml_decode(m.group(3)) if m.group(3) else '' for m in _XML_T.finditer(xml))


DATE_FORMAT_IDS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 30, 36, 45, 46, 47, 50, 57}


def date_styles(styles_xml):
    custom = {}
    for m in re.finditer(r'<numFmt\b[^>]*>', styles_xml or ''):
        fid = int(xml_attr(m.group(0), 'numFmtId'))
        # a date format has day, month or year codes outside quotes and brackets
        code = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', '', xml_attr(m.group(0), 'formatCode') or '').lower()
        custom[fid] = bool(re.search('[dmy]', code)) and code != 'general'
    xfs = re.search(r'<cellXfs\b[^>]*>([\s\S]*?)</cellXfs>', styles_xml or '')
    out = []
    if not xfs:
        return out
    for m in re.finditer(r'<xf\b[^>]*>', xfs.group(1)):
        fid = int(xml_attr(m.group(0), 'numFmtId') or 0)
        out.append(fid in DATE_FORMAT_IDS or custom.get(fid) is True)
    return out


def column_index(ref):
    m = re.match(r'([A-Z]+)', ref or '')
    if not m:
        return -1
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def xlsx_sheets(parts):
    def get(p):
        return parts.get(p) or parts.get('/' + p) or ''
    workbook = get('xl/workbook.xml')
    rels = get('xl/_rels/workbook.xml.rels')
    if not workbook:
        return {'error': 'This .xlsx file has no workbook inside it. Open it in your spreadsheet and save it again, or save it as CSV.'}
    targets = {}
    for m in re.finditer(r'<Relationship\b[^>]*>', rels):
        t = (xml_attr(m.group(0), 'Target') or '').lstrip('/')
        if not t.startswith('xl/'):
            t = 'xl/' + t
        targets[xml_attr(m.group(0), 'Id')] = t
    shared = [xml_texts(m.group(3)) if m.group(3) else ''
              for m in re.finditer(r'<si\b([^>]*?)(/>|>([\s\S]*?)</si>)', get('xl/sharedStrings.xml'))]
    is_date = date_styles(get('xl/styles.xml'))
    out = []
    for m in re.finditer(r'<sheet\b[^>]*>', workbook):
        name = xml_attr(m.group(0), 'name') or 'Sheet'
        target = targets.get(xml_attr(m.group(0), 'r:id')) or ''
        xml = get(target)
        if not xml:
            continue
        rows = []
        for rm in re.finditer(r'<row\b([^>]*?)(/>|>([\s\S]*?)</row>)', xml):
            r_attr = xml_attr('<row' + rm.group(1) + '>', 'r')
            row_no = int(r_attr) - 1 if r_attr else len(rows)
            while len(rows) < row_no:
                rows.append([])
            cells = []
            for cm in re.finditer(r'<c\b([^>]*?)(/>|>([\s\S]*?)</c>)', rm.group(3) or ''):
                attrs = '<c' + cm.group(1) + '>'
                body = cm.group(3) or ''
                col = column_index(xml_attr(attrs, 'r'))
                if col < 0:
                    col = len(cells)
                t = xml_attr(attrs, 't') or 'n'
                vm = re.search(r'<v>([\s\S]*?)</v>', body)
                v = xml_decode(vm.group(1)) if vm else ''
                value = ''
                if t == 's':
                    i = int(v) if v.strip().isdigit() else -1
                    value = shared[i] if 0 <= i < len(shared) else ''
                elif t == 'inlineStr':
                    value = xml_texts(body)
                elif t == 'str':
                    value = v
                elif t == 'b':
                    value = 'TRUE' if v == '1' else 'FALSE'
                elif t == 'e':
                    value = ''
                elif v != '':
                    style = int(xml_attr(attrs, 's') or 0)
                    num = js_parse_float(v)
                    dated = style < len(is_date) and is_date[style]
                    value = iso_day(math.floor(num) - 25569) if dated and num == num and math.isfinite(num) and num > 0 else v
                while len(cells) < col:
                    cells.append('')
                if len(cells) == col:
                    cells.append(value)
                else:
                    cells[col] = value
            while len(rows) <= row_no:
                rows.append([])
            rows[row_no] = cells
        if any(str(c).strip() != '' for r in rows for c in r):
            out.append({'sheet': name, 'rows': rows})
    if not out:
        return {'error': 'This .xlsx file has no sheet with anything in it.'}
    return {'sheets': [{'sheet': x['sheet'], 'text': to_csv([['' if c is None else c for c in r] for r in x['rows']])}
                       for x in out]}


def sheet_file_names(file_name, sheets):
    """Names for the CSV made from each sheet: the workbook's name, plus the sheet when there are several."""
    base = re.sub(r'\.(xlsx|xlsm)$', '', file_name, flags=re.I)
    return [base + '.xlsx' if len(sheets) == 1 else base + ' (' + s['sheet'] + ').xlsx' for s in sheets]


def read_xlsx_parts(data):
    """Unzip the parts of an .xlsx file (bytes) that xlsx_sheets needs."""
    import io
    import zipfile
    want = re.compile(r'^xl/(workbook\.xml|_rels/workbook\.xml\.rels|sharedStrings\.xml|styles\.xml|worksheets/[^/]+\.xml)$')
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return {n: z.read(n).decode('utf-8', 'replace') for n in z.namelist() if want.match(n)}


# ---------------------------------------------------------------------------
# Part 5: when the delivery arrives. Check what came against what was ordered,
# from the supplier's delivery note or from counts typed in, and draft the
# message asking for a credit.
# ---------------------------------------------------------------------------

def line_key_of(supplier, shop, sku):
    return supplier + '|' + (shop or '*') + '|' + sku


def order_for_check(result, o):
    """The order to check, from this plan."""
    return {'supplier': o['name'], 'email': o.get('email') or '', 'orderDay': o['sched']['orderDay'],
            'delivery': o['sched']['delivery'],
            'lines': [{'key': l['key'], 'shop': '' if l.get('pooled') else l['shopName'], 'sku': l['sku'] or '',
                       'name': l['name'], 'caseSize': l['caseSize'], 'units': l['units'], 'costP': l['costP']}
                      for l in o['lines']]}


def order_from_csv(text):
    """The order to check, from an order CSV this app or the companion saved earlier."""
    rows = [r for r in parse_csv(text)['rows'] if not is_blank_row(r)]
    if len(rows) < 2:
        return {'error': 'This order file has no lines.'}
    h = [norm_header(c) for c in rows[0]]

    def col(n):
        return h.index(n) if n in h else -1
    if any(col(n) < 0 for n in ('supplier', 'sku', 'product', 'units')):
        return {'error': 'This is not an order file saved by Order day (it needs Supplier, SKU, Product and Units columns).'}

    def at(r, n):
        c = col(n)
        return r[c] if 0 <= c < len(r) else ''
    first = rows[1]
    order = {'supplier': at(first, 'supplier'), 'email': '', 'orderDay': parse_iso_day(at(first, 'order day') or ''),
             'delivery': parse_iso_day(at(first, 'delivery day') or ''), 'lines': []}
    for r in rows[1:]:
        units = parse_number(at(r, 'units'))
        if units is None:
            continue
        cs = parse_number(at(r, 'case size')) if col('case size') >= 0 else None
        cost = parse_number(at(r, 'unit cost')) if col('unit cost') >= 0 else None
        shop_name = at(r, 'deliver to') if col('deliver to') >= 0 else ''
        sku = at(r, 'sku') or ''
        stockroomish = re.match(r'^(stockroom|each shop|shops)$', shop_name, re.I) or looks_like_stockroom(shop_name)
        shop = '' if stockroomish else shop_name
        order['lines'].append({'key': line_key_of(order['supplier'], shop, sku or at(r, 'product')), 'shop': shop,
                               'sku': sku, 'name': at(r, 'product'), 'caseSize': cs or 1, 'units': units,
                               'costP': to_pence(cost) if cost is not None else None})
    return order


def match_delivery(order, note_records):
    """Match the lines of a delivery note to the order: by code, then by name; by shop when the
    note says which shop, otherwise filling the order's lines for that product in turn."""
    received = {}
    extras = []
    notes = []

    def by_product(rec):
        sku = str(rec.get('sku') or '').lower()
        hits = [l for l in order['lines'] if sku and l['sku'].lower() == sku]
        if not hits and rec.get('name'):
            t = name_tokens(rec['name'])
            best = 0
            for l in order['lines']:
                best = max(best, name_score(t, name_tokens(l['name'])))
            if best >= 0.8:
                hits = [l for l in order['lines'] if name_score(t, name_tokens(l['name'])) == best]
        return hits
    per_case_guessed = 0
    for rec in note_records:
        hits = by_product(rec)
        if rec.get('shop') and any(l['shop'] for l in hits):
            k = shop_key(rec['shop'])
            # the note says which shop: only that shop's line counts, otherwise it was not ordered for it
            hits = [l for l in hits if l['shop'] and (shop_key(l['shop']) == k or k in shop_key(l['shop'])
                                                      or shop_key(l['shop']) in k)]
        if not hits:
            extras.append({'sku': rec.get('sku'), 'name': rec.get('name') or rec.get('sku'), 'units': rec['qty'],
                           'inCases': rec.get('inCases'), 'priceP': rec.get('priceP'), 'shop': rec.get('shop') or ''})
            continue
        case_size = hits[0]['caseSize'] or 1
        units = rec['qty'] * case_size if rec.get('inCases') else rec['qty']
        # a price per case is turned into a price per unit; when the note does not say, the
        # nearer of the two readings to the list cost is taken
        price = rec.get('priceP')
        if price is not None and case_size > 1:
            cost = hits[0]['costP']
            if rec.get('pricePerCase'):
                price = price / case_size
            elif cost is not None and abs(price / case_size - cost) < abs(price - cost):
                price = price / case_size
                per_case_guessed += 1
        for i, l in enumerate(hits):
            got = received.get(l['key'])
            if got is None:
                got = received[l['key']] = {'units': 0, 'damaged': 0, 'priceP': None}
            room = max(0, l['units'] - got['units'])
            take = units if i == len(hits) - 1 else min(units, room)
            got['units'] += take
            units -= take
            if price is not None:
                got['priceP'] = price
            if units <= 0:
                break
    if per_case_guessed:
        notes.append(plural(per_case_guessed, 'price') + ' on the note read as per case, since that is nearer your list cost.')
    return {'received': received, 'extras': extras, 'notes': notes}


def _num(x):
    try:
        v = float(x or 0)
    except (TypeError, ValueError):
        return 0
    return v if v == v else 0


def check_delivery(order, received, extras=None, opts=None):
    """Compare. received: {line key: {units, damaged, priceP}} for every order line looked at."""
    o = opts or {}
    lines = []
    short_units = 0
    short_value = 0
    over_units = 0
    price_extra = 0
    for l in order['lines']:
        got = received.get(l['key']) or {'units': 0, 'damaged': 0, 'priceP': None}
        damaged = max(0, _num(got.get('damaged')))
        units = max(0, _num(got.get('units')))
        good = max(0, units - damaged)
        diff = good - l['units']
        unit_cost = l['costP']
        charged = got.get('priceP')
        issues = []
        status = 'ok'
        if units == 0 and l['units'] > 0:
            status = 'missing'
            issues.append('not delivered')
        elif diff < 0:
            status = 'short'
            issues.append(fmt_units(-diff) + ' short' +
                          (' (' + fmt_units(damaged) + ' damaged or out of date)' if damaged else ''))
        elif diff > 0:
            status = 'over'
            issues.append(fmt_units(diff) + ' more than ordered')
        dearer = 0
        if charged is not None and unit_cost is not None and abs(charged - unit_cost) >= 0.5:
            dearer = charged - unit_cost
            issues.append(('charged ' + money(js_round(dearer), o.get('currency')) + ' a unit more' if dearer > 0 else
                           'charged ' + money(js_round(-dearer), o.get('currency')) + ' a unit less') +
                          ' than your list cost')
            if status == 'ok':
                status = 'dearer' if dearer > 0 else 'cheaper'
        if diff < 0:
            short_units += -diff
            short_value += -diff * (charged if charged is not None else (unit_cost or 0))
        if diff > 0:
            over_units += diff
        if dearer > 0:
            price_extra += dearer * good
        lines.append({'key': l['key'], 'shop': l['shop'], 'sku': l['sku'], 'name': l['name'], 'ordered': l['units'],
                      'delivered': units, 'damaged': damaged, 'diff': diff, 'costP': unit_cost, 'chargedP': charged,
                      'status': status, 'issues': issues})
    extra_lines = [{'shop': x.get('shop') or '', 'sku': x.get('sku') or '', 'name': x['name'], 'ordered': 0,
                    'delivered': x['units'], 'inCases': bool(x.get('inCases')), 'chargedP': x.get('priceP'),
                    'status': 'extra', 'issues': ['not on the order' + suggest_for(x, lines)]}
                   for x in (extras or [])]
    credit_p = js_round(short_value + price_extra)
    problems = len([l for l in lines if l['status'] not in ('ok', 'cheaper')]) + len(extra_lines)
    return {'supplier': order['supplier'], 'email': order.get('email'), 'delivery': order.get('delivery'),
            'lines': lines, 'extras': extra_lines, 'shortUnits': short_units, 'overUnits': over_units,
            'creditP': credit_p, 'priceExtraP': js_round(price_extra), 'shortValueP': js_round(short_value),
            'problems': problems}


def suggest_for(x, lines):
    """"Not on the order" lines are often swaps for something that did not come."""
    t = name_tokens(x['name'])
    best = None
    best_s = 0
    # lines that came short at the same shop first, then the closest name
    k = shop_key(x['shop']) if x.get('shop') else ''
    for l in lines:
        if l['diff'] >= 0:
            continue
        s = name_score(t, name_tokens(l['name'])) + (1 if k and l['shop'] and shop_key(l['shop']) == k else 0)
        if s > best_s:
            best_s = s
            best = l
    return (': perhaps sent in place of ' + best['name'] + (' for ' + best['shop'] if best['shop'] else '')
            if best and best_s >= 0.4 else '')


def delivery_summary(check, currency=None):
    if not check['problems']:
        return 'Everything on the order arrived as ordered.'
    bits = []
    short = [l for l in check['lines'] if l['status'] in ('short', 'missing')]
    if short:
        bits.append(plural(len(short), 'line') + ' short (' + fmt_units(check['shortUnits']) + ' units)')
    over = [l for l in check['lines'] if l['status'] == 'over']
    if over:
        bits.append(plural(len(over), 'line') + ' over')
    dear = [l for l in check['lines'] if l['chargedP'] is not None and l['costP'] is not None and l['chargedP'] - l['costP'] >= 0.5]
    if dear:
        bits.append(plural(len(dear), 'price') + ' above your list')
    if check['extras']:
        bits.append(plural(len(check['extras']), 'item') + ' not on the order')
    t = ', '.join(bits[:-1]) + ' and ' + bits[-1] if len(bits) > 1 else bits[0]
    t = t[0].upper() + t[1:]
    return t + (': ask for a credit of ' + money(check['creditP'], currency) + '.' if check['creditP'] > 0 else '.')


def goods_in_csv(check):
    rows = [['Shop', 'SKU', 'Product', 'Ordered', 'Delivered', 'Damaged or out of date', 'Difference', 'List cost',
             'Charged', 'Status', 'Note']]
    for l in check['lines']:
        rows.append([l['shop'] or 'Stockroom', l['sku'], l['name'], fmt_units(l['ordered']), fmt_units(l['delivered']),
                     fmt_units(l['damaged']), fmt_units(l['diff']), plain_money(l['costP']),
                     plain_money(js_round(l['chargedP'])) if l['chargedP'] is not None else '', l['status'],
                     '; '.join(l['issues'])])
    for x in check['extras']:
        # not on the order, so its case size may be unknown: cases and the note's own price go in the note
        if x['inCases']:
            what = fmt_units(x['delivered']) + (' case' if x['delivered'] == 1 else ' cases')
        else:
            what = fmt_units(x['delivered']) + ' units'
        rows.append([x['shop'] or '', x['sku'], x['name'], '0', '' if x['inCases'] else fmt_units(x['delivered']),
                     '0', '', '', '', 'extra',
                     what + (' at ' + plain_money(js_round(x['chargedP'])) + ' each' if x['chargedP'] is not None
                             else '') + '; ' + '; '.join(x['issues'])])
    return to_csv(rows)


def _capital(s):
    return s[0].upper() + s[1:] if s else s


def credit_text(check, currency=None, signature=None):
    out = ['Hello,', '', 'Thank you for our delivery' + (' on ' + long_day(check['delivery']) if check['delivery'] is not None else '') +
           '. When we checked it against our order we found:', '']
    for l in check['lines']:
        if l['status'] in ('ok', 'cheaper'):
            continue
        out.append('  ' + l['name'] + (' (' + l['shop'] + ')' if l['shop'] else '') + ': ordered ' + fmt_units(l['ordered']) +
                   ', received ' + fmt_units(l['delivered']) +
                   (' including ' + fmt_units(l['damaged']) + ' damaged or out of date' if l['damaged'] else '') + '. ' +
                   _capital('; '.join(l['issues'])) + '.')
    for x in check['extras']:
        out.append('  ' + x['name'] + (' (' + x['shop'] + ')' if x['shop'] else '') + ': ' + fmt_units(x['delivered']) +
                   ((' case' if x['delivered'] == 1 else ' cases') if x['inCases'] else '') + ' received, ' +
                   '; '.join(x['issues']) + '.')
    out.append('')
    if check['creditP'] > 0:
        out.append('Please could you send a credit note for ' + money(check['creditP'], currency) +
                   (' (' + money(check['shortValueP'], currency) + ' for the missing stock and ' +
                    money(check['priceExtraP'], currency) + ' for the price difference)'
                    if check['shortValueP'] and check['priceExtraP'] else '') +
                   ', or let us know if the missing items are on their way.')
    else:
        out.append('Please could you let us know how you would like to sort these out.')
    out.append('')
    out.append('Thank you,')
    if str(signature or '').strip():
        out.append(str(signature).strip())
    return '\n'.join(out) + '\n'


def credit_eml(check, currency=None, signature=None):
    headers = []
    if check.get('email'):
        headers.append('To: ' + check['email'])
    headers.append('Subject: Our delivery' + (' on ' + long_day(check['delivery']) if check['delivery'] is not None else '') +
                   ': items short or different')
    headers += ['X-Unsent: 1', 'MIME-Version: 1.0', 'Content-Type: text/plain; charset=utf-8',
                'Content-Transfer-Encoding: 8bit']
    return '\r\n'.join(headers) + '\r\n\r\n' + credit_text(check, currency, signature).replace('\n', '\r\n')


# ---------------------------------------------------------------------------
# Part 6: outputs to pass on. An Excel workbook of the orders with live formulas,
# and a short briefing for each shop of what arrives, what moves and what to watch.
# The workbook is described here as its XML parts; the app and the companion each
# zip them up themselves.
# ---------------------------------------------------------------------------

def xml_esc(s):
    return ('' if s is None else js_string(s)).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def col_name(n):
    s = ''
    x = n + 1
    while x > 0:
        r = (x - 1) % 26
        s = chr(65 + r) + s
        x = (x - 1) // 26
    return s


def _xcell(ref, v):
    """A cell: text, a number, a date (day number), money in pence, or a formula with its value."""
    if v is None or v == '':
        return ''
    if isinstance(v, dict) and v.get('f'):
        style = ' s="2"' if v.get('money') else ''
        text = ' t="str"' if isinstance(v['v'], str) else ''
        return ('<c r="' + ref + '"' + style + text + '><f>' + xml_esc(v['f']) + '</f><v>' +
                xml_esc(plain_money(v['v']) if v.get('money') else js_string(v['v'])) + '</v></c>')
    if isinstance(v, dict) and v.get('day') is not None:
        return '<c r="' + ref + '" s="3"><v>' + js_str(v['day'] + 25569) + '</v></c>'
    if isinstance(v, dict) and v.get('pence') is not None:
        return '<c r="' + ref + '" s="2"><v>' + plain_money(v['pence']) + '</v></c>'
    if isinstance(v, dict) and v.get('bold') is not None:
        return '<c r="' + ref + '" s="1" t="inlineStr"><is><t xml:space="preserve">' + xml_esc(v['bold']) + '</t></is></c>'
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return '<c r="' + ref + '"><v>' + js_str(v) + '</v></c>'
    return '<c r="' + ref + '" t="inlineStr"><is><t xml:space="preserve">' + xml_esc(v) + '</t></is></c>'


def _sheet_xml(rows, widths):
    cols = ('<cols>' + ''.join('<col min="' + js_str(i + 1) + '" max="' + js_str(i + 1) + '" width="' + js_str(w) +
                               '" customWidth="1"/>' for i, w in enumerate(widths)) + '</cols>') if widths else ''
    body = ''.join('<row r="' + js_str(ri + 1) + '">' + ''.join(_xcell(col_name(ci) + js_str(ri + 1), v) for ci, v in enumerate(r)) +
                   '</row>' for ri, r in enumerate(rows))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>' +
            cols + '<sheetData>' + body + '</sheetData></worksheet>')


_NUMERIC_CELL = re.compile(r'^-?\d+(\.\d+)?$')


def workbook_parts(result):
    cur = result['settings']['currency']

    def b(t):
        return {'bold': t}
    real = [o for o in result['orders'] if o['lines']]
    # Orders: one row per line; units and line cost are formulas, so changing a case count in Excel updates them
    orders = [[b('Supplier'), b('Order day'), b('Delivery day'), b('Deliver to'), b('SKU'), b('Product'), b('Cases'),
               b('Case size'), b('Units'), b('Unit cost'), b('Line cost')]]
    for o in real:
        for l in o['lines']:
            r = js_str(len(orders) + 1)
            orders.append([o['name'], {'day': o['sched']['orderDay']}, {'day': o['sched']['delivery']},
                           deliver_to_name(result, o) if l['pooled'] else l['shopName'], l['sku'], l['name'], l['cases'],
                           l['caseSize'], {'f': 'G' + r + '*H' + r, 'v': l['units']},
                           {'pence': l['costP']} if l['costP'] is not None else '',
                           {'f': 'I' + r + '*J' + r, 'v': l['lineP'] or 0, 'money': True}])
    last = js_str(len(orders))
    orders.append(['', '', '', '', '', b('Total'), {'f': 'SUM(G2:G' + last + ')', 'v': sum(o['cases'] for o in result['orders'])}, '',
                   {'f': 'SUM(I2:I' + last + ')', 'v': sum(o['units'] for o in result['orders'])}, '',
                   {'f': 'SUM(K2:K' + last + ')', 'v': sum(o['totalP'] for o in result['orders']), 'money': True}])
    # By supplier: totals that follow the Orders sheet, with the minimum order check
    sup = [[b('Supplier'), b('Email'), b('Order day'), b('Delivery day'), b('Cases'), b('Total'), b('Minimum order'),
            b('Minimum reached?')]]
    for o in real:
        r = js_str(len(sup) + 1)
        name = o['name'].replace('"', '""')
        reached = ({'f': 'IF(F' + r + '>=G' + r + ',"Yes","No: "&TEXT(G' + r + '-F' + r + ',"0.00")&" short")',
                    'v': 'Yes' if o['totalP'] >= o['minOrderP'] else 'No: ' + plain_money(o['minOrderP'] - o['totalP']) + ' short'}
                   if o['minOrderP'] else 'No minimum')
        sup.append([o['name'], o['email'] or '', {'day': o['sched']['orderDay']}, {'day': o['sched']['delivery']},
                    {'f': 'SUMIF(Orders!A:A,"' + name + '",Orders!G:G)', 'v': o['cases']},
                    {'f': 'SUMIF(Orders!A:A,"' + name + '",Orders!K:K)', 'v': o['totalP'], 'money': True},
                    {'pence': o['minOrderP']} if o['minOrderP'] else '', reached])
    # Moves and van sends, as values
    moves = [[b('Day'), b('From'), b('To'), b('SKU'), b('Product'), b('Units'), b('Why')]]
    for m in result['moves']:
        moves.append([{'day': result['planDate']}, result['shops'][m['from']]['name'], result['shops'][m['to']]['name'],
                      result['products'][m['product']]['sku'], result['products'][m['product']]['name'], m['qty'], m['reason']])
    for x in result['sends']:
        moves.append([{'day': x['day']}, result['shops'][result['room']]['name'] if result['room'] >= 0 else 'Stockroom',
                      result['shops'][x['to']]['name'], result['products'][x['product']]['sku'],
                      result['products'][x['product']]['name'], x['qty'], x['reason']])
    # The full working, as in the working CSV
    working = []
    for i, row in enumerate([r for r in parse_csv(plan_csv(result))['rows'] if len(r) > 1]):
        if i == 0:
            working.append([b(c) for c in row])
        else:
            working.append([js_parse_float(c) if c != '' and _NUMERIC_CELL.search(c) else c for c in row])
    sheets = [('Orders', orders, [24, 12, 12, 16, 12, 34, 8, 10, 8, 11, 12]), ('By supplier', sup, [26, 30, 12, 12, 8, 12, 14, 22]),
              ('Moves', moves, [12, 16, 16, 12, 34, 8, 60]), ('Working', working, None)]
    money_fmt = ('"£"#,##0.00' if cur == '£' else '"€"#,##0.00' if cur == '€' else
                 '"S$"#,##0.00' if cur == 'S$' else '"$"#,##0.00')
    ns = 'http://schemas.openxmlformats.org'
    parts = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="' + ns + '/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>' +
        ''.join('<Override PartName="/xl/worksheets/sheet' + js_str(i + 1) + '.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                for i in range(len(sheets))) + '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="' + ns + '/package/2006/relationships"><Relationship Id="rId1" Type="' + ns + '/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="' + ns + '/spreadsheetml/2006/main" xmlns:r="' + ns + '/officeDocument/2006/relationships"><bookViews><workbookView/></bookViews><sheets>' +
        ''.join('<sheet name="' + xml_esc(s[0]) + '" sheetId="' + js_str(i + 1) + '" r:id="rId' + js_str(i + 1) + '"/>' for i, s in enumerate(sheets)) +
        '</sheets><calcPr fullCalcOnLoad="1"/></workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="' + ns + '/package/2006/relationships">' +
        ''.join('<Relationship Id="rId' + js_str(i + 1) + '" Type="' + ns + '/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet' + js_str(i + 1) + '.xml"/>'
                for i in range(len(sheets))) +
        '<Relationship Id="rId99" Type="' + ns + '/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        'xl/styles.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="' + ns + '/spreadsheetml/2006/main">'
        '<numFmts count="2"><numFmt numFmtId="164" formatCode="' + xml_esc(money_fmt) + '"/><numFmt numFmtId="165" formatCode="ddd d mmm yyyy"/></numFmts>'
        '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>',
    }
    for i, s in enumerate(sheets):
        parts['xl/worksheets/sheet' + js_str(i + 1) + '.xml'] = _sheet_xml(s[1], s[2])
    return parts


def workbook_file_name(result):
    return 'orders-' + iso_day(result['planDate']) + '.xlsx'


def workbook_bytes(result):
    """The workbook zipped, ready to write to a .xlsx file."""
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in workbook_parts(result).items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode('utf-8'))
    return buf.getvalue()


def shop_briefings(result):
    """Each shop's week ahead: deliveries, van and moves in and out, and what to watch."""
    out = []
    for s in result['sellShops']:
        shop = result['shops'][s]
        lines = [shop['name'] + ': the week from ' + long_day(result['planDate']), '']
        arriving = []
        for o in result['orders']:
            if not o['lines'] or o['placeholder']:
                continue
            mine = [l for l in o['lines'] if not l['pooled'] and l['shop'] == s]
            if mine:
                arriving.append({'day': o['sched']['delivery'], 'text': short_day(o['sched']['delivery']) + ', ' + o['name'] + ': ' +
                                 ', '.join(plural(l['cases'], 'case') + ' of ' + l['name'] for l in mine)})
        sends = [x for x in result['sends'] if x['to'] == s]
        if sends:
            day = sends[0]['day']
            arriving.append({'day': day, 'text': short_day(day) + ', van from ' +
                             (result['shops'][result['room']]['name'] if result['room'] >= 0 else 'the stockroom') + ': ' +
                             ', '.join(fmt_units(x['qty']) + ' ' + result['products'][x['product']]['name'] for x in sends)})
        arriving.sort(key=lambda a: a['day'])
        lines.append('Arriving')
        if arriving:
            for a in arriving:
                lines.append('  ' + a['text'])
        else:
            lines.append('  Nothing this week.')
        ins = [m for m in result['moves'] if m['to'] == s]
        outs = [m for m in result['moves'] if m['from'] == s]
        if ins or outs:
            lines.append('')
            lines.append('Moving today')
            for m in outs:
                lines.append('  Send ' + fmt_units(m['qty']) + ' ' + result['products'][m['product']]['name'] + ' to ' + result['shops'][m['to']]['name'])
            for m in ins:
                lines.append('  Expect ' + fmt_units(m['qty']) + ' ' + result['products'][m['product']]['name'] + ' from ' + result['shops'][m['from']]['name'])
        watch = []
        for l in result['lines']:
            if l['shop'] != s:
                continue
            if l['status'] in ('short', 'out'):
                watch.append(result['products'][l['product']]['name'] +
                             (' may run out by ' + short_day(l['runOut']) if l['runOut'] is not None and l['runOut'] > result['planDate']
                              else ' may run out today') + ', before more arrives')
        for x in result['expiry']:
            if x['shop'] == s:
                watch.append(fmt_units(x['qty']) + ' ' + result['products'][x['product']]['name'] + ' best before ' +
                             short_day(x['bestBefore']) + ': put at the front')
        if watch:
            lines.append('')
            lines.append('Watch')
            for w in watch:
                lines.append('  ' + w)
        out.append({'shop': shop['name'], 'text': '\n'.join(lines) + '\n'})
    return out
