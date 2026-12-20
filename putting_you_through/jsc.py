"""Helpers that make Python behave as the JavaScript model does.

The browser model is plain JavaScript, so a few things work differently from
Python and have to be copied on purpose:

* JavaScript's whitespace (``\\s`` and ``trim``) is a fixed set that includes
  U+FEFF but not the control characters U+001C to U+001F that Python counts.
* ``\\d``, ``\\w`` and ``\\b`` only know ASCII; ``.`` stops at four line breaks,
  not just ``\\n``; ``$`` (without the m flag) only matches at the very end.
* String lengths and slices count UTF-16 code units.
* ``parseInt``, ``parseFloat``, unary ``+`` and ``Math.round`` have their own
  rules.

``js_re`` turns a JavaScript regular expression source into a compiled Python
one with the same meaning, so the patterns can be copied across as written.
"""

import math
import re

# JavaScript WhiteSpace and LineTerminator characters (what \s and trim() use).
WS_CHARS = ('\t\n\x0b\x0c\r \u00a0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
            + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_WS_CLASS = '\\t\\n\\x0b\\x0c\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff'
_LINE_BREAKS = '\\n\\r\\u2028\\u2029'

_cache = {}


def _translate(src, multiline):
    out = []
    i = 0
    n = len(src)
    in_class = False
    while i < n:
        c = src[i]
        if c == '\\' and i + 1 < n:
            nxt = src[i + 1]
            if nxt == 's':
                out.append(_WS_CLASS if in_class else '[' + _WS_CLASS + ']')
            elif nxt == 'S':
                if in_class:
                    raise ValueError('\\S inside a class is not supported: ' + src)
                out.append('[^' + _WS_CLASS + ']')
            else:
                out.append(c + nxt)
            i += 2
            continue
        if in_class:
            if c == ']':
                in_class = False
            out.append(c)
            i += 1
            continue
        if src.startswith('[\\s\\S]', i):
            out.append('[\\s\\S]')   # any character at all, in both languages
            i += 6
            continue
        if c == '[':
            in_class = True
            out.append(c)
            # A ']' straight after '[' or '[^' is literal in Python but ends an
            # empty class in JavaScript; the model never writes one.
        elif c == '.':
            out.append('[^' + _LINE_BREAKS + ']')
        elif c == '$':
            out.append('(?=[' + _LINE_BREAKS + ']|\\Z)' if multiline else '\\Z')
        elif c == '^':
            out.append('(?:^|(?<=[' + _LINE_BREAKS + ']))' if multiline else '^')
        else:
            out.append(c)
        i += 1
    return ''.join(out)


def js_re(src, flags=''):
    """Compiles a JavaScript regular expression source (flags 'i', 'm', 'g')."""
    key = (src, flags)
    rx = _cache.get(key)
    if rx is None:
        py_flags = re.ASCII
        if 'i' in flags:
            py_flags |= re.IGNORECASE
        rx = re.compile(_translate(src, 'm' in flags), py_flags)
        _cache[key] = rx
    return rx


def test(src, s, flags=''):
    """RegExp.prototype.test."""
    return js_re(src, flags).search(s) is not None


def exec_(src, s, flags=''):
    """RegExp.prototype.exec (first match only): a match object or None."""
    return js_re(src, flags).search(s)


def sub(src, repl, s, flags='', count=None):
    """String.prototype.replace with a regex: every match with the g flag,
    otherwise the first. repl may be a function taking the match object."""
    if count is None:
        count = 0 if 'g' in flags else 1
    if not callable(repl):
        text = repl
        repl = lambda m: text  # noqa: E731 - a literal, never a $ pattern
    return js_re(src, flags).sub(repl, s, count=count)


def match_all(src, s, flags=''):
    """String.prototype.match with the g flag: every whole match, or []."""
    return [m.group(0) for m in js_re(src, flags).finditer(s)]


def split(src, s, flags=''):
    """String.prototype.split with a regex that never matches empty text and
    has no capturing groups."""
    return js_re(src, flags).split(s)


def trim(s):
    return s.strip(WS_CHARS)


def has_astral(s):
    return not s.isascii() and any(ord(ch) > 0xffff for ch in s)


def jlen(s):
    """String length in UTF-16 code units, as JavaScript counts it."""
    if s.isascii():
        return len(s)
    return len(s) + sum(1 for ch in s if ord(ch) > 0xffff)


def jslice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    if not has_astral(s):
        return s[start:end]
    units = s.encode('utf-16-le', 'surrogatepass')
    n = len(units) // 2
    a = _clamp(start, n)
    b = n if end is None else _clamp(end, n)
    if b <= a:
        return ''
    return units[a * 2:b * 2].decode('utf-16-le', 'surrogatepass')


def _clamp(i, n):
    if i < 0:
        return max(0, n + i)
    return min(i, n)


def u16key(s):
    """A sort key that orders strings as JavaScript compares them."""
    return s.encode('utf-16-be', 'surrogatepass')


_INT_RE = re.compile('[+-]?[0-9]+', re.ASCII)
_FLOAT_RE = re.compile('[+-]?(?:Infinity|(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?)', re.ASCII)
_NUMBER_RE = re.compile('[+-]?(?:Infinity|(?:[0-9]+(?:\\.[0-9]*)?|\\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\\Z', re.ASCII)


def parse_int(s):
    """parseInt(s, 10): an int, or None where JavaScript gives NaN."""
    if s is None:
        s = 'null'
    s = str(s).lstrip(WS_CHARS)
    m = _INT_RE.match(s)
    return int(m.group(0)) if m else None


def parse_float(s):
    """parseFloat(s): a float (NaN when nothing numeric leads the text)."""
    s = str(s).lstrip(WS_CHARS)
    m = _FLOAT_RE.match(s)
    return float(m.group(0)) if m else math.nan


def to_number(s):
    """Unary + on a string (Number(s))."""
    if s is None:
        return 0.0
    t = trim(str(s))
    if t == '':
        return 0.0
    if _NUMBER_RE.match(t):
        return float(t)
    m = re.match('0([xXoObB])([0-9a-fA-F]+)\\Z', t)
    if m:
        base = {'x': 16, 'o': 8, 'b': 2}[m.group(1).lower()]
        try:
            return float(int(m.group(2), base))
        except ValueError:
            return math.nan
    return math.nan


def is_finite(x):
    return x is not None and not math.isnan(x) and not math.isinf(x)


def js_round(x):
    """Math.round: halves go up, towards +infinity."""
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def num_str(x):
    """String(n) for a whole number."""
    if isinstance(x, float):
        if x == 0:
            return '0'
        if x.is_integer() and abs(x) < 1e21:
            return str(int(x))
        return repr(x)
    return str(x)


def from_char_code(code):
    """String.fromCharCode for one value (taken modulo 65536)."""
    return chr(int(code) & 0xffff)


def join_units(units):
    """Builds a Python string from UTF-16 code units, pairing surrogates."""
    return b''.join(u.to_bytes(2, 'little') for u in units).decode('utf-16-le', 'surrogatepass')


_LONE = re.compile('[\ud800-\udfff]')


def json_text(s):
    """Makes json.dumps(ensure_ascii=False) output match JSON.stringify by
    writing lone surrogates as escapes."""
    return _LONE.sub(lambda m: '\\u%04x' % ord(m.group(0)), s)
