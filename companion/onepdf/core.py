"""Small things the other modules share, kept in step with src/model/01-core.js.

The request reader and the planner must decide exactly what the browser app decides, so the helpers
here copy how JavaScript matches patterns, rounds halves and trims spaces.
"""
import math
import re
import struct
import unicodedata
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from pypdf.generic import ArrayObject, DictionaryObject, NullObject, StreamObject

SPACES = '\t\n\x0b\x0c\r \xa0 ' + ''.join(map(chr, range(0x2000, 0x200b))) + '    　﻿'


class Problem(Exception):
    """A file or a choice that cannot be used, with a sentence saying why and what to do."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


@lru_cache(maxsize=None)
def js(pattern, flags=0):
    """Compile a pattern so that it matches what the same pattern matches in JavaScript.

    There, letters and digits are the ASCII ones but a space is any Unicode space, a dot stops at
    four kinds of line end, and $ means the very end rather than just before a last new line.
    """
    out, inside, i = [], False, 0
    while i < len(pattern):
        c = pattern[i]
        if c == '\\':
            c = pattern[i:i + 2]
            i += 1
            if c == '\\s':
                c = SPACES if inside else f'[{SPACES}]'
            elif c == '\\S':
                c = f'[^{SPACES}]'
        elif inside:
            inside = c != ']'
            c = '\\[' if c == '[' else c
        elif c == '[':
            inside = True
        else:
            c = {'.': '[^\n\r  ]', '$': '\\Z'}.get(c, c)
        out.append(c)
        i += 1
    return re.compile(''.join(out), flags | re.ASCII)


def half_up(x):
    """Math.round: halves go up, even below zero."""
    low = math.floor(x)
    return low + 1 if x - low >= 0.5 else low


def rounded(n, places=3):
    k = 10 ** places
    v = half_up(n * k) / k
    return int(v) if v == int(v) else v


def trim(s):
    return s.strip(SPACES)


def units(s):
    """Text with rare characters such as emoji split in two, which is how the browser counts places."""
    return re.sub('[\U00010000-\U0010ffff]', lambda m: ''.join(map(chr, struct.unpack('>2H', m[0].encode('utf-16-be')))), s)


def whole(s):
    """Undo units()."""
    return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace')


def size(n):
    """File sizes the way people say them."""
    if n < 1000:
        return f'{n} bytes'
    if n < 999500:
        return f'{half_up(n / 1000)} KB'
    mb = n / 1e6
    fine = Decimal(mb).quantize(Decimal('0.01' if mb < 10 else '0.1'), ROUND_HALF_UP)
    return f'{fine:f}'.rstrip('0').rstrip('.') + ' MB'


def plural(n, one, many=None):
    return f'{n} {one if n == 1 else many or one + "s"}'


def page_range(a, b):
    return f'page {a}' if a == b else f'pages {a} and {b}' if b == a + 1 else f'pages {a} to {b}'


def pages_named(numbers):
    """"page 3" or "pages 2, 3 and 7"."""
    return f'{"page" if len(numbers) == 1 else "pages"} {list_of(map(str, numbers))}'


def list_of(words):
    words = list(words)
    return ''.join(words) if len(words) < 2 else f'{", ".join(words[:-1])} and {words[-1]}'


SPECIAL = {'ß': 'ss', 'ø': 'o', 'Ø': 'O', 'ł': 'l', 'Ł': 'L', 'đ': 'd', 'Đ': 'D', 'æ': 'ae', 'Æ': 'AE', 'œ': 'oe'}
ORDER = {c: i for i, c in enumerate('\t\n\r _-–\u2014,;:!?.·\'"()[]{}§@*/\\&#%•`^°+×<=>|~$£€')}


def natural(name):
    """A sort key that puts "page 2" before "page 10" and ignores capitals and accents."""
    s = ''.join(c for c in unicodedata.normalize('NFD', name) if not '̀' <= c <= 'ͯ')
    s = ''.join(SPECIAL.get(c, c) for c in s).casefold().translate({0xa0: ' ', 0x2018: "'", 0x2019: "'", 0x201c: '"', 0x201d: '"', 0x2026: '...'})
    return [(1, int(m[1]), '') if m[1] else (0, ORDER[m[0]], '') if m[0] in ORDER else (2, 0, m[0]) for m in re.finditer(r'([0-9]+)|.', s, re.S)]


# ---- reading values out of a PDF -----------------------------------------------------------------

def solid(v):
    """The value itself, however many references away. Anything missing or unreadable is None."""
    for _ in range(32):
        if v is None or isinstance(v, NullObject):
            return None
        try:
            ahead = v.get_object()
        except Exception:                                   # one bad object should not cost the whole file
            return None
        if ahead is v:
            return v
        v = ahead
    return None


def get(d, key, default=None):
    v = solid(dict.get(d, key)) if isinstance(d, dict) else None
    return default if v is None else v


def deep(v):
    """The same, all the way down, so that nothing has to be fetched from the file later."""
    v = solid(v)
    if isinstance(v, ArrayObject):
        return ArrayObject(deep(x) for x in v)
    if isinstance(v, DictionaryObject) and not isinstance(v, StreamObject):
        return DictionaryObject({k: deep(x) for k, x in v.items()})
    return v
