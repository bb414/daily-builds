"""JavaScript behaviour the model relies on, reproduced exactly in Python.

The browser app's model (src/model.js) is the source of truth. Where Python and
JavaScript give different answers for the same operation, the helpers here
give the JavaScript answer:

- Math.round rounds halves up (towards +infinity), not to even;
- String(number) and toFixed() print numbers the JavaScript way (50, not 50.0);
- trim() and the regular expression class \\s include the non-breaking space,
  the byte order mark and the other Unicode spaces, but not the ASCII
  separator controls that Python's str.isspace() accepts;
- in a JavaScript regular expression $ only matches at the very end, . does
  not match \\r, \\u2028 or \\u2029, and \\d, \\w and \\b are ASCII only;
- empty arrays and objects are true, and [a, null].join() prints nothing for
  null;
- JSON.stringify(value, null, 1) has its own layout and number format.
"""
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal

# JavaScript's WhiteSpace and LineTerminator characters (what \s and trim() use).
WS_CLASS = '\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff'
WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
DOT_CLASS = '[^\\n\\r\\u2028\\u2029]'


def jsre(src, flags=''):
    """Compile a JavaScript regular expression source so Python matches the same text."""
    out = []
    i, in_class, n = 0, False, len(src)
    while i < n:
        c = src[i]
        if c == '\\' and i + 1 < n:
            nxt = src[i + 1]
            if nxt == 's':
                out.append(WS_CLASS if in_class else '[' + WS_CLASS + ']')
            elif nxt == 'S':
                if in_class:
                    raise ValueError('\\S inside a character class is not supported')
                out.append('[^' + WS_CLASS + ']')
            else:
                out.append(c + nxt)
            i += 2
            continue
        if in_class:
            if c == ']':
                in_class = False
            out.append(c)
        elif c == '[':
            in_class = True
            out.append(c)
            if src.startswith('^', i + 1):
                out.append('^')
                i += 1
        elif c == '$':
            out.append('\\Z')
        elif c == '.':
            out.append(DOT_CLASS)
        else:
            out.append(c)
        i += 1
    return re.compile(''.join(out), (re.I if 'i' in flags else 0) | re.A)


def test(rx, value):
    """RegExp.prototype.test: the value is turned into text first, as JavaScript does."""
    return rx.search(js_string(value)) is not None


def is_num(x):
    """typeof x === 'number' && isFinite(x)"""
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def truthy(v):
    """JavaScript truthiness: empty lists and dicts are true, 0, NaN and '' are false."""
    if v is None or v is False:
        return False
    if v is True:
        return True
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def jor(a, b):
    """a || b"""
    return a if truthy(a) else b


def js_round(x):
    """Math.round: halves go up, towards +infinity. Returns an int."""
    if isinstance(x, int):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def floor_div(a, b):
    """Math.floor(a / b), exact for whole numbers."""
    if isinstance(a, int) and isinstance(b, int):
        return a // b
    return math.floor(a / b)


def trunc_div(a, b):
    """Math.trunc(a / b), exact for whole numbers."""
    if isinstance(a, int) and isinstance(b, int):
        q = abs(a) // abs(b)
        return q if (a >= 0) == (b > 0) else -q
    return math.trunc(a / b)


def num_str(x):
    """Number.prototype.toString(): 50 -> '50', 16.5 -> '16.5', 1e-7 -> '1e-7'."""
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
    sign = '-' if x < 0 else ''
    tup = Decimal(repr(abs(x))).as_tuple()
    digits = ''.join(str(d) for d in tup.digits).rstrip('0') or '0'
    exp = tup.exponent + (len(tup.digits) - len(digits))
    k = len(digits)
    n = k + exp
    if k <= n <= 21:
        return sign + digits + '0' * (n - k)
    if 0 < n <= 21:
        return sign + digits[:n] + '.' + digits[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * (-n) + digits
    e = n - 1
    mant = digits[0] + ('.' + digits[1:] if k > 1 else '')
    return sign + mant + 'e' + ('+' if e > 0 else '-') + str(abs(e))


def to_fixed(x, places):
    """Number.prototype.toFixed: exact binary value, halves rounded away from zero."""
    if isinstance(x, float) and (x != x):
        return 'NaN'
    if abs(x) >= 1e21:
        return num_str(x)
    if x == 0:
        x = 0
    q = Decimal(x).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    return format(q, 'f')


def js_string(v):
    """String(v)"""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return num_str(v)
    if isinstance(v, list):
        return js_join(v, ',')
    return '[object Object]'


def js_join(items, sep):
    """Array.prototype.join: null and undefined print as nothing."""
    return sep.join('' if v is None else js_string(v) for v in items)


def S(v):
    """The text JavaScript puts in a string when v is concatenated with '+'."""
    return js_string(v)


def js_trim(s):
    return s.strip(WS_CHARS)


def js_len(s):
    """String length in UTF-16 code units, as JavaScript counts it."""
    return len(s) + sum(1 for c in s if ord(c) > 0xFFFF)


def sum_left(values):
    """Add numbers left to right, the way a JavaScript reduce does (no compensation)."""
    total = 0
    for v in values:
        total = total + v
    return total


def _is_index_key(k):
    return k.isdigit() and str(int(k)) == k and int(k) < 4294967295


def _js_key_order(d):
    keys = list(d.keys())
    idx = sorted((k for k in keys if isinstance(k, str) and _is_index_key(k)), key=int)
    return idx + [k for k in keys if not (isinstance(k, str) and _is_index_key(k))]


def _json_atom(v):
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return num_str(v) if math.isfinite(v) else 'null'
    return json.dumps(v, ensure_ascii=False)


def js_json(value, indent=None):
    """JSON.stringify(value, null, indent), with the same layout and number format."""
    gap = '' if indent is None else ' ' * indent

    def enc(v, cur):
        if isinstance(v, dict):
            keys = _js_key_order(v)
            if not keys:
                return '{}'
            if not gap:
                return '{' + ','.join(json.dumps(str(k), ensure_ascii=False) + ':' + enc(v[k], cur) for k in keys) + '}'
            inner = cur + gap
            parts = [inner + json.dumps(str(k), ensure_ascii=False) + ': ' + enc(v[k], inner) for k in keys]
            return '{\n' + ',\n'.join(parts) + '\n' + cur + '}'
        if isinstance(v, (list, tuple)):
            if not v:
                return '[]'
            if not gap:
                return '[' + ','.join(enc(x, cur) for x in v) + ']'
            inner = cur + gap
            return '[\n' + ',\n'.join(inner + enc(x, inner) for x in v) + '\n' + cur + ']'
        return _json_atom(v)

    return enc(value, '')


def _no_constants(name):
    raise ValueError('JSON does not allow ' + name)


def json_parse(text):
    """JSON.parse: like json.loads but refusing NaN and Infinity, as JavaScript does."""
    return json.loads(text, parse_constant=_no_constants)
