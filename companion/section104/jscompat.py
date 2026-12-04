"""Small helpers that make Python behave like the JavaScript the model was
written in, so the port in model.py can give identical results.

Each helper names the JavaScript behaviour it copies:

  O              a dict whose keys can be read as attributes; a missing key reads
                 as None, the way a missing property reads as undefined
  js_str         String(x) and Number.prototype.toString for numbers
  to_fixed       Number.prototype.toFixed, worked on the exact binary value
  js_round       Math.round (halves go towards +infinity)
  js_floor/ceil  Math.floor and Math.ceil, keeping NaN and Infinity
  js_number      Number(x) and unary plus
  js_parse_float parseFloat (reads the longest number at the start)
  js_parse_int   parseInt(s, 10); to_int32, to_uint16 and from_char_codes
  truthy / jor   JavaScript truthiness and the || operator
  jmin / jmax    Math.min and Math.max (NaN wins)
  js_div         a / b without ZeroDivisionError
  at             arr[i], undefined (None) outside the array, even for i < 0
  jkeys          Object.keys order: array-index keys first, in numeric order
  u16len etc.    string length, slices and comparison in UTF-16 code units
  WS, DOT        the JavaScript meaning of \\s and . for use inside regexes
  json_stringify JSON.stringify(value, null, indent)
  json_parse     JSON.parse, returning O objects and float numbers
"""

import json
import math
import re
from decimal import Decimal, Context, ROUND_HALF_UP

NAN = float('nan')
INF = float('inf')


class O(dict):
    """A plain JavaScript object: o.key and o['key'] both work, and a key that is
    not there reads as None (JavaScript's undefined)."""
    __slots__ = ()

    # dict.get is much faster than a Python method here, and the model reads
    # attributes millions of times on a large file. Python only calls this for
    # names that are not real attributes, so dict's own methods still work.
    __getattr__ = dict.get

    def __setattr__(self, k, v):
        self[k] = v

    def __delattr__(self, k):
        self.pop(k, None)


def to_o(x):
    """Deep copy of parsed JSON (dicts and lists) into O objects."""
    if isinstance(x, dict):
        return O((k, to_o(v)) for k, v in x.items())
    if isinstance(x, list):
        return [to_o(v) for v in x]
    return x


# ---- Numbers -----------------------------------------------------------------

def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def js_str(v):
    """String(v), with numbers written the way JavaScript writes them."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, str):
        return v
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _num_to_string(v)
    if isinstance(v, list):
        return ','.join('' if x is None else js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def _num_to_string(x):
    if x != x:
        return 'NaN'
    if x == INF:
        return 'Infinity'
    if x == -INF:
        return '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 9007199254740992.0:
        return str(int(x))
    sign = '-' if x < 0 else ''
    # repr gives the shortest digits that read back as the same double, as JavaScript does.
    t = Decimal(repr(abs(x))).as_tuple()
    digits = ''.join(str(d) for d in t.digits)
    exp = t.exponent
    stripped = digits.rstrip('0')
    exp += len(digits) - len(stripped)
    digits = stripped.lstrip('0') or '0'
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
        es = ('+' if e >= 0 else '-') + str(abs(e))
        s = digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + es
    return sign + s


_CTX = Context(prec=80)


def to_fixed(x, digits):
    """Number.prototype.toFixed: the exact value of the double, halves rounded
    away from zero, no exponent below 1e21."""
    x = float(x)
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return _num_to_string(x)
    if x == 0:
        x = 0.0  # (-0).toFixed(2) is '0.00'
    # '%f' rounds the exact value correctly, so it agrees with toFixed except on an
    # exact half, where it rounds to even. Look 30 digits further: only a 5 followed
    # by zeros can be a half, and then Decimal settles it.
    wide = '%.*f' % (digits + 30, x)
    tail = wide[len(wide) - 30:]
    if tail[0] != '5' or tail.rstrip('0') != '5':
        return '%.*f' % (digits, x)
    q = Decimal(1).scaleb(-digits)
    d = Decimal(x).quantize(q, rounding=ROUND_HALF_UP, context=_CTX)
    return format(d, 'f')


def js_round(x):
    """Math.round: the nearest integer, halves towards +infinity."""
    x = float(x)
    if x != x or x in (INF, -INF):
        return x
    f = math.floor(x)
    r = float(f + 1) if x - f >= 0.5 else float(f)
    if r == 0 and (x < 0 or (x == 0 and math.copysign(1, x) < 0)):
        return -0.0
    return r


def js_floor(x):
    x = float(x)
    if x != x or x in (INF, -INF):
        return x
    return float(math.floor(x))


def js_ceil(x):
    x = float(x)
    if x != x or x in (INF, -INF):
        return x
    r = float(math.ceil(x))
    return -0.0 if r == 0 and x < 0 else r


WS_CHARS = '\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a' \
           '\u2028\u2029\u202f\u205f\u3000\ufeff'
# Inside a regex character class: JavaScript's \s, and . (anything but a line end).
WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
S = '[' + WS + ']'
NS = '[^' + WS + ']'
DOT = '[^\n\r\u2028\u2029]'

_DEC_LITERAL = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)', re.A)
_NUM_FULL = re.compile(r'\A(?:[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)|0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+)\Z', re.A)


def _decimal_text_to_float(t):
    if t.endswith('Infinity'):
        return -INF if t.startswith('-') else INF
    return float(t)


def js_number(v):
    """Number(v), the same as unary plus."""
    if v is None:
        return 0.0  # Number(null); a missing value (undefined) is handled by num_field
    if v is True:
        return 1.0
    if v is False:
        return 0.0
    if is_num(v):
        return float(v)
    if isinstance(v, str):
        if v.isdigit() and v.isascii():
            return float(int(v))
        t = v.strip(WS_CHARS)
        if t == '':
            return 0.0
        if not _NUM_FULL.match(t):
            return NAN
        if t[:2] in ('0x', '0X'):
            return float(int(t[2:], 16))
        if t[:2] in ('0o', '0O'):
            return float(int(t[2:], 8))
        if t[:2] in ('0b', '0B'):
            return float(int(t[2:], 2))
        return _decimal_text_to_float(t)
    if isinstance(v, list):
        if not v:
            return 0.0
        if len(v) == 1:
            return js_number(js_str(v[0]) if v[0] is not None else '')
        return NAN
    return NAN


def num_field(o, k):
    """+o[k], telling a missing key (undefined, NaN) from null (0)."""
    if o is None or not isinstance(o, dict) or k not in o:
        return NAN
    return js_number(o[k])


def js_parse_float(s):
    """parseFloat: the longest decimal number at the start of the text."""
    t = js_str(s).lstrip(WS_CHARS)
    m = _DEC_LITERAL.match(t)
    if not m:
        return NAN
    return _decimal_text_to_float(m.group(0))


_INT_PREFIX = re.compile(r'[+-]?\d+', re.A)


def js_parse_int(s):
    """parseInt(s, 10): the whole number at the start of the text, as a double."""
    m = _INT_PREFIX.match(js_str(s).lstrip(WS_CHARS))
    if not m:
        return NAN
    try:
        return float(int(m.group(0)))
    except OverflowError:
        return -INF if m.group(0).startswith('-') else INF


def to_int32(x):
    """ToInt32, as the bit operators use it."""
    x = float(x)
    if x != x or x in (INF, -INF):
        return 0
    n = int(x) % 4294967296
    return n - 4294967296 if n >= 2147483648 else n


def to_uint16(x):
    x = float(x)
    if x != x or x in (INF, -INF):
        return 0
    return int(x) % 65536


def from_char_codes(*codes):
    """String.fromCharCode(...): UTF-16 code units, with a valid pair read as one character."""
    return ''.join(chr(to_uint16(c)) for c in codes).encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def truthy(v):
    """JavaScript truthiness: 0, NaN, '', null and undefined are false; every
    object and array is true, even an empty one."""
    if v is None or v is False:
        return False
    if v is True:
        return True
    if is_num(v):
        return not (v == 0 or v != v)
    if isinstance(v, str):
        return v != ''
    return True


def jor(*vals):
    """a || b || c."""
    for v in vals[:-1]:
        if truthy(v):
            return v
    return vals[-1]


def jmin(*xs):
    xs = [float(x) for x in xs]
    if any(x != x for x in xs):
        return NAN
    return min(xs)


def jmax(*xs):
    xs = [float(x) for x in xs]
    if any(x != x for x in xs):
        return NAN
    return max(xs)


def js_div(a, b):
    """a / b with JavaScript's answers for division by zero."""
    a = float(a)
    b = float(b)
    if b == 0:
        if a != a or a == 0:
            return NAN
        neg = (a < 0) != (math.copysign(1, b) < 0)
        return -INF if neg else INF
    return a / b


def js_mod(a, b):
    """a % b: the sign follows the dividend."""
    a = float(a)
    b = float(b)
    if b == 0 or a != a or b != b or a in (INF, -INF):
        return NAN
    return math.fmod(a, b)


def is_nan(v):
    """The global isNaN(v)."""
    n = js_number(v) if not is_num(v) else float(v)
    return n != n


# ---- Arrays and objects ------------------------------------------------------

def at(lst, i):
    """lst[i] as JavaScript reads it: undefined (None) outside the array."""
    if i is None or i < 0 or lst is None or i >= len(lst):
        return None
    return lst[int(i)]


def index_of(lst, x):
    try:
        return lst.index(x)
    except ValueError:
        return -1


def _is_array_index(k):
    if not isinstance(k, str) or not k or not k.isascii() or not k.isdigit():
        return False
    if len(k) > 1 and k[0] == '0':
        return False
    return int(k) < 4294967295


def jkeys(o):
    """Object.keys(o): array-index keys first in numeric order, then the rest in
    the order they were added."""
    if o is None:
        return []
    ks = list(o.keys())
    idx = [k for k in ks if _is_array_index(k)]
    if not idx:
        return ks
    idx.sort(key=int)
    return idx + [k for k in ks if not _is_array_index(k)]


# ---- Strings measured in UTF-16 code units -----------------------------------

_ASTRAL = re.compile('[\U00010000-\U0010FFFF]')


def _has_astral(s):
    return not s.isascii() and _ASTRAL.search(s) is not None


def u16len(s):
    """s.length."""
    if not _has_astral(s):
        return len(s)
    return len(s) + len(_ASTRAL.findall(s))


def u16slice(s, a, b=None):
    """s.slice(a, b) for a >= 0 and b >= 0 or None."""
    if not _has_astral(s):
        return s[a:b]
    raw = s.encode('utf-16-le', 'surrogatepass')
    n = len(raw) // 2
    b = n if b is None else min(b, n)
    return raw[2 * a:2 * b].decode('utf-16-le', 'surrogatepass')


def u16key(s):
    """A sort key that orders strings the way JavaScript's < does."""
    return s.encode('utf-16-be', 'surrogatepass')


def jlt(a, b):
    """a < b for two strings, compared in UTF-16 code units."""
    if not _has_astral(a) and not _has_astral(b):
        return a < b
    return u16key(a) < u16key(b)


# ---- JSON ----------------------------------------------------------------------

_JSON_ESC = re.compile('[\x00-\x1f"\\\\\ud800-\udfff]')
_JSON_SHORT = {'\b': '\\b', '\t': '\\t', '\n': '\\n', '\f': '\\f', '\r': '\\r', '"': '\\"', '\\': '\\\\'}


def _quote(s):
    return '"' + _JSON_ESC.sub(lambda m: _JSON_SHORT.get(m.group(0)) or '\\u%04x' % ord(m.group(0)), s) + '"'


class _Undefined(object):
    def __repr__(self):
        return 'undefined'


UNDEFINED = _Undefined()


def json_stringify(v, indent=None):
    """JSON.stringify(v, null, indent). A value of UNDEFINED is left out of an
    object (and written as null in an array), as JavaScript does."""
    gap = ' ' * indent if isinstance(indent, int) and indent > 0 else (indent if isinstance(indent, str) else '')

    def ser(x, cur):
        if x is None:
            return 'null'
        if x is True:
            return 'true'
        if x is False:
            return 'false'
        if is_num(x):
            x = float(x)
            return _num_to_string(x) if x == x and x not in (INF, -INF) else 'null'
        if isinstance(x, str):
            return _quote(x)
        inner = cur + gap
        if isinstance(x, (list, tuple)):
            if not x:
                return '[]'
            items = ['null' if (y is UNDEFINED or callable(y)) else ser(y, inner) for y in x]
            if not gap:
                return '[' + ','.join(items) + ']'
            return '[\n' + inner + (',\n' + inner).join(items) + '\n' + cur + ']'
        if isinstance(x, dict):
            parts = []
            for k in jkeys(x):
                y = x[k]
                if y is UNDEFINED or callable(y):
                    continue
                parts.append(_quote(js_str(k)) + (': ' if gap else ':') + ser(y, inner))
            if not parts:
                return '{}'
            if not gap:
                return '{' + ','.join(parts) + '}'
            return '{\n' + inner + (',\n' + inner).join(parts) + '\n' + cur + '}'
        return 'null'

    return ser(v, '')


def _no_constants(name):
    raise ValueError('not valid JSON: ' + name)


def json_parse(text):
    """JSON.parse: objects become O, every number is a float, and NaN or
    Infinity are refused."""
    return json.loads(text, object_pairs_hook=O, parse_int=float, parse_constant=_no_constants)
