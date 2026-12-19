"""Small helpers that make Python read text the way the app's JavaScript does.

The finders, the page model and the Word pipeline are ports of the browser
app, and the two languages differ in a few quiet ways that would otherwise
change results:

* Regular expressions. JavaScript's ``\\d``, ``\\w`` and ``\\b`` are ASCII
  only, its ``\\s`` knows a slightly different set of spaces, ``$`` without
  the m flag matches only at the very end, ``.`` stops at four line breaks,
  and the i flag folds case by upper-casing single characters (so the long
  s, the Kelvin sign and the dotted capital I are not taken as s, k or i, as
  Python would). ``jsre`` translates a pattern written for JavaScript into an
  equivalent Python one, spelling every class and every case-folded letter
  out, so the app's patterns can be copied character for character.
* ``trim()`` strips JavaScript's set of spaces, not Python's.
* String positions in JavaScript count UTF-16 code units; Python counts code
  points. They agree unless text holds characters beyond U+FFFF (emoji, for
  example). ``to_units`` turns such characters into surrogate pairs so that
  positions agree exactly, and ``utf8`` puts them back when writing bytes.
* ``String()``, ``Number()``, truthiness and ``JSON.stringify`` have their
  own rules for odd values; rules files can hold anything, so those are
  copied here too.
"""

import json
import math
import re
from decimal import Decimal

# JavaScript's whitespace: what \s matches and what trim() removes.
SPACES = '\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b)) + '\u2028\u2029\u202f\u205f\u3000\ufeff'
_SPACE_SET = frozenset(SPACES)
_WORD = 'A-Za-z0-9_'
_B = '(?:(?<=[%s])(?![%s])|(?<![%s])(?=[%s]))' % ((_WORD,) * 4)
_NOT_B = '(?:(?<=[%s])(?=[%s])|(?<![%s])(?![%s]))' % ((_WORD,) * 4)
_LINE_ENDS = '\n\r\u2028\u2029'


def is_space(ch):
    """True when JavaScript's /\\s/ would match this one character."""
    return ch in _SPACE_SET if ch else False


def trim(s):
    return s.strip(SPACES)


def trim_start(s):
    return s.lstrip(SPACES)


def trim_end(s):
    return s.rstrip(SPACES)


# ------------------------------------------------------------ case folding

_canon_table = None


def _canon(ch):
    # The i flag without u: a character stands for its upper case, unless
    # that is several characters or turns a non-ASCII letter into ASCII.
    up = ch.upper()
    if len(up) != 1 or (ord(ch) >= 128 and ord(up) < 128):
        return ch
    return up


def _fold(ch):
    """Every character the i flag treats as the same as ch."""
    global _canon_table
    if ord(ch) < 128:
        return {ch.lower(), ch.upper()} if ch.isalpha() else {ch}
    if _canon_table is None:
        table = {}
        for c in range(0x10000):
            table.setdefault(_canon(chr(c)), set()).add(chr(c))
        _canon_table = table
    return _canon_table.get(_canon(ch), {ch}) | {ch}


# ------------------------------------------------------------ regex translation

def _ranges_of(points):
    pts = sorted(points)
    out = []
    for p in pts:
        if out and p == out[-1][1] + 1:
            out[-1][1] = p
        else:
            out.append([p, p])
    return out


def _esc(cp):
    return '\\U%08x' % cp if cp > 0xffff else '\\u%04x' % cp


def _class_src(points, negate):
    body = ''.join(_esc(a) if a == b else _esc(a) + '-' + _esc(b) for a, b in _ranges_of(points))
    if not body:
        return '[^\\x00-\\U0010ffff]' if not negate else '[\\x00-\\U0010ffff]'
    return '[' + ('^' if negate else '') + body + ']'


_SIMPLE_ESC = {'n': '\n', 't': '\t', 'r': '\r', 'f': '\x0c', 'v': '\x0b', '0': '\x00'}
_CLASS_SETS = {'d': '0123456789', 'w': 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_', 's': SPACES}


def _read_escape(src, i):
    """Read the escape at src[i] == '\\'. Returns (kind, value, next index):
    kind 'set' for \\d \\w \\s (and 'negset' for the capitals), 'char' for
    anything that stands for one character, 'b' and 'B' for word edges."""
    c = src[i + 1]
    if c in 'dws':
        return 'set', _CLASS_SETS[c], i + 2
    if c in 'DWS':
        return 'negset', _CLASS_SETS[c.lower()], i + 2
    if c in 'bB':
        return c, None, i + 2
    if c == 'u':
        return 'char', chr(int(src[i + 2:i + 6], 16)), i + 6
    if c == 'x':
        return 'char', chr(int(src[i + 2:i + 4], 16)), i + 4
    if c in _SIMPLE_ESC:
        return 'char', _SIMPLE_ESC[c], i + 2
    if c.isalnum():
        raise ValueError('escape \\%s is not handled' % c)
    return 'char', c, i + 2


def _translate_class(src, i, fold):
    """Translate the class starting at src[i] == '['; returns (python, next)."""
    i += 1
    negate = src[i] == '^'
    if negate:
        i += 1
    points = set()
    anything = False
    while src[i] != ']':
        if src[i] == '\\':
            kind, val, j = _read_escape(src, i)
            if kind == 'set':
                points.update(ord(c) for c in val)
                i = j
                continue
            if kind == 'negset':
                # Only ever used as [\s\S], which means any character at all.
                anything = True
                i = j
                continue
            lo, i = ('\x08' if kind in 'bB' else val), j
        else:
            lo, i = src[i], i + 1
        if src[i] == '-' and src[i + 1] != ']':
            if src[i + 1] == '\\':
                _, hi, i = _read_escape(src, i + 1)
            else:
                hi, i = src[i + 1], i + 2
            points.update(range(ord(lo), ord(hi) + 1))
        else:
            points.add(ord(lo))
    if anything:
        return ('[^\\x00-\\U0010ffff]' if negate else '[\\x00-\\U0010ffff]'), i + 1
    if fold:
        for p in list(points):
            if p < 0x10000:
                points.update(ord(c) for c in _fold(chr(p)))
    return _class_src(points, negate), i + 1


_QUANT = re.compile(r'\{\d+(?:,\d*)?\}')


def jsre(src, flags=''):
    """Compile a JavaScript regular expression (source and flags) into an
    equivalent Python pattern. The g flag is accepted and ignored: callers
    loop with ``all_matches``, which behaves like JavaScript's exec loop."""
    fold = 'i' in flags
    out = []
    i, n = 0, len(src)
    while i < n:
        c = src[i]
        if c == '\\':
            kind, val, i = _read_escape(src, i)
            if kind == 'set':
                out.append(_class_src({ord(x) for x in val}, False))
            elif kind == 'negset':
                out.append(_class_src({ord(x) for x in val}, True))
            elif kind == 'b':
                out.append(_B)
            elif kind == 'B':
                out.append(_NOT_B)
            else:
                out.append(_literal(val, fold))
        elif c == '[':
            part, i = _translate_class(src, i, fold)
            out.append(part)
        elif c == '(':
            m = re.match(r'\(\?(?:<[=!]|[:=!])', src[i:])
            out.append(m.group(0) if m else '(')
            i += len(m.group(0)) if m else 1
        elif c == '{':
            m = _QUANT.match(src, i)
            out.append(m.group(0) if m else '\\{')
            i = m.end() if m else i + 1
        elif c == '.':
            out.append('[^' + ''.join(_esc(ord(x)) for x in _LINE_ENDS) + ']')
            i += 1
        elif c == '$':
            out.append('\\Z')
            i += 1
        elif c in '^|)*+?}':
            out.append(c)
            i += 1
        else:
            out.append(_literal(c, fold))
            i += 1
    return re.compile(''.join(out))


def _literal(ch, fold):
    if fold:
        same = _fold(ch)
        if len(same) > 1:
            return _class_src({ord(c) for c in same}, False)
    return re.escape(ch)


def all_matches(rx, text):
    """Every match, found the way JavaScript's ``while (m = re.exec(s))`` loop
    with the g flag finds them (an empty match moves one place on)."""
    pos, n = 0, len(text)
    while pos <= n:
        m = rx.search(text, pos)
        if not m:
            return
        yield m
        pos = m.end() + (1 if m.end() == m.start() else 0)


def escape_re(s):
    """The app's escapeRe: the pattern for a literal piece of text."""
    return re.sub(r'[.*+?^${}()|[\]\\]', lambda m: '\\' + m.group(0), s)


def last_index_of(text, ch, pos):
    """String.prototype.lastIndexOf for one character, position clamped."""
    pos = max(0, min(pos, len(text)))
    return text.rfind(ch, 0, pos + 1)


# ------------------------------------------------------------ UTF-16 positions

def to_units(s):
    """Write characters beyond U+FFFF as surrogate pairs, so that positions
    count UTF-16 code units as they do in JavaScript."""
    if all(ord(c) < 0x10000 for c in s):
        return s
    out = []
    for c in s:
        o = ord(c)
        if o < 0x10000:
            out.append(c)
        else:
            o -= 0x10000
            out.append(chr(0xd800 + (o >> 10)) + chr(0xdc00 + (o & 0x3ff)))
    return ''.join(out)


def from_units(s):
    """Join surrogate pairs back into single characters (lone halves stay)."""
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')


def utf16_len(s):
    return len(s.encode('utf-16-le', 'surrogatepass')) // 2


def utf8(s):
    """TextEncoder: UTF-8, with any lone surrogate written as U+FFFD."""
    return re.sub('[\ud800-\udfff]', '\ufffd', from_units(s)).encode('utf-8')


def from_utf8(data):
    """TextDecoder('utf-8'): a leading byte order mark is dropped, damaged
    bytes become U+FFFD. The result is in UTF-16 units (see to_units)."""
    if data[:3] == b'\xef\xbb\xbf':
        data = data[3:]
    return to_units(data.decode('utf-8', 'replace'))


# ------------------------------------------------------------ odd values

UNDEFINED = object()


def get(obj, key):
    """obj.key in JavaScript: UNDEFINED unless obj is an object holding key."""
    if isinstance(obj, dict):
        return obj.get(key, UNDEFINED)
    return UNDEFINED


def truthy(v):
    if v is UNDEFINED or v is None or v is False:
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def number_str(x):
    """Number.prototype.toString for a finite or infinite number."""
    if isinstance(x, int) and abs(x) < 2 ** 53:
        return str(x)
    x = float(x)
    if x != x:
        return 'NaN'
    if x in (float('inf'), float('-inf')):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    sign = '-' if x < 0 else ''
    t = Decimal(repr(abs(x))).normalize().as_tuple()
    digits = ''.join(map(str, t.digits))
    k, n = len(digits), t.exponent + len(digits)
    if k <= n <= 21:
        body = digits + '0' * (n - k)
    elif 0 < n <= 21:
        body = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        body = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        body = digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e > 0 else '-') + str(abs(e))
    return sign + body


def string(v):
    """String(v)."""
    if v is UNDEFINED:
        return 'undefined'
    if v is None:
        return 'null'
    if v is True or v is False:
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return number_str(v)
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return ','.join('' if x is None or x is UNDEFINED else string(x) for x in v)
    return '[object Object]'


_NUM = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\Z')


def number(v):
    """Number(v)."""
    if v is UNDEFINED:
        return float('nan')
    if v is None or v is False:
        return 0
    if v is True:
        return 1
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, list):
        return number(string(v)) if len(v) <= 1 else float('nan')
    if not isinstance(v, str):
        return float('nan')
    s = trim(v)
    if s == '':
        return 0
    if re.match(r'0[xX][0-9a-fA-F]+\Z', s):
        return int(s[2:], 16)
    if re.match(r'0[bB][01]+\Z', s):
        return int(s[2:], 2)
    if re.match(r'0[oO][0-7]+\Z', s):
        return int(s[2:], 8)
    if _NUM.match(s):
        return float(s.replace('Infinity', 'inf'))
    return float('nan')


def parse_float(s):
    """parseFloat: the longest number at the start, or NaN."""
    m = re.match(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)', trim_start(s))
    return float(m.group(0).replace('Infinity', 'inf')) if m else float('nan')


def js_round(x):
    """Math.round: halves go up."""
    return math.floor(x + 0.5)


def stringify(v, indent='  ', level=0):
    """JSON.stringify(v, null, 2)."""
    if v is None or v is UNDEFINED:
        return 'null'
    if v is True or v is False:
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        s = number_str(v)
        return 'null' if s in ('NaN', 'Infinity', '-Infinity') else s
    if isinstance(v, str):
        return re.sub('[\ud800-\udfff]', lambda m: '\\u%04x' % ord(m.group(0)), json.dumps(v, ensure_ascii=False))
    pad, end = indent * (level + 1), indent * level
    if isinstance(v, (list, tuple)):
        if not v:
            return '[]'
        return '[\n' + ',\n'.join(pad + stringify(x, indent, level + 1) for x in v) + '\n' + end + ']'
    items = [(k, x) for k, x in v.items() if x is not UNDEFINED and not callable(x)]
    if not items:
        return '{}'
    return '{\n' + ',\n'.join(pad + stringify(str(k)) + ': ' + stringify(x, indent, level + 1) for k, x in items) + '\n' + end + '}'
