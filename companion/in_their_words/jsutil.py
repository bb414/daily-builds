"""Helpers that reproduce JavaScript behaviour exactly.

The browser app's model is written in JavaScript. To give byte-for-byte the
same answers, the companion needs JavaScript's rounding (half up, not
banker's rounding), its number formatting, its idea of whitespace, its
regular expression dialect, its string lengths in UTF-16 code units and the
order in which it lists object keys. Each of those lives here.
"""

import math
import re
from decimal import Decimal, ROUND_HALF_UP

# JavaScript's \s: WhiteSpace and LineTerminator characters (ECMA-262).
WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
S = '[' + WS + ']'
NS = '[^' + WS + ']'
DOT = '[^\n\r\u2028\u2029]'  # JavaScript's "." without the s flag


def _translate(src):
    """Turn a JavaScript regular expression source into a Python one.

    \\s and \\S become JavaScript's whitespace classes, "." stops at every
    JavaScript line terminator and "$" means the very end of the input (in
    Python "$" would also match before a final newline).
    """
    out, i, in_cls = [], 0, False
    while i < len(src):
        c = src[i]
        if c == '\\':
            nxt = src[i + 1]
            if nxt == 's':
                out.append(WS if in_cls else S)
            elif nxt == 'S':
                if in_cls:
                    raise ValueError('\\S inside a character class is not supported')
                out.append(NS)
            else:
                out.append(c + nxt)
            i += 2
            continue
        if in_cls:
            if c == ']':
                in_cls = False
            out.append(c)
        elif c == '[':
            in_cls = True
            out.append(c)
        elif c == '$':
            out.append(r'\Z')
        elif c == '.':
            out.append(DOT)
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def jsre(src, flags=''):
    """Compile a JavaScript regular expression (without the u flag).

    \\d, \\w and \\b are ASCII-only in JavaScript, so the pattern is compiled
    with re.ASCII; the i flag then folds ASCII letters only, as JavaScript
    does for patterns written with ASCII letters.
    """
    f = re.ASCII
    if 'i' in flags:
        f |= re.IGNORECASE
    return re.compile(_translate(src), f)


_CANON = None


def _canonical_classes():
    """For each character of the Basic Multilingual Plane, the characters a
    JavaScript regular expression with the i flag (and no u flag) counts as
    the same: those with the same upper case, where a character whose upper
    case is longer than one, or leaves for ASCII from outside it, stays as
    it is (ECMA-262, Canonicalize)."""
    global _CANON
    if _CANON is None:
        canon, classes = {}, {}
        for i in range(0x10000):
            if 0xD800 <= i <= 0xDFFF:
                continue
            ch = chr(i)
            up = ch.upper()
            c = up if len(up) == 1 and not (i >= 128 and ord(up) < 128) else ch
            canon[ch] = c
            classes.setdefault(c, []).append(ch)
        _CANON = (canon, classes)
    return _CANON


def js_ci_pattern(s):
    """A Python pattern matching s as a JavaScript /i (non-Unicode) pattern would."""
    canon, classes = _canonical_classes()
    out = []
    for ch in s:
        group = classes.get(canon.get(ch)) if ch in canon else None
        if not group or len(group) == 1:
            out.append(re.escape(ch))
        else:
            out.append('[' + ''.join(re.escape(x) for x in group) + ']')
    return ''.join(out)


def trim(s):
    """String.prototype.trim()."""
    return s.strip(WS_CHARS)


def ltrim(s):
    return s.lstrip(WS_CHARS)


def math_round(v):
    """Math.round: the nearest integer, halves rounded up (towards +infinity)."""
    if v != v or v in (math.inf, -math.inf):
        return v
    r = math.floor(v)
    if v - r >= 0.5:
        r += 1
    return r


def js_round(x, dp=0):
    """The model's round(x, dp): Math.round(x * 10^dp) / 10^dp."""
    f = math.pow(10, dp or 0)
    return math_round(x * f) / f


def num_str(v):
    """Number.prototype.toString() for finite and special values."""
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, int):
        return str(v)
    if v != v:
        return 'NaN'
    if v == math.inf:
        return 'Infinity'
    if v == -math.inf:
        return '-Infinity'
    if v == 0:
        return '0'
    if v.is_integer() and abs(v) < 2 ** 53:
        return str(int(v))
    sign = '-' if v < 0 else ''
    d = Decimal(repr(abs(v))).normalize()
    tup = d.as_tuple()
    digits = ''.join(str(x) for x in tup.digits)
    k = len(digits)
    n = k + tup.exponent  # position of the decimal point
    if k <= n <= 21:
        s = digits + '0' * (n - k)
    elif 0 < n <= 21:
        s = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        s = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        s = digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))
    return sign + s


def js_string(v):
    """String(v) for the values the model converts: None becomes ''."""
    if v is None:
        return ''
    if isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        return num_str(v)
    return str(v)


def to_fixed(x, digits):
    """Number.prototype.toFixed: exact binary value, halves rounded away from zero."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return num_str(x)
    if x == 0:
        x = 0.0
    q = Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return format(q, 'f')


def locale_int(n):
    """Number.prototype.toLocaleString('en-GB') for a whole number."""
    return '{:,}'.format(int(n))


def u16(s):
    """Sort key giving JavaScript's string order (UTF-16 code units)."""
    return s.encode('utf-16-be', 'surrogatepass')


def str_lt(a, b):
    """a < b for JavaScript strings."""
    if a.isascii() and b.isascii():
        return a < b
    return u16(a) < u16(b)


_RE_ASTRAL = re.compile('[\U00010000-\U0010FFFF]')


def astral_positions(s):
    """Where the characters outside the Basic Multilingual Plane are (each
    two UTF-16 code units in JavaScript)."""
    if s.isascii():
        return []
    return [m.start() for m in _RE_ASTRAL.finditer(s)]


def jlen(s):
    """String length in UTF-16 code units."""
    if s.isascii():
        return len(s)
    return len(s) + len(_RE_ASTRAL.findall(s))


def js_slice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    if s.isascii() or not _RE_ASTRAL.search(s):
        return s[start:end]
    b = s.encode('utf-16-le', 'surrogatepass')
    n = len(b) // 2

    def norm(i):
        if i is None:
            return n
        return max(n + i, 0) if i < 0 else min(i, n)
    a, z = norm(start), norm(end)
    if z <= a:
        return ''
    return b[2 * a:2 * z].decode('utf-16-le', 'surrogatepass')


def is_index_key(k):
    """True for keys JavaScript treats as array indexes (listed first, ascending)."""
    return k == '0' or (re.fullmatch('[1-9][0-9]*', k) is not None and int(k) < 4294967295)


def js_keys(d):
    """Object.keys order: integer-like keys ascending, then insertion order."""
    keys = list(d.keys())
    ints = sorted((k for k in keys if is_index_key(k)), key=int)
    if not ints:
        return keys
    return ints + [k for k in keys if not is_index_key(k)]


def to_num(v):
    """The unary plus operator on the strings the model converts."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    s = trim(js_string(v))
    if s == '':
        return 0
    if re.fullmatch('[0-9]+', s):
        return int(s)
    try:
        return float(s)
    except ValueError:
        return math.nan


def chain(*vals):
    """JavaScript's a || b || c over comparator differences (0 and NaN are falsy)."""
    v = 0
    for v in vals:
        if v is not None and v == v and v != 0:
            return v
    return v


def sign(v):
    """Turn a comparator result into -1, 0 or 1 (NaN and None count as 0)."""
    if v is None or v != v:
        return 0
    return -1 if v < 0 else (1 if v > 0 else 0)


def sub(a, b):
    """a - b where a missing value (undefined in JavaScript) gives NaN (None)."""
    if a is None or b is None:
        return None
    return a - b


def fsum(values):
    """Left-to-right floating sum, as Array.reduce does (Python's sum() compensates)."""
    total = 0
    for v in values:
        total += v
    return total


def js_max(values):
    m = None
    for v in values:
        if m is None or v > m:
            m = v
    return m


def js_min(values):
    m = None
    for v in values:
        if m is None or v < m:
            m = v
    return m


def plain(obj):
    """Prepare a value for JSON as JavaScript's JSON.stringify would write it.

    Whole floats are written as integers and NaN or infinity as null.
    """
    if isinstance(obj, float):
        if obj != obj or obj in (math.inf, -math.inf):
            return None
        if obj.is_integer() and abs(obj) < 2 ** 53:
            return int(obj)
        return obj
    if isinstance(obj, dict):
        return {k: plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [plain(v) for v in obj]
    return obj
