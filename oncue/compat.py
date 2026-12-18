"""Helpers that make Python agree with the browser's JavaScript.

The model was written in JavaScript first and the browser app still runs that
version. Wherever the two languages differ (rounding, regular expressions,
string lengths, number formatting, JSON), these helpers reproduce what the
JavaScript does, so both versions give the same answers for the same files.
"""

import math
import re
from decimal import Decimal, ROUND_HALF_UP

INF = math.inf

# What JavaScript's \s and String.prototype.trim() count as white space.
WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_WS_CLASS = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_LT_CLASS = r'\n\r\u2028\u2029'


def rnd(x):
    """Math.floor(x + 0.5): halves always round up, never to even."""
    if isinstance(x, int):
        return x
    return math.floor(x + 0.5) if math.isfinite(x) else x


def floor(x):
    """Math.floor, which lets infinity and NaN through instead of failing."""
    if isinstance(x, int):
        return x
    return math.floor(x) if math.isfinite(x) else x


def ceil(x):
    """Math.ceil, with the same tolerance as floor()."""
    if isinstance(x, int):
        return x
    return math.ceil(x) if math.isfinite(x) else x


def div(a, b):
    """Division that gives infinity or NaN for zero, as JavaScript does."""
    if b:
        return a / b
    if a != a or a == 0:
        return math.nan
    return math.copysign(INF, a) * math.copysign(1, b)


def truthy(x):
    """JavaScript truthiness: 0, NaN, '' and null are false; objects are true."""
    if isinstance(x, float):
        return x == x and x != 0
    if isinstance(x, (dict, list)):
        return True
    return bool(x)


def js_num(x):
    """String(number): integers without '.0', JavaScript's exponent rules."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
        if abs(x) < 10 ** 21:
            return str(x)
        x = float(x)
    if x != x:
        return 'NaN'
    if x in (INF, -INF):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    sign = '-' if x < 0 else ''
    tup = Decimal(repr(abs(x))).as_tuple()
    digits, exp = list(tup.digits), tup.exponent
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exp += 1
    ds = ''.join(map(str, digits))
    k, n = len(ds), len(ds) + exp
    if k <= n <= 21:
        return sign + ds + '0' * (n - k)
    if 0 < n <= 21:
        return sign + ds[:n] + '.' + ds[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * (-n) + ds
    e = n - 1
    mant = ds if k == 1 else ds[0] + '.' + ds[1:]
    return sign + mant + 'e' + ('+' if e >= 0 else '-') + str(abs(e))


def to_fixed(x, digits):
    """Number.prototype.toFixed: rounds the exact binary value, ties upwards."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return js_num(x)
    if x == 0:
        x = 0
    q = Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return format(q, 'f')


def js_trim(s):
    """String.prototype.trim(), which keeps characters Python would strip."""
    return s.strip(WS_CHARS)


def js_number(s):
    """Number(string): blank is 0, anything unreadable is NaN."""
    s = js_trim(s)
    if not s:
        return 0
    m = re.fullmatch(r'0([xob])([0-9a-f]+)', s, re.I)
    if m:
        base = {'x': 16, 'o': 8, 'b': 2}[m.group(1).lower()]
        try:
            return float(int(m.group(2), base))
        except ValueError:
            return math.nan
    if re.fullmatch(r'[+-]?Infinity', s):
        return -INF if s[0] == '-' else INF
    if re.fullmatch(r'[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?', s):
        return float(s)
    return math.nan


def has_astral(s):
    """True when s holds characters that take two UTF-16 units."""
    return not s.isascii() and any(ord(c) > 0xFFFF for c in s)


def js_len(s):
    """String.prototype.length: UTF-16 code units, not characters."""
    if s.isascii():
        return len(s)
    return len(s) + sum(1 for c in s if ord(c) > 0xFFFF)


def js_slice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    if not has_astral(s):
        return s[start:end]
    units = s.encode('utf-16-le', 'surrogatepass')
    a = start * 2
    b = None if end is None else end * 2
    return units[a:b].decode('utf-16-le', 'surrogatepass')


def js_keys(d):
    """Object.keys order: whole-number keys first, ascending, then the rest."""
    def index(k):
        if isinstance(k, int):
            return k
        if isinstance(k, str) and k.isdigit() and k.isascii() and (k == '0' or k[0] != '0') and int(k) < 2 ** 32 - 1:
            return int(k)
        return None
    nums = sorted((index(k), k) for k in d if index(k) is not None)
    return [k for _, k in nums] + [k for k in d if index(k) is None]


def _quote(s):
    out = ['"']
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        c = ord(ch)
        if ch == '"':
            out.append('\\"')
        elif ch == '\\':
            out.append('\\\\')
        elif c < 0x20:
            out.append({8: '\\b', 9: '\\t', 10: '\\n', 12: '\\f', 13: '\\r'}.get(c, '\\u%04x' % c))
        elif 0xD800 <= c <= 0xDBFF and i + 1 < n and 0xDC00 <= ord(s[i + 1]) <= 0xDFFF:
            out.append(chr(0x10000 + ((c - 0xD800) << 10) + (ord(s[i + 1]) - 0xDC00)))
            i += 1
        elif 0xD800 <= c <= 0xDFFF:
            out.append('\\u%04x' % c)
        else:
            out.append(ch)
        i += 1
    out.append('"')
    return ''.join(out)


def js_stringify(value, indent=None):
    """JSON.stringify(value, null, indent), character for character."""
    gap = ' ' * indent if isinstance(indent, int) else (indent or '')

    def enc(v, level):
        if v is None:
            return 'null'
        if v is True or v is False:
            return 'true' if v else 'false'
        if isinstance(v, (int, float)):
            return js_num(v) if isinstance(v, int) or math.isfinite(v) else 'null'
        if isinstance(v, str):
            return _quote(v)
        inner, outer = '\n' + gap * (level + 1), '\n' + gap * level
        if isinstance(v, (list, tuple)):
            if not v:
                return '[]'
            items = [enc(x, level + 1) for x in v]
            return '[' + inner + (',' + inner).join(items) + outer + ']' if gap else '[' + ','.join(items) + ']'
        if isinstance(v, dict):
            items = [_quote(str(k)) + (': ' if gap else ':') + enc(v[k], level + 1) for k in js_keys(v)]
            if not items:
                return '{}'
            return '{' + inner + (',' + inner).join(items) + outer + '}' if gap else '{' + ','.join(items) + '}'
        raise TypeError('cannot write %r as JSON' % type(v))

    return enc(value, 0)


def _js_canon(c):
    u = c.upper()
    if len(u) != 1 or (ord(c) >= 128 and ord(u) < 128):
        return c
    return u


def _case_class(ch, written, ignore, in_class):
    """A non-ASCII letter under the i flag matches its other case too."""
    if not ignore or ord(ch) < 128:
        return written
    target = _js_canon(ch)
    variants = []
    for c in (ch, ch.lower(), ch.upper(), ch.title()):
        if len(c) == 1 and _js_canon(c) == target and c not in variants:
            variants.append(c)
    if len(variants) == 1:
        return written
    if in_class:
        raise ValueError('case-folded letter inside a character class is not supported')
    return '[' + ''.join(variants) + ']'


def js_regex(source, flags=''):
    """Compile a JavaScript regular expression (without the u flag) for Python.

    JavaScript reads \\d, \\w and \\b as ASCII only, \\s as its own wider set of
    spaces, '.' as anything but a line break, '$' as the very end, and with
    the m flag '^' and '$' at any line break. Under the i flag it matches the
    other case of accented letters too. This rewrites the pattern so Python's
    re module does exactly that.
    """
    ignore, multi = 'i' in flags, 'm' in flags
    out, i, n, in_class = [], 0, len(source), False
    while i < n:
        ch = source[i]
        if not in_class and source.startswith(r'[\s\S]', i):
            out.append(r'[\s\S]')
            i += 6
            continue
        if ch == '\\':
            nxt = source[i + 1]
            if nxt in 'sS':
                if in_class and nxt == 'S':
                    raise ValueError('\\S inside a character class is not supported')
                out.append(_WS_CLASS if in_class else ('[' if nxt == 's' else '[^') + _WS_CLASS + ']')
                i += 2
            elif nxt == 'u':
                out.append(_case_class(chr(int(source[i + 2:i + 6], 16)), source[i:i + 6], ignore, in_class))
                i += 6
            else:
                out.append(source[i:i + 2])
                i += 2
            continue
        if in_class:
            if ch == ']':
                in_class = False
                out.append(ch)
            else:
                out.append(_case_class(ch, ch, ignore, True))
        elif ch == '[':
            in_class = True
            out.append(ch)
        elif ch == '.':
            out.append('[^' + _LT_CLASS + ']')
        elif ch == '$':
            out.append('(?=[' + _LT_CLASS + r']|\Z)' if multi else r'\Z')
        elif ch == '^' and multi:
            out.append('(?:(?<=[' + _LT_CLASS + r'])|\A)')
        else:
            out.append(_case_class(ch, ch, ignore, False))
        i += 1
    return re.compile(''.join(out), re.ASCII | (re.IGNORECASE if ignore else 0))


def count_matches(rx, s):
    """(s.match(/.../g) || []).length."""
    return sum(1 for _ in rx.finditer(s))
