"""Small helpers that make Python behave like the browser's JavaScript where results depend on it.

The model was written for a browser, so its regular expressions, white space, rounding and
number parsing follow JavaScript's rules. Patterns in this package are written in JavaScript
syntax and translated here, so they can be compared with the original line by line.
"""

import math
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache

# the characters JavaScript's \s and String.prototype.trim() treat as white space
_WS_BODY = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_LINE_ENDS = r'\n\r\u2028\u2029'
_WORD = 'A-Za-z0-9_'


@lru_cache(maxsize=1)
def _unicode_classes():
    """Character-class bodies for \\p{L}, \\p{N}, \\p{Lu} and \\p{Ll}, read from unicodedata."""
    wanted = {'L': lambda c: c[0] == 'L', 'N': lambda c: c[0] == 'N', 'Lu': lambda c: c == 'Lu', 'Ll': lambda c: c == 'Ll'}
    ranges = {k: [] for k in wanted}
    starts = dict.fromkeys(wanted)
    last = 0x40000  # planes 4 to 16 hold no letters or numbers
    for cp in range(last + 1):
        cat = unicodedata.category(chr(cp)) if cp < last else 'Cn'
        for k, test in wanted.items():
            if test(cat):
                if starts[k] is None:
                    starts[k] = cp
            elif starts[k] is not None:
                ranges[k].append((starts[k], cp - 1))
                starts[k] = None
    out = {}
    for k, rs in ranges.items():
        out[k] = ''.join('\\U%08x' % a if a == b else '\\U%08x-\\U%08x' % (a, b) for a, b in rs)
    return out


def _class_body(name):
    return _unicode_classes()[name]


def translate(pattern, flags=''):
    """Turn a JavaScript regular expression into one Python's re reads the same way."""
    multi = 'm' in flags
    out = []
    i, n = 0, len(pattern)
    in_class = False
    while i < n:
        c = pattern[i]
        if c == '\\' and i + 1 < n:
            d = pattern[i + 1]
            if d in 'pP' and i + 2 < n and pattern[i + 2] == '{':
                end = pattern.index('}', i)
                body = _class_body(pattern[i + 3:end])
                if in_class:
                    out.append(body)
                else:
                    out.append(('[^' if d == 'P' else '[') + body + ']')
                i = end + 1
                continue
            simple = {
                's': (_WS_BODY, '[' + _WS_BODY + ']'), 'S': (None, '[^' + _WS_BODY + ']'),
                'd': ('0-9', '[0-9]'), 'D': (None, '[^0-9]'),
                'w': (_WORD, '[' + _WORD + ']'), 'W': (None, '[^' + _WORD + ']'),
            }
            if d in simple:
                inside, outside = simple[d]
                if in_class:
                    # only [\s\S] (anything at all) needs a negated class inside a class
                    out.append(inside if inside is not None else '\\' + d)
                else:
                    out.append(outside)
                i += 2
                continue
            if d == 'b' and not in_class:
                out.append('(?:(?<=[%s])(?![%s])|(?<![%s])(?=[%s]))' % ((_WORD,) * 4))
                i += 2
                continue
            if d == '/':
                out.append('/')
                i += 2
                continue
            out.append(c + d)
            i += 2
            continue
        if in_class:
            if c == ']':
                in_class = False
            out.append(c)
            i += 1
            continue
        if c == '[':
            in_class = True
            out.append(c)
            if i + 1 < n and pattern[i + 1] == '^':
                out.append('^')
                i += 1
            i += 1
            continue
        if c == '.':
            out.append('[^' + _LINE_ENDS + ']')
        elif c == '$':
            out.append('(?=[' + _LINE_ENDS + ']|\\Z)' if multi else '\\Z')
        elif c == '^':
            out.append('(?:\\A|(?<=[' + _LINE_ENDS + ']))' if multi else '\\A')
        else:
            out.append(c)
        i += 1
    return ''.join(out)


@lru_cache(maxsize=None)
def rx(pattern, flags=''):
    """A compiled Python pattern for a JavaScript one, with its flags (i, m, g and u)."""
    f = re.I if 'i' in flags else 0
    return re.compile(translate(pattern, flags), f)


def test(pattern, s, flags=''):
    """JavaScript's re.test(s)."""
    return rx(pattern, flags).search(s) is not None


def match(pattern, s, flags=''):
    """JavaScript's s.match(re) without the g flag: the match object or None."""
    return rx(pattern, flags).search(s)


def match_all(pattern, s, flags=''):
    """JavaScript's s.match(re) with the g flag: every whole match (an empty list for none)."""
    return [m.group(0) for m in rx(pattern, flags).finditer(s)]


def group(m, k):
    """A group from a match, as JavaScript gives it (None when it took no part)."""
    return m.group(k) if m else None


def js_sub(repl):
    """JavaScript's $1-style replacement text as a function for re.sub."""
    def fn(m):
        def one(g):
            tok = g.group(1)
            if tok == '$':
                return '$'
            if tok == '&':
                return m.group(0)
            k = int(tok)
            return m.group(k) or '' if k <= (m.re.groups or 0) else g.group(0)
        return re.sub(r'\$(\$|&|\d{1,2})', one, repl)
    return fn


def replace(pattern, s, repl, flags=''):
    """JavaScript's s.replace(re, repl): every match with g, otherwise the first."""
    count = 0 if 'g' in flags else 1
    fn = repl if callable(repl) else js_sub(repl)
    return rx(pattern, flags).sub(fn, s, count=count)


def split(pattern, s, flags=''):
    """JavaScript's s.split(re) for patterns that never match nothing."""
    return rx(pattern, flags).split(s)


def search(pattern, s, flags=''):
    """JavaScript's s.search(re): where the first match starts, or -1."""
    m = rx(pattern, flags).search(s)
    return m.start() if m else -1


def trim(s):
    """JavaScript's String.prototype.trim()."""
    return s.strip(WS_CHARS)


def trim_end(s):
    return s.rstrip(WS_CHARS)


def js_str(v):
    """String(v) as JavaScript writes it."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, float):
        return num_str(v)
    return str(v)


def num_str(f):
    """How JavaScript writes a number."""
    if isinstance(f, int):
        return str(f)
    if math.isnan(f):
        return 'NaN'
    if math.isinf(f):
        return 'Infinity' if f > 0 else '-Infinity'
    if f == int(f) and abs(f) < 1e21:
        return str(int(f))
    return repr(f)


def js_round(x):
    """Math.round: halves go up."""
    return int(math.floor(x + 0.5))


def to_fixed(x, digits):
    """Number.prototype.toFixed: rounds the exact value, halves away from zero."""
    q = Decimal(1).scaleb(-digits)
    return str(Decimal(x).quantize(q, rounding=ROUND_HALF_UP))


def parse_int(s, radix=10):
    """parseInt: the leading integer, or None where JavaScript gives NaN."""
    s = trim(js_str(s))
    sign = 1
    if s[:1] in '+-' and s:
        sign = -1 if s[0] == '-' else 1
        s = s[1:]
    if radix == 16 and s[:2].lower() == '0x':
        s = s[2:]
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'[:radix]
    k = 0
    while k < len(s) and s[k].lower() in digits:
        k += 1
    if not k:
        return None
    return sign * int(s[:k], radix)


_FLOAT_RE = re.compile(r'[+-]?(?:Infinity|(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)')


def parse_float(s):
    """parseFloat: the leading number, or NaN."""
    m = _FLOAT_RE.match(trim(js_str(s)))
    if not m:
        return math.nan
    return float(m.group(0).replace('Infinity', 'inf'))


def js_number(s):
    """Number(s), as unary + does it."""
    t = trim(js_str(s))
    if t == '':
        return 0
    if re.fullmatch(r'0[xX][0-9a-fA-F]+', t):
        return int(t, 16)
    m = _FLOAT_RE.fullmatch(t)
    return float(m.group(0).replace('Infinity', 'inf')) if m else math.nan


def truthy(v):
    """JavaScript truthiness for the values the model uses (NaN is false)."""
    if isinstance(v, float) and math.isnan(v):
        return False
    return bool(v)


def utf16_units(s):
    """The UTF-16 code units of a string, as charCodeAt sees them."""
    data = s.encode('utf-16-le', 'surrogatepass')
    return [data[i] | (data[i + 1] << 8) for i in range(0, len(data), 2)]


def en_gb(n):
    """toLocaleString('en-GB') for a whole number."""
    return '{:,}'.format(n)


def is_letter(ch):
    return unicodedata.category(ch)[0] == 'L'


def is_letter_or_number(ch):
    return unicodedata.category(ch)[0] in 'LN'
