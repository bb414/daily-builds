"""Final call: the model, ported from src/model.js.

Reads programme pages, works out the deadline that binds, checks requirements,
plans referees, checks statements and writes the exports. Every function in
src/model.js has a counterpart here with the same name in snake_case, the same
dictionary keys (camelCase, because plan files are shared with the browser app)
and byte-identical outputs for the same inputs (companion/tests/test_agreement.py).

Parity notes:
* Regular expressions are written in JavaScript syntax and translated by jre(),
  so \\d, \\w and \\b stay ASCII, \\s keeps the JavaScript set of spaces, '.' stops at
  line terminators and '$' only matches at the very end.
* Strings are handled internally as UTF-16 code units (characters outside the
  Basic Multilingual Plane become surrogate pairs, see to_js), so lengths, slices
  and hash() agree with JavaScript. from_js() turns them back for output.
* Numbers keep JavaScript's printing (jstr), rounding (js_round, js_fixed) and
  JSON form (integral floats are written as integers).
"""

import copy
import json
import math
import re
import time
from decimal import ROUND_HALF_UP, Decimal
from functools import cmp_to_key, lru_cache
from typing import Any, Dict, List, Optional

VERSION = 1
DAY = 86400000
MIN = 60000
NAN = float('nan')
INF = float('inf')

# ------------------------------------------------------------------ JavaScript semantics
WS = ''.join(chr(c) for c in [9, 10, 11, 12, 13, 32, 0xa0, 0x1680] + list(range(0x2000, 0x200b)) + [0x2028, 0x2029, 0x202f, 0x205f, 0x3000, 0xfeff])
_WS_CLASS = ''.join('\\u%04x' % ord(c) for c in WS)
_WORD = 'A-Za-z0-9_'
_ESC_OUT = {'d': '[0-9]', 'D': '[^0-9]', 'w': '[' + _WORD + ']', 'W': '[^' + _WORD + ']', 's': '[' + _WS_CLASS + ']', 'S': '[^' + _WS_CLASS + ']',
            'b': '(?:(?<=[A-Za-z0-9_])(?![A-Za-z0-9_])|(?<![A-Za-z0-9_])(?=[A-Za-z0-9_]))',
            'B': '(?:(?<=[A-Za-z0-9_])(?=[A-Za-z0-9_])|(?<![A-Za-z0-9_])(?![A-Za-z0-9_]))'}
_ESC_IN = {'d': '0-9', 'w': _WORD, 's': _WS_CLASS, 'b': '\\x08'}


_LINE_END = '[\\n\\r\\u2028\\u2029]'


def _js_to_py(src: str, multiline: bool = False) -> str:
    """Translate a JavaScript regular expression source (no u flag) to Python syntax."""
    out, i, n, in_class = [], 0, len(src), False
    while i < n:
        c = src[i]
        if c == '\\':
            e = src[i + 1]
            i += 2
            if e in 'ux':
                width = 4 if e == 'u' else 2
                out.append('\\' + e + src[i:i + width])
                i += width
                continue
            table = _ESC_IN if in_class else _ESC_OUT
            if e in table:
                out.append(table[e])
            elif e.isalpha() and e not in 'nrtfv':
                raise ValueError('unsupported escape \\%s in %r' % (e, src))
            else:
                out.append('\\' + e)
            continue
        if in_class:
            if c == ']':
                in_class = False
            out.append('\\[' if c == '[' else c)
        elif c == '[':
            if src.startswith('[\\s\\S]', i):
                out.append('[\\s\\S]')
                i += 6
                continue
            in_class = True
            out.append(c)
        elif c == '.':
            out.append('[^\\n\\r\\u2028\\u2029]')
        elif c == '$':
            out.append('(?=%s|\\Z)' % _LINE_END if multiline else '\\Z')
        elif c == '^' and multiline:
            out.append('(?:^|(?<=%s))' % _LINE_END)
        else:
            out.append(c)
        i += 1
    return ''.join(out)


@lru_cache(maxsize=512)
def jre(src: str, flags: str = '') -> 're.Pattern':
    """Compile a JavaScript-syntax pattern with its flags ('i' and 'm'; for 'g' use finditer)."""
    return re.compile(_js_to_py(src, 'm' in flags), re.IGNORECASE if 'i' in flags else 0)


def test(rx: 're.Pattern', s: str) -> bool:
    return rx.search(s) is not None


def sub(rx: 're.Pattern', s: str, repl: str, first: bool = False) -> str:
    """String.replace with a literal replacement (first=True for a regex without g)."""
    return rx.sub(lambda m: repl, s, count=1 if first else 0)


def count_matches(rx: 're.Pattern', s: str) -> int:
    return sum(1 for _ in rx.finditer(s))


_ASTRAL = re.compile('[\U00010000-\U0010ffff]')
_SURROGATE = re.compile('[\ud800-\udfff]')


def to_js(s: str) -> str:
    """Characters outside the BMP become surrogate pairs, as in a JavaScript string."""
    if s.isascii():
        return s
    return _ASTRAL.sub(lambda m: chr(0xd800 + ((ord(m.group()) - 0x10000) >> 10)) + chr(0xdc00 + ((ord(m.group()) - 0x10000) & 0x3ff)), s)


def from_js(s: str) -> str:
    """Join surrogate pairs back into characters (lone surrogates become U+FFFD)."""
    if s.isascii() or not _SURROGATE.search(s):
        return s
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace')


def deep(v: Any, f) -> Any:
    """Apply f to every string (keys too) in a JSON-like structure."""
    if isinstance(v, str):
        return f(v)
    if isinstance(v, dict):
        return {f(k) if isinstance(k, str) else k: deep(x, f) for k, x in v.items()}
    if isinstance(v, list):
        return [deep(x, f) for x in v]
    return v


class _Undefined:
    """JavaScript's undefined, for a field missing from a plan: prints as 'undefined', is false."""
    __slots__ = ()

    def __repr__(self) -> str:
        return 'undefined'

    def __bool__(self) -> bool:
        return False


UNDEFINED = _Undefined()


def jget(d: Any, k: str) -> Any:
    """d.k as JavaScript reads it: UNDEFINED when the key is missing."""
    return d[k] if isinstance(d, dict) and k in d else UNDEFINED


def jjoin(sep: str, arr: list) -> str:
    """Array.prototype.join: null and undefined become empty strings."""
    return sep.join('' if x is None or x is UNDEFINED else jstr(x) for x in arr)


def truthy(v: Any) -> bool:
    """JavaScript truthiness: empty lists and objects are true, NaN is false."""
    if v is None or v is False or v is UNDEFINED:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def isnan(v: Any) -> bool:
    return isinstance(v, float) and v != v


def _num_str(x: float) -> str:
    if x != x:
        return 'NaN'
    if x in (INF, -INF):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 1e21:
        return str(int(x))
    t = Decimal(repr(abs(x))).as_tuple()
    digits = ''.join(map(str, t.digits)).rstrip('0')
    k, n = len(digits), t.exponent + len(t.digits)
    if k <= n <= 21:
        s = digits + '0' * (n - k)
    elif 0 < n <= 21:
        s = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        s = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        s = (digits if k == 1 else digits[0] + '.' + digits[1:]) + 'e' + ('+' if e >= 0 else '-') + str(abs(e))
    return ('-' if x < 0 else '') + s


def jstr(v: Any) -> str:
    """JavaScript String(v)."""
    if v is None:
        return 'null'
    if v is UNDEFINED:
        return 'undefined'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _num_str(v)
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return ','.join('' if x is None else jstr(x) for x in v)
    return '[object Object]'


def _text(v: Any) -> str:
    return '' if v is None or v is UNDEFINED else jstr(v)


_FLOAT_RE = re.compile(r'[+-]?(?:Infinity|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)')
_INT_RE = re.compile(r'[+-]?[0-9]+')
_NUMBER_RE = re.compile(r'[+-]?(?:Infinity|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\Z')


def _intish(x: float):
    return int(x) if x == x and x not in (INF, -INF) and x.is_integer() and abs(x) < 2 ** 53 else x


def parse_float(v: Any):
    """JavaScript parseFloat (integral results come back as int)."""
    m = _FLOAT_RE.match(jstr(v).lstrip(WS))
    if not m:
        return NAN
    t = m.group()
    if t.endswith('Infinity'):
        return -INF if t[0] == '-' else INF
    return _intish(float(t))


def parse_int(v: Any):
    """JavaScript parseInt(v, 10)."""
    m = _INT_RE.match(jstr(v).lstrip(WS))
    return int(m.group()) if m else NAN


def num(v: Any):
    """JavaScript Number(v) / unary plus."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if v is None:
        return 0
    if isinstance(v, str):
        t = v.strip(WS)
        if t == '':
            return 0
        if re.match(r'0[xX][0-9a-fA-F]+\Z', t):
            return int(t, 16)
        if _NUMBER_RE.match(t):
            return parse_float(t)
    return NAN


def js_floor(x):
    return x if isinstance(x, int) else (x if x != x or x in (INF, -INF) else math.floor(x))


def js_round(x):
    """Math.round: halves go up."""
    return x if isinstance(x, int) else (x if x != x or x in (INF, -INF) else math.floor(x + 0.5))


def js_fixed(x, digits: int) -> str:
    """Number.prototype.toFixed (halves away from zero on the exact binary value)."""
    q = Decimal(1).scaleb(-digits)
    return format(Decimal(x).quantize(q, rounding=ROUND_HALF_UP), 'f')


def locale_num(x) -> str:
    """toLocaleString('en-GB'): comma thousands, at most three decimals."""
    if isinstance(x, float) and not x.is_integer():
        d = Decimal(abs(x)).quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
        whole, _, frac = format(d, 'f').partition('.')
        frac = frac.rstrip('0')
        return ('-' if x < 0 else '') + format(int(whole), ',') + ('.' + frac if frac else '')
    return format(int(x), ',')


def js_add(a: Any, b: Any) -> Any:
    """a + b with JavaScript's rules (strings join; null is 0, undefined is NaN)."""
    if isinstance(a, str) or isinstance(b, str):
        return jstr(a) + jstr(b)
    to_n = lambda v: NAN if v is UNDEFINED else 0 if v is None else num(v) if isinstance(v, (bool, int, float)) else NAN  # noqa: E731
    return to_n(a) + to_n(b)


def _min(*xs):
    return NAN if any(isnan(x) for x in xs) else min(xs)


def _max(*xs):
    return NAN if any(isnan(x) for x in xs) else max(xs)


def _num_cmp(a, b) -> int:
    d = a - b
    return 0 if d != d or d == 0 else (-1 if d < 0 else 1)


def _sort_by_number(arr: list, key) -> list:
    """arr.slice().sort((a, b) => key(a) - key(b)) with NaN treated as equal."""
    return sorted(arr, key=cmp_to_key(lambda a, b: _num_cmp(key(a), key(b))))


def _get(obj: Any, key: Any) -> Any:
    """obj[key] for a value that came from JSON (missing or wrong type gives None)."""
    if isinstance(obj, dict):
        return obj.get(jstr(key) if not isinstance(key, str) else key)
    return None


def _obj(v: Any) -> dict:
    return v if isinstance(v, dict) else {}


_o = _obj  # read a property the JavaScript way: a number or string has none of ours


def _list(v: Any) -> list:
    return v if isinstance(v, list) else []


# ------------------------------------------------------------------ small helpers
_SQUASH = jre(r'[ \t\u00a0\u2009\u202f]+')


def trim(s: Any) -> str:
    return _text(s).strip(WS)


def squash(s: Any) -> str:
    return trim(sub(_SQUASH, _text(s), ' '))


def lower(s: Any) -> str:
    return _text(s).lower()


def pad2(n) -> str:
    return ('0' if n < 10 else '') + jstr(n)


def pad4(n) -> str:
    s = jstr(n)
    while len(s) < 4:
        s = '0' + s
    return s


def iso_date(y, m, d) -> str:
    return pad4(y) + '-' + pad2(m) + '-' + pad2(d)


def clone(o: Any) -> Any:
    return copy.deepcopy(o)


def uniq(arr: list) -> list:
    out = []
    for x in arr:
        if x not in out:
            out.append(x)
    return out


def hash(s: Any) -> str:  # noqa: A001 (mirrors FinalCall.hash)
    """FNV-1a 32-bit over UTF-16 code units, as 8 hex digits."""
    h = 0x811c9dc5
    for unit in _units(jstr(s)):
        h = ((h ^ unit) * 0x01000193) & 0xffffffff
    return '%08x' % h


def _units(s: str) -> List[int]:
    b = s.encode('utf-16-le', 'surrogatepass')
    return [b[i] | (b[i + 1] << 8) for i in range(0, len(b), 2)]


NUMBER_WORDS = {'a': 1, 'an': 1, 'one': 1, 'single': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'twelve': 12}


def to_number(s: Any):
    if s is None:
        return None
    t = lower(trim(s)).replace(',', '')
    if t in NUMBER_WORDS:
        return NUMBER_WORDS[t]
    n = parse_float(t)
    return None if isnan(n) else n


# ------------------------------------------------------------------ calendar arithmetic
def _days_from_civil(y: int, m: int, d: int) -> int:
    y -= 1 if m <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    doy = (153 * ((m + 9) % 12) + 2) // 5 + d - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468


def _civil_from_days(z: int):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return yoe + era * 400 + (1 if m <= 2 else 0), m, d


def _bad(v: Any) -> bool:
    return v is None or isinstance(v, str) or (isinstance(v, float) and (v != v or v in (INF, -INF)))


def date_utc(y, mon, d=1, h=0, mi=0):
    """Date.UTC (months from 0, overflow carries, years 0 to 99 mean 1900 to 1999)."""
    vals = (y, mon, d, h, mi)
    if any(_bad(v) for v in vals):
        return NAN
    y, mon, d, h, mi = (int(v) for v in vals)
    if 0 <= y <= 99:
        y += 1900
    y += mon // 12
    mon %= 12
    return (_days_from_civil(y, mon + 1, 1) + d - 1) * DAY + h * 3600000 + mi * MIN


def utc_parts(ms):
    """(year, month 1-12, day, hour, minute, weekday 0=Sunday) of a UTC instant."""
    if _bad(ms):
        return (NAN,) * 6
    ms = int(ms)
    days, rem = divmod(ms, DAY)
    y, m, d = _civil_from_days(days)
    return y, m, d, rem // 3600000, rem % 3600000 // MIN, (days + 4) % 7


def day_number(y, m, d):
    if any(_bad(v) for v in (y, m, d)):
        return NAN
    return js_floor(date_utc(y, m - 1, d) / DAY)


def from_day_number(n) -> dict:
    y, m, d = utc_parts(n * DAY if not _bad(n) else NAN)[:3]
    return {'y': y, 'm': m, 'd': d}


def weekday(y, m, d):
    return utc_parts(date_utc(y, m - 1, d) if not _bad(m) else NAN)[5]


def days_in_month(y, m):
    return utc_parts(date_utc(y, m, 0))[2]


def valid_date(y, m, d) -> bool:
    if any(_bad(v) for v in (y, m, d)):
        return False
    return 1900 <= y <= 2200 and 1 <= m <= 12 and 1 <= d <= days_in_month(y, m)


def nth_sunday(y, m, n):
    if n == -1:
        last = days_in_month(y, m)
        return last - weekday(y, m, last)
    first = weekday(y, m, 1)
    return 1 + ((7 - first) % 7) + (n - 1) * 7


# ------------------------------------------------------------------ time zones
def _z(std, rule, abbr, label, country):
    return {'std': std, 'rule': rule, 'abbr': abbr, 'label': label, 'country': country}


ZONES = {
    'Europe/London': _z(0, 'EU', ['GMT', 'BST'], 'UK time (London)', 'United Kingdom'),
    'Europe/Dublin': _z(0, 'EU', ['GMT', 'IST'], 'Irish time (Dublin)', 'Ireland'),
    'Europe/Lisbon': _z(0, 'EU', ['WET', 'WEST'], 'Portugal (Lisbon)', 'Portugal'),
    'Europe/Paris': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Paris)', 'France'),
    'Europe/Berlin': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Berlin)', 'Germany'),
    'Europe/Amsterdam': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Amsterdam)', 'Netherlands'),
    'Europe/Zurich': _z(60, 'EU', ['CET', 'CEST'], 'Swiss time (Zurich)', 'Switzerland'),
    'Europe/Prague': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Prague)', 'Czechia'),
    'Europe/Madrid': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Madrid)', 'Spain'),
    'Europe/Rome': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Rome)', 'Italy'),
    'Europe/Stockholm': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Stockholm)', 'Sweden'),
    'Europe/Warsaw': _z(60, 'EU', ['CET', 'CEST'], 'Central European time (Warsaw)', 'Poland'),
    'Europe/Oslo': _z(60, 'EU', ['CET', 'CEST'], 'Norway (Oslo)', 'Norway'),
    'Europe/Copenhagen': _z(60, 'EU', ['CET', 'CEST'], 'Denmark (Copenhagen)', 'Denmark'),
    'Europe/Brussels': _z(60, 'EU', ['CET', 'CEST'], 'Belgium (Brussels)', 'Belgium'),
    'Europe/Vienna': _z(60, 'EU', ['CET', 'CEST'], 'Austria (Vienna)', 'Austria'),
    'Europe/Helsinki': _z(120, 'EU', ['EET', 'EEST'], 'Eastern European time (Helsinki)', 'Finland'),
    'America/New_York': _z(-300, 'US', ['EST', 'EDT'], 'Eastern time (New York)', None),
    'America/Toronto': _z(-300, 'US', ['EST', 'EDT'], 'Eastern time (Toronto)', 'Canada'),
    'America/Chicago': _z(-360, 'US', ['CST', 'CDT'], 'Central time (Chicago, Winnipeg)', None),
    'America/Denver': _z(-420, 'US', ['MST', 'MDT'], 'Mountain time (Denver, Calgary)', None),
    'America/Los_Angeles': _z(-480, 'US', ['PST', 'PDT'], 'Pacific time (Los Angeles, Vancouver)', None),
    'Asia/Singapore': _z(480, None, ['SGT', 'SGT'], 'Singapore time', 'Singapore'),
    'Asia/Hong_Kong': _z(480, None, ['HKT', 'HKT'], 'Hong Kong time', 'Hong Kong'),
    'Asia/Shanghai': _z(480, None, ['CST', 'CST'], 'China time (Shanghai)', 'China'),
    'Asia/Tokyo': _z(540, None, ['JST', 'JST'], 'Japan time (Tokyo)', 'Japan'),
    'Asia/Seoul': _z(540, None, ['KST', 'KST'], 'Korea time (Seoul)', 'South Korea'),
    'Asia/Kolkata': _z(330, None, ['IST', 'IST'], 'India time (Kolkata)', 'India'),
    'Asia/Dubai': _z(240, None, ['GST', 'GST'], 'Gulf time (Dubai)', 'United Arab Emirates'),
    'Australia/Sydney': _z(600, 'AU', ['AEST', 'AEDT'], 'Australian Eastern time (Sydney)', 'Australia'),
    'Pacific/Auckland': _z(720, 'NZ', ['NZST', 'NZDT'], 'New Zealand time (Auckland)', 'New Zealand'),
    'UTC': _z(0, None, ['UTC', 'UTC'], 'UTC', None),
    'GMT': _z(0, None, ['GMT', 'GMT'], 'GMT (no summer time)', None),
    'AoE': _z(-720, None, ['AoE', 'AoE'], 'Anywhere on Earth (UTC-12)', None),
}
ZONE_IDS = list(ZONES)
_FIXED_ZONE = jre(r'^UTC([+-])(\d{1,2})(?::(\d{2}))?$')


def zone_info(zid: Any) -> Optional[dict]:
    if isinstance(zid, str) and zid in ZONES:
        return ZONES[zid]
    m = _FIXED_ZONE.search(jstr(zid) if truthy(zid) else '')
    if m:
        off = (int(m.group(2)) * 60 + (int(m.group(3)) if m.group(3) else 0)) * (-1 if m.group(1) == '-' else 1)
        return {'std': off, 'rule': None, 'abbr': [zid, zid], 'label': zid, 'country': None}
    return None


def fixed_zone_id(sign: str, h: str, mi: Optional[str]) -> str:
    hh, mm = parse_int(h), (parse_int(mi) if mi else 0)
    if hh == 0 and mm == 0:
        return 'UTC'
    return 'UTC' + sign + jstr(hh) + (':' + pad2(mm) if mm else '')


def dst_active(rule, std, ms) -> bool:
    if not rule:
        return False
    y = utc_parts(ms)[0]
    if rule == 'EU':
        start = date_utc(y, 2, nth_sunday(y, 3, -1), 1, 0)
        end = date_utc(y, 9, nth_sunday(y, 10, -1), 1, 0)
        return start <= ms < end
    if rule == 'US':
        start = date_utc(y, 2, nth_sunday(y, 3, 2), 2, 0) - std * MIN
        end = date_utc(y, 10, nth_sunday(y, 11, 1), 2, 0) - (std + 60) * MIN
        return start <= ms < end
    if rule == 'AU':
        end = date_utc(y, 3, nth_sunday(y, 4, 1), 3, 0) - (std + 60) * MIN
        start = date_utc(y, 9, nth_sunday(y, 10, 1), 2, 0) - std * MIN
        return ms < end or ms >= start
    if rule == 'NZ':
        end = date_utc(y, 3, nth_sunday(y, 4, 1), 3, 0) - (std + 60) * MIN
        start = date_utc(y, 8, nth_sunday(y, 9, -1), 2, 0) - std * MIN
        return ms < end or ms >= start
    return False


def offset_at(zone, ms):
    z = zone_info(zone) or ZONES['UTC']
    return z['std'] + (60 if dst_active(z['rule'], z['std'], ms) else 0)


def abbr_at(zone, ms) -> str:
    z = zone_info(zone) or ZONES['UTC']
    return z['abbr'][1 if dst_active(z['rule'], z['std'], ms) else 0]


def local_to_utc(zone, y, m, d, hh, mi):
    """A local time to an instant. In the hour that happens twice when clocks go back, the
    earlier moment is used (the safe reading of a deadline). A time skipped when clocks
    go forward is read with the offset from before the change."""
    base = date_utc(y, m - 1 if not _bad(m) else NAN, d, hh, mi)
    z = zone_info(zone) or ZONES['UTC']
    best = None
    for o in (z['std'] + 60, z['std']):
        t = base - o * MIN
        if offset_at(zone, t) == o and (best is None or t < best):
            best = t
    return best if best is not None else base - z['std'] * MIN


def utc_to_local(zone, ms) -> dict:
    off = offset_at(zone, ms)
    y, m, d, h, mi, dow = utc_parts(ms + off * MIN)
    return {'y': y, 'm': m, 'd': d, 'h': h, 'mi': mi, 'dow': dow, 'abbr': abbr_at(zone, ms), 'offset': off, 'zone': zone}


DOW = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def _pick(arr: list, i) -> str:
    return arr[i] if isinstance(i, int) and 0 <= i < len(arr) else 'undefined'


def fmt_day(l: dict, long: bool = False) -> str:
    dow = _pick(DOW, weekday(l['y'], l['m'], l['d']))
    mon = _pick(MONTHS, l['m'] - 1 if isinstance(l['m'], int) else None)
    if long:
        return dow + ' ' + jstr(l['d']) + ' ' + mon + ' ' + jstr(l['y'])
    return dow[:3] + ' ' + jstr(l['d']) + ' ' + mon[:3] + ' ' + jstr(l['y'])


def fmt_time(l: dict) -> str:
    return pad2(l['h']) + ':' + pad2(l['mi'])


def fmt_instant(ms, zone, long: bool = False) -> str:
    l = utc_to_local(zone, ms)
    return fmt_day(l, long) + ', ' + fmt_time(l) + ' ' + l['abbr']


def fmt_left(ms) -> str:
    if ms <= 0:
        return 'closed'
    days = js_floor(ms / DAY)
    hours = js_floor((ms - days * DAY) / 3600000)
    if days >= 14:
        return jstr(days) + ' days'
    if days >= 1:
        return jstr(days) + (' day' if days == 1 else ' days') + (' ' + jstr(hours) + ' h' if hours else '')
    mins = js_floor((ms - hours * 3600000) / MIN)
    if hours >= 1:
        return jstr(hours) + ' h ' + jstr(mins) + ' min'
    return jstr(mins) + ' min'


def day_diff(a: dict, b: dict):
    return day_number(b['y'], b['m'], b['d']) - day_number(a['y'], a['m'], a['d'])


# ------------------------------------------------------------------ text preparation
ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': ' ', 'ndash': '-', 'mdash': '-', 'hellip': '...', 'rsquo': "'", 'lsquo': "'", 'rdquo': '"', 'ldquo': '"',
            'pound': '\u00a3', 'euro': '\u20ac', 'eacute': '\u00e9', 'middot': '\u00b7', 'bull': '\u2022', 'shy': '', 'zwnj': '', 'zwj': '', 'times': 'x', 'deg': '\u00b0', 'copy': '(c)'}
_ENTITY = jre(r'&(#x[0-9a-fA-F]+|#\d+|[a-zA-Z]+);')


def decode_entities(s: str) -> str:
    def rep(m):
        e = m.group(1)
        if e[0] == '#':
            code = int(e[2:], 16) if e[1:2] in ('x', 'X') else int(e[1:])
            if not code or code > 0x10ffff:
                return ''
            if code == 160:
                return ' '
            if code > 0xffff:
                return chr(0xd800 + ((code - 0x10000) >> 10)) + chr(0xdc00 + ((code - 0x10000) & 0x3ff))
            return chr(code)
        k = e.lower()
        return ENTITIES[k] if k in ENTITIES else m.group(0)
    return _ENTITY.sub(rep, s)


_LOOKS_HTML = jre(r'<(html|body|div|p|h[1-6]|table|li|span|section|article|br)\b', 'i')


def looks_like_html(s: Any) -> bool:
    return test(_LOOKS_HTML, jstr(s)[:20000])


_TITLE = jre(r'<title[^>]*>([\s\S]*?)<\/title>', 'i')
_TAG = jre(r'<[^>]+>')
_CANON = jre(r'''<link[^>]+rel=["']?canonical["']?[^>]*>''', 'i')
_HREF = jre(r'''href=["']([^"']+)["']''', 'i')
_OG = jre(r'''<meta[^>]+property=["']og:url["'][^>]*>''', 'i')
_CONTENT = jre(r'''content=["']([^"']+)["']''', 'i')


def html_meta(html: str) -> dict:
    out = {'title': '', 'url': ''}
    t = _TITLE.search(html)
    if t:
        out['title'] = squash(decode_entities(sub(_TAG, t.group(1), ' ')))
    c = _CANON.search(html)
    h = _HREF.search(c.group(0)) if c else None
    if not h:
        og = _OG.search(html)
        h = _CONTENT.search(og.group(0)) if og else None
    if h:
        out['url'] = trim(decode_entities(h.group(1)))
    return out


_H_COMMENT = jre(r'<!--[\s\S]*?-->')
_H_DROP = jre(r'<(script|style|noscript|svg|template|head|nav|footer)\b[\s\S]*?<\/\1\s*>', 'i')
_H_CELL = jre(r'<(td|th)\b[^>]*>', 'i')
_H_BR = jre(r'<br\s*\/?>', 'i')
_H_LI = jre(r'<li\b[^>]*>', 'i')
_H_DT_DD = jre(r':?\s*<\/dt>\s*<dd\b[^>]*>', 'i')
_H_BLOCK = jre(r'<\/?(p|div|tr|h[1-6]|ul|ol|li|table|section|article|header|main|aside|dl|dt|dd|blockquote|form|fieldset|caption|figure|figcaption)\b[^>]*>', 'i')


def html_to_text(html: Any) -> str:
    s = jstr(html)
    s = sub(_H_COMMENT, s, ' ')
    s = sub(_H_DROP, s, ' ')
    s = sub(_H_CELL, s, ' | ')
    s = sub(_H_BR, s, '\n')
    s = sub(_H_LI, s, '\n- ')
    # a definition list reads as "Label: value" on one line
    s = sub(_H_DT_DD, s, ': ')
    s = sub(_H_BLOCK, s, '\n')
    s = sub(_TAG, s, ' ')
    return decode_entities(s)


JUNK_LINE = jre(r'^(skip to (main )?content|menu|search|home|close|back to top|share( this page)?|print|accept( all)?( cookies)?|reject( all)?|cookie settings|we use cookies.*|log ?in|sign ?in|apply now|open days?|contact us|breadcrumb.*|\|)$', 'i')
_C_BOM = jre(r'^\ufeff')
_C_CRLF = jre(r'\r\n?')
_C_SQ = jre(r'[\u2018\u2019\u2032]')
_C_DQ = jre(r'[\u201c\u201d\u2033]')
_C_DASH = jre(r'[\u2013\u2012\u2015\u2212]')
_C_LONG_DASH = jre(r'\u2014')
_C_ELLIPSIS = jre(r'\u2026')
_C_SPACES = jre(r'[\u00a0\u2009\u202f\u2007]')
_C_INVISIBLE = jre(r'[\u200b\u00ad]')
_C_TABS = jre(r'\t+')
_C_HASHES = jre(r'^\s*#{1,6}\s+')
_C_MARKS = jre(r'\*\*|__|`')
_C_LEAD_BAR = jre(r'^(\|\s*)+')
_C_TAIL_BAR = jre(r'(\s*\|)+$')


_C_RULE_ROW = jre(r'^[\s|:\-]+$')  # a Markdown table's |---|:---| line


def clean_text(raw: Any) -> str:
    s = sub(_C_CRLF, sub(_C_BOM, to_js(_text(raw)), '', True), '\n')
    s = sub(_C_DQ, sub(_C_SQ, s, "'"), '"')
    s = sub(_C_ELLIPSIS, sub(_C_LONG_DASH, sub(_C_DASH, s, '-'), '-'), '...')
    s = sub(_C_INVISIBLE, sub(_C_SPACES, s, ' '), '')
    out: List[str] = []
    for line in s.split('\n'):
        l = squash(sub(_C_MARKS, sub(_C_HASHES, sub(_C_TABS, line, ' | '), '', True), ''))
        l = squash(sub(_C_TAIL_BAR, sub(_C_LEAD_BAR, l, '', True), '', True))
        if not l:
            if out and out[-1] != '':
                out.append('')
            continue
        if test(JUNK_LINE, l) or test(_C_RULE_ROW, l):
            continue
        out.append(l)
    while out and out[-1] == '':
        out.pop()
    return '\n'.join(unwrap_lines(out))


_U_END = jre(r'[.:;!?)"]$')
_U_PREV_END = jre(r'[.:;!?]$')
_U_PAGE_NUMBER = jre(r'^\d{1,3}$')
_U_HYPHEN_END = jre(r'[a-z]-$')
_U_LOWER_START = jre(r'^[a-z]')


RUN_ON_END = jre(r'(?:-|\b(?:of|the|a|an|and|or|to|for|by|on|in|at|with|from|is|are|be|must|may|will|should|can|until|than|as|their|your|our|its|that|which|who|per|including|no|not))$', 'i')
_U_CARRIES_ON = jre(r'^[a-z0-9(\u00a3$\u20ac]')


def joins_next(prev: str, cur: str) -> bool:
    return (len(prev) >= 45 and not test(_U_PREV_END, prev) and ' | ' not in prev and ' | ' not in cur and not test(_DASH_ITEM, cur)
            and (test(_U_CARRIES_ON, cur) or test(RUN_ON_END, prev)))


def unwrap_lines(lines: List[str]) -> List[str]:
    """Text copied out of a PDF breaks lines mid-sentence ("by 12 noon on Friday" / "26 February 2027").
    Only when most long lines run on without end punctuation are lines joined back together."""
    # a hard-wrapped document has several lines that carry straight on in lower case
    long_lines = run_on = lower_next = 0
    for i in range(len(lines) - 1):
        l = lines[i]
        if len(l) < 45 or ' | ' in l:
            continue
        long_lines += 1
        if not test(_U_END, l) and lines[i + 1]:
            run_on += 1
        if not test(_U_END, l) and test(_U_LOWER_START, lines[i + 1] or ''):
            lower_next += 1
    if run_on < 4 or run_on < long_lines * 0.4 or lower_next < 3:
        return lines
    out: List[str] = []
    for cur in lines:
        if test(_U_PAGE_NUMBER, cur):
            continue  # page numbers
        prev = out[-1] if out else ''
        if prev and cur and joins_next(prev, cur):
            out[-1] = prev[:-1] + cur if test(_U_HYPHEN_END, prev) and test(_U_LOWER_START, cur) else prev + ' ' + cur
        else:
            out.append(cur)
    return out


# ------------------------------------------------------------------ other file formats
def utf8_decode(data) -> str:
    """UTF-8 bytes to text, replacing broken sequences with U+FFFD."""
    out, i, n = [], 0, len(data)
    while i < n:
        b = data[i]
        if b < 0x80:
            cp, need = b, 0
        elif 0xc2 <= b < 0xe0:
            cp, need = b & 0x1f, 1
        elif 0xe0 <= b < 0xf0:
            cp, need = b & 0x0f, 2
        elif 0xf0 <= b < 0xf5:
            cp, need = b & 0x07, 3
        else:
            out.append('\ufffd')
            i += 1
            continue
        ok = True
        for k in range(1, need + 1):
            c = data[i + k] if i + k < n else None
            if c is None or (c & 0xc0) != 0x80:
                ok = False
                break
            cp = (cp << 6) | (c & 0x3f)
        if not ok or (need == 2 and cp < 0x800) or (need == 3 and (cp < 0x10000 or cp > 0x10ffff)) or 0xd800 <= cp <= 0xdfff:
            out.append('\ufffd')
            i += 1
            continue
        out.append(chr(0xd800 + ((cp - 0x10000) >> 10)) + chr(0xdc00 + ((cp - 0x10000) & 0x3ff)) if cp > 0xffff else chr(cp))
        i += need + 1
    return ''.join(out)


_QP_SOFT_BREAK = jre(r'=\r?\n')
_HEX_PAIR = jre(r'^[0-9A-Fa-f]{2}$')


def quoted_printable_bytes(s: Any) -> List[int]:
    t = sub(_QP_SOFT_BREAK, jstr(s), '')
    out: List[int] = []
    i, n = 0, len(t)
    while i < n:
        if t[i] == '=' and test(_HEX_PAIR, t[i + 1:i + 3]):
            out.append(int(t[i + 1:i + 3], 16))
            i += 3
            continue
        out += utf8_bytes(t[i])
        i += 1
    return out


_B64_JUNK = jre(r'[^A-Za-z0-9+/]')


def base64_bytes(s: Any) -> List[int]:
    t = sub(_B64_JUNK, jstr(s), '')
    out: List[int] = []
    i, n = 0, len(t)
    while i + 1 < n:
        v = (B64.index(t[i]) << 18) | (B64.index(t[i + 1]) << 12) | ((B64.index(t[i + 2]) if i + 2 < n else 0) << 6) | (B64.index(t[i + 3]) if i + 3 < n else 0)
        out.append((v >> 16) & 255)
        if i + 2 < n:
            out.append((v >> 8) & 255)
        if i + 3 < n:
            out.append(v & 255)
        i += 4
    return out


_MHTML_URL = jre(r'^(?:Snapshot-Content-Location|Content-Location):\s*(https?:\/\/\S+)', 'im')
_MHTML_MIME = jre(r'MIME-Version:', 'i')
_MHTML_RELATED = jre(r'multipart\/related', 'i')
_MHTML_BOUNDARY = jre(r'boundary="?([^"\n;]+)"?', 'i')
_MHTML_HTML = jre(r'Content-Type:\s*text\/html', 'i')
_MHTML_ENCODING = jre(r'Content-Transfer-Encoding:\s*([\w-]+)', 'i')
_QP = jre(r'quoted-printable', 'i')
_BASE64 = jre(r'base64', 'i')


def mhtml_url(s: Any) -> str:
    m = _MHTML_URL.search(jstr(s)[:4000])
    return m.group(1) if m else ''


def looks_like_mhtml(s: Any) -> bool:
    head = jstr(s)[:3000]
    return test(_MHTML_MIME, head) and test(_MHTML_RELATED, head)


def mhtml_to_html(text: Any) -> Optional[str]:
    """A page saved by Chrome or Edge as "Webpage, single file" (.mhtml): returns its HTML."""
    s = to_js(jstr(text)).replace('\r\n', '\n')
    bm = _MHTML_BOUNDARY.search(s[:4000])
    if not bm:
        return None
    for part in s.split('--' + trim(bm.group(1)))[1:]:
        split = part.find('\n\n')
        if split < 0:
            continue
        head, body = part[:split], part[split + 2:]
        if not test(_MHTML_HTML, head):
            continue
        em = _MHTML_ENCODING.search(head)
        enc = em.group(1) if em else ''
        if test(_QP, enc):
            return utf8_decode(quoted_printable_bytes(body))
        if test(_BASE64, enc):
            return utf8_decode(base64_bytes(body))
        return body
    return None


_DX_TAB = jre(r'<w:tab\/>')
_DX_BREAK = jre(r'<w:(?:br|cr)\b[^>]*\/>')
_DX_PARA_END = jre(r'<\/w:p>')
_DX_DELETED = jre(r'<w:delText[^>]*>[\s\S]*?<\/w:delText>')
_DX_LINE_END_SPACE = jre(r'[ \t]+$')
_DX_BLANKS = jre(r'\n{3,}')


def docx_xml_to_text(xml: Any) -> str:
    """word/document.xml from a .docx: paragraphs become lines."""
    s = sub(_DX_PARA_END, sub(_DX_BREAK, sub(_DX_TAB, to_js(jstr(xml)), '\t'), '\n'), '\n')
    s = decode_entities(sub(_TAG, sub(_DX_DELETED, s, ''), ''))
    s = sub(_DX_BLANKS, '\n'.join(sub(_DX_LINE_END_SPACE, l, '') for l in s.split('\n')), '\n\n')
    return s.strip(WS) + '\n'


_ICS_UNFOLD = jre(r'\n[ \t]')
_ICS_STAMP = jre(r'^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})\d{2}(Z)?)?')
_ICS_DTEND_LINE = jre(r'^DTEND[^\n]*$', 'm')
_ICS_ALL_DAY = jre(r'VALUE=DATE(?!-TIME)')
_ICS_NEWLINE = jre(r'\\n', 'i')
_ICS_EXAM = jre(r'exam|assessment|test|viva|presentation|deadline|submission|coursework', 'i')


def busy_from_ics(text: Any, zone: Optional[str] = None) -> dict:
    """Exam timetables and other calendars (.ics) become busy periods; times in UTC are read in zone."""
    s = sub(_ICS_UNFOLD, sub(_C_CRLF, to_js(jstr(text)) if truthy(text) else '', '\n'), '')
    events = []
    for b in s.split('BEGIN:VEVENT')[1:]:
        b = b.split('END:VEVENT')[0]

        def get(k, b=b):
            m = jre('^' + k + r'(?:;[^:\n]*)?:(.*)$', 'm').search(b)
            return trim(m.group(1)) if m else ''
        def day_of(v):
            # times in UTC ("...T183000Z") are moved into your own time zone before taking the day
            m = _ICS_STAMP.search(v)
            if not m:
                return None
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if m.group(6) and truthy(zone):
                l = utc_to_local(zone, date_utc(y, mo - 1, d, int(m.group(4)), int(m.group(5))))
                return l['y'], l['m'], l['d']
            return y, mo, d
        st = day_of(get('DTSTART'))
        if not st:
            continue
        en = day_of(get('DTEND')) or st
        start, end = day_number(*st), day_number(*en)
        end_line = _ICS_DTEND_LINE.search(b)
        if test(_ICS_ALL_DAY, end_line.group(0) if end_line else '') and end > start:
            end -= 1
        if end < start:
            end = start
        summary = sub(_ICS_NEWLINE, get('SUMMARY').replace('\\,', ',').replace('\\;', ';'), ' ').replace('\\\\', '\\')
        events.append({'from': start, 'to': end, 'summary': summary})
    exams = [e for e in events if test(_ICS_EXAM, e['summary'])]
    use = sorted(exams or events, key=lambda e: (e['from'], e['to']))
    periods: List[dict] = []
    for e in use:
        last = periods[-1] if periods else None
        if last and e['from'] <= last['to'] + 3:
            last['to'] = max(last['to'], e['to'])
            last['n'] += 1
        else:
            periods.append({'from': e['from'], 'to': e['to'], 'n': 1, 'first': e['summary']})

    def period(p):
        f, t = from_day_number(p['from']), from_day_number(p['to'])
        label = ('Exams' if exams else 'Busy') + ' (' + jstr(p['n']) + ')' if p['n'] > 1 else (p['first'] or 'Busy')[:40]
        return {'from': iso_date(f['y'], f['m'], f['d']), 'to': iso_date(t['y'], t['m'], t['d']), 'label': label}
    return {'events': len(events), 'used': len(use), 'examsOnly': len(exams) > 0, 'periods': [period(p) for p in periods]}


# Split into segments (sentences, list items or table rows), each with the
# nearest heading above it for context.
ABBREV = jre(r'\b(e\.g|i\.e|etc|approx|incl|excl|max|min|no|dr|prof|mr|mrs|ms|st|vs|cf|fig|dept|univ|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec|a\.m|p\.m)\.$', 'i')
_SENT_END = jre(r'''[.!?](?=\s+["'(\[]?[A-Z0-9])''')
_DIGIT_DOT_END = jre(r'\d\.$')
_LEAD_DIGIT = jre(r'^\s*\d')


def split_sentences(line: str) -> List[str]:
    parts, start = [], 0
    for m in _SENT_END.finditer(line):
        end = m.start() + 1
        chunk = line[start:end]
        if test(ABBREV, chunk):
            continue
        if test(_DIGIT_DOT_END, chunk) and test(_LEAD_DIGIT, line[end:]):
            continue
        parts.append(trim(chunk))
        start = end
    rest = trim(line[start:])
    if rest:
        parts.append(rest)
    return parts


_HEAD_END = jre(r'[.;,]$')
_YEARISH = jre(r'\d{4}')
_DASH_ITEM = jre(r'^- ')
_COLON_TEXT = jre(r':\s*\S')


_ACADEMIC_YEAR = jre(r'\b(?:19|20)\d\d(?:[\/-]\d{2,4})?\b')


def is_heading(line: str) -> bool:
    # "Fees 2027/28" is a heading; "15 January 2027" is not
    return (len(line) <= 80 and not test(_HEAD_END, line) and not test(_YEARISH, sub(_ACADEMIC_YEAR, line, '')) and len(line.split(' ')) <= 10 and not test(_DASH_ITEM, line)
            and not find_dates(line))


_THREE_DIGITS = jre(r'\d{3,}')


def cells_of(line: str) -> List[str]:
    """The cells of a table row (cleaned rows join cells with ' | ')."""
    return [trim(c) for c in line.split(' | ')]


def segment(text: str) -> List[dict]:
    """Sentences with the heading above them. A table row is one segment that remembers the
    table's header cells, so a date in an "Offers released" column is read as a decision."""
    segs: List[dict] = []
    heading, heading_age = '', 99
    columns: Optional[List[str]] = None
    in_table = False
    for i, line in enumerate(text.split('\n')):
        if not line:
            heading_age += 1
            continue
        is_row = ' | ' in line
        if not is_row:
            columns, in_table = None, False
        # only a table's first row can be its header: in a two-column list of facts
        # ("References | Two academic references") later rows are values, not headers
        first = is_row and not in_table
        if is_row:
            in_table = True
        if first and not find_dates(line) and not test(_THREE_DIGITS, line) and all(len(c) <= 60 for c in cells_of(line)):
            columns = cells_of(line)
            segs.append({'text': line, 'heading': '', 'line': i, 'isHeading': True})
            continue
        if is_heading(line) and not test(_COLON_TEXT, line) and not is_row:
            heading, heading_age = line, 0
            segs.append({'text': line, 'heading': '', 'line': i, 'isHeading': True})
            continue
        for part in ([line] if is_row else split_sentences(sub(_DASH_ITEM, line, '', True))):
            segs.append({'text': part, 'heading': heading if heading_age <= 8 else '', 'line': i, 'isHeading': False, 'columns': columns if is_row else None})
        heading_age += 1
    return segs


def column_at(seg: dict, index: int) -> str:
    """The header of the table column that position index of a row segment falls in ('' outside a table)."""
    cols = seg.get('columns')
    if not cols:
        return ''
    n = len(seg['text'][:index].split(' | ')) - 1
    # a header row with an empty first cell loses it when cleaned: line the columns up from the right
    off = len(seg['text'].split(' | ')) - len(cols)
    k = n - _max(0, off)
    return (cols[k] or '') if 0 <= k < len(cols) else ''


# ------------------------------------------------------------------ dates and times in prose
MON_RE = 'jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?'
MONTH_INDEX = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12}


def month_num(s: str) -> Optional[int]:
    return MONTH_INDEX.get(lower(s)[:3]) or None


def full_year(s: Optional[str]):
    if s is None or s == '':
        return None
    n = parse_int(s)
    return 2000 + n if n < 100 else n


_D_DMY = jre(r'\b(\d{1,2})(?:st|nd|rd|th)?(?:\s*(?:-|to|and)\s*(\d{1,2})(?:st|nd|rd|th)?)?(?:\s+of)?\s+(' + MON_RE + r')\.?(?:,?\s+(\d{4}))?(?![a-z])', 'i')
_D_NTH = jre(r'\b(first|second|third|fourth|last|1st|2nd|3rd|4th)\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s+(?:in|of)\s+(' + MON_RE + r')\.?(?:,?\s+(\d{4}))?\b', 'i')
_D_REPEATING = jre(r'\b(?:every|each|alternate|on)\s*$', 'i')
_NTH_WORD = {'first': 1, '1st': 1, 'second': 2, '2nd': 2, 'third': 3, '3rd': 3, 'fourth': 4, '4th': 4, 'last': -1}


def nth_weekday(y, m, nth, wd):
    if nth == -1:
        last = days_in_month(y, m)
        return last - ((weekday(y, m, last) - wd + 7) % 7)
    return 1 + ((wd - weekday(y, m, 1) + 7) % 7) + (nth - 1) * 7


_D_MDY = jre(r'\b(' + MON_RE + r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*-\s*(\d{1,2})(?:st|nd|rd|th)?)?(?:,?\s+(\d{4}))?\b(?![:.]\d)', 'i')
_D_ISO = jre(r'\b(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?\b')
_D_NUM = jre(r'\b(\d{1,2})([\/.\-])(\d{1,2})\2(\d{4}|\d{2})\b')


_D_LABEL_BEFORE = jre(r'(?:trimester|semester|term|round|stage|phase|intake|part|year|module|unit|level|band|section|step|option|block|group|wave)\s*$', 'i')


def find_dates(text: str, opts: Optional[dict] = None) -> List[dict]:
    """Raw date matches: {start, end, y|None, m, d, text, form}."""
    opts = opts or {}
    found: List[dict] = []
    for m in _D_DMY.finditer(text):
        g = m.group
        if g(3) in ('may', 'mar'):
            continue
        yy, mo = full_year(g(4)), month_num(g(3))
        tail = ' ' + g(4) if g(4) else ''
        if g(2):
            off = m.start() + g(0).find(g(2), len(g(1)))
            # "Trimester 1 and 15 June", "Round 2 - 9 March": the first number belongs to a label
            if not test(_D_LABEL_BEFORE, text[_max(0, m.start() - 12):m.start()]):
                found.append({'start': m.start(), 'end': m.start() + len(g(1)), 'y': yy, 'm': mo, 'd': int(g(1)), 'text': g(1) + ' ' + g(3) + tail, 'form': 'dmy'})
            found.append({'start': off, 'end': m.end(), 'y': yy, 'm': mo, 'd': int(g(2)), 'text': g(2) + ' ' + g(3) + tail, 'form': 'dmy'})
        else:
            found.append({'start': m.start(), 'end': m.end(), 'y': yy, 'm': mo, 'd': int(g(1)), 'text': g(0), 'form': 'dmy'})
    for m in _D_MDY.finditer(text):
        g = m.group
        if g(1) in ('may', 'mar'):
            continue
        y2, mo2 = full_year(g(4)), month_num(g(1))
        if g(3):
            found.append({'start': m.start(), 'end': m.start() + len(g(1)) + 1 + len(g(2)) + 1, 'y': y2, 'm': mo2, 'd': int(g(2)), 'text': g(1) + ' ' + g(2), 'form': 'mdy'})
            found.append({'start': m.start(), 'end': m.end(), 'y': y2, 'm': mo2, 'd': int(g(3)), 'text': g(0), 'form': 'mdy'})
        else:
            found.append({'start': m.start(), 'end': m.end(), 'y': y2, 'm': mo2, 'd': int(g(2)), 'text': g(0), 'form': 'mdy'})
    # "the first Friday in February (2027)"
    for m in _D_NTH.finditer(text):
        if test(_D_REPEATING, text[_max(0, m.start() - 12):m.start()]):
            continue  # "every first Monday in March" repeats
        g = m.group
        nth = _NTH_WORD[lower(g(1))]
        wd = [lower(x) for x in DOW].index(lower(g(2)))
        y_n, mo_n = full_year(g(4)), month_num(g(3))
        found.append({'start': m.start(), 'end': m.end(), 'y': y_n, 'm': mo_n, 'd': nth_weekday(y_n, mo_n, nth, wd) if y_n else 1, 'nth': nth, 'wd': wd, 'text': g(0), 'form': 'nth'})
    for m in _D_ISO.finditer(text):
        g = m.group
        found.append({'start': m.start(), 'end': m.end(), 'y': int(g(1)), 'm': int(g(2)), 'd': int(g(3)), 'text': g(0), 'form': 'iso', 'time': g(4) + ':' + g(5) if g(4) else None})
    for m in _D_NUM.finditer(text):
        g = m.group
        a, b = int(g(1)), int(g(3))
        dd, mm, form = a, b, 'numeric-uk'
        if b > 12 and a <= 12:
            dd, mm, form = b, a, 'numeric-us'
        elif a <= 12 and b <= 12 and truthy(opts.get('usDates')):
            dd, mm, form = b, a, 'numeric-us'
        elif a <= 12 and b <= 12 and a != b:
            form = 'numeric-ambiguous'
        found.append({'start': m.start(), 'end': m.end(), 'y': full_year(g(4)), 'm': mm, 'd': dd, 'text': g(0), 'form': form})
    found.sort(key=lambda f: (f['start'], -(f['end'] - f['start'])))
    out, last_end = [], -1
    for f in found:
        if f['start'] < last_end:
            continue
        if not f['m'] or f['d'] < 1 or f['d'] > 31:
            continue
        out.append(f)
        last_end = f['end']
    return out


def infer_years(dates: List[dict], as_of_local: dict) -> List[dict]:
    seg_year = None
    for i in range(len(dates) - 1, -1, -1):
        if dates[i]['y']:
            seg_year = dates[i]['y']
        elif seg_year:
            dates[i]['y'] = seg_year
            dates[i]['yearFrom'] = 'sentence'
            nxt = dates[i + 1] if i + 1 < len(dates) else None
            if nxt and nxt['y'] and day_number(dates[i]['y'], dates[i]['m'], min(dates[i]['d'], 28)) > day_number(nxt['y'], nxt['m'], min(nxt['d'], 28)):
                dates[i]['y'] -= 1
    for d in dates:
        if d['y']:
            continue
        y = as_of_local['y']
        if day_number(y, d['m'], min(d['d'], 28)) < day_number(as_of_local['y'], as_of_local['m'], as_of_local['d']) - 120:
            y += 1
        d['y'] = y
        d['yearFrom'] = 'guess'
    for x in dates:
        if x.get('nth') is not None and x['y']:
            x['d'] = nth_weekday(x['y'], x['m'], x['nth'], x['wd'])
    return dates


_T_NOON = jre(r'\b(?:12(?:[:.]00)?\s*)?(noon|midday)\b', 'i')
_T_MIDNIGHT = jre(r'\b(?:12(?:[:.]00)?\s*(?:a\.?m\.?\s*)?)?midnight\b', 'i')
_T_AMPM = jre(r'\b(\d{1,2})(?:[:.](\d{2}))?\s*([ap])\.?\s?m\b\.?', 'i')
_T_24 = jre(r'(^|[^\d\u00a3$\u20ac.,\/])([01]?\d|2[0-3])[:.h]([0-5]\d)\b(?!\s*(?:%|\/|words|characters|pages))')


def find_time(text: str) -> Optional[dict]:
    """A time of day near a date: {h, mi, note} (the earliest one in the text)."""
    best: List[Optional[dict]] = [None]

    def consider(idx, h, mi, note=''):
        if best[0] is None or idx < best[0]['idx']:
            best[0] = {'idx': idx, 'h': h, 'mi': mi, 'note': note or ''}
    for m in _T_NOON.finditer(text):
        consider(m.start(), 12, 0, '')
    for m in _T_MIDNIGHT.finditer(text):
        consider(m.start(), 23, 59, 'midnight read as the end of that day')
    for m in _T_AMPM.finditer(text):
        h = int(m.group(1))
        if h < 1 or h > 12:
            continue
        pm = lower(m.group(3)) == 'p'
        if h == 12:
            h = 12 if pm else 0
        elif pm:
            h += 12
        consider(m.start(), h, int(m.group(2)) if m.group(2) else 0, '')
    for m in _T_24.finditer(text):
        consider(m.start() + len(m.group(1)), int(m.group(2)), int(m.group(3)), '')
    return best[0]


ZONE_PATTERNS = [(jre(src, fl), zid) for src, fl, zid in [
    (r'\b(?:GMT|UTC)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?\b', '', 'fixed'),
    (r'\b(?:UK|British|London) time\b', 'i', 'Europe/London'),
    (r'\bBST\b', '', 'Europe/London'),
    (r'\bIrish time\b|\bDublin time\b', 'i', 'Europe/Dublin'),
    (r'\bSwiss time\b|\bZurich time\b', 'i', 'Europe/Zurich'),
    (r'\b(?:Prague|Czech) time\b', 'i', 'Europe/Prague'),
    (r'\b(?:Berlin|German) time\b', 'i', 'Europe/Berlin'),
    (r'\b(?:Amsterdam|Dutch) time\b', 'i', 'Europe/Amsterdam'),
    (r'\bCE[S]?T\b|Central European(?: Summer| Standard)? Time|\b(?:Paris|Brussels|Madrid|Rome|Vienna|Warsaw|Stockholm|Copenhagen) time\b', 'i', 'Europe/Paris'),
    (r'\bEE[S]?T\b|Eastern European(?: Summer)? Time|\bHelsinki time\b', 'i', 'Europe/Helsinki'),
    (r'\bSGT\b|\bSingapore (?:standard )?time\b', 'i', 'Asia/Singapore'),
    (r'\bHKT\b|\bHong Kong time\b', 'i', 'Asia/Hong_Kong'),
    (r'\bChina (?:standard )?time\b|\bBeijing time\b', 'i', 'Asia/Shanghai'),
    (r'\bJST\b|\bJapan(?:ese)? (?:standard )?time\b', 'i', 'Asia/Tokyo'),
    (r'\bKST\b|\bKorea(?:n)? (?:standard )?time\b', 'i', 'Asia/Seoul'),
    (r'\bIndia(?:n)? (?:standard )?time\b', 'i', 'Asia/Kolkata'),
    (r'\bIST\b', '', 'IST'),
    (r'\bGulf (?:standard )?time\b|\b(?:Dubai|UAE) time\b', 'i', 'Asia/Dubai'),
    (r'\bAE[DS]T\b|\bAustralian Eastern\b|\b(?:Sydney|Melbourne|Canberra) time\b', 'i', 'Australia/Sydney'),
    (r'\bNZ[DS]T\b|\bNew Zealand time\b', 'i', 'Pacific/Auckland'),
    (r'\bAoE\b|\bAnywhere on Earth\b', 'i', 'AoE'),
    (r'\bE[SD]?T\b|\b[Ee]astern (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bNew York time\b|(?:\b|(?<=\d))[ap]\.?m\.? Eastern\b|\(Eastern\b', '', 'America/New_York'),
    (r'\bC[SD]T\b|\b[Cc]entral (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bChicago time\b|(?:\b|(?<=\d))[ap]\.?m\.? Central\b(?! Europe)', '', 'America/Chicago'),
    (r'\bM[SD]T\b|\b[Mm]ountain (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b', '', 'America/Denver'),
    (r'\bP[SD]?T\b|\b[Pp]acific (?:[Ss]tandard |[Dd]aylight )?[Tt]ime\b|\bCalifornia time\b|(?:\b|(?<=\d))[ap]\.?m\.? Pacific\b', '', 'America/Los_Angeles'),
    (r'\bUTC\b(?!\s*[+-]\s*\d)|\bZulu\b', '', 'UTC'),
    (r'\bGMT\b(?!\s*[+-]\s*\d)|\bGreenwich Mean Time\b', 'i', 'GMT')]]


_IRISH = jre(r'\bIreland\b|\bIrish\b|\bDublin\b|\bGalway\b|\bCork\b|\bLimerick\b')
_INDIA = jre(r'\bIndia\b')


def irish_page(text: str) -> bool:
    """IST is Irish Standard Time on an Irish page and India Standard Time anywhere else."""
    return test(_IRISH, text) and not test(_INDIA, text)


def find_zone(text: str, hint: Optional[dict] = None) -> Optional[dict]:
    best = None
    for rx, zid in ZONE_PATTERNS:
        m = rx.search(text)
        if not m:
            continue
        if zid == 'IST':
            zid = 'Europe/Dublin' if hint and truthy(hint.get('irish')) else 'Asia/Kolkata'
        if zid == 'fixed':
            if not best:
                best = {'zone': fixed_zone_id(m.group(1), m.group(2), m.group(3)), 'text': m.group(0), 'index': m.start(), 'fixed': True}
            continue
        # a named zone beats a bare offset found earlier ("Singapore time, GMT+8")
        if not best or best['fixed'] or m.start() < best['index']:
            best = {'zone': zid, 'text': m.group(0), 'index': m.start(), 'fixed': False}
    return best


# ------------------------------------------------------------------ classifying a date by its words
CAT_RE = {
    'funding': jre(r'scholarship|bursar|funding|studentship|stipend|\bgrants?\b|fellowships?|assistantships?|financial (?:aid|support)|\bawards?\b|stipendi', 'i'),
    'reference': jre(r'\breferees?\b|\breferences?\b|recommend(?:ation|er)s?|referee reports?', 'i'),
    'deposit': jre(r'\bdeposit\b|accept (?:your|the|an) offer|confirm (?:your )?place|respond to (?:your|the) offer|secure (?:your|a) place', 'i'),
    'interview': jre(r'interview', 'i'),
    'decision': jre(r'decisions?\b|released by|announced|offers? (?:released|sent|made|issued)|notif|outcome|hear back|be informed|offers? (?:will be|are) (?:made|released|sent)|results? (?:will be|are) (?:released|published)', 'i'),
    'open': jre(r'\b(?:applications?|portal|system)\s+(?:will\s+)?(?:open|opens|re-?opens)\b(?!\s+until)|\bopens? on\b|\bopen from\b|\bfrom\b(?=[^.]*\bto\b)', 'i'),
    'deadline': jre(r'deadline|closing date|bewerbungsschluss|bewerbungsfrist|\bclos(?:e|es|ed|ing)\b|apply by|applications? (?:must|should) (?:be|reach)|submit(?:ted)?\b[^.]{0,40}\bby\b|\bby\b\s*$|last (?:date|day)|\bdue\b|cut-?off|no later than|(?:open|accepted|received|runs?|apply)\s+until\b|\bround\b|\bstage \d', 'i'),
    'start': jre(r'\bstarts?\b|\bbegins?\b|commenc|induction|welcome week|orientation|teaching begins|\bintake\b|start date', 'i'),
}
CAT_ORDER = ['funding', 'reference', 'deposit', 'interview', 'decision', 'open', 'deadline', 'start']
ROUND_WORD = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'first': 1, 'second': 2, 'third': 3, 'fourth': 4, 'i': 1, 'ii': 2, 'iii': 3, 'iv': 4}


_C_COURSE_STARTS = jre(r'\b(?:programme|course|teaching|classes|term)\s+(?:starts?|begins?)\b', 'i')


def classify(before: str, after: str, seg: str, heading: str) -> dict:
    scores = {}
    for c in CAT_ORDER:
        r = CAT_RE[c]
        scores[c] = (3 if test(r, before) else 0) + (2 if test(r, after) else 0) + (1 if test(r, seg) else 0) + (1 if heading and test(r, heading) else 0)
    # Words right before the date decide first ("deposit of $500 by", "Decisions are released by"),
    # but only for the specific kinds of date; otherwise the highest score wins.
    best, best_score = 'other', 0
    for c in CAT_ORDER:
        if c == 'deadline':
            continue
        if test(CAT_RE[c], before) and scores[c] > best_score:
            best, best_score = c, scores[c]
    # "the final deadline for September 2027 start: 31 March" is a deadline, not a start date
    if best == 'start' and test(CAT_RE['deadline'], before) and not test(_C_COURSE_STARTS, before):
        best = 'deadline'
    if best != 'other':
        return {'category': best, 'scores': scores}
    for c in CAT_ORDER:
        if scores[c] > best_score:
            best, best_score = c, scores[c]
    return {'category': best, 'scores': scores}


_ROUND_A = jre(r'\b(?:round|stage|phase|wave)\s*(\d|one|two|three|four|five|i{1,3}|iv)\b', 'i')
_ROUND_B = jre(r'\b(first|second|third|fourth)\s+(?:round|deadline|stage)\b', 'i')
_ROUND_C = jre(r'\b(early|priority|regular|final|late|main|standard|general|clearing)\s+(?:deadline|round|decision|application|consideration)\b', 'i')
_DIGIT = jre(r'\d')


def round_of(text: str) -> Optional[dict]:
    m = _ROUND_A.search(text)
    if m:
        n = parse_int(m.group(1)) if test(_DIGIT, m.group(1)) else ROUND_WORD.get(lower(m.group(1)))
        return {'n': n, 'label': 'Round ' + jstr(n)}
    m = _ROUND_B.search(text)
    if m:
        n2 = ROUND_WORD.get(lower(m.group(1)))
        return {'n': n2, 'label': 'Round ' + jstr(n2)}
    m = _ROUND_C.search(text)
    if m:
        w = lower(m.group(1))
        return {'n': 1 if w in ('early', 'priority') else None, 'label': w[:1].upper() + w[1:]}
    return None


_AUD_INTL = jre(r'\binternational\b|\boverseas\b|non-eu\b|nicht-eu\b|non-uk\b|outside the (?:uk|eu|eea)|visa', 'i')
_AUD_HOME = jre(r'\bhome\b(?! page)|\buk (?:applicants|students|residents)\b|(?<!non-)\beu(?:\/eea)? (?:applicants|students)\b|\(eu(?:\/(?:eea|ewr))?\)|\bdomestic\b|\blocal (?:applicants|students)\b|\bcitizens\b|permanent residents?|\bnationals\b|settled status', 'i')


_COL_HOME = jre(r'^\s*(?:EU(?:\/EEA)?|EEA|EU\/EWR|UK|home|domestic)\b', 'i')
_CLAUSE_END = jre(r'[;.]')


def col_audience(h: str) -> str:
    """Who a table column is for: as audience_of, and a header starting EU, EEA, UK, home or domestic is home."""
    a = audience_of(h)
    if a != 'all':
        return a
    return 'home' if test(_COL_HOME, h) else 'all'


def audience_of(text: str) -> str:
    intl, home = test(_AUD_INTL, text), test(_AUD_HOME, text)
    if intl and not home:
        return 'international'
    if home and not intl:
        return 'home'
    return 'all'


# ------------------------------------------------------------------ reading a programme page
def _doc(key, label, src, flags, tailored):
    return {'key': key, 'label': label, 're': jre(src, flags), 'tailored': tailored}


DOC_TYPES = [
    _doc('cv', 'CV', r'\b(?:cv|c\.v\.|curriculum vitae|r[e\u00e9]sum[e\u00e9])(?![a-z])', 'i', False),
    _doc('transcript', 'Transcripts', r'\btranscripts?\b|\bacademic records?\b|\bmark ?sheets?\b', 'i', False),
    _doc('certificate', 'Degree certificate', r'degree certificates?|graduation certificates?|\bdiplomas?\b(?! supplement)', 'i', False),
    _doc('statement', 'Statement', r'personal statement|statement of purpose|statement of intent|statement of interest|letter of intent|motivation(?:al)? (?:letter|statement)|letter of motivation|statement of motivation|supporting statement|cover(?:ing)? letter|admissions essay|personal essay|essay questions?', 'i', True),
    _doc('proposal', 'Research proposal', r'research proposal|research statement', 'i', True),
    _doc('writing', 'Writing sample', r'writing sample|sample of (?:your )?(?:academic )?writing|piece of written work|an essay of', 'i', True),
    _doc('portfolio', 'Portfolio', r'\bportfolio\b', 'i', True),
    _doc('video', 'Video', r'video (?:essay|statement|introduction|interview|response|questions?)|recorded video', 'i', True),
    _doc('gre', 'GRE', r'\bGRE\b', '', False),
    _doc('gmat', 'GMAT', r'\bGMAT\b', '', False),
    _doc('passport', 'Passport copy', r'\bpassport\b', 'i', False),
]
DOC_BY_KEY = {d['key']: d for d in DOC_TYPES}

LIMIT_RE = jre(r'(no more than|not (?:to )?exceed(?:ing)?|maximum of|max(?:imum)?\.?|up to|limit(?:ed)? (?:of|to)|at most|between|minimum of|at least)?\s*(\d{1,2},\d{3}|\d{1,5}|one|two|three|four|five|six)\s*(?:(?:-|to|and)\s*(\d{1,2},\d{3}|\d{1,5}|one|two|three|four|five|six)\s*)?(words?|characters?|chars|pages?|sides? of a4|sides?)\b(\s*\(?(?:including|incl\.?|with) spaces\)?|\s*\(?(?:excluding|excl\.?|without|not including) spaces\)?)?(\s*(?:maximum|max\.?|minimum|min\.?))?(\s*,?\s*\(?(?:double|1\.5|single)[- ]spaced\)?)?', 'i')
_L_CLOSE = jre(r'\)')
_L_DOUBLE = jre(r'double[- ]spaced', 'i')
_L_ONE_HALF = jre(r'1\.5[- ]spaced', 'i')
_EXCL_SPACES = jre(r'excl|without|not including', 'i')


def find_limits(text: str) -> List[dict]:
    out = []
    for m in LIMIT_RE.finditer(text):
        unit_word = lower(m.group(4))
        unit = 'words' if unit_word.startswith('w') else 'characters' if unit_word.startswith('c') else 'pages'
        a, b = to_number(m.group(2)), to_number(m.group(3))
        lead, tail = lower(m.group(1) or ''), lower(m.group(6) or '')
        lt = trim(m.group(0))
        # "(two pages, double-spaced)": keep the brackets balanced
        if ')' in lt and '(' not in lt:
            lt = trim(sub(_L_CLOSE, lt, ''))
        elif '(' in lt and ')' not in lt:
            lt += ')'
        lim = {'min': None, 'max': None, 'unit': unit, 'spaces': None, 'start': m.start(), 'end': m.end(), 'text': lt}
        if b is not None:
            lim['min'], lim['max'] = a, b
        elif re.search('minimum|at least', lead) or 'min' in tail:
            lim['min'] = a
        else:
            lim['max'] = a
        if unit == 'characters':
            lim['spaces'] = not test(_EXCL_SPACES, m.group(5)) if m.group(5) else True
        if lim['max'] is not None and unit == 'words' and lim['max'] < 50 and not lead and not tail:
            continue  # "2 words" in prose
        out.append(lim)
    return out


def words_per_page(limit: Any) -> int:
    """A page holds about 500 words single-spaced, 330 at one-and-a-half spacing and 250 double-spaced."""
    lt = _o(limit).get('text') if truthy(limit) else None
    t = jstr(lt) if truthy(lt) else ''
    return 250 if test(_L_DOUBLE, t) else 330 if test(_L_ONE_HALF, t) else 500


def words_equivalent(limit: Optional[dict]):
    if not limit or _o(limit).get('max') is None:
        return None
    if limit.get('unit') == 'words':
        return limit['max']
    if limit.get('unit') == 'characters':
        return js_round(limit['max'] / (5.2 if limit.get('spaces') is False else 6.2))
    return limit['max'] * words_per_page(limit)


def describe_limit(limit: Optional[dict]) -> str:
    if not limit:
        return 'no limit given'
    limit = _o(limit)
    unit = limit.get('unit')
    u = ('characters without spaces' if limit.get('spaces') is False else 'characters with spaces') if unit == 'characters' else jstr(unit)
    lo, hi = limit.get('min'), limit.get('max')
    if lo is not None and hi is not None:
        return locale_num(lo) + ' to ' + locale_num(hi) + ' ' + u
    if hi is not None:
        return 'up to ' + locale_num(hi) + ' ' + ('page' if hi == 1 and unit == 'pages' else u)
    if lo is not None:
        return 'at least ' + locale_num(lo) + ' ' + u
    return 'no limit given'


def _topic(key, label, src, words):
    return {'key': key, 'label': label, 're': jre(src, 'i'), 'words': words}


TOPICS = [
    _topic('why-programme', 'Why this programme', r'why (?:do )?you want|why you (?:have )?cho(?:sen|se)|why (?:this|our) (?:programme|program|course)|motivation for (?:the|this|our)|right fit|why [a-z ]{0,30}\bat\b|what attracts you|interest in (?:the|this) (?:programme|program|course)', ['programme', 'program', 'course', 'module', 'curriculum', 'faculty', 'cohort', 'open day', 'applied project', 'fits what i want', 'chosen', 'i have chosen', 'i chose', 'why i chose']),
    _topic('why-field', 'Why the field matters to you', r'matter to you|your interest in|motivation for studying|matters to you|why (?:study )?(?:ai|artificial intelligence|governance|analytics|management)\b|why [a-z ]{0,20} matter|why you want to study [a-z ]+', ['matter', 'because', 'fascinat', 'curious', 'drawn', 'care', 'is why i want', 'interest in', 'why i want']),
    _topic('experience', 'Relevant experience', r'experience|prepared you|background|volunteer|internship|work (?:experience|history)|relevant (?:study|work)', ['experience', 'internship', 'worked', 'project', 'volunteer', 'led', 'team', 'built', 'prepared me']),
    _topic('academic', 'Academic background', r'academic (?:background|record|preparation)|coursework|modules?|relevant study|quantitative', ['dissertation', 'module', 'degree', 'studied', 'coursework', 'grade', 'research', 'first-class', 'marks']),
    _topic('problems', 'Problems or research interests', r'problems?|research interests?|questions? you (?:want|would)|topics? you want|work on', ['problem', 'question', 'research', 'interested in', 'challenge', 'tackle', 'want to work on', 'like to understand', 'like to explore', 'research interest', 'would like to work on']),
    _topic('career', 'Career goals', r'career|after graduat|hope to do|professional goals?|future plans|do next|long-term|goals?\b', ['career', 'graduat', 'future', 'goal', 'aim', 'role', 'next', 'after graduat', 'longer term', 'long term', 'hope to work', 'hope to join']),
    _topic('contribution', 'What you would bring', r'contribute|bring to|add to the (?:class|cohort)|diversity|community', ['contribute', 'bring', 'cohort', 'class', 'peers', 'society', 'share', 'would bring', 'study groups']),
]


def topics_of(text: str) -> List[str]:
    return [t['key'] for t in TOPICS if test(t['re'], text)]


COUNTRY_CLUES = [(jre(src), c) for src, c in [
    (r'\bUnited Kingdom\b|\bEngland\b|\bScotland\b|\bWales\b|\bNorthern Ireland\b|\bUK\b|\u00a3', 'United Kingdom'),
    (r'\bSwitzerland\b|\bCHF\b', 'Switzerland'),
    (r'\bSingapore\b|\bS\$|\bSGD\b', 'Singapore'),
    (r'\bUnited States\b|\bUSA\b|\bU\.S\.(?:A\.)?|\b(?:Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Wisconsin|Wyoming)\b', 'United States'),
    (r'\bGermany\b', 'Germany'),
    (r'\bNetherlands\b', 'Netherlands'),
    (r'\bIreland\b', 'Ireland'),
    (r'\bFrance\b', 'France'),
    (r'\bCzech(?:ia| Republic)\b', 'Czechia'),
    (r'\bCanada\b|\bVancouver\b|\bToronto\b|\bMontr[e\u00e9]al\b|\bBritish Columbia\b|\bOntario\b|\bQuebec\b|\bC\$|\bCAD\b', 'Canada'),
    (r'\bAustralia\b|\bMelbourne\b|\bSydney\b|\bBrisbane\b|\bA\$|\bAUD\b', 'Australia'),
    (r'\bNew Zealand\b|\bAuckland\b|\bWellington\b|\bNZ\$|\bNZD\b', 'New Zealand'),
    (r'\bHong Kong\b|\bHK\$', 'Hong Kong'),
    (r'\bNorway\b|\bNorwegian\b|\bNOK\b', 'Norway'),
    (r'\bDenmark\b|\bDanish\b|\bDKK\b', 'Denmark'),
    (r'\bSweden\b|\bSEK\b', 'Sweden'),
    (r'\bFinland\b', 'Finland'),
    (r'\bBelgium\b', 'Belgium'),
    (r'\bAustria\b', 'Austria'),
    (r'\bSpain\b', 'Spain'),
    (r'\bItaly\b', 'Italy'),
    (r'\bPortugal\b', 'Portugal'),
    (r'\bPoland\b', 'Poland'),
    (r'\bIndia\b', 'India'),
    (r'\bJapan\b', 'Japan'),
    (r'\bSouth Korea\b|\bKorea\b', 'South Korea'),
    (r'\bChina\b', 'China'),
    (r'\bUnited Arab Emirates\b|\bUAE\b|\bDubai\b', 'United Arab Emirates')]]
COUNTRY_ZONE = {'United Kingdom': 'Europe/London', 'Switzerland': 'Europe/Zurich', 'Singapore': 'Asia/Singapore', 'United States': 'America/New_York', 'Germany': 'Europe/Berlin', 'Netherlands': 'Europe/Amsterdam',
                'Ireland': 'Europe/Dublin', 'France': 'Europe/Paris', 'Czechia': 'Europe/Prague', 'Canada': 'America/Toronto', 'Australia': 'Australia/Sydney', 'Hong Kong': 'Asia/Hong_Kong', 'Spain': 'Europe/Madrid',
                'Italy': 'Europe/Rome', 'Sweden': 'Europe/Stockholm', 'Poland': 'Europe/Warsaw', 'Finland': 'Europe/Helsinki', 'Portugal': 'Europe/Lisbon', 'Japan': 'Asia/Tokyo', 'South Korea': 'Asia/Seoul',
                'India': 'Asia/Kolkata', 'China': 'Asia/Shanghai', 'New Zealand': 'Pacific/Auckland', 'United Arab Emirates': 'Asia/Dubai', 'Norway': 'Europe/Oslo',
                'Denmark': 'Europe/Copenhagen', 'Belgium': 'Europe/Brussels', 'Austria': 'Europe/Vienna'}
COUNTRIES = sorted(COUNTRY_ZONE)
ENGLISH_MAJORITY = ['United Kingdom', 'Ireland', 'United States', 'Canada', 'Australia', 'New Zealand']


_UK_DEGREE = jre(r'\bUK (?:upper|lower|first|2:1|2:2|honours|bachelor|degree|equivalent)', 'i')


_SENTENCE_ENDS = jre(r'(?<=[.;\n])')


def guess_country(text: str, zone_country: Optional[str] = None) -> Optional[str]:
    counts: Dict[str, int] = {}
    if truthy(zone_country):
        counts[zone_country] = 2
    # "a UK upper second class degree" describes the applicant, not where the course is
    text = sub(_UK_DEGREE, jstr(text), ' ')
    # a sentence that lists several countries ("a degree from the UK, Ireland, the USA or Canada") is
    # about applicants, not the university; the top of the page, where the address is, counts double
    kept = ''.join(s for s in _SENTENCE_ENDS.split(text) if len([1 for rx, _ in COUNTRY_CLUES if test(rx, s)]) < 3)
    head = kept[:400]
    for rx, c in COUNTRY_CLUES:
        n = count_matches(rx, kept) + count_matches(rx, head)
        if n:
            counts[c] = counts.get(c, 0) + n
    best, best_n = None, 0
    for k, n in counts.items():
        if n > best_n:
            best, best_n = k, n
    return best


CURRENCY = r'((?:AUD|CAD|NZD|USD|SGD|HKD|AU|NZ|US)\s?\$|\u00a3|\u20ac|S\$|HK\$|A\$|C\$|\$|CHF|SGD|USD|GBP|EUR|CZK|AUD|CAD|NZD|HKD)'
_CURRENCY_MAP = {'\u00a3': 'GBP', '\u20ac': 'EUR', 'S$': 'SGD', 'HK$': 'HKD', 'A$': 'AUD', 'AU$': 'AUD', 'C$': 'CAD', 'US$': 'USD', 'NZ$': 'NZD', '$': 'USD',
                 'AUD$': 'AUD', 'CAD$': 'CAD', 'NZD$': 'NZD', 'USD$': 'USD', 'SGD$': 'SGD', 'HKD$': 'HKD'}
CURRENCY_SIGN = {'GBP': '\u00a3', 'EUR': '\u20ac', 'USD': '$', 'SGD': 'S$', 'HKD': 'HK$', 'AUD': 'A$', 'CAD': 'C$', 'NZD': 'NZ$', 'CHF': 'CHF ', 'CZK': 'CZK '}
_CUR_SPACE = jre(r'\s+')
_MONEY = jre(CURRENCY + r'\s?(\d[\d,]*(?:\.\d{2})?)')


def norm_currency(c: str) -> str:
    k = sub(_CUR_SPACE, jstr(c), '')
    return _CURRENCY_MAP[k] if k in _CURRENCY_MAP else k.upper()


def fmt_money(amount, cur) -> str:
    sign = CURRENCY_SIGN.get(cur) if isinstance(cur, str) else None
    sign = sign or (jstr(cur) + ' ')
    s = locale_num(amount) if js_round(amount) == amount else js_fixed(amount, 2)
    return sign + s


def money_in(s: str) -> Optional[dict]:
    m = _MONEY.search(s)
    if not m:
        return None
    return {'amount': parse_float(m.group(2).replace(',', '')), 'currency': norm_currency(m.group(1))}


CLASS_ORDER = {'First': 4, '2:1': 3, '2:2': 2, 'Third': 1}
_CLASS_RES = [(jre(src, 'i'), c) for src, c in [
    (r'first[- ]class|\b1st class\b|top 10\s?%|top ten per ?cent', 'First'),
    (r'upper second|\b2[:.]1\b|second class upper|upper-second|second-class upper', '2:1'),
    (r'lower second|\b2[:.]2\b|second class lower|lower-second', '2:2'),
    (r'third[- ]class', 'Third')]]


def class_in(text: str) -> Optional[str]:
    for rx, c in _CLASS_RES:
        if test(rx, text):
            return c
    return None


_E_IS = jre(r'\bIELTS\b|\bTOEFL\b|\bPTE\b|\bDuolingo\b|Cambridge (?:English|C1|C2|Advanced|Proficiency)|English (?:language|proficiency|requirements?|test)|\bC1\b|\bC2\b', 'i')
_E_FOLLOWS = jre(r'exempt|waive|not (?:be )?required|need not|do not need|may not need|years? old|no more than|within', 'i')
_E_IELTS = jre(r'\bIELTS\b(?:\s*Academic)?[^.\d]{0,40}?(\d(?:\.\d)?)\b', 'i')
_E_IELTS_WORD = jre(r'\bIELTS\b', 'i')
_E_IELTS_ANY = jre(r'IELTS', 'i')
_E_ALL = jre(r'(?:no|not|with no)\s+(?:less than|lower than)\s*(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all|any)|(?:at least|minimum(?: of)?|min\.?)\s*(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all|any)|no (?:band|component|element|skill|section|sub-?score|sub-?test)s?\s*(?:score )?(?:below|lower than|less than|under)\s*(\d(?:\.\d)?)|(\d(?:\.\d)?)\s*(?:in|on)\s*(?:each|every|all) (?:component|band|element|skill|section|sub-?score|sub-?test)', 'i')
_E_SKILL = jre(r'(\d(?:\.\d)?)\s*(?:in|for)\s*(writing|reading|listening|speaking)|(writing|reading|listening|speaking)\s*(?:of\s*|score of\s*|at\s*)?(\d(?:\.\d)?)', 'i')
_E_ELSEWHERE = jre(r'(\d(?:\.\d)?)\s*(?:elsewhere|in (?:all )?(?:the )?other (?:components|bands|skills)|in all others)', 'i')
_E_TOEFL = jre(r'\bTOEFL\b(?:\s*i?BT)?[^.\d]{0,30}?(\d{2,3})\b', 'i')
_E_PTE = jre(r'\bPTE\b(?:\s*Academic)?[^.\d]{0,30}?(\d{2})\b', 'i')
_E_DUO = jre(r'\bDuolingo\b[^.\d]{0,40}?(\d{2,3})\b', 'i')
_E_CEFR = jre(r'\b(C1|C2)\b(?:\s*(?:Advanced|Proficiency|level))?')
_E_CAMB = jre(r'Cambridge', 'i')
_E_CAMB_SCORE = jre(r'\b(1[6-9]\d|2[0-3]\d)\b')
_E_WAIVE = jre(r'exempt|waive|not (?:be )?required to (?:provide|submit|take)|(?:do|does) not need to (?:provide|submit|take)|may not need|need not provide|not required (?:for|if)|not required to provide a test|are not required to provide', 'i')
_E_WAIVE_WHY = jre(r"degree|studied|study|bachelor|taught|english-speaking|majority english|\buk\b|qualification|instruction", 'i')
_E_UK = jre(r'\b(?:in|from) the UK\b|\bUK (?:degree|university|institution)\b|United Kingdom', 'i')
_E_MAJORITY = jre(r'majority english|english-speaking', 'i')
_E_MAJORITY2 = jre(r'majority english|english-speaking|native english', 'i')
_E_TAUGHT = jre(r'taught (?:entirely |wholly )?in english|language of instruction|english is the (?:primary|main|official) language|medium of instruction|english-taught|in english\b', 'i')
_E_RECENT = jre(r'within the (?:last|past) (\w+) years?', 'i')
_E_VALID = jre(r'(?:no more than|not (?:be )?(?:more|older) than|within(?: the (?:last|past))?|less than|valid for|taken within|taken no more than)\s*(one|two|three|\d)\s*years?(?:\s*old)?', 'i')
_E_DEGREE = jre(r'degree', 'i')
_E_FROM_APP = jre(r'application|apply|submission|submit', 'i')
SKILLS = ['listening', 'reading', 'writing', 'speaking']


def parse_english(segs: List[dict]) -> Optional[dict]:
    e: Dict[str, Any] = {'tests': {}, 'cefr': None, 'waiver': None, 'validity': None, 'snippet': ''}
    any_found, last_eng = False, -10
    for i, s in enumerate(segs):
        t = s['text']
        is_eng = test(_E_IS, t)
        # the sentence or two after a test requirement often holds the exemption or the time limit
        follows = not is_eng and i - last_eng <= 2 and test(_E_FOLLOWS, t)
        if not is_eng and not follows:
            continue
        if is_eng:
            last_eng = i
        any_found = True
        if not e['snippet']:
            e['snippet'] = t
        tests = e['tests']
        m = _E_IELTS.search(t)
        if m and not tests.get('IELTS'):
            tests['IELTS'] = {'overall': parse_float(m.group(1)), 'components': {}}
        if tests.get('IELTS') and test(_E_IELTS_WORD, t):
            mi = _E_IELTS_ANY.search(t)
            after = t[mi.start() if mi else -1:]
            al = _E_ALL.search(after)
            comp: Dict[str, Any] = {k: None for k in SKILLS}
            if al:
                v = parse_float(al.group(1) or al.group(2) or al.group(3) or al.group(4))
                for k in SKILLS:
                    comp[k] = v
            for mm in _E_SKILL.finditer(after):
                comp[lower(mm.group(2) or mm.group(3))] = parse_float(mm.group(1) or mm.group(4))
            els = _E_ELSEWHERE.search(after)
            if els:
                for k in SKILLS:
                    if comp[k] is None:
                        comp[k] = parse_float(els.group(1))
            comps = tests['IELTS']['components']
            for k in SKILLS:
                if comp[k] is not None and comps.get(k) is None:
                    comps[k] = comp[k]
        m = _E_TOEFL.search(t)
        if m and not tests.get('TOEFL'):
            tests['TOEFL'] = {'overall': int(m.group(1)), 'components': {}}
        m = _E_PTE.search(t)
        if m and not tests.get('PTE'):
            tests['PTE'] = {'overall': int(m.group(1)), 'components': {}}
        m = _E_DUO.search(t)
        if m and not tests.get('Duolingo'):
            tests['Duolingo'] = {'overall': int(m.group(1)), 'components': {}}
        m = _E_CEFR.search(t)
        if m and not e['cefr']:
            e['cefr'] = m.group(1)
        if test(_E_CAMB, t) and not tests.get('Cambridge'):
            cs = _E_CAMB_SCORE.search(t)
            tests['Cambridge'] = {'overall': int(cs.group(1)) if cs else None, 'components': {}, 'level': e['cefr']}
        if test(_E_WAIVE, t) and test(_E_WAIVE_WHY, t):
            rm = _E_RECENT.search(t)
            e['waiver'] = {
                'text': t,
                'ukOnly': test(_E_UK, t) and not test(_E_MAJORITY, t),
                'englishMajority': test(_E_MAJORITY2, t),
                'englishTaught': test(_E_TAUGHT, t),
                'recent': to_number(rm.group(1)) if rm else None,
            }
        vm = _E_VALID.search(t)
        if vm and not test(_E_DEGREE, t[max(0, vm.start() - 40):vm.start()]):
            e['validity'] = {'years': to_number(vm.group(1)), 'from': 'application' if test(_E_FROM_APP, t) else 'start', 'text': vm.group(0)}
    return e if any_found else None


_R_REF = jre(r'\breferences?\b|\breferees?\b|recommendations?\b|letters? of (?:recommendation|reference)|recommenders?|referee reports?', 'i')
_R_REFWORD = jre(r'references?', 'i')
_R_NOT_REF = jre(r'\bcheck\b|reference (?:number|code)|for reference|with reference to|in reference to', 'i')
_R_REAL_REF = jre(r'referee|letter|academic reference', 'i')
_R_NONE = jre(r"(?:do not|don't|does not|doesn't|no) (?:need to )?(?:provide|require|submit|ask for)?\s*(?:any )?(?:references|referees|letters of recommendation)|references? (?:are|is) not (?:required|needed)|no references? (?:are|is) (?:required|needed)", 'i')
_R_COUNT = jre(r'\b(one|two|three|four|1|2|3|4|a|an|single)\s+(?:(academic|professional|work|employment|personal|confidential)\s+)?(?:(?:letters?|reports?)\s+of\s+)?(?:references?|referees?|recommendations?|letters? of (?:recommendation|reference)|recommendation letters?|reference letters?|referee reports?|recommenders?)\b', 'i')
_R_ACAD = jre(r'(?:at least |minimum of )?(one|two|1|2)\s+(?:of (?:which|whom)\s+(?:must|should)\s+be\s+(?:an?\s+)?)?(?:from an? )?academic', 'i')
_R_ACAD2 = jre(r'at least (one|two|three|1|2|3)\b[^.]{0,50}?\b(?:academic|professors?|lecturers?|faculty|tutors?|teach)', 'i')
_R_FOLLOW_START = jre(r'^(?:at least|one|two|both|of these|they|these|at most)\b', 'i')
_R_FOLLOW_WHO = jre(r'academic|professor|lecturer|faculty|professional|employer|tutor', 'i')
_R_UPLOAD_THEM = jre(r'\b(?:upload|attach|send|post|submit)\b[^.]{0,30}\b(?:the |these |both )?(?:letters?|them)\b', 'i')
_R_FAQ_ANSWER = jre(r'^A\s*[:.]\s*(one|two|three|four|five|1|2|3|4|5)\b', 'i')
_R_QUESTION_END = jre(r'\?\s*$')
_R_PROF = jre(r'(one|1)\s+(?:from an? )?(?:professional|work|employer|employment)', 'i')
_R_PORTAL = jre(r'(?:referees?|recommenders?)\s+(?:will|must|should)\s+(?:be\s+)?(?:receive|emailed|contacted|sent|asked|invited|upload|submit)|(?:contact|email|write to) your (?:referees?|recommenders?)|by your (?:referees|recommenders)|(?:submitted|uploaded) (?:directly )?by (?:your )?(?:referees|recommenders)|directly by (?:your )?(?:referees|recommenders)|email (?:from|to) your (?:referees|recommenders)|through (?:our|the) (?:online )?(?:system|portal)|referees? (?:will )?receive an? (?:email|link)|link to upload', 'i')
_R_UPLOAD = jre(r'(?:you (?:must|should|need to|will need to)?\s*)?upload (?:your |the )?(?:references?|reference letters?|letters?)|attach (?:your |the )?(?:references?|letters?)', 'i')
_R_POST = jre(r'sealed envelope|by post', 'i')
_R_WITHIN = jre(r'within\s+(\d+|one|two|three|four|seven|ten|fourteen)\s+(days?|weeks?)\s+(?:of|after)\s+(?:the\s+)?(?:application\s+)?(?:deadline|closing date|submission|submitting)', 'i')
_R_WEEK = jre(r'week', 'i')
_R_BY_DEADLINE = jre(r'(?:by|before) the (?:round |application |relevant )?(?:deadline|closing date)|received by the deadline', 'i')
_R_BEFORE_SUBMIT = jre(r'before (?:you can |we can )?(?:submit|review|consider)', 'i')


def parse_references(segs: List[dict]) -> Optional[dict]:
    r: Dict[str, Any] = {'count': None, 'academic': 0, 'professional': 0, 'method': None, 'due': None, 'snippet': '', 'none': False}
    last_ref = -10
    for i, s in enumerate(segs):
        t = s['text']
        is_ref = test(_R_REF, t)
        # "Two referees. At least one must be an academic who has taught you."
        follows = not is_ref and i - last_ref <= 2 and test(_R_FOLLOW_START, t) and test(_R_FOLLOW_WHO, t)
        # "Upload the letters yourself with your application." right after the reference line
        if not is_ref and i - last_ref == 1 and test(_R_UPLOAD_THEM, t):
            follows = True
        # an FAQ answer: "Q: How many references do I need?" then "A: Two."
        answer = _R_FAQ_ANSWER.search(t)
        if answer and not is_ref and i - last_ref == 1 and test(_R_QUESTION_END, segs[i - 1]['text']) and r['count'] is None:
            r['count'] = to_number(answer.group(1))
            last_ref = i
            continue
        if not is_ref and not follows:
            continue
        if not follows:
            last_ref = i
        if test(_R_REFWORD, t) and test(_R_NOT_REF, t) and not test(_R_REAL_REF, t):
            continue
        if not r['snippet']:
            r['snippet'] = t
        if test(_R_NONE, t):
            r['none'], r['count'], r['snippet'] = True, 0, t
            continue
        m = _R_COUNT.search(t)
        if m and r['count'] is None:
            r['count'] = to_number(m.group(1))
            kind = lower(m.group(2) or '')
            if kind == 'academic':
                r['academic'] = r['count']
            if kind in ('professional', 'work', 'employment'):
                r['professional'] = r['count']
            r['snippet'] = t
        ac = _R_ACAD.search(t) or _R_ACAD2.search(t)
        if ac and r['academic'] == 0:
            n = to_number(ac.group(1))
            r['academic'] = n if truthy(n) else 1
        pr = _R_PROF.search(t)
        if pr and r['professional'] == 0:
            r['professional'] = 1
        if not r['method']:
            if test(_R_PORTAL, t):
                r['method'] = 'portal'
            elif test(_R_UPLOAD, t):
                r['method'] = 'upload'
            elif test(_R_POST, t):
                r['method'] = 'post'
        w = _R_WITHIN.search(t)
        if w:
            r['due'] = {'kind': 'offset', 'days': to_number(w.group(1)) * (7 if test(_R_WEEK, w.group(2)) else 1), 'text': w.group(0)}
        elif not r['due'] and test(_R_BY_DEADLINE, t):
            r['due'] = {'kind': 'deadline', 'days': 0, 'text': 'by the deadline'}
        elif not r['due'] and test(_R_BEFORE_SUBMIT, t):
            r['due'] = {'kind': 'before-submit', 'days': 0, 'text': 'before you can submit'}
    if r['count'] is None and not r['none']:
        if r['snippet']:
            r['count'] = max(r['academic'] + r['professional'], 0) or None
    if r['count'] is not None and r['academic'] + r['professional'] > r['count']:
        r['count'] = r['academic'] + r['professional']
    if not r['snippet']:
        return None
    return r


_DOC_RUN = jre(r'^[\s\/,]*(?:or|and|\/)?[\s\/,]*$', 'i')
_DOC_NOT_REQ = jre(r"not required|not needed|no need|do not need|isn'?t required|not necessary|waived", 'i')
_DOC_NO_TEST = jre(r'\bno (?:gre|gmat)\b', 'i')
_DOC_OPTIONAL = jre(r'optional|recommended|if (?:applicable|available|relevant)|encouraged|may (?:also )?(?:submit|include|upload|provide)|can (?:also )?(?:submit|include|upload)', 'i')
_DOC_OPT_BEFORE = jre(r'optional|if applicable', 'i')
_DOC_NOTES = [(jre(r'certified', 'i'), 'certified copies'), (jre(r'translat', 'i'), 'translation if not in English'), (jre(r'interim|to date|so far', 'i'), 'interim (to date)')]
_DOC_OFFICIAL = jre(r'official(?!ly certified)', 'i')
_DOC_UNOFFICIAL = jre(r'unofficial', 'i')
_DOC_OFF_CERT = jre(r'officially certified', 'i')


def parse_documents(segs: List[dict]) -> Dict[str, dict]:
    docs: Dict[str, dict] = {}
    for s in segs:
        t = s['text']
        hits = []
        for dt in DOC_TYPES:
            for m in dt['re'].finditer(t):
                hits.append({'key': dt['key'], 'index': m.start(), 'end': m.end()})
        if not hits:
            continue
        hits.sort(key=lambda h: h['index'])
        limits = find_limits(t)
        for h, hit in enumerate(hits):
            next_idx = hits[h + 1]['index'] if h + 1 < len(hits) else len(t)
            # "GRE/GMAT: not required", "GMAT or GRE score (optional)": a run of names shares what follows it
            run_end = h
            while run_end + 1 < len(hits) and test(_DOC_RUN, t[hits[run_end]['end']:hits[run_end + 1]['index']]):
                run_end += 1
            status_from = hits[run_end]['end']
            status_to = hits[run_end + 1]['index'] if run_end + 1 < len(hits) else len(t)
            near = t[status_from:min(status_to, status_from + 90)]
            wide = t[max(0, hit['index'] - 30):min(len(t), hit['end'] + 70)]
            status = 'required'
            if test(_DOC_NOT_REQ, near) or test(_DOC_NO_TEST, wide):
                status = 'not required'
            elif test(_DOC_OPTIONAL, near) or test(_DOC_OPT_BEFORE, t[max(0, hit['index'] - 25):hit['index']]):
                status = 'optional'
            existing = docs.get(hit['key'])
            d = existing or {'status': status, 'notes': [], 'limit': None, 'snippet': t}
            if existing and existing['status'] != 'required' and status == 'required':
                d['status'] = 'required'
            if hit['key'] in ('transcript', 'certificate'):
                ctx = t[max(0, hit['index'] - 40):min(len(t), hit['end'] + 80)]
                notes = d['notes']
                if test(_DOC_NOTES[0][0], ctx) and 'certified copies' not in notes:
                    notes.append('certified copies')
                if test(_DOC_OFFICIAL, ctx) and not test(_DOC_UNOFFICIAL, ctx) and 'official' not in notes:
                    notes.append('official')
                if test(_DOC_OFF_CERT, ctx) and 'certified copies' not in notes:
                    notes.append('certified copies')
                if test(_DOC_UNOFFICIAL, ctx) and 'unofficial is fine to apply' not in notes:
                    notes.append('unofficial is fine to apply')
                for rx, note in _DOC_NOTES[1:]:
                    if test(rx, ctx) and note not in notes:
                        notes.append(note)
            for lim in limits:
                if lim['start'] >= hit['end'] - 1 and lim['start'] < next_idx and lim['start'] - hit['end'] < 90 and not d['limit']:
                    d['limit'] = {'min': lim['min'], 'max': lim['max'], 'unit': lim['unit'], 'spaces': lim['spaces'], 'text': lim['text']}
            docs[hit['key']] = d
    return docs


_P_STATEMENTISH = jre(r'statement|motivation|essay|letter|tell us|should (?:address|cover|answer|include|explain|describe)|please (?:answer|address|explain|describe)', 'i')
_P_QUESTION = jre(r'\?$')
_P_YOU = jre(r'\byou(?:r)?\b', 'i')
_P_Q_LABEL = jre(r'^(?:Q\s*[:.]|(?:any )?(?:other )?questions?\?)', 'i')
_P_FAQ_HEADING = jre(r'faq|frequently asked', 'i')
_P_ANY_Q = jre(r'^(?:any|have|do you have) (?:questions|queries)', 'i')
_P_CONTACT = jre(r'contact|email us|get in touch|faq', 'i')
_P_BULLET = jre(r'^[-\u2022*\d.)\s]+')
_P_LEADS = [jre(r'(?:should|must|will need to|needs? to)\s+(?:address|cover|answer|include|explain|describe|discuss|set out)\s*:?\s*(.+)$', 'i'),
            jre(r'^(?:tell us|explain|describe|please (?:tell us|explain|describe))\s+(.+)$', 'i'),
            jre(r'(?:statement|letter|essay)[^;]{0,60}?\b(?:addressing|covering|explaining|describing|answering|on)\s+((?:your|why|how|what|which)\b[^;)]+)', 'i'),
            jre(r'[:,]\s*(?:in (?:no more than|up to|under) [^,]+,\s*)?(?:please )?(?:explain|describe|tell us|outline|discuss|set out)\s+((?:about\s+)?(?:your|why|how|what|which)\b.+)$', 'i'),
            jre(r'(?:statement|letter|essay)[^:]{0,60}:\s*((?:why|what|how|which)\b.+)$', 'i')]
_P_REFS = jre(r'referee|reference|recommend', 'i')
_P_END_PUNCT = jre(r'[.;]$')
_P_POINTER = jre(r'^(?:these|the following|this|them|the questions)\b', 'i')
_P_SPLIT = jre(r';|,\s*(?:and\s+)?|\s+and\s+(?=(?:how|why|what|which|where|your|any)\b)', 'i')
_P_OTHER_DOC = jre(r'\b(?:cv|transcripts?|references?|referees?|passport|certificate|portfolio|writing sample)\b', 'i')
_P_AND = jre(r'^and\s+', 'i')
_P_ASKED = jre(r'^(?:about\s+)?(?:how|why|what|which|where|who|your|any)\b', 'i')
_P_DOT_END = jre(r'\.$')


def parse_prompts(segs: List[dict]) -> List[str]:
    prompts: List[str] = []
    for i, s in enumerate(segs):
        t = s['text']
        if s['isHeading']:
            continue
        if (test(_P_QUESTION, t) and len(t) < 240 and test(_P_YOU, t) and not test(_P_Q_LABEL, t) and not test(_P_FAQ_HEADING, s.get('heading') or '')
                and not test(_P_ANY_Q, t) and not test(_P_CONTACT, t)):
            prompts.append(sub(_P_BULLET, t, '', True))
            continue
        lead = None
        for rx in _P_LEADS:
            lead = rx.search(t)
            if lead:
                break
        # "Statement of interest: up to 1,000 words. Describe the problem you want to work on."
        after_statement = i > 0 and segs[i - 1]['line'] == s['line'] and test(_P_STATEMENTISH, segs[i - 1]['text'])
        if lead and (test(_P_STATEMENTISH, t) or test(_P_STATEMENTISH, s.get('heading') or '') or after_statement) and not test(_P_REFS, t[:lead.end()]):
            body = trim(sub(_P_END_PUNCT, lead.group(1), '', True))
            if test(_P_POINTER, body):
                continue
            items = [x for x in (trim(x) for x in _P_SPLIT.split(body)) if len(x) > 3]
            # stop at the first item that is another document ("..., your CV and a transcript")
            stop = next((n for n, x in enumerate(items) if n > 0 and test(_P_OTHER_DOC, x)), -1)
            if stop > 0:
                items = items[:stop]
            items = [sub(_P_AND, x, '', True) for x in items]
            asked = [x for x in items if test(_P_ASKED, x)]
            if len(items) > 1 and len(asked) < len(items):
                l0 = lead.group(0)
                items = [l0[:1].upper() + sub(_P_DOT_END, l0[1:], '', True)]
            for it in items:
                prompts.append(it[:1].upper() + it[1:])
    return uniq(prompts)[:12]


_A_DEGREE = jre(r'degree|honours|bachelor|undergraduate|academic record|class(?:ification)?\b|\bGPA\b|grade point', 'i')
_A_GPA = jre(r'\bGPA\b(?:\s+of)?(?:\s+at least)?\s*(\d\.\d{1,2})(?:\s*\/\s*(\d(?:\.\d)?)|\s+(?:out of|on a)\s+(\d(?:\.\d)?))?', 'i')


_A_LETTER = jre(r'\b(?:minimum|at least|an?)\s+(?:overall\s+|cumulative\s+)?([ABC][+-]?)(?=[\s,(])\s*(?:\([^)]*\)\s*)?(?:average|grade|standing)')
_A_PERCENT = jre(r'\b(\d{2})(?:\.\d)?\s*(?:%|per ?cent\b)', 'i')
_A_MARK = jre(r'\b(?:average|mark|grade|score)s?\b[^.;\d]{0,25}?(?:at least|minimum(?: of)?|of)\s+(\d{2})\b(?!\s*(?:credits|units|years|months|ECTS))', 'i')


def parse_academic(segs: List[dict]) -> Optional[dict]:
    for s in segs:
        t = s['text']
        if not test(_A_DEGREE, t):
            continue
        cls = class_in(t)
        g = _A_GPA.search(t)
        # a letter grade ("a minimum B+ average") or a percentage ("76%", "average mark of at least 65"),
        # both on the university's own scale
        lg = _A_LETTER.search(t)
        pc = _A_PERCENT.search(t) or _A_MARK.search(t)
        pcv = parse_int(pc.group(1)) if pc else None
        if pcv is not None and (pcv < 40 or pcv > 95):
            pcv = None
        if cls or g or lg or pcv is not None:
            return {'minClass': cls, 'gpa': parse_float(g.group(1)) if g else None, 'gpaScale': parse_float(g.group(2) or g.group(3) or '4') if g else None,
                    'grade': lg.group(1) if lg else None, 'percent': pcv, 'snippet': t}
    return None


_F_NONE = jre(r'(?:no|free|without an?) (?:application )?fee|application fee:?\s*(?:none|nil|free|n\/a)|free to apply|there is no (?:application )?(?:fee|charge)|no charge to apply', 'i')
_F_WAIVER = jre(r'fee waivers?|waive (?:the|your) (?:application )?fee', 'i')
_F_APP = jre(r'(?:application|processing|admin(?:istration)?|handling) (?:fee|charge)', 'i')
_F_DEPOSIT = jre(r'deposit', 'i')
_F_TUITION = jre(r'tuition|fees? (?:for|20\d\d)|programme fee|course fee', 'i')
_F_APP_FEE = jre(r'application fee', 'i')
_F_TUITION_AMOUNT = jre(CURRENCY + r'\s?(\d{1,3}(?:,\d{3})+|\d{4,6})')
_F_INTL = jre(r'international|overseas|non-eu')
_F_HOME = jre(r'\bhome\b|\buk\b|\beu\b|\bcitizens\b|domestic')
_F_FEES = jre(r'tuition|fees', 'i')
_F_NOT_TUITION_AFTER = jre(r'^\s*(?:a year\s*|per (?:year|annum)\s*)?(?:tax-free\s*)?(?:stipend|maintenance|living|salary|bursary|scholarship|award|grant|off\b|discount|reduction)', 'i')
_F_NOT_TUITION_BEFORE = jre(r'(?:stipends?|maintenance(?: grants?)?|living costs?|salary|salaries|bursary|bursaries|scholarships?|awards?|grants?)(?: (?:of|worth)(?: up to)?)?\s*$', 'i')
_F_TUITION_WORD = jre(r'tuition', 'i')
_F_HUNG = jre(r'^\s*(?:per (?:year|annum)\s*)?(?:\(|for\b)', 'i')


def _fee_audience(w: str) -> str:
    w = lower(w)
    return 'international' if test(_F_INTL, w) else 'home' if test(_F_HOME, w) else 'all'


def _search_index(rx, s: str) -> int:
    m = rx.search(s)
    return m.start() if m else -1


def parse_fees(segs: List[dict]) -> dict:
    f: Dict[str, Any] = {'application': None, 'none': False, 'waiver': False, 'deposit': None, 'tuition': [], 'snippet': ''}
    for s in segs:
        t = s['text']
        if test(_F_NONE, t):
            f['none'] = True
            if not f['snippet']:
                f['snippet'] = t
        if test(_F_WAIVER, t):
            f['waiver'] = True
        if test(_F_APP, t) and not f['application']:
            m = money_in(t[_search_index(_F_APP, t):]) or money_in(t)
            if m and 0 < m['amount'] < 1000:
                f['application'], f['snippet'], f['none'] = m, t, False
        if test(_F_DEPOSIT, t) and not f['deposit']:
            dm = money_in(t[_search_index(_F_DEPOSIT, t):]) or money_in(t)
            if dm:
                f['deposit'] = {'amount': dm['amount'], 'currency': dm['currency'], 'snippet': t}
        if (test(_F_TUITION, t) or test(_F_FEES, s.get('heading') or '') or (s.get('columns') and test(_F_TUITION_WORD, t))) and not test(_F_APP_FEE, t):
            # each amount takes the audience named in its table column, between it and the
            # amount before it, or just after it ("GBP 13,950 (home)")
            # a stipend, salary or award next to the amount is not tuition
            found = [x for x in _F_TUITION_AMOUNT.finditer(t)
                     if not test(_F_NOT_TUITION_AFTER, t[x.end():x.end() + 30]) and not test(_F_NOT_TUITION_BEFORE, t[_max(0, x.start() - 30):x.start()])]
            prev_end = 0
            for n, tm in enumerate(found):
                aud = _fee_audience(column_at(s, tm.start()))
                after_txt = t[tm.end():found[n + 1].start() if n + 1 < len(found) else len(t)][:40]
                # "\u00a313,950 for home students, \u00a329,400 for international students": a phrase hung on the amount comes first
                if aud == 'all' and test(_F_HUNG, after_txt):
                    aud = _fee_audience(after_txt)
                if aud == 'all':
                    aud = _fee_audience(t[prev_end:tm.start()][-40:])
                if aud == 'all':
                    aud = _fee_audience(after_txt[:30])
                prev_end = tm.end()
                f['tuition'].append({'audience': aud, 'amount': parse_float(tm.group(2).replace(',', '')), 'currency': norm_currency(tm.group(1))})
    return f


# "Postgraduate taught" in a menu is not a programme; "Postgraduate Diploma in ..." is
_G_DEG = jre(r"^(?:MSc|MA|MBA|MRes|MPhil|MEng|MFA|LLM|LL\.M\.?|MS|M\.Sc\.?|MPA|MPP|MIM|MiM|Master(?:'s)?(?: of| in)?|PhD|DPhil|PGDip|PGCert|Postgraduate (?:Diploma|Certificate))\b")
_G_INST = jre(r'\b(?:University|Universit[\u00e4\u00e9ay]|Institute|College|School|Academy|Polytechnic|Hochschule|Business School)\b')
_G_META_SPLIT = jre(r'\s+[|\-:\u2013]\s+')
_G_SPLIT = jre(r'\s+[|\u2013\u00b7]\s+|\s+-\s+')
_G_ISPLIT = jre(r'\s+[|\u2013\u00b7]\s+|\s+-\s+|,\s+|\.\s+')
_G_END = jre(r'[.:]$')
_G_YOU = jre(r'\bapply\b|\byou\b|\bour\b', 'i')
_G_AT = jre(r'^(?:at|from|welcome to)\s+', 'i')
_G_HOME = jre(r'\s+(?:home(?:\s?page)?|logo)$', 'i')
_G_LOWER = jre(r'[a-z]')
_G_CAPS3 = jre(r'[A-Z]{3}')
_G_CAPS_WORD = jre(r"[A-Z][A-Z'\u00c0-\u00de]+")
_G_KEEP_CAPS = jre(r'^(?:MSC|MA|MBA|MRES|MPHIL|LLM|UK|USA|EU|PHD)$')
_G_SMALL_WORD = jre(r'\b(Of|And|For|The|In|At)\b')
DEGREE_START = jre(r"^(?:MSc|MA|MBA|MRes|MPhil|MEng|MFA|LLM|MS|M\.Sc\.?|MPA|MPP|MSocSc|MEd|MPH|MIM|Master(?:'s)? (?:of|in)|PGDip|PGCert|Postgraduate (?:Diploma|Certificate))\b")
_G_EXT = jre(r'\.[a-z0-9]+$', 'i')
_G_DASHES = jre(r'[-_]+')


def guess_title(text: str, meta: Optional[dict], file_name: Optional[str]) -> dict:
    lines = [l for l in text.split('\n') if l][:80]
    title, inst = '', ''
    if meta and meta.get('title'):
        for part in _G_META_SPLIT.split(meta['title']):
            if not title and test(_G_DEG, part):
                title = part
            elif not inst and test(_G_INST, part):
                inst = part
    for l in lines:
        if len(l) > 110:
            continue
        for bit in _G_SPLIT.split(l):
            bit = trim(sub(_G_END, bit, '', True))
            if not title and test(_G_DEG, bit) and len(bit) < 90:
                title = bit
        # "CORRABHAL UNIVERSITY" in a prospectus header reads as "Corrabhal University"
        if not test(_G_LOWER, l) and test(_G_CAPS3, l):
            l = _G_SMALL_WORD.sub(lambda m: lower(m.group()), _G_CAPS_WORD.sub(lambda m: m.group() if test(_G_KEEP_CAPS, m.group()) else m.group()[0] + lower(m.group()[1:]), l))
        for ib in _G_ISPLIT.split(l):
            ib = trim(sub(_G_END, ib, '', True))
            if not inst and test(_G_INST, ib) and len(ib) < 70 and not test(_G_DEG, ib) and not test(_G_YOU, ib):
                inst = sub(_G_HOME, sub(_G_AT, ib, '', True), '', True)
        if title and inst:
            break
    if not title and file_name:
        title = sub(_G_DASHES, sub(_G_EXT, jstr(file_name), '', True), ' ')
    return {'title': squash(title) or 'Untitled programme', 'institution': squash(inst)}


_ROLLING = jre(r'rolling (?:basis|admissions?|deadline|review)|until (?:all )?(?:places|the programme|the course) (?:are|is) (?:filled|full)|no fixed deadline|while places remain|on a first-come', 'i')
_OFFER_FIRST = jre(r'(?:hold|have|received?|been made)\s+an?\s+offer|offer[- ]holders?|must already have (?:been offered|an offer)|after (?:you have received|receiving) (?:an|your) offer', 'i')
_DEC_WORDS = jre(r'offers?|decisions?|outcome|hear (?:back|from us)|process(?:ed|ing)?', 'i')
_DEC_WEEKS = jre(r'(\d+|one|two|three|four|five|six|eight|ten|twelve)\s*(?:(?:-|to)\s*(\d+|one|two|three|four|five|six|eight|ten|twelve)\s*)?weeks?', 'i')
_S_WORDS = jre(r'\bstart(?:s|ing)?\b|\bbegin(?:s|ning)?\b|commenc|induction|orientation|welcome week|\bintakes?\b|start date', 'i')
_S_NOT = jre(r'applications?|apply|deadline|clos(?:e|es|ing)\b|submit', 'i')
_S_MONTH_YEAR = jre(r'\b(?:early |mid-?|late |end of )?(' + MON_RE + r')\s+(\d{4})\b', 'i')


def find_rolling(text: str) -> bool:
    return test(_ROLLING, text)


def find_offer_first(segs: List[dict]) -> Optional[dict]:
    for s in segs:
        t = s['text']
        if test(CAT_RE['funding'], t) and test(_OFFER_FIRST, t):
            return {'text': t}
    return None


def find_decision_weeks(segs: List[dict]) -> Optional[dict]:
    best = None
    for s in segs:
        t = s['text']
        if not test(_DEC_WORDS, t):
            continue
        m = _DEC_WEEKS.search(t)
        if m:
            w = to_number(m.group(2) or m.group(1))
            if w and w <= 16 and (best is None or w > best['weeks']):
                best = {'weeks': w, 'text': t}
    return best


def find_start(segs: List[dict], as_of_local: dict) -> Optional[dict]:
    for s in segs:
        t = s['text']
        if not test(_S_WORDS, t) or test(_S_NOT, t):
            continue
        m = _S_MONTH_YEAR.search(t)
        if m and m.group(1) != 'may':
            return {'y': int(m.group(2)), 'm': month_num(m.group(1)), 'text': t}
        ds = find_dates(t)
        if ds:
            infer_years(ds, as_of_local)
            return {'y': ds[0]['y'], 'm': ds[0]['m'], 'd': ds[0]['d'], 'text': t}
    return None


def start_from_dates(dates: List[dict]) -> Optional[dict]:
    st = next((d for d in dates if d['category'] == 'start'), None)
    return {'y': parse_int(st['date'][:4]), 'm': parse_int(st['date'][5:7]), 'd': parse_int(st['date'][8:10]), 'text': st['snippet']} if st else None


_X_FUND_APP = jre(r'submit(?:ted)? (?:your |a |the )?(?:complete |full )?application|apply by|applications? (?:must be )?(?:received|submitted) by|apply (?:before|no later)|submitting by|apply for the programme|apply for (?:the|this|our) [^.,;]{1,40}? by\b|to be considered', 'i')
# "closed for the Thanksgiving holiday, November 26-27" is not a deadline
_X_CLOSURE = jre(r'\bholidays?\b|\bclosed for\b|\b(?:office|offices|university|campus|we) (?:is |are |will be )?closed\b|\bclosure\b|\bre-?opens?\b', 'i')
_X_CLOSURE_NOT = jre(r'\bappl(?:y|ications?|icants)\b|\bdeadline\b|\bsubmit', 'i')
_X_LATE = jre(r'\blate applications?\b|if (?:places|space) (?:remains?|allows?|permits?)|space permitting|as space allows|subject to (?:availability|places)|at (?:our|the) discretion', 'i')
_X_AUDIENCE_HEADING = jre(r'\b(?:applicants|students|international|overseas|domestic|non-eu|eu\/eea|citizens)\b', 'i')
_X_ALL_APPLICANTS = jre(r'\bfor (?:all|every|any) (?:applicants|students|candidates)\b', 'i')
_X_EVENT = jre(r'\b(?:information|info) sessions?\b|\bopen (?:day|evening|house)s?\b|\bwebinars?\b|\bvirtual tour\b|\bcampus tours?\b', 'i')
_X_EVENT_NOT = jre(r'deadline|clos(?:e|es|ing)\b|apply by|submit', 'i')
_X_RANGE_GAP = jre(r'^\s*(?:-|to|and|until)\s*$', 'i')
_X_COURSEWORK_COLUMN = jre(r'\bassessments?\b|\bassignments?\b|\bexams?\b|\bcredits?\b|\bmodules?\b', 'i')
_X_APPL = jre(r'appl', 'i')
_X_NO_LATE = jre(r'late applications? (?:will|are|can|may)\s+not\b|no late applications?', 'i')
_X_OWN_SEPARATE = jre(r'(?:studentship|scholarship|funding|bursary|award|grant) (?:application )?form|apply separately|separate application|(?:apply|applications?) for the (?:studentship|scholarship|award|bursary|grant|funding)|complete the (?:studentship|scholarship|funding|bursary|award)', 'i')
_X_OWN_APPLICATION = jre(r'apply for (?:the|this|our) [^.,;]{1,40}? by|submit(?:ted)? (?:your |a |the )?(?:complete |full )?application|apply by', 'i')
_X_WIN1 = jre(r'\bfrom\b|window|period|between|open', 'i')
_X_WIN2 = jre(r'window|period|between|open|from', 'i')
_X_DASH_GAP = jre(r'^\s*-\s*$')
_X_PROGRAMME_APPLICATION = jre(r'\bapplications? for (?:the )?(?:programme|course|degree|msc|ma)\b', 'i')
_X_LATE_COLUMN = jre(r'\bclearing\b|\blate\b', 'i')
_X_LATE_HEADER = jre(r'clearing|late', 'i')
_X_WIN2_GAP = jre(r'^\s*(?:-|to|until|and(?: close[sd]?(?: on)?)?)\s*$', 'i')
_X_YEAR_COMMA = jre(r'\d{4},?')
_X_APPLY = jre(r'application|applicants|apply|closing', 'i')
_X_CLOSING_COLUMN = jre(r'clos|deadline|apply', 'i')
_X_FOR_WHO = jre(r'^\s*[,(]?\s*(?:for|to) (?:[a-z]+ ){0,3}(?:applicants|students)\)?\s*(?:,|;|and)?', 'i')
_X_ROUNDISH = jre(r'round|stage|priority', 'i')


def extract_dates(segs: List[dict], page_zone: dict, as_of_local: dict, opts: Optional[dict] = None) -> List[dict]:
    dates: List[dict] = []
    o = opts or {}
    for s in segs:
        if s['isHeading']:
            continue
        t = s['text']
        raw = find_dates(t, opts)
        if not raw:
            continue
        infer_years(raw, as_of_local)
        seg_zone = find_zone(t, o)
        masked = t
        for r in raw:
            masked = masked[:r['start']] + ' ' * (r['end'] - r['start']) + masked[r['end']:]
        funding_application = test(CAT_RE['funding'], t) and test(_X_FUND_APP, t)
        closure = test(_X_CLOSURE, t) and not test(_X_CLOSURE_NOT, t)
        event_line = test(_X_EVENT, t) and not test(_X_EVENT_NOT, t)
        prev_cat = None
        late_window = test(_X_LATE, t)
        for k, rd in enumerate(raw):
            if not valid_date(rd['y'], rd['m'], rd['d']):
                continue
            before_start = raw[k - 1]['end'] if k > 0 else 0
            before = t[before_start:rd['start']]
            after = t[rd['end']:raw[k + 1]['start'] if k + 1 < len(raw) else min(len(t), rd['end'] + 140)]
            col_head = column_at(s, rd['start'])
            # a two-column row that names its own date ("Deadline | 15 January 2027") is a fact
            # with its label, whatever the first row of the table says
            if col_head:
                cells = t.split(' | ')
                if len(cells) == 2 and rd['start'] > len(cells[0]) and classify(cells[0], '', cells[0], '')['category'] != 'other':
                    col_head = ''
            cl = classify((col_head + ' | ' if col_head else '') + before, after, t, s['heading'])
            cat = cl['category']
            # "Priority round (includes the ... Scholarship) | 8 January 2027": a round that carries a scholarship
            if cat == 'funding' and (round_of(before) or test(_X_CLOSING_COLUMN, col_head)):
                cat = 'deadline'
            # windows: "from 1 November to 15 December" / "1 October 2026 - 15 January 2027"
            # "Round 2: 16 January 2027 - 31 March 2027": two full dates joined by a dash are a window
            funding_window_start = False
            lead_text = t[:raw[0]['start']]
            lead_cat = classify(lead_text, '', lead_text, '')['category']
            dash_pair = (len(raw) == 2 and raw[0].get('yearFrom') is None and raw[1].get('yearFrom') is None and test(_X_DASH_GAP, t[raw[0]['end']:raw[1]['start']])
                         and lead_cat not in ('interview', 'decision', 'deposit', 'start', 'reference'))
            fund_lead = test(CAT_RE['funding'], lead_text) and not test(_X_PROGRAMME_APPLICATION, lead_text)
            if len(raw) >= 2 and k == 0 and (test(_X_WIN1, t) or dash_pair) and test(_X_WIN2_GAP, sub(_X_YEAR_COMMA, t[rd['end']:raw[1]['start']], '', True)):
                if cat != 'funding' and not fund_lead:
                    cat = 'open'
                else:
                    cat, funding_window_start = 'other', True  # a scholarship window opening: only its close matters
            elif len(raw) >= 2 and k == 1 and (test(_X_WIN2, t) or dash_pair) and test(_X_WIN2_GAP, sub(_X_YEAR_COMMA, t[raw[0]['end']:rd['start']], '', True)):
                cat = 'funding' if fund_lead or cat == 'funding' else 'deadline'
            # "Interviews: 3-7 March", "Offers released 1 April - 30 April": the second date keeps the first's kind
            if k > 0 and test(_X_RANGE_GAP, sub(_X_YEAR_COMMA, t[raw[k - 1]['end']:rd['start']], '', True)) and prev_cat in ('interview', 'decision', 'deposit', 'start'):
                cat = prev_cat
            if cat == 'other' and not funding_window_start and (cl['scores']['deadline'] > 0 or test(_X_APPLY, t + ' ' + s['heading'] + ' ' + col_head)):
                cat = 'deadline'
            if closure or event_line:
                cat = 'other'
            # a module's "Assessment due" column is coursework, not an application date
            if test(_X_COURSEWORK_COLUMN, col_head) and not test(_X_APPL, col_head):
                cat = 'other'
            prev_cat = cat
            time_text = masked[rd['end']:raw[k + 1]['start'] if k + 1 < len(raw) else len(masked)]
            if rd.get('time'):
                tm = {'h': parse_int(rd['time'][:2]), 'mi': parse_int(rd['time'][3:]), 'note': ''}
            else:
                tm = find_time(time_text) or find_time(masked[before_start:rd['start']]) or (find_time(masked) if len(raw) == 1 else None)
            zone = seg_zone['zone'] if seg_zone else page_zone['zone']
            zone_source = 'stated' if seg_zone else page_zone['source']
            before_own = (sub(_X_FOR_WHO, before, '', True) if k > 0 else before)[-45:]
            # a column headed "EU/EEA" or "non-EU/EEA" or "International students" names who the date is for
            aud = col_audience(col_head) if col_head else 'all'
            if aud == 'all':
                aud = audience_of(before_own)
            if aud == 'all':
                aud = audience_of(_CLAUSE_END.split(after[:45])[0])
            if aud == 'all' and len(raw) == 1:
                aud = audience_of(t if len(t) < 160 else before)
            # "Domestic applicants may apply until 31 January for Trimester 1 and 15 June for Trimester 2"
            if aud == 'all' and len(raw) > 1:
                aud = audience_of(t[:raw[0]['start']])
            # a heading such as "International applicants" (not a logo's "University home")
            if aud == 'all' and s['heading'] and len(s['heading'].split(' ')) <= 6 and test(_X_AUDIENCE_HEADING, s['heading']):
                aud = audience_of(s['heading'])
            # "the final closing date for all applicants is 31 July"
            if test(_X_ALL_APPLICANTS, before_own + ' ' + after[:45]):
                aud = 'all'
            # "apply for the MSc by 12 February and complete the studentship form by 26 February": two kinds
            own_separate = test(_X_OWN_SEPARATE, before)
            own_application = test(_X_OWN_APPLICATION, before)
            funding_linked = cat == 'deadline' and (test(CAT_RE['funding'], after) or test(CAT_RE['funding'], before))
            rnd = round_of(before) or round_of(col_head) or round_of(t if len(t) < 120 else '') or round_of(s['heading'] if s['heading'] and test(_X_ROUNDISH, s['heading']) else '')
            late_here = ((late_window and test(_X_LATE, before + ' ' + (t if len(raw) == 1 else '')) and not test(_X_NO_LATE, t))
                         or test(_X_LATE_COLUMN, col_head))
            date = iso_date(rd['y'], rd['m'], rd['d'])
            dates.append({
                'id': hash(t + '|' + jstr(rd['start']) + '|' + date),
                'date': date,
                'time': pad2(tm['h']) + ':' + pad2(tm['mi']) if tm else None,
                'timeNote': tm['note'] if tm and tm['note'] else '',
                'zone': zone,
                'zoneSource': zone_source,
                'category': cat,
                'round': ({'n': None, 'label': 'Late'} if late_here and (not rnd or test(_X_LATE_HEADER, col_head)) else rnd) if cat == 'deadline' else None,
                'funding': cat == 'funding' or funding_linked,
                'fundingKind': ('separate' if own_separate else 'application' if own_application or funding_application else 'separate') if cat == 'funding' else ('application' if funding_linked else None),
                'audience': aud,
                'snippet': t,
                'yearGuessed': rd.get('yearFrom') == 'guess',
                'ambiguous': rd['form'] == 'numeric-ambiguous' and not truthy(o.get('dayFirst')),
                'include': cat != 'other',
                'derived': False,
                'note': '',
            })
    return dates


_PT_RULE = jre(r'(?:deadlines?|rounds?|applications?|dates?)\b[^.]{0,40}\b(?:are|is|close|closes|fall|at)\b', 'i')


def apply_page_time(dates: List[dict], segs: List[dict], hint: Optional[dict] = None) -> None:
    """'All deadlines are at 12:00 noon UK time.' said once for a whole table of dates."""
    rule = None
    for s in segs:
        if rule:
            break
        t = s['text']
        if find_dates(t):
            continue
        if not test(_PT_RULE, t):
            continue
        tm = find_time(t)
        if tm:
            rule = {'time': pad2(tm['h']) + ':' + pad2(tm['mi']), 'note': tm['note'], 'zone': find_zone(t, hint), 'text': t}
    if not rule:
        return
    for d in dates:
        if d['time'] or d['category'] not in ('deadline', 'funding', 'reference'):
            continue
        d['time'] = rule['time']
        d['timeNote'] = rule['note']
        if rule['zone'] and d['zoneSource'] != 'stated':
            d['zone'], d['zoneSource'] = rule['zone']['zone'], 'stated'
        d['note'] = d['note'] or ('Time from: "' + rule['text'] + '"')


_MF_SUBMIT = jre(r'submit[^.]{0,40}application[^.]{0,30}\bby the (?:scholarship |funding |above |stated |same )?(?:deadline|date)|application[^.]{0,40}\bsubmit(?:ted)? by the (?:scholarship |funding |above |stated |same )?(?:deadline|date)', 'i')
_MR_CLAUSE_END = jre(r'\s+and\s+(?:is|are)\b|,|;|\s+but\b', 'i')
_MR_EVERYONE = jre(r'\b(?:all|any|every)\s+(?:applicants|students|candidates)\b|\beveryone\b|\banyone\b', 'i')
_MF_IN_ROUND = jre(r'\bin (round) (\d)\b', 'i')
_MR_ROUND_FOR = jre(r'\b(?:round|stage)\s*(\d|one|two|three|four)\b[^.]{0,30}?\b(?:is|are)\s+(?:only\s+)?(?:open|available|restricted|limited)\s+(?:only\s+)?to\s+([^.;]+)', 'i')
_MF_ROUND = jre(r'(?:by|in|before|up to|until)\s+(?:the\s+)?(?:round|stage)\s*(\d|one|two|three|four)\b|(?:round|stage)\s*(\d|one|two|three|four)\s+(?:deadline|or earlier)', 'i')


_MF_NAMED = jre(r'\b(?:in|by|during|before) the (early|priority|first|main|second) (?:round|deadline)\b', 'i')
_MF_CONSIDERED = jre(r'considered|eligible|automatically', 'i')


def mark_round_audiences(dates: List[dict], segs: List[dict]) -> None:
    """"Round 1 is open only to UK citizens": that round's dates are for that audience."""
    for s in segs:
        m = _MR_ROUND_FOR.search(s['text'])
        if not m:
            continue
        who = _MR_CLAUSE_END.split(m.group(2))[0]
        if test(_MR_EVERYONE, who):
            continue
        aud = audience_of(who)
        if aud == 'all':
            continue
        n = to_number(m.group(1))
        for d in dates:
            if d.get('round') and d['round'].get('n') == n and d['audience'] == 'all':
                d['audience'] = aud


def mark_funding_rounds(dates: List[dict], segs: List[dict]) -> None:
    for i, s in enumerate(segs):
        t = s['text']
        # "...Scholarship: applications close 15 January. Your programme application must be submitted by the same date."
        after_funding = i > 0 and segs[i - 1]['line'] == s['line'] and test(CAT_RE['funding'], segs[i - 1]['text'])
        if not test(CAT_RE['funding'], t + ' ' + s['heading']) and not after_funding:
            continue
        named = _MF_NAMED.search(t) or _MF_IN_ROUND.search(t)
        if named and test(_MF_CONSIDERED, t):
            lab = 'round ' + named.group(2) if named.re is _MF_IN_ROUND else lower(named.group(1))
            for d in dates:
                rnd = d.get('round')
                if d['category'] == 'deadline' and rnd and (lower(rnd['label']) == lab or (rnd.get('n') == 1 and lab in ('first', 'early', 'priority'))):
                    d['funding'], d['fundingKind'] = True, 'application'
                    d['note'] = d['note'] or ('keeps you in the running for funding: ' + trim(t)[:120])
        if not test(CAT_RE['funding'], t) and not after_funding:
            continue
        if not find_dates(t) and test(_MF_SUBMIT, t):
            for d in dates:
                if d['category'] == 'funding':
                    d['fundingKind'] = 'application'
                    d['note'] = d['note'] or 'The full application must be in by this date to be considered for funding.'
        m = _MF_ROUND.search(t)
        if not m:
            continue
        n = to_number(m.group(1) or m.group(2))
        for d in dates:
            if d['category'] == 'deadline' and d['round'] and d['round'].get('n') is not None and d['round']['n'] <= n:
                d['funding'], d['fundingKind'] = True, 'application'
                d['note'] = d['note'] or ('keeps you in the running for funding: ' + trim(t)[:120])


_RP_HTML_NAME = jre(r'\.html?$', 'i')
_RP_ZONE_LINE = jre(r'deadline|clos(?:e|es|ing)\b|apply|applications?|bewerbungs', 'i')
_RP_ALL_DATES = jre(r'\ball (?:deadlines|dates|times)\b', 'i')
_RP_APPLICATION_WORD = jre(r'\bround\b|\bapplication|\bdeadline|\bclosing\b', 'i')
_RP_BRACKETS = jre(r'\s*\([^)]*\)')
_RP_PROGRAMME_COLUMN = jre(r'programme|program|course|degree|subject', 'i')
_RP_US_DATE = jre(r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4}')
_RP_URL = jre(r'''\bhttps?:\/\/[^\s<>"')]+''', 'i')
_RP_URL_END = jre(r'[.,;]+$')
_RP_INTERVIEW = jre(r'interview', 'i')
_RP_POSSIBLE = jre(r'may be|might be|some|shortlisted|selected|possible', 'i')
_RP_INT_SENT = jre(r'[^.]*interview[^.]*', 'i')
_RP_INT_LINE = jre(r'[^.\n]*interview[^.\n]*', 'i')


def read_programme(inp: dict, as_of_local: dict, opts: Optional[dict] = None) -> dict:
    """Read one programme page ({name, text, kind?}) into a programme."""
    opts = opts or {}
    raw = to_js(jstr(inp['text']) if inp.get('text') is not None else '')
    name = to_js(jstr(inp['name'])) if truthy(inp.get('name')) else ''
    mhtml = mhtml_to_html(raw) if looks_like_mhtml(raw) else None
    saved_from = mhtml_url(raw) if mhtml is not None else ''
    if mhtml is not None:
        raw = mhtml
    is_html = mhtml is not None or inp.get('kind') == 'html' or test(_RP_HTML_NAME, name) or looks_like_html(raw)
    meta = html_meta(raw) if is_html else {'title': '', 'url': ''}
    text = clean_text(html_to_text(raw) if is_html else raw)
    segs = segment(text)
    names = guess_title(text, meta, name or None)
    hint = {'irish': irish_page(text)}
    # a zone on a deadline line first, then one on any line with a date (an open evening's "GMT" is a weak clue)
    # a scholarship's own zone ("close 15 January, 23:59 AoE") is not the page's
    page_zone_found = funding_zone = None
    for s in segs:
        if page_zone_found:
            break
        if not test(_RP_ZONE_LINE, s['text']):
            continue
        zf0 = find_zone(s['text'], hint)
        fpos, apos = _search_index(CAT_RE['funding'], s['text']), _search_index(_RP_APPLICATION_WORD, s['text'])
        if zf0 and fpos >= 0 and (apos < 0 or fpos < apos) and not test(_RP_ALL_DATES, s['text']):
            funding_zone = funding_zone or zf0
            continue
        page_zone_found = zf0
    if not page_zone_found:
        page_zone_found = next((z for z in (find_zone(s['text'], hint) for s in segs if find_dates(s['text']) and not test(CAT_RE['funding'], s['text'])) if z), None)
    # CET or EET says nothing about the country; GMT on a UK page means UK time
    loose = bool(page_zone_found) and (page_zone_found['fixed'] or page_zone_found['zone'].startswith('UTC') or page_zone_found['zone'] in ('GMT', 'Europe/Paris', 'Europe/Helsinki'))
    country = guess_country(text, (zone_info(page_zone_found['zone']) or {}).get('country') if page_zone_found and not loose else None)
    if page_zone_found:
        page_zone = {'zone': page_zone_found['zone'], 'source': 'page'}
    elif country and COUNTRY_ZONE.get(country):
        page_zone = {'zone': COUNTRY_ZONE[country], 'source': 'country'}
    elif funding_zone:
        page_zone = {'zone': funding_zone['zone'], 'source': 'page'}
    else:
        page_zone = {'zone': opts.get('userZone') or 'Europe/London', 'source': 'yours'}
    if (loose and country and COUNTRY_ZONE.get(country)
            and offset_at(COUNTRY_ZONE[country], date_utc(as_of_local['y'], 0, 15)) == (zone_info(page_zone_found['zone']) or {}).get('std')):
        page_zone = {'zone': COUNTRY_ZONE[country], 'source': 'page'}
    us_dates = country == 'United States' or test(_RP_US_DATE, text)
    # one clearly day-first date ("15-01-2027") settles the order for the rest of the page
    day_first = not us_dates and any(d['form'] == 'numeric-uk' and d['d'] > 12 and valid_date(d['y'], d['m'], d['d']) for d in find_dates(text))
    dates = extract_dates(segs, page_zone, as_of_local, {'usDates': us_dates, 'irish': hint['irish'], 'dayFirst': day_first})
    apply_page_time(dates, segs, hint)
    mark_funding_rounds(dates, segs)
    mark_round_audiences(dates, segs)
    # a table of several programmes: keep the dates on this programme's row
    # "MSc A (home fee status)" and "MSc A (international fee status)" are one programme;
    # a modules table ("MSc Group Project | 30 credits") is not a list of programmes
    def row_name(d):
        return '' if ' | ' not in d['snippet'] else trim(sub(_RP_BRACKETS, d['snippet'].split(' | ')[0], ''))
    row_seg = {sg['text']: sg for sg in segs if sg.get('columns')}
    row_progs: List[str] = []
    for d in dates:
        c, sg = row_name(d), row_seg.get(d['snippet'])
        if not c or not test(DEGREE_START, c) or d['category'] not in ('deadline', 'funding'):
            continue
        if sg and sg.get('columns') and sg['columns'][0] and not test(_RP_PROGRAMME_COLUMN, sg['columns'][0]):
            continue
        if c not in row_progs:
            row_progs.append(c)
    other_programmes: List[str] = []
    if len(row_progs) > 1:
        chosen = next((c for c in row_progs if lower(c) == lower(names['title'])), None) or row_progs[0]
        names['title'] = chosen
        other_programmes = [c for c in row_progs if c != chosen]
        for d in dates:
            c = row_name(d)
            if c and c in other_programmes:
                d['include'] = False
                d['note'] = 'For ' + c + ', another programme on this page.'
    url_m = _RP_URL.search(text)
    docs = parse_documents(segs)
    refs = parse_references(segs)
    prompts = parse_prompts(segs)
    statement_limit = docs['statement']['limit'] if docs.get('statement') else None
    if docs.get('statement') and not statement_limit:
        # "It should be no more than 800 words." in the next sentence
        for i, s in enumerate(segs):
            if test(DOC_BY_KEY['statement']['re'], s['text']):
                near = (segs[i + 1]['text'] if i + 1 < len(segs) else '') + ' ' + (segs[i + 2]['text'] if i + 2 < len(segs) else '')
                lims = find_limits(s['text'] + ' ' + near)
                if lims:
                    statement_limit = {'min': lims[0]['min'], 'max': lims[0]['max'], 'unit': lims[0]['unit'], 'spaces': lims[0]['spaces'], 'text': lims[0]['text']}
                    docs['statement']['limit'] = statement_limit
                    break
    offer_first = find_offer_first(segs)
    decision = find_decision_weeks(segs)
    interview = None
    if test(_RP_INTERVIEW, text):
        sent, line = _RP_INT_SENT.search(text), _RP_INT_LINE.search(text)
        interview = {'likely': 'possible' if test(_RP_POSSIBLE, sent.group(0) if sent else '') else 'expected', 'snippet': squash(line.group(0) if line else '')}
    p = {
        'id': 'p' + hash(name + '|' + text[:2000]),
        'title': names['title'],
        'institution': names['institution'] or ('Unnamed institution (' + country + ')' if country else 'Unnamed institution'),
        'country': country,
        'zone': page_zone['zone'],
        'zoneSource': page_zone['source'],
        'audience': 'auto',
        'url': meta['url'] or saved_from or (sub(_RP_URL_END, url_m.group(0), '', True) if url_m else ''),
        'source': {'name': name or 'Pasted text', 'kind': 'mhtml' if mhtml is not None else 'html' if is_html else 'text', 'chars': len(text)},
        'dates': dates,
        'rolling': find_rolling(text),
        'offerFirst': {'text': offer_first['text'], 'weeks': decision['weeks'] if decision else None, 'weeksText': decision['text'] if decision else ''} if offer_first else None,
        'decisionWeeks': decision['weeks'] if decision else None,
        'references': refs,
        'documents': docs,
        'prompts': prompts,
        'topics': topics_of(' '.join(prompts)),
        'academic': parse_academic(segs),
        'english': parse_english(segs),
        'fees': parse_fees(segs),
        'interview': interview,
        'start': find_start(segs, as_of_local) or start_from_dates(dates),
        'status': 'not-started',
        'notes': '',
        'readAt': iso_date(as_of_local['y'], as_of_local['m'], as_of_local['d']),
    }
    if other_programmes:
        p['otherProgrammes'] = other_programmes
    p['warnings'] = programme_warnings(p)
    return p


def plain_date(iso: str) -> str:
    """'2027-01-15' as '15 January 2027'."""
    return jstr(parse_int(iso[8:10])) + ' ' + MONTHS[parse_int(iso[5:7]) - 1] + ' ' + iso[:4]


_PW_YEAR_END = jre(r' \d{4}$')
_INTAKE_MONTHS = 'January|February|March|April|May|June|July|August|September|October|November|December|Fall|Autumn|Spring|Winter|Summer'
_PW_INTAKE = jre(r'\b(trimester|semester|term)\s*(\d)\b|\b(' + _INTAKE_MONTHS + r')(?:\s+\d{4})?\s+(?:intake|entry|admission)\b|\bfor\s+(' + _INTAKE_MONTHS + r')\s+(?:\d{4}\s+)?(?:start|starts)\b', 'i')


def intakes_in(dates: List[dict]) -> List[str]:
    # "Trimester 1 ... Trimester 2", "for September admission ... for January admission"
    def cap(w):
        return w[:1].upper() + lower(w)[1:]
    out: List[str] = []
    for d in dates:
        for m in _PW_INTAKE.finditer(jstr(d['snippet']) if truthy(d.get('snippet')) else ''):
            season = lower(m.group(3) or m.group(4) or '')
            mon = 'September' if season in ('autumn', 'fall') else cap(season) if season else ''
            lab = cap(m.group(1)) + ' ' + m.group(2) if m.group(1) else mon + ' intake'
            if lab not in out:
                out.append(lab)
    return out


def programme_warnings(p: dict) -> List[str]:
    w = []
    app = [d for d in p['dates'] if d.get('include') and d.get('category') == 'deadline']
    if not app and not p.get('rolling'):
        w.append('No application deadline found: add it by hand.')
    for d in p['dates']:
        if not d.get('include'):
            continue
        if d.get('ambiguous'):
            w.append('Read ' + plain_date(d['date']) + ' as day first; the page could mean it the other way round (month first): check it.')
        if d.get('yearGuessed') and d.get('category') in ('deadline', 'funding'):
            w.append('No year given for ' + sub(_PW_YEAR_END, plain_date(d['date']), '', True) + ': read as ' + d['date'][:4] + '.')
    intakes = intakes_in(app)
    if len(intakes) > 1:
        w.append('More than one intake (' + ', '.join(intakes) + '): the board counts the earliest deadline still open, to be safe. If you want a later intake, untick the earlier dates under Dates.')
    others = p.get('otherProgrammes')
    if others:
        w.append('This page lists ' + jstr(len(others) + 1) + ' programmes. Only the dates for ' + jstr(p.get('title')) + ' are used; to apply to ' + ' or '.join(jstr(o) for o in others)
                 + ' instead, switch its dates on under Dates and these off.')
    if p.get('zoneSource') == 'yours':
        w.append('No time zone found on the page: deadlines are read as your own time.')
    if p.get('references') is None:
        w.append('Nothing about references found: say how many are needed.')
    if not p['documents'].get('statement'):
        w.append('No statement found: add one if the portal asks for it.')
    return w


def _empty_fees() -> dict:
    return {'application': None, 'none': False, 'waiver': False, 'deposit': None, 'tuition': [], 'snippet': ''}


def new_manual_programme(fields: Optional[dict], as_of_local: Optional[dict], user_zone: Optional[str]) -> dict:
    f = fields or {}
    g = lambda k: f.get(k) if truthy(f.get(k)) else None  # noqa: E731
    zone = g('zone') or (g('country') and COUNTRY_ZONE.get(f['country'])) or user_zone or 'Europe/London'
    pid = 'p' + hash('manual|' + jstr(g('institution') or '') + '|' + jstr(g('title') or '') + '|' + jstr(g('seed') or ''))
    p = {
        'id': pid, 'title': g('title') or 'New programme', 'institution': g('institution') or '', 'country': g('country'),
        'zone': zone, 'zoneSource': 'stated' if g('zone') else 'yours', 'audience': 'auto', 'url': g('url') or '',
        'source': {'name': g('sourceName') or 'Typed in', 'kind': 'manual', 'chars': 0},
        'dates': [], 'rolling': False, 'offerFirst': None, 'decisionWeeks': None, 'references': None, 'documents': {}, 'prompts': [], 'topics': [],
        'academic': None, 'english': None, 'fees': _empty_fees(),
        'interview': None, 'start': None, 'status': g('status') or 'not-started', 'notes': g('notes') or '',
        'readAt': iso_date(as_of_local['y'], as_of_local['m'], as_of_local['d']) if as_of_local else '',
    }
    if g('deadline'):
        p['dates'].append({'id': hash(pid + jstr(f['deadline'])), 'date': f['deadline'], 'time': g('time'), 'timeNote': '', 'zone': zone, 'zoneSource': p['zoneSource'], 'category': 'deadline',
                           'round': None, 'funding': False, 'fundingKind': None, 'audience': 'all', 'snippet': g('deadlineSource') or 'Typed in', 'yearGuessed': False, 'ambiguous': False,
                           'include': True, 'derived': False, 'note': ''})
    if g('fee') and _get(f['fee'], 'amount') is not None:
        p['fees']['application'] = f['fee']
    p['warnings'] = programme_warnings(p)
    return p


# ------------------------------------------------------------------ re-reading a page that has changed
CAT_LABEL = {'deadline': 'Deadline', 'funding': 'Funding deadline', 'reference': 'References due', 'open': 'Applications open', 'interview': 'Interview',
             'decision': 'Decision', 'deposit': 'Deposit', 'start': 'Start', 'other': 'Date'}
_PASTED = jre(r'^Pasted')


def date_label(d: dict) -> str:
    rnd = d.get('round')
    if truthy(rnd):
        base = jstr(rnd.get('label')) + (' deadline' if d.get('category') == 'deadline' else '')
    else:
        base = CAT_LABEL.get(jstr(d.get('category'))) or 'Date'
    if truthy(d.get('audience')) and d['audience'] != 'all':
        base += ' (' + jstr(d['audience']) + ')'
    return base


def date_text(d: dict) -> str:
    return fmt_day(tt_local(jstr(d.get('date')))) + (' ' + jstr(d['time']) + ' ' + abbr_at(d.get('zone'), date_instant(d)) if truthy(d.get('time')) else '')


def same_programme(a: dict, b: dict) -> bool:
    sa, sb = a.get('source'), b.get('source')
    if truthy(sa) and truthy(sb) and truthy(sa.get('name')) and sa.get('name') == sb.get('name') and not test(_PASTED, jstr(sa['name'])):
        return True
    return similarity(a.get('institution'), b.get('institution')) >= 0.99 and similarity(a.get('title'), b.get('title')) >= 0.6


def compare_programs(old_p: dict, new_p: dict) -> List[dict]:
    """What changed between two reads of a page, as [{kind, text}] in plain English."""
    changes: List[dict] = []

    def push(kind, text):
        changes.append({'kind': kind, 'text': text})

    def key(d):
        return jstr(d.get('category')) + '|' + (jstr(d['round'].get('label')) if truthy(d.get('round')) else '') + '|' + jstr(d.get('audience') or 'all')

    def kept(p):
        return [d for d in p['dates'] if d.get('include') is not False and not truthy(d.get('derived')) and d.get('snippet') != 'Added by you']
    olds, news = kept(old_p), kept(new_p)
    used = set()
    for o in olds:
        match = None
        for i, n in enumerate(news):
            if match is None and i not in used and key(n) == key(o) and n.get('date') == o.get('date'):
                match = i
        if match is None:
            match = next((i for i, n in enumerate(news) if i not in used and key(n) == key(o)), None)
        if match is None:
            push('removed', date_label(o) + ' of ' + date_text(o) + ' is no longer on the page.')
            continue
        used.add(match)
        n = news[match]
        if n.get('date') != o.get('date') or (n.get('time') or '') != (o.get('time') or '') or n.get('zone') != o.get('zone'):
            push('moved', date_label(o) + ' moved from ' + date_text(o) + ' to ' + date_text(n) + '.')
    for i, n in enumerate(news):
        if i not in used:
            push('added', 'New: ' + date_label(n) + ', ' + date_text(n) + '.')

    def docs(p):
        return p.get('documents') or {}

    def sl(p):
        st = docs(p).get('statement')
        return describe_limit(st['limit']) if truthy(st) and truthy(st.get('limit')) else 'no limit'
    if (truthy(docs(old_p).get('statement')) or truthy(docs(new_p).get('statement'))) and sl(old_p) != sl(new_p):
        push('statement', 'Statement limit changed from ' + sl(old_p) + ' to ' + sl(new_p) + '.')
    op, np_ = '\n'.join(old_p.get('prompts') or []), '\n'.join(new_p.get('prompts') or [])
    if op != np_ and np_:
        push('statement', 'The statement questions changed: ' + jstr(len(new_p.get('prompts') or [])) + ' now (' + jstr(len(old_p.get('prompts') or [])) + ' before).')

    def rr(p):
        r = p.get('references')
        if not r:
            return 'not stated'
        if r.get('none'):
            return 'none'
        return ('?' if r.get('count') is None else jstr(r['count'])) + (' (' + jstr(r['academic']) + ' academic)' if truthy(r.get('academic')) else '') + (', ' + jstr(r['method']) if truthy(r.get('method')) else '')
    if rr(old_p) != rr(new_p):
        push('references', 'References changed from ' + rr(old_p) + ' to ' + rr(new_p) + '.')
    for dt in DOC_TYPES:
        a, b = docs(old_p).get(dt['key']), docs(new_p).get(dt['key'])
        sa, sb = jstr(a.get('status')) if a else 'not asked for', jstr(b.get('status')) if b else 'not asked for'
        if sa != sb and dt['key'] != 'statement':
            push('documents', dt['label'] + ': ' + sa + ' before, ' + sb + ' now.')

    def fee(p):
        f = p.get('fees') or {}
        return fmt_money(jget(f['application'], 'amount'), jget(f['application'], 'currency')) if truthy(f.get('application')) else 'none' if truthy(f.get('none')) else 'not stated'
    if fee(old_p) != fee(new_p):
        push('fees', 'Application fee changed from ' + fee(old_p) + ' to ' + fee(new_p) + '.')

    def cls(p):
        a = p.get('academic')
        return jstr(a.get('minClass') or '') + (' GPA ' + jstr(a['gpa']) if truthy(a.get('gpa')) else '') if a else 'not stated'
    if cls(old_p) != cls(new_p):
        push('requirements', 'Degree requirement changed from ' + cls(old_p) + ' to ' + cls(new_p) + '.')

    def eng(p):
        e = p.get('english')
        if not e:
            return 'not stated'
        tests = e.get('tests') or {}
        return ', '.join(k + ' ' + jstr(tests[k].get('overall')) for k in sorted(tests)) or 'stated'
    if eng(old_p) != eng(new_p):
        push('requirements', 'English requirement changed from ' + eng(old_p) + ' to ' + eng(new_p) + '.')
    if truthy(old_p.get('rolling')) != truthy(new_p.get('rolling')):
        push('dates', 'Now says it admits on a rolling basis.' if truthy(new_p.get('rolling')) else 'No longer says it admits on a rolling basis.')
    return changes


def apply_reread(old_p: dict, new_p: dict, today_iso: str) -> dict:
    """Take the newly read page but keep what the user decided: status, notes, overrides,
    dates they added, and the id (so referees and drafts stay linked)."""
    changes = compare_programs(old_p, new_p)
    merged = clone(new_p)
    merged['id'] = old_p['id']
    for k in ('status', 'notes', 'audience', 'trackerDeadline', 'trackerStatusText'):
        if old_p.get(k) is not None:
            merged[k] = old_p[k]
    if truthy(old_p.get('title')) and truthy(old_p.get('source')) and old_p['source'].get('kind') == 'manual':
        merged['title'] = old_p['title']
    if not truthy(merged.get('url')) and truthy(old_p.get('url')):
        merged['url'] = old_p['url']
    for d in old_p['dates']:
        if d.get('snippet') == 'Added by you':
            merged['dates'].append(clone(d))
    merged['history'] = ((old_p.get('history') or []) + ([{'day': today_iso, 'changes': [c['text'] for c in changes]}] if changes else []))[-10:]
    merged['warnings'] = programme_warnings(merged)
    return {'programme': merged, 'changes': changes}


# ------------------------------------------------------------------ the deadline that binds
def date_instant(d: dict):
    ds = jstr(d.get('date'))
    y, m, dd = parse_int(ds[0:4]), parse_int(ds[5:7]), parse_int(ds[8:10])
    hh, mi = 23, 59
    if truthy(d.get('time')):
        ts = jstr(d['time'])
        hh, mi = parse_int(ts[0:2]), parse_int(ts[3:5])
    return local_to_utc(d.get('zone') or 'UTC', y, m, dd, hh, mi)


EU_EEA = ['Austria', 'Belgium', 'Bulgaria', 'Croatia', 'Cyprus', 'Czechia', 'Denmark', 'Estonia', 'Finland', 'France', 'Germany', 'Greece', 'Hungary', 'Ireland', 'Italy', 'Latvia',
          'Lithuania', 'Luxembourg', 'Malta', 'Netherlands', 'Poland', 'Portugal', 'Romania', 'Slovakia', 'Slovenia', 'Spain', 'Sweden', 'Iceland', 'Liechtenstein', 'Norway']


def audience_for(p: dict, profile: Optional[dict]) -> str:
    if p.get('audience') in ('home', 'international'):
        return p['audience']
    if not p.get('country') or not profile or not profile.get('homeCountry'):
        return 'all'
    if p['country'] == profile['homeCountry']:
        return 'home'
    # EU and EEA citizens use the EU/EEA dates and fees anywhere else in the EU and EEA
    return 'home' if p['country'] in EU_EEA and profile['homeCountry'] in EU_EEA else 'international'


def dates_for(p: dict, aud: str) -> List[dict]:
    inc = [d for d in p['dates'] if d.get('include') is not False]
    if aud == 'all':
        return inc
    other = 'international' if aud == 'home' else 'home'
    # Drop the other audience's dates only when the page gives dates for yours (or for everyone).
    covered = any(d.get('category') == 'deadline' and d.get('audience') != other for d in inc)
    if not covered:
        return inc
    return [d for d in inc if d.get('audience') != other]


def binding_deadline(p: dict, profile: Optional[dict], as_of_ms) -> dict:
    profile = profile or {}
    aud = audience_for(p, profile)
    ds = [{'d': d, 'ms': date_instant(d)} for d in dates_for(p, aud)]

    # a late window ("if places remain") counts only once every real deadline has passed
    def is_late(x):
        return truthy(x['d'].get('round')) and _o(x['d']['round']).get('label') == 'Late'
    app = [x for x in ds if x['d'].get('category') == 'deadline' and not is_late(x)]
    if not any(x['ms'] > as_of_ms for x in app):
        app = app + [x for x in ds if x['d'].get('category') == 'deadline' and is_late(x)]
    funding_app = [x for x in ds if (x['d'].get('category') == 'deadline' and truthy(x['d'].get('funding'))) or (x['d'].get('category') == 'funding' and x['d'].get('fundingKind') == 'application')]
    separate = [x for x in ds if x['d'].get('category') == 'funding' and x['d'].get('fundingKind') != 'application']
    derived = None
    offer_first = _o(p.get('offerFirst'))
    if truthy(p.get('offerFirst')) and separate:
        weeks = offer_first.get('weeks') if truthy(offer_first.get('weeks')) else 6
        target = _sort_by_number(separate, lambda x: x['ms'])[0]
        td = target['d']
        derived = {'d': {'id': 'derived-' + jstr(td.get('id')), 'date': '', 'time': td.get('time'), 'zone': td.get('zone'), 'category': 'deadline', 'funding': True, 'fundingKind': 'application',
                         'derived': True, 'round': None, 'snippet': offer_first.get('text'),
                         'note': 'The funding needs an offer first and offers take up to ' + jstr(weeks) + ' weeks, so apply by this date.'},
                   'ms': target['ms'] - num(weeks) * 7 * DAY}
        l = utc_to_local(td.get('zone'), derived['ms'])
        derived['d']['date'] = iso_date(l['y'], l['m'], l['d'])
        funding_app.append(derived)

    def future(arr):
        return _sort_by_number([x for x in arr if x['ms'] > as_of_ms], lambda x: x['ms'])
    app_f, fund_f, sep_f = future(app), future(funding_app), future(separate)
    opens = _sort_by_number([x for x in ds if x['d'].get('category') == 'open' and x['ms'] > as_of_ms], lambda x: x['ms'])
    res: Dict[str, Any] = {'multiIntake': False, 'audience': aud, 'binding': None, 'kind': None, 'reason': '', 'short': '', 'earliest': app_f[0] if app_f else None, 'final': app_f[-1] if app_f else None,
                           'lastChance': None, 'fundingSeparate': sep_f, 'closed': False, 'rolling': truthy(p.get('rolling')), 'opens': opens[0] if opens else None, 'derived': derived, 'alternatives': []}
    need_funding = truthy(profile.get('needFunding'))
    if need_funding and fund_f:
        keep = fund_f[-1]
        if res['final'] and keep['ms'] > res['final']['ms']:
            keep = res['final']
        res['lastChance'] = keep
    else:
        res['lastChance'] = res['final']
    # two intakes on one page: the earliest still open, to be safe
    multi_intake = len(intakes_in([x['d'] for x in app])) > 1 and len(app_f) > 1
    pref = 'earliest' if profile.get('aim') == 'earliest' or multi_intake else 'last-safe'
    if pref == 'earliest':
        pick = res['earliest'] if res['earliest'] and res['lastChance'] and res['earliest']['ms'] < res['lastChance']['ms'] else (res['lastChance'] or res['earliest'])
    else:
        pick = res['lastChance']
    fund_only = [x for x in fund_f if need_funding or not truthy(x['d'].get('derived'))]
    if not pick and fund_only and not app_f:
        pick = fund_only[-1]
    if pick:
        pd = pick['d']
        rnd = pd.get('round')
        res['binding'] = pick
        if truthy(pd.get('derived')):
            res['short'] = 'apply early enough to hold an offer before the scholarship deadline'
        elif pd.get('category') == 'funding':
            res['short'] = 'the scholarship deadline'
        elif truthy(pd.get('funding')) and need_funding:
            res['short'] = lower(jget(rnd, 'label')) + ', the last date that keeps funding' if truthy(rnd) else 'the last date that keeps funding'
        else:
            res['short'] = lower(jget(rnd, 'label')) + ' deadline' if truthy(rnd) else 'the application deadline'
        if truthy(pd.get('derived')):
            res['kind'], res['reason'] = 'funding', pd.get('note')
        elif pd.get('category') == 'funding':
            res['kind'], res['reason'] = 'funding', 'Scholarship deadline: apply by then to be considered for funding.'
        elif truthy(pd.get('funding')) and need_funding:
            res['kind'], res['reason'] = 'funding', (jstr(jget(rnd, 'label')) + ': the last' if truthy(rnd) else 'The last') + ' deadline that keeps you in the running for funding.'
        elif multi_intake and pick is res['earliest']:
            res['multiIntake'] = True
            res['kind'], res['reason'] = 'round', 'This page has more than one intake: the earliest deadline still open. Untick the dates for an intake you are not applying for.'
        elif pref == 'earliest' and res['earliest'] and pick is res['earliest'] and len(app_f) > 1:
            res['kind'], res['reason'] = 'round', (jstr(jget(rnd, 'label')) if truthy(rnd) else 'Earliest round') + ': the earliest round still open (you chose to aim early).'
        elif len(app_f) > 1:
            res['kind'], res['reason'] = 'final', 'The last deadline still open' + (' (' + jstr(jget(rnd, 'label')) + ')' if truthy(rnd) else '') + '. Later rounds can fill up before it.'
        else:
            res['kind'], res['reason'] = 'deadline', 'The application deadline.'
        if not truthy(pd.get('time')):
            res['reason'] = jstr(res['reason']) + ' No time given, so read as 23:59 their time: aim for the day before.'
        elif truthy(pd.get('timeNote')):
            res['reason'] = jstr(res['reason']) + ' (' + jstr(pd['timeNote']) + ')'
        for x in app_f:
            if x is not pick:
                res['alternatives'].append(x)
        if truthy(rnd) and _o(rnd).get('label') == 'Late':
            res['reason'] = 'Only the late window is left, and it depends on places remaining: apply as soon as you can.'
        if need_funding and funding_app and not fund_f:
            res['fundingPassed'] = True
            res['reason'] = jstr(res['reason']) + ' The date that carried funding has passed: this application is for a place only.'
    elif truthy(p.get('rolling')):
        res['kind'] = 'rolling'
        tz = profile.get('timeZone') or 'Europe/London'
        rdays = profile.get('rollingDays') if truthy(profile.get('rollingDays')) else 28
        al = utc_to_local(tz, as_of_ms + num(rdays) * DAY)
        res['binding'] = {'d': {'id': 'rolling-' + p['id'], 'date': iso_date(al['y'], al['m'], al['d']), 'time': '23:59', 'zone': tz, 'category': 'deadline', 'derived': True,
                                'snippet': 'Rolling admissions', 'note': ''}, 'ms': local_to_utc(tz, al['y'], al['m'], al['d'], 23, 59)}
        res['short'] = 'a target date for rolling admissions'
        res['reason'] = 'Rolling admissions with no date left: a target ' + jstr(rdays) + ' days from today, because places go as they fill.'
    elif app:
        res['closed'], res['kind'] = True, 'closed'
        res['reason'] = 'Every deadline found has passed.'
    else:
        res['kind'] = 'none'
        res['reason'] = 'No deadline found yet.'
    return res


# ------------------------------------------------------------------ requirement checks
GPA_FOR_CLASS = {'First': 3.7, '2:1': 3.3, '2:2': 3.0, 'Third': 2.5}
PERCENT_FOR_CLASS = {'First': 70, '2:1': 60, '2:2': 50, 'Third': 40}


def class_from_profile(deg: Optional[dict]) -> Optional[str]:
    if not deg:
        return None
    c = deg.get('classification')
    if truthy(c) and isinstance(c, str) and CLASS_ORDER.get(c):
        return c
    if deg.get('percent') is not None and deg.get('percent') != '':
        pc = parse_float(deg['percent'])
        return 'First' if pc >= 70 else '2:1' if pc >= 60 else '2:2' if pc >= 50 else 'Third'
    if deg.get('gpa') is not None and deg.get('gpa') != '':
        g = parse_float(deg['gpa'])
        return 'First' if g >= 3.7 else '2:1' if g >= 3.3 else '2:2' if g >= 3.0 else 'Third'
    return None


_CR_COMPLETED = jre(r'complet|earned|obtained|awarded|graduated', 'i')


def _class_words(c: str) -> str:
    return 'a first' if c == 'First' else 'a ' + jstr(c)


_E_NON_NATIVE = jre(r'first language is not English|whose (?:first|native) language|non-native|not a native speaker|English is not your (?:first|native) language', 'i')


def check_requirements(p: dict, profile: Optional[dict], binding_ms, as_of_ms=None) -> List[dict]:
    profile = profile or {}
    out: List[dict] = []
    deg = profile.get('degree') if truthy(profile.get('degree')) else {}
    tz = profile.get('timeZone') or 'Europe/London'
    ac = p.get('academic')
    if ac:
        ac = _o(ac)
        need = ac.get('minClass')
        have = class_from_profile(deg)
        label = 'predicted' if truthy(deg.get('predicted')) else 'achieved'
        pct = ' (' + jstr(deg['percent']) + '%)' if truthy(deg.get('percent')) else ''
        dcls, dpc, dcountry = deg.get('classification'), deg.get('percent'), deg.get('country')
        from_foreign_percent = (not (truthy(dcls) and jstr(dcls) in CLASS_ORDER) and dpc is not None and dpc != '' and truthy(dcountry)
                                and dcountry != 'United Kingdom' and dcountry != 'Ireland')
        if truthy(need) and have and from_foreign_percent:
            out.append({'key': 'degree', 'level': 'check', 'title': 'Degree', 'text': 'They ask for ' + _class_words(need) + ' or equivalent. Your ' + jstr(dpc) + '% is on the ' + jstr(dcountry)
                        + ' scale, and each university converts differently: look up their equivalence for ' + jstr(dcountry) + '.', 'snippet': ac.get('snippet')})
        elif truthy(need) and have:
            text = 'They ask for ' + _class_words(need) + ' or equivalent; your ' + label + ' result is ' + _class_words(have) + pct + '.'
            if CLASS_ORDER[have] >= CLASS_ORDER.get(jstr(need), NAN):  # a property key is a string in JavaScript
                out.append({'key': 'degree', 'level': 'meets', 'title': 'Degree', 'text': text, 'snippet': ac.get('snippet')})
            else:
                out.append({'key': 'degree', 'level': 'short', 'title': 'Degree', 'text': text + ' Ask admissions whether they would still consider you before spending the fee.', 'snippet': ac.get('snippet')})
        elif truthy(ac.get('gpa')) and truthy(deg.get('gpa')):
            ok = parse_float(deg['gpa']) / num(deg.get('gpaScale') if truthy(deg.get('gpaScale')) else 4) >= ac['gpa'] / (ac.get('gpaScale') if truthy(ac.get('gpaScale')) else 4)
            out.append({'key': 'degree', 'level': 'meets' if ok else 'short', 'title': 'Degree', 'text': 'They ask for a GPA of ' + gpa_text(ac) + '; yours is ' + jstr(deg['gpa']) + '.', 'snippet': ac.get('snippet')})
        elif truthy(ac.get('gpa')) and have:
            eq = GPA_FOR_CLASS[have]
            out.append({'key': 'degree', 'level': 'meets' if eq >= ac['gpa'] else 'check', 'title': 'Degree', 'text': 'They ask for a GPA of ' + gpa_text(ac) + '. A UK ' + have + ' is usually treated as about ' + js_fixed(eq, 1) + ', but each university converts differently: check their equivalence page.', 'snippet': ac.get('snippet')})
        elif (truthy(ac.get('grade')) or ac.get('percent') is not None) and have:
            per = ac.get('percent')
            theirs = ('a ' + jstr(ac['grade']) + ' average' + (' (' + jstr(per) + '%)' if per is not None else '')) if truthy(ac.get('grade')) else 'an average of ' + jstr(per) + '%'
            out.append({'key': 'degree', 'level': 'check', 'title': 'Degree', 'text': 'They ask for ' + theirs + ' on their own grading scale. Grades convert differently between countries: look up their equivalence for a '
                        + ('first' if have == 'First' else have) + pct + ' before you pay the fee.', 'snippet': ac.get('snippet')})
        else:
            out.append({'key': 'degree', 'level': 'check', 'title': 'Degree', 'text': 'Entry requirement found but your degree result is not filled in under Your details.', 'snippet': ac.get('snippet')})
    e = p.get('english')
    if e:
        en = profile.get('english') if truthy(profile.get('english')) else {}
        waiver = e.get('waiver')
        wv = _o(waiver)
        waived = False
        if waiver and truthy(deg.get('englishTaught')):
            c = deg.get('country') if truthy(deg.get('country')) else ''
            if wv.get('ukOnly'):
                waived = c == 'United Kingdom'
            elif wv.get('englishMajority'):
                waived = c in ENGLISH_MAJORITY
            else:
                waived = True
        etests = e.get('tests') or {}
        tests = list(etests) if isinstance(etests, dict) else []
        en_test = en.get('test')
        if waived and truthy(deg.get('predicted')) and test(_CR_COMPLETED, jstr(jget(wv, 'text'))):
            out.append({'key': 'english', 'level': 'check', 'title': 'English', 'text': 'Probably waived, but the exemption is for a completed degree and yours is still in progress. Ask admissions whether it counts before you book a test.', 'snippet': wv.get('text')})
        elif waived:
            where = ' in ' + ('the UK' if deg['country'] == 'United Kingdom' else jstr(deg['country'])) if truthy(deg.get('country')) else ''
            out.append({'key': 'english', 'level': 'meets', 'title': 'English', 'text': 'Likely waived: your degree is taught in English' + where + ' and the page says such applicants are exempt. Keep the email or page that says so.', 'snippet': wv.get('text')})
        elif truthy(en_test) and en_test != 'none' and truthy(_get(etests, en_test)):
            req = _o(_get(etests, en_test))
            problems = []
            overall = en.get('overall')
            if req.get('overall') is not None and overall is not None and parse_float(overall) < req['overall']:
                problems.append('overall ' + jstr(overall) + ' is below ' + jstr(req['overall']))
            comps = req.get('components') if truthy(req.get('components')) else {}
            mine_all = en.get('components') if truthy(en.get('components')) else None
            for k in comps:
                mine = _get(mine_all, k) if mine_all is not None else None
                if comps[k] is not None and mine is not None and mine != '' and parse_float(mine) < comps[k]:
                    problems.append(k + ' ' + jstr(mine) + ' is below ' + jstr(comps[k]))
            expired = None
            validity = e.get('validity')
            if validity and truthy(en.get('date')):
                validity = _o(validity)
                ed = jstr(en['date'])
                ty, tmo, td = parse_int(ed[0:4]), parse_int(ed[5:7]), parse_int(ed[8:10])
                years = validity.get('years')
                exp_year = ty + years if not _bad(ty) and isinstance(years, (int, float)) else NAN
                expires_day = day_number(exp_year, tmo, _min(td, days_in_month(exp_year, tmo)) if not _bad(exp_year) and not _bad(tmo) else NAN)
                ref_day, ref_text = None, None
                if validity.get('from') == 'application' and truthy(binding_ms):
                    bl = utc_to_local(tz, binding_ms)
                    ref_day, ref_text = day_number(bl['y'], bl['m'], bl['d']), 'when you apply'
                elif p.get('start'):
                    st = _o(p['start'])
                    ref_day, ref_text = day_number(st.get('y'), st.get('m'), st.get('d') if truthy(st.get('d')) else 1), 'when the programme starts'
                if ref_day is not None and expires_day < ref_day:
                    ex = from_day_number(expires_day)
                    yw = (['', 'one', 'two', 'three'][years] if isinstance(years, int) and 0 <= years <= 3 else '') or years
                    lapsed = as_of_ms is not None and expires_day < js_floor((as_of_ms + offset_at(tz, as_of_ms) * MIN) / DAY)
                    expired = ('your ' + jstr(en_test) + ' from ' + fmt_day(tt_local(ed)) + ' will be more than ' + jstr(yw) + ' year' + ('' if years == 1 else 's') + ' old ' + ref_text
                               + ' (it ' + ('lapsed' if lapsed else 'lapses') + ' on ' + fmt_day(ex) + ')')
            if problems or expired:
                parts = problems[:]
                if expired:
                    parts.append(expired)
                out.append({'key': 'english', 'level': 'short', 'title': 'English', 'text': 'Not yet: ' + '; '.join(parts) + '. Book a new test now: results usually take about two weeks.', 'snippet': e.get('snippet'), 'needsTest': True})
            else:
                req_text = ' (' + jstr(req['overall']) + (' with component minimums' if comps else '') + ')' if req.get('overall') is not None else ''
                out.append({'key': 'english', 'level': 'meets', 'title': 'English', 'text': 'Your ' + jstr(en_test) + ' ' + jstr(en.get('overall')) + ' meets what they ask' + req_text + '.', 'snippet': e.get('snippet')})
        elif truthy(en_test) and en_test != 'none':
            listed = ', '.join(tests) if tests else 'an English requirement' + (' at ' + jstr(e['cefr']) if truthy(e.get('cefr')) else '')
            out.append({'key': 'english', 'level': 'check', 'title': 'English', 'text': 'They list ' + listed + '; your test is ' + jstr(en_test) + '. Check that they accept it and what score.', 'snippet': e.get('snippet')})
        elif waiver:
            out.append({'key': 'english', 'level': 'check', 'title': 'English', 'text': 'There is an exemption, but your details do not say your degree is taught in English. Check whether it applies to you.', 'snippet': wv.get('text')})
        elif ((test(_E_NON_NATIVE, jstr(e.get('snippet')) if truthy(e.get('snippet')) else '')
               and (profile.get('homeCountry') in ENGLISH_MAJORITY or (truthy(deg.get('englishTaught')) and deg.get('country') in ENGLISH_MAJORITY)))
              or (truthy(p.get('country')) and p.get('country') == profile.get('homeCountry') and p.get('country') in ENGLISH_MAJORITY and truthy(deg.get('englishTaught'))
                  and deg.get('country') == p.get('country'))):
            # a home applicant with a degree taught in English at home, at an English-speaking university
            out.append({'key': 'english', 'level': 'meets', 'title': 'English', 'text': 'Probably not needed: the test is for applicants whose first language is not English. '
                        'If English is yours, check the portal does not ask for one anyway.', 'snippet': e.get('snippet')})
        else:
            taught = truthy(deg.get('englishTaught'))
            options = ' or '.join(k + (' ' + jstr(_o(etests[k]).get('overall')) if truthy(_o(etests[k]).get('overall')) else '') for k in tests) if tests else 'see the page'
            out.append({'key': 'english', 'level': 'check' if taught else 'short', 'title': 'English',
                        'text': ('Your degree is taught in English, but the page lists no exemption. Ask admissions whether it counts, or book a test: ' if taught else 'You will need a test: ') + options + '.',
                        'snippet': e.get('snippet'), 'needsTest': not taught})
    for k in ('gre', 'gmat'):
        d = (p.get('documents') or {}).get(k)
        if not d:
            continue
        has = truthy(profile.get('tests')) and truthy(_get(profile['tests'], k))
        if d.get('status') == 'required' and not has:
            out.append({'key': k, 'level': 'short', 'title': k.upper(), 'text': k.upper() + ' required and none listed in your details. Allow four to six weeks to book and sit it.', 'snippet': d.get('snippet')})
        elif d.get('status') == 'optional' and not has:
            out.append({'key': k, 'level': 'info', 'title': k.upper(), 'text': k.upper() + ' optional or recommended here: you can apply without it.', 'snippet': d.get('snippet')})
        elif has:
            out.append({'key': k, 'level': 'meets', 'title': k.upper(), 'text': 'You have a ' + k.upper() + ' score to send.', 'snippet': d.get('snippet')})
    return out


def gpa_text(a: dict) -> str:
    return js_fixed(a['gpa'], 1) + '/' + js_fixed(a['gpaScale'] if truthy(a.get('gpaScale')) else 4, 1)


def tt_local(iso: str) -> dict:
    return {'y': parse_int(iso[0:4]), 'm': parse_int(iso[5:7]), 'd': parse_int(iso[8:10])}


# ------------------------------------------------------------------ referees
def ref_need(p: dict) -> dict:
    r = p.get('references')
    if not r:
        return {'count': 0, 'academic': 0, 'professional': 0, 'unknown': True}
    r = _o(r)
    return {'count': 2 if r.get('count') is None else r['count'], 'academic': r.get('academic') or 0, 'professional': r.get('professional') or 0, 'unknown': r.get('count') is None}


def ref_due_ms(p: dict, binding_ms, funding_bound=False):
    """When a scholarship date binds, an allowance of "N days after the deadline" is
    not counted on top of it: references are asked for by the scholarship date."""
    r = p.get('references')
    if not truthy(binding_ms):
        return None
    due = _o(r).get('due') if r else None
    if due and _o(due).get('kind') == 'offset':
        return binding_ms if funding_bound else binding_ms + num(_o(due).get('days')) * DAY
    if due and _o(due).get('kind') == 'before-submit':
        return binding_ms - 3 * DAY
    ref_dates = sorted(date_instant(d) for d in p['dates'] if d.get('include') is not False and d.get('category') == 'reference')
    if ref_dates:
        return ref_dates[0]
    return binding_ms


def plan_referees(items: List[dict], referees: List[dict], overrides: Optional[dict] = None) -> dict:
    overrides = overrides or {}
    load = {jstr(r['id']): 0 for r in referees}
    assign: Dict[str, list] = {}
    short: Dict[str, list] = {}
    order = _sort_by_number(items, lambda it: it.get('bindingMs') if truthy(it.get('bindingMs')) else INF)
    for it in order:
        p = it['p']
        pid = jstr(p['id'])  # an object key is always a string in JavaScript
        need = ref_need(p)
        ov = overrides.get(pid)
        if truthy(ov):
            assign[pid] = [i for i in _list(ov) if load.get(jstr(i)) is not None]
            for i in assign[pid]:
                load[jstr(i)] += 1
        else:
            chosen: List[str] = []

            def by_load(kind):
                rows = [{'r': r, 'i': next(j for j, x in enumerate(referees) if x is r)} for r in referees if (not kind or r.get('kind') == kind) and r['id'] not in chosen]
                return sorted(rows, key=lambda a: (load[jstr(a['r']['id'])], a['i']))
            a = by_load('academic')
            i = 0
            while i < num(need['academic']) and i < len(a):
                chosen.append(a[i]['r']['id'])
                i += 1
            pr = by_load('professional')
            j = 0
            while j < num(need['professional']) and j < len(pr):
                chosen.append(pr[j]['r']['id'])
                j += 1
            while len(chosen) < num(need['count']):
                rest = sorted(by_load(None), key=lambda x: (0 if x['r'].get('kind') == 'academic' else 1, load[jstr(x['r']['id'])], x['i']))
                if not rest:
                    break
                chosen.append(rest[0]['r']['id'])
            assign[pid] = chosen
            for i in chosen:
                load[jstr(i)] += 1
        got = [r for r in (next((r for r in referees if r['id'] == i), None) for i in assign[pid]) if r]
        got_a = len([r for r in got if r.get('kind') == 'academic'])
        got_p = len([r for r in got if r.get('kind') == 'professional'])
        msgs = []
        if len(got) < num(need['count']):
            msgs.append('needs ' + jstr(need['count']) + ' referee' + ('' if need['count'] == 1 else 's') + ', ' + jstr(len(got)) + ' assigned')
        if got_a < num(need['academic']):
            msgs.append('needs ' + jstr(need['academic']) + ' academic, ' + jstr(got_a) + ' assigned')
        if got_p < num(need['professional']):
            msgs.append('needs ' + jstr(need['professional']) + ' professional, ' + jstr(got_p) + ' assigned')
        if msgs:
            short[pid] = msgs
    return {'assign': assign, 'shortfall': short, 'load': load}


_SALUTE = jre(r"^(Dr|Prof(?:essor)?|Mr|Mrs|Ms|Mx|Miss|Sir|Dame)\.?\s+(?:[A-Z][a-z]*\.?\s+)*?([A-Z][\w'\u00c0-\u017f-]+)$")


def salutation(name: Any) -> str:
    n = squash(name)
    m = _SALUTE.search(n)
    if m:
        title = 'Professor' if m.group(1) in ('Professor', 'Prof') else m.group(1)
        return title + ' ' + m.group(2)
    return n.split(' ')[0] or n


_YEAR_END = jre(r' \d{4}$')


def referee_letters(analysis: dict, profile: Optional[dict], opts: Optional[dict] = None) -> List[dict]:
    opts = opts or {}
    me = squash(profile.get('name') if profile else None) or 'Your name'
    out = []
    for rr in analysis['referees']:
        r = rr['referee']
        rtz = r.get('timeZone') or 'Europe/London'
        entries = rr['entries']
        n = len(entries)
        lines: List[str] = []
        if not n:
            out.append({'refereeId': r['id'], 'subject': '', 'body': '', 'chases': []})
            continue
        first = entries[0]
        subject = 'Reference request: ' + jstr(n) + ' application' + ('' if n == 1 else 's') + ', first due ' + sub(_YEAR_END, fmt_day(utc_to_local(rtz, first['dueMs'])), '', True)
        lines += ['Dear ' + salutation(r.get('name')) + ',', '', 'Thank you again for agreeing to support my applications. To make this as easy as I can, here is everything in one place.', '']
        portal = len([e for e in entries if e['method'] == 'portal'])
        if n == 1:
            lines.append('I am applying to one programme that needs your reference' + ('. The university will email you its own link once I register you, so please look out for that email (it sometimes lands in junk).' if portal else '.'))
        elif portal:
            emails = ('Each' if portal == n else 'One of them' if portal == 1 else jstr(portal) + ' of them') + ' will email you ' + ('its' if portal == 1 else 'their') + ' own link once I register you, so please look out for ' + ('that email' if portal == 1 else jstr(portal) + ' separate emails') + ' (they sometimes land in junk).'
            lines.append('I am applying to ' + jstr(n) + ' programmes. ' + emails)
        else:
            lines.append('I am applying to ' + jstr(n) + ' programmes.')
        regs = sorted(e['registerByDay'] for e in entries if e['method'] == 'portal')
        first_reg = regs[0] if regs else None
        late_ones = len([e for e in entries if e['late']])
        if first_reg and first_reg <= analysis['today']:
            lines.append('The first should arrive in the next day or two.')
        elif first_reg:
            lines.append('The first should arrive by ' + fmt_day(tt_local(first_reg), True) + '.')
        if late_ones:
            lines.append('I am sorry that ' + ('this comes' if n == 1 else 'one of them comes' if late_ones == 1 else 'they all come' if late_ones == n else jstr(late_ones) + ' of them come') + ' with less notice than I would have liked.')
        lines.append('')
        for i, e in enumerate(entries):
            due = utc_to_local(rtz, e['dueMs'])
            theirs = utc_to_local(e['zone'], e['dueMs'])
            lines.append(jstr(i + 1) + '. ' + jstr(e['title']) + ', ' + jstr(e['institution']))
            lines.append('   Due: ' + fmt_day(due, True) + ', ' + fmt_time(due) + ' your time' + (' (' + fmt_time(theirs) + ' ' + theirs['abbr'] + ' there)' if e['zone'] != rtz else ''))
            how = 'please send the letter to me as a signed PDF on headed paper and I will upload it' if e['method'] == 'upload' else 'by post, details to follow' if e['method'] == 'post' else 'the university emails you a link to its own form'
            lines.append('   How: ' + how)
            if e['note']:
                lines.append('   Note: ' + e['note'])
        lines.append('')
        lines.append('I can send my CV and a draft of my statement if that would help.' if opts.get('attachments') is False else 'I have attached my CV and a draft of my personal statement in case they are useful.')
        lines.append('If any of these dates is difficult, please tell me and I will ask the university about flexibility.')
        lines += ['', 'With many thanks,', me]
        chases = []
        for e in entries:
            due = utc_to_local(rtz, e['dueMs'])
            body = ['Dear ' + salutation(r.get('name')) + ',', '',
                    'A quick, gentle reminder that the reference for ' + jstr(e['title']) + ' at ' + jstr(e['institution']) + ' is due on ' + fmt_day(due, True) + ' at ' + fmt_time(due) + ' your time.',
                    "The link came from the university's application system; if you cannot find it, tell me and I will ask them to resend it." if e['method'] == 'portal' else 'If it is easier, I am happy to take the letter as a PDF and upload it myself.',
                    '', 'Thank you so much,', me]
            chases.append({'programmeId': e['programmeId'], 'day': e['chaseDay'], 'subject': 'Gentle reminder: reference for ' + jstr(e['institution']) + ' due ' + sub(_YEAR_END, fmt_day(due), '', True), 'body': '\n'.join(body)})
        out.append({'refereeId': r['id'], 'subject': subject, 'body': '\n'.join(lines), 'chases': chases})
    return out


# ------------------------------------------------------------------ statements
_SPACES = jre(r'\s+')
_SPACE = jre(r'\s')
_WORDISH = jre(r'[A-Za-z0-9\u00c0-\u024f]')


def count_words(text: Any) -> int:
    t = trim(to_js(jstr(text)) if truthy(text) else '')
    if not t:
        return 0
    return len([w for w in _SPACES.split(t) if test(_WORDISH, w)])


def count_chars(text: Any, spaces: Any = True) -> int:
    t = trim(sub(_C_CRLF, to_js(jstr(text)) if truthy(text) else '', '\n'))
    if spaces is False:
        return len(sub(_SPACE, t, ''))
    return len(t)


GENERIC_NAME_WORDS = jre(r'^(university|universit\u00e4t|of|the|institute|school|college|graduate|business|management|technology|sciences?|and|for|in|at|academy|polytechnic|hochschule|economics|studies|centre|center|faculty|department|london|city|national|royal|new|state|unnamed|institution|engineering|politics|design|arts?|law|medicine|education|health|public|policy|international|global|digital|applied|advanced|campus|online|open|united|kingdom|states|republic)$', 'i')
PLACE_WORDS = set(w.lower() for c in COUNTRIES for w in c.split(' ')) | {'zurich', 'boston', 'scotland', 'england', 'wales', 'europe', 'asia', 'uk', 'usa'}
# "Coast" in "Kowhai Coast University" is not something to flag in another statement
LANDSCAPE_WORDS = jre(r'^(?:coast|bay|lake|river|valley|hills?|park|north|south|east|west|northern|southern|eastern|western|saint|mount|port|island|harbour|vale|abbey|city|central)$', 'i')
_NAME_SPLIT = jre(r'[\s,()]+')
_UNNAMED = jre(r'^Unnamed institution')
_CAPITAL = jre(r'^[A-Z]')


def distinctive_names(p: dict) -> List[str]:
    names: List[str] = []
    inst = p.get('institution')
    if truthy(inst) and not test(_UNNAMED, jstr(inst)):
        names.append(inst)
        for w in _NAME_SPLIT.split(jstr(inst)):
            if len(w) >= 4 and not test(GENERIC_NAME_WORDS, w) and not test(LANDSCAPE_WORDS, w) and lower(w) not in PLACE_WORDS and test(_CAPITAL, w):
                names.append(w)
        # "Saint Vale University": only the full name is left, so add it without the generic words
        if len(names) == 1:
            core = trim(' '.join(w for w in _SPACES.split(jstr(inst)) if not test(GENERIC_NAME_WORDS, w)))
            if len(core) >= 4 and core != inst:
                names.append(core)
    return uniq(names)


_RX_SPECIAL = re.compile(r'[.*+?^${}()|[\]\\]')


def _name_re(nm: str, flags: str = 'i'):
    return jre(r'\b' + _RX_SPECIAL.sub(lambda m: '\\' + m.group(), jstr(nm)) + r'\b', flags)


_PLACEHOLDER = jre(r'\[[^\]\n]{1,40}\]|\bX{3,}\b|\bTODO\b|\bTBC\b|<[A-Z][^>\n]{1,30}>|\binsert (?:name|programme|university)\b', 'i')


def check_draft(text: Any, p: dict, all_progs: List[dict]) -> dict:
    text = to_js(jstr(text)) if text is not None else ''
    res: Dict[str, Any] = {'words': count_words(text), 'chars': count_chars(text, True), 'charsNoSpaces': count_chars(text, False), 'limit': None, 'limitState': 'none', 'over': 0,
                           'leftovers': [], 'mentionsOwn': False, 'placeholders': [], 'topics': [], 'missingTopics': []}
    stmt = (p.get('documents') or {}).get('statement')
    limit = stmt.get('limit') if truthy(stmt) else None
    if truthy(limit):
        res['limit'] = limit
        limit = _o(limit)
        unit = limit.get('unit')
        if unit == 'characters':
            n = res['charsNoSpaces'] if limit.get('spaces') is False else res['chars']
        elif unit == 'pages':
            n = math.ceil(res['words'] / words_per_page(limit) * 10) / 10
        else:
            n = res['words']
        res['measure'] = n
        lo, hi = limit.get('min'), limit.get('max')
        if hi is not None and n > hi:
            res['limitState'], res['over'] = 'over', js_round((n - hi) * 10) / 10
        elif lo is not None and n < lo:
            res['limitState'], res['over'] = 'under', js_round((lo - n) * 10) / 10
        elif hi is not None and n < hi * 0.7:
            res['limitState'] = 'short'
        else:
            res['limitState'] = 'fits'
    own = distinctive_names(p)
    for nm in own:
        if test(_name_re(nm), text):
            res['mentionsOwn'] = True
    own_lower = [lower(x) for x in own]
    for q in all_progs:
        if q.get('id') == p.get('id'):
            continue
        for nm in distinctive_names(q):
            if lower(nm) in own_lower:
                continue
            c = count_matches(_name_re(nm, ''), text)  # case matters: "Bay" the name, not "bay" the word
            if c and not any(lower(x['name']) == lower(nm) or lower(nm) in lower(x['name']) for x in res['leftovers']):
                res['leftovers'].append({'name': nm, 'count': c, 'from': q.get('institution')})
    lefts = res['leftovers']
    res['leftovers'] = [x for x in lefts if not any(y is not x and len(y['name']) > len(x['name']) and lower(x['name']) in lower(y['name']) for y in lefts)]
    # "Bukit" and "Serene" from one university are one leftover
    merged: List[dict] = []
    for x in res['leftovers']:
        m0 = next((y for y in merged if y['from'] == x['from']), None)
        if not m0:
            merged.append(x)
            continue
        whole = jstr(x['from'])
        m0['name'] = ' '.join(sorted(m0['name'].split(' ') + [x['name']], key=whole.find))
        m0['count'] = _max(m0['count'], x['count'])
    res['leftovers'] = merged
    res['placeholders'] = [m.group(0) for m in _PLACEHOLDER.finditer(text)]
    res['topics'] = topics_in_text(text)
    res['missingTopics'] = [k for k in (p.get('topics') or []) if k not in res['topics']]
    return res


# Plan the cut from a longer draft to one programme's limit, paragraph by paragraph.
_PARA_BREAK = jre(r'\n\s*\n')
_NEWLINE = jre(r'\n')
_TP_PLACEHOLDER = jre(r'\[[^\]\n]{1,40}\]|\bX{3,}\b|\bTODO\b|\bTBC\b')
_LAST_WORD = jre(r'\s+\S*$')


def paragraphs_of(text: Any) -> List[str]:
    t = sub(_C_CRLF, to_js(jstr(text)) if truthy(text) else '', '\n').strip(WS)
    if not t:
        return []
    parts = (_PARA_BREAK if test(_PARA_BREAK, t) else _NEWLINE).split(t)
    return [x for x in (trim(x) for x in parts) if x]


def topics_in_text(text: Any) -> List[str]:
    """A topic counts as answered when its words score 2 or more; a phrase scores 2 on its own."""
    l = lower(text)
    return [t['key'] for t in TOPICS if sum((2 if ' ' in w else 1) for w in t['words'] if w in l) >= 2]


def _topic_label(k: str) -> str:
    return next(t for t in TOPICS if t['key'] == k)['label'].lower()


_TP_FRAME_OPEN = jre(r'^(?:dear|to whom|re:|subject:)', 'i')
_TP_GREETING = jre(r'^(?:dear|to whom)', 'i')
_TP_SIGN_OFF = jre(r'^(?:yours|kind regards|best wishes|with (?:many )?thanks|many thanks|sincerely|regards|best)\b', 'i')
_TP_SENTENCE_END = jre(r'[.!?]$')


def _is_frame(para: str) -> bool:
    """A greeting, title or sign-off: short, or not ending like a sentence."""
    w = count_words(para)
    return (test(_TP_FRAME_OPEN, para) and w <= 14) or (test(_TP_SIGN_OFF, para) and w <= 12) or (w <= 10 and not test(_TP_SENTENCE_END, para))


def tailor_plan(text: Any, p: dict, all_progs: Optional[List[dict]] = None) -> dict:
    """Which paragraphs of a draft to keep, rewrite, trim or cut to meet one programme's limit."""
    stmt = (p.get('documents') or {}).get('statement')
    lim = stmt.get('limit') if truthy(stmt) else None
    lim = _o(lim) if truthy(lim) else None
    unit = (('characters without spaces' if lim.get('spaces') is False else 'characters') if lim.get('unit') == 'characters' else lim.get('unit')) if lim else 'words'
    row_unit = unit

    def measure_of(s):
        return count_chars(s, True) if row_unit == 'characters' else count_chars(s, False) if row_unit == 'characters without spaces' else count_words(s)
    paras = paragraphs_of(text)
    asked = list(p.get('topics') or [])
    sep = 2 if unit == 'characters' else 0
    own = [lower(n) for n in distinctive_names(p)]
    others: List[str] = []
    for q in all_progs or []:
        if q.get('id') != p.get('id'):
            for n in distinctive_names(q):
                if lower(n) not in own and n not in others:
                    others.append(n)
    covered = set()
    # greetings, titles and sign-offs frame the letter: kept, never counted as the opening
    frames = [_is_frame(para) for para in paras]
    body = [i for i in range(len(paras)) if not frames[i]]
    first_body = body[0] if body else -1
    last_body = body[-1] if len(body) > 2 else -1
    rows = []
    for i, para in enumerate(paras):
        topics = topics_in_text(para)
        names = [n for n in others if test(_name_re(n, ''), para)]
        asked_here = [k for k in topics if k in asked]
        fresh = [k for k in asked_here if k not in covered]
        covered.update(fresh)
        if frames[i]:
            role, reason = 'frame', 'Greeting.' if test(_TP_GREETING, para) else 'Sign-off.' if i > first_body else 'Title.'
        elif i == first_body:
            role, reason = 'keep', 'Opening: sets out why you are applying.' + (' Also answers: ' + ', '.join(_topic_label(k) for k in fresh) + '.' if fresh else '')
        elif i == last_body:
            role, reason = 'keep', 'Closing.'
        elif fresh:
            role, reason = 'keep', 'Answers: ' + ', '.join(_topic_label(k) for k in fresh) + '.'
        elif asked_here:
            role, reason = 'trim', 'Covers what an earlier paragraph already answers.'
        elif not asked:
            role, reason = 'trim', 'No questions were found on the page, so this is not checked against them.'
        else:
            role, reason = 'cut', 'Not something this programme asks about.' if topics else 'Does not answer any of this programme\u2019s questions.'
        if names and role == 'keep':
            role = 'rewrite'
            names_p = distinctive_names(p)
            reason += ' But it is written about ' + ' and '.join(names) + ': rewrite it for ' + jstr(names_p[1] if len(names_p) > 1 else p.get('institution')) + '.'
        rows.append({'i': i, 'measure': measure_of(para), 'words': count_words(para), 'topics': topics, 'asked': asked_here, 'role': role, 'reason': reason, 'names': names,
                     'placeholders': [m.group(0) for m in _TP_PLACEHOLDER.finditer(para)], 'excerpt': sub(_LAST_WORD, para[:88], '', True) + '...' if len(para) > 90 else para})
    total = sum(r['measure'] for r in rows) + max(0, len(rows) - 1) * sep
    target = (lim['max'] * words_per_page(lim) if lim.get('unit') == 'pages' else lim['max']) if lim and lim.get('max') is not None else None
    if lim and lim.get('unit') == 'pages':
        unit = 'words'
    cuts: List[int] = []
    after = total
    # a few per cent over is a trim, not a lost paragraph
    if target is not None and total > target and total - target > target * 0.05:
        def order(role):
            return sorted((r for r in rows if r['role'] == role), key=lambda r: (-(1 if r['names'] else 0), -r['measure'], r['i']))
        for r in order('cut') + order('trim'):
            if after <= target:
                break
            cuts.append(r['i'])
            after -= r['measure'] + sep
        # put back any cut that is no longer needed, latest first
        for j in range(len(cuts) - 1, -1, -1):
            back = rows[cuts[j]]
            if after <= target and after + back['measure'] + sep <= target:
                after += back['measure'] + sep
                del cuts[j]
        cuts.sort()
    trim_pct = math.ceil((after - target) / after * 100) if target is not None and after > target else 0
    in_whole = topics_in_text(text)
    return {'unit': unit, 'total': total, 'target': target, 'rows': rows, 'cuts': cuts, 'after': after, 'trimPct': trim_pct, 'missing': [k for k in asked if k not in in_whole],
            'shortened': '\n\n'.join(x for i, x in enumerate(paras) if i not in cuts) + '\n'}


_SO_BRACKETS = jre(r'\([^)]*\)')
_SO_ABBREVIATION = jre(r'^(?:M\.?Sc\.?|M\.?A\.?|MPhil|MRes|MBA|M\.?Eng\.?|LLM|MPH|MPA|MPP|MFA|M\.?Ed\.?|M\.?S\.?|PGDip|PGCert|PhD|DPhil)(?=\s|$)\s*', 'i')
_SO_MASTER_OF_FIELD_IN = jre(r"^Master(?:'s|s)?\s+(?:of|in)\s+(?:Science|Arts|Research|Philosophy|Engineering|Laws|Education|Fine Arts)\s+(?:in|of)\s+", 'i')
_SO_MASTER = jre(r"^Master(?:'s|s)?(?:\s+(?:of|in))?\s+", 'i')
_SO_BARE_FIELD = jre(r"^(?:Science|Arts|Research|Philosophy|Engineering|Laws|Education|Master(?:'s|s)?)$", 'i')
_SO_IN_OF = jre(r'^(?:in|of)\s+', 'i')


def subject_of(title: Any) -> str:
    """'Master of Science in Environmental Economics' gives 'Environmental Economics' ('' when too short to match on)."""
    t = trim(sub(_SPACES, sub(_SO_BRACKETS, jstr(title) if truthy(title) else '', ' '), ' '))
    # "MSc", "M.Sc.", "MPhil in ...": a degree abbreviation as a whole word
    t = sub(_SO_ABBREVIATION, t, '', True)
    # "Master of Science in X" keeps X; "Master of Public Health" keeps "Public Health"
    t = sub(_SO_MASTER_OF_FIELD_IN, t, '', True)
    t = sub(_SO_MASTER, t, '', True)
    t = trim(sub(_SO_IN_OF, t, '', True))
    if test(_SO_BARE_FIELD, t):
        return ''
    return t if len(t) >= 5 else ''


def _draft_names(p: dict) -> List[str]:
    n = distinctive_names(p)
    return n[1:] if len(n) > 1 else n


def draft_programmes_by_name(name: Any, programmes: List[dict]) -> List[dict]:
    """Programmes whose university a draft's name gives ("statement for Coldwater", "tavistrand-personal-statement.docx")."""
    nm = lower(name if truthy(name) else '')
    return [p for p in programmes if any(lower(w) in nm for w in _draft_names(p))]


def guess_draft_programmes(name: Any, text: Any, programmes: List[dict]) -> List[str]:
    """Which programme is a draft for? Its name or file name first, otherwise the university it names most often."""
    by_name = draft_programmes_by_name(name, programmes)
    if by_name:
        return [p['id'] for p in by_name]
    body = to_js(jstr(text)) if truthy(text) else ''
    best, best_n = None, 0
    for p in programmes:
        n = sum(count_matches(_name_re(w), body) for w in _draft_names(p))
        # the subject counts double: a statement names what it wants to study more reliably
        # than where (a university it names may be one it studied at before)
        subj = subject_of(p.get('title'))
        if subj:
            n += 2 * count_matches(_name_re(subj), body)
        if n > best_n:
            best, best_n = p, n
    return [best['id']] if best else []


def statement_plan(programmes: List[dict]) -> dict:
    rows = [{'key': t['key'], 'label': t['label'], 'programmes': []} for t in TOPICS]
    limits = []
    for p in programmes:
        for k in p.get('topics') or []:
            row = next((r for r in rows if r['key'] == k), None)
            if row is not None:
                row['programmes'].append(p['id'])
        s = (p.get('documents') or {}).get('statement')
        if s:
            limits.append({'programmeId': p['id'], 'limit': s.get('limit'), 'words': words_equivalent(s.get('limit'))})
    max_words, min_words = 0, 0
    for l in limits:
        if truthy(l['words']) and l['words'] > max_words:
            max_words = l['words']
        if truthy(l['words']) and (min_words == 0 or l['words'] < min_words):
            min_words = l['words']
    return {'topics': [r for r in rows if r['programmes']], 'limits': limits, 'masterWords': max_words, 'shortestWords': min_words}


# ------------------------------------------------------------------ the whole picture
STATUSES = [
    {'key': 'not-started', 'label': 'Not started', 'open': True},
    {'key': 'drafting', 'label': 'Drafting', 'open': True},
    {'key': 'ready', 'label': 'Ready to submit', 'open': True},
    {'key': 'submitted', 'label': 'Submitted', 'open': False},
    {'key': 'interview', 'label': 'Interview', 'open': False},
    {'key': 'offer', 'label': 'Offer', 'open': False},
    {'key': 'accepted', 'label': 'Accepted', 'open': False},
    {'key': 'rejected', 'label': 'Unsuccessful', 'open': False},
    {'key': 'declined', 'label': 'Declined', 'open': False},
    {'key': 'withdrawn', 'label': 'Not applying', 'open': False},
]


def status_info(k: Any) -> dict:
    return next((s for s in STATUSES if s['key'] == k), STATUSES[0])


# ------------------------------------------------------------------ arrivals: after you apply
AFTER = ['submitted', 'interview', 'offer', 'accepted', 'rejected', 'declined']


def iso_ms(iso: str, tz: str, hh: int, mi: int):
    l = tt_local(iso)
    return local_to_utc(tz, l['y'], l['m'], l['d'], hh, mi)


def _amount_given(v: Any) -> bool:
    return v is not None and v != ''


def arrival_for(p: dict, it: dict, prof: dict, as_of_ms, tz: str, settings: dict) -> Optional[dict]:
    """After an application is sent: when to hear, the offer's reply-by and deposit dates, its conditions and the real cost."""
    if p.get('status') not in AFTER:
        return None
    off = _o(p.get('offer'))
    res: Dict[str, Any] = {'submittedOn': p.get('submittedOn') or None, 'expected': None, 'chase': False, 'replyByMs': None, 'depositByMs': None, 'deposit': None,
                           'tuition': None, 'scholarship': None, 'net': None, 'conditions': off.get('conditions') or '', 'conditionsState': None}
    aud = it['deadline']['audience']
    dec = _sort_by_number([{'d': d, 'ms': date_instant(d)} for d in p['dates'] if d.get('include') is not False and d.get('category') == 'decision'
                           and (d.get('audience') == 'all' or d.get('audience') == aud or aud == 'all')], lambda x: x['ms'])
    if dec:
        res['expected'] = {'day': local_day_of(dec[0]['ms'], tz), 'basis': 'page', 'text': 'the page gives this date'}
    elif truthy(p.get('submittedOn')):
        w = p.get('decisionWeeks') or settings.get('decisionWeeks') or 8
        sub = tt_local(jstr(p['submittedOn']))
        e = from_day_number(day_number(sub['y'], sub['m'], sub['d']) + num(w) * 7)
        res['expected'] = {'day': iso_date(e['y'], e['m'], e['d']), 'basis': 'page' if truthy(p.get('decisionWeeks')) else 'assumed', 'weeks': w,
                           'text': 'the page says about ' + jstr(w) + ' weeks' if truthy(p.get('decisionWeeks')) else 'the page gives no time, so ' + jstr(w) + ' weeks is assumed'}
    if res['expected'] and p.get('status') in ('submitted', 'interview'):
        ex, now = tt_local(res['expected']['day']), utc_to_local(tz, as_of_ms)
        res['chase'] = day_number(ex['y'], ex['m'], ex['d']) + 14 <= day_number(now['y'], now['m'], now['d'])
    if truthy(off.get('replyBy')):
        res['replyByMs'] = iso_ms(jstr(off['replyBy']), tz, 23, 59)
    od, fees = off.get('deposit'), p.get('fees') or {}
    if truthy(od) and _amount_given(_o(od).get('amount')):
        res['deposit'] = {'amount': num(od['amount']), 'currency': od.get('currency') or 'GBP'}
    elif truthy(fees.get('deposit')):
        res['deposit'] = {'amount': _o(fees['deposit']).get('amount'), 'currency': _o(fees['deposit']).get('currency')}
    if truthy(off.get('depositBy')):
        res['depositByMs'] = iso_ms(jstr(off['depositBy']), tz, 23, 59)
    else:
        dd = next((d for d in p['dates'] if d.get('include') is not False and d.get('category') == 'deposit'), None)
        if dd:
            res['depositByMs'] = date_instant(dd)
    tuition = fees.get('tuition') or []
    tu = next((t for t in tuition if _o(t).get('audience') == aud), None) or next((t for t in tuition if _o(t).get('audience') == 'all'), None)
    ot = off.get('tuition')
    if truthy(ot) and _amount_given(ot.get('amount')):
        tu = {'amount': num(ot['amount']), 'currency': ot.get('currency') or (tu['currency'] if tu else 'GBP')}
    res['tuition'] = {'amount': tu.get('amount'), 'currency': tu.get('currency')} if tu else None
    sch = off.get('scholarship')
    if truthy(sch) and truthy(sch.get('amount')):
        res['scholarship'] = {'amount': num(sch['amount']), 'currency': sch.get('currency') or (tu.get('currency') if tu else 'GBP')}
    if res['tuition']:
        same = bool(res['scholarship']) and res['scholarship']['currency'] == res['tuition']['currency']
        res['net'] = {'amount': res['tuition']['amount'] - (res['scholarship']['amount'] if same else 0), 'currency': res['tuition']['currency'], 'mixed': bool(res['scholarship']) and not same}
    if res['conditions']:
        need, have = class_in(jstr(res['conditions'])), class_from_profile(prof.get('degree') if truthy(prof.get('degree')) else None)
        res['conditionsState'] = ('on track' if CLASS_ORDER[have] >= CLASS_ORDER[need] else 'at risk') if need and have else 'check'
    return res


def decision_chase_email(p: dict, arrival: dict, profile: Optional[dict]) -> dict:
    """A polite email to admissions when a decision is two weeks late."""
    me = squash(profile.get('name') if profile else None) or 'Your name'
    sent = fmt_day(tt_local(jstr(arrival['submittedOn'])), True) if truthy(arrival.get('submittedOn')) else 'earlier this season'
    return {'subject': 'Application update: ' + jstr(jget(p, 'title')) + (', ' + me if me != 'Your name' else ''),
            'body': '\n'.join(['Dear Admissions team,', '', 'I applied for the ' + jstr(jget(p, 'title')) + ' on ' + sent + '. I understand you are busy at this time of year, and I would be grateful to know when I might expect a decision, or whether you need anything else from me.',
                               '', 'Thank you for your help.', '', 'Kind regards,', me])}


def compare_offers(a: dict) -> List[dict]:
    """Offers held (and places accepted) side by side, soonest reply-by date first."""
    offers = [{'programmeId': it['p']['id'], 'institution': it['p'].get('institution'), 'title': it['p'].get('title'), 'arrival': it['arrival']}
              for it in a['items'] if it['p'].get('status') in ('offer', 'accepted') and it.get('arrival')]
    return _sort_by_number(offers, lambda o: o['arrival']['replyByMs'] if truthy(o['arrival']['replyByMs']) else INF)


_ASOF = jre(r'^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?')


def as_of_ms_of(project: dict, now_ms=None):
    prof = project.get('profile') or {}
    tz = prof.get('timeZone') or 'Europe/London'
    if truthy(project.get('asOf')):
        m = _ASOF.search(jstr(project['asOf']))
        if m:
            return local_to_utc(tz, int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)) if m.group(4) else 9, int(m.group(5)) if m.group(5) else 0)
    return int(time.time() * 1000) if now_ms is None else now_ms


def add_days(ms, days):
    return ms + days * DAY


def local_day_of(ms, tz) -> str:
    l = utc_to_local(tz, ms)
    return iso_date(l['y'], l['m'], l['d'])


def _iso_day_number(s: str):
    parts = [num(x) for x in jstr(s).split('-')] + [NAN, NAN, NAN]
    return day_number(*parts[:3])


def _find(arr: list, key: str, value: Any):
    return next((x for x in arr if x.get(key) == value), None)


def analyse(project: dict, now_ms=None) -> dict:
    """Everything the app shows: binding dates, checks, tasks, referee plans, weeks and summary."""
    prof = project.get('profile') or {}
    tz = prof.get('timeZone') or 'Europe/London'
    as_of_ms = as_of_ms_of(project, now_ms)
    as_of_local = utc_to_local(tz, as_of_ms)
    today_iso = iso_date(as_of_local['y'], as_of_local['m'], as_of_local['d'])
    settings = _obj(project.get('settings'))
    chase_days = 7 if settings.get('chaseDays') is None else num(settings['chaseDays'])
    progs = project.get('programmes') or []
    refs = project.get('referees') or []
    # a page that gave no time zone is read in yours, so it moves when yours does
    for p in progs:
        if p.get('zoneSource') != 'yours' or p.get('zone') == tz:
            continue
        was = p.get('zone')
        for d in p.get('dates') or []:
            if d.get('zoneSource') == 'yours' or (d.get('zoneSource') != 'stated' and d.get('zone') == was):
                d['zone'] = tz
        p['zone'] = tz
    items = []
    for p in progs:
        dl = binding_deadline(p, prof, as_of_ms)
        bz = dl['binding']['d'].get('zone') if dl['binding'] else None
        items.append({'p': p, 'deadline': dl, 'bindingMs': dl['binding']['ms'] if dl['binding'] else None,
                      'bindingZone': bz if dl['binding'] and zone_info(bz) else p.get('zone')})
    active = [it for it in items if status_info(it['p'].get('status'))['open']]
    plan = plan_referees(active, refs, _obj(project.get('assignments')))
    drafts = project.get('drafts') or []
    done = _obj(project.get('done'))
    all_tasks: List[dict] = []

    for it in items:
        p = it['p']
        it['status'] = status_info(p.get('status'))
        it['checks'] = check_requirements(p, prof, it['bindingMs'], as_of_ms)
        if truthy(p.get('trackerDeadline')) and truthy(it['bindingMs']) and it['status']['open']:
            b_theirs = local_day_of(it['bindingMs'], p.get('zone'))
            td = jstr(p['trackerDeadline'])
            if td > b_theirs:
                it['checks'].insert(0, {'key': 'tracker', 'level': 'check', 'title': 'Your tracker', 'text': 'Your own tracker says ' + fmt_day(tt_local(td)) + ', but the date that binds is ' + fmt_day(tt_local(b_theirs)) + ' (' + it['deadline']['short'] + '). Update your tracker.', 'snippet': 'From your tracker'})
            elif td < b_theirs:
                it['checks'].insert(0, {'key': 'tracker', 'level': 'info', 'title': 'Your tracker', 'text': 'Your own tracker aims for ' + fmt_day(tt_local(td)) + '; the latest safe date is ' + fmt_day(tt_local(b_theirs)) + ' (' + it['deadline']['short'] + '). Aiming early is fine.', 'snippet': 'From your tracker'})
        it['refNeed'] = ref_need(p)
        it['refIds'] = plan['assign'].get(jstr(p['id'])) or []
        it['refShort'] = plan['shortfall'].get(jstr(p['id'])) or []
        it['refDueMs'] = ref_due_ms(p, it['bindingMs'], it['deadline']['kind'] == 'funding')
        it['drafts'] = [{'draft': d, 'check': check_draft(d.get('text'), p, progs)} for d in drafts if p['id'] in (d.get('programmeIds') or [])]
        it['leftMs'] = it['bindingMs'] - as_of_ms if truthy(it['bindingMs']) else None
        tasks: List[dict] = []

        def add(kind, ms, title, detail=None):
            day = local_day_of(ms, tz)
            tid = jstr(p['id']) + ':' + kind
            tasks.append({'id': tid, 'programmeId': p['id'], 'kind': kind, 'day': day, 'title': title, 'detail': detail or '', 'done': truthy(done.get(tid)), 'overdue': day < today_iso})
        docs = p.get('documents') or {}
        if it['status']['open'] and truthy(it['bindingMs']):
            b = it['bindingMs']
            names = []
            for rid in it['refIds']:
                r = _find(refs, 'id', rid)
                names.append(jget(r, 'name') if r else rid)
            if num(it['refNeed']['count']) > 0 and truthy(it['refDueMs']):
                lead = 0
                for rid in it['refIds']:
                    r = _find(refs, 'id', rid)
                    lead = _max(lead, num(r['leadDays']) if r and r.get('leadDays') is not None else 21)
                lead = lead if truthy(lead) else 21
                method = _o(p.get('references')).get('method')
                add('referees', it['refDueMs'] - lead * DAY, 'Ask referees for letters' if method == 'upload' else 'Register referees in the portal',
                    jjoin(', ', names) + ' (' + jstr(lead) + " days' notice)" if names else 'No referee assigned yet')
                add('chase', it['refDueMs'] - chase_days * DAY, 'Chase any missing references', jjoin(', ', names))
            tr = docs.get('transcript')
            if tr and tr.get('status') == 'required' and any(n in ('official', 'certified copies') for n in tr.get('notes') or []):
                notes = tr.get('notes') or []
                add('transcript', b - 10 * DAY, 'Order certified copies of your transcripts' if 'certified copies' in notes else 'Order official transcripts',
                    'Registry offices can take up to two weeks.' + (' Add certified translations if they are not in English.' if 'translation if not in English' in notes else ''))
            eng = next((c for c in it['checks'] if c['key'] == 'english' and c.get('needsTest')), None)
            if eng:
                add('english', _max(as_of_ms, b - 21 * DAY), 'Book an English test', 'Results usually take about two weeks.')
            for k in ('gre', 'gmat'):
                if any(c['key'] == k and c['level'] == 'short' for c in it['checks']):
                    add(k, _max(as_of_ms, b - 35 * DAY), 'Book the ' + k.upper(), 'Scores take up to two weeks to reach the university.')
            stmt = docs.get('statement')
            if truthy(stmt):
                detail = '; '.join(('over the limit by ' + jstr(d['check']['over']) if d['check']['limitState'] == 'over' else 'still names ' + jstr(d['check']['leftovers'][0]['name']) if d['check']['leftovers'] else 'draft in hand') for d in it['drafts']) if it['drafts'] else 'No draft linked yet.'
                add('statement', b - 3 * DAY, 'Finish the ' + (lower(DOC_BY_KEY['statement']['label']) + ' (' + describe_limit(stmt['limit']) + ')' if truthy(stmt.get('limit')) else 'statement'), detail)
            fee = (p.get('fees') or {}).get('application')
            add('submit', b - 1 * DAY, 'Submit the application', 'A day early, in case the portal struggles on the night.' + (' Fee: ' + fmt_money(jget(fee, 'amount'), jget(fee, 'currency')) + '.' if truthy(fee) else ''))
            if truthy(prof.get('needFunding')):
                for i, f in enumerate(it['deadline']['fundingSeparate']):
                    add('funding' + (jstr(i) if i else ''), f['ms'] - 3 * DAY, 'Funding application', 'Separate form, due ' + fmt_instant(f['ms'], tz) + ' your time.' + (' Needs an offer first.' if truthy(p.get('offerFirst')) else ''))
        it['arrival'] = ar = arrival_for(p, it, prof, as_of_ms, tz, settings)
        if ar:
            if ar['chase']:
                add('decision-chase', as_of_ms, 'Ask admissions for an update', 'You expected to hear by ' + fmt_day(tt_local(ar['expected']['day'])) + ' (' + ar['expected']['text'] + ').')
            if p.get('status') == 'offer':
                if truthy(ar['replyByMs']):
                    add('reply', ar['replyByMs'] - 2 * DAY, 'Reply to the offer', 'Accept, decline or ask for more time before ' + fmt_instant(ar['replyByMs'], tz) + '.')
                else:
                    add('reply', as_of_ms + 7 * DAY, 'Find the reply-by date', 'Offers usually have one: it is in the offer letter or the portal.')
                if ar['deposit'] and truthy(ar['depositByMs']):
                    add('deposit', ar['depositByMs'] - 2 * DAY, 'Pay the deposit (' + fmt_money(ar['deposit']['amount'], ar['deposit']['currency']) + ')', 'Only if you are accepting this offer.')
                if ar['conditionsState'] == 'at risk':
                    add('conditions', as_of_ms + 7 * DAY, 'Talk to them about the conditions', 'The offer asks for ' + jstr(ar['conditions']) + ' and your predicted result is lower.')
            if truthy(prof.get('needFunding')) and p.get('status') in ('submitted', 'interview', 'offer', 'accepted'):
                held = p.get('status') in ('offer', 'accepted')
                for i, f in enumerate(it['deadline']['fundingSeparate']):
                    add('funding' + (jstr(i) if i else ''), f['ms'] - 3 * DAY, 'Funding application', 'Separate form, due ' + fmt_instant(f['ms'], tz) + ' your time.'
                        + ((' You hold the offer it needs.' if held else ' It needs an offer first.') if truthy(p.get('offerFirst')) else ''))
        for i, d in enumerate([d for d in p['dates'] if d.get('include') is not False and d.get('category') == 'interview']):
            if it['status']['key'] in ('withdrawn', 'rejected'):
                continue
            add('interview' + (jstr(i) if i else ''), date_instant(d), 'Interview window', jstr(d.get('snippet'))[:120])
        tasks.sort(key=lambda t: t['day'])
        it['tasks'] = tasks
        it['next'] = next((t for t in tasks if not t['done']), None)
        all_tasks += tasks

    all_tasks.sort(key=lambda t: (t['day'], t['programmeId']))

    # referees' schedules
    ref_plans = []
    for r in refs:
        entries = []
        for it in items:
            if not it['status']['open'] or not truthy(it['refDueMs']):
                continue
            if r['id'] not in (plan['assign'].get(jstr(it['p']['id'])) or []):
                continue
            lead = num(r['leadDays']) if r.get('leadDays') is not None else 21
            reg = it['refDueMs'] - lead * DAY
            pr = _o(it['p'].get('references'))
            due = _o(pr.get('due'))
            entries.append({'programmeId': it['p']['id'], 'title': jget(it['p'], 'title'), 'institution': jget(it['p'], 'institution'), 'zone': it['bindingZone'],
                            'dueMs': it['refDueMs'], 'method': pr.get('method') or 'portal',
                            'registerByDay': local_day_of(reg, tz), 'chaseDay': local_day_of(it['refDueMs'] - chase_days * DAY, tz),
                            'late': reg < as_of_ms,
                            'note': (('asked for by the scholarship date to be safe (the page allows ' + jstr(due.get('days')) + ' days after the main deadline)') if it['deadline']['kind'] == 'funding' else ('references may arrive up to ' + jstr(due.get('days')) + ' days after the application deadline')) if due.get('kind') == 'offset' else ''})
        entries = _sort_by_number(entries, lambda e: e['dueMs'])
        ref_plans.append({'referee': r, 'entries': entries, 'load': len(entries), 'late': len([e for e in entries if e['late']])})

    # weeks strip
    bindings = [it for it in items if truthy(it['bindingMs']) and it['bindingMs'] > as_of_ms and it['status']['open']]
    last_ms = as_of_ms + 28 * DAY
    for it in bindings:
        last_ms = _max(last_ms, it['bindingMs'])
    start_day = day_number(as_of_local['y'], as_of_local['m'], as_of_local['d'])
    monday = start_day - ((weekday(as_of_local['y'], as_of_local['m'], as_of_local['d']) + 6) % 7)
    last_local = utc_to_local(tz, last_ms)
    end_day = _min(day_number(last_local['y'], last_local['m'], last_local['d']), monday + 7 * 26 - 1)
    busy = [{'from': _iso_day_number(b.get('from')), 'to': _iso_day_number(b.get('to')), 'label': b.get('label') or 'Busy'} for b in (prof.get('busy') or [])]
    weeks = []
    w = monday
    while w <= end_day:
        ws = from_day_number(w)
        wk = {'start': iso_date(ws['y'], ws['m'], ws['d']), 'deadlines': [], 'tasks': 0, 'busy': '', 'crunch': False}
        for it in bindings:
            l = utc_to_local(tz, it['bindingMs'])
            dn = day_number(l['y'], l['m'], l['d'])
            if w <= dn < w + 7:
                wk['deadlines'].append(it['p']['id'])
        for t in all_tasks:
            if t['done']:
                continue
            dn = _iso_day_number(t['day'])
            if w <= dn < w + 7:
                wk['tasks'] += 1
        for b in busy:
            if b['from'] < w + 7 and b['to'] >= w:
                wk['busy'] = b['label']
        wk['crunch'] = len(wk['deadlines']) >= 2 or (len(wk['deadlines']) >= 1 and truthy(wk['busy'])) or wk['tasks'] >= 6
        weeks.append(wk)
        w += 7

    # documents
    have_all = project.get('have')
    doc_rows = []
    for dt in DOC_TYPES:
        cells = {}
        anyreq = False
        for it in items:
            d = (it['p'].get('documents') or {}).get(dt['key'])
            if d:
                cells[jstr(it['p']['id'])] = d
                if d.get('status') == 'required' and it['status']['open']:
                    anyreq = True
        have = truthy(have_all) and truthy(_get(have_all, dt['key']))
        if cells:
            doc_rows.append({'key': dt['key'], 'label': dt['label'], 'tailored': dt['tailored'], 'cells': cells, 'needed': anyreq, 'have': have})
    ref_row = {'key': 'references', 'label': 'References', 'cells': {}, 'needed': False}
    for it in items:
        if truthy(it['refNeed']['count']):
            rn = it['refNeed']
            ref_row['cells'][jstr(it['p']['id'])] = {'status': 'required', 'notes': [jstr(rn['count']) + (' (' + jstr(rn['academic']) + ' academic)' if truthy(rn['academic']) else '')]}
            ref_row['needed'] = True

    # fees
    fees: Dict[str, Any] = {}
    for it in items:
        if not it['status']['open'] and it['p'].get('status') != 'submitted':
            continue
        f = (it['p'].get('fees') or {}).get('application')
        if truthy(f):
            key = jstr(jget(f, 'currency'))
            fees[key] = js_add(fees.get(key) or 0, jget(f, 'amount'))

    # headline
    upcoming = _sort_by_number(bindings, lambda it: it['bindingMs'])
    first = upcoming[0] if upcoming else None
    headline = None
    if first:
        fl = utc_to_local(tz, first['bindingMs'])
        fz = first['bindingZone']
        tl = utc_to_local(fz, first['bindingMs'])
        fin = first['deadline']['final']
        gap = js_round((fin['ms'] - first['bindingMs']) / DAY) if fin and not first['deadline'].get('multiIntake') and fin['ms'] > first['bindingMs'] + DAY else 0
        headline = {'programmeId': first['p']['id'], 'title': jget(first['p'], 'title'), 'institution': jget(first['p'], 'institution'), 'kind': first['deadline']['kind'],
                    'yourDay': fmt_day(fl, True), 'yourTime': fmt_time(fl), 'yourAbbr': fl['abbr'], 'theirTime': fmt_time(tl), 'theirAbbr': tl['abbr'],
                    'theirZoneLabel': (zone_info(fz) or {}).get('label') or fz,
                    'sameZone': offset_at(fz, first['bindingMs']) == offset_at(tz, first['bindingMs']), 'daysBeforeCourse': gap, 'leftMs': first['bindingMs'] - as_of_ms}
    week_end = local_day_of(as_of_ms + 7 * DAY, tz)
    summary = {
        'count': len(items),
        'open': len([it for it in items if it['status']['open']]),
        'submitted': len([it for it in items if not it['status']['open'] and it['p'].get('status') != 'withdrawn']),
        'first': headline,
        'tasksOpen': len([t for t in all_tasks if not t['done']]),
        'tasksThisWeek': len([t for t in all_tasks if not t['done'] and t['day'] < week_end]),
        'overdue': len([t for t in all_tasks if not t['done'] and t['overdue']]),
        'refsLate': sum(r['late'] for r in ref_plans),
        'requests': len([r for r in ref_plans if r['load']]),
        'portalEmails': sum(r['load'] for r in ref_plans),
        'shortChecks': sum(len([c for c in it['checks'] if c['level'] == 'short']) for it in items if it['status']['open']),
        'draftIssues': sum(len([d for d in it['drafts'] if d['check']['limitState'] == 'over' or d['check']['leftovers'] or d['check']['placeholders']]) for it in items),
        'crunchWeeks': len([w for w in weeks if w['crunch']]),
        'offers': len([it for it in items if it['p'].get('status') in ('offer', 'accepted')]),
        'waiting': len([it for it in items if it['p'].get('status') in ('submitted', 'interview')]),
        'toChase': len([it for it in items if it.get('arrival') and it['arrival']['chase']]),
        'fees': fees,
    }
    return {'asOfMs': as_of_ms, 'asOfLocal': as_of_local, 'today': today_iso, 'zone': tz,
            'items': items, 'tasks': all_tasks, 'referees': ref_plans, 'refPlan': plan, 'weeks': weeks,
            'documents': doc_rows, 'referencesRow': ref_row, 'statements': statement_plan([it['p'] for it in items]),
            'fees': fees, 'summary': summary}


# ------------------------------------------------------------------ CSV
_LINES = jre(r'\r?\n')


def detect_delimiter(text: str) -> str:
    first = next((l for l in _LINES.split(text) if trim(l)), '')
    counts = {',': 0, ';': 0, '\t': 0, '|': 0}
    q = False
    for c in first:
        if c == '"':
            q = not q
        elif not q and c in counts:
            counts[c] += 1
    best = ','
    for d in ('\t', ';', '|', ','):
        if counts[d] > counts[best]:
            best = d
    return best


class CsvRow(list):
    """A parsed CSV row that remembers the line it started on (row.line in JavaScript)."""
    line = 1


def parse_csv(text: Any, delim: Optional[str] = None) -> List[CsvRow]:
    text = sub(_C_BOM, to_js(jstr(text)) if truthy(text) else '', '', True)
    delim = delim or detect_delimiter(text)
    rows: List[CsvRow] = []
    row, field, q, i, line, row_line = CsvRow(), '', False, 0, 1, 1
    n = len(text)
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field += '"'
                    i += 2
                    continue
                q = False
                i += 1
                continue
            if c == '\n':
                line += 1
            field += c
            i += 1
            continue
        if c == '"' and trim(field) == '':
            q, field = True, ''
            i += 1
            continue
        if c == delim:
            row.append(field)
            field = ''
            i += 1
            continue
        if c == '\r':
            i += 1
            continue
        if c == '\n':
            row.append(field)
            row.line = row_line
            rows.append(row)
            row, field = CsvRow(), ''
            i += 1
            line += 1
            row_line = line
            continue
        field += c
        i += 1
    if field != '' or row:
        row.append(field)
        row.line = row_line
        rows.append(row)
    return rows


_CSV_FORMULA = jre(r'^[=+\-@]')
_CSV_NUMBER = jre(r'^-?\d')
_CSV_QUOTE = jre(r'[",\n\r]')


def csv_cell(v: Any) -> str:
    s = '' if v is None or v is UNDEFINED else jstr(v)
    if test(_CSV_FORMULA, s) and not test(_CSV_NUMBER, s):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if test(_CSV_QUOTE, s) else s


def to_csv(rows: List[list]) -> str:
    return '\ufeff' + '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


_NH_NON = jre(r'[^a-z0-9]+')


def norm_header(h: Any) -> str:
    return sub(_NH_NON, lower(h), ' ').strip(WS)


TRACKER_FIELDS = [
    ['institution', ['university', 'uni', 'institution', 'school', 'college', 'institute', 'provider', 'where']],
    ['title', ['programme', 'program', 'course', 'degree', 'title', 'masters', 'master s', 'programme name', 'course name']],
    ['deadline', ['deadline', 'closing date', 'close date', 'closes', 'due', 'due date', 'apply by', 'date']],
    ['time', ['time', 'deadline time', 'closing time']],
    ['zone', ['time zone', 'timezone', 'tz', 'zone']],
    ['status', ['status', 'stage', 'progress', 'state', 'where i am', 'where i m at', 'where im at', 'where i am at', 'my status', 'done']],
    ['fee', ['fee', 'application fee', 'cost', 'app fee']],
    ['url', ['link', 'url', 'website', 'portal', 'page', 'web']],
    ['notes', ['notes', 'note', 'comments', 'comment', 'remarks', 'to do', 'todo']],
    ['country', ['country', 'location', 'city']],
    ['round', ['round']],
]


def map_columns(headers: List[Any]) -> Dict[str, int]:
    mapping: Dict[str, int] = {}
    used = set()
    norm = [norm_header(h) for h in headers]
    for pass_no in (0, 1):
        for field, syns in TRACKER_FIELDS:
            if mapping.get(field) is not None:
                continue
            for i, h in enumerate(norm):
                if i in used:
                    continue
                if pass_no == 0:
                    hit = h in syns
                else:
                    hit = any(len(syn) >= 3 and (syn in h or (len(h) >= 3 and syn.startswith(h))) for syn in syns)
                if hit:
                    mapping[field] = i
                    used.add(i)
                    break
    return mapping


_ST = [(jre(src), k) for src, k in [
    (r'withdr|not applying|dropped|decided against|skip', 'withdrawn'),
    (r'reject|unsuccess|declined by|no offer', 'rejected'),
    (r'accepted offer|firm|enrol', 'accepted'),
    (r'declin', 'declined'),
    (r'offer', 'offer'),
    (r'interview', 'interview'),
    (r'submitted|applied|sent|done|complete', 'submitted'),
    (r'ready', 'ready'),
    (r'draft|writing|in progress|started|wip|working', 'drafting')]]
_ST_NOT = jre(r"not (?:yet )?started|haven'?t started|to ?do|^idea|maybe|thinking")


def status_from_text(s: Any) -> str:
    t = lower(s)
    if not trim(t) or test(_ST_NOT, t):
        return 'not-started'
    for rx, k in _ST:
        if test(rx, t):
            return k
    return 'not-started'


_SERIAL = jre(r'^(\d{5})(?:\.\d+)?$')


def parse_date_cell(s: Any, opts: Optional[dict] = None) -> Optional[dict]:
    t = trim(s)
    if not t:
        return None
    ds = find_dates(t, opts)
    if not ds:
        serial = _SERIAL.search(t)
        if serial:
            n = int(serial.group(1))
            if 30000 < n < 80000:
                dd = from_day_number(n - 25569)
                return {'date': iso_date(dd['y'], dd['m'], dd['d']), 'time': None, 'ambiguous': False, 'yearGuessed': False}
        return None
    d = ds[0]
    tm = {'h': num(d['time'][:2]), 'mi': num(d['time'][3:])} if d.get('time') else find_time(t[:d['start']] + ' ' + t[d['end']:])
    return {'date': iso_date(d['y'], d['m'], d['d']) if d['y'] else None, 'm': d['m'], 'd': d['d'], 'time': pad2(tm['h']) + ':' + pad2(tm['mi']) if tm else None,
            'ambiguous': d['form'] == 'numeric-ambiguous', 'yearGuessed': not d['y']}


# "Submitted 28/11", "Offer (conditional 2:1), reply by 15/01/2027" in a tracker row
_DAY_MONTH = jre(r'^\s*(\d{1,2})[\/.\-](\d{1,2})\s*$')


def day_month_only(cell: str, opts: Optional[dict] = None) -> Optional[dict]:
    m = _DAY_MONTH.search(cell)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    d = {'m': a, 'd': b} if opts and truthy(opts.get('usDates')) and b <= 31 and a <= 12 else {'m': b, 'd': a}
    return {'date': None, 'm': d['m'], 'd': d['d'], 'yearGuessed': True} if 1 <= d['m'] <= 12 and 1 <= d['d'] <= 31 else None


def _guess_year(cell: str, as_of_local: dict, opts: Optional[dict], future: bool) -> Optional[str]:
    d = parse_date_cell(cell, opts) or day_month_only(cell, opts)
    if not d:
        return None
    if not d['date'] or d['yearGuessed']:
        y = as_of_local['y']
        here, today = day_number(y, d['m'], min(d['d'], 28)), day_number(as_of_local['y'], as_of_local['m'], as_of_local['d'])
        if future and here < today - 120:
            y += 1
        elif not future and here > today:
            y -= 1
        return iso_date(y, d['m'], d['d'])
    return d['date']


def past_date(cell: str, as_of_local: dict, opts: Optional[dict] = None) -> Optional[str]:
    return _guess_year(cell, as_of_local, opts, False)


def future_date(cell: str, as_of_local: dict, opts: Optional[dict] = None) -> Optional[str]:
    return _guess_year(cell, as_of_local, opts, True)


DATEISH = r'(\d{1,2}[\/.\-]\d{1,2}(?:[\/.\-]\d{2,4})?|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}(?:\s+\d{4})?|\d{4}-\d{2}-\d{2})'
_TA_SENT = jre(r'(?:submitted|applied|sent)\s*(?:on\s*)?' + DATEISH, 'i')
_TA_REPLY = jre(r'(?:reply|respond|accept|decide)\s*(?:by|before)\s*' + DATEISH, 'i')
_TA_OFFER = jre(r'offer\s*(?:received|made|on)?\s*' + DATEISH, 'i')
_TA_CONDITIONAL = jre(r'conditional(?:\s+on)?(?:\s+(?:a|an|achieving|getting))?\s+((?:first|2[:.]1|2[:.]2|upper second|lower second)[^,;)]*)', 'i')
_TA_UNCONDITIONAL = jre(r'unconditional', 'i')
_TA_SCHOLARSHIP = jre(r'scholarship[^,;]{0,30}?((?:\u00a3|\u20ac|\$|S\$|CHF)\s?\d[\d,]*)', 'i')


def tracker_after(p: dict, text: str, as_of_local: dict, us: bool) -> None:
    """The sent date and the offer (reply-by date, conditions, scholarship) from a tracker row's words."""
    opts = {'usDates': us}
    m = _TA_SENT.search(text)
    if m and p.get('status') in AFTER:
        p['submittedOn'] = past_date(m.group(1), as_of_local, opts)
    if p.get('status') in ('offer', 'accepted'):
        off = p['offer'] if truthy(p.get('offer')) else {}
        r = _TA_REPLY.search(text)
        if r:
            off['replyBy'] = future_date(r.group(1), as_of_local, opts)
        o = _TA_OFFER.search(text)
        if o:
            off['received'] = past_date(o.group(1), as_of_local, opts)
        c = _TA_CONDITIONAL.search(text)
        if c:
            off['conditions'] = trim(c.group(1))
        elif test(_TA_UNCONDITIONAL, text):
            off['conditions'] = ''
        s = _TA_SCHOLARSHIP.search(text)
        if s:
            mm = money_in(s.group(1))
            if mm:
                off['scholarship'] = mm
        p['offer'] = off


_US_CELL = jre(r'^(\d{1,2})[\/.\-](\d{1,2})[\/.\-]\d{2,4}')


def import_tracker(text: Any, as_of_local: dict, user_zone: Optional[str]) -> dict:
    """Read the applicant's own tracker spreadsheet (any columns) into programmes."""
    rows = parse_csv(text)
    problems: List[dict] = []
    header_idx, mapping = -1, None
    for i in range(min(len(rows), 10)):
        m = map_columns(rows[i])
        if (m.get('institution') is not None or m.get('title') is not None) and len(m) >= 2:
            header_idx, mapping = i, m
            break
    if header_idx < 0:
        return {'programmes': [], 'problems': [{'line': 1, 'reason': 'No header row found. The first row should name columns such as University, Programme and Deadline.'}], 'mapping': {}, 'headers': []}
    headers = rows[header_idx]
    out = []

    def is_us(r):
        v = r[mapping['deadline']] if mapping.get('deadline') is not None and mapping['deadline'] < len(r) else ''
        mm = _US_CELL.search(trim(v or ''))
        return bool(mm) and num(mm.group(2)) > 12
    any_us = any(is_us(r) for r in rows[header_idx + 1:])
    for r in rows[header_idx + 1:]:
        def get(k, r=r):
            i = mapping.get(k)
            return squash(r[i]) if i is not None and i < len(r) else ''
        if not any(trim(c) for c in r):
            continue
        inst, title = get('institution'), get('title')
        if not inst and not title:
            problems.append({'line': r.line, 'reason': 'No university or programme name, so the row was skipped.'})
            continue
        dl, dl_text = None, get('deadline')
        if dl_text:
            dl = parse_date_cell(dl_text + (' ' + get('time') if get('time') else ''), {'usDates': any_us})
            if not dl:
                problems.append({'line': r.line, 'reason': 'Could not read the deadline "' + dl_text + '" for ' + (inst or title) + '. It was added without one.'})
            else:
                if not dl['date']:
                    y = as_of_local['y']
                    if day_number(y, dl['m'], min(dl['d'], 28)) < day_number(as_of_local['y'], as_of_local['m'], as_of_local['d']) - 120:
                        y += 1
                    dl['date'] = iso_date(y, dl['m'], dl['d'])
                    problems.append({'line': r.line, 'reason': 'No year in "' + dl_text + '": read as ' + plain_date(dl['date']) + '.'})
                if dl['ambiguous']:
                    problems.append({'line': r.line, 'reason': '"' + dl_text + '" could be day/month or month/day: read as ' + plain_date(dl['date']) + ' (day first). Check it.'})
        zone_cell = get('zone')
        zf = zone_from_cell(zone_cell) if zone_cell else find_zone(get('time') + ' ' + dl_text)
        if zone_cell and not zf:
            problems.append({'line': r.line, 'reason': 'Could not read the time zone "' + zone_cell + '" for ' + (inst or title) + ': its deadline is read as your own time. '
                             'Use a name such as Europe/Amsterdam or "Central time".'})
        country = None
        c_text = get('country')
        if c_text:
            country = next((c for c in COUNTRIES if lower(c) == lower(c_text)), None) or guess_country(c_text) or None
        fee_m = money_in(get('fee'))
        p = new_manual_programme({'institution': inst, 'title': title or 'Programme', 'country': country, 'zone': zf['zone'] if zf else None, 'deadline': dl['date'] if dl else None,
                                  'time': dl['time'] if dl else None, 'deadlineSource': 'From your tracker: "' + dl_text + '"', 'status': status_from_text(get('status')),
                                  'notes': get('notes'), 'url': get('url'), 'fee': fee_m, 'sourceName': 'Tracker row ' + jstr(r.line), 'seed': r.line}, as_of_local, user_zone)
        if dl and dl['ambiguous'] and p['dates']:
            p['dates'][0]['ambiguous'] = True
        p['trackerStatusText'] = get('status')
        tracker_after(p, get('status') + ' ' + get('notes'), as_of_local, any_us)
        out.append(p)
    mapped = {k: headers[i] for k, i in mapping.items()}
    used = set(mapping.values())
    return {'programmes': out, 'problems': problems, 'mapping': mapped, 'headers': headers,
            'ignored': [h for i, h in enumerate(headers) if i not in used and trim(h)]}


_NT_NON = jre(r'[^a-z0-9\u00c0-\u024f ]+')
_NT_DEGREE = jre(r'^(msc|ma|mba|ms|mres|mphil|llm|in|of|the|and|for|with|degree|programme|program|course)$')


# a tracker's time zone cell: "Europe/Amsterdam", "CET", "US Central", "NZ time", "Singapore"
ZONE_WORDS = {'eastern': 'America/New_York', 'us eastern': 'America/New_York', 'east coast': 'America/New_York', 'central': 'America/Chicago', 'us central': 'America/Chicago',
              'mountain': 'America/Denver', 'us mountain': 'America/Denver', 'pacific': 'America/Los_Angeles', 'us pacific': 'America/Los_Angeles', 'west coast': 'America/Los_Angeles',
              'nz': 'Pacific/Auckland', 'uk': 'Europe/London', 'gmt': 'Europe/London', 'irish': 'Europe/Dublin', 'cet': 'Europe/Paris', 'cest': 'Europe/Paris', 'eet': 'Europe/Helsinki',
              'aoe': 'AoE', 'utc': 'UTC'}
_ZC_TIME = jre(r'\s+(?:time|standard time|daylight time)$')
_ZC_BRACKETS = jre(r'[()]')


def zone_from_cell(cell: Any) -> Optional[dict]:
    t = trim(jstr(cell) if truthy(cell) else '')
    if not t:
        return None
    if t in ZONES:
        return {'zone': t}
    f = find_zone(t)
    if f:
        return f
    low = sub(_SPACES, sub(_ZC_BRACKETS, sub(_ZC_TIME, lower(t), '', True), ''), ' ')
    if low in ZONE_WORDS:
        return {'zone': ZONE_WORDS[low]}
    c = next((x for x in COUNTRIES if lower(x) == low), None)
    if c:
        return {'zone': COUNTRY_ZONE[c]}
    for zid in ZONES:
        if lower(zid.split('/')[-1].replace('_', ' ')) == low or lower(zid) == low:
            return {'zone': zid}
    return None


def name_tokens(s: Any) -> List[str]:
    return [w for w in _SPACES.split(sub(_NT_NON, lower(s), ' ')) if len(w) > 1 and not test(GENERIC_NAME_WORDS, w) and not test(_NT_DEGREE, w)]


def token_match(a: str, b: str) -> bool:
    """"env" and "environmental", "sci" and "science": a short word that starts a longer one counts."""
    if a == b:
        return True
    s, l = (a, b) if len(a) < len(b) else (b, a)
    return len(s) >= 3 and l.startswith(s)


def similarity(a: Any, b: Any) -> float:
    A, B = name_tokens(a), name_tokens(b)
    if not A or not B:
        return 0
    inter = len([w for w in A if any(token_match(w, v) for v in B)])
    return inter / min(len(A), len(B))


_AC_NON = jre(r'[^a-z0-9\u00c0-\u024f ]+')
_AC_SKIP = jre(r'^(and|of|the|for|in|with|msc|ma|mba|ms|mres|mphil|llm|pgdip|pgcert|degree|programme|program|course)$')
_AC_LETTERS = jre(r'^[a-z]+$')


def acronym_of(tokens: List[str], title: Any) -> bool:
    """'AI' in one title and 'Artificial Intelligence' in the other, 'MTE' and 'Management, Technology and Economics'."""
    words = [w for w in _SPACES.split(sub(_AC_NON, lower(title), ' ')) if w and not test(_AC_SKIP, w)]
    initials = ''.join(w[:1] for w in words)
    return any(2 <= len(a) <= 5 and test(_AC_LETTERS, a) and a in initials and a not in words for a in tokens)


def merge_tracker(existing: List[dict], incoming: List[dict]) -> dict:
    """Tracker rows are matched only against the programmes you already had (each name is
    split into words once), so a long tracker merges quickly and its own rows stay separate."""
    merged = existing[:]
    report: Dict[str, list] = {'matched': [], 'added': [], 'differences': []}
    cache: Dict[str, List[str]] = {}

    def toks(s):
        s = _text(s)
        if s not in cache:
            cache[s] = name_tokens(s)
        return cache[s]

    def sim(a, b):
        A, B = toks(a), toks(b)
        if not A or not B:
            return 0
        return len([w for w in A if any(token_match(w, v) for v in B)]) / min(len(A), len(B))
    for t in incoming:
        best, best_score = None, 0
        for p in existing:
            ts = sim(p.get('title'), t.get('title'))
            if ts == 0 and (acronym_of(toks(p.get('title')), t.get('title')) or acronym_of(toks(t.get('title')), p.get('title'))):
                ts = 0.5
            # two different programmes at the same university: titles with no word in common never match
            if ts == 0 and toks(p.get('title')) and toks(t.get('title')):
                continue
            s = sim(p.get('institution'), t.get('institution')) * 0.6 + ts * 0.4
            if s > best_score:
                best, best_score = p, s
        if best and best_score >= 0.5:
            if t['status'] != 'not-started':
                best['status'] = t['status']
            if truthy(t.get('submittedOn')):
                best['submittedOn'] = t['submittedOn']
            if truthy(t.get('offer')):
                best['offer'] = t['offer']
            if t.get('notes'):
                best['notes'] = best['notes'] + '\n' + t['notes'] if best.get('notes') else t['notes']
            if t.get('url') and not best.get('url'):
                best['url'] = t['url']
            if not best['fees'].get('application') and t['fees'].get('application'):
                best['fees']['application'] = t['fees']['application']
            has_app = any(d.get('include') is not False and d.get('category') == 'deadline' for d in best['dates'])
            if t['dates']:
                best['trackerDeadline'] = t['dates'][0]['date']
            if not has_app and t['dates']:
                d = clone(t['dates'][0])
                d['zone'] = best.get('zone')
                best['dates'].append(d)
            elif t['dates']:
                td = t['dates'][0]['date']
                page_dates = [x for x in best['dates'] if x.get('include') is not False and x.get('category') in ('deadline', 'funding')]
                if not any(x['date'] == td for x in page_dates):
                    report['differences'].append({'programmeId': best['id'], 'institution': best.get('institution'), 'tracker': td,
                                                  'page': [x['date'] + (' (funding)' if x['category'] == 'funding' else ' (' + jstr(jget(x['round'], 'label')) + ')' if x.get('round') else '') for x in page_dates]})
            report['matched'].append({'tracker': jstr(t.get('institution')) + ' ' + jstr(t.get('title')), 'programme': best['id']})
        else:
            merged.append(t)
            report['added'].append(t['id'])
    return {'programmes': merged, 'report': report}


_PR_HEADER = jre(r'^(name|referee|email|e mail|role|type|kind|time zone|timezone)$')
_PR_NAME = jre(r'^(name|referee|full name)$')
_PR_ROLE = jre(r'^(role|relationship|position|how they know me)$')
_PR_KIND = jre(r'^(type|kind|academic or professional|category)$')
_PR_EMAIL = jre(r'e ?mail')
_PR_ZONE = jre(r'zone')
_PR_LEAD = jre(r'lead|notice|days')
_PR_SPLIT = jre(r'\s+[-|]\s+|\s*;\s*')
_PR_AT = jre(r'@')
_PR_EM = jre(r'''[^\s<>"]+@[^\s<>"]+\.[a-z]{2,}''', 'i')
_PR_PROF = jre(r'professional|employer|manager|work|intern|placement|supervisor at|director|colleague|line manager')
_PR_NOT_PROF = jre(r'academic|lecturer|professor|tutor|dissertation|module|convenor')
_PR_ACAD = jre(r'academic|lecturer|professor|\bprof\b|\bdr\b|tutor|supervisor|dissertation|module|convenor|teacher')
_PR_IS_ACAD = jre(r'^academic')
_PR_IS_PROF = jre(r'^professional')


def parse_referees(text: Any) -> dict:
    """Referees from a CSV with headers or from plain lines ('name - role - email')."""
    t = sub(_C_BOM, to_js(jstr(text)) if truthy(text) else '', '', True)
    out: List[dict] = []
    problems: List[dict] = []
    if not [l for l in _LINES.split(t) if trim(l)]:
        return {'referees': out, 'problems': problems}
    rows = parse_csv(t)
    head = [norm_header(h) for h in rows[0]]
    has_header = any(test(_PR_HEADER, h) for h in head)

    def idx(rx):
        return next((i for i, h in enumerate(head) if test(rx, h)), -1)
    for r in (rows[1:] if has_header else rows):
        if not any(trim(c) for c in r):
            continue
        role, email, zone, lead, kind_text = '', '', '', None, ''
        if has_header:
            def g(i, r=r):
                return squash(r[i]) if 0 <= i < len(r) else ''
            name = g(idx(_PR_NAME))
            role = g(idx(_PR_ROLE))
            kind_text = g(idx(_PR_KIND))
            email = g(idx(_PR_EMAIL))
            zone = g(idx(_PR_ZONE))
            ld = g(idx(_PR_LEAD))
            lead = parse_int(ld) if ld else None
        else:
            parts = [squash(x) for x in r] if len(r) > 1 else _PR_SPLIT.split(squash(r[0]))
            name = parts[0]
            for x in parts[1:]:
                if test(_PR_AT, x):
                    email = x
                elif find_zone(x) or x in ZONES:
                    zone = x
                else:
                    role = role + ', ' + x if role else x
        if not name:
            problems.append({'line': r.line, 'reason': 'No name on this line.'})
            continue
        em = _PR_EM.search(email or '')
        zf = zone if zone in ZONES else (find_zone(zone or '') or {}).get('zone')
        blob = lower(kind_text + ' ' + role + ' ' + name)
        if test(_PR_PROF, blob) and not test(_PR_NOT_PROF, lower(kind_text + ' ' + role)):
            kind = 'professional'
        else:
            kind = 'academic' if test(_PR_ACAD, blob) else 'professional'
        if test(_PR_IS_ACAD, lower(kind_text)):
            kind = 'academic'
        if test(_PR_IS_PROF, lower(kind_text)):
            kind = 'professional'
        out.append({'id': 'r' + hash(name + '|' + (em.group(0) if em else '')), 'name': name, 'role': role, 'kind': kind, 'email': em.group(0) if em else '',
                    'timeZone': zf or 'Europe/London', 'leadDays': lead if lead is not None and not isnan(lead) else 21})
    return {'referees': out, 'problems': problems}


# ------------------------------------------------------------------ exports
_ICS_NL = jre(r'\r?\n')


def ics_escape(s: Any) -> str:
    s = jstr(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,')
    return sub(_ICS_NL, s, '\\n')


def utf8_bytes(s: str) -> List[int]:
    out: List[int] = []
    i, n = 0, len(s)
    while i < n:
        c = ord(s[i])
        if 0xd800 <= c <= 0xdbff and i + 1 < n:
            c = 0x10000 + ((c - 0xd800) << 10) + (ord(s[i + 1]) - 0xdc00)
            i += 1
        if c < 0x80:
            out.append(c)
        elif c < 0x800:
            out += [0xc0 | (c >> 6), 0x80 | (c & 63)]
        elif c < 0x10000:
            out += [0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63)]
        else:
            out += [0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63)]
        i += 1
    return out


def ics_fold(line: str) -> str:
    size, out, cur = 0, '', ''
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if '\ud800' <= ch <= '\udbff' and i + 1 < n:
            ch += line[i + 1]
            i += 1
        b = len(utf8_bytes(ch))
        if size + b > (74 if out else 75):
            out += ('\r\n ' if out else '') + cur
            cur, size = '', 0
        cur += ch
        size += b
        i += 1
    return out + '\r\n ' + cur if out else cur


def ics_stamp(ms) -> str:
    y, m, d, h, mi, _ = utc_parts(ms)
    return pad4(y) + pad2(m) + pad2(d) + 'T' + pad2(h) + pad2(mi) + '00Z'


_TASK_UID = jre(r'[^A-Za-z0-9-]')


def _item_for(a: dict, pid: str) -> Optional[dict]:
    return next((x for x in a['items'] if x['p']['id'] == pid), None)


def to_ics(project: dict, a: dict) -> dict:
    """The calendar: one event per binding deadline (with alarms) and one all-day event per task."""
    L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Final call//Application deadlines//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:Applications (Final call)']
    stamp = ics_stamp(a['asOfMs'])
    events = 0
    for it in a['items']:
        if not truthy(it['bindingMs']) or not it['status']['open']:
            continue
        p = it['p']
        theirs = utc_to_local(it['bindingZone'], it['bindingMs'])
        L += ['BEGIN:VEVENT', 'UID:deadline-' + jstr(p['id']) + '@final-call', 'DTSTAMP:' + stamp, 'DTSTART:' + ics_stamp(it['bindingMs'] - 30 * MIN), 'DTEND:' + ics_stamp(it['bindingMs']),
              'SUMMARY:' + ics_escape('CLOSES: ' + jstr(jget(p, 'title')) + ' (' + jstr(jget(p, 'institution')) + ')'),
              'DESCRIPTION:' + ics_escape(jstr(it['deadline']['reason']) + '\nTheir time: ' + fmt_day(theirs, True) + ', ' + fmt_time(theirs) + ' ' + theirs['abbr'] + '.' + ('\n' + jstr(p['url']) if truthy(p.get('url')) else ''))]
        if truthy(p.get('url')):
            L.append('URL:' + jstr(p['url']))
        L += ['BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + ics_escape('One week left: ' + jstr(jget(p, 'institution'))), 'TRIGGER:-P7D', 'END:VALARM']
        L += ['BEGIN:VALARM', 'ACTION:DISPLAY', 'DESCRIPTION:' + ics_escape('Closes tomorrow: ' + jstr(jget(p, 'institution'))), 'TRIGGER:-P1D', 'END:VALARM']
        L.append('END:VEVENT')
        events += 1
    for t in a['tasks']:
        if t['done'] or t['kind'] == 'submit':
            continue
        it = _item_for(a, t['programmeId'])
        nxt = from_day_number(_iso_day_number(t['day']) + 1)
        L += ['BEGIN:VEVENT', 'UID:task-' + sub(_TASK_UID, t['id'], '-') + '@final-call', 'DTSTAMP:' + stamp, 'DTSTART;VALUE=DATE:' + t['day'].replace('-', ''),
              'DTEND;VALUE=DATE:' + iso_date(nxt['y'], nxt['m'], nxt['d']).replace('-', ''), 'SUMMARY:' + ics_escape(t['title'] + ': ' + (jstr(jget(it['p'], 'institution')) if it else ''))]
        if t['detail']:
            L.append('DESCRIPTION:' + ics_escape(t['detail']))
        L += ['TRANSP:TRANSPARENT', 'END:VEVENT']
        events += 1
    L.append('END:VCALENDAR')
    return {'text': '\r\n'.join(ics_fold(l) for l in L) + '\r\n', 'events': events}


def _by_binding(a: dict) -> List[dict]:
    return _sort_by_number(a['items'], lambda it: it['bindingMs'] if truthy(it['bindingMs']) else INF)


def tracker_csv(project: dict, a: dict) -> str:
    tz = a['zone']
    rows: List[list] = [['Institution', 'Programme', 'Status', 'Closes (your time)', 'Closes (their time)', 'Why this date', 'Time left', 'Other dates', 'Application fee', 'References', 'Referees',
                         'Statement', 'Requirement checks', 'Next step', 'Next step due', 'Page', 'Notes']]
    for it in _by_binding(a):
        p, b = it['p'], it['bindingMs']
        ref_names = [x for x in ((_find(project.get('referees') or [], 'id', rid) or {}).get('name') or '' for rid in it['refIds']) if truthy(x)]
        fees = p.get('fees') or {}
        rn = it['refNeed']
        rows.append([
            p.get('institution'), p.get('title'), it['status']['label'],
            fmt_instant(b, tz) if truthy(b) else '', fmt_instant(b, it['bindingZone']) if truthy(b) else '',
            it['deadline']['reason'], fmt_left(b - a['asOfMs']) if truthy(b) else '',
            '; '.join((jstr(jget(x['d']['round'], 'label')) + ' ' if truthy(x['d'].get('round')) else '') + fmt_instant(x['ms'], tz) for x in it['deadline']['alternatives']),
            fmt_money(jget(fees['application'], 'amount'), jget(fees['application'], 'currency')) if truthy(fees.get('application')) else ('None' if truthy(fees.get('none')) else ''),
            jstr(rn['count']) + (' (' + jstr(rn['academic']) + ' academic)' if truthy(rn['academic']) else '') if truthy(rn['count']) else ('None' if truthy(p.get('references')) and truthy(_o(p['references']).get('none')) else ''),
            '; '.join(jstr(x) for x in ref_names),
            describe_limit(p['documents']['statement'].get('limit')) if truthy((p.get('documents') or {}).get('statement')) else '',
            ' | '.join(c['title'] + ': ' + jstr(c['text']) for c in it['checks'] if c['level'] not in ('meets', 'info')) or 'No problems found',
            it['next']['title'] if it['next'] else '', it['next']['day'] if it['next'] else '',
            p['url'] if truthy(p.get('url')) else '', p['notes'] if truthy(p.get('notes')) else '',
        ])
    return to_csv(rows)


def tasks_csv(project: dict, a: dict) -> str:
    rows: List[list] = [['Date', 'Task', 'Institution', 'Programme', 'Detail', 'Done']]
    for t in a['tasks']:
        it = _item_for(a, t['programmeId'])
        rows.append([t['day'], t['title'], it['p'].get('institution') if it else '', it['p'].get('title') if it else '', t['detail'], 'yes' if t['done'] else ''])
    return to_csv(rows)


def documents_csv(project: dict, a: dict) -> str:
    progs = [it['p'] for it in a['items']]
    rows: List[list] = [['Document'] + [p.get('institution') for p in progs]]
    for r in a['documents'] + [a['referencesRow']]:
        row = [r['label']]
        for p in progs:
            c = r['cells'].get(jstr(p['id']))
            if not c:
                row.append('')
                continue
            bits = [c.get('status')]
            if truthy(c.get('limit')):
                bits.append(describe_limit(c['limit']))
            if isinstance(c.get('notes'), list) and c['notes']:  # c.notes && c.notes.length
                bits.append(jjoin(', ', c['notes']))
            row.append(jjoin('; ', bits))
        rows.append(row)
    return to_csv(rows)


B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'


def base64(data: List[int]) -> str:
    out = []
    n = len(data)
    for i in range(0, n, 3):
        v = (data[i] << 16) | ((data[i + 1] if i + 1 < n else 0) << 8) | (data[i + 2] if i + 2 < n else 0)
        out.append(B64[(v >> 18) & 63] + B64[(v >> 12) & 63] + (B64[(v >> 6) & 63] if i + 1 < n else '=') + (B64[v & 63] if i + 2 < n else '='))
    return ''.join(out)


_PRINTABLE = jre(r'^[\x20-\x7e]*$')


def mime_header(s: str) -> str:
    return s if test(_PRINTABLE, s) else '=?UTF-8?B?' + base64(utf8_bytes(s)) + '?='


def to_eml(to: Optional[dict], subject: str, body: str) -> str:
    """An unsent email draft (.eml) that opens in Outlook or Apple Mail."""
    lines = []
    if to and to.get('email'):
        lines.append('To: ' + ('"' + mime_header(to['name']).replace('"', '') + '" ' if to.get('name') else '') + '<' + to['email'] + '>')
    lines += ['Subject: ' + mime_header(subject), 'X-Unsent: 1', 'MIME-Version: 1.0', 'Content-Type: text/plain; charset=UTF-8', 'Content-Transfer-Encoding: 8bit', '']
    return '\r\n'.join(lines) + '\r\n' + sub(_ICS_NL, jstr(body), '\r\n') + '\r\n'


def pack_markdown(project: dict, a: dict) -> str:
    tz = a['zone']
    L = ['# Applications at ' + fmt_day(a['asOfLocal'], True), '', 'Times are ' + jstr((zone_info(tz) or {}).get('label') or tz) + '.', '', '## Departures', '']
    for it in _by_binding(a):
        when = fmt_instant(it['bindingMs'], tz) + ' (' + fmt_left(it['bindingMs'] - a['asOfMs']) + ')' if truthy(it['bindingMs']) else jstr(it['deadline']['reason'])
        L.append('- **' + jstr(jget(it['p'], 'institution')) + '**, ' + jstr(jget(it['p'], 'title')) + ': ' + when + '. ' + it['status']['label'] + '.')
    L += ['', '## To do', '']
    for t in a['tasks']:
        it = _item_for(a, t['programmeId'])
        L.append('- [' + ('x' if t['done'] else ' ') + '] ' + t['day'] + ' ' + t['title'] + ' (' + (jstr(jget(it['p'], 'institution')) if it else '') + ')')
    return '\n'.join(L) + '\n'


def week_digest(project: dict, a: dict, days: int = 7) -> str:
    days = days or 7
    tz = a['zone']
    limit = local_day_of(a['asOfMs'] + days * DAY, tz)
    due = [t for t in a['tasks'] if not t['done'] and t['day'] < limit]
    closing = _sort_by_number([it for it in a['items'] if truthy(it['bindingMs']) and it['status']['open'] and it['bindingMs'] > a['asOfMs'] and local_day_of(it['bindingMs'], tz) < limit], lambda it: it['bindingMs'])
    L = ['Applications: the next ' + jstr(days) + ' days from ' + fmt_day(a['asOfLocal'], True), '']
    if not due and not closing:
        first = a['summary']['first']
        L.append('Nothing due. Next deadline: ' + (jstr(first['institution']) + ', ' + first['yourDay'] if first else 'none') + '.')
    for it in closing:
        L.append('CLOSES ' + fmt_instant(it['bindingMs'], tz) + ': ' + jstr(jget(it['p'], 'title')) + ', ' + jstr(jget(it['p'], 'institution')))
    if closing:
        L.append('')
    for t in due:
        it = _item_for(a, t['programmeId'])
        L.append(('OVERDUE ' if t['overdue'] else '') + fmt_day(tt_local(t['day'])) + '  ' + t['title'] + ' (' + (jstr(jget(it['p'], 'institution')) if it else '') + ')' + (': ' + t['detail'] if t['detail'] else ''))
    return '\n'.join(L) + '\n'


# ------------------------------------------------------------------ project files
def new_project(profile: Optional[dict] = None) -> dict:
    return {
        'app': 'final-call', 'version': VERSION, 'asOf': None,
        'profile': profile or {'name': '', 'timeZone': 'Europe/London', 'homeCountry': 'United Kingdom', 'needFunding': False, 'aim': 'last-safe', 'rollingDays': 28,
                               'degree': {'classification': '', 'percent': '', 'gpa': '', 'predicted': True, 'englishTaught': True, 'country': 'United Kingdom'},
                               'english': {'test': 'none', 'overall': '', 'components': {}, 'date': ''}, 'tests': {}, 'busy': []},
        'programmes': [], 'referees': [], 'assignments': {}, 'drafts': [], 'done': {}, 'have': {}, 'settings': {'chaseDays': 7},
    }


def find_by_key(programmes: List[dict], key: Any) -> Optional[dict]:
    k = lower(key)
    return next((p for p in programmes if k in lower(jstr(p.get('institution')) + ' ' + jstr(p.get('title')) + ' ' + jstr((p.get('source') or {}).get('name')))), None)


_DRAFT_EXT = jre(r'\.(txt|md|markdown|text)$', 'i')


def build_project(inputs: dict) -> dict:
    """Build a whole project from raw inputs: pages [{name, text}], tracker, referees, profile,
    drafts [{name, text, programmes: [name fragment]}], asOf, done ['key:kind']."""
    inputs = deep(inputs, to_js)
    project = new_project(clone(inputs['profile']) if truthy(inputs.get('profile')) else None)
    project['asOf'] = inputs.get('asOf') or None
    tz = project['profile'].get('timeZone') or 'Europe/London'
    as_of_local = utc_to_local(tz, as_of_ms_of(project, inputs.get('nowMs')))
    report: Dict[str, Any] = {'pages': [], 'tracker': None, 'referees': None}
    for pg in inputs.get('pages') or []:
        p = read_programme(pg, as_of_local, {'userZone': tz})
        project['programmes'].append(p)
        report['pages'].append({'name': pg.get('name'), 'id': p['id'], 'title': p['title'], 'institution': p['institution'], 'dates': len(p['dates']), 'warnings': p['warnings']})
    if truthy(inputs.get('tracker')):
        tr = import_tracker(inputs['tracker'], as_of_local, tz)
        merged = merge_tracker(project['programmes'], tr['programmes'])
        project['programmes'] = merged['programmes']
        report['tracker'] = {'mapping': tr['mapping'], 'problems': tr['problems'], 'matched': len(merged['report']['matched']), 'added': len(merged['report']['added']), 'differences': merged['report']['differences']}
    if truthy(inputs.get('referees')):
        rf = parse_referees(inputs['referees'])
        project['referees'] = rf['referees']
        report['referees'] = rf['problems']
    for i, d in enumerate(inputs.get('drafts') or []):
        ids = [p['id'] for p in (find_by_key(project['programmes'], k) for k in (d.get('programmes') or [])) if p]
        project['drafts'].append({'id': 'd' + hash(jstr(d.get('name')) + '|' + jstr(i)), 'name': sub(_DRAFT_EXT, jstr(d.get('name')), '', True), 'text': d.get('text'), 'programmeIds': ids})
    for key in inputs.get('done') or []:
        parts = jstr(key).split(':')
        p = find_by_key(project['programmes'], parts[0])
        if p:
            project['done'][p['id'] + ':' + (parts[1] if len(parts) > 1 else 'undefined')] = True
    return {'project': project, 'report': report}


def jsonable(v: Any) -> Any:
    """What JSON.stringify would write: integral numbers without '.0', NaN as null, real characters."""
    if isinstance(v, bool) or v is None or isinstance(v, int):
        return v
    if isinstance(v, float):
        return None if v != v or v in (INF, -INF) else (int(v) if v.is_integer() else v)
    if isinstance(v, str):
        return from_js(v)
    if isinstance(v, dict):
        return {from_js(jstr(k)): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    return None


def iso_timestamp(ms) -> str:
    """Date.prototype.toISOString."""
    y, m, d, h, mi, _ = utc_parts(ms)
    return pad4(y) + '-' + pad2(m) + '-' + pad2(d) + 'T' + pad2(h) + ':' + pad2(mi) + ':' + pad2(int(ms) % MIN // 1000) + '.' + ('%03d' % (int(ms) % 1000)) + 'Z'


def serialise(project: dict, now_ms=None) -> str:
    saved = iso_timestamp(int(time.time() * 1000) if now_ms is None else now_ms)
    return json.dumps(jsonable({'app': 'final-call', 'version': VERSION, 'savedAt': saved, 'project': project}), indent=2, ensure_ascii=False)


_ISO_DAY = jre(r'^\d{4}-\d{2}-\d{2}$')


def _is_obj(v: Any) -> bool:
    return isinstance(v, dict)


def _iso_day(v: Any) -> bool:
    """/^\\d{4}-\\d{2}-\\d{2}$/.test(v) with JavaScript's String(v), 'undefined' for a missing value."""
    return test(_ISO_DAY, jstr(v))


def load_project(text: Any) -> dict:
    """Open a plan file written by the browser app or by serialise(), repairing hand-edited parts
    exactly as the browser does; raises ValueError for a file that is not a plan."""
    try:
        data = json.loads(sub(_C_BOM, jstr(text), '', True))
    except ValueError:
        raise ValueError('This is not a Final call plan file (it is not valid JSON).') from None
    p = data['project'] if isinstance(data, dict) and truthy(data.get('project')) else data
    if not isinstance(p, dict) or not isinstance(p.get('programmes'), list):
        raise ValueError('This file has no programmes in it, so it is not a Final call plan.')
    p = deep(p, to_js)
    base = new_project()
    for k in base:
        if p.get(k) is None:
            p[k] = base[k]
    profile = base['profile']
    if _is_obj(p['profile']) and p['profile'] is not profile:
        profile.update(p['profile'])
    p['profile'] = profile
    fresh = new_project()['profile']
    for k in ('degree', 'english', 'tests'):
        if not _is_obj(profile.get(k)):
            profile[k] = fresh[k]
    if not _is_obj(profile['english'].get('components')):
        profile['english']['components'] = {}
    if not isinstance(profile.get('busy'), list):
        profile['busy'] = []
    profile['busy'] = [b for b in profile['busy'] if _is_obj(b) and _iso_day(jget(b, 'from')) and _iso_day(jget(b, 'to'))]
    if not zone_info(profile.get('timeZone')):
        profile['timeZone'] = 'Europe/London'
    for k in ('assignments', 'done', 'have', 'settings'):
        if not _is_obj(p.get(k)):
            p[k] = base[k]
    if not isinstance(p.get('referees'), list):
        p['referees'] = []
    if not isinstance(p.get('drafts'), list):
        p['drafts'] = []
    p['referees'] = [r for r in p['referees'] if _is_obj(r)]
    for i, r in enumerate(p['referees']):
        r['id'] = r['id'] if truthy(r.get('id')) else 'r' + hash('ref|' + jstr(i) + '|' + (jstr(r['name']) if truthy(r.get('name')) else ''))
        r['name'] = 'Referee' if r.get('name') is None else jstr(r['name'])
        r['kind'] = 'professional' if r.get('kind') == 'professional' else 'academic'
        if not zone_info(r.get('timeZone')):
            r['timeZone'] = 'Europe/London'
    p['drafts'] = [d for d in p['drafts'] if _is_obj(d)]
    for i, d in enumerate(p['drafts']):
        d['id'] = d['id'] if truthy(d.get('id')) else 'd' + hash('draft|' + jstr(i))
        d['name'] = 'Draft' if d.get('name') is None else jstr(d['name'])
        d['text'] = '' if d.get('text') is None else jstr(d['text'])
        d['programmeIds'] = d['programmeIds'] if isinstance(d.get('programmeIds'), list) else []
    p['programmes'] = [q for q in p['programmes'] if _is_obj(q)]
    for i, q in enumerate(p['programmes']):
        q['id'] = q['id'] if truthy(q.get('id')) else 'p' + hash('plan|' + jstr(i) + '|' + (jstr(q['title']) if truthy(q.get('title')) else ''))
        q['title'] = 'Programme' if q.get('title') is None else jstr(q['title'])
        q['institution'] = '' if q.get('institution') is None else jstr(q['institution'])
        if not zone_info(q.get('zone')):
            q['zone'] = profile['timeZone']
        dates = q['dates'] if isinstance(q.get('dates'), list) else []
        q['dates'] = [d for d in dates if _is_obj(d) and _iso_day(d['date'] if truthy(d.get('date')) else '')]
        for j, d in enumerate(q['dates']):
            d['id'] = d['id'] if truthy(d.get('id')) else jstr(q['id']) + '-d' + jstr(j)
            if not zone_info(d.get('zone')):
                d['zone'] = q['zone']
            d['category'] = d['category'] if isinstance(d.get('category'), str) and truthy(CAT_LABEL.get(d['category'])) else 'other'
            d['audience'] = d['audience'] if truthy(d.get('audience')) else 'all'
            d['snippet'] = '' if d.get('snippet') is None else jstr(d['snippet'])
        q['documents'] = q['documents'] if _is_obj(q.get('documents')) else {}
        for k in list(q['documents']):
            doc = q['documents'][k]
            if not _is_obj(doc):
                del q['documents'][k]
            else:
                doc['notes'] = doc['notes'] if isinstance(doc.get('notes'), list) else []
        if not _is_obj(q.get('fees')):
            q['fees'] = _empty_fees()
        if not isinstance(q['fees'].get('tuition'), list):
            q['fees']['tuition'] = []
        q['prompts'] = q['prompts'] if isinstance(q.get('prompts'), list) else []
        q['topics'] = q['topics'] if isinstance(q.get('topics'), list) else []
        q['status'] = status_info(q.get('status'))['key']
        q['source'] = q['source'] if _is_obj(q.get('source')) else {'name': 'Plan file', 'kind': 'manual', 'chars': 0}
    return p
