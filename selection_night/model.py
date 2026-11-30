"""Selection night model: a faithful Python port of the browser app's model.

Every function in the JavaScript block between ``/* MODEL START */`` and
``/* MODEL END */`` in ``app/index.html`` appears here, in the same order, with
a snake_case name. Data structures are plain dicts and lists with the same
(camelCase) keys as the JavaScript objects, so ``json.dumps`` of the output
can be compared with JSON printed by Node (see ``tests/test_parity.py``).

The first section holds small helpers that reproduce JavaScript behaviour that
Python does differently: ASCII-only ``\\b``, ``\\d`` and ``\\w`` with Unicode
``\\s`` in regular expressions, ``String.prototype.trim``, ``Math.round``,
number-to-string conversion, ``parseInt`` and ``Number``, string lengths and
slices in UTF-16 code units, and the order of object keys.
"""

import functools
import json
import math
import re
import unicodedata

MODEL_VERSION = 1

# ---------------------------------------------------------------------------
# JavaScript behaviour
# ---------------------------------------------------------------------------
_NAN = float('nan')
_INF = float('inf')
# What JavaScript's \s and String.prototype.trim treat as white space.
_JS_WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b)) +
                '\u2028\u2029\u202f\u205f\u3000\ufeff')
_WS_BODY = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_ASTRAL = re.compile('[\U00010000-\U0010ffff]')
_SURROGATE = re.compile('[\ud800-\udfff]')
_SURROGATE_PAIR = re.compile('[\ud800-\udbff][\udc00-\udfff]')
_INDEX_KEY = re.compile(r'0|[1-9][0-9]*')
_JS_NUMBER = re.compile(r'[+-]?(?:(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|Infinity)')


def jsre(source, flags=''):
    """Compile a JavaScript regular expression (no u flag) for Python.

    \\d and \\w stay ASCII, \\s gets JavaScript's Unicode white space, '.'
    excludes JavaScript's line terminators and '$' means the end of the input.
    """
    out, i, in_class, n = [], 0, False, len(source)
    while i < n:
        c = source[i]
        if c == '\\' and i + 1 < n:
            e = source[i + 1]
            if e == 'd':
                out.append('0-9' if in_class else '[0-9]')
            elif e in 'DWS' and in_class:
                raise ValueError('\\%s inside a character class is not supported: %s' % (e, source))
            elif e == 'D':
                out.append('[^0-9]')
            elif e == 'w':
                out.append('A-Za-z0-9_' if in_class else '[A-Za-z0-9_]')
            elif e == 'W':
                out.append('[^A-Za-z0-9_]')
            elif e == 's':
                out.append(_WS_BODY if in_class else '[' + _WS_BODY + ']')
            elif e == 'S':
                out.append('[^' + _WS_BODY + ']')
            elif e == '/':
                out.append('/')
            else:
                out.append(c + e)
            i += 2
            continue
        if in_class:
            if c == ']':
                in_class = False
            elif c == '[':
                c = '\\['
            out.append(c)
        elif c == '[':
            in_class = True
            out.append(c)
            if source.startswith('^', i + 1):
                out.append('^')
                i += 1
        elif c == '.':
            out.append('[^\\n\\r\\u2028\\u2029]')
        elif c == '$':
            out.append('\\Z')
        else:
            out.append(c)
        i += 1
    return re.compile(''.join(out), re.ASCII | (re.IGNORECASE if 'i' in flags else 0))


def js_trim(s):
    """String.prototype.trim."""
    return s.strip(_JS_WS_CHARS)


def js_truthy(v):
    """JavaScript truthiness (empty lists and dicts are truthy)."""
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return not (v == 0 or v != v)
    if isinstance(v, str):
        return v != ''
    return True


def js_num_str(x):
    """Number.prototype.toString: 3 not 3.0, 4.5, 1e-7, 1e+21."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
        return str(x)
    if x != x:
        return 'NaN'
    if x in (_INF, -_INF):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    if x < 0:
        return '-' + js_num_str(-x)
    mant, _, exp = repr(float(x)).partition('e')
    ip, _, fp = mant.partition('.')
    digits = (ip + fp).lstrip('0')
    stripped = digits.rstrip('0')
    exp10 = (int(exp) if exp else 0) - len(fp) + (len(digits) - len(stripped))
    s, k = stripped, len(stripped)
    pos = k + exp10
    if k <= pos <= 21:
        return s + '0' * (pos - k)
    if 0 < pos <= 21:
        return s[:pos] + '.' + s[pos:]
    if -6 < pos <= 0:
        return '0.' + '0' * (-pos) + s
    e = pos - 1
    sign = '+' if e >= 0 else '-'
    return (s if k == 1 else s[0] + '.' + s[1:]) + 'e' + sign + str(abs(e))


def js_string(v):
    """String(v)."""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return js_num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None else js_string(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def _s(v):
    """String(v == null ? '' : v)."""
    return '' if v is None else js_string(v)


def js_number(v):
    """Number(v) or unary plus. None counts as undefined (NaN)."""
    if v is None:
        return _NAN
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return js_number(js_string(v))
    if not isinstance(v, str):
        return _NAN
    s = js_trim(v)
    if s == '':
        return 0
    for prefix, base in (('0x', 16), ('0o', 8), ('0b', 2)):
        if s[:2].lower() == prefix:
            try:
                return int(s[2:], base)
            except ValueError:
                return _NAN
    if not _JS_NUMBER.fullmatch(s):
        return _NAN
    if 'Infinity' in s:
        return -_INF if s.startswith('-') else _INF
    f = float(s)
    return int(f) if f.is_integer() and abs(f) < 2 ** 53 else f


def js_parse_int(v):
    """parseInt(v, 10)."""
    s = ('undefined' if v is None else js_string(v)).lstrip(_JS_WS_CHARS)
    m = re.match(r'[+-]?[0-9]+', s)
    return int(m.group()) if m else _NAN


def js_round(x):
    """Math.round: halves round up, towards +Infinity."""
    if isinstance(x, int):
        return x
    if x != x or x in (_INF, -_INF):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def _num(x):
    """An integral float as an int, as JavaScript would print it."""
    return int(x) if isinstance(x, float) and x.is_integer() else x


def to_units(s):
    """Split characters outside the BMP into UTF-16 surrogate pairs."""
    if not _ASTRAL.search(s):
        return s
    out = []
    for c in s:
        o = ord(c)
        if o > 0xFFFF:
            o -= 0x10000
            out.append(chr(0xD800 + (o >> 10)) + chr(0xDC00 + (o & 0x3FF)))
        else:
            out.append(c)
    return ''.join(out)


def from_units(s):
    """Join surrogate pairs back into characters; lone surrogates stay."""
    if not _SURROGATE.search(s):
        return s
    return _SURROGATE_PAIR.sub(lambda m: chr(0x10000 + ((ord(m.group()[0]) - 0xD800) << 10) + ord(m.group()[1]) - 0xDC00), s)


def u16len(s):
    """String.prototype.length (UTF-16 code units)."""
    return len(s) + len(_ASTRAL.findall(s))


def u16slice(s, start, end=None):
    """String.prototype.slice in UTF-16 code units."""
    return from_units(to_units(s)[start:end])


def _cap_first(s):
    """s.charAt(0).toUpperCase() + s.slice(1)."""
    u = to_units(s)
    if not u or _SURROGATE.match(u[0]):
        return s
    return u[0].upper() + from_units(u[1:])


def _u16key(s):
    return s.encode('utf-16-be', 'surrogatepass')


def js_lt(a, b):
    """a < b with JavaScript rules for strings (UTF-16 order) and numbers."""
    if isinstance(a, str) and isinstance(b, str):
        return a < b if a.isascii() and b.isascii() else _u16key(a) < _u16key(b)
    return js_number(a) < js_number(b)


def _is_index_key(k):
    if isinstance(k, bool):
        return False
    if isinstance(k, int):
        return 0 <= k < 4294967295
    return isinstance(k, str) and bool(_INDEX_KEY.fullmatch(k)) and int(k) < 4294967295


def js_keys(d):
    """Object.keys order: integer-like keys ascending, then insertion order."""
    keys = list(d)
    idx = sorted((k for k in keys if _is_index_key(k)), key=int)
    return idx + [k for k in keys if not _is_index_key(k)]


def js_obj(d):
    """The dict with its keys in JavaScript object order."""
    return {k: d[k] for k in js_keys(d)}


def _pkey(v):
    """A value used as a JavaScript property name."""
    return 'undefined' if v is None else js_string(v)


def _at(row, i):
    """row[i], or None (undefined) when out of range."""
    if isinstance(i, bool) or not isinstance(i, int) or i < 0 or i >= len(row):
        return None
    return row[i]


def _sorted(items, cmp):
    return sorted(items, key=functools.cmp_to_key(cmp))


def _js_slice(items, start):
    start = int(start) if isinstance(start, (int, float)) and start == start and abs(start) != _INF else 0
    return items[start:] if start >= 0 else items[max(0, len(items) + start):]


def _ge0(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0


def _join(items, sep):
    """Array.prototype.join (null and undefined become '')."""
    return sep.join('' if x is None else js_string(x) for x in items)


def _dict(v):
    """An options object: property lookups on anything else find nothing."""
    return v if isinstance(v, dict) else {}


_RE_WS = jsre(r'\s+')

# ---------------------------------------------------------------------------
# Small text helpers
# ---------------------------------------------------------------------------
_RE_COMBINING = re.compile('[\u0300-\u036f]')
_RE_QUOTES = re.compile('[\u2018\u2019\u02bc`]')
_RE_NORM_JUNK = jsre(r"[^a-z0-9' ]+")


def norm(s):
    """Lower case, accents removed, emoji and punctuation turned into spaces."""
    return _norm_text(_s(s))


@functools.lru_cache(maxsize=1 << 16)
def _norm_text(s):
    # Names are normalised over and over when matching them against a large squad, so the results are kept.
    s = _RE_COMBINING.sub('', unicodedata.normalize('NFKD', s))
    s = _RE_QUOTES.sub("'", s.lower())
    s = _RE_NORM_JUNK.sub(' ', s).replace("'", '')
    return js_trim(_RE_WS.sub(' ', s))


def digits_of(s):
    return re.sub('[^0-9]+', '', _s(s))


def phone_key(s):
    d = digits_of(s)
    if len(d) < 9:
        return ''
    if d.startswith('44') and len(d) >= 12:
        d = '0' + d[2:]
    return d[-10:]


def pad2(n):
    return ('0' if js_lt(n, 10) else '') + js_string(n)


_RE_BIDI = re.compile('[\u200e\u200f\u202a-\u202e\u2066-\u2069]')


def clean_cell(s):
    s = _s(s)
    if s.startswith('\ufeff'):
        s = s[1:]
    s = _RE_BIDI.sub('', s).replace('\u00a0', ' ').replace('\u202f', ' ')
    return js_trim(s)


def title_case(s):
    return ' '.join(_cap_first(w) if w else w for w in js_trim(_RE_WS.sub(' ', js_string(s))).split(' '))


_RE_UNGUARD = jsre(r"^'(?=[=+@\-])")


def unguard(s):
    """Undoes the quote to_csv puts before a cell starting with = + @ or -, so names survive a round trip."""
    return _RE_UNGUARD.sub('', _s(s), count=1)


# Properties of Object.prototype: a player id equal to one of these gets a suffix in the app.
_OBJECT_PROTOTYPE = {'constructor', '__defineGetter__', '__defineSetter__', 'hasOwnProperty', '__lookupGetter__', '__lookupSetter__',
                     'isPrototypeOf', 'propertyIsEnumerable', 'toString', 'valueOf', '__proto__', 'toLocaleString'}


def slug(s):
    """Player ids are slugs of names; one that matches a built-in object property gets a suffix."""
    v = norm(s).replace(' ', '-') or 'player'
    return v + '-p' if v in _OBJECT_PROTOTYPE else v


def plural(n, one, many=None):
    return js_string(n) + ' ' + (one if n == 1 else (many or one + 's'))


def list_text(arr):
    if not arr:
        return ''
    if len(arr) == 1:
        return arr[0]
    return ', '.join(arr[:-1]) + ' and ' + arr[-1]


# ---------------------------------------------------------------------------
# Dates and times
# ---------------------------------------------------------------------------
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8,
          'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12}
DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def valid_ymd(y, m, d):
    if not (1900 <= y <= 2200 and 1 <= m <= 12 and d >= 1):
        return False
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    return d <= [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]


def ymd(y, m, d):
    return js_string(y) + '-' + pad2(m) + '-' + pad2(d)


def full_year(y):
    y = js_number(y)
    return 2000 + y if y < 100 else y


_RE_DATE_ISO = jsre(r'(\d{4})[-\/.](\d{1,2})[-\/.](\d{1,2})')
_RE_DATE_NUM = jsre(r'(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2,4})')
_RE_DATE_DAY_FIRST = jsre(r'(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?([a-z]{3,9})\.?,?\s*(\d{2,4})?')
_RE_DATE_MONTH_FIRST = jsre(r'([a-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s*(\d{2,4})?')


def parse_date(s, order=None, fallback_year=None):
    """Reads ISO, UK (day first) or, when order is 'mdy', US dates, and written
    dates. Returns 'YYYY-MM-DD' or ''."""
    s = clean_cell(s).lower()
    if not s:
        return ''
    m = _RE_DATE_ISO.search(s)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3))) if valid_ymd(int(m.group(1)), int(m.group(2)), int(m.group(3))) else ''
    m = _RE_DATE_NUM.search(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), full_year(m.group(3))
        d1, m1 = (b, a) if order == 'mdy' else (a, b)
        if valid_ymd(y, m1, d1):
            return ymd(y, m1, d1)
        if valid_ymd(y, d1, m1):
            return ymd(y, d1, m1)
        return ''
    m = _RE_DATE_DAY_FIRST.search(s)
    if m and (MONTHS.get(m.group(2)[:4]) or MONTHS.get(m.group(2)[:3])):
        mon = MONTHS.get(m.group(2)[:4]) or MONTHS.get(m.group(2)[:3])
        yy = full_year(m.group(3)) if m.group(3) else (fallback_year or 0)
        if yy and valid_ymd(yy, mon, int(m.group(1))):
            return ymd(yy, mon, int(m.group(1)))
    m = _RE_DATE_MONTH_FIRST.search(s)
    if m and (MONTHS.get(m.group(1)[:4]) or MONTHS.get(m.group(1)[:3])):
        mon2 = MONTHS.get(m.group(1)[:4]) or MONTHS.get(m.group(1)[:3])
        y2 = full_year(m.group(3)) if m.group(3) else (fallback_year or 0)
        if y2 and valid_ymd(y2, mon2, int(m.group(2))):
            return ymd(y2, mon2, int(m.group(2)))
    return ''


_RE_TIME = jsre(r'^(\d{1,2})(?:[:.](\d{2}))?(?:[:.]\d{2})?(a\.?m\.?|p\.?m\.?)?$')
_RE_TIME_4 = jsre(r'^(\d{2})(\d{2})$')


def parse_time(s):
    """'14:30', '2.30pm', '2pm', '1430' -> minutes after midnight, or -1."""
    s = _RE_WS.sub('', clean_cell(s).lower())
    if not s:
        return -1
    m = _RE_TIME.search(s)
    if not m:
        m = _RE_TIME_4.search(s)
        if not m:
            return -1
    groups = (m.group(0),) + m.groups() + (None,) * (3 - len(m.groups()))
    h = int(groups[1])
    mi = int(groups[2]) if groups[2] else 0
    ap = groups[3][0] if groups[3] else ''
    if ap == 'p' and h < 12:
        h += 12
    if ap == 'a' and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return -1
    return h * 60 + mi


_RE_STAMP_DATE = jsre(r'\d{1,4}[\/.\-]\d{1,2}[\/.\-]\d{2,4}')
_RE_STAMP_TIME = jsre(r'(\d{1,2})[:.](\d{2})(?:[:.]\d{2})?\s*([ap]\.?\s?m\.?)?', 'i')
_RE_STAMP_SPLIT = jsre(r'[\/.\-\s]')
_RE_STAMP_AMPM = jsre(r'[\s.]')
_RE_STAMP_HOUR = jsre(r'\b(\d{1,2})\s*([ap])\.?\s?m\b\.?', 'i')


def stamp_order(cells):
    """Which way round the dates in a column of timestamps are written ('dmy' unless a day over 12 says otherwise)."""
    for cell in cells:
        w = _RE_STAMP_SPLIT.split(js_string(cell) if js_truthy(cell) else '')
        if len(w) > 2 and u16len(w[0]) <= 2 and js_number(w[1]) > 12:
            return 'mdy'
        if len(w) > 2 and u16len(w[0]) <= 2 and js_number(w[0]) > 12:
            return 'dmy'
    return 'dmy'


def parse_stamp(text, order=None):
    """A timestamp cell such as '03/12/2026 17:55:10', '2026-12-03 17:55', '12/3/2026 5:55 PM' or
    '03.12.2026 08:00' as 'YYYY-MM-DDTHH:MM' (or '' when there is no date)."""
    t = clean_cell(text)
    d = parse_date(t, order)
    if not d:
        return ''
    rest = _RE_STAMP_DATE.sub(' ', t, count=1)
    m = _RE_STAMP_TIME.search(rest)
    tm = parse_time(m.group(1) + ':' + m.group(2) + (_RE_STAMP_AMPM.sub('', m.group(3)) if m.group(3) else '')) if m else -1
    if not m:
        hm = _RE_STAMP_HOUR.search(rest)
        if hm:
            tm = parse_time(hm.group(1) + hm.group(2) + 'm')
    return d + 'T' + (fmt_time(tm) if tm >= 0 else '00:00')


def fmt_time(minutes):
    if minutes is None or minutes < 0:
        return ''
    return pad2(minutes // 60) + ':' + pad2(minutes % 60)


def fmt_time12(minutes):
    if minutes is None or minutes < 0:
        return ''
    h, mi = minutes // 60, minutes % 60
    h12 = 12 if h % 12 == 0 else h % 12
    return js_string(h12) + (':' + pad2(mi) if mi else '') + ('pm' if h >= 12 else 'am')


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
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + (3 if mp < 10 else -9)
    return yoe + era * 400 + (m <= 2), m, d


def date_obj(iso):
    """new Date(Date.UTC(y, m - 1, d)) as days since 1970-01-01, or None for an invalid date."""
    p = _s(iso).split('-')
    vals = [js_number(p[i]) if i < len(p) else _NAN for i in range(3)]
    if any(v != v or v in (_INF, -_INF) for v in vals):
        return None
    y, m0, d = math.trunc(vals[0]), math.trunc(vals[1] - 1), math.trunc(vals[2])
    if 0 <= y <= 99:
        y += 1900
    y += m0 // 12
    days = _days_from_civil(y, m0 % 12 + 1, 1) + d - 1
    return days if abs(days) <= 100000000 else None


def fmt_date(iso, with_year=False):
    if not js_truthy(iso):
        return ''
    days = date_obj(iso)
    if days is None:
        return 'undefined NaN undefined' + (' NaN' if with_year else '')
    y, m, d = _civil_from_days(days)
    return DAY_NAMES[(days + 4) % 7] + ' ' + str(d) + ' ' + MONTH_NAMES[m - 1] + (' ' + str(y) if with_year else '')


def add_days(iso, n):
    days, n = date_obj(iso), js_number(n)
    if days is None or n != n or n in (_INF, -_INF):
        return 'NaN-NaN-NaN'
    day = _civil_from_days(days)[2]
    return ymd(*_civil_from_days(days - day + math.trunc(day + n)))


def days_between(a, b):
    da, db = date_obj(a), date_obj(b)
    return _NAN if da is None or db is None else db - da


def date_near(text, today, lean=None):
    """A date written without a year ("Tue 1 Dec") read as the one nearest to today, leaning to the
    recent past (a training register), the coming weeks (a form about matches) or neither."""
    if not js_truthy(today):
        return parse_date(text, 'dmy')
    y = js_number(u16slice(js_string(today), 0, 4))
    best, best_score = '', 1e9
    for yy in (y - 1, y, y + 1):
        d = parse_date(text, 'dmy', yy)
        if not d or d == best:
            continue
        diff = days_between(today, d)
        if lean == 'past':
            score = diff + 1000 if diff > 14 else abs(diff)
        elif lean == 'future':
            score = 1000 - diff if diff < -42 else abs(diff)
        else:
            score = abs(diff)
        if score < best_score:
            best_score, best = score, d
    return best


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------
_RE_LINES = re.compile(r'\r?\n')


def sniff_delimiter(text):
    first = '\n'.join([l for l in _RE_LINES.split(text) if js_trim(l)][:5])
    best, best_n = ',', -1
    for d in [',', ';', '\t', '|']:
        n, q = 0, False
        for c in first:
            if c == '"':
                q = not q
            elif not q and c == d:
                n += 1
        if n > best_n:
            best_n, best = n, d
    return best


def parse_csv(text, delim=None):
    text = _s(text)
    if text.startswith('\ufeff'):
        text = text[1:]
    delim = delim or sniff_delimiter(text)
    rows, row, cell, q, i, n = [], [], '', False, 0, len(text)
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    cell += '"'
                    i += 2
                    continue
                q = False
                i += 1
                continue
            cell += c
            i += 1
            continue
        if c == '"' and js_trim(cell) == '':
            q, cell = True, ''
            i += 1
            continue
        if c == delim:
            row.append(cell)
            cell = ''
            i += 1
            continue
        if c in '\r\n':
            row.append(cell)
            rows.append(row)
            row, cell = [], ''
            if c == '\r' and i + 1 < n and text[i + 1] == '\n':
                i += 1
            i += 1
            continue
        cell += c
        i += 1
    if cell != '' or row:
        row.append(cell)
        rows.append(row)
    return [[clean_cell(c) for c in r] for r in rows]


def csv_cell(v):
    s = '' if v is None else js_string(v)
    if re.match('[=+@]', s) or re.match('-[^0-9]', s):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if re.search('[",\r\n]', s) else s


def to_csv(rows):
    return '\r\n'.join(','.join(csv_cell(v) for v in r) for r in rows) + '\r\n'


def find_columns(rows, spec):
    """Finds the header row and maps fields to column indexes using lists of synonyms.
    Scores each of the first rows and keeps the one with the most recognised headers, so a
    title line above the real header ("Corvid Park RFC - registered players") is passed over."""
    best = None
    for r in range(min(len(rows), 8)):
        hdr = [norm(c) for c in rows[r]]
        mp, hits, exact_name = {}, 0, False
        for field in spec:
            syn = spec[field]

            def free(c, hdr=hdr, mp=mp):
                return bool(hdr[c]) and not any(v == c for v in mp.values())
            # Exact matches first, in the order the synonyms are listed (so "Completion time" beats
            # "Start time"), then any header containing one of the words.
            for w in syn:
                if mp.get(field) is not None:
                    break
                for c in range(len(hdr)):
                    if free(c) and hdr[c] == w:
                        mp[field] = c
                        hits += 1
                        if field == 'name':
                            exact_name = True
                        break
            for c in range(len(hdr)):
                if mp.get(field) is not None:
                    break
                if free(c) and any((' ' + x + ' ') in (' ' + hdr[c] + ' ') for x in syn):
                    mp[field] = c
                    hits += 1
        good = hits >= 2 or (hits >= 1 and exact_name)
        if good and (best is None or hits > best['hits']):
            best = {'headerRow': r, 'map': mp, 'headers': rows[r], 'hits': hits}
    if best is None:
        return None
    return {'headerRow': best['headerRow'], 'map': best['map'], 'headers': best['headers']}


# ---------------------------------------------------------------------------
# Formats and positions
# ---------------------------------------------------------------------------
def _pos(n, code, name, unit, fam, fr=False, specialist=False):
    p = {'n': n, 'code': code, 'name': name, 'unit': unit, 'fam': fam}
    if fr:
        p['fr'] = True
    if specialist:
        p['specialist'] = True
    return p


def _words(pairs):
    return [[jsre(src), ns] for src, ns in pairs]


# unit: forward or back. fam: positions in the same family are close cousins.
FORMATS = {
    'union15': {
        'id': 'union15', 'name': 'Rugby union (15-a-side)', 'starters': 15, 'maxBench': 8, 'defaultBench': 8, 'frontRowLaw': True,
        'benchForwards': {8: 5, 7: 5, 6: 4, 5: 3, 4: 2, 3: 2, 2: 1, 1: 1, 0: 0},
        'positions': [
            _pos(1, 'LH', 'Loosehead prop', 'F', 'prop', fr=True), _pos(2, 'HK', 'Hooker', 'F', 'hooker', fr=True),
            _pos(3, 'TH', 'Tighthead prop', 'F', 'prop', fr=True), _pos(4, 'LK', 'Lock', 'F', 'lock'),
            _pos(5, 'LK', 'Lock', 'F', 'lock'), _pos(6, 'BF', 'Blindside flanker', 'F', 'backrow'),
            _pos(7, 'OF', 'Openside flanker', 'F', 'backrow'), _pos(8, 'N8', 'Number 8', 'F', 'backrow'),
            _pos(9, 'SH', 'Scrum-half', 'B', 'scrumhalf'), _pos(10, 'FH', 'Fly-half', 'B', 'flyhalf'),
            _pos(11, 'LW', 'Left wing', 'B', 'back3'), _pos(12, 'IC', 'Inside centre', 'B', 'centre'),
            _pos(13, 'OC', 'Outside centre', 'B', 'centre'), _pos(14, 'RW', 'Right wing', 'B', 'back3'),
            _pos(15, 'FB', 'Full-back', 'B', 'back3'),
        ],
        'links': [['prop', 'hooker'], ['lock', 'backrow'], ['flyhalf', 'centre'], ['flyhalf', 'scrumhalf'], ['centre', 'back3'], ['flyhalf', 'back3']],
        'words': _words([
            (r'^(lh|lhp|loosehead|loose ?head|loose ?head prop|lh prop)$', [1]),
            (r'^(th|thp|tighthead|tight ?head|tight ?head prop|th prop)$', [3]),
            (r'^(prop|props|prop either side|either side prop)$', [1, 3]),
            (r'^(hk|hooker|hook)$', [2]),
            (r'^(front ?row|fr)$', [1, 2, 3]),
            (r'^(lk|lock|locks|second ?row|2nd ?row|engine room)$', [4, 5]),
            (r'^(blindside|blind ?side|blindside flanker|bsf|6)$', [6]),
            (r'^(openside|open ?side|openside flanker|osf|7|fetcher)$', [7]),
            (r'^(flanker|flank|wing ?forward|fl)$', [6, 7]),
            (r'^(back ?row|loose ?forward|backrow)$', [6, 7, 8]),
            (r'^(n8|no8|no 8|number 8|number eight|eighth man|8 man|eightman)$', [8]),
            (r'^(sh|scrum ?half|scrumhalf|half ?back|9|nine)$', [9]),
            (r'^(fh|fly ?half|flyhalf|outside half|out ?half|stand ?off|first five|first 5|first five eighth|10|ten)$', [10]),
            (r'^(halves|half backs)$', [9, 10]),
            (r'^(ic|inside centre|inside center|second five|second 5|12)$', [12]),
            (r'^(oc|outside centre|outside center|13)$', [13]),
            (r'^(centre|center|centres|centers|ce|c|midfield)$', [12, 13]),
            (r'^(lw|left wing)$', [11]),
            (r'^(rw|right wing)$', [14]),
            (r'^(wing|winger|wings|w)$', [11, 14]),
            (r'^(fb|full ?back|fullback|15)$', [15]),
            (r'^(back three|back 3|outside back|outside backs)$', [11, 14, 15]),
            (r'^(utility back|utility)$', [12, 13, 15]),
        ]),
    },
    'sevens': {
        'id': 'sevens', 'name': 'Rugby sevens', 'starters': 7, 'maxBench': 5, 'defaultBench': 5, 'frontRowLaw': False, 'minFrontRow': 3,
        'benchForwards': {5: 2, 4: 2, 3: 1, 2: 1, 1: 1, 0: 0},
        'positions': [
            _pos(1, 'LP', 'Loosehead prop', 'F', 'prop', fr=True), _pos(2, 'HK', 'Hooker', 'F', 'hooker', fr=True),
            _pos(3, 'TP', 'Tighthead prop', 'F', 'prop', fr=True), _pos(4, 'SH', 'Scrum-half', 'B', 'scrumhalf'),
            _pos(5, 'FH', 'Fly-half', 'B', 'flyhalf'), _pos(6, 'CE', 'Centre', 'B', 'centre'), _pos(7, 'WG', 'Wing', 'B', 'back3'),
        ],
        'links': [['prop', 'hooker'], ['flyhalf', 'centre'], ['flyhalf', 'scrumhalf'], ['centre', 'back3']],
        'words': _words([
            (r'^(lh|lhp|loosehead|loose ?head|prop|props|front ?row|lock|second ?row|forward|forwards|back ?row|flanker|number 8|n8|1)$', [1, 3]),
            (r'^(th|thp|tighthead|tight ?head|3)$', [3]),
            (r'^(hk|hooker|hook|2)$', [2]),
            (r'^(sh|scrum ?half|scrumhalf|half ?back|9|4)$', [4]),
            (r'^(fh|fly ?half|flyhalf|outside half|stand ?off|10|5)$', [5]),
            (r'^(centre|center|centres|ic|oc|inside centre|outside centre|12|13|6)$', [6]),
            (r'^(wing|winger|wings|full ?back|fullback|fb|back three|11|14|15|7)$', [7]),
        ]),
    },
    'football11': {
        'id': 'football11', 'name': 'Football (11-a-side, 4-4-2)', 'starters': 11, 'maxBench': 7, 'defaultBench': 5, 'frontRowLaw': False,
        'benchForwards': {7: 4, 6: 3, 5: 3, 4: 2, 3: 2, 2: 1, 1: 1, 0: 0},
        'unitNames': {'F': 'defence and keeper', 'B': 'midfield and attack'},
        'positions': [
            _pos(1, 'GK', 'Goalkeeper', 'F', 'keeper', specialist=True), _pos(2, 'RB', 'Right back', 'F', 'fullback'),
            _pos(3, 'LB', 'Left back', 'F', 'fullback'), _pos(4, 'CB', 'Centre back', 'F', 'centreback'),
            _pos(5, 'CB', 'Centre back', 'F', 'centreback'), _pos(6, 'CM', 'Centre midfield', 'B', 'cm'),
            _pos(7, 'RM', 'Right midfield', 'B', 'wide'), _pos(8, 'CM', 'Centre midfield', 'B', 'cm'),
            _pos(9, 'ST', 'Striker', 'B', 'striker'), _pos(10, 'ST', 'Striker', 'B', 'striker'), _pos(11, 'LM', 'Left midfield', 'B', 'wide'),
        ],
        'links': [['fullback', 'centreback'], ['fullback', 'wide'], ['cm', 'wide'], ['wide', 'striker'], ['cm', 'centreback']],
        'words': _words([
            (r'^(gk|goalkeeper|goalie|keeper|1)$', [1]),
            (r'^(rb|right back|right ?wing ?back|rwb)$', [2]),
            (r'^(lb|left back|left ?wing ?back|lwb)$', [3]),
            (r'^(fb|full ?back|full ?backs|wing ?back|wing ?backs)$', [2, 3]),
            (r'^(cb|centre back|center back|centre half|center half|cbs|central defender)$', [4, 5]),
            (r'^(defender|defence|defense|def|d)$', [4, 5, 2, 3]),
            (r'^(cm|centre mid|center mid|centre midfield|central midfield|cdm|dm|cam|am|holding mid)$', [6, 8]),
            (r'^(midfield|midfielder|mid|m)$', [6, 8, 7, 11]),
            (r'^(rm|right mid|right midfield|right wing|rw)$', [7]),
            (r'^(lm|left mid|left midfield|left wing|lw)$', [11]),
            (r'^(winger|wing|wide|wide mid)$', [7, 11]),
            (r'^(st|striker|forward|cf|centre forward|center forward|attack|attacker|fw)$', [9, 10]),
        ]),
    },
    'netball7': {
        'id': 'netball7', 'name': 'Netball (7-a-side)', 'starters': 7, 'maxBench': 5, 'defaultBench': 3, 'frontRowLaw': False,
        'benchForwards': {5: 2, 4: 2, 3: 1, 2: 1, 1: 1, 0: 0},
        'unitNames': {'F': 'defence', 'B': 'centre court and attack'},
        'positions': [
            _pos(1, 'GK', 'Goal keeper', 'F', 'circle-d'), _pos(2, 'GD', 'Goal defence', 'F', 'circle-d'),
            _pos(3, 'WD', 'Wing defence', 'F', 'mid-d'), _pos(4, 'C', 'Centre', 'B', 'centre'),
            _pos(5, 'WA', 'Wing attack', 'B', 'mid-a'), _pos(6, 'GA', 'Goal attack', 'B', 'circle-a'),
            _pos(7, 'GS', 'Goal shooter', 'B', 'circle-a'),
        ],
        'links': [['circle-d', 'mid-d'], ['mid-d', 'centre'], ['centre', 'mid-a'], ['mid-a', 'circle-a']],
        'words': _words([
            (r'^(gk|goal keeper|goalkeeper|keeper)$', [1]),
            (r'^(gd|goal defence|goal defense)$', [2]),
            (r'^(wd|wing defence|wing defense)$', [3]),
            (r'^(c|centre|center)$', [4]),
            (r'^(wa|wing attack)$', [5]),
            (r'^(ga|goal attack)$', [6]),
            (r'^(gs|goal shooter|shooter)$', [7]),
            (r'^(defence|defense|defender|circle defence)$', [1, 2]),
            (r'^(shooting|shooters|circle attack)$', [6, 7]),
            (r'^(mid court|midcourt|centre court)$', [3, 4, 5]),
        ]),
    },
    'hockey11': {
        'id': 'hockey11', 'name': 'Hockey (11-a-side)', 'starters': 11, 'maxBench': 5, 'defaultBench': 5, 'frontRowLaw': False,
        'benchForwards': {5: 2, 4: 2, 3: 1, 2: 1, 1: 1, 0: 0},
        'unitNames': {'F': 'defence and keeper', 'B': 'midfield and attack'},
        'positions': [
            _pos(1, 'GK', 'Goalkeeper', 'F', 'keeper', specialist=True), _pos(2, 'RB', 'Right back', 'F', 'defence'),
            _pos(3, 'CB', 'Centre back', 'F', 'defence'), _pos(4, 'CB', 'Centre back', 'F', 'defence'),
            _pos(5, 'LB', 'Left back', 'F', 'defence'), _pos(6, 'RM', 'Right midfield', 'B', 'midfield'),
            _pos(7, 'CM', 'Centre midfield', 'B', 'midfield'), _pos(8, 'LM', 'Left midfield', 'B', 'midfield'),
            _pos(9, 'RF', 'Right forward', 'B', 'attack'), _pos(10, 'CF', 'Centre forward', 'B', 'attack'),
            _pos(11, 'LF', 'Left forward', 'B', 'attack'),
        ],
        'links': [['defence', 'midfield'], ['midfield', 'attack']],
        'words': _words([
            (r'^(gk|goalkeeper|goalie|keeper|1)$', [1]),
            (r'^(rb|right back|right half)$', [2]),
            (r'^(lb|left back|left half)$', [5]),
            (r'^(cb|centre back|center back|sweeper|centre half|center half)$', [3, 4]),
            (r'^(defence|defense|defender|back|def|d)$', [3, 4, 2, 5]),
            (r'^(rm|right mid|right midfield|right inner)$', [6]),
            (r'^(lm|left mid|left midfield|left inner)$', [8]),
            (r'^(cm|centre mid|center mid|centre midfield|centre half|link)$', [7]),
            (r'^(midfield|midfielder|mid|m)$', [7, 6, 8]),
            (r'^(rf|right forward|right wing)$', [9]),
            (r'^(lf|left forward|left wing)$', [11]),
            (r'^(cf|centre forward|center forward|striker)$', [10]),
            (r'^(forward|attack|attacker|fw|f)$', [10, 9, 11]),
        ]),
    },
}


def get_format(fmt_id):
    return (FORMATS.get(fmt_id) if isinstance(fmt_id, str) else None) or FORMATS['union15']


def pos_by_n(fmt, n):
    if isinstance(n, bool):
        return None
    for p in fmt['positions']:
        if p['n'] == n:
            return p
    return None


def linked(fmt, a, b):
    return any((l[0] == a and l[1] == b) or (l[0] == b and l[1] == a) for l in fmt['links'])


_RE_NO8 = jsre(r'\bno\.\s*8\b')
_RE_BRACKETS = jsre(r'\(([^)]*)\)')
_RE_POS_FILLER = jsre(r'\bcan (also )?(do|cover|play)\b|\bat a push\b|\bif needed\b|\bemergency\b|\bnormally\b|\bmainly\b|\bpreferably\b|\balso\b|\btoo\b|\bas well\b|\b(either|both) sides?\b|\bside\b|\bpositions?\b|\bonly\b')
_RE_POS_SPLIT = jsre(r'\s*(?:[\/,;&|+]|\bor\b|\band\b|\s-\s)\s*')
_RE_POS_JUNK = jsre(r'[^a-z0-9 ]')
_RE_1_2_DIGITS = jsre(r'^\d{1,2}$')
_RE_NUMBER_LIST = jsre(r'^\d{1,2}( \d{1,2})+$')


def parse_positions(text, fmt):
    """Reads "Hooker / Prop", "1,3", "LHP (can do TH)", "back row; 4/5" into ranked positions."""
    out, unread = [], []
    s = _RE_NO8.sub('no 8', clean_cell(text).lower())
    s = _RE_BRACKETS.sub(lambda m: ', ' + m.group(1), s)
    s = _RE_POS_FILLER.sub(',', s)
    tokens = [js_trim(_RE_WS.sub(' ', _RE_POS_JUNK.sub(' ', t))) for t in _RE_POS_SPLIT.split(s)]
    rank = 0
    for tok in [t for t in tokens if t]:
        found = None
        if _RE_1_2_DIGITS.search(tok) and pos_by_n(fmt, int(tok)) and fmt['id'] != 'netball7':
            found = [int(tok)]
        if not found:
            for rx, ns in fmt['words']:
                if rx.search(tok):
                    found = ns
                    break
        if not found and _RE_NUMBER_LIST.search(tok):
            found = [n for n in (int(x) for x in tok.split(' ')) if pos_by_n(fmt, n)] or None
        if not found:
            unread.append(tok)
            continue
        added = False
        for n in found:
            if not any(p['n'] == n for p in out):
                out.append({'n': n, 'rank': rank})
                added = True
        if added:
            rank += 1
    return {'positions': out, 'unread': unread}


# ---------------------------------------------------------------------------
# Squad list
# ---------------------------------------------------------------------------
SQUAD_COLUMNS = {
    'name': ['name', 'player', 'player name', 'full name', 'fullname', 'member', 'member name', 'players'],
    'first': ['first name', 'firstname', 'forename', 'given name', 'first'],
    'last': ['last name', 'lastname', 'surname', 'family name', 'last'],
    'positions': ['positions', 'position', 'pos', 'preferred positions', 'playing position', 'positions played', 'primary position', 'main position', 'position 1',
                  'plays', 'plays at', 'best position', 'usual position', 'positions s', 'position s'],
    'positions2': ['secondary position', 'secondary positions', 'other positions', 'position 2', 'second position', 'can also play', 'cover'],
    'fr': ['front row', 'front row trained', 'fr', 'fr trained', 'front row qualified', 'can play front row', 'front row capable', 'front row cover',
           'scrum trained', 'scrummage trained', 'can scrum', 'trained to scrum', 'fr qualified'],
    'rating': ['rating', 'grade', 'ability', 'level', 'score', 'standard'],
    'team': ['team', 'usual team', 'squad', 'preferred team', 'xv', 'side', 'normal team', 'normally plays for', 'plays for', 'usually plays for', 'usual side', 'normal side'],
    'aliases': ['nickname', 'nicknames', 'known as', 'aliases', 'alias', 'whatsapp name', 'display name', 'also known as', 'goes by'],
    'phone': ['phone', 'mobile', 'mobile number', 'phone number', 'tel', 'telephone', 'whatsapp', 'whatsapp number', 'contact number'],
    'role': ['role', 'captain', 'captaincy', 'leadership', 'c vc', 'c or vc', 'captain or vice'],
    'kicker': ['kicker', 'goal kicker', 'goalkicker', 'kicks', 'place kicker'],
    'status': ['status', 'injury', 'injured', 'fitness', 'availability status', 'injury status'],
    'until': ['injured until', 'out until', 'unavailable until', 'back on', 'return date', 'expected return'],
    'notes': ['notes', 'note', 'comments', 'comment', 'info'],
}

_RE_YES = jsre(r'^(y|yes|true|1|x|tick|trained|qualified|ok|fr|front row|yes trained)$')
_RE_YES_START = jsre(r'^yes\b')
_RE_NO = jsre(r'^(n|no|false|0|not trained|none|na|n a)$')
_RE_NO_START = jsre(r'^no\b')
_RE_FR_WORDS = jsre(r'(lh|th|hk|prop|hooker|loose|tight)')


def yes_no(s):
    t = norm(s)
    if not t:
        return None
    if _RE_YES.search(t) or _RE_YES_START.search(t):
        return True
    if _RE_NO.search(t) or _RE_NO_START.search(t):
        return False
    if _RE_FR_WORDS.search(t):
        return True
    return None


_RE_RATING = jsre(r'^(\d+(?:\.\d+)?)\s*(?:\/\s*(\d+))?\s*%?$')
_RE_GRADE = jsre(r'^[a-e][+-]?$')


def parse_rating(s):
    t = clean_cell(s).lower()
    if not t:
        return None
    m = _RE_RATING.search(t)
    if m:
        v = js_number(m.group(1))
        of = js_number(m.group(2)) if m.group(2) else (100 if t.endswith('%') else (100 if v > 10 else (10 if v > 5 else 5)))
        if of <= 0:
            return None
        r = 1 + 4 * min(1, max(0, (v - (1 if of == 5 else (1 if of == 10 else 0))) / (4 if of == 5 else (9 if of == 10 else of))))
        return _num(js_round(r * 2) / 2)
    if _RE_GRADE.search(t):
        return 5 - 'abcde'.index(t[0])
    if re.search('1st|first|starter|top', t):
        return 4.5
    if re.search('2nd|second', t):
        return 3
    if re.search('3rd|third|development|dev|new|beginner|novice', t):
        return 2
    return None


_RE_ROLE_C = jsre(r'^(c|capt|captain|skipper|club captain|team captain)$')
_RE_ROLE_VC = jsre(r'^(vc|vice|vice captain|vice capt|vicecaptain)$')


def parse_role(s):
    t = norm(s)
    if _RE_ROLE_C.search(t):
        return 'C'
    if _RE_ROLE_VC.search(t):
        return 'VC'
    if t in ('yes', 'y'):
        return 'C'
    return ''


_RE_INJURY = jsre(r'injur|crock|knock|out|unavail|concuss|broken|torn|rehab|sick|ill\b|gtg no|not fit|unfit|suspend|ban')
_RE_FIT = jsre(r'^(fit|available|ok|fine|good|none|no)$')


def parse_injury(s):
    t = norm(s)
    if not t:
        return False
    return bool(_RE_INJURY.search(t)) and not _RE_FIT.search(t)


_RE_NOT_A_PLAYER = jsre(r'^(total|totals|tbc|tba|unknown|n\/a)$', 'i')
_RE_ALIAS_SPLIT = jsre(r'[,;\/]|\baka\b')


def read_squad(text, opts=None):
    opts = opts or {}
    fmt = get_format(opts.get('format'))
    rows = parse_csv(text)
    problems, players, unread_positions = [], [], []
    if js_truthy(opts.get('columns')):
        hr = opts.get('headerRow') or 0
        cols = {'headerRow': hr, 'map': opts['columns'], 'headers': (rows[hr] if isinstance(hr, int) and 0 <= hr < len(rows) else None) or []}
    else:
        cols = find_columns(rows, SQUAD_COLUMNS)
    if not rows or not any(any(r) for r in rows):
        return {'players': [], 'problems': [{'row': 0, 'text': 'The squad file is empty.'}], 'columns': None, 'ignored': []}
    if not cols or (cols['map'].get('name') is None and cols['map'].get('first') is None):
        return {'players': [], 'problems': [{'row': 1, 'text': 'Could not find a name column. Name one column "Name" (or "First name" and "Surname"), or pick the columns below.'}], 'columns': cols, 'ignored': []}
    mp, used = cols['map'], {}
    for k in js_keys(mp):
        used[mp[k]] = k
    ignored = [h for i, h in enumerate(cols.get('headers') or []) if h and used.get(i) is None]
    seen = {}
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue

        def get(f, row=row):
            return unguard(_at(row, mp[f]) or '') if mp.get(f) is not None else ''
        name = get('name')
        if not name and (get('first') or get('last')):
            name = js_trim(get('first') + ' ' + get('last'))
        elif name and mp.get('last') is not None and get('last') and get('last') not in name:
            name = name + ' ' + get('last')
        name = js_trim(_RE_WS.sub(' ', name))
        if not name:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ' has no name, so it was skipped.'})
            continue
        if _RE_NOT_A_PLAYER.search(name):
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ' ("' + name + '") is not a player, so it was skipped.'})
            continue
        pos_text = ', '.join(x for x in [get('positions'), get('positions2')] if x)
        pp = parse_positions(pos_text, fmt)
        if pp['unread']:
            unread_positions.append({'row': r + 1, 'name': name, 'words': pp['unread']})
        fr_flag = yes_no(get('fr'))
        lists_fr = any((pos_by_n(fmt, p['n']) or {}).get('fr') for p in pp['positions'])
        fr_capable = False if fr_flag is False else (fr_flag is True or lists_fr)
        if fr_flag is False and lists_fr:
            problems.append({'row': r + 1, 'text': name + ' lists a front-row position but is marked as not front-row trained, so they will not be picked in the front row.'})
        if fr_flag is True and not lists_fr and fmt['frontRowLaw']:
            problems.append({'row': r + 1, 'text': name + ' is marked front-row trained but lists no front-row position, so they count as able to cover any front-row position. Add LH, HK or TH to be precise.'})
        rating = parse_rating(get('rating'))
        status_text, until_text = get('status'), get('until')
        injured = parse_injury(status_text)
        until = parse_date(until_text, 'dmy', opts.get('year')) or (parse_date(status_text, 'dmy', opts.get('year')) if injured else '')
        if until_text and not until:
            problems.append({'row': r + 1, 'text': 'Could not read the date "' + until_text + '" for ' + name + '.'})
        aliases = [a for a in (js_trim(re.sub('["\']', '', a)) for a in _RE_ALIAS_SPLIT.split(get('aliases'))) if a]
        key = norm(name)
        pid = slug(name)
        if seen.get(key):
            problems.append({'row': r + 1, 'text': name + ' appears twice in the squad list (rows ' + str(seen[key]) + ' and ' + str(r + 1) + '); the second row was skipped.'})
            continue
        seen[key] = r + 1
        n0 = 2
        while any(p['id'] == pid for p in players):
            pid = slug(name) + '-' + str(n0)
            n0 += 1
        parts = name.split(' ')
        players.append({
            'id': pid, 'name': name, 'first': parts[0], 'last': parts[-1] if len(parts) > 1 else '',
            'aliases': aliases, 'phone': phone_key(get('phone')),
            'positions': pp['positions'], 'posText': pos_text,
            'frFlag': fr_flag, 'fr': fr_capable,
            'rating': 3 if rating is None else rating, 'ratingGiven': rating is not None,
            'team': clean_cell(get('team')), 'role': parse_role(get('role')), 'kicker': yes_no(get('kicker')) is True,
            'injured': injured, 'injuredUntil': until, 'statusText': status_text, 'notes': get('notes'), 'row': r + 1,
        })
        if not pp['positions']:
            problems.append({'row': r + 1, 'text': name + ' has no position the app recognised' + (' ("' + pos_text + '")' if pos_text else '') + ', so they will only be picked to fill a gap.'})
    for u in unread_positions:
        problems.append({'row': u['row'], 'text': 'For ' + u['name'] + ', could not read "' + '", "'.join(u['words']) + '" as a position.'})
    return {'players': players, 'problems': problems, 'columns': cols, 'ignored': ignored}


# ---------------------------------------------------------------------------
# Matching a sender or a name to a player
# ---------------------------------------------------------------------------
NICK_GROUPS = [g.split(' ') for g in [
    'tom thomas tommy', 'will william billy bill liam wills', 'rob robert bob bobby robbie', 'dan daniel danny',
    'jim james jimmy jamie jimbo', 'mike michael mikey mick mickey', 'chris christopher kit', 'matt matthew matty',
    'sam samuel sammy', 'ben benjamin benji benny', 'joe joseph joey', 'jack jackson', 'jon jonathan jonny johnny john',
    'alex alexander al alec ali', 'ed edward eddie ted teddy ned', 'harry henry hal hank', 'charlie charles chas chaz',
    'fred frederick freddie freddy', 'nick nicholas nicky', 'andy andrew drew', 'josh joshua', 'olly oliver ollie',
    'rich richard rick ricky dick', 'pete peter', 'steve stephen steven stevie', 'tony anthony ant', 'toby tobias',
    'gus angus', 'archie archibald', 'theo theodore', 'zach zachary zack zak', 'seb sebastian', 'max maximilian maxwell',
    'dom dominic', 'fin finn finley finlay', 'greg gregory', 'jake jacob', 'luke lucas', 'nate nathan nathaniel',
    'phil philip phillip', 'ray raymond', 'ron ronald ronnie', 'stu stuart stewart', 'tim timothy timmy', 'vince vincent',
    'cam cameron', 'callum cal', 'hugh hughie hugo', 'kieran kez', 'rhys reece', 'dave david davey dai', 'gaz gary gareth',
    'jonty jonathan', 'jez jeremy', 'mo mohammed mohammad muhammad', 'oz oscar ossie', 'paddy patrick pat', 'ollie oliver',
    'si simon', 'tobi tobias', 'fitz fitzgerald', 'iz isaac', 'izzy isabel isabella', 'liz elizabeth beth lizzie',
    'kate katherine catherine katie kat', 'jess jessica', 'becky rebecca', 'ellie eleanor elle', 'soph sophie sophia',
    'abby abigail abi', 'hannah han', 'meg megan', 'nat natalie natasha', 'char charlotte lottie',
]]


def nick_set(first):
    return list(_nick_tuple(norm(first)))


@functools.lru_cache(maxsize=1 << 14)
def _nick_tuple(f):
    out = [f]
    for g in NICK_GROUPS:
        if f in g:
            for x in g:
                if x not in out:
                    out.append(x)
    return tuple(out)


@functools.lru_cache(maxsize=1 << 14)
def _nick_members(first):
    """nick_set as a set, for the membership tests when matching a name."""
    return frozenset(_nick_tuple(norm(first)))


@functools.lru_cache(maxsize=1 << 16)
def edit_distance(a, b):
    n, m = len(a), len(b)
    if not n:
        return m
    if not m:
        return n
    d = [[i] + [0] * m for i in range(n + 1)]
    for j in range(1, m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            v = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, d[i - 2][j - 2] + 1)
            d[i][j] = v
    return d[n][m]


@functools.lru_cache(maxsize=1 << 16)
def bounded_distance(a, b, mx):
    """The edit distance when it is at most mx; mx + 1 as soon as the two are clearly further apart."""
    if abs(len(a) - len(b)) > mx:
        return mx + 1
    n, m = len(a), len(b)
    prev2, prev = None, list(range(m + 1))
    for i in range(1, n + 1):
        cur = [i]
        row_min = i
        for j in range(1, m + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if prev2 is not None and i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                v = min(v, prev2[j - 2] + 1)
            cur.append(v)
            if v < row_min:
                row_min = v
        if row_min > mx:
            return mx + 1
        prev2, prev = prev, cur
    return prev[m]


_RE_SENDER_TILDE = jsre(r'^~\s*')
_RE_SENDER_PARENS = jsre(r'\((?:[^)]*)\)')
_RE_SENDER_SQUARE = jsre(r'\[[^\]]*\]')
_RE_SENDER_TEAMS = jsre(r'\b(1sts?|2nds?|3rds?|firsts|seconds|thirds|vets|rfc|rugby)\b', 'i')


def clean_sender_name(raw):
    s = _RE_SENDER_TILDE.sub('', clean_cell(raw), count=1)
    s = _RE_SENDER_SQUARE.sub(' ', _RE_SENDER_PARENS.sub(' ', s))
    s = _RE_SENDER_TEAMS.sub(' ', s)
    return js_trim(_RE_WS.sub(' ', s))


_RE_PHONE_STRIP = re.compile('[\u200e\u202a\u202c~]')
_RE_PHONE_ONLY = jsre(r'^[\s+\d()\-.]+$')


def match_name(raw, players, extra_aliases=None):
    """Returns {id, method, candidates} where id is '' if no single player fits."""
    res = {'id': '', 'method': '', 'candidates': []}
    if not js_truthy(raw):
        return res
    raw = js_string(raw)
    # A saved choice only counts while that player is still in the squad (or it says "ignore").
    fixes = {}
    if isinstance(extra_aliases, dict) and extra_aliases:
        ids = {p['id'] for p in players if isinstance(p.get('id'), str)}
        for k, v in extra_aliases.items():
            if v == '__ignore' or (isinstance(v, str) and v in ids):
                fixes[k] = v
    ph = phone_key(raw)
    if ph and _RE_PHONE_ONLY.search(_RE_PHONE_STRIP.sub('', raw)):
        by_phone = [p for p in players if p['phone'] and p['phone'] == ph]
        if len(by_phone) == 1:
            return {'id': by_phone[0]['id'], 'method': 'phone number', 'candidates': []}
        if js_truthy(fixes.get(norm(raw))):
            return {'id': fixes[norm(raw)], 'method': 'your earlier choice', 'candidates': []}
        return {'id': '', 'method': 'unknown number', 'candidates': []}
    key = norm(clean_sender_name(raw))
    if js_truthy(fixes.get(norm(raw))):
        return {'id': fixes[norm(raw)], 'method': 'your earlier choice', 'candidates': []}
    if js_truthy(fixes.get(key)):
        return {'id': fixes[key], 'method': 'your earlier choice', 'candidates': []}
    if not key:
        return res
    for p in players:
        if norm(p['name']) == key:
            return {'id': p['id'], 'method': 'full name', 'candidates': []}
    by_alias = [p for p in players if any(norm(a) == key for a in p['aliases'])]
    if len(by_alias) == 1:
        return {'id': by_alias[0]['id'], 'method': 'nickname in squad list', 'candidates': []}
    toks = key.split(' ')
    f = toks[0]
    l = toks[-1] if len(toks) > 1 else ''
    fset = _nick_members(f)
    if l:
        def fits(p):
            pf, pl = norm(p['first']), norm(p['last'])
            first_ok = pf in fset or f in _nick_members(pf)
            last_ok = bool(pl) and (pl == l or (len(l) == 1 and pl[0] == l) or (len(l) >= 3 and pl.startswith(l)))
            return first_ok and last_ok
        cands = [p for p in players if fits(p)]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': ('first name' if norm(cands[0]['first']) == f else 'short name') + (' and initial' if len(l) == 1 else ' and surname'), 'candidates': []}
        if len(cands) > 1:
            return {'id': '', 'method': 'more than one player fits', 'candidates': [c['id'] for c in cands]}
        # "Price" style surname-first, or "Tom 2nd row"
        cands = [p for p in players if norm(p['last']) == f and l in _nick_members(norm(p['first']))]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': 'surname and first name', 'candidates': []}
    if len(toks) == 1 or not l:
        cands = [p for p in players if norm(p['first']) == f]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': 'first name (only one in the squad)', 'candidates': []}
        if len(cands) > 1:
            return {'id': '', 'method': 'more than one player has this first name', 'candidates': [c['id'] for c in cands]}
        cands = [p for p in players if norm(p['first']) in fset or f in _nick_members(norm(p['first']))]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': 'short form of a first name', 'candidates': []}
        if len(cands) > 1:
            return {'id': '', 'method': 'more than one player fits', 'candidates': [c['id'] for c in cands]}
        cands = [p for p in players if norm(p['last']) == f]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': 'surname (only one in the squad)', 'candidates': []}
        if len(cands) > 1:
            return {'id': '', 'method': 'more than one player has this surname', 'candidates': [c['id'] for c in cands]}
        cands = [p for p in players if any(f in norm(a).split(' ') for a in p['aliases'])]
        if len(cands) == 1:
            return {'id': cands[0]['id'], 'method': 'nickname in squad list', 'candidates': []}
    # Close spellings of the whole name, then of a lone first name or surname.
    best, best_ids = 99, []
    for p in players:
        names = [norm(p['name'])] + [norm(a) for a in p['aliases']]
        if len(toks) == 1:
            names = names + [norm(p['first']), norm(p['last'])]
        for nm in names:
            if not nm:
                continue
            allowed = max(1, max(len(key), len(nm)) // 6)
            if abs(len(key) - len(nm)) > min(allowed, 2):
                continue
            d = bounded_distance(key, nm, min(allowed, 2))
            if d <= allowed and d < 3:
                if d < best:
                    best, best_ids = d, [p['id']]
                elif d == best and p['id'] not in best_ids:
                    best_ids.append(p['id'])
    if len(best_ids) == 1:
        return {'id': best_ids[0], 'method': 'close spelling', 'candidates': []}
    if len(best_ids) > 1:
        return {'id': '', 'method': 'more than one close spelling', 'candidates': best_ids}
    return {'id': '', 'method': 'no player of that name', 'candidates': []}


# ---------------------------------------------------------------------------
# Reading a reply: in, out, maybe, unclear or nothing to do with availability
# ---------------------------------------------------------------------------
MEDIA_RE = jsre(r"""^(<?\s*media omitted\s*>?|image omitted|video omitted|audio omitted|sticker omitted|gif omitted|document omitted|contact card omitted|this message was deleted|you deleted this message|<attached:[^>]*>|null|missed voice call|missed video call|location: .*|waiting for this message.*|this message was edited)$""", 'i')
IN_RE = jsre(r"""\b(i'?m in|im in|i am in|count me in|put me (?:down|in)|in for|in please|in mate|in lads|in boys|in pal|available|avail|yes|yep|yeah|yup|aye|ye|y|deffo|defo|definitely|can play|can make it|can do|i'?ll be there|be there|good to go|playing|i'?m up for it|up for it|sound|all good|in)\b|\U0001F44D|\u2705|\U0001F4AA|\U0001F64B|\U0001F64C|\u2714|\u2611|\+1\b|\U0001F3C9""", 'i')
OUT_STRONG_RE = jsre(r"""\b(can'?t (?:make|play|do|come|be|get)|cant (?:make|play|do|come|be|get)|cannot (?:make|play|do|come|be|get)|won'?t (?:make|be)|wont (?:make|be)|not available|unavailable|not avail|count me out|i'?m out|im out|i am out|not in|not playing|no can do|out this week|out for|out sat|out saturday|out on|out please|out sorry|out mate|out lads|out boys|out|no|nope|nah|n|can'?t|cant|cannot|miss (?:this|sat|saturday|the game|it)|sit this one out|give it a miss|have to pull out|pull out|pulling out|crying off|drop out|dropping out)\b|\u274C|\U0001F44E|\U0001F6AB|\u2716""", 'i')
OUT_WEAK_RE = jsre(r"""\b(injured|injury|crocked|knock|hamstring|hammy|ankle|knee|shoulder|concussion|concussed|ill|sick|flu|covid|bug|away|holiday|wedding|working|at work|on shift|shift|stag|funeral|exam|exams|family thing|family do|birthday|christening|graduation|visiting|abroad|travelling)\b|\U0001F915|\U0001F912|\U0001F922|\u2708""", 'i')
MAYBE_RE = jsre(r"""\b(maybe|possibly|might|50 ?\/ ?50|fifty fifty|tbc|tbd|not sure|unsure|let you know|depends|hopefully|probably|prob|likely|will confirm|confirm (?:later|tomorrow|thursday|thurs|friday|by)|ask me later|touch and go|if needed|if you need|if short|if you'?re short|if stuck|if desperate|if required|at a push|could do|on standby|standby|as cover|tentative)\b|\U0001F91E|\U0001F914|\U0001F937""", 'i')
NEUTRAL_RE = jsre(r"""\b(no worries|no problem|no probs|no bother|no prob|can'?t wait|cant wait|no idea what time|nice one|well done|good luck|cheers|thanks|thank you|ta|haha|lol|what time|where is|where's|whats the|what's the|address|postcode|kit|socks|shorts)\b""", 'i')
CALL_RE = jsre(r"""\b(availability|avail|who'?s (?:in|out|available|playing|free)|who is (?:in|available|playing|free)|let me know if you(?:'re| are)? (?:in|available|free)|reply (?:in|with in)|in or out|in\/out|selection|team sheet|teamsheet|poll)\b""", 'i')
# Words that start a sentence but are not names: "Sorry can't make it" is the sender's own answer.
PROXY_STOP = jsre(r'^(in|out|available|unavailable|happy|only|bench|late|back|fit|count|it|that|he|she|they|there|here|what|who|where|everyone|everybody|someone|anyone|nobody|this|today|tomorrow|tonight|saturday|sat|sunday|friday|thursday|game|match|kick|ko|team|squad|my|i|im|ill|bus|minibus|coach|weather|pitch|training|kit|the|a|an|our|your|his|her|its|thats|whats|whos|lets|mine|ours|dad|mum|wife|missus|work|sorry|actually|also|and|just|still|now|unfortunately|gutted|honestly|sadly|think|probably|prob|maybe|deffo|defo|definitely|def|mate|lads|boys|guys|yeah|yes|no|nah|nope|ok|okay|sure|cheers|thanks|afraid|really|totally|likely|gonna|cant|wont|will|might|hopefully|apologies|annoyingly|again|last|next|so|well|but|oh|ah|haha|lol|ffs|bad|news|update|change|plan|turns|looks|seems|unless|if|when|then|which|everything|nothing|something|all|both|neither|either)$')
QUESTION_FIRST_PERSON = jsre(r"""\b(i|i'm|im|i am|i'll|ill|i can|i can't|i cant|me|my)\b""", 'i')

_RE_TEAM_1 = jsre(r'\b(1sts?|1s|firsts|first team|1st xv|1st team|first xv|1xv)\b')
_RE_TEAM_2 = jsre(r'\b(2nds?|2s|seconds|second team|2nd xv|2nd team|second xv|2xv|twos)\b')
_RE_TEAM_3 = jsre(r'\b(3rds?|3s|thirds|third team|3rd xv|3rd team|third xv|3xv|vets|veterans)\b')


def team_mention(t):
    """Team words: "2nds", "seconds", "2s", "2nd xv", "thirds" and so on, mapped to a team index."""
    m = []
    if _RE_TEAM_1.search(t):
        m.append(0)
    if _RE_TEAM_2.search(t):
        m.append(1)
    if _RE_TEAM_3.search(t):
        m.append(2)
    return m


def strip_neutral(t):
    return NEUTRAL_RE.sub(' ', t)


_RE_CURLY = re.compile('[\u2018\u2019]')
_RE_URL = jsre(r'https?:\/\/\S+')
_RE_PROXY = jsre(r"""^(?:put\s+|and\s+|also\s+)?([a-z][a-z\-]+(?:\s(?!(?:down|as|is|in|out|on|for|says|will|won|can|cannot|isn)\b)[a-z][a-z\-]+)?)(?:'s|\s+is|\s+says\s+(?:he'?s|she'?s|they'?re)|\s+will be|\s+won'?t|\s+can'?t|\s+cannot|\s+(?:down\s+)?as)\s+(.*)$""")
_RE_PROXY_REST = jsre(r'\b(in|out|available|unavailable|injured|not|maybe|playing|a maybe|down|crocked|away|working)\b|\U0001F44D|\u274C|\u2705')
_RE_PROXY_NEG = jsre(r"^\s*(?:won'?t|can'?t|cannot)")
_RE_NOT_OUT = jsre(r'\bnot out\b')
_RE_NOT_SURE = jsre(r'\bnot sure\b')
_RE_NOT_CERTAIN = jsre(r'\bnot (?:100%|a hundred percent|certain|definite)\b')
_RE_NEGATED_IN = jsre(r'\b(?:not available|not avail|not in|not playing|not coming|not able|no can do|definitely not|defo not|deffo not|def not|not this (?:week|time|one))\b')
_RE_MIGHT_BE_LATE = jsre(r'\b(?:might|may|could) be (?:a (?:bit|little) |slightly )?late\b')
_RE_OFFER_IF_NEEDED = jsre(r"""\b((?:can|happy to|could|will|i'?ll)\s+(?:also\s+)?(?:play|cover|do|fill in at|slot in at|go)\s+[a-z0-9 \-\/]+?)\s+if (?:needed|you need(?: me| one| someone)?|short|required|stuck|desperate)\b""")
_RE_REAL_CLAUSE_1 = jsre(r'[a-z0-9]')
_RE_REAL_CLAUSE_2 = jsre(r'[^\s.,!]')
_RE_IS_IN = jsre(r'^in$', 'i')
_RE_IN_PHRASE = jsre(r'\bin (the|a|an|my|town|london|work|bed|hospital|time|case|front|between|for a|charge|touch)\b')
_RE_IS_OUT = jsre(r'^out$', 'i')
_RE_PHRASAL_OUT = jsre(r'\b(find|found|sort|sorted|work|worked|check|figure|go|going|went|night|day|ruled|knocked|kicked|sent|carried|stretchered|helped|hang|stay|stayed|get|got|look|looking|try|tried|fill|filled|print|printed|send|sent|put|call|called|shout|shouted|team|teams|sheet|squad|squads|selection|list|lineup|line up|fixtures|kit|tickets|pay|paid)\s+out\b')
_RE_OUT_OF = jsre(r'\bout of (?:the )?(?:breath|order|shape|puff|interest)\b')
_RE_IS_NO = jsre(r'^(n|no)$', 'i')
_RE_STARTS_NO = jsre(r'^(n|no|nope|nah)\b')
_RE_IS_YES = jsre(r'^(y|ye)$', 'i')
_RE_STARTS_YES = jsre(r'^(y|ye)\b')
_RE_LATER = jsre(r'\b(?:actually|update|change of plan|scratch that|sorry,? (?:now|turns out)|turns out|now)\b')
_RE_NEG_WORDS = jsre(r"\b(can'?t|cannot|won'?t|unavailable|not available|out)\b")
_RE_PROBABLY = jsre(r'probably|prob|likely')
_RE_ONLY_JUST = jsre(r'\b(only|just)\b')
_RE_BUT = jsre(r'\bbut\b')
_RE_BENCH = jsre(r'\b(bench|impact sub|off the bench|on the bench|half a game|half the game|40 mins?|forty minutes|20 mins?|not (?:the )?full (?:game|80)|not 80|last (?:20|half))\b')
_RE_FOR_TEAM = jsre(r'\bfor (?:the )?(1sts?|2nds?|3rds?|1s|2s|3s|firsts|seconds|thirds)\b')
_RE_NEG_TEAM = jsre(r"\b(?:not|can'?t do|cannot do|no|not for)\s+(?:the\s+)?(1sts?|firsts|2nds?|seconds|3rds?|thirds)\b")
_RE_LATE_TIME = jsre(r'\b(?:late|arrive|arriving|arrival|get there|be there|there|turn up|from|after|by|until|till|til)\b[^0-9]{0,12}(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm)?)')
_RE_LATE_WORD = jsre(r'\blate\b|\barriv|\bget there (?:for|at|by)|\bbe there (?:for|at|by)\b|\bafter \d|\bfrom \d')
_RE_LIFT = jsre(r'\b(lift|ride|car ?share|no car|need a seat|pick me up)\b')
_RE_EARLY = jsre(r'\b(leave early|leaving early|have to leave|must leave|need to leave|gone by|away by)\b')
_RE_OFFER = jsre(r"""\b(?:can|happy to|could|will|i'?ll)\s+(?:also\s+)?(?:play|cover|do|fill in at|slot in at|go)\s+(?:at\s+)?([a-z0-9 \-\/]+?)(?:\s+if\b|[.,!]|$)""")
_RE_OFFER_FILLER = jsre(r'\b(too|as well|aswell|also|again|anywhere|if needed|at a push|this week|on saturday|sat)\b')
_RE_INJURY_WORD = jsre(r'\b(injur|crock|knock|hamstring|hammy|ankle|knee|shoulder|concuss|calf|groin|wrist|ribs?|thumb|finger|achilles|quad|sprain|strain|torn|broken|fracture)\w*')
_RE_LEAD_STATUS = jsre(r'^(in|out|yes|yep|yeah|no|nope|maybe|available|unavailable)\b\s*[.!,;:\-]')
_RE_WONT_GET_THERE = jsre(r"\b(?:won'?t|wont|will not|can'?t|cant|cannot)\s+(?:be|get)\s+(?:there|down|in)\s+(?=(?:til|till|until|before)\b)")
_RE_NOT_80 = jsre(r"\b(?:can'?t|cant|cannot|won'?t) do (?:the )?(?:full )?80\b|\bnot (?:fit|right|up) (?:for|to) (?:the )?(?:full )?80\b")
_RE_NEGATED = jsre(r"\b(can'?t|cannot|won'?t|unavailable|out)\b|\bnot (?:available|avail|coming|playing|in|make|able|free|around|this)\b")
_RE_ONLY_TEAM_YES = jsre(r'\b(only|just|can do|happy to play|available for)\b')
_RE_BENCH_YES = jsre(r'\b(happy (?:to (?:sit on|be on|start on|come off)|on|off) the bench|bench is fine|fine (?:on|from) the bench|can (?:sit on|do) the bench|bench only|only (?:the )?bench)\b')
_RE_ANSWER_IN_1 = jsre(r"(^|[.!,;:\-]\s*|\b(?:i'?m|im|i am|count me|put me|yes|yeah|yep|yup|aye|me|still)\s+)in\b")
_RE_ANSWER_IN_2 = jsre(r'\bin\s*(?:[.!,;:]|$)')
_RE_ANSWER_IN_3 = jsre(r'\bin (?:for|please|mate|lads|boys|pal|again|but|though|tho)\b')
_RE_BARE_IN = jsre(r'\bin\b')


def _late_time(x):
    v = parse_time(x)
    if 0 <= v < 12 * 60 and 'am' not in x:
        v += 12 * 60
    return fmt_time(v) if v >= 0 else 'yes'


def classify_text(text, opts=None):
    """Reads the availability meaning of one message. Returns
    {status: 'in'|'out'|'maybe'|'unclear'|None, cue, conds: {...}, about: name or ''}."""
    opts = opts or {}
    raw = clean_cell(text)
    res = {'status': None, 'cue': '', 'conds': {}, 'about': ''}
    if not raw or MEDIA_RE.search(raw):
        return res
    t = js_trim(_RE_WS.sub(' ', _RE_URL.sub(' ', _RE_CURLY.sub("'", raw.lower()))))
    # Someone answering for someone else: "Dave's out", "Tom is in", "put Sam down as a maybe".
    px = _RE_PROXY.search(t)
    if px and not PROXY_STOP.search(px.group(1).split(' ')[0]) and opts.get('proxy') is not False:
        rest = px.group(2) or ''
        # t.indexOf(name): the first place the name appears (all ASCII up to there, so code units match).
        name_end = t.find(px.group(1)) + len(px.group(1))
        neg = bool(_RE_PROXY_NEG.search(u16slice(t, name_end, name_end + 9)))
        if _RE_PROXY_REST.search(rest) or neg:
            res['about'] = px.group(1)
            t = "can't " + rest if neg else rest
    # A question is chatter unless it is in the first person or starts with an answer ("In. What time?").
    lead_status = bool(_RE_LEAD_STATUS.search(t))
    is_question = '?' in t and not QUESTION_FIRST_PERSON.search(t) and not lead_status
    if is_question and not res['about']:
        return res
    tt = strip_neutral(t)
    # "Won't get there till 2ish" is a late arrival, and "can only do the 2nds" or "happy on the bench" is a yes.
    tt = _RE_WONT_GET_THERE.sub(' late ', tt)
    tt = _RE_NOT_80.sub(' bench ', tt)
    negated = bool(_RE_NEGATED.search(tt))
    if not negated and team_mention(t) and _RE_ONLY_TEAM_YES.search(t):
        tt = 'in ' + tt
    if not negated and _RE_BENCH_YES.search(tt):
        tt = 'in ' + tt
    # Negations that flip meaning.
    tt = _RE_NOT_CERTAIN.sub(' maybe ', _RE_NOT_SURE.sub(' maybe ', _RE_NOT_OUT.sub(' in ', tt)))
    tt = _RE_NEGATED_IN.sub(' out ', tt)
    # "might be late" is a yes with a late arrival, and an offer "if needed" is not a maybe.
    tt = _RE_MIGHT_BE_LATE.sub(' late ', tt)
    tt = _RE_OFFER_IF_NEEDED.sub(lambda m: m.group(1), tt)
    cue = ''
    m_in, m_out, m_weak, m_maybe = IN_RE.search(tt), OUT_STRONG_RE.search(tt), OUT_WEAK_RE.search(tt), MAYBE_RE.search(tt)
    # "in" inside "in the morning", "in town" are not replies.
    if m_in and _RE_IS_IN.search(m_in.group(0)):
        # A bare "in" is an answer at the start, after punctuation, at the end or after "I'm" or "yes";
        # "stag do in Bristol" is not.
        answer_in = bool(_RE_ANSWER_IN_1.search(js_trim(tt)) or _RE_ANSWER_IN_2.search(js_trim(tt)) or _RE_ANSWER_IN_3.search(tt))
        only_in = _RE_IN_PHRASE.sub(' ', tt)
        if not answer_in:
            only_in = _RE_BARE_IN.sub(' ', only_in)
        m_in = IN_RE.search(only_in)
    # "out" used for "find out", "sort out", "work out" or "out of".
    if m_out and _RE_IS_OUT.search(m_out.group(0)):
        m_out = OUT_STRONG_RE.search(_RE_OUT_OF.sub(' ', _RE_PHRASAL_OUT.sub(' ', tt)))
    if m_out and _RE_IS_NO.search(m_out.group(0)) and not _RE_STARTS_NO.search(js_trim(tt)):
        m_out = None
    if m_in and _RE_IS_YES.search(m_in.group(0)) and not _RE_STARTS_YES.search(js_trim(tt)):
        m_in = None
    has_in, has_out, has_weak, has_maybe = bool(m_in), bool(m_out), bool(m_weak), bool(m_maybe)
    # Second thoughts: the clause after "actually", "now", "update", "change of plan" wins.
    later = [x for x in _RE_LATER.split(tt) if _RE_REAL_CLAUSE_1.search(x) or _RE_REAL_CLAUSE_2.search(x)]
    if len(later) > 1 and (has_in or has_out):
        tail = later[-1]
        t_in = bool(IN_RE.search(tail))
        t_out = bool(OUT_STRONG_RE.search(tail) or OUT_WEAK_RE.search(tail))
        if t_in != t_out:
            res['status'] = 'in' if t_in else 'out'
            res['cue'] = 'changed mind: "' + u16slice(js_trim(tail), 0, 40) + '"'
    teams = team_mention(t)
    if not res['status']:
        if has_maybe and not (has_out and _RE_NEG_WORDS.search(tt) and not _RE_PROBABLY.search(m_maybe.group(0))):
            res['status'], cue = 'maybe', m_maybe.group(0)
        elif has_in and has_out:
            # "in for 2nds, can't do 1sts" is a yes with a team condition.
            if len(teams) >= 2 or (len(teams) == 1 and _RE_ONLY_JUST.search(t)):
                res['status'], cue = 'in', m_in.group(0)
            elif _RE_BUT.search(tt):
                after = _RE_BUT.split(tt)[-1]
                a_in, a_out = IN_RE.search(after), OUT_STRONG_RE.search(after)
                if a_in and not a_out:
                    res['status'], cue = 'in', m_in.group(0)
                elif a_out and not a_in:
                    res['status'], cue = 'out', m_out.group(0)
                else:
                    res['status'] = 'unclear'
            else:
                res['status'] = 'unclear'
            if res['status'] == 'unclear':
                cue = m_in.group(0) + ' / ' + m_out.group(0)
        elif has_in:
            res['status'], cue = 'in', m_in.group(0)
        elif has_out:
            res['status'], cue = 'out', m_out.group(0)
        elif has_weak:
            res['status'], cue = 'out', m_weak.group(0)
        if not res['cue']:
            res['cue'] = cue
    # Conditions that ride along with the answer.
    conds = res['conds']
    if res['status'] in ('in', 'maybe'):
        if _RE_BENCH.search(tt):
            conds['bench'] = True
        if teams:
            only_team = bool(_RE_ONLY_JUST.search(t)) or bool(_RE_FOR_TEAM.search(t))
            neg_team = _RE_NEG_TEAM.search(t)
            if neg_team:
                neg = team_mention(neg_team.group(1))[0]
                others = [x for x in teams if x != neg]
                if others:
                    conds['team'] = others[0]
                else:
                    conds['notTeam'] = neg
            elif len(teams) == 1:
                conds['team'] = teams[0]
                if not only_team:
                    conds['teamSoft'] = True
        # The JavaScript counts {0,12} in UTF-16 code units, so match on those.
        lm = _RE_LATE_TIME.search(to_units(tt))
        if _RE_LATE_WORD.search(tt):
            conds['late'] = _late_time(_RE_WS.sub('', lm.group(1))) if lm else 'yes'
        if _RE_LIFT.search(t):
            conds['lift'] = True
        if _RE_EARLY.search(t):
            conds['early'] = True
        po = _RE_OFFER.search(t)
        if po and js_truthy(opts.get('format')):
            pp = parse_positions(_RE_OFFER_FILLER.sub(' ', po.group(1)), get_format(opts['format']))
            if pp['positions'] and not pp['unread']:
                conds['offers'] = [p['n'] for p in pp['positions']]
    if res['status'] in ('out', 'maybe') and _RE_INJURY_WORD.search(t):
        conds['injured'] = True
    return res


# ---------------------------------------------------------------------------
# WhatsApp chat exports (iPhone and Android, 12 or 24 hour, day or month first)
# ---------------------------------------------------------------------------
WA_IOS = jsre(r'^\[(\d{1,4}[\/.\-]\d{1,2}[\/.\-]\d{2,4}),?\s+(\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)\s*([ap]\.?\s?m\.?)?\]\s*(.*)$', 'i')
WA_ANDROID = jsre('^(\\d{1,4}[\\/.\\-]\\d{1,2}[\\/.\\-]\\d{2,4}),?\\s+(\\d{1,2}[:.]\\d{2}(?:[:.]\\d{2})?)\\s*([ap]\\.?\\s?m\\.?)?\\s*[-\u2013]\\s(.*)$', 'i')
_RE_WA_SYSTEM = jsre(r'^(messages and calls are end-to-end encrypted|this chat is with a business|disappearing messages)', 'i')
_RE_WA_MARKED = jsre(r':\s\u200e')
_RE_WA_NOTICE = jsre(r'\b(joined using|created (?:group|this group)|changed (?:the subject|this group|the group)|added|removed|left|you were added|is now an admin)\b', 'i')
_RE_WA_MEDIA_WORD = jsre(r'omitted|attached', 'i')
_RE_DATE_PARTS = jsre(r'[\/.\-]')
_RE_AMPM_JUNK = jsre(r'[\s.]')
_RE_TRAILING_NL = jsre(r'\n+$')
_RE_EDITED = jsre(r'\s*<this message was edited>\s*$', 'i')
_RE_POLL = jsre(r'^POLL:', 'i')


def looks_like_whatsapp(text):
    lines = [clean_cell(l) for l in _RE_LINES.split(js_string(text))[:40]]
    hits = len([l for l in lines if WA_IOS.search(l) or WA_ANDROID.search(l)])
    return hits >= 2 or (hits >= 1 and len([l for l in lines if l]) <= 3)


def parse_whatsapp(text):
    text = _s(text)
    if text.startswith('\ufeff'):
        text = text[1:]
    msgs, dates, polls, system = [], [], 0, 0
    for line0 in _RE_LINES.split(text):
        # iPhone exports mark system notices and attachments with an invisible left-to-right mark.
        marked = bool(_RE_WA_MARKED.search(line0))
        line = clean_cell(line0.replace('\u202f', ' '))
        if not line:
            if msgs:
                msgs[-1]['text'] += '\n'
            continue
        m = WA_IOS.search(line) or WA_ANDROID.search(line)
        if not m:
            if msgs:
                msgs[-1]['text'] += '\n' + line
            continue
        body = m.group(4)
        colon = body.find(': ')
        if colon < 0:
            system += 1
            continue
        sender, msg = js_trim(body[:colon]), body[colon + 2:]
        if _RE_WA_SYSTEM.search(msg) or (marked and _RE_WA_NOTICE.search(msg) and not _RE_WA_MEDIA_WORD.search(msg)):
            system += 1
            continue
        dates.append(m.group(1))
        msgs.append({'dateText': m.group(1), 'timeText': m.group(2), 'ampm': m.group(3) or '', 'sender': sender, 'text': msg})
    # Day-first or month-first?
    order, ambiguous = 'dmy', True
    for dt in dates:
        p = _RE_DATE_PARTS.split(dt)
        if len(p[0]) == 4:
            order, ambiguous = 'ymd', False
            break
        if js_number(p[0]) > 12:
            order, ambiguous = 'dmy', False
            break
        if js_number(p[1]) > 12:
            order, ambiguous = 'mdy', False
            break
    out = []
    for idx, mm in enumerate(msgs):
        d = parse_date(mm['dateText'], 'mdy' if order == 'mdy' else 'dmy')
        tm = parse_time(mm['timeText'] + (_RE_AMPM_JUNK.sub('', mm['ampm']) if mm['ampm'] else ''))
        body = _RE_EDITED.sub('', _RE_TRAILING_NL.sub('', mm['text'], count=1), count=1)
        if _RE_POLL.search(body):
            polls += 1
        out.append({'when': d + 'T' + (fmt_time(tm) if tm >= 0 else '00:00') if d else '', 'sender': mm['sender'], 'text': body, 'idx': idx})
    return {'messages': out, 'dateOrder': order, 'dateOrderGuessed': ambiguous and len(dates) > 0, 'polls': polls, 'system': system}


_RE_CALL_ASK = jsre(r'\?|please|pls|plz|asap|by (?:thu|thurs|wed|tomorrow|tonight|\d)')


def find_calls(messages):
    """Finds messages that look like an availability call, newest last."""
    out = []
    for m in messages:
        t = m['text'].lower()
        if CALL_RE.search(t) and (_RE_CALL_ASK.search(t) or _RE_POLL.search(m['text']) or 'availability' in t) and u16len(m['text']) > 12:
            out.append(m)
    return out


# ---------------------------------------------------------------------------
# Replies from forms, team apps and pasted lists
# ---------------------------------------------------------------------------
REPLY_COLUMNS = {
    'when': ['timestamp', 'time stamp', 'submitted', 'submitted at', 'submission time', 'completion time', 'start time', 'date submitted', 'responded', 'responded at', 'responded on', 'response date', 'response time', 'replied', 'replied at', 'date', 'time', 'updated', 'last updated'],
    'name': ['name', 'full name', 'your name', 'player', 'player name', 'member', 'member name', 'who', 'first and last name', 'name and surname', 'participant', 'attendee'],
    'first': ['first name', 'firstname', 'forename'],
    'last': ['last name', 'surname', 'lastname'],
    'status': ['response', 'status', 'attendance', 'rsvp', 'reply', 'answer', 'available', 'availability', 'are you available', 'can you play', 'playing', 'going', 'attending'],
    'note': ['comment', 'comments', 'note', 'notes', 'message', 'anything else', 'anything we should know', 'anything to add', 'additional comments',
             'additional information', 'any other comments', 'other', 'reason', 'details', 'anything', 'info', 'injuries'],
}
APP_STATUS = [
    [jsre(r"^(accepted|attending|going|yes|available|confirmed|in|playing|y|attending match|will attend)$"), 'in'],
    [jsre(r"^(declined|not attending|not going|no|unavailable|not available|out|n|can'?t attend|will not attend)$"), 'out'],
    [jsre(r'^(maybe|tentative|tentatively accepted|unsure|possibly|50 50|if needed|reserve)$'), 'maybe'],
    [jsre(r'^(unanswered|no response|not responded|pending|awaiting response|invited|no reply|not replied|)$'), None],
]


def app_status(cell, fmt=None):
    t = norm(cell)
    for rx, status in APP_STATUS:
        if rx.search(t):
            return {'status': status, 'cue': cell, 'conds': {}, 'about': '', 'known': True}
    c = classify_text(cell, {'proxy': False, 'format': fmt})
    c['known'] = c['status'] is not None
    return c


_RE_FIXTURE_HEADER = jsre(r'\b(sat|saturday|sun|sunday|wed|wednesday|match|fixture|game|v|vs|versus|available for|availability for|can you play)\b')
_RE_NOT_FIXTURE_HEADER = jsre(r'\b(timestamp|name|email|comment|note|position)\b')


def fixture_columns(headers):
    """Header cells that name a fixture, for forms with one column per match."""
    out = []
    for i, h in enumerate(headers):
        t = norm(h)
        if _RE_FIXTURE_HEADER.search(t) and not _RE_NOT_FIXTURE_HEADER.search(t):
            out.append({'col': i, 'header': h})
    return out


_RE_NOTE_NEG = jsre(r"can'?t|cannot|won'?t|not")
_RE_UNANSWERED = jsre(r'^(unanswered|no response|pending|not responded|awaiting response|invited|no reply|not replied)$', 'i')


def read_reply_table(text, opts=None):
    opts = opts or {}
    rows = parse_csv(text)
    cols = find_columns(rows, REPLY_COLUMNS)
    problems, replies = [], []
    if not cols or (cols['map'].get('name') is None and cols['map'].get('first') is None):
        return {'replies': [], 'problems': [{'row': 1, 'text': 'Could not find a name column in this file.'}], 'kind': 'table', 'fixtureColumns': []}
    mp = cols['map']
    fx = [f for f in fixture_columns(cols['headers']) if f['col'] != mp.get('name') and f['col'] != mp.get('note') and f['col'] != mp.get('when')]
    status_col = mp.get('status')
    chosen = None
    if len(fx) > 1 or (len(fx) == 1 and status_col is None):
        pick = None
        if opts.get('fixtureColumn') is not None:
            pick = next((f for f in fx if f['col'] == opts['fixtureColumn'] and not isinstance(opts['fixtureColumn'], bool)), None)
        if not pick and js_truthy(opts.get('fixtureHint')):
            words = [w for w in norm(opts['fixtureHint']).split(' ') if len(w) > 2]
            pick = next((f for f in fx if any(w in norm(f['header']) for w in words)), None)
        chosen = pick or fx[-1]
        status_col = chosen['col']
    if status_col is None:
        return {'replies': [], 'problems': [{'row': 1, 'text': 'Could not find a column with the answers (for example "Response", "Available?" or a column named after the match).'}], 'kind': 'table', 'fixtureColumns': fx}
    date_order = stamp_order([_at(r0, mp['when']) for r0 in rows[cols['headerRow'] + 1:]]) if mp.get('when') is not None else 'dmy'
    fmt = opts.get('format')
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        name = unguard(_at(row, mp['name'])) if mp.get('name') is not None else ''
        if not name and mp.get('first') is not None:
            name = js_trim((_at(row, mp['first']) or '') + ' ' + ((_at(row, mp['last']) or '') if mp.get('last') is not None else ''))
        if not name:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ' has no name, so it was skipped.'})
            continue
        cell = _at(row, status_col) or ''
        note = (_at(row, mp['note']) or '') if mp.get('note') is not None else ''
        c = app_status(cell, fmt)
        if not cell and note:
            c = classify_text(note, {'proxy': False, 'format': fmt})
        # The note is read with the answer in front ("in, bench only please") so its conditions attach to it.
        lead = c['status'] + ', ' if cell and c['status'] in ('in', 'maybe') else ''
        extra = classify_text(lead + note, {'proxy': False, 'format': fmt}) if note else None
        if extra and c['status'] and c['status'] != 'out' and extra.get('conds') is not None:
            for k in extra['conds']:
                if c['conds'].get(k) is None:
                    c['conds'][k] = extra['conds'][k]
        note_alone = classify_text(note, {'proxy': False, 'format': fmt}) if note and cell else None
        if c['status'] == 'in' and note_alone and note_alone['status'] == 'out' and _RE_NOTE_NEG.search(note.lower()):
            c = {'status': 'unclear', 'cue': cell + ' / ' + note, 'conds': c['conds']}
        if cell and not c['status'] and not _RE_UNANSWERED.search(norm(cell)):
            problems.append({'row': r + 1, 'text': 'Could not tell what "' + cell + '" means for ' + name + '.'})
            c['status'] = 'unclear'
        when = parse_stamp(row[mp['when']], date_order) if mp.get('when') is not None and _at(row, mp['when']) else ''
        replies.append({'sender': name, 'when': when, 'text': ' / '.join(x for x in [cell, note] if x), 'status': c['status'],
                        'cue': c.get('cue') or cell, 'conds': c.get('conds') or {}, 'about': '', 'row': r + 1,
                        'noReply': not c['status'] and not note})
    return {'replies': replies, 'problems': problems, 'kind': 'table', 'fixtureColumns': fx,
            'fixtureColumn': chosen['col'] if chosen else None, 'fixtureHeader': chosen['header'] if chosen else ''}


_RE_LIST_HEAD = jsre(r"""^\s*(?:[*_#>\-\s]*)(no reply|not replied|not heard from|unanswered|awaiting|not available|unavailable|can'?t make it|available|playing|confirmed|injured|injuries|in|yes|out|no|maybes?|possibles?|tbc|unsure|50\/50)\b\s*[:\-]?\s*(?:\(\d+\))?\s*[*_]*\s*[:\-]?\s*(.*)$""", 'i')
_RE_LIST_BULLET = jsre('^[\\s*\\-\u2022\\d.)]+(?=\\D)')
_RE_COMMA_AND = jsre(r',|\band\b')
_RE_SPACED_DASH = jsre(r'\s-\s')
_RE_HEAD_IN = jsre(r'^(in|available|playing|yes|confirmed)$')
_RE_HEAD_MAYBE = jsre(r'^(maybes?|possibles?|tbc|unsure|50\/50)$')
_RE_HEAD_NONE = jsre(r'^(no reply|not replied|not heard from|unanswered|awaiting)$')
_RE_LIST_SPLIT = jsre(r'\s*(?:,|;|\band\b|&|\+)\s*')
_RE_LAZY_PARENS = jsre(r'\(.*?\)')
_RE_NOT_NAME_CHAR = re.compile("[^A-Za-z\u00C0-\u024F' \\-]")
_RE_DASH_TAIL = jsre(r'\s+-\s+.*$')
_RE_NAME_FIRST_SPLIT = jsre('\\s+[-:\u2013]\\s+|:\\s*|\\s+(?=[\u2600-\u27BF\\U0001F000-\\U0010FFFF])')


def _not_name_to_spaces(s):
    """s.replace(/[^A-Za-z\\u00C0-\\u024F' \\-]/g, ' '): JavaScript replaces each UTF-16 unit."""
    return _RE_NOT_NAME_CHAR.sub(lambda m: '  ' if ord(m.group()) > 0xFFFF else ' ', s)


def read_pasted_list(text, opts=None):
    """"In: Tom, Sam" / "OUT" headings / "Jack - out (ankle)" / "Tom \u2705"."""
    opts = opts or {}
    replies, problems, current = [], [], None
    for i, line in enumerate(_RE_LINES.split(_s(text))):
        l = js_trim(_RE_LIST_BULLET.sub('', clean_cell(line), count=1))
        if not l:
            continue
        h = _RE_LIST_HEAD.search(l)
        if h and (h.group(2) == '' or _RE_COMMA_AND.search(h.group(2)) or ':' in l or _RE_SPACED_DASH.search(u16slice(l, 0, 20))):
            w = h.group(1).lower()
            current = ('in' if _RE_HEAD_IN.search(w) else 'maybe' if _RE_HEAD_MAYBE.search(w)
                       else 'none' if _RE_HEAD_NONE.search(w) else 'out')
            injured_head = w.startswith('injur')
            if h.group(2):
                for n in _RE_LIST_SPLIT.split(h.group(2)):
                    n = js_trim(_RE_LAZY_PARENS.sub('', n))
                    if n:
                        replies.append({'sender': n, 'when': '', 'text': l, 'status': None if current == 'none' else current, 'cue': h.group(1),
                                        'conds': {'injured': True} if injured_head else {}, 'about': '', 'row': i + 1, 'noReply': current == 'none'})
            continue
        c = classify_text(l, {'proxy': False, 'format': opts.get('format')})
        name = _RE_LAZY_PARENS.sub(' ', l)
        for rx in (IN_RE, OUT_STRONG_RE, OUT_WEAK_RE, MAYBE_RE):
            name = rx.sub(' ', name, count=1)
        name = js_trim(_RE_WS.sub(' ', _RE_DASH_TAIL.sub('', _not_name_to_spaces(name), count=1)))
        name_first = js_trim(_not_name_to_spaces(_RE_NAME_FIRST_SPLIT.split(l)[0]))
        if name_first and len(name_first.split(' ')) <= 3:
            name = name_first
        if not c['status'] and current and current != 'none':
            c['status'], c['cue'] = current, 'listed under ' + current
        if not name:
            problems.append({'row': i + 1, 'text': 'Could not find a name in line ' + str(i + 1) + ': "' + l + '".'})
            continue
        if not c['status'] and current != 'none':
            problems.append({'row': i + 1, 'text': 'Could not tell whether ' + name + ' is in or out (line ' + str(i + 1) + ').'})
            c['status'] = 'unclear'
        replies.append({'sender': name, 'when': '', 'text': l, 'status': c['status'], 'cue': c['cue'], 'conds': c['conds'],
                        'about': '', 'row': i + 1, 'noReply': current == 'none' and not c['status']})
    return {'replies': replies, 'problems': problems, 'kind': 'list'}


_RE_TABLE_FILE = jsre(r'\.(csv|tsv)$')


def detect_reply_kind(text, filename=None):
    """One entry point for any text the user drops in."""
    f = (filename or '').lower()
    if looks_like_whatsapp(text):
        return 'whatsapp'
    if _RE_TABLE_FILE.search(f):
        return 'table'
    rows = parse_csv(text)
    if len(rows) > 1 and len(rows[0]) >= 2 and find_columns(rows, REPLY_COLUMNS):
        return 'table'
    return 'list'


def read_replies(text, opts=None):
    opts = opts or {}
    kind = opts.get('kind') or detect_reply_kind(text, opts.get('filename'))
    if kind == 'whatsapp':
        wa = parse_whatsapp(text)
        calls = find_calls(wa['messages'])
        since = opts['since'] if opts.get('since') is not None else (calls[-1]['when'] if calls else '')
        call = next((c for c in calls if c['when'] == since), None)
        replies, problems = [], []
        if not wa['messages']:
            problems.append({'row': 0, 'text': 'No messages found. Export the chat from WhatsApp (Export chat, Without media) and drop the .txt file here.'})
        if wa['dateOrderGuessed']:
            problems.append({'row': 0, 'text': 'The dates in this chat could be day-first or month-first; read as day-first (UK). If the times look wrong, change the setting below.'})
        if wa['polls']:
            problems.append({'row': 0, 'text': 'This chat has ' + plural(wa['polls'], 'poll') + '. WhatsApp does not export who voted, so poll votes cannot be counted; replies typed into the chat are.'})
        for m in wa['messages']:
            if js_truthy(since) and m['when'] and js_lt(m['when'], since):
                continue
            if call and m['idx'] == call['idx']:
                continue
            if _RE_POLL.search(m['text']):
                continue
            c = classify_text(m['text'], {'format': opts.get('format')})
            if not c['status'] and not c['about']:
                continue
            replies.append({'sender': m['sender'], 'when': m['when'], 'text': m['text'], 'status': c['status'], 'cue': c['cue'],
                            'conds': c['conds'], 'about': c['about'], 'row': m['idx'] + 1})
        return {'replies': replies, 'problems': problems, 'kind': 'whatsapp', 'since': since,
                'calls': [{'when': c['when'], 'sender': c['sender'], 'text': u16slice(c['text'], 0, 140)} for c in calls],
                'messageCount': len(wa['messages']), 'dateOrder': wa['dateOrder']}
    if kind == 'table':
        return read_reply_table(text, opts)
    return read_pasted_list(text, opts)


# ---------------------------------------------------------------------------
# Who is available: latest reply per player across every source
# ---------------------------------------------------------------------------
def _by_when_then_seq(a, b):
    wa, wb = a['when'] or '9999', b['when'] or '9999'
    if wa != wb:
        return -1 if js_lt(wa, wb) else 1
    return a['seq'] - b['seq']


def build_availability(players, sources, opts=None):
    opts = opts or {}
    manual = _dict(opts.get('manual'))
    manual_conds = _dict(opts.get('manualConds'))
    match_fixes = _dict(opts.get('matchFixes'))
    by_player, unmatched, seq, conflicts = {}, [], 0, []
    # A cache can be passed in by the caller and kept while the squad list and name fixes stay the same.
    cache = opts['cache'] if isinstance(opts.get('cache'), dict) else {}

    def match_once(name):
        key = _pkey(name)
        if key not in cache:
            cache[key] = match_name(name, players, match_fixes)
        return cache[key]
    for si, src in enumerate(sources):
        for r in src.get('replies') or []:
            seq += 1
            who = r.get('about') or r.get('sender')
            fix_key = norm(who)
            if js_truthy(r.get('about')):
                mm = match_once(r['about'])
                if not mm['id']:
                    mm = {'id': '', 'method': mm['method'], 'candidates': mm['candidates']}
            else:
                mm = match_once(r.get('sender'))
            if mm['id'] == '__ignore':
                continue
            entry = {'source': src.get('label') or src.get('kind'), 'kind': src.get('kind'), 'sender': r.get('sender'), 'about': r.get('about'),
                     'when': r.get('when') or '', 'text': r.get('text'), 'status': r.get('status'), 'cue': r.get('cue'),
                     'conds': r.get('conds') or {}, 'method': mm['method'], 'seq': seq, 'srcIndex': si,
                     'noReply': js_truthy(r.get('noReply')), 'row': r.get('row')}
            if not mm['id']:
                unmatched.append({'name': who, 'key': fix_key, 'method': mm['method'], 'candidates': mm['candidates'], 'entry': entry})
                continue
            entry['playerId'] = mm['id']
            by_player.setdefault(mm['id'], []).append(entry)
    avail = {}
    for p in players:
        lst = _sorted(by_player.get(p['id'], []), _by_when_then_seq)
        decided, conds = None, {}
        for e in lst:
            if e['status']:
                decided = e
        if decided:
            # Conditions from earlier "in" messages still apply unless the player changed their answer.
            for e in lst:
                if e['status'] == decided['status'] or e['status'] is None:
                    for k in e['conds']:
                        conds[k] = e['conds'][k]
            for k in decided['conds']:
                conds[k] = decided['conds'][k]
            srcs = {}
            for e in lst:
                if e['status']:
                    srcs[_pkey(e['source'])] = e
            keys = js_keys(srcs)
            if len(keys) > 1:
                sts = [srcs[k]['status'] for k in keys]
                if any(s != sts[0] for s in sts):
                    conflicts.append({'playerId': p['id'], 'entries': [srcs[k] for k in keys], 'used': decided})
        status = decided['status'] if decided else 'none'
        by = 'reply' if decided else 'none'
        if p['injured'] and (not p['injuredUntil'] or (js_truthy(opts.get('date')) and js_lt(opts['date'], p['injuredUntil']))):
            if not decided or decided['status'] != 'out':
                status, by = 'out', 'injury list'
                conds['injured'] = True
        if js_truthy(manual.get(p['id'])):
            status, by = manual[p['id']], 'you'
        # Conditions set by hand (bench only, one team only, arriving late) replace what the reply said.
        mc = manual_conds.get(p['id'])
        if isinstance(mc, dict):
            for k in js_keys(mc):
                if mc[k] is None or mc[k] is False:
                    conds.pop(k, None)
                else:
                    conds[k] = mc[k]
        avail[p['id']] = {'status': status, 'by': by, 'entry': decided, 'history': lst, 'conds': conds}
    counts = {'in': 0, 'out': 0, 'maybe': 0, 'unclear': 0, 'none': 0}
    for p in players:
        st = _pkey(avail[p['id']]['status'])
        counts[st] = counts.get(st, 0) + 1
    return {'avail': js_obj(avail), 'unmatched': unmatched, 'conflicts': conflicts, 'counts': js_obj(counts)}


# ---------------------------------------------------------------------------
# Picking: scores, the Hungarian algorithm, benches and front-row law
# ---------------------------------------------------------------------------
def front_row_needed(n):
    """World Rugby Law 3.8: front-row players needed for a nominated squad of n."""
    if n <= 15:
        return 3
    if n <= 18:
        return 4
    if n <= 22:
        return 5
    return 6


def front_row_cover(n):
    """Roles the bench must be able to replace at the first time of asking."""
    if n <= 15:
        return []
    if n <= 18:
        return [[1, 2, 3]]
    if n <= 22:
        return [[1, 3], [2]]
    return [[1], [3], [2]]


RANK_FIT = [100, 90, 82, 76, 70]


def generic_fr(p, fmt):
    """A player marked front-row trained who lists no front-row position can cover any of them."""
    return p.get('frFlag') is True and not any(js_truthy((pos_by_n(fmt, q['n']) or {}).get('fr')) for q in p['positions'])


def covers_fr(p, n, fmt, offers):
    return any(q['n'] == n for q in p['positions']) or n in (offers or []) or generic_fr(p, fmt)


def fit_at(p, pos, fmt, extra=None):
    ps = pos_by_n(fmt, pos)
    if not ps:
        return None
    if ps.get('fr') and not p.get('fr'):
        return None
    best = -1
    for q in p['positions']:
        if q['n'] == pos:
            best = max(best, RANK_FIT[min(q['rank'], len(RANK_FIT) - 1)])
    if extra and pos in extra:
        best = max(best, 82)
    if ps.get('fr') and generic_fr(p, fmt):
        best = max(best, 72)
    if best >= 0:
        return best
    fams = [(pos_by_n(fmt, q['n']) or {}).get('fam', '') for q in p['positions']]
    for n in extra or []:
        x = pos_by_n(fmt, n)
        if x:
            fams.append(x['fam'])
    if not fams:
        return 5 if ps.get('specialist') else 20
    if ps['fam'] in fams:
        return 60
    if any(linked(fmt, f, ps['fam']) for f in fams):
        return 45
    if ps.get('specialist'):
        return 5
    units = [(pos_by_n(fmt, q['n']) or {}).get('unit', '') for q in p['positions']]
    if ps['unit'] in units:
        return 25
    return 8


def team_index_of_label(label, teams):
    t = norm(label)
    if not t:
        return -1
    for i, team in enumerate(teams):
        if norm(team.get('label')) == t:
            return i
    tm = team_mention(t)
    return tm[0] if tm else -1


def fairness_deficits(history, players, before_date, window_n):
    """Weekends a player was available but not picked, over the last `window_n` weekends of history."""
    dates = {}
    for h in history or []:
        if not js_truthy(before_date) or js_lt(h['date'], before_date):
            dates[_pkey(h['date'])] = True
    last = _js_slice(sorted(dates, key=_u16key), -js_number(window_n))
    out = {p['id']: {'avail': 0, 'picked': 0, 'missed': 0, 'streak': 0} for p in players}
    for d in last:
        picked, avail = {}, {}
        for h in history:
            if _pkey(h['date']) != d:
                continue
            for s in h['starters'] + h['bench']:
                if js_truthy(s.get('id')):
                    picked[s['id']] = True
            for pid in h.get('available') or []:
                avail[pid] = True
        for pid in picked:
            avail[pid] = True
        for p in players:
            o = out[p['id']]
            if avail.get(p['id']):
                o['avail'] += 1
                if picked.get(p['id']):
                    o['picked'] += 1
                    o['streak'] = 0
                else:
                    o['missed'] += 1
                    o['streak'] += 1
    return js_obj(out)


def hungarian(cost):
    """Minimum-cost assignment of rows to columns; returns each row's column (-1 for a row left without one)."""
    if not cost:
        return []
    n, m, inf = len(cost), len(cost[0]), 1e15
    orig_m = m
    if n > m:
        # More rows than columns: pad with columns nobody wants, so the search always ends.
        cost = [list(row) + [1e12] * (n - m) for row in cost]
        m = n
    u, v, p, way = [0] * (n + 1), [0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv, used = [inf] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], inf, 0
            row, ui = cost[i0 - 1], u[i0]
            for j in range(1, m + 1):
                if not used[j]:
                    cur = row[j - 1] - ui - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            jj = way[j0]
            p[j0] = p[jj]
            j0 = jj
            if not j0:
                break
    ans = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            ans[p[j] - 1] = j - 1 if j - 1 < orig_m else -1
    return ans


def default_settings():
    return {
        'format': 'union15',
        'teams': [{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 5}],
        'fairness': 40,        # 0 = strongest side, 100 = share the games
        'training': 'ignore',  # 'ignore' | 'prefer' (+15 for training this week) | 'require' (no train, no play)
        'fairWindow': 6,       # weekends of history used for fairness
        'maybes': 'short',     # 'short' | 'include' | 'never'
        'protectScrums': True,  # plan benches so every team can contest scrums (Law 3.8)
        'fieldAll': True,      # let every team start before the higher teams fill their benches
        'frPriority': 'top',   # 'top' keeps the higher teams' benches full; 'most' names the most players
        'usualTeamPull': 10,
    }


def score_parts(p, pos, ctx):
    """Score breakdown for one player at one position for one team."""
    fit = fit_at(p, pos, ctx['fmt'], ctx['offers'].get(p['id']))
    if fit is None:
        return None
    ability = js_round((max(1, min(5, p['rating'])) - 1) * 12)
    d = ctx['deficits'].get(p['id']) or {'missed': 0}
    # Games missed earn a better chance of a game in the player's own team, not a promotion.
    usual = ctx['teamOf'].get(p['id'])
    fairness = js_number(ctx['settings']['fairness'])
    fair = js_round(fairness / 100 * 12 * min(d['missed'], 4)) if usual is not None and (usual < 0 or usual <= ctx['teamIndex']) else 0
    pull = ctx['settings']['usualTeamPull'] if usual == ctx['teamIndex'] else 0
    a = ctx['avail'].get(p['id']) or {}
    maybe = -35 if a.get('status') == 'maybe' else 0
    late = (-25 if ctx['forStart'] else -10) if a.get('conds') and js_truthy(a['conds'].get('late')) else 0
    sticky = ctx.get('sticky')
    st = sticky.get(p['id']) if isinstance(sticky, dict) else None
    here = isinstance(st, dict) and st.get('team') == ctx['teamIndex'] and not isinstance(st.get('team'), bool)
    stay = STAY_BONUS if here and (st.get('slot') == 'pos:' + js_string(pos) if ctx['forStart'] else st.get('slot') == 'bench') else 0
    # Moving a replacement up, or a player up from a lower team, costs what staying put would have earned.
    st_team = st.get('team') if isinstance(st, dict) else None
    lower = isinstance(st_team, (int, float)) and not isinstance(st_team, bool) and st_team > ctx['teamIndex']
    move = -STAY_BONUS if isinstance(st, dict) and not stay and ((here and st.get('slot') == 'bench' and ctx['forStart']) or lower) else 0
    # Training this week: a small bonus ("prefer") or "no train, no play" ("require").
    train = 0
    tr = ctx['training']['byId'].get(p['id']) if js_truthy(ctx.get('training')) else None
    if js_truthy(tr) and js_number(tr.get('weekSessions')) > 0:
        if ctx['settings'].get('training') == 'prefer':
            train = 15 if js_number(tr.get('week')) > 0 else -10
        elif ctx['settings'].get('training') == 'require':
            train = 0 if js_number(tr.get('week')) > 0 else -60
    total = fit + ability + fair + pull + maybe + late + stay + move + train
    parts = {'fit': fit, 'ability': ability, 'fair': fair, 'pull': pull, 'maybe': maybe, 'late': late, 'total': total}
    if stay:
        parts['stay'] = stay
    if move:
        parts['move'] = move
    if train:
        parts['train'] = train
    return parts


def unit_of(fmt, n):
    p = pos_by_n(fmt, n)
    return p['unit'] if p else ''


def bench_value(p, unit, ctx):
    best, best_pos, versatile = None, 0, 0
    for ps in ctx['fmt']['positions']:
        if unit and ps['unit'] != unit:
            continue
        sp = score_parts(p, ps['n'], ctx)
        if not sp:
            continue
        if best is None or sp['total'] > best['total']:
            best, best_pos = sp, ps['n']
    if not best:
        return None
    seen_fam = {}
    for ps in ctx['fmt']['positions']:
        if unit and ps['unit'] != unit:
            continue
        f = fit_at(p, ps['n'], ctx['fmt'], ctx['offers'].get(p['id']))
        key = ps['fam'] + str(ps['n'])
        if f is not None and f >= 82 and ps['n'] != best_pos and not seen_fam.get(key):
            versatile += 1
            seen_fam[key] = True
    bonus = min(15, versatile * 5)
    return {'total': best['total'] + bonus, 'pos': best_pos, 'parts': best, 'versatility': bonus}


def _round_or_0(v):
    r = js_round(js_number(v))
    return 0 if r != r or r == 0 else r


def plan_benches(fmt, settings, fr_avail):
    """How many replacements each team can name with the front-row players available.
    'top' keeps the higher teams' benches full first; 'most' names the most players in all."""
    teams = settings['teams']
    n_t = len(teams)
    asked = [max(0, min(fmt['maxBench'], fmt['defaultBench'] if t.get('bench') is None else _round_or_0(t['bench']))) for t in teams]
    res = {'bench': asked[:], 'decisions': [], 'alternative': None, 'frAvail': fr_avail}
    if not fmt['frontRowLaw'] or not js_truthy(settings.get('protectScrums')):
        return res

    def need(b):
        return front_row_needed(fmt['starters'] + b)
    if sum(need(b) for b in asked) <= fr_avail:
        return res
    combos, cur = [], []

    def rec(i):
        if i == n_t:
            if sum(need(b) for b in cur) <= fr_avail:
                combos.append(cur[:])
            return
        for b in range(asked[i], -1, -1):
            cur.append(b)
            rec(i + 1)
            cur.pop()
    rec(0)

    def lex_better(a, b):
        for x, y in zip(a, b):
            if x != y:
                return x > y
        return False
    best_top = best_most = None
    for c in combos:
        if best_top is None or lex_better(c, best_top):
            best_top = c
        if best_most is None or sum(c) > sum(best_most) or (sum(c) == sum(best_most) and lex_better(c, best_most)):
            best_most = c
    law_text = 'Law 3.8 needs 6 front-row players in a squad of 23, 5 in 19 to 22, 4 in 16 to 18 and 3 in 15 or fewer.'
    if not combos:
        # Not even a front row of three for every team: the higher teams take what there is,
        # each naming a bench it can make legal, and the rest get a red card.
        left, cut_text = fr_avail, []
        res['frCap'] = []
        for i in range(n_t):
            cap = left - 3 * (n_t - i - 1)
            if cap < 3:
                cap = left
            b = asked[i]
            if cap >= 3:
                while b > 0 and need(b) > cap:
                    b -= 1
            res['bench'][i] = b
            res['frCap'].append(cap)
            if b < asked[i]:
                cut_text.append('named ' + str(fmt['starters'] + b) + ' rather than ' + str(fmt['starters'] + asked[i]) + ' for the ' + js_string(teams[i]['label']))
            left -= min(left, need(b))
        short = ['the ' + js_string(t['label']) for k, t in enumerate(teams) if res['frCap'][k] < 3]
        res['decisions'].append({'kind': 'fr-short', 'text': ('Only ' + plural(fr_avail, 'front-row player is', 'front-row players are') if fr_avail else 'No front-row players are') + ' available, which is not enough for every team to put out a trained front row of three, so the higher teams take them first'
                                 + (' (' + list_text(cut_text) + ')' if cut_text else '') + '. '
                                 + ('Scrums for ' + list_text(short) + ' would be uncontested unless more front-row players reply.' if short else '')})
        return res
    most = settings.get('frPriority') == 'most'
    chosen, other = (best_most, best_top) if most else (best_top, best_most)
    res['bench'] = chosen[:]
    st = fmt['starters']
    cut = ['named ' + str(st + chosen[k]) + ' rather than ' + str(st + asked[k]) + ' for the ' + js_string(teams[k]['label'])
           for k in range(n_t) if chosen[k] < asked[k]]
    txt = 'Only ' + plural(fr_avail, 'front-row player is', 'front-row players are') + ' available, so ' + list_text(cut) + '. ' + law_text
    if other is not None and other != chosen:
        res['alternative'] = other[:]
        txt += (' The other legal option is ' + list_text([str(st + b) + ' for the ' + js_string(teams[i]['label']) for i, b in enumerate(other)]) +
                ' (' + str(sum(other) + st * n_t) + ' named in all, against ' + str(sum(chosen) + st * n_t) + ').')
    res['decisions'].append({'kind': 'bench-cut', 'text': txt, 'alternative': res['alternative']})
    return res


def _by_v_then_row(a, b):
    return (b['v'] - a['v']) or (a['p']['row'] - b['p']['row'])


def _by_bv_then_row(a, b):
    return (b['bv']['total'] - a['bv']['total']) or (a['p']['row'] - b['p']['row'])


def pick_teams(players, availability, settings=None, history=None, opts=None):
    """Picks every team in order. Returns {format, teams: [...], spare: [...], decisions: [...], deficits}."""
    opts = opts or {}
    if settings is None:
        settings = default_settings()
    fmt = get_format(settings.get('format'))
    locks = {k: v for k, v in _dict(opts.get('locks')).items() if isinstance(v, dict)}
    date = opts.get('date') or ''
    avail = availability['avail']
    deficits = fairness_deficits(history or [], players, date, settings.get('fairWindow') or 6)
    team_of, offers = {}, {}
    for p in players:
        team_of[p['id']] = team_index_of_label(p['team'], settings['teams'])
        a = avail.get(p['id'])
        if a and a.get('conds') and js_truthy(a['conds'].get('offers')):
            offers[p['id']] = a['conds']['offers']
    taken, decisions, results = {}, [], []
    n_teams = len(settings['teams'])
    maybes = settings.get('maybes')

    def all_eligible(p):
        a = avail.get(p['id']) or {'status': 'none'}
        lk = locks.get(p['id'])
        if lk and lk.get('slot') == 'out':
            return False
        if a['status'] == 'in':
            return True
        if a['status'] == 'maybe':
            return maybes != 'never'
        return False
    # Front-row players across the club this week, and how many each team may name.
    sent_all = opts.get('sticky') if isinstance(opts.get('sticky'), dict) else {}
    fr_pool = [p for p in players if p['fr'] and all_eligible(p) and (avail[p['id']]['status'] == 'in' or maybes == 'include' or js_truthy(sent_all.get(p['id'])))]
    plan = plan_benches(fmt, settings, len(fr_pool))
    decisions = decisions + plan['decisions']
    by_id = {p['id']: p for p in players}

    for ti in range(n_teams):
        team = settings['teams'][ti]
        bench_size = plan['bench'][ti]
        ctx = {'fmt': fmt, 'settings': settings, 'deficits': deficits, 'teamOf': team_of, 'teamIndex': ti, 'avail': avail, 'offers': offers, 'forStart': True,
               'sticky': opts.get('sticky') or None, 'training': opts['training'] if js_truthy(opts.get('training')) else None}

        def eligible_here(p):
            if taken.get(p['id']):
                return False
            lk = locks.get(p['id'])
            if lk and lk.get('slot') == 'not':
                if lk.get('team') == ti:
                    return False
                lk = None
            if lk and lk.get('team') is not None and lk.get('team') != ti and lk.get('slot') != 'out':
                return False
            if lk and lk.get('team') == ti:
                return True
            if not all_eligible(p):
                return False
            c = avail[p['id']].get('conds') or {}
            if c.get('team') is not None and not c.get('teamSoft') and c['team'] != ti and c['team'] < n_teams:
                return False
            if c.get('notTeam') == ti and c.get('notTeam') is not None:
                return False
            return True
        eligible = [p for p in players if eligible_here(p)]
        # Soft team preference: someone who said "2nds" is only used by the 1sts if the 2nds are not short.
        needed = fmt['starters'] + bench_size
        in_count = len([p for p in eligible if avail[p['id']]['status'] == 'in'])
        use_maybes = maybes == 'include' or (maybes == 'short' and in_count < needed)

        def locked_here(p):
            lk = locks.get(p['id'])
            return bool(lk) and lk.get('team') == ti and lk.get('slot') != 'not'
        sticky = opts.get('sticky') if isinstance(opts.get('sticky'), dict) else {}

        def sent_here(p):
            # A maybe who was in the team as sent keeps their chance to stay in it.
            st = sticky.get(p['id'])
            return isinstance(st, dict) and st.get('team') == ti and not isinstance(st.get('team'), bool)
        eligible = [p for p in eligible if locked_here(p) or sent_here(p) or avail[p['id']]['status'] == 'in' or use_maybes]
        # Every later team should be able to start before this one fills its bench.
        if settings.get('fieldAll') is not False and ti < n_teams - 1:
            # Players who asked for the bench cannot fill a starting place, but can sit on this bench.
            pool = [p for p in players if not taken.get(p['id']) and all_eligible(p) and (avail[p['id']]['status'] == 'in' or use_maybes)]
            bench_only = len([p for p in pool if js_truthy((avail[p['id']].get('conds') or {}).get('bench'))])
            remaining = len(pool)
            later_starters = (n_teams - ti - 1) * fmt['starters']
            room = max(0, remaining - bench_only - later_starters - fmt['starters']) + bench_only
            if room < bench_size:
                decisions.append({'team': ti, 'kind': 'bench-for-starters', 'text': 'Named ' + js_string(fmt['starters'] + room) + ' rather than ' + js_string(fmt['starters'] + bench_size)
                                  + ' for the ' + js_string(team['label']) + ', so ' + list_text(['the ' + js_string(x['label']) for x in settings['teams'][ti + 1:]])
                                  + ' can start ' + js_string(fmt['starters']) + ' first: ' + plural(remaining, 'player is', 'players are') + ' available for '
                                  + js_string(n_teams - ti) + ' teams.'})
                bench_size = room
                needed = fmt['starters'] + bench_size

        def soft_elsewhere(p):
            c = avail[p['id']].get('conds') or {}
            return c.get('teamSoft') and c.get('team') is not None and c['team'] != ti and c['team'] < n_teams and not locked_here(p)
        soft_other = {p['id'] for p in eligible if soft_elsewhere(p)}
        if soft_other and len(eligible) - len(soft_other) >= needed:
            eligible = [p for p in eligible if p['id'] not in soft_other]

        # Front-row budget: what is left after reserving what the later teams need under the plan.
        fr_left = len([p for p in fr_pool if not taken.get(p['id'])])
        reserve = sum(max(3, front_row_needed(fmt['starters'] + plan['bench'][tj])) for tj in range(ti + 1, n_teams))
        if js_truthy(settings.get('protectScrums')) and fmt['frontRowLaw']:
            if plan.get('frCap') is not None:
                fr_cap = min(plan['frCap'][ti], fr_left)
            else:
                fr_cap = max(min(3, fr_left), fr_left - reserve)
        else:
            fr_cap = 99
        fr_slack = fr_cap - front_row_needed(fmt['starters'] + bench_size)

        # Starters by the Hungarian algorithm, locked starters first.
        starters = [{'n': ps['n'], 'pos': ps, 'id': '', 'parts': None, 'locked': False} for ps in fmt['positions']]
        locked_ids = {}
        eligible_ids = {p['id'] for p in eligible}
        lock_keys = js_keys(locks)
        for s in starters:
            for pid in lock_keys:
                lk = locks[pid]
                if lk.get('team') == ti and lk.get('slot') == 'pos:' + js_string(s['n']) and not locked_ids.get(pid) and pid in eligible_ids:
                    pl = by_id[pid]
                    s['id'], s['locked'] = pid, True
                    locked_ids[pid] = True
                    s['parts'] = score_parts(pl, s['n'], ctx) or {'fit': 0, 'ability': 0, 'fair': 0, 'pull': 0, 'maybe': 0, 'late': 0, 'total': 0, 'forced': True}

        def in_start_pool(p):
            if locked_ids.get(p['id']):
                return False
            lk = locks.get(p['id'])
            if lk and lk.get('team') == ti and lk.get('slot') == 'bench':
                return False
            c = avail[p['id']].get('conds')
            if c and c.get('bench') and not (lk and lk.get('team') == ti):
                return False
            return True
        start_pool = [p for p in eligible if in_start_pool(p)]
        # Respect the front-row budget among starters too: if front-row players starting
        # elsewhere (a hooker at flanker, say) would leave a later team short, keep them out.
        open_slots = [s for s in starters if not s['id']]

        def solve(keep_fr):
            cost = []
            for s in open_slots:
                row = []
                for p in start_pool:
                    if keep_fr and p['fr'] and not s['pos'].get('fr'):
                        row.append(1e9)
                        continue
                    sp = score_parts(p, s['n'], ctx)
                    row.append(-sp['total'] if sp else 1e9)
                row.extend([1e6] * len(open_slots))
                cost.append(row)
            assign = hungarian(cost)
            return [start_pool[c] if 0 <= c < len(start_pool) and cost[r][c] < 1e6 else None for r, c in enumerate(assign)]
        if open_slots:
            got = solve(False)
            moved = [p for r, p in enumerate(got) if p and p['fr'] and not open_slots[r]['pos'].get('fr')]
            if fmt['frontRowLaw'] and js_truthy(settings.get('protectScrums')) and len(moved) > max(0, fr_slack):
                moved_names = [p['name'] for p in moved]
                kept = solve(True)
                # Keep front-row players back only when that leaves no starting place empty.
                if len([x for x in kept if x]) >= len([x for x in got if x]) and (ti < n_teams - 1 or bench_size > 0):
                    got = kept
                    decisions.append({'team': ti, 'kind': 'fr-kept', 'text': 'Did not start ' + list_text(moved_names) + ' away from the front row for the ' + js_string(team['label']) + ': ' + ('they are' if len(moved_names) == 1 else 'they are all') + ' front-row trained and ' + ('needed so the later teams can contest scrums.' if ti < n_teams - 1 else 'needed as front-row cover on the bench.')})
            for r, s in enumerate(open_slots):
                if got[r]:
                    s['id'] = got[r]['id']
                    s['parts'] = score_parts(got[r], s['n'], ctx)
        for s in starters:
            if s['id']:
                taken[s['id']] = True

        # Bench.
        ctx['forStart'] = False
        bench = []
        bench_pool = [p for p in eligible if not taken.get(p['id'])]
        locked_bench = [p for p in bench_pool if locks.get(p['id']) and locks[p['id']].get('team') == ti and locks[p['id']].get('slot') == 'bench']
        for p in locked_bench[:bench_size]:
            bv = bench_value(p, '', ctx)
            bench.append({'id': p['id'], 'cover': bv['pos'] if bv else 0, 'parts': bv['parts'] if bv else None, 'versatility': bv['versatility'] if bv else 0, 'locked': True, 'why': 'locked'})
            taken[p['id']] = True
        bench_pool = [p for p in bench_pool if not taken.get(p['id'])]
        squad_size = fmt['starters'] + bench_size

        def fr_in():
            return len([s for s in starters if s['id'] and by_id[s['id']]['fr']]) + len([b for b in bench if by_id[b['id']]['fr']])

        def can_do(p, n):
            return covers_fr(p, n, fmt, offers.get(p['id']))
        if fmt['frontRowLaw'] and bench_size > 0:
            cover = front_row_cover(squad_size)
            need = max(len(cover), front_row_needed(squad_size) - fr_in())
            have = [b for b in bench if by_id[b['id']]['fr']]
            need = max(0, need - len(have))
            need = min(need, max(0, fr_cap - fr_in()), bench_size - len(bench))
            if need > 0:
                fr_c = []
                for p in bench_pool:
                    if not p['fr']:
                        continue
                    best = None
                    for n in [1, 2, 3]:
                        sp = score_parts(p, n, ctx)
                        if sp and (not best or sp['total'] > best['total']):
                            best = sp
                    fr_c.append({'p': p, 'v': best['total'] if best else 0})
                fr_c = _sorted(fr_c, _by_v_then_row)[:12]
                # Search combinations for the best set that covers the roles.
                state = {'set': None, 'val': -1e9, 'cov': -1}
                combo = []
                have_players = [by_id[b['id']] for b in have]

                def covers_roles(chosen_set):
                    every = have_players + chosen_set
                    roles = cover[:]

                    def try_assign(ri, used_idx):
                        if ri == len(roles):
                            return True
                        for x in range(len(every)):
                            if used_idx.get(x):
                                continue
                            if any(can_do(every[x], n) for n in roles[ri]):
                                used_idx[x] = True
                                if try_assign(ri + 1, used_idx):
                                    return True
                                used_idx[x] = False
                        return False
                    for k in range(len(cover), -1, -1):
                        roles = cover[:k]
                        if try_assign(0, {}):
                            return k
                    return 0

                def rec(start, k):
                    if len(combo) == k:
                        cv = covers_roles([c['p'] for c in combo])
                        val = sum(c['v'] for c in combo)
                        if cv > state['cov'] or (cv == state['cov'] and val > state['val']):
                            state.update(cov=cv, val=val, set=combo[:])
                        return
                    for x in range(start, len(fr_c)):
                        combo.append(fr_c[x])
                        rec(x + 1, k)
                        combo.pop()
                rec(0, min(need, len(fr_c)))
                # Give each chosen player the front-row role they cover, matching roles to players.
                chosen_fr = [c['p'] for c in (state['set'] or [])]
                role_of = {}

                def assign_roles(ri, used):
                    if ri == len(cover):
                        return True
                    for x in range(len(chosen_fr)):
                        if used.get(x):
                            continue
                        px = chosen_fr[x]
                        opts2 = [n for n in cover[ri] if can_do(px, n)]
                        if opts2:
                            used[x] = True
                            role_of[px['id']] = _sorted(opts2, lambda a, b, px=px: (fit_at(px, b, fmt, offers.get(px['id'])) or 0) - (fit_at(px, a, fmt, offers.get(px['id'])) or 0))[0]
                            if assign_roles(ri + 1, used):
                                return True
                            del role_of[px['id']]
                            used[x] = False
                    return False
                if not assign_roles(0, {}):
                    role_of = {}
                for p in chosen_fr:
                    bv = bench_value(p, 'F', ctx)
                    cover_pos = role_of.get(p['id']) or next((n for n in [2, 1, 3] if can_do(p, n)), None) or (bv['pos'] if bv else 1)
                    bench.append({'id': p['id'], 'cover': cover_pos, 'parts': bv['parts'] if bv else None, 'versatility': bv['versatility'] if bv else 0, 'locked': False, 'why': 'front-row cover'})
                    taken[p['id']] = True
                bench_pool = [p for p in bench_pool if not taken.get(p['id'])]
        # Scrum-half cover, then forwards and backs to the usual split.
        bf = fmt['benchForwards'].get(bench_size)
        fwd_target = bf if bf is not None else math.ceil(bench_size / 2)

        def count_unit(u):
            return len([b for b in bench if unit_of(fmt, b['cover']) == u])
        sh_n = 9 if fmt['id'] == 'union15' else (4 if fmt['id'] == 'sevens' else 0)
        if sh_n and bench_size - len(bench) > 0 and bench_size >= 3 and not any(any(q['n'] == sh_n for q in by_id[b['id']]['positions']) for b in bench):
            sh_c = [{'p': p, 'v': (score_parts(p, sh_n, ctx) or {'total': -1e9})['total']} for p in bench_pool if any(q['n'] == sh_n for q in p['positions']) or sh_n in (offers.get(p['id']) or [])]
            sh_c = _sorted(sh_c, _by_v_then_row)
            if sh_c:
                first = sh_c[0]['p']
                bvs = bench_value(first, 'B', ctx)
                bench.append({'id': first['id'], 'cover': sh_n, 'parts': score_parts(first, sh_n, ctx), 'versatility': bvs['versatility'] if bvs else 0, 'locked': False, 'why': 'scrum-half cover'})
                taken[first['id']] = True
                bench_pool = [p for p in bench_pool if not taken.get(p['id'])]
        fr_now = fr_in()
        while len(bench) < bench_size and bench_pool:
            want_unit = 'F' if count_unit('F') < fwd_target else 'B'
            # Over the front-row budget, a player can still sit on the bench only if not front-row trained.
            scored = [{'p': p, 'bv': None if (p['fr'] and fr_now >= fr_cap) else bench_value(p, want_unit, ctx)} for p in bench_pool]
            scored = _sorted([x for x in scored if x['bv']], _by_bv_then_row)
            if not scored:
                scored = [{'p': p, 'bv': None if (p['fr'] and fr_now >= fr_cap) else bench_value(p, '', ctx)} for p in bench_pool]
                scored = _sorted([x for x in scored if x['bv']], _by_bv_then_row)
                if not scored:
                    break
            pick = scored[0]
            bench.append({'id': pick['p']['id'], 'cover': pick['bv']['pos'], 'parts': pick['bv']['parts'], 'versatility': pick['bv']['versatility'], 'locked': False,
                          'why': 'forward cover' if unit_of(fmt, pick['bv']['pos']) == 'F' else 'back cover'})
            if pick['p']['fr']:
                fr_now += 1
            taken[pick['p']['id']] = True
            bench_pool = [p for p in bench_pool if p['id'] != pick['p']['id']]

        # Bench numbers: front-row cover first (hooker, loosehead, tighthead), then forwards, then backs.
        def order(b):
            if b['why'] == 'front-row cover':
                return [0, 0 if b['cover'] == 2 else 1 if b['cover'] == 1 else 2]
            return [1 if unit_of(fmt, b['cover']) == 'F' else 2, b['cover']]

        def bench_cmp(a, b):
            x, y = order(a), order(b)
            return (x[0] - y[0]) or (x[1] - y[1]) or (by_id[a['id']]['row'] - by_id[b['id']]['row'])
        bench.sort(key=functools.cmp_to_key(bench_cmp))
        for i, b in enumerate(bench):
            b['n'] = fmt['starters'] + 1 + i
        results.append({'index': ti, 'label': team['label'], 'benchSize': bench_size,
                        'benchAsked': fmt['defaultBench'] if team.get('bench') is None else js_number(team['bench']),
                        'starters': starters, 'bench': bench, 'frCap': fr_cap})
    # Everyone available but not picked.
    spare = [p['id'] for p in players
             if avail.get(p['id']) and avail[p['id']]['status'] in ('in', 'maybe') and not taken.get(p['id'])
             and not (locks.get(p['id']) and locks[p['id']].get('slot') == 'out')]
    out = {'format': fmt['id'], 'teams': results, 'spare': spare, 'decisions': decisions, 'deficits': deficits}
    explain_and_check(out, players, availability, settings, history, opts)
    return out


# ---------------------------------------------------------------------------
# Reasons for each pick and the referee's cards (checks)
# ---------------------------------------------------------------------------
def _reason_parts(parts):
    if not parts:
        return ''
    if parts.get('forced'):
        return 'placed by you'
    fit = parts['fit']
    bits = ['first-choice position' if fit >= 100 else 'listed position' if fit >= 82 else 'front-row trained' if fit == 72
            else 'next to a listed position' if fit >= 60 else 'related position' if fit >= 45 else 'out of position']
    if parts['fair'] > 0:
        bits.append('+' + js_string(parts['fair']) + ' for games missed')
    if parts['pull'] > 0:
        bits.append('usual team')
    if parts['maybe']:
        bits.append('a maybe')
    if parts['late']:
        bits.append('arriving late')
    if parts.get('stay'):
        bits.append('kept from the team sent')
    if parts.get('move'):
        bits.append('moved since the team was sent')
    if js_number(parts.get('train')) > 0:
        bits.append('trained this week')
    if js_number(parts.get('train')) < 0:
        bits.append('did not train this week')
    return ', '.join(bits)


def explain_and_check(sel, players, availability, settings, history=None, opts=None):
    opts = opts or {}
    fmt = get_format(sel['format'])
    by_id = {p['id']: p for p in players}
    avail = availability['avail']
    placed = {}
    for t in sel['teams']:
        for s in t['starters']:
            if s['id']:
                placed[s['id']] = {'team': t['index'], 'n': s['n'], 'start': True}
        for b in t['bench']:
            placed[b['id']] = {'team': t['index'], 'n': b['n'], 'start': False}

    def ctx_for(ti, start):
        team_of = {p['id']: team_index_of_label(p['team'], settings['teams']) for p in players}
        offers = {}
        for p in players:
            a = avail.get(p['id'])
            if a and a.get('conds') and js_truthy(a['conds'].get('offers')):
                offers[p['id']] = a['conds']['offers']
        return {'fmt': fmt, 'settings': settings, 'deficits': sel['deficits'], 'teamOf': team_of, 'teamIndex': ti, 'avail': avail, 'offers': offers, 'forStart': start,
                'sticky': opts.get('sticky') or None, 'training': opts['training'] if js_truthy(opts.get('training')) else None}
    for t in sel['teams']:
        ctx = ctx_for(t['index'], True)
        # Who else could have played each starting position?
        for s in t['starters']:
            if not s['id']:
                s['reason'] = 'Nobody available to play here.'
                continue
            rivals = []
            for q in players:
                if q['id'] == s['id']:
                    continue
                pl, a = placed.get(q['id']), avail.get(q['id'])
                if not a or a['status'] not in ('in', 'maybe'):
                    continue
                if pl and pl['team'] < t['index']:
                    continue
                if pl and pl['team'] == t['index'] and pl['start']:
                    continue
                # Front-row players kept on a bench for cover could not have played elsewhere.
                if pl and not pl['start'] and js_truthy(q.get('fr')) and not js_truthy(s['pos'].get('fr')) and fmt['frontRowLaw']:
                    continue
                # Players who asked for the bench or another team were never in the running.
                qc = a.get('conds') or {}
                if js_truthy(qc.get('bench')):
                    continue
                if qc.get('team') is not None and not js_truthy(qc.get('teamSoft')) and qc.get('team') != t['index']:
                    continue
                if qc.get('notTeam') == t['index'] and qc.get('notTeam') is not None:
                    continue
                sp = score_parts(q, s['n'], ctx)
                if sp and sp['fit'] >= 60:
                    rivals.append({'q': q, 'sp': sp})
            rivals = _sorted(rivals, lambda a, b: b['sp']['total'] - a['sp']['total'])
            s['nextBest'] = {'id': rivals[0]['q']['id'], 'total': rivals[0]['sp']['total']} if rivals else None
            mine = s['parts']['total'] if s['parts'] else 0
            nb = s['nextBest']
            s['reason'] = _reason_parts(s['parts']) + (('; next best ' + by_id[nb['id']]['name'] + ' (' + ('level on ' + js_string(mine) if nb['total'] == mine else js_string(nb['total']) + ' to ' + js_string(mine)) + ')') if nb else '')
        for b in t['bench']:
            ps = pos_by_n(fmt, b['cover'])
            if b['why'] == 'locked':
                why = 'Put on the bench by you'
            elif b['why'] == 'front-row cover':
                why = 'Front-row cover (' + (ps['name'].lower() if ps else '') + ')'
            elif b['why'] == 'scrum-half cover':
                why = 'Scrum-half cover'
            else:
                why = ('Forward cover' if b['why'] == 'forward cover' else 'Back cover') + (', best at ' + ps['name'].lower() if ps else '')
            b['reason'] = (why + ('; covers several positions' if b['versatility'] else '') + (('; +' + js_string(b['parts']['fair']) + ' for games missed') if b['parts'] and b['parts']['fair'] else '')
                           + ('; kept from the team sent' if b['parts'] and b['parts'].get('stay') else '')
                           + ('; trained this week' if b['parts'] and js_number(b['parts'].get('train')) > 0 else '')
                           + ('; did not train this week' if b['parts'] and js_number(b['parts'].get('train')) < 0 else ''))
        t['checks'] = team_checks(t, sel, players, by_id, availability, settings, fmt, opts)
    # Why each spare player was not picked.
    reasons = {}
    for pid in sel['spare']:
        p, a = by_id[pid], avail[pid]
        c0 = a.get('conds') or {}
        bits = []
        if a['status'] == 'maybe':
            bits.append('replied maybe')
        best = _sorted(p['positions'], lambda x, y: x['rank'] - y['rank'])[0] if p['positions'] else None
        if best:
            holders = []
            for t in sel['teams']:
                if (c0.get('team') is not None and not c0.get('teamSoft') and c0['team'] != t['index']) or (c0.get('notTeam') is not None and c0.get('notTeam') == t['index']):
                    continue
                s = next((x for x in t['starters'] if x['n'] == best['n']), None)
                if s and s['id']:
                    holders.append(by_id[s['id']]['name'] + ' (' + js_string(t['label']) + ')')
            if holders:
                bits.append('behind ' + list_text(holders) + ' at ' + pos_by_n(fmt, best['n'])['name'].lower())
        else:
            bits.append('no recognised position')
        if c0.get('bench'):
            bits.append('bench only, and there was no room on a bench')
        if js_truthy(c0.get('late')):
            bits.append('arriving late' + (' (' + js_string(c0['late']) + ')' if c0['late'] != 'yes' else ''))
        trs = opts['training']['byId'].get(pid) if js_truthy(opts.get('training')) else None
        if (js_truthy(trs) and js_number(trs.get('weekSessions')) > 0 and trs.get('week') == 0 and not isinstance(trs.get('week'), bool)
                and js_truthy(settings.get('training')) and settings.get('training') != 'ignore'):
            bits.append('did not train this week')
        if c0.get('team') is not None and not c0.get('teamSoft'):
            teams = settings['teams']
            ok = isinstance(c0['team'], int) and 0 <= c0['team'] < len(teams) and js_truthy(teams[c0['team']])
            bits.append('asked for the ' + (js_string(teams[c0['team']]['label']) if ok else 'other team'))
        reasons[pid] = '; '.join(bits)
    sel['spareReasons'] = js_obj(reasons)


def team_checks(t, sel, players, by_id, availability, settings, fmt, opts=None):
    cards = []
    avail = availability['avail']

    def add(level, title, text, ids=None):
        cards.append({'level': level, 'title': title, 'text': text, 'ids': ids or []})
    filled = [s for s in t['starters'] if s['id']]
    squad_ids = [s['id'] for s in filled] + [b['id'] for b in t['bench']]
    n = len(squad_ids)
    fr_count = len([i for i in squad_ids if by_id[i]['fr']])
    if len(filled) < fmt['starters']:
        gaps = [js_string(s['n']) + ' ' + s['pos']['name'].lower() for s in t['starters'] if not s['id']]
        add('red', 'Short of starters', 'Only ' + str(len(filled)) + ' of ' + str(fmt['starters']) + ' starting places are filled. Empty: ' + ', '.join(gaps) + '.', [])
    if len(t['bench']) < t['benchAsked']:
        add('yellow', 'Bench not full', 'Named ' + plural(len(t['bench']), 'replacement') + ' of the ' + js_string(t['benchAsked']) + ' asked for.', [])
    if fmt['frontRowLaw']:
        front = [s for s in t['starters'] if s['pos'].get('fr')]
        if not all(s['id'] and by_id[s['id']]['fr'] for s in front):
            add('red', 'No contested scrums', 'The starting front row is not complete with front-row trained players, so scrums would be uncontested (Law 3.13). Find a trained prop or hooker, or tell the opposition early.', [])
        need_n = front_row_needed(n)
        if n >= fmt['starters'] and fr_count < need_n:
            add('red', 'Front-row numbers (Law 3.8)', 'A squad of ' + str(n) + ' needs at least ' + str(need_n) + ' front-row players; this one has ' + str(fr_count) + '. Name fewer replacements or find another front-row player.', [])
        cover = front_row_cover(n)
        if n > fmt['starters'] and cover:
            bench_fr = [by_id[b['id']] for b in t['bench']]
            used_idx = {}

            def covers(p, pn):
                c = (avail.get(p['id']) or {}).get('conds')
                return covers_fr(p, pn, fmt, c.get('offers') if isinstance(c, dict) else None)

            def try_role(ri):
                if ri == len(cover):
                    return True
                for x in range(len(bench_fr)):
                    if used_idx.get(x) or not bench_fr[x]['fr']:
                        continue
                    if any(covers(bench_fr[x], pn) for pn in cover[ri]):
                        used_idx[x] = True
                        if try_role(ri + 1):
                            return True
                        used_idx[x] = False
                return False
            if not try_role(0):
                missing = []
                for role in cover:
                    if not any(p['fr'] and any(covers_fr(p, pn, fmt, None) for pn in role) for p in bench_fr):
                        missing.append('any front-row position' if len(role) == 3 else 'a prop' if len(role) == 2 else pos_by_n(fmt, role[0])['name'].lower())
                add('red', 'Front-row replacements', 'With ' + str(n) + ' named, the bench must be able to replace ' + ('a prop or the hooker' if n <= 18 else 'a prop and the hooker' if n <= 22 else 'the loosehead, the tighthead and the hooker') + ' at the first time of asking (Law 3.8). ' + ('Nobody on the bench covers ' + list_text(missing) + '.' if missing else 'The bench cannot cover these roles with different players.'), [])
    elif fmt.get('minFrontRow'):
        if fr_count < fmt['minFrontRow']:
            add('yellow', 'Front-row cover', 'Only ' + str(fr_count) + ' front-row trained players in the squad; ' + str(fmt['minFrontRow']) + ' are usually needed for contested scrums.', [])
    for ps in fmt['positions']:
        if not ps.get('specialist'):
            continue
        s = next((x for x in t['starters'] if x['n'] == ps['n']), None)
        if s and s['id'] and not any(q['n'] == ps['n'] for q in by_id[s['id']]['positions']):
            add('red', 'No specialist ' + ps['name'].lower(), by_id[s['id']]['name'] + ' is playing ' + ps['name'].lower() + ' without it on their list.', [s['id']])
    sh_n = 9 if fmt['id'] == 'union15' else (4 if fmt['id'] == 'sevens' else 0)
    if sh_n and len(t['bench']) >= 3 and not any(any(q['n'] == sh_n for q in by_id[b['id']]['positions']) for b in t['bench']):
        add('yellow', 'No scrum-half cover', 'Nobody on the bench lists scrum-half. If the 9 goes off, someone plays out of position.', [])
    oop = [s for s in t['starters'] if s['id'] and s['parts'] and not s['parts'].get('forced') and s['parts']['fit'] < 70]
    if oop:
        add('yellow', 'Out of position', '; '.join(by_id[s['id']]['name'] + ' at ' + js_string(s['n']) + ' (' + s['pos']['name'].lower() + ')' for s in oop) + '. Worth a word before the game.', [s['id'] for s in oop])
    maybes = [i for i in squad_ids if avail.get(i) and avail[i]['status'] == 'maybe']
    if maybes:
        add('yellow', 'Maybes picked', list_text([by_id[i]['name'] for i in maybes]) + ' replied maybe. Confirm before the team goes out.', maybes)

    def late_of(pid):
        a = avail.get(pid)
        return a['conds'].get('late') if a and a.get('conds') else None
    late = [s for s in t['starters'] if s['id'] and js_truthy(late_of(s['id']))]
    if late:
        add('yellow', 'Late arrivals starting', ', '.join(by_id[s['id']]['name'] + (' (arrives ' + js_string(late_of(s['id'])) + ')' if late_of(s['id']) != 'yes' else '') for s in late) + ' said they will be late but start.', [s['id'] for s in late])
    forced = [i for i in squad_ids if not avail.get(i) or avail[i]['status'] not in ('in', 'maybe')]
    if forced:
        add('red', 'Picked but not available', list_text([by_id[i]['name'] + ' (' + (('no reply' if avail[i]['status'] == 'none' else js_string(avail[i]['status'])) if avail.get(i) else 'no reply') + ')' for i in forced]) + '.', forced)
    training = (opts or {}).get('training')
    if settings.get('training') == 'require' and js_truthy(training) and js_truthy(len(training['week'])):
        no_train = [i for i in squad_ids if js_truthy(training['byId'].get(i)) and training['byId'][i].get('week') == 0 and not isinstance(training['byId'][i].get('week'), bool)]
        if no_train:
            add('yellow', 'Picked without training', list_text([by_id[i]['name'] for i in no_train]) + (' has' if len(no_train) == 1 else ' have')
                + ' not trained this week but ' + ('is' if len(no_train) == 1 else 'are') + ' needed to fill the squad.', no_train)
    injured = [i for i in squad_ids if avail.get(i) and avail[i].get('conds') and avail[i]['conds'].get('injured')]
    if injured:
        add('red', 'Injured player picked', list_text([by_id[i]['name'] for i in injured]) + ' is on the injury list.', injured)
    if fmt['id'] in ('union15', 'sevens'):
        if any(p['kicker'] for p in players) and not any(by_id[i]['kicker'] for i in squad_ids):
            add('yellow', 'No goal-kicker', 'None of the players marked as kickers is in this squad.', [])
    if t['index'] == 0 and not any(by_id[i]['role'] in ('C', 'VC') for i in squad_ids) and any(p['role'] for p in players):
        add('info', 'No captain named', 'Neither the captain nor a vice-captain is in this squad. Pick someone to lead on the day.', [])
    # Fairness: available often, picked rarely, left out again.
    if t['index'] == len(sel['teams']) - 1:
        due = [i for i in sel['spare'] if sel['deficits'].get(i) and sel['deficits'][i]['streak'] >= 2]
        if due:
            add('yellow', 'Left out again', list_text([by_id[i]['name'] + ' (' + str(sel['deficits'][i]['streak']) + ' weeks)' for i in due]) + ' ' + ('has' if len(due) == 1 else 'have') + ' been available without a game for weeks running and ' + ('is' if len(due) == 1 else 'are') + ' left out again.', due)
    if not any(c['level'] in ('red', 'yellow') for c in cards):
        add('green', 'Good to go', 'A full ' + str(n) + '-player squad' + (' with ' + str(fr_count) + ' front-row players and cover for every front-row role' if fmt['frontRowLaw'] else '') + '.', [])
    rank = {'red': 0, 'yellow': 1, 'info': 2, 'green': 3}
    return _sorted(cards, lambda a, b: rank[a['level']] - rank[b['level']])


# ---------------------------------------------------------------------------
# Outputs: message text, CSV, calendar and the season record
# ---------------------------------------------------------------------------
def _fixture(fixtures, i):
    """(fixtures || [])[i] || {}"""
    if isinstance(fixtures, list) and isinstance(i, int) and 0 <= i < len(fixtures) and js_truthy(fixtures[i]):
        return fixtures[i]
    return {}


def fixture_line(fx):
    if not js_truthy(fx):
        return ''
    bits = []
    if js_truthy(fx.get('date')):
        bits.append(fmt_date(fx['date']))
    if js_truthy(fx.get('ko')):
        bits.append('KO ' + fmt_time12(parse_time(fx['ko'])))
    if js_truthy(fx.get('meet')):
        bits.append('meet ' + fmt_time12(parse_time(fx['meet'])) + (' at ' + js_string(fx['meetAt']) if js_truthy(fx.get('meetAt')) else ''))
    return ', '.join(bits)


def fixture_title(team, fx):
    if not js_truthy(fx) or not js_truthy(fx.get('opponent')):
        return team['label']
    opp = js_string(fx['opponent'])
    return js_string(team['label']) + ' ' + ('away at ' + opp if fx.get('home') == 'away' else 'v ' + opp + (' (home)' if fx.get('home') == 'home' else ''))


def _with_role(p):
    return p['name'] + (' (' + p['role'] + ')' if p['role'] else '')


def team_message(t, sel, players, fx=None, opts=None):
    opts = opts or {}
    by_id = {p['id']: p for p in players}
    lines = ['*' + js_string(fixture_title(t, fx)) + '*']
    fl = fixture_line(fx)
    if fl:
        lines.append(_cap_first(fl))
    if fx and js_truthy(fx.get('venue')):
        lines.append(fx['venue'])
    lines.append('')
    for s in t['starters']:
        p = by_id.get(s['id']) if s['id'] else None
        lines.append(js_string(s['n']) + '. ' + (_with_role(p) if p else 'TBC'))
    if t['bench']:
        lines += ['', '_Replacements_']
        for b in t['bench']:
            lines.append(js_string(b['n']) + '. ' + _with_role(by_id[b['id']]))
    if opts.get('spare'):
        lines += ['', 'Travelling reserve: ' + ', '.join(by_id[i]['name'] for i in opts['spare'])]
    if fx and js_truthy(fx.get('notes')):
        lines += ['', fx['notes']]
    if js_truthy(opts.get('signoff')):
        lines += ['', opts['signoff']]
    return _join(lines, '\n')


def chase_message(players, availability, fx_text='', deadline=''):
    av = availability['avail']
    none = [p for p in players if av[p['id']]['status'] == 'none']
    maybe = [p for p in players if av[p['id']]['status'] == 'maybe']
    unclear = [p for p in players if av[p['id']]['status'] == 'unclear']
    lines = []

    def tag(p):
        twins = len([q for q in players if q['first'] == p['first']]) > 1
        return '@' + p['first'] + (' ' + u16slice(p['last'], 0, 1) if twins and p['last'] else '')
    if none:
        lines.append('Still need to hear from: ' + ', '.join(tag(p) for p in none))
    if maybe:
        lines.append('Can you confirm: ' + ', '.join('@' + p['first'] for p in maybe))
    if unclear:
        lines.append('Not sure if you are in or out: ' + ', '.join('@' + p['first'] for p in unclear))
    if not lines:
        return 'Everyone has replied. Team out soon.'
    return ('Availability' + (' for ' + js_string(fx_text) if js_truthy(fx_text) else '') + ': please reply in or out' +
            (' by ' + js_string(deadline) if js_truthy(deadline) else '') + '.\n' + '\n'.join(lines))


def selection_rows(sel, players, fixtures, availability):
    fmt = get_format(sel['format'])
    by_id = {p['id']: p for p in players}
    av = availability['avail']
    rows = [['Date', 'Team', 'Opponent', 'Home or away', 'Number', 'Position', 'Player', 'Role', 'Front row', 'Reply']]
    for t in sel['teams']:
        fx = _fixture(fixtures, t['index'])
        head = [fx.get('date') or '', t['label'], fx.get('opponent') or '', fx.get('home') or '']
        for s in t['starters']:
            p = by_id.get(s['id']) if s['id'] else None
            rows.append(head + [s['n'], s['pos']['name'], p['name'] if p else '', 'Starter', 'Yes' if p and p['fr'] else '', status_word(av[p['id']]['status']) if p else ''])
        for b in t['bench']:
            p = by_id[b['id']]
            rows.append(head + [b['n'], 'Replacement (' + (pos_by_n(fmt, b['cover']) or {'name': ''})['name'].lower() + ')', p['name'], 'Replacement', 'Yes' if p['fr'] else '', status_word(av[p['id']]['status'])])
    return rows


def status_word(s):
    return {'in': 'In', 'out': 'Out', 'maybe': 'Maybe', 'unclear': 'Unclear', 'none': 'No reply'}.get(s) or s


_RE_ICS_NL = re.compile(r'\r?\n')


def ics_escape(s):
    s = js_string(s) if js_truthy(s) else ''
    return _RE_ICS_NL.sub('\\\\n', s.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,'))


def utf8_len(ch):
    c = ord(ch)
    return 1 if c < 0x80 else 2 if c < 0x800 else 3 if c < 0x10000 else 4


def ics_fold(line):
    """Lines longer than 75 octets are folded (RFC 5545), counting UTF-8 bytes and never splitting a character."""
    out, cur, size, limit = [], '', 0, 75
    for ch in from_units(line):
        b = utf8_len(ch)
        if size + b > limit:
            out.append(cur)
            cur, size, limit = ' ', 1, 75
        cur += ch
        size += b
    out.append(cur)
    return '\r\n'.join(out)


def ics_stamp(iso, minutes):
    return iso.replace('-', '') + 'T' + pad2(minutes // 60) + pad2(minutes % 60) + '00'


def make_ics(events, stamp=None):
    """One event per team fixture, starting at the meet time, in UK local time."""
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Selection night//Team sheets//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH',
             'BEGIN:VTIMEZONE', 'TZID:Europe/London',
             'BEGIN:DAYLIGHT', 'TZOFFSETFROM:+0000', 'TZOFFSETTO:+0100', 'TZNAME:BST', 'DTSTART:19700329T010000', 'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU', 'END:DAYLIGHT',
             'BEGIN:STANDARD', 'TZOFFSETFROM:+0100', 'TZOFFSETTO:+0000', 'TZNAME:GMT', 'DTSTART:19701025T020000', 'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU', 'END:STANDARD',
             'END:VTIMEZONE']
    for i, ev in enumerate(events):
        if not js_truthy(ev.get('date')):
            continue
        start = ev['start'] if _ge0(ev.get('start')) else 12 * 60
        end = ev['end'] if _ge0(ev.get('end')) else start + 180
        date = js_string(ev['date'])
        lines.append('BEGIN:VEVENT')
        lines.append(ics_fold('UID:' + u16slice(slug(ev.get('title')), 0, 40) + '-' + date + '-' + str(i) + '@selection-night'))
        lines.append('DTSTAMP:' + (stamp or '20260101T000000Z'))
        lines.append('DTSTART;TZID=Europe/London:' + ics_stamp(date, start))
        lines.append('DTEND;TZID=Europe/London:' + ics_stamp(date, min(end, 23 * 60 + 59)))
        lines.append(ics_fold('SUMMARY:' + ics_escape(ev.get('title'))))
        if js_truthy(ev.get('location')):
            lines.append(ics_fold('LOCATION:' + ics_escape(ev['location'])))
        if js_truthy(ev.get('description')):
            lines.append(ics_fold('DESCRIPTION:' + ics_escape(ev['description'])))
        if js_truthy(ev.get('alarm')):
            lines += ['BEGIN:VALARM', 'ACTION:DISPLAY', ics_fold('DESCRIPTION:' + ics_escape(ev.get('title'))), 'TRIGGER:-PT' + js_string(ev['alarm']) + 'M', 'END:VALARM']
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


def fixture_events(sel, players, fixtures):
    by_id = {p['id']: p for p in players}
    events = []
    for t in sel['teams']:
        fx = _fixture(fixtures, t['index'])
        ko, meet = parse_time(fx.get('ko') or ''), parse_time(fx.get('meet') or '')
        names = ([js_string(s['n']) + ' ' + (by_id[s['id']]['name'] if s['id'] else 'TBC') for s in t['starters']] +
                 [js_string(b['n']) + ' ' + by_id[b['id']]['name'] for b in t['bench']])
        meet_text = ''
        if js_truthy(fx.get('meet')):
            meet_text = '. Meet ' + js_string(fx['meet']) + (' at ' + js_string(fx['meetAt']) if js_truthy(fx.get('meetAt')) else '')
        events.append({
            'date': fx.get('date') or '', 'title': fixture_title(t, fx), 'start': meet if meet >= 0 else (ko - 60 if ko >= 0 else -1), 'end': ko + 120 if ko >= 0 else -1,
            'location': fx.get('venue') or '', 'description': 'Kick-off ' + js_string(fx.get('ko') or 'TBC') + meet_text + '.\n' + '\n'.join(names), 'alarm': 120,
        })
    return events


# ---------------------------------------------------------------------------
# After the team has gone out: drop-outs, the smallest repair and the change message
# ---------------------------------------------------------------------------
def snapshot(sel, at=None):
    """What was sent, kept so later changes can be measured against it."""
    return {'at': at or '', 'format': sel['format'],
            'teams': [{'label': t['label'], 'starters': [{'n': s['n'], 'id': s['id']} for s in t['starters'] if s['id']],
                       'bench': [{'n': b['n'], 'id': b['id']} for b in t['bench']]} for t in sel['teams']]}


def slot_map(team_like):
    m = {}
    for s in team_like['starters']:
        if js_truthy(s.get('id')):
            m[_pkey(s.get('n'))] = s['id']
    for b in team_like['bench']:
        m[_pkey(b.get('n'))] = b.get('id')
    return m


def diff_teams(sent, sel):
    """Every slot whose player differs between what was sent and the selection now."""
    out = []
    for ti, t in enumerate(sel['teams']):
        st = sent['teams'][ti] if ti < len(sent['teams']) else None
        was, now = (slot_map(st) if js_truthy(st) else {}), slot_map(t)
        ns = {}
        for k in js_keys(was) + js_keys(now):
            ns[k] = True
        for n in sorted((js_number(k) for k in js_keys(ns)), key=functools.cmp_to_key(lambda a, b: a - b)):
            k = js_string(n)
            if (was.get(k) or '') != (now.get(k) or ''):
                out.append({'team': ti, 'n': n, 'out': was.get(k) or '', 'in': now.get(k) or ''})
    return out


# Keeps every player who was sent and is still available in their place and fills the gaps
# left by drop-outs with the fewest, best changes. Each player gets a bonus for staying where
# they were sent, so one normal pick finds whether a spare, a replacement moving up from the
# bench or a player from a lower team (whose gap is then filled in turn) is the best fix.
STAY_BONUS = 30


def repair_teams(players, availability, settings, history, sent, opts=None):
    opts = opts or {}
    avail = availability['avail']
    sticky, withdrawn = {}, []
    user_locks = _dict(opts.get('locks'))
    for ti, t in enumerate(sent['teams']):
        if ti >= len(settings['teams']):
            continue
        for s in t['starters']:
            sticky[_pkey(s.get('id'))] = {'team': ti, 'slot': 'pos:' + js_string(s.get('n'))}
        for b in t['bench']:
            sticky[_pkey(b.get('id'))] = {'team': ti, 'slot': 'bench'}
    for pid in js_keys(sticky):
        a, lk = avail.get(pid), user_locks.get(pid)
        if not a or a['status'] not in ('in', 'maybe') or (isinstance(lk, dict) and lk.get('slot') == 'out'):
            withdrawn.append(pid)
    sel = pick_teams(players, availability, settings, history, {'locks': user_locks, 'sticky': sticky, 'date': opts.get('date'), 'training': opts.get('training')})
    keep_bench_numbers(sel, sent)
    sel['sent'] = sent
    sel['withdrawn'] = withdrawn
    sel['changes'] = diff_teams(sent, sel)
    return sel


def keep_bench_numbers(sel, sent):
    """Players who stay on a bench keep the number they were sent with; newcomers take the free ones."""
    starters = get_format(sel['format'])['starters']
    for ti, t in enumerate(sel['teams']):
        st = sent['teams'][ti] if ti < len(sent['teams']) else None
        if not js_truthy(st):
            continue
        was = {}
        for b in st['bench']:
            was[_pkey(b.get('id'))] = b.get('n')
        used, max_n = {}, starters + len(t['bench'])
        kept = set()
        for i, b in enumerate(t['bench']):
            w = was.get(_pkey(b.get('id')))
            if w is not None and js_number(w) <= max_n and not used.get(_pkey(w)):
                b['n'] = w
                used[_pkey(b['n'])] = True
                kept.add(i)
        free = [n for n in range(starters + 1, max_n + 1) if not used.get(js_string(n))]
        for i, b in enumerate(t['bench']):
            if i not in kept:
                if free:
                    b['n'] = free.pop(0)
                else:
                    b.pop('n', None)  # free.shift() of nothing: undefined, which JSON leaves out
        t['bench'].sort(key=functools.cmp_to_key(lambda a, b: js_number(a.get('n')) - js_number(b.get('n'))))


def change_message(sel, players, fixtures, reasons=None):
    """The message to send when the team changes after it has gone out."""
    by_id = {p['id']: p for p in players}
    fmt = get_format(sel['format'])
    starters = fmt['starters']
    changes = sel.get('changes') or []
    if not changes:
        return ''
    sent = sel['sent']
    where_sent, where_now = {}, {}
    for ti, t in enumerate(sent['teams']):
        for s in t['starters'] + t['bench']:
            where_sent[_pkey(s.get('id'))] = {'team': ti, 'n': s.get('n')}
    for ti, t in enumerate(sel['teams']):
        for s in t['starters'] + t['bench']:
            if s['id']:
                where_now[s['id']] = {'team': ti, 'n': s.get('n')}

    def name(pid):
        return by_id[pid]['name'] if pid in by_id else pid
    lines = []
    for ti, t in enumerate(sel['teams']):
        mine = [c for c in changes if c['team'] == ti]
        if not mine:
            continue
        fx = _fixture(fixtures, ti)
        if lines:
            lines.append('')
        lines.append('*Change to the ' + js_string(fixture_title(t, fx)) + '*')
        outs = []
        gone = sel.get('withdrawn') or []
        bench_now = len(t['bench'])
        bench_was = len(sent['teams'][ti]['bench']) if ti < len(sent['teams']) and js_truthy(sent['teams'][ti]) else 0
        for c in mine:
            if not c['out'] or (c['out'] in where_now and where_now[c['out']]['team'] == ti):
                continue
            now = where_now.get(c['out'])
            given = _dict(reasons).get(c['out'])
            why = given if js_truthy(given) else ''
            if now:
                why = 'moves to the ' + js_string(sel['teams'][now['team']]['label'])
            elif c['out'] not in gone:
                why = 'stood down, the bench is smaller now' if bench_now < bench_was else 'left out'
            elif not js_truthy(why):
                why = 'unavailable'
            if c['out'] not in outs:
                outs.append(c['out'])
                lines.append('Out: ' + js_string(name(c['out'])) + ' (' + js_string(why) + ')')
        for c in mine:
            n = c['n']
            if not c['in']:
                if n > starters and n > starters + bench_now:
                    continue
                lines.append(js_string(n) + '. TBC')
                continue
            was = where_sent.get(c['in'])
            if not was:
                how = 'in'
            elif was['team'] == ti:
                wn = was['n']
                how = ('up from the bench' if wn > starters and n <= starters else 'to the bench' if n > starters and wn <= starters
                       else 'moves from ' + js_string(wn))
            else:
                how = 'from the ' + js_string(sent['teams'][was['team']]['label'])
            pos = pos_by_n(fmt, n) if n <= starters else None
            lines.append(js_string(n) + '. ' + js_string(name(c['in'])) + (', ' + pos['name'].lower() if pos else '') + ' (' + how + ')')
        if bench_now < bench_was:
            fr_n = len([s for s in t['starters'] + t['bench'] if s['id'] and s['id'] in by_id and by_id[s['id']]['fr']])
            law = ''
            if fmt['frontRowLaw']:
                law = ': with ' + plural(fr_n, 'front-row player') + ', Law 3.8 allows a squad of ' + str(23 if fr_n >= 6 else 22 if fr_n == 5 else 18 if fr_n == 4 else 15) + '.'
            lines.append('Replacements now ' + str(bench_now) + (law if fmt['frontRowLaw'] else '.'))
    return '\n'.join(lines)


# ---------------------------------------------------------------------------
# Training attendance: a register kept as a spreadsheet, one column per session
# (or one row per player per session), and what it means for selection
# ---------------------------------------------------------------------------
TRAINING_COLUMNS = {
    'name': ['name', 'player', 'full name', 'player name', 'member'],
    'first': ['first name', 'firstname', 'forename'],
    'last': ['last name', 'surname', 'lastname'],
    'date': ['date', 'session', 'session date', 'training date', 'training'],
    'present': ['present', 'attended', 'attendance', 'trained', 'here', 'status', 'mark'],
}
PRESENT_RE = jsre('^(y|yes|x|1|p|present|attended|here|trained|in|true|\u2713|\u2714|\u2705)$', 'i')
ABSENT_RE = jsre('^(n|no|0|a|absent|away|out|false|ill|inj|injured|\u2717|\u2718|\u274c)$', 'i')


def read_training(text, opts=None):
    """A training register: wide (one column per session) or long (Date, Name, Present)."""
    opts = opts or {}
    rows, problems, marks, sessions = parse_csv(text), [], [], {}
    cols = find_columns(rows, TRAINING_COLUMNS)
    if not cols or (cols['map'].get('name') is None and cols['map'].get('first') is None):
        return {'sessions': [], 'marks': [], 'problems': [{'row': 1, 'text': 'A training register needs a Name column.'}], 'layout': ''}
    mp = cols['map']
    year = opts['year'] if js_truthy(opts.get('year')) else js_number(u16slice(js_string(opts.get('today') if js_truthy(opts.get('today')) else '2026'), 0, 4))
    today = opts.get('today')

    def name_of(row):
        n = unguard(_at(row, mp['name']) or '') if mp.get('name') is not None else ''
        if not n and mp.get('first') is not None:
            n = js_trim((_at(row, mp['first']) or '') + ' ' + ((_at(row, mp['last']) or '') if mp.get('last') is not None else ''))
        return n
    if mp.get('date') is not None and mp.get('present') is not None:
        for r in range(cols['headerRow'] + 1, len(rows)):
            row = rows[r]
            if not any(row):
                continue
            nm = name_of(row)
            cell = _at(row, mp['date']) or ''
            d = date_near(cell, today, 'past') if js_truthy(today) else parse_date(cell, 'dmy', year)
            v = clean_cell(_at(row, mp['present']) or '')
            if not nm or not d:
                problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ': needs a name and a readable date.'})
                continue
            sessions[d] = True
            # A row in a one-row-per-mark register means the player was there unless it says otherwise.
            if v != '' and not PRESENT_RE.search(v) and not ABSENT_RE.search(v):
                problems.append({'row': r + 1, 'text': 'Could not read "' + v + '" for ' + nm + ' on ' + fmt_date(d) + '; counted as not there.'})
            marks.append({'name': nm, 'date': d, 'present': v == '' or bool(PRESENT_RE.search(v))})
        return {'sessions': sorted(sessions, key=_u16key), 'marks': marks, 'problems': problems, 'layout': 'long'}
    date_cols = []
    for c, h in enumerate(cols['headers']):
        if c in (mp.get('name'), mp.get('first'), mp.get('last')):
            continue
        d = date_near(h, today, 'past') if js_truthy(today) else parse_date(h, 'dmy', year)
        if d:
            date_cols.append({'col': c, 'date': d})
            sessions[d] = True
    if not date_cols:
        return {'sessions': [], 'marks': [], 'problems': [{'row': 1, 'text': 'No column in the register names a date (for example "Tue 1 Dec").'}], 'layout': ''}
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        name = name_of(row)
        if not name:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ' has no name, so it was skipped.'})
            continue
        for dc in date_cols:
            v = clean_cell(_at(row, dc['col']) or '')
            if not v:
                marks.append({'name': name, 'date': dc['date'], 'present': False})
            elif PRESENT_RE.search(v):
                marks.append({'name': name, 'date': dc['date'], 'present': True})
            elif ABSENT_RE.search(v):
                marks.append({'name': name, 'date': dc['date'], 'present': False})
            else:
                problems.append({'row': r + 1, 'text': 'Could not read "' + v + '" for ' + name + ' on ' + fmt_date(dc['date']) + '; counted as not there.'})
                marks.append({'name': name, 'date': dc['date'], 'present': False})
    return {'sessions': sorted(sessions, key=_u16key), 'marks': marks, 'problems': problems, 'layout': 'wide'}


def training_stats(players, training, date=None, opts=None):
    """Sessions in the week before the match, and the last four weeks, for each player."""
    opts = opts or {}
    out, unmatched, seen_unmatched = {}, [], {}
    sessions = training['sessions']
    day = date if js_truthy(date) else (add_days(sessions[-1], 1) if sessions else '')
    week = [d for d in sessions if js_truthy(day) and js_lt(d, day) and days_between(d, day) <= 7]
    month = [d for d in sessions if js_truthy(day) and js_lt(d, day) and days_between(d, day) <= 28]
    for p in players:
        out[_pkey(p['id'])] = {'week': 0, 'weekSessions': len(week), 'recent': 0, 'recentSessions': len(month), 'last': ''}
    cache = {}
    for m in training['marks']:
        key = _pkey(m.get('name'))
        if key not in cache:
            cache[key] = match_name(m.get('name'), players, opts.get('matchFixes') or {})
        mm = cache[key]
        if mm['id'] == '__ignore':
            continue
        if not mm['id']:
            if not seen_unmatched.get(key):
                seen_unmatched[key] = True
                unmatched.append({'name': m.get('name'), 'method': mm['method'], 'candidates': mm['candidates']})
            continue
        o = out[_pkey(mm['id'])]
        if not js_truthy(m.get('present')):
            continue
        if m.get('date') in week:
            o['week'] += 1
        if m.get('date') in month:
            o['recent'] += 1
        if js_lt(m.get('date'), day) and js_lt(o['last'], m.get('date')):
            o['last'] = m['date']
    return {'byId': js_obj(out), 'week': week, 'month': month, 'unmatched': unmatched}


# ---------------------------------------------------------------------------
# The season's fixture list and the weeks ahead
# ---------------------------------------------------------------------------
FIXTURE_COLUMNS = {
    'date': ['date', 'match date', 'fixture date', 'game date', 'day', 'when'],
    'team': ['team', 'xv', 'side', 'squad', 'our team'],
    'opponent': ['opponent', 'opposition', 'opponents', 'v', 'vs', 'versus', 'against', 'fixture', 'match', 'playing'],
    'home': ['h a', 'home or away', 'home away', 'venue type', 'ha', 'home'],
    'ko': ['ko', 'kick off', 'kickoff', 'ko time', 'kick off time', 'time', 'start'],
    'meet': ['meet', 'meet time', 'meeting time'],
    'venue': ['venue', 'ground', 'location', 'address', 'pitch', 'where'],
    'competition': ['competition', 'comp', 'league', 'cup', 'type'],
}
_RE_HOME = jsre(r'^(h|home|at home)$')
_RE_AWAY = jsre(r'^(a|away|away from home)$')


def _str_cmp(a, b):
    return -1 if js_lt(a, b) else 1 if js_lt(b, a) else 0


def _js_max0(x):
    """Math.max(0, x), which is NaN when x is NaN."""
    return x if x != x else max(0, x)


def read_fixture_list(text, opts=None):
    """The season's fixtures from a spreadsheet: one row per match."""
    opts = opts or {}
    rows, problems, lst = parse_csv(text), [], []
    cols = find_columns(rows, FIXTURE_COLUMNS)
    if not cols or cols['map'].get('date') is None or (cols['map'].get('opponent') is None and cols['map'].get('team') is None):
        return {'fixtures': [], 'problems': [{'row': 1, 'text': 'A fixture list needs a Date column and an Opponent (or Team) column.'}]}
    mp = cols['map']

    def get(row, f):
        return unguard(_at(row, mp[f]) or '') if mp.get(f) is not None else ''
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        d = date_near(get(row, 'date'), opts['today'], 'none') if js_truthy(opts.get('today')) else parse_date(get(row, 'date'), 'dmy', opts.get('year'))
        if not d:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ': could not read the date "' + get(row, 'date') + '".'})
            continue
        ha = norm(get(row, 'home'))
        home = 'home' if _RE_HOME.search(ha) else 'away' if _RE_AWAY.search(ha) else ''
        ko, meet = parse_time(get(row, 'ko')), parse_time(get(row, 'meet'))
        lst.append({'date': d, 'team': get(row, 'team'), 'opponent': get(row, 'opponent'), 'home': home,
                    'ko': fmt_time(ko) if ko >= 0 else '', 'meet': fmt_time(meet) if meet >= 0 else '',
                    'venue': get(row, 'venue'), 'competition': get(row, 'competition')})
    lst = _sorted(lst, lambda a, b: _str_cmp(a['date'], b['date']) or _str_cmp(a['team'], b['team']))
    return {'fixtures': lst, 'problems': problems}


def fixture_for(lst, date, team_label, team_index, teams=None):
    """The fixture for one team on one date (matching the team by name, or by 1sts/2nds words)."""
    on = [f for f in (lst or []) if f.get('date') == date]
    for f in on:
        if norm(f.get('team')) == norm(team_label):
            return f
    for f in on:
        if js_truthy(f.get('team')) and team_index_of_label(f['team'], teams or []) == team_index:
            return f
    return on[0] if len(on) == 1 and team_index == 0 and not js_truthy(on[0].get('team')) else None


def season_events(lst, opts=None):
    """Calendar events for a whole season: start at the meet time, or before kick-off by the usual margin."""
    opts = opts or {}
    meet_home = opts['meetHome'] if opts.get('meetHome') is not None else 75
    meet_away = opts['meetAway'] if opts.get('meetAway') is not None else 120
    out = []
    for f in lst or []:
        if js_truthy(opts.get('team')) and norm(f.get('team')) != norm(opts['team']):
            continue
        ko, meet = parse_time(f.get('ko') or ''), parse_time(f.get('meet') or '')
        start = meet if meet >= 0 else (_js_max0(ko - js_number(meet_away if f.get('home') == 'away' else meet_home)) if ko >= 0 else -1)
        bits = [f.get('competition'), 'Kick-off ' + fmt_time(ko) if ko >= 0 else '', 'Meet ' + fmt_time(start) if start >= 0 else '']
        out.append({
            'date': f.get('date'), 'title': (js_string(opts['club']) + ' ' if js_truthy(opts.get('club')) else '') + js_string(fixture_title({'label': f.get('team') or 'Match'}, f)),
            'start': start, 'end': ko + 120 if ko >= 0 else -1,
            'location': f.get('venue') or '', 'description': '. '.join(js_string(x) for x in bits if js_truthy(x)),
            'alarm': opts['alarm'] if opts.get('alarm') is not None else 0,
        })
    return out


_RE_GRID_HEADER = jsre(r'\[([^\]]+)\]\s*$')


def read_ahead(text, opts=None):
    """A form asking about several dates at once: one column per date (Google Forms grids export
    as "Question [5 Dec]"). Returns the dates and each person's answer for each."""
    opts = opts or {}
    rows, problems = parse_csv(text), []
    cols = find_columns(rows, REPLY_COLUMNS)
    if not cols or (cols['map'].get('name') is None and cols['map'].get('first') is None):
        return {'weeks': [], 'rows': [], 'problems': [{'row': 1, 'text': 'Could not find a name column in this file.'}]}
    mp, weeks, prev = cols['map'], [], ''
    year = opts['year'] if js_truthy(opts.get('year')) else js_number(u16slice(js_string(opts.get('today') if js_truthy(opts.get('today')) else '2026'), 0, 4))
    skip = [mp.get(k) for k in ('name', 'first', 'last', 'when', 'note')]
    for c, h in enumerate(cols['headers']):
        if c in skip:
            continue
        m = _RE_GRID_HEADER.search(js_string(h))
        part = m.group(1) if m else h
        today = js_truthy(opts.get('today'))
        d = date_near(part, opts['today'], 'future') if today else parse_date(part, 'dmy', year)
        if not d:
            continue
        if not today and prev and days_between(d, prev) > 180:
            d = parse_date(part, 'dmy', year + 1) or d
        if not today and prev and days_between(prev, d) > 300:
            d = parse_date(part, 'dmy', year - 1) or d
        prev = d
        weeks.append({'col': c, 'header': h, 'date': d})
    if not weeks:
        return {'weeks': [], 'rows': [], 'problems': [{'row': 1, 'text': 'No column in this file names a date (for example "Sat 12 Dec" or "Which Saturdays can you play? [12 Dec]").'}]}
    out, index = [], {}
    stamp_order_ahead = stamp_order([_at(r0, mp['when']) for r0 in rows[cols['headerRow'] + 1:]]) if mp.get('when') is not None else 'dmy'
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        name = unguard(_at(row, mp['name']) or '') if mp.get('name') is not None else ''
        if not name and mp.get('first') is not None:
            name = js_trim((_at(row, mp['first']) or '') + ' ' + ((_at(row, mp['last']) or '') if mp.get('last') is not None else ''))
        if not name:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ' has no name, so it was skipped.'})
            continue
        st = []
        for w in weeks:
            cell = _at(row, w['col']) or ''
            if not cell:
                st.append('none')
                continue
            a = app_status(cell, opts.get('format'))
            if not js_truthy(a.get('status')):
                problems.append({'row': r + 1, 'text': 'Could not tell what "' + cell + '" means for ' + name + ' on ' + fmt_date(w['date']) + '.'})
                st.append('unclear')
                continue
            st.append(a['status'])
        entry = {'name': name, 'statuses': st, 'note': (_at(row, mp['note']) or '') if mp.get('note') is not None else '', 'row': r + 1,
                 'when': parse_stamp(row[mp['when']], stamp_order_ahead) if mp.get('when') is not None and _at(row, mp['when']) else ''}
        k = norm(name)
        # The newest answer counts: by timestamp when there is one, otherwise the later row.
        if index.get(k) is not None:
            if not (entry['when'] and out[index[k]]['when'] and js_lt(entry['when'], out[index[k]]['when'])):
                out[index[k]] = entry
        else:
            index[k] = len(out)
            out.append(entry)
    return {'weeks': [{'header': w['header'], 'date': w['date']} for w in weeks], 'rows': out, 'problems': problems}


_AHEAD_PLAIN = {'No contested scrums': 'no trained front row', 'Short of starters': 'short of starters',
                'Front-row numbers (Law 3.8)': 'too few front-row players for a full bench', 'Front-row replacements': 'no front-row cover on the bench'}
_AHEAD_ORDER = ['No contested scrums', 'Short of starters', 'Front-row numbers (Law 3.8)', 'Front-row replacements']


def _ahead_rank(title):
    return _AHEAD_ORDER.index(title) if title in _AHEAD_ORDER else 9


def _bench_of(fmt, t):
    return fmt['defaultBench'] if t.get('bench') is None else js_number(t['bench'])


def ahead_status(p, row, wi, date):
    """One player's answer for one week of a weeks-ahead form, with an injury overriding it.
    (Inline in aheadWeeks and the app's grid; a helper here so the command line can share it.)"""
    st = _at(row['statuses'], wi) if row else 'none'
    conds = {}
    # The injury list wins until its return date; with no date, a player's own "yes" for a later week counts.
    if js_truthy(p.get('injured')) and (js_lt(date, p['injuredUntil']) if js_truthy(p.get('injuredUntil')) else st != 'in') and st != 'out':
        st = 'out'
        conds['injured'] = True
    return st, conds


def ahead_who(players, ahead, match_fixes=None):
    """Which form row belongs to which player, and the names that matched nobody.
    (Inline in aheadWeeks; a helper here so the command line can share it.)"""
    who, unmatched = {}, []
    for row in ahead.get('rows') or []:
        mm = match_name(row.get('name'), players, match_fixes or {})
        if mm['id'] == '__ignore':
            continue
        if not mm['id']:
            unmatched.append({'name': row.get('name'), 'method': mm['method'], 'candidates': mm['candidates']})
            continue
        who[mm['id']] = row
    return who, unmatched


def ahead_weeks(players, ahead, settings, opts=None):
    """Week by week: who is available, how many front-row players, how many players the club usually
    gets back from those who have not replied, and whether every team can be named legally."""
    opts = opts or {}
    fmt = get_format(settings.get('format'))
    stats = season_stats(opts.get('history') or [], players)
    rate = {}
    for s in stats['players']:
        rate[s['id']] = (s['picked'] + s['availNotPicked']) / stats['weekends'] if stats['weekends'] else 0.5
    who, unmatched = ahead_who(players, ahead, opts.get('matchFixes'))
    weeks = []
    for wi, w in enumerate(ahead.get('weeks') or []):
        avail, counts = {}, {'in': 0, 'out': 0, 'maybe': 0, 'unclear': 0, 'none': 0}
        for p in players:
            row = who.get(p['id'])
            st, conds = ahead_status(p, row, wi, w['date'])
            avail[p['id']] = {'status': st, 'by': 'form' if row else 'none', 'entry': None, 'history': [], 'conds': conds}
            counts[_pkey(st)] = (counts.get(_pkey(st)) or 0) + 1
        availability = {'avail': avail, 'unmatched': [], 'conflicts': [], 'counts': counts}
        sel = pick_teams(players, availability, settings, opts.get('history') or [], {'date': w['date']})
        fr_in = len([p for p in players if p['fr'] and avail[p['id']]['status'] == 'in'])
        fr_maybe = len([p for p in players if p['fr'] and avail[p['id']]['status'] == 'maybe'])
        total = 0
        for p in players:
            total = total + ((rate.get(p['id']) or 0) if avail[p['id']]['status'] == 'none' else 0)
        expected = counts['in'] + js_round(total)
        places_wanted = 0
        for t in settings['teams']:
            places_wanted = places_wanted + fmt['starters'] + _bench_of(fmt, t)
        fr_wanted = 0
        if fmt['frontRowLaw']:
            for t in settings['teams']:
                fr_wanted = fr_wanted + front_row_needed(fmt['starters'] + _bench_of(fmt, t))
        teams = [{'label': t['label'], 'named': len([s for s in t['starters'] if js_truthy(s.get('id'))]) + len(t['bench']), 'asked': fmt['starters'] + t['benchAsked'],
                  'red': [c['title'] for c in t['checks'] if c['level'] == 'red'],
                  'yellow': len([c for c in t['checks'] if c['level'] == 'yellow'])} for t in sel['teams']]
        any_red = any(t['red'] for t in teams)
        short = any(t['named'] < t['asked'] for t in teams)
        verdict = 'short' if any_red else 'tight' if short else 'ok'
        fx = [fixture_for(opts.get('fixtureList'), w['date'], t['label'], ti, settings['teams']) for ti, t in enumerate(settings['teams'])]
        bits = []
        for t in teams:
            if t['red']:
                reds = _sorted(t['red'], lambda a, b: _ahead_rank(a) - _ahead_rank(b))
                bits.append(js_string(t['label']) + ': ' + ', '.join(_AHEAD_PLAIN.get(r) or r.lower() for r in reds[:2]))
            elif t['named'] < t['asked']:
                bits.append(js_string(t['label']) + ': ' + js_string(t['named']) + ' named of ' + js_string(t['asked']))
        week = {
            'date': w['date'], 'header': w.get('header'), 'fixtures': fx, 'counts': counts, 'frIn': fr_in, 'frMaybe': fr_maybe, 'expected': expected,
            'placesWanted': places_wanted, 'frWanted': fr_wanted, 'playersShort': _js_max0(places_wanted - counts['in']), 'frShort': _js_max0(fr_wanted - fr_in),
            'teams': teams, 'verdict': verdict,
            'text': 'Every team can be named in full' if verdict == 'ok' else '; '.join(bits),
        }
        if 'header' not in w:  # an undefined header is left out of JSON
            del week['header']
        weeks.append(week)
    return {'weeks': weeks, 'unmatched': unmatched, 'replied': len(who)}


def shout_message(week, settings, players, ahead=None, match_fixes=None):
    """A message asking for more players for a week that is short."""
    parts = []
    titles = []
    for i, f in enumerate(week.get('fixtures') or []):
        if js_truthy(f):
            t = settings['teams'][i] if i < len(settings['teams']) else None
            titles.append(fixture_title({'label': t['label'] if js_truthy(t) else ''}, f))
    fx_text = ', '.join(js_string(x) for x in titles if js_truthy(x))
    parts.append('*' + fmt_date(week.get('date')) + (': ' + fx_text if fx_text else '') + '*')
    asks = []
    if js_truthy(week.get('playersShort')):
        asks.append(plural(week['playersShort'], 'more player'))
    if js_truthy(week.get('frShort')):
        asks.append(plural(week['frShort'], 'more front-row player'))
    other = [js_string(t.get('label')) + ': ' + ', '.join(js_string(x) for x in t['red']).lower() for t in (week.get('teams') or []) if t['red']]
    if asks:
        parts.append('We need ' + list_text(asks) + ' to name every team in full. Can anyone else make it?')
    elif other:
        parts.append('We are short (' + '; '.join(other) + '). Can anyone help?')
    else:
        parts.append('Looking good so far. Please keep your answers up to date.')
    wi = -1
    if js_truthy(ahead) and js_truthy(ahead.get('weeks')):
        wi = next((i for i, w in enumerate(ahead['weeks']) if w.get('date') == week.get('date')), -1)
    # Each row's match does not depend on the player, so it is worked out once per row; a player's row is the first that matches.
    rows = (ahead.get('rows') if js_truthy(ahead) else None) or []
    first_row = {}
    for r in rows:
        first_row.setdefault(match_name(r.get('name'), players, match_fixes or {})['id'], r)
    none = [p for p in players if p['id'] not in first_row or (wi >= 0 and _at(first_row[p['id']]['statuses'], wi) == 'none')]
    if none and len(none) <= 15:
        parts.append('Not heard from: ' + ', '.join('@' + js_string(p['first']) for p in none))
    return '\n'.join(parts)


def history_entries(sel, availability, fixtures, players):
    """Turn this week's selection into history entries (one per team)."""
    av = availability['avail']
    av_ids = [p['id'] for p in players if av[p['id']]['status'] in ('in', 'maybe')]
    out_ids = [p['id'] for p in players if av[p['id']]['status'] == 'out']
    none_ids = [p['id'] for p in players if av[p['id']]['status'] == 'none']
    out = []
    for t in sel['teams']:
        fx = _fixture(fixtures, t['index'])
        first = t['index'] == 0
        out.append({
            'date': fx.get('date') or '', 'team': t['label'], 'opponent': fx.get('opponent') or '', 'home': fx.get('home') or '',
            'starters': [{'n': s['n'], 'id': s['id']} for s in t['starters'] if s['id']],
            'bench': [{'n': b['n'], 'id': b['id']} for b in t['bench']],
            'available': av_ids if first else [], 'unavailable': out_ids if first else [], 'noReply': none_ids if first else [],
        })
    return out


def _by_date(a, b):
    return -1 if js_lt(a['date'], b['date']) else 1 if js_lt(b['date'], a['date']) else 0


def history_rows(history, players):
    """History as CSV, one row per player per fixture (selected or not)."""
    by_id = {p['id']: p for p in players}

    def name(pid):
        p = by_id.get(pid) if isinstance(pid, str) else None
        return p['name'] if p else pid
    rows = [['Date', 'Team', 'Opponent', 'Home or away', 'Number', 'Player', 'Status']]
    picked_on = {}
    for h in history or []:
        o = picked_on.setdefault(_pkey(h.get('date')), set())
        o.update(_pkey(s.get('id')) for s in h['starters'] + h['bench'])
    for h in _sorted(history or [], _by_date):
        head = [h.get('date'), h.get('team'), h.get('opponent'), h.get('home') or '']
        for s in h['starters']:
            rows.append(head + [s.get('n'), name(s.get('id')), 'Started'])
        for s in h['bench']:
            rows.append(head + [s.get('n'), name(s.get('id')), 'Replacement'])
        chosen = picked_on[_pkey(h.get('date'))]
        for pid in h.get('available') or []:
            if _pkey(pid) not in chosen:
                rows.append([h.get('date'), '', '', '', '', name(pid), 'Available, not picked'])
        for pid in h.get('unavailable') or []:
            rows.append([h.get('date'), '', '', '', '', name(pid), 'Unavailable'])
        for pid in h.get('noReply') or []:
            rows.append([h.get('date'), '', '', '', '', name(pid), 'No reply'])
    return rows


HISTORY_COLUMNS = {
    'date': ['date', 'match date', 'fixture date', 'game date'], 'team': ['team', 'xv', 'side', 'squad'],
    'opponent': ['opponent', 'opposition', 'v', 'vs', 'against'], 'home': ['home or away', 'home away', 'h a', 'venue type', 'h/a'],
    'n': ['number', 'no', 'shirt', 'shirt number', 'num', '#'], 'name': ['player', 'name', 'player name'],
    'status': ['status', 'role', 'selection', 'started', 'appearance'],
}
_RE_H_AVAIL = jsre(r'avail.*not|not picked|not selected|reserve|spare')
_RE_H_OUT = jsre(r'unavail|^out$|injur|^no$|declin')
_RE_H_NONE = jsre(r'no reply|no response|unanswered')
_RE_H_BENCH = jsre(r'repl|bench|sub')
_RE_H_START = jsre(r'start|^yes$|played|^$')


def _blank_entry(d, team='', opponent='', home=''):
    return {'date': d, 'team': team, 'opponent': opponent, 'home': home, 'starters': [], 'bench': [], 'available': [], 'unavailable': [], 'noReply': []}


def read_history(text, players, opts=None):
    """Reads history CSV (from this app or a hand-kept sheet) back into entries."""
    opts = opts or {}
    rows = parse_csv(text)
    cols = find_columns(rows, HISTORY_COLUMNS)
    problems = []
    if not cols or cols['map'].get('date') is None or cols['map'].get('name') is None:
        return {'history': [], 'problems': [{'row': 1, 'text': 'A history file needs at least Date and Player columns.'}]}
    mp, entries, fixes, unknown = cols['map'], {}, opts.get('matchFixes') or {}, {}
    matched = {}  # the same name on many rows is matched once (matching gives the same answer each time)
    for r in range(cols['headerRow'] + 1, len(rows)):
        row = rows[r]
        if not any(row):
            continue
        d = parse_date(_at(row, mp['date']) or '', 'dmy')
        if not d:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ': could not read the date "' + (_at(row, mp['date']) or '') + '".'})
            continue
        name = unguard(_at(row, mp['name']) or '')
        if name not in matched:
            matched[name] = match_name(name, players, fixes)
        mm = matched[name]
        if mm['id'] == '__ignore':
            continue
        if not mm['id']:
            unknown[name] = unknown.get(name, 0) + 1
            continue
        st = norm(_at(row, mp['status']) if mp.get('status') is not None else '')
        nn = js_parse_int(_at(row, mp['n'])) if mp.get('n') is not None else _NAN
        team = (_at(row, mp['team']) or '') if mp.get('team') is not None else ''
        opp = (_at(row, mp['opponent']) or '') if mp.get('opponent') is not None else ''
        is_avail = bool(_RE_H_AVAIL.search(st))
        is_out = bool(_RE_H_OUT.search(st)) and not is_avail
        is_none = bool(_RE_H_NONE.search(st))
        role = 'bench' if (_RE_H_BENCH.search(st) or (not st and nn > 15)) else ('start' if _RE_H_START.search(st) else '')
        if is_avail or is_out or is_none:
            key0 = d + '|__avail'
            if key0 not in entries:
                entries[key0] = dict(_blank_entry(d), pseudo=True)
            holder = entries[key0]
            (holder['available'] if is_avail else holder['unavailable'] if is_out else holder['noReply']).append(mm['id'])
            continue
        if not role:
            problems.append({'row': r + 1, 'text': 'Row ' + str(r + 1) + ': could not tell what "' + _pkey(_at(row, mp['status'])) + '" means.'})
            continue
        key = d + '|' + norm(team)
        if key not in entries:
            entries[key] = _blank_entry(d, team, opp, norm(_at(row, mp['home']) or '') if mp.get('home') is not None else '')
        (entries[key]['bench'] if role == 'bench' else entries[key]['starters']).append({'n': 0 if nn != nn else nn, 'id': mm['id']})
    for nm in js_keys(unknown):
        problems.append({'row': 0, 'text': '"' + nm + '" (' + plural(unknown[nm], 'row') + ') is not in the squad list, so those rows were skipped.'})
    # Fold the availability-only rows into the first team entry of that date.
    lst = [entries[k] for k in sorted(entries, key=_u16key) if not entries[k].get('pseudo')]
    for k in entries:
        e = entries[k]
        if not e.get('pseudo'):
            continue
        host = next((x for x in lst if x['date'] == e['date']), None)
        if not host:
            host = _blank_entry(e['date'])
            lst.append(host)
        host['available'] = host['available'] + e['available']
        host['unavailable'] = host['unavailable'] + e['unavailable']
        host['noReply'] = host['noReply'] + e['noReply']
    lst = _sorted(lst, lambda a, b: _by_date(a, b) or (-1 if js_lt(a['team'], b['team']) else 1))
    return {'history': lst, 'problems': problems}


def season_stats(history, players, opts=None):
    """Appearances and fairness for the season view."""
    stats = {p['id']: {'id': p['id'], 'starts': 0, 'bench': 0, 'picked': 0, 'availNotPicked': 0, 'unavailable': 0, 'noReply': 0, 'weeks': 0,
                       'byTeam': {}, 'positions': {}, 'lastPlayed': '', 'streak': 0} for p in players}
    dates = {}
    for h in history or []:
        dates[_pkey(h['date'])] = True
    dl = sorted(dates, key=_u16key)
    for d in dl:
        picked, avail, out, none = {}, {}, {}, {}
        for h in history:
            if _pkey(h['date']) != d:
                continue
            for s in h['starters']:
                picked[_pkey(s.get('id'))] = {'start': True, 'team': h.get('team'), 'n': s.get('n')}
            for s in h['bench']:
                if not picked.get(_pkey(s.get('id'))):
                    picked[_pkey(s.get('id'))] = {'start': False, 'team': h.get('team'), 'n': s.get('n')}
            for pid in h.get('available') or []:
                avail[_pkey(pid)] = True
            for pid in h.get('unavailable') or []:
                out[_pkey(pid)] = True
            for pid in h.get('noReply') or []:
                none[_pkey(pid)] = True
        for p in players:
            s, pid = stats[p['id']], p['id']
            if picked.get(pid):
                pk = picked[pid]
                s['weeks'] += 1
                s['picked'] += 1
                if pk['start']:
                    s['starts'] += 1
                    s['positions'][_pkey(pk['n'])] = s['positions'].get(_pkey(pk['n']), 0) + 1
                else:
                    s['bench'] += 1
                s['byTeam'][_pkey(pk['team'])] = s['byTeam'].get(_pkey(pk['team']), 0) + 1
                s['lastPlayed'], s['streak'] = d, 0
            elif avail.get(pid):
                s['weeks'] += 1
                s['availNotPicked'] += 1
                s['streak'] += 1
            elif out.get(pid):
                s['weeks'] += 1
                s['unavailable'] += 1
            elif none.get(pid):
                s['weeks'] += 1
                s['noReply'] += 1
    lst = []
    for p in players:
        s = stats[p['id']]
        s['byTeam'], s['positions'] = js_obj(s['byTeam']), js_obj(s['positions'])
        said = s['picked'] + s['availNotPicked']
        s['availRate'] = js_round(100 * said / len(dl)) if s['weeks'] else 0
        s['pickRate'] = js_round(100 * s['picked'] / said) if said else 0
        s['flag'] = 'due a game' if (s['availNotPicked'] >= 3 and s['pickRate'] < 50) else ('left out ' + str(s['streak']) + ' weeks running' if s['streak'] >= 2 else '')
        lst.append(s)
    return {'dates': dl, 'players': lst, 'weekends': len(dl)}


def depth_by_week(history, players):
    """Squad depth per weekend: available players and front-row players."""
    by_id = {p['id']: p for p in players}
    dates = {}
    for h in history or []:
        dates[_pkey(h['date'])] = True
    out = []
    for d in sorted(dates, key=_u16key):
        es = [h for h in history if _pkey(h['date']) == d]
        av = {}
        for h in es:
            for pid in h.get('available') or []:
                av[_pkey(pid)] = True
            for s in h['starters'] + h['bench']:
                av[_pkey(s.get('id'))] = True
        ids = list(av)
        out.append({'date': d, 'available': len(ids), 'frontRow': len([i for i in ids if by_id.get(i) and by_id[i]['fr']]),
                    'teams': len([h for h in es if js_truthy(h.get('team'))])})
    return out


# ---------------------------------------------------------------------------
# Project file
# ---------------------------------------------------------------------------
def make_project(state):
    out = {'app': 'selection-night', 'version': MODEL_VERSION, 'savedAt': state.get('savedAt') or '', 'club': state.get('club') or ''}
    if 'settings' in state:  # JSON.stringify leaves out a missing (undefined) value
        out['settings'] = state['settings']
    out['squadText'] = state.get('squadText') or ''
    out['squadColumns'] = state['squadColumns'] if js_truthy(state.get('squadColumns')) else None
    sources = []
    for s in state.get('sources') or []:
        src = {k: s[k] for k in ('label', 'kind') if k in s}
        src['filename'] = s.get('filename') or ''
        if 'text' in s:
            src['text'] = s['text']
        src['since'] = s.get('since')
        src['fixtureColumn'] = s.get('fixtureColumn')
        sources.append(src)
    out['sources'] = sources
    for key, empty in (('fixtures', []), ('manual', {}), ('manualConds', {}), ('matchFixes', {}), ('locks', {}), ('sent', None), ('reasons', {}), ('fixtureListText', ''), ('trainingText', ''), ('aheadText', ''), ('history', [])):
        out[key] = state[key] if js_truthy(state.get(key)) else empty
    return out


def _reject_constant(name):
    raise ValueError('not JSON: ' + name)


def read_project(text):
    try:
        obj = json.loads(text, parse_constant=_reject_constant)
    except (ValueError, TypeError):
        return {'error': 'This is not a Selection night project file (it is not valid JSON).'}
    if not isinstance(obj, dict) or obj.get('app') != 'selection-night':
        return {'error': 'This file was not saved by Selection night.'}
    version = obj.get('version')
    if version is not None and js_number(version if isinstance(version, (int, float, str)) else js_string(version)) > MODEL_VERSION:
        return {'error': 'This project was saved by a newer version of Selection night.'}
    s = default_settings()
    st = obj.get('settings') if isinstance(obj.get('settings'), dict) else {}
    for k in list(s):
        if st.get(k) is not None:
            s[k] = st[k]
    if not isinstance(s['teams'], list) or not s['teams']:
        s['teams'] = default_settings()['teams']

    def obj_or_empty(v):
        return v if js_truthy(v) else {}
    sources = obj.get('sources')
    cols = obj.get('squadColumns')
    # obj.squadColumns && obj.squadColumns.map: an object with a map (or, as in JavaScript, any array).
    keep_cols = isinstance(cols, list) or (isinstance(cols, dict) and js_truthy(cols.get('map')))
    return {'project': {
        'club': obj['club'] if js_truthy(obj.get('club')) else '', 'settings': s, 'squadText': js_string(obj['squadText'] if js_truthy(obj.get('squadText')) else ''),
        'squadColumns': cols if keep_cols else None,
        'sources': [x for x in sources if isinstance(x, dict) and isinstance(x.get('text'), str)] if isinstance(sources, list) else [],
        'fixtures': obj['fixtures'] if isinstance(obj.get('fixtures'), list) else [], 'manual': obj_or_empty(obj.get('manual')),
        'manualConds': obj_or_empty(obj.get('manualConds')),
        'matchFixes': obj_or_empty(obj.get('matchFixes')), 'locks': obj_or_empty(obj.get('locks')),
        'history': obj['history'] if isinstance(obj.get('history'), list) else [],
        'sent': obj['sent'] if isinstance(obj.get('sent'), dict) and isinstance(obj['sent'].get('teams'), list) else None,
        'reasons': obj_or_empty(obj.get('reasons')),
        'fixtureListText': obj['fixtureListText'] if isinstance(obj.get('fixtureListText'), str) else '',
        'trainingText': obj['trainingText'] if isinstance(obj.get('trainingText'), str) else '',
        'aheadText': obj['aheadText'] if isinstance(obj.get('aheadText'), str) else '',
    }}


# ---------------------------------------------------------------------------
# Spreadsheets (.xlsx) and zipped exports
# ---------------------------------------------------------------------------
# readZipEntries is not ported: Python callers open .zip and .xlsx files with zipfile and pass
# the parts to chat_entry and xlsx_to_rows, as the app does after reading the zip itself.
_RE_TXT_FILE = jsre(r'\.txt$', 'i')
_RE_MACOSX = jsre(r'^__macosx\/', 'i')
_RE_CHAT_TXT = jsre(r'(^|\/)_chat\.txt$', 'i')
_RE_WHATSAPP = jsre(r'whatsapp', 'i')


def chat_entry(names):
    """The WhatsApp chat inside an export: "_chat.txt" on iPhone, "WhatsApp Chat with ....txt" elsewhere."""
    txt = [x for x in names if _RE_TXT_FILE.search(x) and not _RE_MACOSX.search(x)]
    return (next((x for x in txt if _RE_CHAT_TXT.search(x)), None) or next((x for x in txt if _RE_WHATSAPP.search(x)), None)
            or (txt[0] if txt else '') or '')


_RE_XML_ENTITY = jsre(r'&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);', 'i')
_XML_NAMED = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'"}


def _xml_entity(m):
    low = m.group(1).lower()
    if low in _XML_NAMED:
        return _XML_NAMED[low]
    cp = int(low[2:], 16) if low[1] == 'x' else int(low[1:])
    return chr(cp) if 0 < cp < 0x110000 else ''


def xml_text(s):
    return _RE_XML_ENTITY.sub(_xml_entity, js_string(s))


_XML_ATTR = {}


def xml_attr(tag, name):
    rx = _XML_ATTR.get(name)
    if rx is None:
        rx = _XML_ATTR[name] = jsre('\\s' + name + '="([^"]*)"')
    m = rx.search(tag)
    return xml_text(m.group(1)) if m else None


_RE_COLUMN_LETTERS = jsre(r'^([A-Z]+)')


def col_index(ref):
    m = _RE_COLUMN_LETTERS.search(js_string(ref) if js_truthy(ref) else '')
    if not m:
        return -1
    c = 0
    for ch in m.group(1):
        c = c * 26 + (ord(ch) - 64)
    return c - 1


DATE_FMT_IDS = [14, 15, 16, 17, 18, 19, 20, 21, 22, 45, 46, 47]
_RE_FMT_QUOTED = jsre(r'"[^"]*"')
_RE_FMT_BRACKETS = jsre(r'\[[^\]]*\]')
_RE_FMT_ESCAPED = jsre(r'\\.')
_RE_FMT_DATE_LETTERS = jsre(r'[dmyhs]', 'i')
_RE_FMT_GENERAL = jsre(r'^(general|@)$', 'i')
_RE_FMT_DAY_YEAR = jsre(r'[dy]', 'i')
_RE_FMT_HOURS = jsre(r'[hs]', 'i')


def is_date_format(code):
    c = js_string(code) if js_truthy(code) else ''
    c = _RE_FMT_ESCAPED.sub('', _RE_FMT_BRACKETS.sub('', _RE_FMT_QUOTED.sub('', c)))
    return bool(_RE_FMT_DATE_LETTERS.search(c)) and not _RE_FMT_GENERAL.search(c)


_JS_FLOAT = re.compile(r'[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)')


def js_parse_float(v):
    """parseFloat(v)."""
    m = _JS_FLOAT.match(('undefined' if v is None else js_string(v)).lstrip(_JS_WS_CHARS))
    if not m:
        return _NAN
    if 'Infinity' in m.group():
        return -_INF if m.group().startswith('-') else _INF
    return float(m.group())


def excel_date(v, date1904=False, time_only=False):
    """Excel day numbers to 'YYYY-MM-DD' or 'YYYY-MM-DD HH:MM' ('HH:MM' for a time-only cell on day 0)."""
    x = js_parse_float(v)
    if x != x or x in (_INF, -_INF) or x < 0 or x > 2958465:
        return js_string(v)
    days = math.floor(x)
    secs = js_round((x - days) * 86400)
    if secs >= 86400:
        days += 1
        secs -= 86400
    if js_truthy(time_only) and days == 0:
        return pad2(secs // 3600) + ':' + pad2((secs // 60) % 60)
    base = _days_from_civil(1904, 1, 1) if date1904 else _days_from_civil(1899, 12, 30)
    out = ymd(*_civil_from_days(base + days))
    if secs:
        out += ' ' + pad2(secs // 3600) + ':' + pad2((secs // 60) % 60)
    return out


# XML scanning patterns: [\s\S] means any character in both languages, and \b is ASCII.
_X_DATE1904 = jsre(r'date1904="(1|true)"', 'i')
_X_RELATIONSHIP = re.compile(r'<Relationship\b[^>]*>', re.ASCII)
_X_LEADING_DOT = re.compile(r'^\./')
_X_SI = re.compile(r'<si\b[\s\S]*?</si>', re.ASCII)
_X_RPH = re.compile(r'<rPh\b[\s\S]*?</rPh>', re.ASCII)
_X_T_RUN = re.compile(r'<t\b[^>]*>[\s\S]*?</t>|<t\b[^>]*/>', re.ASCII)
_X_T_TEXT = re.compile(r'<t\b[^>]*>([\s\S]*?)</t>', re.ASCII)
_X_T_TAGS = re.compile(r'^<t\b[^>]*>|</t>\Z', re.ASCII)
_X_T_WHOLE = re.compile(r'<t\b[^>]*>[\s\S]*?</t>', re.ASCII)
_X_NUMFMT = re.compile(r'<numFmt\b[^>]*>', re.ASCII)
_X_CELLXFS = re.compile(r'<cellXfs\b[\s\S]*?</cellXfs>', re.ASCII)
_X_XF = re.compile(r'<xf\b[^>]*>', re.ASCII)
_X_SHEET = re.compile(r'<sheet\b[^>]*>', re.ASCII)
_X_HIDDEN = jsre(r'state="(hidden|veryHidden)"')
_X_ROW = re.compile(r'<row\b[\s\S]*?</row>|<row\b[^>]*/>', re.ASCII)
_X_ROW_OPEN = re.compile(r'<row\b[^>]*>', re.ASCII)
_X_CELL = re.compile(r'<c\b[^>]*/>|<c\b[^>]*>[\s\S]*?</c>', re.ASCII)
_X_CELL_OPEN = re.compile(r'<c\b[^>]*>', re.ASCII)
_X_VALUE = re.compile(r'<v>([\s\S]*?)</v>', re.ASCII)
_X_INLINE = re.compile(r'<is>([\s\S]*?)</is>', re.ASCII)


def _index(v):
    """A JavaScript array index from a number (None when JavaScript would not find an element)."""
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def xlsx_to_rows(files):
    """Reads the sheets of an .xlsx from its XML parts ({'xl/workbook.xml': text, ...})."""
    def get(p):
        if files.get(p) is not None:
            return files[p]
        return files['/' + p] if files.get('/' + p) is not None else None
    wb = get('xl/workbook.xml')
    if wb is None:
        return {'error': 'This .xlsx has no workbook inside, so it could not be read.', 'sheets': [], 'rows': [], 'sheetName': ''}
    date1904 = bool(_X_DATE1904.search(wb))
    rels = {}
    for t in _X_RELATIONSHIP.findall(get('xl/_rels/workbook.xml.rels') or ''):
        target = xml_attr(t, 'Target') or ''
        rels[_pkey(xml_attr(t, 'Id'))] = target[1:] if target[:1] == '/' else 'xl/' + _X_LEADING_DOT.sub('', target, count=1)
    shared = []
    for si in _X_SI.findall(get('xl/sharedStrings.xml') or ''):
        txt = ''
        for t in _X_T_RUN.findall(_X_RPH.sub('', si)):
            m = _X_T_TEXT.search(t)
            if m:
                txt += xml_text(m.group(1))
        shared.append(txt)
    num_fmts, xfs = {}, []
    st = get('xl/styles.xml') or ''
    for t in _X_NUMFMT.findall(st):
        num_fmts[js_string(xml_attr(t, 'numFmtId'))] = xml_attr(t, 'formatCode') or ''
    cx = _X_CELLXFS.search(st)
    if cx:
        for t in _X_XF.findall(cx.group(0)):
            xfs.append(js_number(xml_attr(t, 'numFmtId') or 0))

    def is_date_style(s):
        i = _index(s)
        if i is None or i >= len(xfs):
            return False
        fid = xfs[i]
        return fid in DATE_FMT_IDS or (num_fmts.get(_pkey(fid)) is not None and is_date_format(num_fmts[_pkey(fid)]))

    # Formats with hours or minutes but no day or year ("h:mm", "[h]:mm") hold a time of day.
    def is_time_style(s):
        i = _index(s)
        fid = xfs[i] if i is not None and i < len(xfs) else None
        if fid in (18, 19, 20, 21, 45, 46, 47):
            return True
        code = ''
        if num_fmts.get(_pkey(fid)) is not None:
            code = _RE_FMT_ESCAPED.sub('', _RE_FMT_BRACKETS.sub('h', _RE_FMT_QUOTED.sub('', js_string(num_fmts[_pkey(fid)]))))
        return bool(code) and not _RE_FMT_DAY_YEAR.search(code) and bool(_RE_FMT_HOURS.search(code))
    sheets = []
    for t in _X_SHEET.findall(wb):
        name = xml_attr(t, 'name') or 'Sheet'
        hidden = bool(_X_HIDDEN.search(t))
        path = rels.get(_pkey(xml_attr(t, 'r:id')))
        xml = get(path) if path else None
        if xml is None:
            continue
        rows = []
        for row_xml in _X_ROW.findall(xml):
            r_attr = xml_attr(_X_ROW_OPEN.search(row_xml).group(0), 'r')
            ri = js_number(r_attr) - 1 if r_attr else len(rows)
            cells = []
            for c in _X_CELL.findall(row_xml):
                opening = _X_CELL_OPEN.search(c).group(0)
                ref, typ, s = xml_attr(opening, 'r'), xml_attr(opening, 't') or 'n', xml_attr(opening, 's')
                ci = col_index(ref) if ref else len(cells)
                vm = _X_VALUE.search(c)
                v = xml_text(vm.group(1)) if vm else ''
                if typ == 's':
                    k = _index(js_number(v))
                    out = shared[k] if k is not None and k < len(shared) else ''
                elif typ == 'inlineStr':
                    out = ''
                    im = _X_INLINE.search(c)
                    if im:
                        for tt in _X_T_WHOLE.findall(im.group(1)):
                            out += xml_text(_X_T_TAGS.sub('', tt))
                elif typ == 'b':
                    out = 'TRUE' if v == '1' else 'FALSE' if v == '0' else v
                elif typ == 'e':
                    out = ''
                elif typ in ('str', 'd'):
                    out = v
                else:
                    style = js_number(s) if s is not None else None
                    out = excel_date(v, date1904, is_time_style(js_number(s))) if v != '' and is_date_style(style) else v
                while len(cells) < ci:
                    cells.append('')
                if ci >= 0:  # cells[-1] in JavaScript sets a property, not an element
                    if ci < len(cells):
                        cells[ci] = clean_cell(out)
                    else:
                        cells.append(clean_cell(out))
            while len(rows) < ri:
                rows.append([])
            k = _index(ri)
            if k is not None:
                if k < len(rows):
                    rows[k] = cells
                else:
                    rows.append(cells)
        width = max([len(r) for r in rows] + [0])
        rows = [r + [''] * (width - len(r)) for r in rows]
        while rows and not any(rows[-1]):
            rows.pop()
        sheets.append({'name': name, 'hidden': hidden, 'rows': rows})
    first = next((s for s in sheets if not s['hidden'] and any(any(r) for r in s['rows'])), None) or (sheets[0] if sheets else None)
    if not first:
        return {'error': 'The workbook has no sheets with data.', 'sheets': sheets, 'rows': [], 'sheetName': ''}
    return {'error': '', 'sheets': sheets, 'rows': first['rows'], 'sheetName': first['name']}


# ---------------------------------------------------------------------------
# Writing the squad list back out, after edits in the app
# ---------------------------------------------------------------------------
SQUAD_FIELDS = [
    ['name', 'Name'], ['first', 'First name'], ['last', 'Surname'], ['positions', 'Positions'], ['positions2', 'More positions'],
    ['fr', 'Front row trained'], ['rating', 'Rating'], ['team', 'Usual team'], ['aliases', 'Nickname'], ['phone', 'Mobile'],
    ['role', 'Role'], ['kicker', 'Goal kicker'], ['status', 'Status'], ['until', 'Injured until'], ['notes', 'Notes'],
]


def squad_to_csv(players):
    rows = [['Name', 'Positions', 'Front row trained', 'Rating', 'Usual team', 'Nickname', 'Mobile', 'Role', 'Goal kicker', 'Status', 'Injured until', 'Notes']]
    for p in players:
        rows.append([p['name'], p.get('posText') or '', 'Yes' if p.get('frFlag') is True else 'No' if p.get('frFlag') is False else '',
                     js_string(p.get('rating')) if js_truthy(p.get('ratingGiven')) else '', p.get('team') or '', _join(p.get('aliases') or [], ', '),
                     p.get('phone') or '', p.get('role') or '', 'Yes' if js_truthy(p.get('kicker')) else '', p.get('statusText') or '',
                     p.get('injuredUntil') or '', p.get('notes') or ''])
    return to_csv(rows)


def new_player(name):
    nm = js_trim(_RE_WS.sub(' ', js_string(name) if js_truthy(name) else ''))
    parts = nm.split(' ')
    return {'id': slug(nm), 'name': nm, 'first': parts[0], 'last': parts[-1] if len(parts) > 1 else '', 'aliases': [], 'phone': '', 'positions': [], 'posText': '',
            'frFlag': None, 'fr': False, 'rating': 3, 'ratingGiven': False, 'team': '', 'role': '', 'kicker': False, 'injured': False, 'injuredUntil': '',
            'statusText': '', 'notes': '', 'row': 0}


_RE_NUMBER_SENDER = jsre(r'^[\s+\d()\-.~]+$')
_RE_TILDE_START = jsre(r'^~\s*')


def names_from_replies(unmatched):
    """Names in the replies that are not in the squad yet, to start or extend a squad list."""
    names, numbers, seen, seen_phone = [], [], {}, {}
    for u in unmatched or []:
        raw = clean_cell(u.get('name') or '')
        if phone_key(raw) and _RE_NUMBER_SENDER.search(raw):
            pk = phone_key(raw)
            if not seen_phone.get(pk):
                seen_phone[pk] = True
                numbers.append(_RE_TILDE_START.sub('', raw, count=1))
            continue
        nm = title_case(js_trim(_RE_WS.sub(' ', _not_name_to_spaces(clean_sender_name(raw)))))
        k = norm(nm)
        if not k or seen.get(k):
            continue
        seen[k] = True
        names.append(nm)
    return {'names': names, 'numbers': numbers}


def run(state):
    """Everything in one call: the browser app and the tests use this."""
    settings = state['settings'] if js_truthy(state.get('settings')) else default_settings()
    cols = state.get('squadColumns')
    use_cols = isinstance(cols, dict) and js_truthy(cols.get('map'))
    squad = read_squad(state.get('squadText') or '', {'format': settings.get('format'), 'year': state.get('year'),
                                                      'columns': cols['map'] if use_cols else None,
                                                      'headerRow': cols.get('headerRow') if isinstance(cols, dict) else 0})
    sources = []
    for s in state.get('sources') or []:
        r = read_replies(s['text'], {'kind': None if s.get('kind') == 'auto' else s.get('kind'), 'filename': s.get('filename'), 'since': s.get('since'),
                                     'fixtureColumn': s.get('fixtureColumn'), 'fixtureHint': s.get('fixtureHint'), 'format': settings.get('format')})
        r['label'] = s.get('label') or s.get('filename') or r['kind']
        sources.append(r)
    fixtures = state.get('fixtures')
    date = (fixtures[0].get('date') or '') if isinstance(fixtures, list) and fixtures and isinstance(fixtures[0], dict) else ''
    availability = build_availability(squad['players'], sources, {'manual': state.get('manual'), 'manualConds': state.get('manualConds'), 'matchFixes': state.get('matchFixes'), 'date': date,
                                                                  'cache': state.get('matchCache')})
    training, register = None, None
    if js_truthy(state.get('trainingText')):
        register = read_training(state['trainingText'], {'today': date or state.get('today')})
        training = training_stats(squad['players'], register, date, {'matchFixes': state.get('matchFixes')})
    sent = state.get('sent')
    if isinstance(sent, dict) and js_truthy(sent.get('teams')):
        sel = repair_teams(squad['players'], availability, settings, state.get('history') or [], sent, {'locks': state.get('locks'), 'date': date, 'training': training})
    else:
        sel = pick_teams(squad['players'], availability, settings, state.get('history') or [], {'locks': state.get('locks'), 'date': date, 'training': training})
    return {'squad': squad, 'sources': sources, 'availability': availability, 'selection': sel, 'settings': settings, 'training': training, 'register': register}


def _json_ready(v):
    if isinstance(v, float):
        if v != v or v in (_INF, -_INF):
            return None
        return int(v) if v.is_integer() and abs(v) < 1e21 else v
    if isinstance(v, dict):
        return {js_string(k) if not isinstance(k, str) else k: _json_ready(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_ready(x) for x in v]
    return v


def to_json(value):
    """JSON.stringify(value): NaN and Infinity become null, 3.0 is written 3, no spaces,
    and lone UTF-16 halves are escaped. With the same key order the text is identical."""
    text = json.dumps(_json_ready(value), ensure_ascii=False, separators=(',', ':'))
    return _SURROGATE.sub(lambda m: '\\u%04x' % ord(m.group()), text)


# The JavaScript export names, for callers (and the parity tests) that think in JavaScript.
JS_API = {
    'norm': norm, 'phoneKey': phone_key, 'parseCSV': parse_csv, 'toCSV': to_csv, 'findColumns': find_columns,
    'parseDate': parse_date, 'parseTime': parse_time, 'fmtTime': fmt_time, 'fmtTime12': fmt_time12, 'fmtDate': fmt_date, 'addDays': add_days, 'daysBetween': days_between,
    'getFormat': get_format, 'posByN': pos_by_n, 'parsePositions': parse_positions, 'readSquad': read_squad, 'matchName': match_name, 'editDistance': edit_distance,
    'classifyText': classify_text, 'parseWhatsApp': parse_whatsapp, 'looksLikeWhatsApp': looks_like_whatsapp, 'findCalls': find_calls,
    'readReplyTable': read_reply_table, 'readPastedList': read_pasted_list, 'detectReplyKind': detect_reply_kind, 'readReplies': read_replies,
    'buildAvailability': build_availability, 'frontRowNeeded': front_row_needed, 'frontRowCover': front_row_cover, 'fitAt': fit_at, 'hungarian': hungarian,
    'defaultSettings': default_settings, 'planBenches': plan_benches, 'scoreParts': score_parts, 'pickTeams': pick_teams, 'fairnessDeficits': fairness_deficits,
    'teamMessage': team_message, 'chaseMessage': chase_message, 'selectionRows': selection_rows, 'statusWord': status_word, 'makeICS': make_ics, 'fixtureEvents': fixture_events,
    'fixtureTitle': fixture_title, 'fixtureLine': fixture_line, 'historyEntries': history_entries, 'historyRows': history_rows, 'readHistory': read_history,
    'seasonStats': season_stats, 'depthByWeek': depth_by_week, 'makeProject': make_project, 'readProject': read_project, 'run': run, 'plural': plural, 'listText': list_text,
    'chatEntry': chat_entry, 'xlsxToRows': xlsx_to_rows, 'excelDate': excel_date, 'squadToCSV': squad_to_csv, 'newPlayer': new_player,
    'namesFromReplies': names_from_replies, 'snapshot': snapshot, 'diffTeams': diff_teams, 'repairTeams': repair_teams, 'changeMessage': change_message,
    'parseStamp': parse_stamp, 'stampOrder': stamp_order, 'dateNear': date_near, 'readTraining': read_training, 'trainingStats': training_stats, 'readFixtureList': read_fixture_list, 'fixtureFor': fixture_for, 'seasonEvents': season_events, 'readAhead': read_ahead, 'aheadWeeks': ahead_weeks,
    'shoutMessage': shout_message,
}
