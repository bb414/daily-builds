"""Small stand-ins for the places where JavaScript and Python disagree.

The browser app decides what every letter says, so the companion has to reach
the same answer character for character. The two languages differ in what
counts as a space, how strings are measured, how numbers are printed and
rounded, and what some regular expression signs mean. Everything that papers
over those differences lives here; the other modules read like the app's own.
"""
import math
import re
import unicodedata
from decimal import ROUND_HALF_UP, Decimal, localcontext
from functools import lru_cache

# What JavaScript counts as white space (\s, trim). Python's own idea adds
# U+001C to U+001F and U+0085, and leaves out the byte order mark.
SPACES = ('\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a'
          '\u2028\u2029\u202f\u205f\u3000\ufeff')
LINE_ENDS = '\n\r\u2028\u2029'


def trim(s):
    return s.strip(SPACES)


@lru_cache(maxsize=None)
def _category_classes():
    """Character ranges for the \\p{...} classes the app uses."""
    ranges = {'L': [], 'Lu': [], 'Ll': [], 'N': []}
    for cp in range(0x32400):
        cat = unicodedata.category(chr(cp))
        for want in (cat, cat[0]):
            if want in ranges:
                spans = ranges[want]
                if spans and spans[-1][1] == cp - 1:
                    spans[-1][1] = cp
                else:
                    spans.append([cp, cp])
    return {k: ''.join(f'\\U{a:08x}-\\U{b:08x}' for a, b in spans) for k, spans in ranges.items()}


@lru_cache(maxsize=None)
def rx(source, flags=''):
    """Compile a pattern written for JavaScript so that it means the same here.

    Handles \\s, \\S, \\p{..}, the dot, ^ and $ (with the m flag when given) and
    characters Python treats specially inside [ ]. \\d, \\w and \\b cover ASCII
    only, as they do in JavaScript.
    """
    out = []
    i, n = 0, len(source)
    in_class = False
    multi = 'm' in flags
    while i < n:
        ch = source[i]
        if ch == '\\':
            nxt = source[i + 1]
            i += 2
            if nxt == 'p':
                end = source.index('}', i)
                body = _category_classes()[source[i + 1:end]]
                i = end + 1
                out.append(body if in_class else f'[{body}]')
            elif nxt == 's':
                out.append(SPACES if in_class else f'[{SPACES}]')
            elif nxt == 'S':
                out.append('\\S' if in_class else f'[^{SPACES}]')
            else:
                out.append('\\' + nxt)
            continue
        i += 1
        if in_class:
            if ch == ']':
                in_class = False
            out.append('\\' + ch if ch in '[&~|' else ch)
        elif ch == '[':
            if source.startswith('[\\s\\S]', i - 1):
                out.append('(?s:.)')
                i += 5
                continue
            in_class = True
            out.append('[')
            if source[i] == '^':
                out.append('^')
                i += 1
        elif ch == '.':
            out.append(f'[^{LINE_ENDS}]')
        elif ch == '^' and multi:
            out.append(f'(?:^|(?<=[{LINE_ENDS}]))')
        elif ch == '$':
            out.append(f'(?=[{LINE_ENDS}]|\\Z)' if multi else '\\Z')
        else:
            out.append(ch)
    return re.compile(''.join(out), re.ASCII | (re.IGNORECASE if 'i' in flags else 0))


def test(source, s, flags=''):
    return rx(source, flags).search(s) is not None


def sub(source, repl, s, flags=''):
    """Replace every match, like replace() with the g flag."""
    return rx(source, flags).sub(repl, s)


def sub1(source, repl, s, flags=''):
    """Replace the first match only, like replace() without the g flag."""
    return rx(source, flags).sub(repl, s, count=1)


def replace_text(s, find, value):
    """replace() with a plain string: only the first, and $ signs in the new text are special."""
    at = s.find(find)
    if at < 0:
        return s
    before, after = s[:at], s[at + len(find):]
    parts = {'$$': '$', '$&': find, '$`': before, "$'": after}
    return before + re.sub(r"\$[$&`']", lambda m: parts[m.group()], value) + after


# Strings are measured in UTF-16 units, so an emoji counts as two.

def units(s):
    return len(s) + sum(1 for ch in s if ch > '\uffff')


def head_units(s, n):
    """The first n units; half of a split pair is kept, as slice() does."""
    if units(s) <= n:
        return s
    if units(s[:n]) == n:
        return s[:n]
    return s.encode('utf-16-le', 'surrogatepass')[:n * 2].decode('utf-16-le', 'surrogatepass')


def tail_units(s, n):
    if units(s) <= n:
        return s
    if units(s[-n:]) == n:
        return s[-n:]
    return s.encode('utf-16-le', 'surrogatepass')[-n * 2:].decode('utf-16-le', 'surrogatepass')


def code_units(s):
    data = s.encode('utf-16-le', 'surrogatepass')
    return [data[i] | (data[i + 1] << 8) for i in range(0, len(data), 2)]


# Numbers.

def number_text(n):
    """A number as String(n) prints it."""
    n = float(n)
    if math.isnan(n):
        return 'NaN'
    if math.isinf(n):
        return 'Infinity' if n > 0 else '-Infinity'
    if n == 0:
        return '0'
    sign = '-' if n < 0 else ''
    parts = Decimal(repr(abs(n))).as_tuple()
    digits = ''.join(map(str, parts.digits)).lstrip('0')
    point = len(digits) + parts.exponent
    digits = digits.rstrip('0')
    k = len(digits)
    if k <= point <= 21:
        return sign + digits + '0' * (point - k)
    if 0 < point <= 21:
        return sign + digits[:point] + '.' + digits[point:]
    if -6 < point <= 0:
        return sign + '0.' + '0' * -point + digits
    e = point - 1
    return f"{sign}{digits[0]}{'.' + digits[1:] if k > 1 else ''}e{'+' if e > 0 else '-'}{abs(e)}"


def to_number(s):
    """Number(s): blank text is 0 and anything unreadable is NaN."""
    if s is None:
        return 0.0
    t = trim(s)
    if t == '':
        return 0.0
    if re.fullmatch(r'0[xX][0-9a-fA-F]+|0[bB][01]+|0[oO][0-7]+', t):
        return float(int(t, 0))
    if re.fullmatch(r'[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?', t, re.ASCII):
        return float(t)
    if re.fullmatch(r'[+-]?Infinity', t):
        return float(t.replace('Infinity', 'inf'))
    return math.nan


def round_half_up(x):
    """Math.round: halves go up, towards positive infinity."""
    if not math.isfinite(x):
        return x
    low = math.floor(x)
    return low + 1 if x - low >= 0.5 else low


def _half_up(x, quantum):
    with localcontext() as c:
        c.prec = 800
        return Decimal(x).quantize(quantum, rounding=ROUND_HALF_UP)


def fixed(x, places):
    """x.toFixed(places)"""
    if abs(x) >= 1e21:
        return number_text(x)
    return format(_half_up(x, Decimal(1).scaleb(-places)), 'f')


def fifteen_digits(x):
    """Number(x.toPrecision(15)): takes the noise off spreadsheet arithmetic."""
    if x == 0 or not math.isfinite(x):
        return x
    return float(_half_up(x, Decimal(1).scaleb(Decimal(x).adjusted() - 14)))


def ordered_keys(d):
    """Object.keys: names that are whole numbers come first, in number order."""
    whole = [k for k in d if re.fullmatch(r'0|[1-9][0-9]{0,9}', k) and int(k) < 4294967295]
    if not whole:
        return list(d)
    return sorted(whole, key=int) + [k for k in d if k not in set(whole)]
