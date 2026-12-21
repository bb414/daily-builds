"""JavaScript behaviour the model depends on, written out for Python.

The browser app's model is JavaScript, and a few everyday operations behave
differently there: Math.round, Math.hypot, turning a number into text, what
counts as true, what \\s, $ and . match in a regular expression, and strings
being sequences of UTF-16 code units rather than characters. These helpers
give the Python port the same answers, so both read a statement identically.

Strings inside the model are kept as UTF-16 code units, as JavaScript keeps
them (a character beyond U+FFFF is two surrogate units). units() turns
ordinary Python text into that form and text() turns it back.
"""

import math
import re
from decimal import Decimal

INF = float('inf')
NAN = float('nan')

# What JavaScript's \s and String.prototype.trim treat as white space.
JS_SPACE = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_SPACE_BODY = '\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff'
_NOT_LINE_END = '[^\\n\\r\\u2028\\u2029]'

_SURROGATE = re.compile('[\ud800-\udfff]')
_ASTRAL = re.compile('[\U00010000-\U0010ffff]')

_RE_CACHE = {}


def _js_canon(ch):
    """How a JavaScript regular expression with the i flag (and no u flag)
    compares a letter: by its upper case, unless that is a single different
    letter below 128 for a letter above it."""
    u = ch.upper()
    if len(u) != 1:
        return ch
    if ord(ch) >= 128 and ord(u) < 128:
        return ch
    return u


def _case_partners(ch):
    """The letters a non-ASCII letter matches with the i flag, itself first."""
    want = _js_canon(ch)
    out = [ch]
    for x in (ch.upper(), ch.lower(), ch.upper().lower(), ch.lower().upper(), want, want.lower()):
        if len(x) == 1 and x not in out and _js_canon(x) == want:
            out.append(x)
    return out


def jsre(pattern, flags=''):
    """Compiles a JavaScript regular expression (without the u flag) so that
    Python's re module matches the same text: \\s means JavaScript's white
    space, $ means only the very end, . stops at any line end, \\d, \\w and \\b
    are ASCII only, and with the i flag an accented letter matches its other
    case as JavaScript decides it."""
    key = (pattern, flags)
    hit = _RE_CACHE.get(key)
    if hit is not None:
        return hit
    fold = 'i' in flags
    out = []
    i = 0
    in_class = False
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if fold and ord(ch) >= 128:
            partners = _case_partners(ch)
            if len(partners) > 1:
                out.append(''.join(partners) if in_class else '[' + ''.join(partners) + ']')
                i += 1
                continue
        if ch == '\\' and i + 1 < n:
            nx = pattern[i + 1]
            if nx == 's':
                out.append(_SPACE_BODY if in_class else '[' + _SPACE_BODY + ']')
            elif nx == 'S' and not in_class:
                out.append('[^' + _SPACE_BODY + ']')
            else:
                out.append(ch + nx)
            i += 2
            continue
        if in_class:
            if ch == ']':
                in_class = False
            out.append(ch)
        elif ch == '[':
            in_class = True
            out.append(ch)
            if i + 1 < n and pattern[i + 1] == '^':
                out.append('^')
                i += 1
        elif ch == '$':
            out.append('\\Z')
        elif ch == '.':
            out.append(_NOT_LINE_END)
        else:
            out.append(ch)
        i += 1
    f = re.ASCII | (re.IGNORECASE if 'i' in flags else 0)
    compiled = re.compile(''.join(out), f)
    _RE_CACHE[key] = compiled
    return compiled


def test(regex, s):
    """regex.test(s) for a regular expression without the g flag."""
    return regex.search(s) is not None


def trim(s):
    """String.prototype.trim."""
    return s.strip(JS_SPACE)


def squash(s):
    """s.replace(/\\s+/g, ' ')."""
    return _SPACES.sub(' ', s)


_SPACES = jsre(r'\s+')


# ---- strings as UTF-16 code units ------------------------------------------

def units(s):
    """Ordinary text to UTF-16 code units (astral characters become pairs)."""
    if s is None:
        return None
    if not _ASTRAL.search(s):
        return s
    return _ASTRAL.sub(lambda m: _pair(ord(m.group(0))), s)


def _pair(cp):
    cp -= 0x10000
    return chr(0xd800 + (cp >> 10)) + chr(0xdc00 + (cp & 0x3ff))


def text(s):
    """UTF-16 code units back to ordinary text. Surrogate pairs are joined;
    a lone surrogate stays as it is."""
    if s is None:
        return None
    if not _SURROGATE.search(s):
        return s
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def clean_text(s):
    """text(), with any lone surrogate replaced by U+FFFD as a browser does
    when it saves text to a file."""
    return _SURROGATE.sub('\ufffd', text(s))


def from_code_point(cp):
    """String.fromCodePoint for one code point (raises above U+10FFFF, as
    JavaScript does)."""
    if cp != cp or cp < 0 or cp > 0x10ffff or int(cp) != cp:
        raise ValueError('Invalid code point')
    cp = int(cp)
    return _pair(cp) if cp > 0xffff else chr(cp)


def from_char_code(c):
    """String.fromCharCode for one number (taken modulo 2**16)."""
    if c != c or c in (INF, -INF):
        return '\x00'
    return chr(int(c) & 0xffff)


def code_point_at(s, i=0):
    """String.prototype.codePointAt."""
    if i >= len(s):
        return None
    c = ord(s[i])
    if 0xd800 <= c <= 0xdbff and i + 1 < len(s):
        d = ord(s[i + 1])
        if 0xdc00 <= d <= 0xdfff:
            return 0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00)
    return c


def lower(s):
    """String.prototype.toLowerCase on code units."""
    if not _SURROGATE.search(s):
        return s.lower()
    return units(text(s).lower())


def upper(s):
    """String.prototype.toUpperCase on code units."""
    if not _SURROGATE.search(s):
        return s.upper()
    return units(text(s).upper())


# ---- values -----------------------------------------------------------------

def is_num(v):
    """typeof v === 'number'."""
    t = type(v)
    return t is int or t is float


def is_int(v):
    """Number.isInteger(v)."""
    t = type(v)
    if t is int:
        return True
    return t is float and math.isfinite(v) and v.is_integer()


def finite(v):
    return type(v) is int or (type(v) is float and math.isfinite(v))


def num(v, dflt):
    """The model's num(): a finite number, or the default."""
    return v if finite(v) else dflt


def truthy(v):
    """What JavaScript counts as true."""
    if v is None or v is False:
        return False
    if v is True:
        return True
    t = type(v)
    if t is int:
        return v != 0
    if t is float:
        return v != 0 and v == v
    if t is str:
        return v != ''
    return True


def at(a, i):
    """a[i] for a JavaScript array: undefined (None) outside it."""
    if 0 <= i < len(a):
        return a[i]
    return None


def js_round(x):
    """Math.round, as V8 does it: ties go towards +Infinity."""
    if type(x) is int:
        return x
    if not math.isfinite(x):
        return x
    c = math.ceil(x)
    if c - 0.5 <= x:
        return c
    return c - 1


def hypot(a, b):
    """Math.hypot(a, b), as V8 does it (scaled, with Kahan summation), so the
    font sizes worked out from a text matrix match to the last bit."""
    if a != a or b != b:
        if math.isinf(a) or math.isinf(b):
            return INF
        return NAN
    xs = (abs(a), abs(b))
    mx = max(xs)
    if mx == INF:
        return INF
    if mx == 0:
        return 0.0
    s = 0.0
    comp = 0.0
    for v in xs:
        n = v / mx
        summand = n * n - comp
        prelim = s + summand
        comp = (prelim - s) - summand
        s = prelim
    return math.sqrt(s) * mx


def js_min(*vals):
    """Math.min: NaN if any value is NaN."""
    out = INF
    for v in vals:
        if v != v:
            return NAN
        if v < out:
            out = v
    return out


def js_max(*vals):
    """Math.max: NaN if any value is NaN."""
    out = -INF
    for v in vals:
        if v != v:
            return NAN
        if v > out:
            out = v
    return out


def js_div(a, b):
    """a / b with JavaScript's answers for division by zero."""
    if b == 0:
        if a != a or a == 0:
            return NAN
        neg = (a < 0) != (math.copysign(1.0, b) < 0)
        return -INF if neg else INF
    return a / b


def to_int32(x):
    """ToInt32, as the | and & operators apply it."""
    if type(x) is not int:
        if not math.isfinite(x):
            return 0
        x = int(x)
    x &= 0xffffffff
    return x - 0x100000000 if x >= 0x80000000 else x


def trunc_index(x):
    """ToIntegerOrInfinity for a typed-array index or length."""
    if type(x) is int:
        return x
    if x != x:
        return 0
    if math.isinf(x):
        return 1 << 62 if x > 0 else -(1 << 62)
    return int(x)


def parse_int(s):
    """parseInt(s, 10) for a run of digits, keeping JavaScript's precision."""
    v = int(s)
    return v if v <= 9007199254740992 else float(v)


def lt(a, b):
    """a < b where either may be null (null against a string is never less)."""
    if a is None or b is None:
        return False
    return a < b


def num_str(x):
    """Number.prototype.toString: how JavaScript writes a number as text."""
    if x is True:
        return 'true'
    if x is False:
        return 'false'
    if type(x) is int:
        if abs(x) < 10 ** 21:
            return str(x)
        x = float(x)
    if x != x:
        return 'NaN'
    if x == INF:
        return 'Infinity'
    if x == -INF:
        return '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 1e21:
        return str(int(x))
    sign = '-' if x < 0 else ''
    tup = Decimal(repr(abs(x))).as_tuple()
    digits = ''.join(str(d) for d in tup.digits).lstrip('0')
    exp = tup.exponent
    stripped = digits.rstrip('0')
    exp += len(digits) - len(stripped)
    digits = stripped
    k = len(digits)
    n = exp + k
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


def to_fixed(x, f):
    """Number.prototype.toFixed: ties round away from zero on the exact value."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return num_str(x)
    if x == 0:
        x = 0.0
    d = Decimal(x).quantize(Decimal(1).scaleb(-f), rounding='ROUND_HALF_UP')
    return format(d, 'f')


def js_str(v):
    """String(v) for the values the model turns into text."""
    if v is None:
        return 'null'
    if v is True or v is False or is_num(v):
        return num_str(v)
    return v
