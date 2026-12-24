"""Small helpers that reproduce the JavaScript behaviour the model depends on.

The browser model is the specification, so the port has to agree with it on
the awkward corners: how numbers turn into text, how Math.round treats
halves, which characters count as white space, how regular expressions
treat word boundaries and the end of the text, the order JavaScript gives
an object's keys, and lengths counted in UTF-16 units. Everything in here
exists to keep those details identical.
"""

import decimal
import functools
import math
import re

# --- white space and line ends as JavaScript sees them -----------------------
# JS \s is WhiteSpace plus LineTerminator. It is not the same set as Python's
# str.isspace(): JS includes U+FEFF but not U+001C-U+001F or U+0085.
_WS_BODY = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_LT_BODY = '\n\r\u2028\u2029'


class _Undefined(object):
    """JavaScript's undefined, for the few places where it differs from null."""
    __slots__ = ()

    def __repr__(self):
        return 'UNDEF'

    def __bool__(self):
        return False


UNDEF = _Undefined()


class JSError(Exception):
    """An error raised where the JavaScript model throws, with the same message."""

    def __init__(self, message):
        Exception.__init__(self, message)
        self.message = message


def null_prop(prop):
    """The TypeError V8 raises when reading a property of null."""
    return JSError("Cannot read properties of null (reading '%s')" % prop)


def err_message(err):
    """The message JavaScript code would see as err.message."""
    if isinstance(err, JSError):
        return err.message
    return str(err) or err.__class__.__name__


def trim(s):
    return s.strip(WS_CHARS)


# --- regular expressions -------------------------------------------------------
def _translate(src, flags):
    """Turn the source of a JavaScript regular expression into Python syntax.

    Differences handled: \\s and \\S use the JavaScript set; \\d is ASCII only;
    '.' stops at every JS line terminator; '$' means the very end (Python's
    also matches before a final newline); [^] and [\\s\\S] match anything; a
    named group (?<x>) becomes (?P<x>). Word boundaries and \\w are ASCII,
    as in JavaScript, because every pattern is compiled with re.ASCII.
    """
    multiline = 'm' in flags
    dotall = 's' in flags
    out = []
    i, n = 0, len(src)
    in_cls = False
    while i < n:
        c = src[i]
        if c == '\\':
            if i + 1 >= n:
                raise ValueError('Trailing backslash in %r' % src)
            d = src[i + 1]
            if d == 's':
                out.append(_WS_BODY if in_cls else '[' + _WS_BODY + ']')
            elif d == 'S':
                if in_cls:
                    raise ValueError('\\S inside a class is not supported: %r' % src)
                out.append('[^' + _WS_BODY + ']')
            elif d == 'd':
                out.append('0-9' if in_cls else '[0-9]')
            elif d == 'D':
                if in_cls:
                    raise ValueError('\\D inside a class is not supported: %r' % src)
                out.append('[^0-9]')
            elif d == 'u':
                out.append('\\u' + src[i + 2:i + 6])
                i += 6
                continue
            elif d == 'x':
                out.append(src[i:i + 4])
                i += 4
                continue
            elif d == 'b' and in_cls:
                out.append('\\x08')
            elif d == '/':
                out.append('/')
            else:
                out.append('\\' + d)
            i += 2
            continue
        if in_cls:
            if c == ']':
                in_cls = False
                out.append(']')
            elif c in '[&~|':
                out.append('\\' + c)
            else:
                out.append(c)
            i += 1
            continue
        if c == '[':
            if src.startswith('[^]', i):
                out.append('(?s:.)')
                i += 3
                continue
            if src.startswith('[\\s\\S]', i) or src.startswith('[\\S\\s]', i):
                out.append('(?s:.)')
                i += 6
                continue
            in_cls = True
            out.append('[')
            i += 1
            if i < n and src[i] == '^':
                out.append('^')
                i += 1
            if i < n and src[i] == ']':
                raise ValueError('Empty class in %r' % src)
            continue
        if c == '.':
            out.append('(?s:.)' if dotall else '[^' + _LT_BODY + ']')
        elif c == '$':
            out.append('(?=[' + _LT_BODY + ']|\\Z)' if multiline else '\\Z')
        elif c == '^':
            out.append('(?:(?<=[' + _LT_BODY + '])|\\A)' if multiline else '^')
        elif c == '(' and src.startswith('(?<', i) and i + 3 < n and src[i + 3] not in '=!':
            out.append('(?P<')
            i += 3
            continue
        else:
            out.append(c)
        i += 1
    return ''.join(out)


@functools.lru_cache(maxsize=None)
def rx(src, flags=''):
    """Compile a JavaScript regular expression (source text and flags)."""
    f = re.ASCII
    if 'i' in flags:
        f |= re.IGNORECASE
    return re.compile(_translate(src, flags), f)


def test(src, s, flags=''):
    return rx(src, flags).search(s) is not None


def exec_(src, s, flags=''):
    return rx(src, flags).search(s)


def _template(repl):
    """A JS replacement string ($1, $&, $$) as a function of the match."""
    if '$' not in repl:
        return lambda m: repl
    parts = []
    i = 0
    while i < len(repl):
        c = repl[i]
        if c == '$' and i + 1 < len(repl):
            d = repl[i + 1]
            if d == '$':
                parts.append(('lit', '$'))
                i += 2
                continue
            if d == '&':
                parts.append(('grp', 0))
                i += 2
                continue
            if d.isdigit():
                j = i + 2
                if j < len(repl) and repl[j].isdigit():
                    j += 1
                parts.append(('grp', int(repl[i + 1:j])))
                i = j
                continue
        parts.append(('lit', c))
        i += 1

    def fn(m):
        out = []
        for kind, v in parts:
            if kind == 'lit':
                out.append(v)
            else:
                g = m.group(v) if v <= (m.re.groups or 0) else None
                out.append(g or '')
        return ''.join(out)
    return fn


def replace(src, s, repl, flags=''):
    """s.replace(/src/flags, repl): every match with 'g', else the first."""
    count = 0 if 'g' in flags else 1
    fn = repl if callable(repl) else _template(repl)
    return rx(src, flags).sub(fn, s, count=count)


def split(src, s, flags=''):
    return rx(src, flags).split(s)


def replace_first(s, old, new):
    """s.replace('old', 'new') with a plain string pattern: the first occurrence only."""
    return s.replace(old, new, 1)


# --- numbers ---------------------------------------------------------------------
_NUM_RE = re.compile(r'[+-]?(?:[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)\Z')
NAN = float('nan')
INF = float('inf')


def _tidy(x):
    """An integral double as a Python int, so arithmetic and text stay exact."""
    if isinstance(x, float) and x == x and abs(x) < 9007199254740992 and x.is_integer():
        return int(x)
    return x


def js_number(v):
    """Number(v), the unary plus."""
    if v is None:
        return 0 if v is not UNDEF else NAN
    if v is UNDEF:
        return NAN
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, str):
        t = trim(v)
        if not t:
            return 0
        if _NUM_RE.match(t):
            return _tidy(float(t))
        if t in ('Infinity', '+Infinity'):
            return INF
        if t == '-Infinity':
            return -INF
        m = re.match(r'0([xXoObB])([0-9a-fA-F]+)\Z', t)
        if m:
            base = {'x': 16, 'o': 8, 'b': 2}[m.group(1).lower()]
            try:
                return int(m.group(2), base)
            except ValueError:
                return NAN
        return NAN
    return NAN


def attr_number(v):
    """+attrs.x where a missing attribute is undefined (so NaN)."""
    if v is None:
        return NAN
    return js_number(v)


def is_nan(x):
    return isinstance(x, float) and x != x


def jfloor(x):
    if isinstance(x, int):
        return x
    if x != x or x in (INF, -INF):
        return x
    return int(math.floor(x))


def jceil(x):
    if isinstance(x, int):
        return x
    if x != x or x in (INF, -INF):
        return x
    return int(math.ceil(x))


def js_round(x):
    """Math.round: halves go up (towards +infinity), unlike Python's round()."""
    if isinstance(x, int):
        return x
    if x != x or x in (INF, -INF):
        return x
    r = math.floor(x)
    if x - r >= 0.5:
        r += 1
    return int(r)


def jdiv(a, b):
    """a / b, kept as an int when the result is a whole number."""
    if b == 0:
        if a != a or a == 0:
            return NAN
        return INF if (a > 0) == (math.copysign(1, b) > 0) else -INF
    return _tidy(a / b)


def jmod(a, b):
    """a % b with JavaScript's sign rule (the sign of the dividend)."""
    if isinstance(a, int) and isinstance(b, int) and b != 0:
        r = abs(a) % abs(b)
        return -r if a < 0 else r
    if b == 0 or a != a or b != b or a in (INF, -INF):
        return NAN
    return _tidy(math.fmod(a, b))


def num_str(x):
    """Number.prototype.toString() for a double."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int):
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
    sign = '-' if x < 0 else ''
    d = decimal.Decimal(repr(abs(x)))
    _, digits, exp = d.as_tuple()
    digits = list(digits)
    while len(digits) > 1 and digits[-1] == 0:
        digits.pop()
        exp += 1
    s = ''.join(str(c) for c in digits)
    k = len(s)
    n = exp + k
    if k <= n <= 21:
        return sign + s + '0' * (n - k)
    if 0 < n <= 21:
        return sign + s[:n] + '.' + s[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * (-n) + s
    e = n - 1
    es = ('+' if e >= 0 else '-') + str(abs(e))
    if k == 1:
        return sign + s + 'e' + es
    return sign + s[0] + '.' + s[1:] + 'e' + es


def to_fixed(x, digits):
    """Number.prototype.toFixed: the exact binary value, ties to the larger."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return num_str(x)
    sign = ''
    if x < 0:
        sign = '-'
        x = -x
    q = decimal.Decimal(1).scaleb(-digits)
    v = decimal.Decimal(x).quantize(q, rounding=decimal.ROUND_HALF_UP)
    return sign + format(v, 'f')


def js_str(v):
    """String(v), and what '+' does when joining a value onto text."""
    if isinstance(v, str):
        return v
    if v is None:
        return 'null'
    if v is UNDEF:
        return 'undefined'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, (int, float)):
        return num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None or x is UNDEF else js_str(x) for x in v)
    return '[object Object]'


def join(items, sep=','):
    """Array.prototype.join: null and undefined become empty text."""
    return sep.join('' if x is None or x is UNDEF else js_str(x) for x in items)


def truthy(v):
    if v is None or v is UNDEF or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def first_truthy(*vals):
    """a || b || c: the first truthy value, or the last one."""
    for v in vals:
        if truthy(v):
            return v
    return vals[-1]


# --- strings measured as JavaScript measures them (UTF-16 code units) ------------
def _has_astral(s):
    return not s.isascii() and any(ord(c) > 0xffff for c in s)


def jslen(s):
    if s.isascii():
        return len(s)
    return len(s) + sum(1 for c in s if ord(c) > 0xffff)


def jsslice(s, a=0, b=None):
    """s.slice(a, b) counted in UTF-16 units."""
    if not _has_astral(s):
        return s[a:b] if b is not None else s[a:]
    u = s.encode('utf-16-le', 'surrogatepass')
    n = len(u) // 2
    a = max(n + a, 0) if a < 0 else min(a, n)
    if b is None:
        b = n
    else:
        b = max(n + b, 0) if b < 0 else min(b, n)
    if a >= b:
        return ''
    return u[2 * a:2 * b].decode('utf-16-le', 'surrogatepass')


def code_units(s):
    """The UTF-16 code units of s, as charCodeAt would give them."""
    if not _has_astral(s):
        return [ord(c) for c in s]
    u = s.encode('utf-16-le', 'surrogatepass')
    return [u[i] | (u[i + 1] << 8) for i in range(0, len(u), 2)]


def from_code_units(units):
    """String.fromCharCode(...units), with surrogate pairs joined as JS shows them."""
    if all(u < 0xd800 or u > 0xdfff for u in units):
        return ''.join(map(chr, units))
    b = bytearray()
    for u in units:
        b.append(u & 0xff)
        b.append((u >> 8) & 0xff)
    return bytes(b).decode('utf-16-le', 'surrogatepass')


def str_lt(a, b):
    """a < b for strings: JavaScript compares UTF-16 code units."""
    if not _has_astral(a) and not _has_astral(b):
        return a < b
    return a.encode('utf-16-be', 'surrogatepass') < b.encode('utf-16-be', 'surrogatepass')


def str_cmp_lt_gt(a, b):
    """(a < b ? -1 : a > b ? 1 : 0) for strings."""
    if str_lt(a, b):
        return -1
    if str_lt(b, a):
        return 1
    return 0


# --- arrays and objects ------------------------------------------------------------
def at(seq, i):
    """seq[i] where JavaScript would give undefined (here None) outside the array."""
    if isinstance(i, float):
        if i != i or not i.is_integer():
            return None
        i = int(i)
    if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(seq):
        return seq[i]
    return None


def _is_index(k):
    if isinstance(k, bool):
        return False
    if isinstance(k, int):
        return 0 <= k < 4294967295
    if isinstance(k, float):
        return k == k and k.is_integer() and 0 <= k < 4294967295
    if isinstance(k, str):
        return k.isascii() and k.isdigit() and (k == '0' or k[0] != '0') and int(k) < 4294967295
    return False


def js_keys(d):
    """Object.keys order: array-index keys ascending, then the rest as inserted."""
    idx = [k for k in d if _is_index(k)]
    if not idx:
        return list(d)
    idx.sort(key=lambda k: int(k))
    return idx + [k for k in d if not _is_index(k)]


def sort_cmp(lst, cmp):
    """Array.prototype.sort(cmp) in place: stable, and only 'less than' matters."""
    lst.sort(key=functools.cmp_to_key(lambda a, b: _sign(cmp(a, b))))
    return lst


def _sign(v):
    if v is None or v is UNDEF:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if v != v:
        return 0
    return -1 if v < 0 else (1 if v > 0 else 0)


def orz(v):
    """(v || 0) for a number that may be null."""
    return v if truthy(v) else 0


def nz(v):
    """A null number used in arithmetic: JavaScript treats null as 0."""
    return 0 if v is None else v


# --- JSON as JSON.stringify writes it -------------------------------------------------
_JSON_ESC = {'"': '\\"', '\\': '\\\\', '\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def _json_str(s):
    out = ['"']
    for ch in s:
        o = ord(ch)
        if ch in _JSON_ESC:
            out.append(_JSON_ESC[ch])
        elif o < 0x20 or 0xd800 <= o <= 0xdfff:
            out.append('\\u%04x' % o)
        else:
            out.append(ch)
    out.append('"')
    return ''.join(out)


def json_stringify(v, indent=None):
    """JSON.stringify(v, null, indent)."""
    pad = '' if not indent else ' ' * indent

    def enc(x, level):
        if x is None or x is UNDEF:
            return 'null'
        if x is True:
            return 'true'
        if x is False:
            return 'false'
        if isinstance(x, (int, float)):
            if isinstance(x, float) and (x != x or x in (INF, -INF)):
                return 'null'
            return num_str(x)
        if isinstance(x, str):
            return _json_str(x)
        if isinstance(x, (bytes, bytearray)):
            x = {str(i): b for i, b in enumerate(x)}
        if isinstance(x, (list, tuple)):
            if not x:
                return '[]'
            items = [enc(i, level + 1) for i in x]
            if not pad:
                return '[' + ','.join(items) + ']'
            inner = '\n' + pad * (level + 1)
            return '[' + inner + (',' + inner).join(items) + '\n' + pad * level + ']'
        if isinstance(x, dict):
            items = []
            for k in js_keys(x):
                val = x[k]
                if val is UNDEF or callable(val):
                    continue
                items.append(_json_str(js_str(k)) + (': ' if pad else ':') + enc(val, level + 1))
            if not items:
                return '{}'
            if not pad:
                return '{' + ','.join(items) + '}'
            inner = '\n' + pad * (level + 1)
            return '{' + inner + (',' + inner).join(items) + '\n' + pad * level + '}'
        if callable(x):
            return 'null'
        return _json_str(js_str(x))
    return enc(v, 0)
