"""Háček model, Python companion.

This module mirrors app/src/model.js (the source of truth) function by
function, in the same order and under the same section comments, so the two
files can be read side by side. Function names are snake_case
(parsePinyin -> parse_pinyin), but every data structure is identical: plain
dicts and lists with exactly the same keys as the JavaScript objects
("asAt", "newPerDay", "slipGrade" and so on stay camelCase), so both sides
read and write the same JSON project files.

Standard library only (Python 3.10+). Where JavaScript and Python disagree on
a detail (what \\s matches, Math.round, string lengths in UTF-16 code units,
TextDecoder and byte order marks, truthiness of [] and {}), the helpers in the
first section reproduce the JavaScript behaviour.
"""
import json
import math
import re
import struct
import unicodedata
from functools import cmp_to_key

# ---------------------------------------------------------------- JavaScript compatibility


class _Undefined:
    """JavaScript `undefined`, where it has to be told apart from null (None)."""
    __slots__ = ()

    def __repr__(self):
        return 'undefined'

    def __bool__(self):
        return False


UNDEF = _Undefined()

# What JavaScript's \s and String.prototype.trim treat as white space.
_JS_WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
                + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_JS_WS = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_JS_LT = r'\n\r\u2028\u2029'  # line terminators: what "." never matches
_JS_W = 'A-Za-z0-9_'           # \w and \b without the u flag are ASCII only


def _canon(ch):
    # Canonicalize() for a case-insensitive regex without the u flag.
    u = ch.upper()
    if len(u) != 1 or (ord(ch) >= 128 and ord(u) < 128):
        return ch
    return u


def _ci_chars(c):
    out = c
    for v in (_canon(c), _canon(c).lower(), c.lower(), c.upper()):
        if len(v) == 1 and v not in out and _canon(v) == _canon(c):
            out += v
    return out


def jsre(source, flags=''):
    """Compile a JavaScript regular expression source with JavaScript meanings.

    \\s and \\S use JavaScript's white space set, \\d is [0-9], \\b is the ASCII
    word boundary, "." stops at any line terminator, "$" is the very end of
    the text (no allowance for a final newline), and the i and m flags behave
    as they do without the u flag. Unicode property escapes are not
    supported: the callers handle \\p{M} and \\p{Lu} with unicodedata.
    """
    icase, multi = 'i' in flags, 'm' in flags
    out = []
    i, n = 0, len(source)
    in_class = False
    while i < n:
        if not in_class and source.startswith('[\\s\\S]', i):
            out.append('[\\s\\S]')  # any character, whichever white space set is used
            i += 6
            continue
        c = source[i]
        if c == '\\':
            e = source[i + 1]
            i += 2
            if e == 's':
                out.append(_JS_WS if in_class else '[' + _JS_WS + ']')
            elif e == 'S' and not in_class:
                out.append('[^' + _JS_WS + ']')
            elif e == 'd':
                out.append('0-9' if in_class else '[0-9]')
            elif e == 'b' and not in_class:
                out.append('(?:(?<=[%s])(?![%s])|(?<![%s])(?=[%s]))' % ((_JS_W,) * 4))
            elif e == 'u':
                out.append('\\u' + source[i:i + 4])
                i += 4
            else:
                out.append('\\' + e)
            continue
        if in_class:
            if c == ']':
                in_class = False
                out.append(c)
            elif c == '[':
                out.append('\\[')
            elif icase and c.isalpha():
                if i + 2 < n and source[i + 1] == '-' and source[i + 2] != ']':
                    lo, hi = c, source[i + 2]
                    out.append(lo + '-' + hi)
                    if lo.isascii() and hi.isascii() and lo.swapcase() != lo:
                        out.append(lo.swapcase() + '-' + hi.swapcase())
                    i += 3
                    continue
                out.append(_ci_chars(c))
            else:
                out.append(c)
            i += 1
            continue
        if c == '[':
            in_class = True
            out.append('[')
            if i + 1 < n and source[i + 1] == '^':
                out.append('^')
                i += 1
        elif c == '.':
            out.append('[^' + _JS_LT + ']')
        elif c == '$':
            out.append('(?=[' + _JS_LT + ']|\\Z)' if multi else '\\Z')
        elif c == '^':
            out.append('(?:^|(?<=[' + _JS_LT + ']))' if multi else '^')
        elif icase and c.isalpha():
            out.append('[' + _ci_chars(c) + ']')
        else:
            out.append(c)
        i += 1
    return re.compile(''.join(out))


def js_truthy(v):
    """JavaScript truthiness: [] and {} are true, NaN is false."""
    if v is None or v is UNDEF or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def _or(a, b):
    """JavaScript `a || b`."""
    return a if js_truthy(a) else b


def _n(v):
    """A stored number that may be null: JavaScript arithmetic treats null as 0."""
    return 0 if v is None or v is UNDEF else v


def js_num_str(x):
    """Number.prototype.toString() for a float."""
    if x != x:
        return 'NaN'
    if x in (math.inf, -math.inf):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 2 ** 53:
        return str(int(x))
    sign = '-' if x < 0 else ''
    r = repr(abs(x))  # shortest round-trip digits, as JavaScript uses
    mant, _, exp = r.partition('e')
    ip, _, fp = mant.partition('.')
    full = (ip + fp).lstrip('0')
    digits = full.rstrip('0')
    k = len(digits)
    n = int(exp or 0) - len(fp) + (len(full) - k) + k
    if k <= n <= 21:
        body = digits + '0' * (n - k)
    elif 0 < n <= 21:
        body = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        body = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        es = ('+' if e > 0 else '-') + str(abs(e))
        body = digits + 'e' + es if k == 1 else digits[0] + '.' + digits[1:] + 'e' + es
    return sign + body


def js_str(v):
    """String(v)."""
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
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return js_num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None or x is UNDEF else js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def js_to_number(v):
    """Number(v) for the values a project file can hold."""
    if v is None:
        return 0
    if v is UNDEF:
        return math.nan
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return js_to_number(js_str(v))
    if isinstance(v, str):
        t = v.strip(_JS_WS_CHARS)
        if t == '':
            return 0
        if re.fullmatch(r'[+-]?Infinity', t):
            return -math.inf if t[0] == '-' else math.inf
        if re.fullmatch(r'[+-]?([0-9]+\.?[0-9]*|\.[0-9]+)([eE][+-]?[0-9]+)?', t):
            return float(t)
        for prefix, base in (('0x', 16), ('0o', 8), ('0b', 2)):
            if t[:2].lower() == prefix:
                try:
                    return int(t[2:], base)
                except ValueError:
                    return math.nan
        return math.nan
    return math.nan


def js_parse_int(s):
    """parseInt(s, 10): leading digits after white space, or NaN."""
    m = re.match(r'[+-]?[0-9]+', js_str(s).lstrip(_JS_WS_CHARS))
    return int(m.group()) if m else math.nan


def js_round(x):
    """Math.round: halves go up (towards +Infinity), without the double rounding of floor(x + 0.5)."""
    if not isinstance(x, (int, float)) or x != x or x in (math.inf, -math.inf):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_trim(s):
    return s.strip(_JS_WS_CHARS)


def js_len(s):
    """String length in UTF-16 code units (JavaScript .length)."""
    return len(s) + sum(1 for ch in s if ord(ch) > 0xffff)


def js_slice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    if all(ord(ch) <= 0xffff for ch in s):
        return s[start:end]
    u = s.encode('utf-16-le', 'surrogatepass')
    n = len(u) // 2
    a = min(start if start >= 0 else max(n + start, 0), n)
    b = n if end is None else min(end if end >= 0 else max(n + end, 0), n)
    return u[2 * a:2 * b].decode('utf-16-le', 'surrogatepass') if b > a else ''


def _u16(s):
    # JavaScript compares strings by UTF-16 code units; big-endian bytes sort the same way.
    return s.encode('utf-16-be', 'surrogatepass')


def js_lt(a, b):
    return _u16(a) < _u16(b)


def js_cmp(a, b):
    ka, kb = _u16(a), _u16(b)
    return -1 if ka < kb else 1 if ka > kb else 0


def _arr_slice(lst, start, end=UNDEF):
    """Array.prototype.slice with JavaScript's handling of fractional, negative, null and missing ends."""
    n = len(lst)

    def idx(v, default):
        if v is UNDEF:
            return default
        x = js_to_number(v)
        if x != x or x == -math.inf:
            return 0
        if x == math.inf:
            return n
        x = math.trunc(x)
        return max(n + x, 0) if x < 0 else min(x, n)

    a, b = idx(start, 0), idx(end, n)
    return lst[a:b] if b > a else []


def _join(sep, items):
    """Array.prototype.join."""
    return sep.join('' if x is None or x is UNDEF else js_str(x) for x in items)


def _clean(d):
    """Drop keys whose value is undefined, as JSON.stringify does."""
    return {k: v for k, v in d.items() if v is not UNDEF}


def _join_surrogates(s):
    # String.fromCodePoint on two halves of a pair makes one character in JavaScript.
    if any('\ud800' <= ch <= '\udfff' for ch in s):
        return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')
    return s


def _single_byte_table(codec):
    table = []
    for b in range(256):
        try:
            table.append(bytes([b]).decode(codec))
        except UnicodeDecodeError:
            table.append(chr(b))  # WHATWG fills the code page's gaps with the C1 control of the same value
    return table


_SINGLE_BYTE = {'windows-1250': _single_byte_table('cp1250'), 'windows-1252': _single_byte_table('cp1252')}


def text_decode(encoding, data, fatal=False):
    """new TextDecoder(encoding, {fatal}).decode(data), byte order mark handling included."""
    b = bytes(data)
    if encoding in _SINGLE_BYTE:
        table = _SINGLE_BYTE[encoding]
        return ''.join(table[x] for x in b)
    codec = {'utf-8': 'utf-8', 'utf-16le': 'utf-16-le', 'utf-16be': 'utf-16-be'}[encoding]
    text = b.decode(codec, 'strict' if fatal else 'replace')
    if text.startswith('\ufeff'):
        text = text[1:]
    return text


VERSION = 1

# ---------------------------------------------------------------- basics

def nfc(s):
    return unicodedata.normalize('NFC', '' if s is None or s is UNDEF else js_str(s))


def _is_mark(ch):
    return unicodedata.category(ch)[0] == 'M'


def strip_marks(s):
    d = unicodedata.normalize('NFD', nfc(s))
    return unicodedata.normalize('NFC', ''.join(ch for ch in d if not _is_mark(ch)))


_SQUASH = jsre(r'[\s\u00a0\u2000-\u200b\u3000]+')


def squash(s):
    return js_trim(_SQUASH.sub(' ', nfc(s)))


def lower(s):
    return nfc(s).lower()


def round6(x):
    return js_round(x * 1e6) / 1e6


def utf8(s):
    s = js_str(s)
    try:
        return s.encode('utf-8')
    except UnicodeEncodeError:
        # TextEncoder writes a lone surrogate as U+FFFD.
        return re.sub('[\ud800-\udfff]', '\ufffd', s).encode('utf-8')


def fnv1a(s):
    h = 0x811c9dc5
    for b in utf8(s):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return format(h, '08x')


def _days_from_civil(y, m, d):
    y -= 1 if m <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (m - 3 if m > 2 else m + 9) + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return yoe + era * 400 + (1 if m <= 2 else 0), m, d


_DAY_RE = jsre(r'^(\d{4})-(\d{2})-(\d{2})')


def day_num(iso):
    m = _DAY_RE.search(js_str(iso) if js_truthy(iso) else '')
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2)) - 1, int(m.group(3))
    if 0 <= y <= 99:
        y += 1900  # Date.UTC reads years 0-99 as 1900-1999
    y += mo // 12
    mo %= 12
    return _days_from_civil(y, mo + 1, 1) + d - 1


def day_str(n):
    n = _n(n)
    if n != n or abs(n) > 1e8:
        raise ValueError('Invalid time value')
    days = math.floor(math.trunc(n * 86400000) / 86400000)
    y, m, d = _civil_from_days(days)
    ys = '%04d' % y if 0 <= y <= 9999 else ('+' if y > 0 else '-') + '%06d' % abs(y)
    return (ys + '-%02d-%02d' % (m, d))[:10]


def add_days(iso, n):
    return day_str(_n(day_num(iso)) + n)


# Optimal string alignment distance (Damerau-Levenshtein with adjacent swaps).
def edit_distance(a, b):
    s, t = list(a), list(b)
    n, m = len(s), len(t)
    if not n:
        return m
    if not m:
        return n
    d = []
    for i in range(n + 1):
        d.append([0] * (m + 1))
        d[i][0] = i
    for j in range(m + 1):
        d[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if s[i - 1] == t[j - 1] else 1
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and s[i - 1] == t[j - 2] and s[i - 2] == t[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[n][m]


# Letters grouped as base plus its marks, so "ř" and "r" line up one to one.
def clusters(s):
    out = []
    for ch in unicodedata.normalize('NFD', nfc(s)):
        if _is_mark(ch) and out:
            out[-1] += ch
        else:
            out.append(ch)
    return [unicodedata.normalize('NFC', c) for c in out]


def marks_of(cluster):
    return ''.join(c for c in unicodedata.normalize('NFD', cluster) if _is_mark(c))


def base_of(cluster):
    return ''.join(c for c in unicodedata.normalize('NFD', cluster) if not _is_mark(c))


MARK_NAMES = {
    '\u030c': 'háček', '\u0301': 'čárka', '\u030a': 'kroužek', '\u0308': 'umlaut', '\u0302': 'vokáň',
    '\u0300': 'grave', '\u0304': 'macron', '\u0303': 'tilde', '\u0327': 'cedilla', '\u0328': 'ogonek',
    '\u0307': 'dot', '\u030b': 'double acute'
}


def mark_name(marks):
    return ' + '.join(MARK_NAMES.get(m) or 'accent' for m in marks)


# Czech alphabetical order: ch after h, and č ř š ž as letters of their own.
COLLATE = {
    'cs': ['a', 'b', 'c', 'č', 'd', 'e', 'f', 'g', 'h', 'ch', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'p', 'q', 'r', 'ř', 's', 'š', 't', 'u', 'v', 'w', 'x', 'y', 'z', 'ž'],
    'sk': ['a', 'ä', 'b', 'c', 'č', 'd', 'e', 'f', 'g', 'h', 'ch', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'ô', 'p', 'q', 'r', 's', 'š', 't', 'u', 'v', 'w', 'x', 'y', 'z', 'ž']
}


def collation_key(term, lang=None):
    order = (COLLATE.get(lang) if isinstance(lang, str) else None) or COLLATE['cs']
    s = lower(term)
    parts = []
    cl = clusters(s)
    i = 0
    while i < len(cl):
        c = cl[i]
        if c == 'c' and i + 1 < len(cl) and cl[i + 1] == 'h':
            c = 'ch'
            i += 1
        idx = order.index(c) if c in order else -1
        if idx < 0:
            b = base_of(c)
            idx = order.index(b) if b in order else -1
        if idx < 0:
            cp = ord(c[0])
            parts.append('A' + c if cp < 128 else 'Z' + c)
        else:
            parts.append(chr(97 + idx // 26) + chr(97 + idx % 26))
        i += 1
    return ''.join(parts) + '|' + s


def compare_terms(a, b, lang=None):
    return js_cmp(collation_key(a, lang), collation_key(b, lang))


# ---------------------------------------------------------------- bytes to text

BYTE_TABLES = {}


def byte_table(enc):
    if enc in BYTE_TABLES:
        return BYTE_TABLES[enc]
    chars = list(text_decode(enc, bytes(range(128, 256))))
    table = {}
    for i, ch in enumerate(chars):
        if ch != '\ufffd':
            table[ch] = 128 + i
    BYTE_TABLES[enc] = table
    return table


def letter_score(text):
    good = bad = 0
    for ch in text:
        if ch in 'ěščřžýáíéůúťďňľĺŕôäĚŠČŘŽÝÁÍÉŮÚŤĎŇĽĹŔÔÄ':
            good += 1
        elif ch in 'ÃÂÅÄ\u0102\u0139\u0164\u00c2' or ch == '\ufffd' or '\u0080' <= ch <= '\u009f':
            bad += 1
    return good - 3 * bad


# Bytes from a file: byte order marks, UTF-16 (Excel "Unicode text"), UTF-8,
# then the two Windows code pages a Czech or Slovak spreadsheet is likely to use.
def decode_bytes(data):
    b = bytes(data)
    if b[:3] == b'\xef\xbb\xbf':
        return {'text': text_decode('utf-8', b[3:]), 'encoding': 'UTF-8 with BOM'}
    if b[:2] == b'\xff\xfe':
        return {'text': text_decode('utf-16le', b[2:]), 'encoding': 'UTF-16 (Excel Unicode text)'}
    if b[:2] == b'\xfe\xff':
        return {'text': text_decode('utf-16be', b[2:]), 'encoding': 'UTF-16 big-endian'}
    zeros_odd = 0
    for i in range(1, min(len(b), 400), 2):
        if b[i] == 0:
            zeros_odd += 1
    if len(b) > 8 and zeros_odd > min(len(b), 400) / 4:
        return {'text': text_decode('utf-16le', b), 'encoding': 'UTF-16 (no byte order mark)'}
    try:
        return {'text': text_decode('utf-8', b, fatal=True), 'encoding': 'UTF-8'}
    except UnicodeDecodeError:
        a = text_decode('windows-1250', b)
        w = text_decode('windows-1252', b)
        if letter_score(a) >= letter_score(w):
            return {'text': a, 'encoding': 'Windows-1250 (Central European)'}
        return {'text': w, 'encoding': 'Windows-1252 (Western)'}


_MOJIBAKE = jsre('[ÃÄÅĂĹ][\\u0080-\\u02ff\\u2010-\\u203a]')


# Text that was UTF-8 but got read as a Windows code page ("dÄ›kuji").
def repair_mojibake(text):
    if not _MOJIBAKE.search(text):
        return {'text': text, 'repaired': False}
    for enc in ('windows-1252', 'windows-1250'):
        table = byte_table(enc)
        out = bytearray()
        ok = True
        for ch in text:
            cp = ord(ch)
            if cp < 128:
                out.append(cp)
            elif ch in table:
                out.append(table[ch])
            elif cp < 256:
                out.append(cp)
            else:
                ok = False
                break
        if not ok:
            continue
        try:
            fixed = text_decode('utf-8', bytes(out), fatal=True)
            if letter_score(fixed) > letter_score(text):
                return {'text': fixed, 'repaired': True}
        except UnicodeDecodeError:
            pass  # not that code page
    return {'text': text, 'repaired': False}


# ---------------------------------------------------------------- HTML and tidying

ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': ' ', 'ndash': '\u2013', 'mdash': '\u2014', 'hellip': '\u2026', 'laquo': '\u00ab', 'raquo': '\u00bb', 'bdquo': '\u201e', 'ldquo': '\u201c', 'rdquo': '\u201d', 'lsquo': '\u2018', 'rsquo': '\u2019'}
_ENTITY = jsre(r'&(#x[0-9a-f]+|#\d+|[a-z]+);', 'gi')


def decode_entities(s):
    def rep(m):
        e = m.group(1)
        if e[0] == '#':
            cp = int(e[2:], 16) if e[1] in 'xX' else int(e[1:], 10)
            return chr(cp) if 0 < cp < 0x110000 else m.group(0)
        key = e.lower()
        v = ENTITIES.get(key)
        return m.group(0) if v is None else v
    return _join_surrogates(_ENTITY.sub(rep, s))


_SOUND = jsre(r'\[sound:[^\]]*\]', 'gi')
_BREAK_TAG = jsre(r'<\s*(br|\/div|\/p|\/li)\s*\/?\s*>', 'gi')
_TAG = jsre(r'<[^>]*>')
_PRIVATE_USE = jsre('[\\ue000-\\uf8ff]')
_ZERO_WIDTH = jsre('[\\u200b-\\u200f\\ufeff]')
_SEMI_RUN = jsre(r'\s*;\s*(;\s*)+')
_SEMI_EDGES = jsre(r'^[;\s]+|[;\s]+$')


# Anki and Pleco fields: HTML, [sound:] tags, private-use formatting characters.
def clean_field(s):
    t = '' if s is None or s is UNDEF else js_str(s)
    t = _SOUND.sub(' ', t)
    t = _BREAK_TAG.sub('; ', t)
    t = _TAG.sub(' ', t)
    t = decode_entities(t)
    t = _PRIVATE_USE.sub(' ', t)
    t = _ZERO_WIDTH.sub('', t)
    t = squash(t)
    t = _SEMI_EDGES.sub('', _SEMI_RUN.sub('; ', t))
    return t


# ---------------------------------------------------------------- delimited text

def parse_delimited(text, delim, quotes=None):
    use_quotes = quotes is not False
    rows = []
    row, field, in_q, line, row_line, quoted_start = [], [], False, 1, 1, 0
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if in_q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field.append('"')
                    i += 1
                else:
                    in_q = False
                i += 1
                continue
            if c == '\n':
                line += 1
            if c != '\r':
                field.append(c)
            i += 1
            continue
        if use_quotes and c == '"' and js_trim(''.join(field)) == '':
            in_q = True
            field = []
            quoted_start = line
            i += 1
            continue
        if c == delim:
            row.append(''.join(field))
            field = []
            i += 1
            continue
        if c == '\r':
            i += 1
            continue
        if c == '\n':
            row.append(''.join(field))
            rows.append({'line': row_line, 'cells': row})
            row, field = [], []
            line += 1
            row_line = line
            i += 1
            continue
        field.append(c)
        i += 1
    if in_q:
        return {'rows': parse_delimited(text, delim, False)['rows'], 'unclosed': quoted_start}
    if field or row:
        row.append(''.join(field))
        rows.append({'line': row_line, 'cells': row})
    return {'rows': rows, 'unclosed': 0}


def count_outside(line, d):
    n, q = 0, False
    for c in line:
        if c == '"':
            q = not q
        elif c == d and not q:
            n += 1
    return n


def sniff_delimiter(text):
    lines = [ln for ln in text.split('\n') if js_trim(ln) and not ln.startswith('#') and not ln.startswith('//')][:40]
    if not lines:
        return None
    best, best_score = None, 0
    for d in ('\t', ';', ',', '|'):
        counts = [count_outside(ln, d) for ln in lines]
        with_any = [c for c in counts if c > 0]
        if not with_any:
            continue
        freq = {}
        for c in with_any:
            freq[c] = freq.get(c, 0) + 1
        mode = max(freq.values())
        score = (len(with_any) / len(lines)) * (mode / len(with_any)) * (1.3 if d == '\t' else 1.1 if d == ';' else 1)
        if score > best_score:
            best_score = score
            best = d
    return best if best_score >= 0.45 else None


# ---------------------------------------------------------------- pinyin

SYLLABLES = set('a ai an ang ao ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu ca cai can cang cao ce cen ceng cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo ci cong cou cu cuan cui cun cuo da dai dan dang dao de dei den deng di dia dian diao die ding diu dong dou du duan dui dun duo e ei en eng er fa fan fang fei fen feng fo fou fu ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo ha hai han hang hao he hei hen heng hm hng hong hou hu hua huai huan huang hui hun huo ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun ka kai kan kang kao ke kei ken keng kong kou ku kua kuai kuan kuang kui kun kuo la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lü lüe m ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu n na nai nan nang nao ne nei nen neng ng ni nian niang niao nie nin ning niu nong nou nu nuan nun nuo nü nüe o ou pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun ran rang rao re ren reng ri rong rou ru rua ruan rui run ruo sa sai san sang sao se sen seng sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo si song sou su suan sui sun suo ta tai tan tang tao te tei teng ti tian tiao tie ting tong tou tu tuan tui tun tuo wa wai wan wang wei wen weng wo wu xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun za zai zan zang zao ze zei zen zeng zha zhai zhan zhang zhao zhe zhei zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo zi zong zou zu zuan zui zun zuo'.split(' '))
TONE_MARKS = {'\u0304': 1, '\u0301': 2, '\u030c': 3, '\u0300': 4}
TONE_CHAR = {1: '\u0304', 2: '\u0301', 3: '\u030c', 4: '\u0300'}


def valid_base(base):
    if base in SYLLABLES:
        return True
    return len(base) > 1 and base.endswith('r') and base != 'er' and base[:-1] in SYLLABLES


# One written syllable to {base, tone}: tone 1-4, 5 for neutral, null if not marked.
def split_tone(sub):
    tone, marks = None, 0
    base = ''
    for ch in unicodedata.normalize('NFD', nfc(sub)):
        if TONE_MARKS.get(ch):
            tone = TONE_MARKS[ch]
            marks += 1
        else:
            base += ch
    base = unicodedata.normalize('NFC', base)
    return {'base': base, 'tone': tone, 'marks': marks}


_APOSTROPHES = jsre('[\\u2019\\u2018`]')


def prep_pinyin(s):
    return _APOSTROPHES.sub("'", nfc(s).lower().replace('u:', 'ü').replace('v', 'ü'))


_AOE_START = jsre(r'^[aoe]')


def segment_chunk(chunk):
    chars = list(chunk)
    n = len(chars)
    best = [None] * (n + 1)
    best[0] = {'cost': 0, 'prev': -1}
    for i in range(n):
        if not best[i]:
            continue
        for j in range(i + 1, min(n, i + 8) + 1):
            sub = ''.join(chars[i:j])
            info = split_tone(sub)
            if info['marks'] > 1 or not valid_base(info['base']):
                continue
            cost = best[i]['cost'] + 1 + (1 if i > 0 and _AOE_START.search(info['base']) else 0)
            if not best[j] or cost < best[j]['cost']:
                best[j] = {'cost': cost, 'prev': i}
    if not best[n]:
        return None
    cuts = []
    j = n
    while j > 0:
        cuts.insert(0, (best[j]['prev'], j))
        j = best[j]['prev']
    return [''.join(chars[a:b]) for a, b in cuts]


_PINYIN_WORD_SPLIT = jsre(r'[\s,;.!?·\-–]+')
_PINYIN_CHUNK = jsre(r'([^0-9]+)([0-5]?)')


# Pinyin in any of the forms people type: nǐ hǎo, ni3hao3, nihao, Bei3jing1, lü4 / lv4 / lu:4, yidianr.
def parse_pinyin(text):
    raw = js_str(text) if js_truthy(text) else ''
    caps = []
    s = prep_pinyin(raw)
    syllables = []
    bad = []
    words = [w for w in _PINYIN_WORD_SPLIT.split(s) if w]
    raw_words = [w for w in _PINYIN_WORD_SPLIT.split(nfc(raw)) if w]
    for wi, word in enumerate(words):
        rw = raw_words[wi] if wi < len(raw_words) else ''
        pieces = [p for p in word.split("'") if p]
        first = True
        for piece in pieces:
            for m in _PINYIN_CHUNK.finditer(piece):
                letters = m.group(1)
                digit = m.group(2)
                prev_sy = syllables[-1] if syllables else None
                if letters == 'r' and prev_sy and prev_sy['word'] == wi and valid_base(prev_sy['base'] + 'r'):
                    prev_sy['base'] += 'r'
                    continue
                segs = segment_chunk(letters)
                if not segs:
                    bad.append(letters)
                    continue
                for k, seg in enumerate(segs):
                    info = split_tone(seg)
                    tone = info['tone']
                    if k == len(segs) - 1 and digit != '':
                        tone = 5 if digit in ('0', '5') else int(digit)
                    syllables.append({'base': info['base'], 'tone': tone, 'word': wi, 'start': first})
                    first = False
        caps.append(bool(rw) and unicodedata.category(rw[0]) == 'Lu')
    for sy in syllables:
        sy['cap'] = caps[sy['word']] and sy['start']
    return {'syllables': syllables, 'bad': bad, 'ok': len(bad) == 0 and len(syllables) > 0}


_NOT_PINYIN_CHAR = jsre(r"[^a-zA-Z0-9\s'’:üÜāáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜĀÁǍÀĒÉĚÈĪÍǏÌŌÓǑÒŪÚǓÙ\-]")
_DIGIT = jsre(r'\d')


def looks_like_pinyin(text):
    t = squash(text)
    if not t or _NOT_PINYIN_CHAR.search(t):
        return False
    p = parse_pinyin(t)
    if not p['ok']:
        return False
    toned = len([x for x in p['syllables'] if x['tone']])
    return toned > 0 or bool(_DIGIT.search(t))


def mark_vowel_index(base):
    stem = base[:-1] if len(base) > 1 and base.endswith('r') and base != 'er' and base not in SYLLABLES else base
    ch = list(stem)
    i = ch.index('a') if 'a' in ch else -1
    if i < 0:
        i = ch.index('e') if 'e' in ch else -1
    if i < 0 and 'ou' in stem:
        i = ch.index('o') if 'o' in ch else -1
    if i < 0:
        for k in range(len(ch) - 1, -1, -1):
            if ch[k] in 'iouü':
                i = k
                break
    if i < 0:
        for k in range(len(ch) - 1, -1, -1):
            if ch[k] in 'mn':
                i = k
                break
    return i


def syllable_with_mark(base, tone):
    ch = list(base)
    if isinstance(tone, (int, float)) and not isinstance(tone, bool) and 1 <= tone <= 4:
        i = mark_vowel_index(base)
        if i >= 0:
            ch[i] = unicodedata.normalize('NFC', ch[i] + TONE_CHAR[tone])
    return ''.join(ch)


_APOSTROPHE_BEFORE = jsre(r'^[aoeāáǎàēéěèōóǒò]')


def join_syllables(syllables, render):
    words = []
    for idx, sy in enumerate(syllables):
        piece = render(sy)
        if sy['cap']:
            piece = piece[:1].upper() + piece[1:]
        if not words or sy['word'] != syllables[idx - 1]['word']:
            words.append(piece)
        else:
            words[-1] += ("'" if _APOSTROPHE_BEFORE.search(piece) else '') + piece
    return ' '.join(words)


def pinyin_marks(text):
    p = parse_pinyin(text)
    if not p['ok']:
        return nfc(text)
    return join_syllables(p['syllables'], lambda sy: syllable_with_mark(sy['base'], sy['tone']))


def pinyin_numbers(text):
    p = parse_pinyin(text)
    if not p['ok']:
        return nfc(text)
    return ' '.join((sy['base'][:1].upper() + sy['base'][1:] if sy['cap'] else sy['base'])
                    + (js_str(sy['tone']) if sy['tone'] else '') for sy in p['syllables'])


# ---------------------------------------------------------------- languages

CS_ONLY, SK_ONLY, SHARED = 'ěřůĚŘŮ', 'äôľĺŕÄÔĽĹŔ', 'áčďéíňóšťúýžÁČĎÉÍŇÓŠŤÚÝŽ'
CJK = jsre('[\\u3400-\\u4dbf\\u4e00-\\u9fff\\uf900-\\ufaff]')
CJK_G = CJK
LANGS = {
    'cs': {'name': 'Czech', 'names': ['czech', 'cestina', 'cesky', 'cz', 'cs', 'cesky jazyk']},
    'sk': {'name': 'Slovak', 'names': ['slovak', 'slovencina', 'slovensky', 'sk', 'slovenstina']},
    'zh': {'name': 'Mandarin', 'names': ['chinese', 'chinese (simplified)', 'chinese (traditional)', 'mandarin', 'hanzi', 'characters', 'simplified', 'traditional', 'zhongwen', 'zh', '中文', '汉字', 'cinstina']},
    'en': {'name': 'English', 'names': ['english', 'anglicky', 'anglictina', 'en', 'anglictina/english']},
    'de': {'name': 'German', 'names': ['german', 'deutsch', 'nemecky', 'nemcina', 'de']},
    'fr': {'name': 'French', 'names': ['french', 'francais', 'francouzsky', 'fr']},
    'es': {'name': 'Spanish', 'names': ['spanish', 'espanol', 'spanelsky', 'es']},
    'it': {'name': 'Italian', 'names': ['italian', 'italiano', 'it']},
    'pl': {'name': 'Polish', 'names': ['polish', 'polski', 'polsky', 'pl']},
    'ru': {'name': 'Russian', 'names': ['russian', 'rusky', 'ru']},
    'uk': {'name': 'Ukrainian', 'names': ['ukrainian', 'uk']},
    'hu': {'name': 'Hungarian', 'names': ['hungarian', 'magyar', 'madarsky', 'hu']},
    'pt': {'name': 'Portuguese', 'names': ['portuguese', 'portugues', 'pt']},
    'ja': {'name': 'Japanese', 'names': ['japanese', 'ja']},
    'xx': {'name': 'Other', 'names': []}
}


def lang_name(code):
    return ((LANGS.get(code) if isinstance(code, str) else None) or LANGS['xx'])['name']


_LANG_NAME_STRIP = jsre('[^a-z()/ \\u4e00-\\u9fff]')


def lang_from_name(name):
    raw = lower(strip_marks(squash(name)))
    k = js_trim(_LANG_NAME_STRIP.sub('', raw))
    for code in LANGS:
        if k in LANGS[code]['names']:
            return code
    # Codes with a region: zh-CN, zh_Hans, cs-CZ, sk-SK.
    m = re.match(r'^([a-z]{2})[-_][a-z]{2,4}$', js_trim(raw))
    if m and m.group(1) in LANGS and m.group(1) != 'xx':
        return m.group(1)
    return None


def letter_signals(text):
    t = nfc(text)
    cs = sk = shared = cjk = 0
    for ch in t:
        if ch in CS_ONLY:
            cs += 1
        elif ch in SK_ONLY:
            sk += 1
        elif ch in SHARED:
            shared += 1
        elif CJK.search(ch):
            cjk += 1
    return {'cs': cs, 'sk': sk, 'shared': shared, 'cjk': cjk}


def guess_lang(text):
    s = letter_signals(text)
    if s['cjk']:
        return 'zh'
    if s['cs'] and not s['sk']:
        return 'cs'
    if s['sk'] and not s['cs']:
        return 'sk'
    if s['cs'] and s['sk']:
        return 'cs' if s['cs'] >= s['sk'] else 'sk'
    return None


EN_WORDS = set('the a an to of and or in on at for with is are be it this that you your my his her we they i me not do does have has go come what where when who how why which there here very good bad big small new old day time year one two three please thank thanks hello goodbye yes no man woman child water food house work'.split(' '))
_EN_SPLIT = jsre(r"[^a-z']+")


def english_score(text):
    t = lower(strip_marks(text))
    if not t or CJK.search(js_str(text)):
        return 0
    sig = letter_signals(text)
    if sig['cs'] or sig['sk'] or sig['shared']:
        return 0
    words = [w for w in _EN_SPLIT.split(t) if w]
    if not words:
        return 0
    hits = len([w for w in words if w in EN_WORDS])
    return 0.4 + 0.6 * hits / len(words)


def target_score(text):
    s = letter_signals(text)
    return 3 if s['cjk'] else (s['cs'] + s['sk']) * 1.5 + s['shared']


# ---------------------------------------------------------------- reading sources

PINYIN_ONLY = 'āēīōūǖǎǐǒǔǚàèìòùǜĀĒĪŌŪǍǏǑǓÀÈÌÒÙ'


def has_pinyin_only_marks(t):
    for ch in nfc(t):
        if ch in PINYIN_ONLY:
            return True
    return False


GRAMMAR = {'m', 'f', 'n', 'ž', 's', 'mn', 'pl', 'sg', 'pf', 'impf', 'dok', 'nedok', 'adj', 'adv', 'v', 'vb', 'prep', 'pron', 'conj', 'num', 'interj', 'živ', 'neživ', 'anim', 'inanim', 'perf', 'imperf', 'noun', 'verb', 'pomn', 'mask', 'fem', 'neut'}
_GRAMMAR_TOKEN_SPLIT = jsre(r'[\s,;/]+')
_TRAILING_DOTS = jsre(r'\.+$')


def is_grammar_list(inner):
    toks = [x for x in (_TRAILING_DOTS.sub('', t, count=1) for t in _GRAMMAR_TOKEN_SPLIT.split(lower(inner))) if x]
    return 0 < len(toks) <= 4 and all(t in GRAMMAR for t in toks)


_GRAMMAR_BRACKETS = jsre(r'^(.*\S)\s*[([]([^()[\]]{1,24})[)\]]\s*$')
_GRAMMAR_COMMA = jsre(r'^(.*\S),\s*([a-zžA-Z. ]{1,14}\.)$')
_TRAILING_SEP = jsre(r'[,;]\s*$')


# "kniha (f.)", "dělat [impf]", "hrad, m." -> term plus grammar note
def split_grammar(term):
    t = squash(term)
    notes = []
    for _guard in range(3):
        m = _GRAMMAR_BRACKETS.search(t)
        if m and is_grammar_list(m.group(2)):
            notes.insert(0, squash(m.group(2)))
            t = _TRAILING_SEP.sub('', m.group(1), count=1)
            continue
        m = _GRAMMAR_COMMA.search(t)
        if m and is_grammar_list(m.group(2)):
            notes.insert(0, squash(m.group(2)))
            t = m.group(1)
            continue
        break
    return {'term': t, 'grammar': '; '.join(notes)}


HEADER_ROLES = [
    ['reading', ['pinyin', 'reading', 'pronunciation', 'romanisation', 'romanization', 'vyslovnost', 'transcription', 'zhuyin', '拼音', 'výslovnost', 'pinyin with tones', 'pinyin (tone numbers)']],
    ['meaning', ['meaning', 'definition', 'definitions', 'translation', 'back', 'preklad', 'vyznam', 'gloss', 'answer', 'definice', '意思', '释义', '英文', '翻译', '解释', 'english meaning', 'meaning in english', 'english translation']],
    ['notes', ['notes', 'note', 'example', 'examples', 'sentence', 'comment', 'comments', 'poznamka', 'poznamky', 'priklad', 'grammar', 'gender', 'info', 'context', 'usage', 'extra', 'hint']],
    ['tags', ['tags', 'tag', 'lesson', 'lekce', 'topic', 'tema', 'category', 'kategorie', 'unit', 'chapter', 'deck', 'set', 'list', 'group', 'skupina', 'week', 'kapitola']],
    ['term', ['term', 'word', 'front', 'slovo', 'vyraz', 'phrase', 'fraze', 'question', 'target', 'foreign', 'vocab', 'vocabulary', 'headword', 'slovicko', 'slovicka', 'simplified', '生词', '词语', '单词', '词汇']],
    ['lang', ['language', 'lang', 'jazyk']],
    ['ignore', ['id', 'guid', 'date', 'added', 'date added', 'created', 'last reviewed', 'last seen', '#', 'no', 'no.', 'number', 'cislo', 'score', 'stars', 'starred', 'status', 'due', 'interval', 'ease', 'reps', 'lapses', 'source', 'datum', 'pridano']]
]
_UNDERSCORES = jsre(r'[_*]+')
_PAREN_TAIL = jsre(r'\s*\(.*\)\s*$')


def header_role(cell):
    k = js_trim(_PAREN_TAIL.sub('', _UNDERSCORES.sub(' ', lower(strip_marks(squash(cell)))), count=1))
    if not k:
        return None
    for role, names in HEADER_ROLES:
        if k in names or lower(squash(cell)) in names:
            return {'role': role}
    # "Czech word", "English meaning", "Slovak phrase"
    parts = k.split()
    if len(parts) == 2:
        pl = lang_from_name(parts[0])
        if pl and pl != 'en' and parts[1] in ('word', 'words', 'term', 'phrase', 'vocab'):
            return {'role': 'term', 'lang': pl}
        if pl == 'en' and parts[1] in ('meaning', 'translation', 'definition', 'word', 'gloss'):
            return {'role': 'meaning', 'lang': 'en'}
    lang = lang_from_name(k) or lang_from_name(lower(squash(cell)))
    if lang == 'en':
        return {'role': 'meaning', 'lang': 'en'}
    if lang:
        return {'role': 'term', 'lang': lang}
    return None


def column_stats(rows, col):
    n = cjk = pin = tgt = 0
    eng = 0
    length = 0
    distinct = set()
    for r in rows:
        v = squash((r[col] if col < len(r) else None) or '')
        if not v:
            continue
        n += 1
        length += js_len(v)
        distinct.add(v)
        if CJK.search(v):
            cjk += 1
        elif looks_like_pinyin(v):
            pin += 1
        tgt += 1 if target_score(v) > 0 else 0
        eng += english_score(v)
    return {'n': n, 'cjk': cjk / n if n else 0, 'pin': pin / n if n else 0, 'tgt': tgt / n if n else 0,
            'eng': eng / n if n else 0, 'len': length / n if n else 0, 'distinct': len(distinct) / n if n else 1}


# Decide what each column holds, from its header if it has one, otherwise from what is in it.
def map_columns(header, rows, width):
    roles = [{'role': 'ignore', 'lang': None, 'from': 'content'} for _ in range(width)]
    if header is not None:
        for i, h in enumerate(header):
            r = header_role(h)
            if r and i < width:
                roles[i] = {'role': r['role'], 'lang': r.get('lang') or None, 'from': 'header'}
        terms = [r for r in roles if r['role'] == 'term']
        if len(terms) > 1:
            # Two language columns, e.g. "Czech" and "Chinese": keep the first, the rest become notes.
            for r in terms[1:]:
                r['role'] = 'notes'
    stats = [column_stats(rows, c) for c in range(width)]

    def free(c):
        return roles[c]['role'] == 'ignore' and roles[c]['from'] != 'header' and stats[c]['n'] > 0

    def pick(fn, minimum):
        best, score = -1, minimum
        for c in range(width):
            if free(c) and fn(stats[c]) > score:
                score = fn(stats[c])
                best = c
        return best

    if not any(r['role'] == 'term' for r in roles):
        c = pick(lambda s: s['cjk'], 0.5)
        if c >= 0:
            roles[c] = {'role': 'term', 'lang': 'zh', 'from': 'content'}
    if not any(r['role'] == 'reading' for r in roles):
        c = pick(lambda s: s['pin'], 0.5)
        if c >= 0:
            roles[c] = {'role': 'reading', 'lang': None, 'from': 'content'}
    if not any(r['role'] == 'term' for r in roles):
        c = pick(lambda s: s['tgt'] - s['eng'] * 0.5, 0.15)
        if c < 0:
            for k in range(width):
                if free(k):
                    c = k
                    break
        if c >= 0:
            roles[c] = {'role': 'term', 'lang': None, 'from': 'content'}
    if not any(r['role'] == 'meaning' for r in roles):
        c = pick(lambda s: s['eng'] + 0.01, 0.05)
        if c < 0:
            for k in range(width):
                if free(k):
                    c = k
                    break
        if c >= 0:
            roles[c] = {'role': 'meaning', 'lang': None, 'from': 'content'}
    if not any(r['role'] == 'tags' for r in roles):
        for c in range(width):
            if free(c) and len(rows) >= 5 and stats[c]['distinct'] <= 0.3 and stats[c]['len'] <= 30:
                roles[c] = {'role': 'tags', 'lang': None, 'from': 'content'}
                break
    for c in range(width):
        if free(c):
            roles[c] = {'role': 'notes', 'lang': None, 'from': 'content'}
    # A list written English first ("Thursday, čtvrtek"): swap the word and meaning columns.
    swapped = False
    ti = next((i for i, r in enumerate(roles) if r['role'] == 'term'), -1)
    mi = next((i for i, r in enumerate(roles) if r['role'] == 'meaning'), -1)
    if ti >= 0 and mi >= 0 and roles[ti]['from'] == 'content' and roles[mi]['from'] == 'content':
        st, sm = stats[ti], stats[mi]
        t_score, m_score = st['cjk'] * 3 + st['tgt'] - st['eng'], sm['cjk'] * 3 + sm['tgt'] - sm['eng']
        if m_score > t_score + 0.2:
            roles[ti], roles[mi] = roles[mi], roles[ti]
            if sm['cjk'] >= 0.5:
                roles[mi]['lang'] = 'zh'
            swapped = True
    return {'roles': roles, 'swapped': swapped}


def is_header_row(cells):
    hits = len([c for c in cells if header_role(c)])
    return hits >= 1 and hits >= min(2, len([c for c in cells if squash(c)]))


def _cell(cells, i):
    # cells[i] || '' where i may be undefined or past the end.
    if i is None or not isinstance(i, int) or i < 0 or i >= len(cells):
        return ''
    return cells[i] or ''


def entries_from_table(rows, opts=None):
    # rows: [{line, cells}]
    problems = []
    data = [r for r in rows if any(squash(c) for c in r['cells'])]
    if not data:
        return {'entries': [], 'problems': problems, 'columns': [], 'swapped': False, 'header': None, 'joined': 0}
    header = None
    if is_header_row(data[0]['cells']):
        header = data.pop(0)['cells']
    width = max([len(header) if header is not None else 0] + [len(r['cells']) for r in data])
    clean_rows = [[clean_field(c) for c in r['cells']] for r in data]
    mapped = map_columns(header, clean_rows, width)
    if opts and js_truthy(opts.get('roles')):
        mapped = {'roles': [dict({'from': 'you'}, **r) for r in opts['roles']], 'swapped': False}
    roles = mapped['roles']

    def idx(role):
        return [i for i, r in enumerate(roles) if r.get('role') == role]

    ti = (idx('term') or [None])[0]
    mi = (idx('meaning') or [None])[0]
    ri = (idx('reading') or [None])[0]
    li = (idx('lang') or [None])[0]
    two_cols = header is None and width >= 3 and ti == 0 and mi == 1 and bool(opts) and js_truthy(opts.get('joinExtra'))
    entries = []
    joined = 0
    for k, r in enumerate(data):
        cells = clean_rows[k]
        term = '' if ti is None else _cell(cells, ti)
        meaning = '' if mi is None else _cell(cells, mi)
        if two_cols and len(cells) > 2:
            meaning = ', '.join(x for x in cells[1:] if x)
        if header is not None and opts and js_truthy(opts.get('joinExtra')) and mi == len(header) - 1 and len(cells) > len(header) and any(cells[len(header):]):
            # An unquoted comma split the meaning: "to do, to make" became two cells.
            meaning = ', '.join(x for x in cells[mi:] if x)
            joined += 1
        reading = '' if ri is None else _cell(cells, ri)
        notes = '; '.join(x for x in (cells[i] if i < len(cells) else None for i in idx('notes')) if x)
        # A lesson column holding bare numbers ("Lekce: 4") becomes "Lekce 4".
        tags = [(squash(header[i]) + ' ' + t if re.match(r'^\d{1,3}$', t) and header and i < len(header) and squash(header[i]) else t)
                for i in idx('tags') for t in split_tags(cells[i] if i < len(cells) else None)]
        lang = (li is not None and lang_from_name(_cell(cells, li))) or (ti is not None and roles[ti].get('lang')) or None
        if not term and not meaning:
            continue
        if not term:
            problems.append({'line': r['line'], 'reason': 'No word in the word column', 'text': ' | '.join(r['cells'])})
            continue
        if not meaning:
            problems.append({'line': r['line'], 'reason': 'No meaning given for "' + term + '"', 'text': ' | '.join(r['cells'])})
            continue
        entries.append({'term': term, 'meaning': meaning, 'reading': reading, 'notes': notes, 'tags': tags, 'lang': lang, 'line': r['line']})
    columns = [_clean({'index': i, 'header': squash((header[i] if i < len(header) else None) or '') if header is not None else '',
                       'role': r.get('role', UNDEF), 'lang': r.get('lang', UNDEF), 'from': r.get('from', UNDEF)})
               for i, r in enumerate(roles[:max(len(header), 1) if header is not None else width])]
    return {'entries': entries, 'problems': problems, 'columns': columns, 'swapped': mapped['swapped'], 'header': header, 'joined': joined}


_TAG_SPLIT = jsre(r'\s*[,;]\s*')
_HASH_START = jsre(r'^#')


def split_tags(s):
    return [x for x in (js_trim(_HASH_START.sub('', t, count=1)) for t in _TAG_SPLIT.split(squash(s or ''))) if x]


_ANKI_META = jsre(r'^#([a-z ]+):(.*)$', 'i')
_CR_END = jsre(r'\r$')
_ANKI_HTML = jsre(r'<[a-z/][^>]*>|&[a-z]+;|\[sound:', 'i')
_WS_RUN = jsre(r'\s+')


def read_anki(text):
    lines = text.split('\n')
    meta = {}
    start = 0
    while start < len(lines) and lines[start].startswith('#'):
        m = _ANKI_META.search(_CR_END.sub('', lines[start], count=1))
        if m:
            meta[js_trim(m.group(1)).lower()] = js_trim(m.group(2))
        start += 1
    sep_names = {'tab': '\t', 'comma': ',', 'semicolon': ';', 'pipe': '|', 'space': ' ', 'colon': ':'}
    sep_raw = meta.get('separator') or 'tab'
    sep = sep_names.get(sep_raw.lower()) or sep_raw[:1] or '\t'
    body = '\n'.join(lines[start:])
    parsed = parse_delimited(body, sep)

    def col(k):
        return js_parse_int(meta[k]) - 1 if meta.get(k) else -1

    special = {'tags': col('tags column'), 'notetype': col('notetype column'), 'deck': col('deck column'), 'guid': col('guid column')}
    skip = {i for i in special.values() if i >= 0}
    entries, problems = [], []
    html = 0
    deck_tag = meta['deck'].split('::')[-1] if meta.get('deck') else ''
    deck_lang = lang_from_name(meta['deck'].split('::')[0]) if meta.get('deck') else None
    fields_per_row = [[c for i, c in enumerate(r['cells']) if i not in skip] for r in parsed['rows']]
    # Pick a reading column if one of the extra fields is pinyin on most rows.
    reading_idx = -1
    width = max([0] + [len(f) for f in fields_per_row])
    for c in range(2, width):
        vals = [v for v in (clean_field(_cell(f, c)) for f in fields_per_row) if v]
        if vals and len([v for v in vals if looks_like_pinyin(v)]) / len(vals) >= 0.6:
            reading_idx = c
            break
    if reading_idx < 0 and width >= 2:
        vals = [v for v in (clean_field(_cell(f, 1)) for f in fields_per_row) if v]
        if vals and len([v for v in vals if looks_like_pinyin(v)]) / len(vals) >= 0.6 and width >= 3:
            reading_idx = 1

    def raw_cell(cells, i):
        return cells[i] if isinstance(i, int) and 0 <= i < len(cells) else None

    for k, r in enumerate(parsed['rows']):
        f = fields_per_row[k]
        if not any(squash(c) for c in f):
            continue
        if any(_ANKI_HTML.search(c) for c in f):
            html += 1
        clean = [clean_field(c) for c in f]
        term = clean[0] if clean else ''
        rest = clean[1:]
        reading = ''
        if reading_idx >= 1:
            reading = _cell(clean, reading_idx)
            rest = [x for i, x in enumerate(clean) if i != 0 and i != reading_idx]
        meaning = rest[0] if rest else ''
        notes = '; '.join(x for x in rest[1:] if x)
        tags = []
        if special['tags'] >= 0:
            tags.extend(t.replace('_', ' ').split('::')[-1] for t in _WS_RUN.split(squash(raw_cell(r['cells'], special['tags']) or '')) if t)
        lang = deck_lang
        if special['deck'] >= 0:
            d = squash(raw_cell(r['cells'], special['deck']) or '')
            if d:
                tags.append(d.split('::')[-1])
                lang = lang_from_name(d.split('::')[0]) or lang
        elif deck_tag:
            tags.append(deck_tag)
        if not term:
            problems.append({'line': start + r['line'], 'reason': 'Empty front field', 'text': ' | '.join(f)})
            continue
        if not meaning:
            problems.append({'line': start + r['line'], 'reason': 'Empty back field for "' + term + '"', 'text': ' | '.join(f)})
            continue
        entries.append({'term': term, 'meaning': meaning, 'reading': reading, 'notes': notes, 'tags': list(dict.fromkeys(tags)), 'lang': lang, 'line': start + r['line']})
    return {'entries': entries, 'problems': problems, 'html': html, 'meta': meta}


_LEADING_SLASHES = jsre(r'^\/+')
_PLECO_HEAD = jsre(r'^([^[\]]+)\[([^[\]]+)\]$')


def read_pleco(text):
    entries, problems = [], []
    tag, trad = '', 0
    for i, raw in enumerate(text.split('\n')):
        line = _CR_END.sub('', raw, count=1)
        if not js_trim(line):
            continue
        if line.startswith('//'):
            tag = squash(_LEADING_SLASHES.sub('', line, count=1).split('/')[-1])
            continue
        f = line.split('\t')
        if len(f) < 2:
            problems.append({'line': i + 1, 'reason': 'Expected headword, pinyin and definition separated by tabs', 'text': line})
            continue
        head = squash(f[0])
        m = _PLECO_HEAD.search(head)
        notes = ''
        if m:
            head = js_trim(m.group(1))
            if js_trim(m.group(2)) != head:
                notes = 'Traditional: ' + js_trim(m.group(2))
                trad += 1
        reading = squash(f[1])
        meaning = clean_field(' '.join(f[2:]))
        if not meaning:
            problems.append({'line': i + 1, 'reason': 'No definition for ' + head, 'text': line})
            continue
        entries.append({'term': head, 'reading': reading, 'meaning': meaning, 'notes': notes, 'tags': [tag] if tag else [], 'lang': 'zh', 'line': i + 1})
    return {'entries': entries, 'problems': problems, 'trad': trad}


# Pleco's XML flashcard export: <plecoflash><cards><card><entry><headword charset="sc">...</headword>
# <pron type="hypy">ni3hao3</pron><defn>...</defn></entry><catassign category="HSK 1"/></card>
def read_pleco_xml(text):
    entries, problems = [], []
    n = trad = 0
    for m in re.finditer(r'<card\b[^>]*>([\s\S]*?)</card>', text):
        n += 1
        inner = m.group(1)
        sc = tc = ''
        for h in re.finditer(r'<headword\b([^>]*)>([\s\S]*?)</headword>', inner):
            cs = re.search(r'charset="([^"]*)"', h.group(1))
            v = squash(xml_text(h.group(2)))
            if cs and cs.group(1) == 'tc':
                if not tc:
                    tc = v
            elif not sc:
                sc = v
        pm = re.search(r'<pron\b[^>]*>([\s\S]*?)</pron>', inner)
        pron = squash(xml_text(pm.group(1) if pm else ''))
        dm = re.search(r'<defn\b[^>]*>([\s\S]*?)</defn>', inner)
        defn = clean_field(re.sub(r'\n+', '; ', xml_text(dm.group(1) if dm else '')))
        cats = [squash(decode_entities(c.group(1)).split('/')[-1]) for c in re.finditer(r'<catassign\b[^>]*category="([^"]*)"', inner)]
        term = sc or tc
        if not term:
            problems.append({'line': n, 'reason': 'Card ' + str(n) + ' has no headword', 'text': squash(xml_text(inner))[:60]})
            continue
        if not defn:
            problems.append({'line': n, 'reason': 'No definition for ' + term, 'text': term})
            continue
        if tc and tc != term:
            trad += 1
        entries.append({'term': term, 'reading': pron, 'meaning': defn, 'notes': 'Traditional: ' + tc if tc and tc != term else '', 'tags': [c for c in cats if c], 'lang': 'zh', 'line': n})
    return {'entries': entries, 'problems': problems, 'trad': trad}


def read_phrasebook(rows):
    entries, problems = [], []
    counts = {}
    for r in rows:
        for i in (0, 1):
            lc = lang_from_name((r['cells'][i] if i < len(r['cells']) else None) or '')
            if lc and lc != 'en':
                counts[lc] = counts.get(lc, 0) + 1
    for r in rows:
        cleaned = [clean_field(c or '') for c in r['cells']] + [None] * 4
        a, b, x, y = cleaned[:4]
        la, lb = lang_from_name(a), lang_from_name(b)
        if not la or not lb:
            if any(squash(c) for c in r['cells']):
                problems.append({'line': r['line'], 'reason': 'Expected: from-language, to-language, text, translation', 'text': ' | '.join(r['cells'])})
            continue
        if not x or not y:
            problems.append({'line': r['line'], 'reason': 'Missing text or translation', 'text': ' | '.join(r['cells'])})
            continue
        if la == 'en' and lb != 'en':
            entries.append({'term': y, 'meaning': x, 'reading': '', 'notes': '', 'tags': ['Google Translate'], 'lang': lb, 'line': r['line']})
        elif lb == 'en' and la != 'en':
            entries.append({'term': x, 'meaning': y, 'reading': '', 'notes': '', 'tags': ['Google Translate'], 'lang': la, 'line': r['line']})
        elif la != 'en' and lb != 'en':
            entries.append({'term': y, 'meaning': x, 'reading': '', 'notes': lang_name(la) + ' original', 'tags': ['Google Translate'], 'lang': lb, 'line': r['line']})
        else:
            problems.append({'line': r['line'], 'reason': 'Both sides are English', 'text': ' | '.join(r['cells'])})
    return {'entries': entries, 'problems': problems}


NOTE_SEPS = [jsre(r'\t'), jsre(r'\s+=+\s+|='), jsre(r'\s+(?:->|=>|→)\s+|->|→'), jsre(r'\s+[-\u2013\u2014]+\s+'), jsre(r'\s*:\s+')]
_COLON_END = jsre(r':$')
_LESSON_WORD = jsre(r'^(lesson|lekce|unit|chapter|week|topic|t[ée]ma|kapitola|hsk)\b', 'i')
_HASHES = jsre(r'^#+\s*')
_HASHES_ONLY = jsre(r'^#+')
_LESSON_NUMBER = jsre(r'^(lesson|lekce|unit|chapter|week|topic|t[ée]ma|kapitola|hsk)\s*\d', 'i')
_BULLET = jsre(r'^(?:[-*•·]\s+|\(?\d{1,3}[.)]\s+)')
_LESSON_WORD_2 = jsre(r'^(lesson|lekce|unit|chapter|week|topic|téma|tema|kapitola|hsk)\b', 'i')
_SENTENCE_END = jsre(r'[.!?]$')


def read_notebook(text):
    entries, problems = [], []
    state = {'tag': '', 'lang': None}
    numbered = 0

    def heading(h):
        state['tag'] = _COLON_END.sub('', squash(h), count=1)
        lc = lang_from_name(state['tag'])
        state['lang'] = lc if lc and lc != 'en' else (state['lang'] if _LESSON_WORD.search(state['tag']) else None)

    for i, raw in enumerate(text.split('\n')):
        line = js_trim(_CR_END.sub('', raw, count=1))
        if not line:
            continue
        if _HASHES.search(line):
            heading(_HASHES_ONLY.sub('', line, count=1))
            continue
        if _LESSON_NUMBER.search(line) and js_len(line) <= 50:
            heading(line)
            continue
        before = line
        line = _BULLET.sub('', line, count=1)
        if line != before:
            numbered += 1
        parts = None
        for rx in NOTE_SEPS:
            m = rx.search(line)
            if m and m.start() > 0:
                parts = [line[:m.start()], line[m.end():]]
                break
        if not parts or not squash(parts[1]):
            words = _WS_RUN.split(_COLON_END.sub('', line, count=1))
            if ((line.endswith(':') or _LESSON_WORD_2.search(line)
                 or (len(words) <= 3 and unicodedata.category(line[0]) == 'Lu' and not _SENTENCE_END.search(line)))
                    and js_len(line) <= 40):
                heading(line)
                continue
            problems.append({'line': i + 1, 'reason': 'No separator (such as " - " or " = ") between word and meaning', 'text': js_trim(raw)})
            continue
        entries.append({'term': clean_field(parts[0]), 'meaning': clean_field(parts[1]), 'reading': '', 'notes': '',
                        'tags': [state['tag']] if state['tag'] else [], 'lang': state['lang'], 'line': i + 1})
    return {'entries': entries, 'problems': problems, 'numbered': numbered}


_BOM_START = jsre('^\ufeff')
_PROJECT_START = jsre(r'^\s*\{')
_PROJECT_FORMAT = jsre(r'"format"\s*:\s*"hacek-project"')
_ANKI_HEADER = jsre(r'^#(separator|html|tags column|notetype|deck|columns|guid column)\s*:', 'im')
_PLECO_READING = jsre(r"^[a-zA-Zü:0-9\s'’,]+$")
_TAB_OR_COMMA = jsre(r'\t|,')


def detect_format(name, text):
    t = _BOM_START.sub('', text, count=1)
    head = js_slice(t, 0, 4000)
    if _PROJECT_START.search(t) and _PROJECT_FORMAT.search(head):
        return 'project'
    if _ANKI_HEADER.search(head):
        return 'anki'
    if re.search(r'<plecoflash\b', head, re.I):
        return 'pleco-xml'
    lines = [ln for ln in (_CR_END.sub('', x, count=1) for x in t.split('\n')) if js_trim(ln)]
    data = [ln for ln in lines if not ln.startswith('//')]
    if data:
        def is_pleco(ln):
            f = ln.split('\t')
            return len(f) >= 2 and bool(CJK.search(f[0])) and bool(_PLECO_READING.search(js_trim(f[1]))) and bool(_DIGIT.search(f[1]))
        pleco = len([ln for ln in data if is_pleco(ln)])
        if pleco / len(data) >= 0.6:
            return 'pleco'
    delim = sniff_delimiter(t)
    if delim in (',', '\t', ';'):
        rows = [r for r in parse_delimited(t, delim)['rows'] if any(squash(c) for c in r['cells'])]
        pb = len([r for r in rows if len(r['cells']) >= 4 and lang_from_name(r['cells'][0]) and lang_from_name(r['cells'][1])])
        if rows and pb / len(rows) >= 0.6:
            return 'phrasebook'
    if len(lines) <= 3 and t.count(';') >= 3:
        segs = [s for s in t.split(';') if js_trim(s)]
        if len(segs) >= 3 and len([s for s in segs if _TAB_OR_COMMA.search(s)]) / len(segs) >= 0.8:
            return 'quizlet-rows'
    if delim:
        return 'table'
    return 'notebook'


FORMAT_LABELS = {
    'project': 'Háček project file', 'anki': 'Anki notes export (plain text)', 'pleco': 'Pleco flashcard export',
    'phrasebook': 'Google Translate saved phrases', 'pleco-xml': 'Pleco flashcard export (XML)', 'ods': 'OpenDocument spreadsheet (.ods)', 'quizlet-rows': 'Quizlet export (custom separators)',
    'table': 'Spreadsheet or list with columns', 'quizlet': 'Quizlet export', 'notebook': 'Typed list (word - meaning)',
    'xlsx': 'Excel workbook'
}
_ROW_EDGE_NEWLINES = jsre(r'^\s*\n|\n\s*$')


# One file or pasted text -> entries (not yet cards) with a report of what was decided.
def read_text(name, text, opts=None):
    opts = opts or {}
    rep = repair_mojibake(text)
    # Old Mac files end lines with a bare carriage return; treat every kind of line ending alike.
    t = re.sub(r'\r\n?', '\n', _BOM_START.sub('', rep['text'], count=1))
    fmt = opts.get('format') or detect_format(name, t)
    out = _clean({'name': name, 'format': fmt, 'label': FORMAT_LABELS.get(fmt, UNDEF) if isinstance(fmt, str) else UNDEF,
                  'entries': [], 'problems': [], 'columns': [], 'swapped': False, 'notes': [], 'changes': {}})
    if rep['repaired']:
        out['changes']['mojibake'] = 1
    if fmt == 'project':
        out['project'] = t
        return out
    if fmt == 'anki':
        r = read_anki(t)
        out.update({'entries': r['entries'], 'problems': r['problems']})
        if r['html']:
            out['changes']['html'] = r['html']
    elif fmt == 'pleco':
        r = read_pleco(t)
        out.update({'entries': r['entries'], 'problems': r['problems']})
        if r['trad']:
            out['changes']['trad'] = r['trad']
    elif fmt == 'pleco-xml':
        r = read_pleco_xml(t)
        out.update({'entries': r['entries'], 'problems': r['problems']})
        if r['trad']:
            out['changes']['trad'] = r['trad']
        if not r['entries'] and not r['problems']:
            out['notes'].append('No <card> entries found in this Pleco file.')
    elif fmt == 'phrasebook':
        r = read_phrasebook(parse_delimited(t, sniff_delimiter(t))['rows'])
        out.update({'entries': r['entries'], 'problems': r['problems']})
    elif fmt == 'quizlet-rows':
        inner = '\t' if '\t' in t else ','
        rows = [{'line': i + 1, 'cells': _ROW_EDGE_NEWLINES.sub('', s).split(inner)} for i, s in enumerate(t.split(';'))]
        rows = [r for r in rows if any(squash(c) for c in r['cells'])]
        r = entries_from_table(rows, {'joinExtra': True, 'roles': opts.get('roles')})
        out.update({'entries': r['entries'], 'problems': r['problems'], 'columns': r['columns'], 'swapped': r['swapped']})
        out['label'] = FORMAT_LABELS['quizlet']
    elif fmt == 'table':
        delim = opts.get('delimiter') or sniff_delimiter(t)
        parsed = parse_delimited(t, delim)
        if parsed['unclosed']:
            out['notes'].append('A quote opened on line ' + js_str(parsed['unclosed']) + ' never closed, so quotes were read as ordinary characters.')
        r = entries_from_table(parsed['rows'], {'joinExtra': delim == ',', 'roles': opts.get('roles')})
        out.update({'entries': r['entries'], 'problems': r['problems'], 'columns': r['columns'], 'swapped': r['swapped'], 'delimiter': delim})
        if r['joined']:
            out['changes']['joinedCells'] = r['joined']
        if r['header'] is None and len(r['columns']) == 2 and delim == '\t':
            out['label'] = FORMAT_LABELS['quizlet']
    else:
        r = read_notebook(t)
        out.update({'entries': r['entries'], 'problems': r['problems']})
        if r['numbered']:
            out['changes']['numbering'] = r['numbered']
    if out['swapped']:
        out['changes']['swapped'] = 1
    return out


# ---------------------------------------------------------------- Excel (.xlsx)

def xml_text(s):
    return decode_entities(_TAG.sub('', js_str(s) if js_truthy(s) else ''))


_COL_LETTERS = jsre(r'^([A-Z]+)')


def col_index(ref):
    m = _COL_LETTERS.search(ref or '')
    if not m:
        return -1
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


_SI = jsre(r'<si>([\s\S]*?)<\/si>')
_RPH = jsre(r'<rPh[\s\S]*?<\/rPh>')
_T = jsre(r'<t(?:\s[^>]*)?>([\s\S]*?)<\/t>')
_RELATIONSHIP = jsre(r'<Relationship\b([^>]*)\/?>')
_REL_ID = jsre(r'\bId="([^"]+)"')
_REL_TARGET = jsre(r'\bTarget="([^"]+)"')
_XL_PREFIX = jsre(r'^\/?xl\/')
_SLASH_START = jsre(r'^\/')
_SHEET = jsre(r'<sheet\b([^>]*)\/?>')
_SHEET_NAME = jsre(r'\bname="([^"]*)"')
_SHEET_RID = jsre(r'\br:id="([^"]+)"')
_SHEET_PART = jsre(r'^xl\/worksheets\/sheet\d+\.xml$')
_ROW = jsre(r'<row\b([^>]*)>([\s\S]*?)<\/row>')
_ROW_NUM = jsre(r'\br="(\d+)"')
_CELL = jsre(r'<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)')
_CELL_REF = jsre(r'\br="([A-Z]+\d+)"')
_CELL_TYPE = jsre(r'\bt="([^"]+)"')
_INLINE = jsre(r'<is>([\s\S]*?)<\/is>')
_VALUE = jsre(r'<v>([\s\S]*?)<\/v>')


# parts: { 'xl/workbook.xml': text, 'xl/_rels/workbook.xml.rels': text, 'xl/sharedStrings.xml': text, 'xl/worksheets/sheet1.xml': text, ... }
def xlsx_sheets(parts):
    shared = []
    ss = parts.get('xl/sharedStrings.xml') or ''
    for m in _SI.finditer(ss):
        no_ph = _RPH.sub('', m.group(1))
        shared.append(''.join(decode_entities(mm.group(1)) for mm in _T.finditer(no_ph)))
    rels = {}
    for m in _RELATIONSHIP.finditer(parts.get('xl/_rels/workbook.xml.rels') or ''):
        attrs = m.group(1)
        rid, target = _REL_ID.search(attrs), _REL_TARGET.search(attrs)
        if rid and target:
            rels[rid.group(1)] = _SLASH_START.sub('', _XL_PREFIX.sub('', target.group(1), count=1), count=1)
    sheets = []
    for m in _SHEET.finditer(parts.get('xl/workbook.xml') or ''):
        attrs = m.group(1)
        nm, rid = _SHEET_NAME.search(attrs), _SHEET_RID.search(attrs)
        if nm and rid and rels.get(rid.group(1)):
            sheets.append({'name': decode_entities(nm.group(1)), 'path': 'xl/' + rels[rid.group(1)]})
    if not sheets:
        for i, k in enumerate(sorted((k for k in parts if _SHEET_PART.search(k)), key=_u16)):
            sheets.append({'name': 'Sheet' + str(i + 1), 'path': k})
    out = []
    for sh in sheets:
        xml = parts.get(sh['path']) or ''
        rows = []
        for m in _ROW.finditer(xml):
            rn = _ROW_NUM.search(m.group(1))
            cells = []
            for mc in _CELL.finditer(m.group(2)):
                cattrs, cinner = mc.group(1), mc.group(2)
                ref = _CELL_REF.search(cattrs)
                typ = _CELL_TYPE.search(cattrs)
                if typ and typ.group(1) == 'inlineStr':
                    im = _INLINE.search(cinner or '')
                    v = xml_text(im.group(1) if im else None)
                else:
                    vm = _VALUE.search(cinner or '')
                    v = decode_entities(vm.group(1)) if vm else ''
                    if typ and typ.group(1) == 's':
                        k = js_parse_int(v)
                        v = (shared[k] if isinstance(k, int) and 0 <= k < len(shared) else None) or ''
                ci = col_index(ref.group(1)) if ref else len(cells)
                while len(cells) < ci:
                    cells.append('')
                if ci == len(cells):
                    cells.append(v)
                else:
                    cells[ci] = v
            rows.append({'line': int(rn.group(1)) if rn else len(rows) + 1, 'cells': cells})
        out.append({'name': sh['name'], 'rows': rows})
    return out


# Zip directory reader: the caller inflates each entry (DecompressionStream in the page, zlib in Node).
# OpenDocument spreadsheets (.ods, from LibreOffice or Google Sheets): content.xml holds every sheet.
def ods_sheets(xml):
    sheets = []
    for tm in re.finditer(r'<table:table\b([^>]*)>([\s\S]*?)</table:table>', xml):
        nm = re.search(r'table:name="([^"]*)"', tm.group(1))
        rows = []
        line = 0
        for rm in re.finditer(r'<table:table-row\b([^>]*?)(?:/>|>([\s\S]*?)</table:table-row>)', tm.group(2)):
            rr = re.search(r'table:number-rows-repeated="(\d+)"', rm.group(1))
            rrep = int(rr.group(1)) if rr else 1
            cells = []
            for cm in re.finditer(r'<table:(?:covered-)?table-cell\b([^>]*?)(?:/>|>([\s\S]*?)</table:(?:covered-)?table-cell>)', rm.group(2) or ''):
                cr = re.search(r'table:number-columns-repeated="(\d+)"', cm.group(1))
                crep = min(int(cr.group(1)) if cr else 1, 256)
                if cm.group(2):
                    ps = [xml_text(re.sub(r'<text:(line-break|tab)\b[^>]*/>', ' ', re.sub(r'<text:s\b[^>]*/>', ' ', pm.group(1))))
                          for pm in re.finditer(r'<text:p\b[^>]*>([\s\S]*?)</text:p>', cm.group(2))]
                    v = ' '.join(ps)
                else:
                    val = re.search(r'office:(?:string-)?value="([^"]*)"', cm.group(1))
                    v = decode_entities(val.group(1)) if val else ''
                cells.extend([v] * crep)
            while cells and not squash(cells[-1]):
                cells.pop()
            if not cells:
                line += rrep
                continue
            for _ in range(min(rrep, 1000)):
                line += 1
                rows.append({'line': line, 'cells': list(cells)})
        sheets.append({'name': decode_entities(nm.group(1)) if nm else 'Sheet' + str(len(sheets) + 1), 'rows': rows})
    return sheets


def zip_entries(data):
    b = bytes(data)

    def u16(p):
        return struct.unpack_from('<H', b, p)[0]

    def u32(p):
        return struct.unpack_from('<I', b, p)[0]

    eocd = -1
    i = len(b) - 22
    while i >= max(0, len(b) - 66000):
        if u32(i) == 0x06054b50:
            eocd = i
            break
        i -= 1
    if eocd < 0:
        raise ValueError('This file is not a readable zip (.xlsx) file.')
    count = u16(eocd + 10)
    p = u32(eocd + 16)
    out = []
    for _k in range(count):
        if u32(p) != 0x02014b50:
            break
        method = u16(p + 10)
        csize = u32(p + 20)
        nlen, elen, clen = u16(p + 28), u16(p + 30), u16(p + 32)
        local = u32(p + 42)
        name = text_decode('utf-8', b[p + 46:p + 46 + nlen])
        lnlen, lelen = u16(local + 26), u16(local + 28)
        start = local + 30 + lnlen + lelen
        out.append({'name': name, 'method': method, 'data': b[start:start + csize]})
        p += 46 + nlen + elen + clen
    return out


_SHEET_DEFAULT_NAME = jsre(r'^(sheet|list)\s*\d+$', 'i')


def read_sheets(name, sheets, opts=None):
    fmt = 'ods' if opts and opts.get('format') == 'ods' else 'xlsx'
    out = {'name': name, 'format': fmt, 'label': FORMAT_LABELS[fmt], 'entries': [], 'problems': [], 'columns': [], 'swapped': False, 'notes': [], 'changes': {}, 'sheets': []}
    for sh in sheets:
        if not any(any(squash(c) for c in r['cells']) for r in sh['rows']):
            continue
        r = entries_from_table(sh['rows'], {'roles': opts.get('roles') if opts else None})
        tag_from_sheet = sh['name'] if len(sheets) > 1 and not _SHEET_DEFAULT_NAME.search(sh['name']) else ''
        # A sheet named after a language ("Slovenčina", "Chinese") files its words under it.
        sheet_lang = lang_from_name(sh['name'])
        for e in r['entries']:
            if tag_from_sheet and not e['tags']:
                e['tags'] = [tag_from_sheet]
            if not e.get('lang') and sheet_lang and sheet_lang != 'en':
                e['lang'] = sheet_lang
            e['sheet'] = sh['name']
        for p in r['problems']:
            p['sheet'] = sh['name']
        out['entries'].extend(r['entries'])
        out['problems'].extend(r['problems'])
        if not out['columns']:
            out['columns'] = r['columns']
            out['swapped'] = r['swapped']
        out['sheets'].append({'name': sh['name'], 'rows': len(r['entries'])})
    if out['swapped']:
        out['changes']['swapped'] = 1
    return out


# ---------------------------------------------------------------- cards and the deck

_MEANING_END = jsre(r'[.!?;,]+$')


def term_key(t):
    return lower(squash(t))


def meaning_key(m):
    return _MEANING_END.sub('', lower(squash(m)), count=1)


def card_key(c):
    return js_str(c.get('lang', UNDEF)) + '\u0001' + term_key(c.get('term')) + '\u0001' + meaning_key(c.get('meaning'))


def empty_project(today=None):
    return {'format': 'hacek-project', 'version': VERSION, 'asAt': today or None, 'settings': default_settings(), 'cards': [], 'states': {}, 'log': [], 'sources': []}


def default_settings():
    return {'newPerDay': 10, 'maxReviews': 150, 'directions': 'both', 'slipGrade': 2, 'zhAnswer': 'pinyin', 'showPinyin': True, 'markTones': True, 'retention': 0.9, 'leechLapses': 4, 'defaultLang': 'cs', 'reminderTime': '19:30', 'langs': [], 'tags': []}


_SEMI_SPLIT = jsre(r'\s*;\s*')


# Entries from one source -> cards, filing each under a language and tidying pinyin and grammar notes.
def entries_to_cards(read, opts=None):
    opts = opts or {}
    changes = dict(read['changes'])
    examples = {}

    def note(kind, ex=None):
        changes[kind] = changes.get(kind, 0) + 1
        if ex:
            examples.setdefault(kind, [])
            if len(examples[kind]) < 4:
                examples[kind].append(ex)

    def is_zh(e):
        return bool(CJK.search(js_str(e['term']))) or has_pinyin_only_marks(e['term'])

    guesses = {}
    for e in read['entries']:
        g = e.get('lang') or ('zh' if is_zh(e) else guess_lang(e['term']))
        if g:
            guesses[g] = guesses.get(g, 0) + 1

    def top(keys):
        best, out = 0, None
        for k in keys:
            if guesses.get(k, 0) > best:
                best = guesses[k]
                out = k
        return out

    main = opts.get('lang') or top(sorted(guesses, key=_u16)) or opts.get('defaultLang') or 'cs'
    # Words with no telling letters ("kolo", "voda") go with the file's main Latin-script language.
    latin = main if main != 'zh' else (top(sorted((k for k in guesses if k != 'zh'), key=_u16))
                                       or (opts['defaultLang'] if opts.get('defaultLang') and opts['defaultLang'] != 'zh' else 'cs'))
    cards = []
    for e in read['entries']:
        term, reading, meaning, notes = squash(e['term']), squash(e.get('reading') or ''), squash(e['meaning']), squash(e.get('notes') or '')
        lang = opts.get('lang') or None
        if not lang:
            if is_zh(e) or (e.get('lang') == 'zh' and (looks_like_pinyin(term) or not term)):
                lang = 'zh'
            else:
                declared = e['lang'] if e.get('lang') and e['lang'] != 'zh' else None
                g = guess_lang(term)
                lang = declared or latin
                if g and g != 'zh' and g != lang and g in ('cs', 'sk') and lang in ('cs', 'sk'):
                    note('langSplit', term + ' (' + lang_name(g) + ')')
                    lang = g
        if lang != 'zh' and lang in ('cs', 'sk') and not opts.get('lang'):
            # A line written meaning first ("Thursday - čtvrtek"): turn it round.
            ms, ts = letter_signals(core_meaning(meaning)), letter_signals(term)
            if ms['cs'] + ms['sk'] + ms['shared'] > 0 and ts['cs'] + ts['sk'] + ts['shared'] + ts['cjk'] == 0 and english_score(term) >= 0.4:
                term, meaning = meaning, term
                note('swappedRows', term + ' = ' + meaning)
                g2 = guess_lang(term)
                if g2 in ('cs', 'sk'):
                    lang = g2
        if lang == 'zh' and not reading:
            # Anki backs written as "pinyin<br>meaning".
            parts = _SEMI_SPLIT.split(meaning)
            if len(parts) > 1 and looks_like_pinyin(parts[0]):
                reading = parts[0]
                meaning = '; '.join(parts[1:])
                note('readingSplit', term + ': ' + reading)
        if lang != 'zh':
            g = split_grammar(term)
            if g['grammar']:
                term = g['term']
                notes = g['grammar'] + '; ' + notes if notes else g['grammar']
                note('grammar', term + ' (' + g['grammar'] + ')')
            # A second line on an Anki back such as "učit = to teach" is a note, not another meaning.
            parts = _SEMI_SPLIT.split(meaning)
            if len(parts) > 1:
                keep, move = [], []
                for i, x in enumerate(parts):
                    sg = letter_signals(x)
                    if i > 0 and ('=' in x or sg['cs'] + sg['sk'] + sg['shared'] > 0):
                        move.append(x)
                    else:
                        keep.append(x)
                if move:
                    meaning = '; '.join(keep)
                    notes = notes + '; ' + '; '.join(move) if notes else '; '.join(move)
                    note('notesSplit', term + ': ' + '; '.join(move))
        else:
            if not CJK.search(term) and not reading and looks_like_pinyin(term):
                reading = term
            if reading and _DIGIT.search(reading) and parse_pinyin(reading)['ok']:
                conv = pinyin_marks(reading)
                if conv != reading:
                    note('pinyin', reading + ' → ' + conv)
                reading = conv
                if not CJK.search(term) and looks_like_pinyin(term):
                    term = conv
        cards.append({
            'id': '', 'lang': lang, 'term': term, 'reading': reading, 'meaning': meaning, 'notes': notes,
            'tags': list(dict.fromkeys(t for t in (squash(x) for x in (e.get('tags') or [])) if t)),
            'source': read['name'], 'line': e['line'], 'added': opts.get('today') or None
        })
    return {'cards': cards, 'changes': changes, 'examples': examples, 'mainLang': main}


def new_id(card, used):
    id_ = 'c' + fnv1a(card_key(card))
    k = 2
    while id_ in used:
        id_ = 'c' + fnv1a(card_key(card) + '#' + str(k))
        k += 1
    return id_


# Add cards to a project; a card already in the deck keeps its history and gains any new tags.
# A card merged away, combined or edited keeps its old spelling as an alias, so bringing the same
# export in again next week does not bring it back.
def alias_card(project, card):
    project.setdefault('aliases', {})[card_key(card)] = card['id']


def merge_cards(project, cards):
    by_key = {card_key(c): c for c in project['cards']}
    by_id = {c['id']: c for c in project['cards']}
    for k, v in (project.get('aliases') or {}).items():
        if k not in by_key and v in by_id:
            by_key[k] = by_id[v]
    used = {c['id'] for c in project['cards']}
    added = known = in_file = 0
    seen_this_file = set()
    for c in cards:
        key = card_key(c)
        have = by_key.get(key)
        if have:
            if key in seen_this_file:
                in_file += 1
            else:
                known += 1
            for t in c['tags']:
                if t not in have['tags']:
                    have['tags'].append(t)
            if c['notes'] and c['notes'] not in have['notes']:
                have['notes'] = have['notes'] + '; ' + c['notes'] if have['notes'] else c['notes']
            if not have['reading'] and c['reading']:
                have['reading'] = c['reading']
        else:
            card = dict(c)
            card['id'] = new_id(c, used)
            used.add(card['id'])
            project['cards'].append(card)
            by_key[key] = card
            added += 1
        seen_this_file.add(key)
    return {'added': added, 'known': known, 'inFile': in_file}


# Everything that happens when a file is brought in, with the report shown in "Words in".
def import_text(project, name, text, opts=None):
    opts = opts or {}
    read = read_text(name, text, opts)
    if read['format'] == 'project':
        return {'kind': 'project', 'project': parse_project(read['project'])}
    return finish_import(project, read, opts)


def import_sheets(project, name, sheets, opts=None):
    return finish_import(project, read_sheets(name, sheets, opts or {}), opts or {})


def finish_import(project, read, opts):
    built = entries_to_cards(read, {'lang': opts.get('lang'), 'defaultLang': project['settings'].get('defaultLang'), 'today': opts.get('today') or project.get('asAt')})
    merged = merge_cards(project, built['cards'])
    if merged['inFile']:
        built['changes']['duplicates'] = merged['inFile']
    report = _clean({
        'name': read['name'], 'format': read['format'], 'label': read.get('label', UNDEF), 'encoding': opts.get('encoding') or 'UTF-8',
        'lang': built['mainLang'], 'rows': len(read['entries']) + len(read['problems']), 'read': len(read['entries']),
        'added': merged['added'], 'known': merged['known'], 'problems': read['problems'], 'columns': read['columns'],
        'changes': built['changes'], 'examples': built['examples'], 'notes': read['notes'], 'sheets': _or(read.get('sheets', UNDEF), None), 'at': opts.get('today') or project.get('asAt')
    })
    project['sources'] = [s for s in project['sources'] if s.get('name') != read['name']] + [report]
    return {'kind': 'words', 'report': report, 'read': read}


# ---------------------------------------------------------------- checks

_QUESTION_END = jsre(r'[?!]\s*$')


# "to do, to make" is two meanings; "the bill, please" (účet, prosím) is one.
def meaning_alts(m, term=None):
    out = []
    depth, cur = 0, []
    s = nfc(m)
    commas = not (js_truthy(term) and ',' in js_str(term)) and not _QUESTION_END.search(s)
    i = 0
    while i < len(s):
        ch = s[i]
        if ch in '([':
            depth += 1
        if ch in ')]':
            depth = max(0, depth - 1)
        if depth == 0 and (ch == ';' or (ch == ',' and commas) or ch == '/'):
            out.append(''.join(cur))
            cur = []
            i += 1
            continue
        if depth == 0 and s[i:i + 4].lower() == ' or ':
            out.append(''.join(cur))
            cur = []
            i += 4
            continue
        cur.append(ch)
        i += 1
    out.append(''.join(cur))
    return [x for x in map(squash, out) if x]


def term_alts(t):
    out = []
    depth, cur = 0, []
    for ch in nfc(t):
        if ch == '(':
            depth += 1
        if ch == ')':
            depth = max(0, depth - 1)
        if depth == 0 and ch in '/;':
            out.append(''.join(cur))
            cur = []
            continue
        cur.append(ch)
    out.append(''.join(cur))
    return [x for x in map(squash, out) if x]


_BRACKETED = jsre(r'\([^)]*\)|\[[^\]]*\]')
_ARTICLE = jsre(r'^(to|a|an|the)\s+')
_MEANING_PUNCT = jsre('[.!?,;:"\'“”‘’]')


def core_meaning(m):
    return js_trim(_WS_RUN.sub(' ', _MEANING_PUNCT.sub('', _ARTICLE.sub('', _BRACKETED.sub(' ', lower(m)), count=1))))


def run_checks(project):
    issues = []
    cards = [c for c in project['cards'] if not js_truthy(c.get('suspended'))]

    def add(kind, severity, ids, message, fix=None):
        issues.append({'id': kind + ':' + ','.join(ids), 'kind': kind, 'severity': severity, 'cards': ids, 'message': message, 'fix': fix or None})

    groups = {}
    for c in cards:
        groups.setdefault(js_str(c['lang']) + '\u0001' + term_key(c['term']), []).append(c)
    for lst in groups.values():
        if len(lst) < 2:
            continue
        ms = {meaning_key(c['meaning']) for c in lst}
        if len(ms) == 1:
            add('duplicate', 'fix', [c['id'] for c in lst], '"' + lst[0]['term'] + '" is in the deck ' + str(len(lst)) + ' times with the same meaning.', {'type': 'merge', 'keep': lst[0]['id']})
        else:
            add('same-word', 'fix', [c['id'] for c in lst], '"' + lst[0]['term'] + '" has ' + str(len(lst)) + ' cards with different meanings (' + ' and '.join('"' + c['meaning'] + '"' for c in lst) + '). One card with both meanings drills better.', {'type': 'combine', 'keep': lst[0]['id']})
    bare = {}
    for c in cards:
        if c['lang'] == 'zh':
            continue
        bare.setdefault(js_str(c['lang']) + '\u0001' + lower(strip_marks(squash(c['term']))), []).append(c)
    for lst in bare.values():
        terms = {term_key(c['term']) for c in lst}
        if len(terms) < 2:
            continue
        plain = [c for c in lst if strip_marks(c['term']) == c['term']]
        marked = [c for c in lst if strip_marks(c['term']) != c['term']]
        if not plain or not marked:
            continue
        overlap = any(any(any(core_meaning(a) in [core_meaning(x) for x in meaning_alts(p['meaning'], p['term'])]
                              for a in meaning_alts(m['meaning'], m['term'])) for m in marked) for p in plain)
        if overlap:
            add('accent-twin', 'fix', [c['id'] for c in plain] + [c['id'] for c in marked], '"' + plain[0]['term'] + '" looks like "' + marked[0]['term'] + '" typed without its accents.', {'type': 'merge', 'keep': marked[0]['id']})
        else:
            add('minimal-pair', 'info', [c['id'] for c in lst], ' and '.join('"' + c['term'] + '" (' + c['meaning'] + ')' for c in lst) + ' differ only by accents. Good ones to drill side by side.', None)
    for c in cards:
        sig = letter_signals(c['term'])
        if c['lang'] == 'cs' and sig['sk'] and not sig['cs']:
            add('language-mix', 'fix', [c['id']], '"' + c['term'] + '" has Slovak letters but is filed as Czech.', {'type': 'lang', 'lang': 'sk'})
        if c['lang'] == 'sk' and sig['cs'] and not sig['sk']:
            add('language-mix', 'fix', [c['id']], '"' + c['term'] + '" has Czech letters but is filed as Slovak.', {'type': 'lang', 'lang': 'cs'})
        if c['lang'] != 'zh' and sig['cjk']:
            add('language-mix', 'fix', [c['id']], '"' + c['term'] + '" is written in Chinese characters but filed as ' + lang_name(c['lang']) + '.', {'type': 'lang', 'lang': 'zh'})
        ts, ms = target_score(c['term']), target_score(c['meaning'])
        if ms > 0 and ts == 0 and english_score(c['term']) >= 0.4 and english_score(c['meaning']) == 0:
            add('reversed', 'fix', [c['id']], '"' + c['term'] + ' = ' + c['meaning'] + '" looks back to front: the meaning is in ' + lang_name((guess_lang(c['meaning']) or 'xx') if c['lang'] == 'xx' else c['lang']) + '.', {'type': 'swap'})
        if c['lang'] == 'zh':
            if not c['reading']:
                add('no-reading', 'check', [c['id']], c['term'] + ' has no pinyin, so writing drills can only ask for the characters.', None)
            else:
                p = parse_pinyin(c['reading'])
                if not p['ok']:
                    add('pinyin-invalid', 'check', [c['id']], '"' + c['reading'] + '" (' + c['term'] + ') has syllables that are not Mandarin: ' + ', '.join(p['bad']) + '.', None)
                else:
                    if not any(s['tone'] and s['tone'] != 5 for s in p['syllables']):
                        add('pinyin-tones', 'check', [c['id']], '"' + c['reading'] + '" (' + c['term'] + ') has no tone marks, so tones cannot be checked.', None)
                    han = len(CJK_G.findall(c['term']))
                    erhua = len([s for s in p['syllables'] if len(s['base']) > 1 and s['base'].endswith('r') and s['base'] != 'er'])
                    if han and han != len(p['syllables']) + erhua and han != len(p['syllables']):
                        add('pinyin-count', 'check', [c['id']], c['term'] + ' has ' + str(han) + ' characters but "' + c['reading'] + '" has ' + str(len(p['syllables'])) + ' syllables.', None)
        if c['lang'] == 'xx':
            add('unknown-lang', 'check', [c['id']], 'Pick a language for "' + c['term'] + '" so the right accent keys and checks apply.', None)
        if len(meaning_alts(c['meaning'], c['term'])) > 5 or len(c['term']) > 45:
            add('long-answer', 'info', [c['id']], '"' + c['term'] + '" is long to type. Splitting it into smaller cards makes drills fairer.', None)
    by_meaning = {}
    for c in cards:
        for m in (x for x in map(core_meaning, meaning_alts(c['meaning'], c['term'])) if x):
            k = js_str(c['lang']) + '\u0001' + m
            by_meaning.setdefault(k, {})[c['id']] = True
    seen = set()
    for k, ids in by_meaning.items():
        if len(ids) < 2:
            continue
        lst = sorted(ids, key=_u16)
        key = ','.join(lst)
        if key in seen:
            continue
        seen.add(key)
        cs = [next(c for c in cards if c['id'] == i) for i in lst]
        if len({term_key(c['term']) for c in cs}) < 2:
            continue
        if len({lower(strip_marks(squash(c['term']))) for c in cs}) < 2:
            continue
        add('synonyms', 'info', lst, ' and '.join('"' + c['term'] + '"' for c in cs) + ' both mean "' + k.split('\u0001')[1] + '". When you write one for the other, the drill asks again instead of marking it wrong.', None)
    order = {'fix': 0, 'check': 1, 'info': 2}
    # Fixes run language first, then direction, then duplicates, so a Slovak word is never merged into its Czech look-alike.
    kind_order = ['language-mix', 'reversed', 'duplicate', 'same-word', 'accent-twin']

    def ko(k):
        return kind_order.index(k) if k in kind_order else 99

    def cmp(a, b):
        return (order[a['severity']] - order[b['severity']] or ko(a['kind']) - ko(b['kind'])
                or js_cmp(a['kind'], b['kind']) or js_cmp(a['id'], b['id']))

    issues.sort(key=cmp_to_key(cmp))
    return issues


def merge_into(project, keep_id, ids, combine_meanings):
    keep = next((c for c in project['cards'] if c['id'] == keep_id), None)
    if not keep:
        return project
    alias_card(project, keep)
    for id_ in [i for i in ids if i != keep_id]:
        other = next((c for c in project['cards'] if c['id'] == id_), None)
        if not other:
            continue
        project.setdefault('aliases', {})[card_key(other)] = keep_id
        for k in list(project['aliases']):
            if project['aliases'][k] == id_:
                project['aliases'][k] = keep_id
        for t in other['tags']:
            if t not in keep['tags']:
                keep['tags'].append(t)
        if other['notes'] and other['notes'] not in keep['notes']:
            keep['notes'] = keep['notes'] + '; ' + other['notes'] if keep['notes'] else other['notes']
        if combine_meanings:
            have = [core_meaning(x) for x in meaning_alts(keep['meaning'], keep['term'])]
            for a in meaning_alts(other['meaning'], other['term']):
                if core_meaning(a) not in have:
                    keep['meaning'] += '; ' + a
                    have.append(core_meaning(a))
        sk = _or(project['states'].get(keep_id), {})
        so = _or(project['states'].get(id_), {})
        for d in ('recall', 'produce'):
            if js_truthy(so.get(d)) and (not js_truthy(sk.get(d)) or (so[d].get('reps') or 0) > (sk[d].get('reps') or 0)):
                sk[d] = so[d]
        if sk:
            project['states'][keep_id] = sk
        project['states'].pop(id_, None)
        for e in project['log']:
            if e.get('c') == id_:
                e['c'] = keep_id
        project['cards'] = [c for c in project['cards'] if c['id'] != id_]
    return project


def apply_fix(project, issue):
    f = issue.get('fix')
    if not f:
        return project
    if f['type'] == 'merge':
        return merge_into(project, f['keep'], issue['cards'], False)
    if f['type'] == 'combine':
        return merge_into(project, f['keep'], issue['cards'], True)
    for id_ in issue['cards']:
        c = next((x for x in project['cards'] if x['id'] == id_), None)
        if not c:
            continue
        alias_card(project, c)
        if f['type'] == 'lang':
            c['lang'] = f['lang']
        if f['type'] == 'swap':
            c['term'], c['meaning'] = c['meaning'], c['term']
            if c['lang'] == 'xx':
                c['lang'] = guess_lang(c['term']) or c['lang']
    return project


def apply_safe_fixes(project):
    n = 0
    for _guard in range(500):
        nxt = next((i for i in run_checks(project) if i['severity'] == 'fix' and i['fix']), None)
        if not nxt:
            break
        apply_fix(project, nxt)
        n += 1
    return n


# ---------------------------------------------------------------- marking typed answers

_TARGET_PUNCT = jsre('[.!?¿¡,;:"„“”\'’‘«»。！？，]+')


def norm_target(s):
    return js_trim(_WS_RUN.sub(' ', _TARGET_PUNCT.sub(' ', lower(squash(s)))))


_PARENTHESISED = jsre(r'\([^)]*\)')
_PARENS = jsre(r'[()]')


def target_variants(term):
    out = []
    for alt in term_alts(term):
        without = norm_target(_PARENTHESISED.sub(' ', alt))
        inline = norm_target(_PARENS.sub(' ', alt))
        for v in (without, inline):
            if v and not any(o['norm'] == v for o in out):
                out.append({'shown': alt, 'norm': v})
    return out


def iy_fold(s):
    return s.replace('y', 'i')


def align_slips(expected, typed):
    e, t = clusters(expected), clusters(typed)
    if len(e) != len(t):
        return None
    slips = []
    for i in range(len(e)):
        if e[i] == t[i]:
            continue
        be, bt, me, mt = base_of(e[i]), base_of(t[i]), marks_of(e[i]), marks_of(t[i])
        if be != bt:
            if (be == 'i' and bt == 'y') or (be == 'y' and bt == 'i'):
                slips.append(['iy', e[i], t[i]])
            else:
                return None
        elif me and not mt:
            slips.append(['dropped', e[i], t[i]])
        elif not me and mt:
            slips.append(['added', e[i], t[i]])
        else:
            slips.append(['swapped', e[i], t[i]])
    return slips


def overlap_meaning(a, b):
    x = [m for m in map(core_meaning, meaning_alts(a['meaning'], a['term'])) if m]
    y = set(map(core_meaning, meaning_alts(b['meaning'], b['term'])))
    return any(m in y for m in x)


def find_other_card(project, card, typed_norm, pinyin_bases):
    for o in project['cards']:
        if o['id'] == card['id'] or js_truthy(o.get('suspended')) or not overlap_meaning(card, o):
            continue
        if o['lang'] == 'zh' and pinyin_bases is not None:
            p = parse_pinyin(o.get('reading') or '')
            if p['ok'] and ' '.join(s['base'] for s in p['syllables']) == pinyin_bases:
                return o
            continue
        if any(v['norm'] == typed_norm or strip_marks(v['norm']) == strip_marks(typed_norm) for v in target_variants(o['term'])):
            return o
    return None


def result(verdict, extra=None):
    out = {'verdict': verdict, 'slips': [], 'notes': [], 'matched': None, 'other': None}
    out.update(extra or {})
    return out


def mark_produce_latin(project, card, typed):
    t = norm_target(typed)
    if not t:
        return result('blank')
    alts = target_variants(card['term'])
    others = list(dict.fromkeys(a['shown'] for a in alts))

    def also(matched):
        return [o for o in others if o != matched]

    a = next((x for x in alts if x['norm'] == t), None)
    if a:
        return result('right', {'matched': a['norm'], 'notes': ['Also: ' + ', '.join(also(a['shown']))] if also(a['shown']) else []})
    a = next((x for x in alts if strip_marks(x['norm']) == strip_marks(t)), None)
    if a:
        slips = align_slips(a['norm'], t)
        if slips:
            return result('accent', {'matched': a['norm'], 'slips': slips})
    a = next((x for x in alts if iy_fold(strip_marks(x['norm'])) == iy_fold(strip_marks(t))), None)
    if a:
        slips = align_slips(a['norm'], t)
        if slips:
            return result('spelling', {'matched': a['norm'], 'slips': slips})
    other = find_other_card(project, card, t, None)
    if other:
        return result('synonym' if other['lang'] == card['lang'] else 'other-language', {'other': {'id': other['id'], 'term': other['term'], 'lang': other['lang']}})
    bare = strip_marks(t)

    def near(x):
        xb = strip_marks(x['norm'])
        n = len(xb)
        allowed = 2 if n >= 9 else 1 if n >= 4 else 0
        return bool(allowed) and edit_distance(xb, bare) <= allowed

    a = next((x for x in alts if near(x)), None)
    if a:
        return result('typo', {'matched': a['norm']})
    return result('wrong')


def sandhi_note(i, exp, typ, han):
    et, ty = exp[i]['tone'], typ[i]['tone']
    nxt = (exp[i + 1]['tone'] or 5) if i + 1 < len(exp) else None
    ch = (han[i] if i < len(han) else None) if han is not None else None
    if et == 3 and ty == 2 and nxt == 3:
        return 'third-tone change before another third tone'
    if ch == '不' and et == 4 and ty == 2 and nxt == 4:
        return '不 becomes bú before a fourth tone'
    if ch == '一' and et == 1 and ((ty == 2 and nxt == 4) or (ty == 4 and nxt and nxt != 4 and nxt != 5)):
        return '一 changes tone before the next syllable'
    # The card may be written with the changed tone (bú kèqi, yí gè): the dictionary tone is right too.
    if ch == '不' and et == 2 and ty == 4 and nxt == 4:
        return '不 is bù in the dictionary'
    if ch == '一' and et in (2, 4) and ty == 1:
        return '一 is yī in the dictionary'
    return None


def mark_produce_zh(project, card, typed, settings):
    raw = squash(typed)
    if not raw:
        return result('blank')
    han = CJK_G.findall(card['term'])
    if CJK.search(raw):
        t = _WS_RUN.sub('', raw)
        alts = [_WS_RUN.sub('', x) for x in term_alts(card['term'])]
        if t in alts:
            return result('right', {'matched': t})
        if any(len(x) >= 3 and edit_distance(x, t) == 1 for x in alts):
            return result('typo', {'matched': alts[0]})
        return result('wrong')
    if settings.get('zhAnswer') == 'hanzi':
        return result('wrong', {'notes': ['This deck asks for the characters.']})
    if not card.get('reading'):
        return result('wrong', {'notes': ['This card has no pinyin, so write the characters.']})
    exp, typ = parse_pinyin(card['reading']), parse_pinyin(raw)
    exp_bases = ' '.join(s['base'] for s in exp['syllables'])
    if typ['ok'] and ' '.join(s['base'] for s in typ['syllables']) == exp_bases:
        any_tone = any(s['tone'] and s['tone'] != 5 for s in exp['syllables'])
        slips, notes = [], []
        han_aligned = han if len(han) == len(exp['syllables']) else None
        if any_tone and settings.get('markTones') is not False:
            for i, s in enumerate(exp['syllables']):
                et, ty = s['tone'] or 5, typ['syllables'][i]['tone']
                if et == 5:
                    continue
                if ty is None:
                    slips.append(['tone-missing', et, 0, s['base']])
                    continue
                if ty == et:
                    continue
                sn = sandhi_note(i, exp['syllables'], typ['syllables'], han_aligned)
                if sn:
                    notes.append('Accepted ' + syllable_with_mark(s['base'], ty) + ': ' + sn + '.')
                    continue
                slips.append(['tone', et, ty, s['base']])
        elif not any_tone:
            notes.append('This card has no tone marks, so only the letters were checked.')
        return result('tone' if slips else 'right', {'matched': card['reading'], 'slips': slips, 'notes': notes})
    if typ['ok']:
        other = find_other_card(project, card, norm_target(raw), ' '.join(s['base'] for s in typ['syllables']))
        if other:
            return result('synonym' if other['lang'] == card['lang'] else 'other-language', {'other': {'id': other['id'], 'term': other['term'], 'lang': other['lang']}})

    def flat_pinyin(x):
        return _NOT_PINYIN_LETTER.sub('', strip_marks(prep_pinyin(x)))

    eb, tb = flat_pinyin(card['reading']), flat_pinyin(raw)
    if len(eb) >= 4 and edit_distance(eb, tb) <= 1:
        return result('typo', {'matched': card['reading']})
    return result('wrong')


_NOT_PINYIN_LETTER = jsre('[^a-zü]')


def mark_recall(project, card, typed):
    t = core_meaning(typed)
    if not t:
        return result('blank')
    alts = [x for x in map(core_meaning, meaning_alts(card['meaning'], card['term'])) if x]
    alts.append(core_meaning(card['meaning']))
    if t in alts:
        return result('right', {'matched': t})
    parts = [x for x in map(core_meaning, meaning_alts(typed)) if x]
    if len(parts) > 1 and all(p in alts for p in parts):
        return result('right', {'matched': t})

    def is_near(a):
        n = js_len(a)
        allowed = 2 if n >= 9 else 1 if n >= 4 else 0
        return bool(allowed) and edit_distance(a, t) <= allowed

    near = next((a for a in alts if is_near(a)), None)
    if near:
        return result('typo', {'matched': near})

    def words(s):
        return [w for w in s.split(' ') if js_len(w) > 2]

    def same(a, b):
        return a == b or (js_len(a) >= 5 and js_len(b) >= 5 and js_slice(a, 0, 5) == js_slice(b, 0, 5))

    tw = words(t)

    def is_close(a):
        aw = words(a)
        if not aw or not tw:
            return False
        shared = 0
        for w in tw:
            if any(same(x, w) for x in aw):
                shared += 1
        return shared / max(len(aw), len(tw)) >= 0.5

    close = next((a for a in alts if is_close(a)), None)
    if close:
        return result('close', {'matched': close, 'notes': ['Close to "' + close + '". If you meant the same thing, press "I was right".']})
    return result('wrong')


SUGGEST = {'right': 3, 'override': 3, 'accent': 2, 'spelling': 2, 'tone': 2, 'typo': 2, 'close': 2, 'wrong': 1, 'blank': 1}


def mark_answer(project, card, dir, typed, opts=None):
    settings = default_settings()
    settings.update(project.get('settings') or {})
    settings.update(opts or {})
    if dir == 'recall':
        r = mark_recall(project, card, typed)
    elif card['lang'] == 'zh':
        r = mark_produce_zh(project, card, typed, settings)
    else:
        r = mark_produce_latin(project, card, typed)
    r['retry'] = r['verdict'] in ('synonym', 'other-language')
    g = None if r['retry'] else SUGGEST.get(r['verdict'])
    if g == 2 and r['verdict'] in ('accent', 'spelling', 'tone'):
        g = settings.get('slipGrade')
    if js_truthy(g) and js_truthy(settings.get('hinted')):
        g = min(g, 2)
    r['grade'] = g
    if dir == 'recall':
        r['expected'] = card['meaning']
    elif card['lang'] == 'zh':
        r['expected'] = card['reading'] + '  ' + card['term'] if card.get('reading') else card['term']
    else:
        r['expected'] = card['term']
    return r


# ---------------------------------------------------------------- scheduling (FSRS-5, in whole days)

W = [0.4072, 1.1829, 3.1262, 15.4722, 7.2102, 0.5316, 1.0651, 0.0234, 1.616, 0.1544, 1.0824, 1.9813, 0.0953, 0.2975, 2.2042, 0.2407, 2.9466, 0.5034, 0.6567]
DECAY = -0.5
FACTOR = math.pow(0.9, 1 / DECAY) - 1


def init_stability(g):
    return max(W[g - 1], 0.1)


def init_difficulty(g):
    return min(max(W[4] - math.exp(W[5] * (g - 1)) + 1, 1), 10)


def forgetting(elapsed, s):
    return math.pow(1 + FACTOR * elapsed / s, DECAY)


def next_interval(s, retention):
    i = s / FACTOR * (math.pow(retention, 1 / DECAY) - 1)
    return min(max(js_round(i), 1), 36500)


def next_difficulty(d, g):
    nxt = d - W[6] * (g - 3)
    return min(max(W[7] * init_difficulty(4) + (1 - W[7]) * nxt, 1), 10)


def short_term(s, g):
    return s * math.exp(W[17] * (g - 3 + W[18]))


def recall_stability(d, s, r, g):
    return s * (1 + math.exp(W[8]) * (11 - d) * math.pow(s, -W[9]) * (math.exp((1 - r) * W[10]) - 1) * (W[15] if g == 2 else 1) * (W[16] if g == 4 else 1))


def forget_stability(d, s, r):
    return W[11] * math.pow(d, -W[12]) * (math.pow(s + 1, W[13]) - 1) * math.exp((1 - r) * W[14])


# st uses day numbers: {st, s, d, reps, lapses, last, due, ivl}
def review_state(st, g, today, retention=None):
    ret = retention or 0.9
    prev = st if js_truthy(st) and st.get('st') and st['st'] != 'new' else {'st': 'new', 'reps': 0, 'lapses': 0}
    out = {'st': prev['st'], 's': prev.get('s'), 'd': prev.get('d'), 'reps': (prev.get('reps') or 0) + 1, 'lapses': prev.get('lapses') or 0, 'last': today, 'due': today, 'ivl': 0}
    if prev['st'] == 'new':
        out['d'] = init_difficulty(g)
        out['s'] = init_stability(g)
        if g == 4:
            out['st'] = 'review'
            out['ivl'] = next_interval(out['s'], ret)
        else:
            out['st'] = 'learning'
    elif prev['st'] in ('learning', 'relearning'):
        out['d'] = next_difficulty(prev['d'], g)
        out['s'] = short_term(prev['s'], g)
        if g <= 2:
            out['st'] = prev['st']
        elif g == 3:
            out['st'] = 'review'
            out['ivl'] = next_interval(out['s'], ret)
        else:
            out['st'] = 'review'
            out['ivl'] = max(next_interval(out['s'], ret), next_interval(short_term(prev['s'], 3), ret) + 1)
    else:
        r = forgetting(max(0, _n(today) - _n(prev.get('last'))), prev['s'])
        out['d'] = next_difficulty(prev['d'], g)
        if g == 1:
            out['s'] = forget_stability(prev['d'], prev['s'], r)
            out['st'] = 'relearning'
            out['lapses'] += 1
        else:
            sh, sg, se = recall_stability(prev['d'], prev['s'], r, 2), recall_stability(prev['d'], prev['s'], r, 3), recall_stability(prev['d'], prev['s'], r, 4)
            hard, good = next_interval(sh, ret), next_interval(sg, ret)
            hard = min(hard, good)
            good = max(good, hard + 1)
            easy = max(next_interval(se, ret), good + 1)
            out['st'] = 'review'
            out['s'] = sh if g == 2 else sg if g == 3 else se
            out['ivl'] = hard if g == 2 else good if g == 3 else easy
    out['s'] = round6(out['s'])
    out['d'] = round6(out['d'])
    out['due'] = _n(today) + out['ivl']
    return out


def to_days(st):
    if not js_truthy(st):
        return None
    out = dict(st)
    out['last'] = day_num(st['last']) if js_truthy(st.get('last')) else None
    out['due'] = day_num(st['due']) if js_truthy(st.get('due')) else None
    return out


def to_iso(st):
    out = dict(st)
    out['last'] = day_str(st['last'])
    out['due'] = day_str(st['due'])
    return out


def get_state(project, id, dir):
    s = project['states'].get(id)
    return s[dir] if js_truthy(s) and js_truthy(s.get(dir)) else None


def preview_intervals(project, id, dir, today):
    st = to_days(get_state(project, id, dir))
    t = day_num(today)
    return {g: review_state(st, g, t, project['settings'].get('retention'))['ivl'] for g in (1, 2, 3, 4)}


def retrievability(st, today):
    if not js_truthy(st) or not st.get('st') or st['st'] == 'new' or not st.get('s'):
        return None
    return forgetting(max(0, _n(day_num(today)) - _n(day_num(st.get('last')))), st['s'])


def dirs_for(settings):
    d = settings.get('directions')
    return ['recall'] if d == 'recall' else ['produce'] if d == 'produce' else ['recall', 'produce']


def in_scope(card, settings):
    if js_truthy(card.get('suspended')):
        return False
    if settings.get('langs') and card['lang'] not in settings['langs']:
        return False
    if settings.get('tags') and not any(t in settings['tags'] for t in card['tags']):
        return False
    return True


# Today's drill: what is due, then a few new words mixed in. Writing a word unlocks the day after you first read it.
# New words take turns between your languages, in the order each list was brought in.
def alternate(items):
    groups = {}
    for x in items:
        groups.setdefault(x['lang'], []).append(x)
    out = []
    gs = list(groups.values())
    longest = max([0] + [len(g) for g in gs])
    for i in range(longest):
        for g in gs:
            if i < len(g):
                out.append(g[i])
    return out


def build_queue(project, today):
    settings = default_settings()
    settings.update(project.get('settings') or {})
    t = day_num(today)
    dirs = dirs_for(settings)
    due, fresh, unlocked = [], [], []
    new_today = len([e for e in project['log'] if e.get('t') == today and e.get('st') == 'n' and e.get('d') == 'r'])
    for order, card in enumerate(project['cards']):
        if not in_scope(card, settings):
            continue
        for dir in dirs:
            st = to_days(get_state(project, card['id'], dir))
            if not st or st.get('st') == 'new':
                if dir == 'recall':
                    fresh.append({'id': card['id'], 'dir': dir, 'kind': 'new', 'order': order, 'lang': card['lang']})
                else:
                    rec = to_days(get_state(project, card['id'], 'recall'))
                    if 'recall' not in dirs or (rec and rec.get('st') != 'new' and _n(rec['last']) < _n(t)):
                        unlocked.append({'id': card['id'], 'dir': dir, 'kind': 'new', 'order': order})
            elif _n(st['due']) <= _n(t):
                due.append({'id': card['id'], 'dir': dir, 'kind': st.get('st'), 'due': st['due'], 'key': fnv1a(card['id'] + dir + js_str(today))})

    def rank(k):
        return 0 if k in ('learning', 'relearning') else 1

    def cmp(a, b):
        return rank(a['kind']) - rank(b['kind']) or _n(a['due']) - _n(b['due']) or js_cmp(a['key'], b['key'])

    due.sort(key=cmp_to_key(cmp))
    reviews = [{'id': x['id'], 'dir': x['dir'], 'kind': x['kind']} for x in _arr_slice(due, 0, settings['maxReviews'])]
    new_written = len([e for e in project['log'] if e.get('t') == today and e.get('st') == 'n' and e.get('d') == 'p'])
    allowance = max(0, settings['newPerDay'] - new_today)
    news = [{'id': x['id'], 'dir': x['dir'], 'kind': 'new'} for x in _arr_slice(unlocked, 0, max(0, settings['newPerDay'] - new_written)) + _arr_slice(alternate(fresh), 0, allowance)]
    queue = []
    ri = ni = 0
    while ri < len(reviews) or ni < len(news):
        k = 0
        while k < 3 and ri < len(reviews):
            queue.append(reviews[ri])
            ri += 1
            k += 1
        if ni < len(news):
            queue.append(news[ni])
            ni += 1
    return queue


# Record an answer: new memory state for the card, plus one line in the review log.
# Extra practice (weak letters, stubborn words) is logged for Patterns but leaves the schedule alone.
def grade_item(project, item, grade, today, mark=None, typed=UNDEF, practice=False, mode=None):
    prev = get_state(project, item['id'], item['dir'])
    before = prev.get('st') if prev else 'new'
    if practice:
        pe = {'t': today, 'c': item['id'], 'd': 'r' if item['dir'] == 'recall' else 'p', 'g': grade,
              'v': mark.get('verdict', UNDEF) if js_truthy(mark) else 'self', 'st': 'p'}
        pe = _clean(pe)
        if mode:
            pe['m'] = mode
        if typed is not UNDEF and typed is not None and js_trim(js_str(typed)):
            pe['a'] = js_slice(squash(typed), 0, 80)
        if js_truthy(mark) and item['dir'] == 'produce' and js_truthy(mark.get('matched')):
            pe['e'] = mark['matched']
        if js_truthy(mark) and mark.get('slips'):
            pe['sl'] = mark['slips']
        project['log'].append(pe)
        return {'state': prev, 'requeue': False}
    nxt = review_state(to_days(prev), grade, day_num(today), project['settings'].get('retention'))
    if not js_truthy(project['states'].get(item['id'])):
        project['states'][item['id']] = {}
    project['states'][item['id']][item['dir']] = to_iso(nxt)
    entry = _clean({'t': today, 'c': item['id'], 'd': 'r' if item['dir'] == 'recall' else 'p', 'g': grade, 'v': mark.get('verdict', UNDEF) if js_truthy(mark) else 'self',
                    'st': {'new': 'n', 'learning': 'l', 'review': 'r', 'relearning': 'x'}.get(before, UNDEF)})
    if typed is not UNDEF and typed is not None and js_trim(js_str(typed)):
        entry['a'] = js_slice(squash(typed), 0, 80)
    if js_truthy(mark) and item['dir'] == 'produce' and js_truthy(mark.get('matched')):
        entry['e'] = mark['matched']
    if js_truthy(mark) and mark.get('slips'):
        entry['sl'] = mark['slips']
    project['log'].append(entry)
    return {'state': project['states'][item['id']][item['dir']], 'requeue': nxt['st'] in ('learning', 'relearning')}


# ---------------------------------------------------------------- words in something you are reading

def text_tokens(text):
    out = []
    start = None
    for i, ch in enumerate(text):
        cat = unicodedata.category(ch)
        if cat[0] in ('L', 'M'):
            if start is None:
                start = i
        elif start is not None:
            out.append({'w': text[start:i], 'i': start})
            start = None
    if start is not None:
        out.append({'w': text[start:], 'i': start})
    return out


def sentence_at(text, i):
    stop = '.!?\u3002\uff01\uff1f\n'
    a, b = i, i
    while a > 0 and text[a - 1] not in stop:
        a -= 1
    while b < len(text) and text[b] not in stop:
        b += 1
    return squash(text[a:min(len(text), b + 1)])[:160]


# Which words in a text you are not drilling yet. Czech and Slovak words change their endings, so a word
# counts as known when its first letters match a word in your deck ("vlakem" is "vlak"). Mandarin is split
# by the longest words your deck knows; unknown characters next to each other are kept together.
def words_in_text(project, text, lang=None):
    t = nfc(text)
    L = lang or guess_lang(t) or project['settings'].get('defaultLang') or 'cs'
    cards = [c for c in project['cards'] if c['lang'] == L and not js_truthy(c.get('suspended'))]
    known, unknown = {}, {}
    total = 0

    def add(table, word, i, card_id=None):
        e = table.get(word)
        if e:
            e['n'] += 1
        else:
            table[word] = {'word': word, 'n': 1, 'at': i, 'sentence': sentence_at(t, i), 'card': card_id or None}

    if L == 'zh':
        words = {}
        for c in cards:
            for w in term_alts(c['term']):
                x = re.sub(r'\s+', '', w)
                if re.search('[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]', x) and x not in words:
                    words[x] = c['id']
        longest = max([1] + [len(w) for w in words])
        for m in re.finditer('[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+', t):
            run = m.group(0)
            i = 0
            pending, pending_at = '', 0
            while i < len(run):
                hit = 0
                for n in range(min(longest, len(run) - i), 0, -1):
                    if run[i:i + n] in words:
                        hit = n
                        break
                if hit:
                    if pending:
                        add(unknown, pending, pending_at)
                        total += 1
                        pending = ''
                    w = run[i:i + hit]
                    add(known, w, m.start() + i, words[w])
                    total += 1
                    i += hit
                else:
                    if not pending:
                        pending_at = m.start() + i
                    pending += run[i]
                    i += 1
                    if len(pending) >= 4:
                        add(unknown, pending, pending_at)
                        total += 1
                        pending = ''
            if pending:
                add(unknown, pending, pending_at)
                total += 1
    else:
        stems = {}
        for c in cards:
            for w in term_alts(c['term']):
                for tok in text_tokens(lower(w)):
                    b = strip_marks(tok['w'])
                    k = b[:5] if len(b) > 5 else b
                    stems.setdefault(k, c['id'])
                    # káva -> kávu, kávy: a short word is also known by its stem without the last letter.
                    if 4 <= len(b) <= 5:
                        stems.setdefault(b[:-1], c['id'])

        def match(key):
            if key in stems:
                return stems[key]
            for k in range(min(5, len(key)), 2, -1):
                if len(key) - k <= 4 and key[:k] in stems:
                    return stems[key[:k]]
            return None

        for tok in text_tokens(t):
            w = lower(tok['w'])
            if len(w) < 2:
                continue
            total += 1
            cid = match(strip_marks(w))
            if cid:
                add(known, w, tok['i'], cid)
            else:
                add(unknown, w, tok['i'])

    def order(x):
        return (-x['n'], x['at'])
    kn = sorted(known.values(), key=order)
    un = sorted(unknown.values(), key=order)
    known_count = sum(x['n'] for x in kn)
    return {'lang': L, 'tokens': total, 'knownTokens': known_count, 'share': round6(known_count / total) if total else 0, 'known': kn, 'unknown': un}


# ---------------------------------------------------------------- ready by a date

def _imul(a, b):
    return (a * b) & 0xFFFFFFFF


# A small seeded random number generator, identical in the browser model.
def mulberry32(seed):
    state = [seed & 0xFFFFFFFF]

    def rnd():
        a = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        state[0] = a
        t = _imul(a ^ (a >> 15), 1 | a)
        t = ((t + _imul(t ^ (t >> 7), 61 | t)) & 0xFFFFFFFF) ^ t
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296
    return rnd


# How to know a list of words by a date (an exam, a trip, the end of a course). New words are spread over the
# days before it, leaving a few days at the end for revision only; then the schedule is played forward many
# times, remembering each word with the chance FSRS gives it, to estimate the daily load and how much of the
# list you would recall on the day. About 8 seconds an answer.
def plan_for_date(project, today, opts=None):
    o = {'target': None, 'lang': '', 'tag': '', 'minutes': 20, 'perDay': 0, 'runs': 16, 'secondsPerAnswer': 8}
    o.update({k: v for k, v in (opts or {}).items() if v is not UNDEF})
    t0, t1 = day_num(today), day_num(o['target'])
    if t1 is None:
        return {'error': 'Choose the date you want to be ready by.'}
    days = t1 - t0
    if days < 1:
        return {'error': 'Choose a date after today.'}
    if days > 730:
        return {'error': 'Choose a date within two years.'}
    retention = project['settings'].get('retention') or 0.9
    scope = [c for c in project['cards'] if not js_truthy(c.get('suspended')) and (not o['lang'] or c['lang'] == o['lang']) and (not o['tag'] or o['tag'] in c['tags'])]
    if not scope:
        return {'error': 'No words match that choice.'}
    dirs = dirs_for(project['settings'])

    def is_new(c):
        s = to_days(get_state(project, c['id'], dirs[0]))
        return not s or s.get('st') == 'new'
    fresh = alternate([{'id': c['id'], 'lang': c['lang']} for c in scope if is_new(c)])
    spare = min(7, days // 4)
    learn_days = max(1, days - spare)
    per_day = js_round(o['perDay']) if o['perDay'] and o['perDay'] > 0 else -(-len(fresh) // learn_days)
    new_days = -(-len(fresh) // per_day) if per_day else 0
    daily = [{'date': day_str(t0 + d), 'new': 0, 'reviews': 0, 'answers': 0} for d in range(days + 1)]
    recall_sum = 0
    rng = mulberry32(int(fnv1a(today + '|' + o['target'] + '|' + str(len(scope))), 16))
    runs = max(1, o['runs'])
    for _run in range(runs):
        sim = {}
        for c in scope:
            started = any((lambda st: bool(st) and st.get('st') != 'new')(to_days(get_state(project, c['id'], d))) for d in dirs)
            for d in dirs:
                st = to_days(get_state(project, c['id'], d))
                if st and st.get('st') != 'new':
                    sim[c['id'] + '|' + d] = dict(st)
                elif started:
                    sim[c['id'] + '|' + d] = {'st': 'new', 'due': t0, 'pending': True}
        for d in range(days + 1):
            day = t0 + d
            row = daily[d]
            for key in list(sim.keys()):
                st = sim[key]
                if st['due'] > day:
                    continue
                p = forgetting(max(0, day - st['last']), st['s']) if st['st'] == 'review' else 0.85
                g = 3 if rng() < p else 1
                nxt = review_state(st, g, day, retention)
                row['reviews'] += 1 / runs
                row['answers'] += 1 / runs
                # A miss or a word still being learnt comes back the same day until it sticks.
                k = 0
                while k < 3 and nxt['st'] in ('learning', 'relearning'):
                    nxt = review_state(nxt, 3 if rng() < 0.85 else 1, day, retention)
                    row['answers'] += 1 / runs
                    k += 1
                if nxt['st'] != 'review':
                    nxt = dict(nxt, due=day + 1)
                sim[key] = nxt
            if d < learn_days:
                for f in fresh[d * per_day:(d + 1) * per_day]:
                    for k, dr in enumerate(dirs):
                        key = f['id'] + '|' + dr
                        if k > 0:
                            sim[key] = {'st': 'new', 'due': day + 1, 'pending': True}
                            continue
                        st = review_state(None, 3, day, retention)
                        st = review_state(st, 3, day, retention)
                        sim[key] = st
                        row['new'] += 1 / runs
                        row['answers'] += 2 / runs
            # Writing a word starts the day after you first read it.
            for key in list(sim.keys()):
                st = sim[key]
                if not st.get('pending') or st['due'] > day:
                    continue
                s2 = review_state(None, 3, day, retention)
                s2 = review_state(s2, 3, day, retention)
                sim[key] = s2
                row['answers'] += 2 / runs
        r = 0
        n = 0
        for st in sim.values():
            if st.get('st') and st['st'] != 'new' and not st.get('pending'):
                r += forgetting(max(0, t1 - st['last']), st['s'])
                n += 1
        total = len(scope) * len(dirs)
        recall_sum += r / total if n else 0
    secs = o['secondsPerAnswer']
    out = [{'date': x['date'], 'new': js_round(x['new']), 'reviews': js_round(x['reviews']), 'answers': js_round(x['answers']), 'minutes': js_round(x['answers'] * secs / 60)} for x in daily]
    peak = out[0]
    for x in out[1:]:
        if x['minutes'] > peak['minutes']:
            peak = x
    avg = round6(sum(x['minutes'] for x in out) / len(out))
    last_new = day_str(t0 + min(new_days, learn_days) - 1) if new_days else None
    reach = min(len(fresh), per_day * learn_days) if per_day else 0
    return {
        'target': o['target'], 'today': today, 'days': days, 'words': len(scope), 'newWords': len(fresh), 'started': len(scope) - len(fresh),
        'perDay': per_day, 'newDays': min(new_days, learn_days), 'lastNewDate': last_new, 'spareDays': days - min(new_days, learn_days), 'reach': reach,
        'readiness': round6(recall_sum / runs), 'avgMinutes': avg, 'peakMinutes': peak['minutes'], 'peakDate': peak['date'],
        'budget': o['minutes'], 'fits': avg <= o['minutes'], 'daily': out, 'lang': o['lang'] or None, 'tag': o['tag'] or None,
    }


def plan_ics(plan, opts=None):
    o = {'time': '19:30'}
    o.update(opts or {})
    m = re.match(r'^(\d{1,2}):(\d{2})$', o['time'] or '')
    hh = '%02d' % min(23, int(m.group(1)) if m else 19)
    mm = '%02d' % min(59, int(m.group(2)) if m else 30)
    what = plan.get('tag') or (lang_name(plan['lang']) if plan.get('lang') else 'your words')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Hacek//Study plan//EN', 'CALSCALE:GREGORIAN', ics_fold('X-WR-CALNAME:' + ics_text('H\u00e1\u010dek plan: ' + what))]
    for d in plan['daily']:
        if not d['answers']:
            continue
        ds = d['date'].replace('-', '')
        length = max(10, min(120, d['minutes'] + 5))
        end_min = int(hh) * 60 + int(mm) + length
        end_date = day_str(day_num(d['date']) + end_min // 1440).replace('-', '')
        eh, em = '%02d' % (end_min % 1440 // 60), '%02d' % (end_min % 60)
        summary = 'H\u00e1\u010dek: ' + (str(d['new']) + ' new + ' if d['new'] else '') + 'about ' + str(d['reviews']) + ' review' + ('' if d['reviews'] == 1 else 's') + ' (' + (str(d['minutes']) if d['minutes'] else 'under 1') + ' min)'
        lines.extend(['BEGIN:VEVENT', 'UID:hacek-plan-' + ds + '-' + fnv1a(plan['target'] + what + ds) + '@hacek.invalid', 'DTSTAMP:' + plan['today'].replace('-', '') + 'T000000Z',
                      'DTSTART:' + ds + 'T' + hh + mm + '00', 'DTEND:' + end_date + 'T' + eh + em + '00', ics_fold('SUMMARY:' + ics_text(summary)),
                      ics_fold('DESCRIPTION:' + ics_text('Plan to know ' + what + ' by ' + long_date(plan['target']) + '. Estimated, not exact: open H\u00e1\u010dek for the real count.')), 'END:VEVENT'])
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


# ---------------------------------------------------------------- patterns in your answers

def analyse(project, today):
    settings = default_settings()
    settings.update(project.get('settings') or {})
    t = _n(day_num(today))
    by_id = {c['id']: c for c in project['cards']}
    letters, added = {}, {}
    iy, iy_opp = 0, 0
    tone_opp = {1: 0, 2: 0, 3: 0, 4: 0}
    conf = {e: {0: 0, 1: 0, 2: 0, 3: 0, 4: 0, 5: 0} for e in (1, 2, 3, 4)}
    verdicts = {}
    for e in project['log']:
        verdicts[js_str(e.get('v', UNDEF))] = verdicts.get(js_str(e.get('v', UNDEF)), 0) + 1
        card = by_id.get(e.get('c'))
        if not card or e.get('d') != 'p' or not js_truthy(e.get('e')):
            continue
        if card['lang'] == 'zh':
            if e.get('v') not in ('right', 'tone', 'override'):
                continue
            p = parse_pinyin(e['e'])
            if not p['ok']:
                continue
            for s in p['syllables']:
                if s['tone'] and s['tone'] != 5:
                    tone_opp[s['tone']] += 1
            for s in e.get('sl') or []:
                if s[0] in ('tone', 'tone-missing') and conf.get(s[1]):
                    conf[s[1]][s[2]] += 1
            continue
        if e.get('v') not in ('right', 'accent', 'spelling', 'override'):
            continue
        for cl in clusters(e['e']):
            b = base_of(cl)
            if b in ('i', 'y'):
                iy_opp += 1
            if not marks_of(cl):
                continue
            if cl not in letters:
                letters[cl] = {'letter': cl, 'mark': mark_name(marks_of(cl)), 'opp': 0, 'dropped': 0, 'swapped': 0, 'words': {}}
            letters[cl]['opp'] += 1
        for s in e.get('sl') or []:
            if s[0] in ('dropped', 'swapped'):
                L = letters.get(s[1])
                if not L:
                    continue
                L[s[0]] += 1
                L['words'][card['term']] = L['words'].get(card['term'], 0) + 1
                if s[0] == 'swapped':
                    L.setdefault('swaps', {})
                    L['swaps'][s[2]] = L['swaps'].get(s[2], 0) + 1
            elif s[0] == 'added':
                added[s[2]] = added.get(s[2], 0) + 1
            elif s[0] == 'iy':
                iy += 1

    def letter_entry(L):
        slips = L['dropped'] + L['swapped']
        words = sorted(L['words'], key=cmp_to_key(lambda a, b: L['words'][b] - L['words'][a] or (-1 if js_lt(a, b) else 1)))[:5]
        swap_to = sorted(L['swaps'], key=cmp_to_key(lambda a, b: L['swaps'][b] - L['swaps'][a] or (-1 if js_lt(a, b) else 1)))[0] if L.get('swaps') else None
        return {'letter': L['letter'], 'mark': L['mark'], 'opp': L['opp'], 'dropped': L['dropped'], 'swapped': L['swapped'], 'swapTo': swap_to, 'slips': slips, 'rate': round6(slips / L['opp']) if L['opp'] else 0, 'words': words}

    def letter_cmp(a, b):
        return b['slips'] - a['slips'] or b['rate'] - a['rate'] or (-1 if js_lt(a['letter'], b['letter']) else 1)

    letter_list = sorted((letter_entry(L) for L in letters.values()), key=cmp_to_key(letter_cmp))
    marks = {}
    for L in letter_list:
        m = marks.setdefault(L['mark'], {'mark': L['mark'], 'opp': 0, 'slips': 0})
        m['opp'] += L['opp']
        m['slips'] += L['slips']
    tone_total = sum(tone_opp.values())
    tone_slips = []
    for e in (1, 2, 3, 4):
        for tn in (0, 1, 2, 3, 4, 5):
            if conf[e][tn]:
                tone_slips.append({'e': e, 't': tn, 'n': conf[e][tn]})
    tone_slips.sort(key=cmp_to_key(lambda a, b: b['n'] - a['n'] or a['e'] - b['e'] or a['t'] - b['t']))

    # Retention: first answer of the day on cards that were already learnt.
    seen = set()
    ret = {'all': [0, 0], 'recall': [0, 0], 'produce': [0, 0]}
    ret_lang = {}
    for e in project['log']:
        if e.get('st') != 'r':
            continue
        k = js_str(e.get('c', UNDEF)) + js_str(e.get('d', UNDEF)) + js_str(e.get('t', UNDEF))
        if k in seen:
            continue
        seen.add(k)
        card = by_id.get(e.get('c'))
        ok = 1 if _n(e.get('g')) >= 2 else 0
        dir = 'recall' if e.get('d') == 'r' else 'produce'
        ret['all'][0] += 1
        ret['all'][1] += ok
        ret[dir][0] += 1
        ret[dir][1] += ok
        if card:
            r = ret_lang.setdefault(card['lang'], [0, 0])
            r[0] += 1
            r[1] += ok

    fails, reviews = {}, {}
    for e in project['log']:
        reviews[e.get('c')] = reviews.get(e.get('c'), 0) + 1
        if e.get('g') == 1:
            fails[e.get('c')] = fails.get(e.get('c'), 0) + 1
    leeches = []
    for c in project['cards']:
        s = _or(project['states'].get(c['id']), {})
        lapses = max((s['recall'].get('lapses') or 0) if js_truthy(s.get('recall')) else 0, (s['produce'].get('lapses') or 0) if js_truthy(s.get('produce')) else 0)
        f, n = fails.get(c['id'], 0), reviews.get(c['id'], 0)
        if lapses >= settings['leechLapses'] or (n >= 6 and f / n >= 0.5):
            leeches.append({'id': c['id'], 'term': c['term'], 'meaning': c['meaning'], 'lang': c['lang'], 'lapses': lapses, 'fails': f, 'reviews': n, 'suspended': js_truthy(c.get('suspended'))})
    leeches.sort(key=cmp_to_key(lambda a, b: b['fails'] - a['fails'] or b['lapses'] - a['lapses'] or (-1 if js_lt(a['term'], b['term']) else 1)))

    forecast = [{'date': day_str(t + i), 'due': 0} for i in range(30)]
    learnt, r_sum, r_n, started = 0, 0, 0, 0
    for c in project['cards']:
        if js_truthy(c.get('suspended')):
            continue
        s = _or(project['states'].get(c['id']), {})
        any_state = False
        for dir in ('recall', 'produce'):
            st = s.get(dir)
            if not js_truthy(st) or st.get('st') == 'new':
                continue
            any_state = True
            due = _n(day_num(st.get('due')))
            i = max(due, t) - t
            if i < 30:
                forecast[i]['due'] += 1
            if st.get('st') == 'review':
                learnt += 1
                r = retrievability(st, today)
                if r is not None:
                    r_sum += r
                    r_n += 1
        if any_state:
            started += 1
    activity = []
    by_day = {}
    for e in project['log']:
        d = by_day.setdefault(js_str(e.get('t', UNDEF)), {'n': 0, 'ok': 0})
        d['n'] += 1
        if _n(e.get('g')) >= 3:
            d['ok'] += 1
    for i in range(27, -1, -1):
        d = day_str(t - i)
        activity.append({'date': d, 'reviews': by_day[d]['n'] if d in by_day else 0, 'right': by_day[d]['ok'] if d in by_day else 0})
    days = sorted(by_day, key=_u16)
    streak = 0
    i = 0 if today in by_day else 1
    while day_str(t - i) in by_day:
        streak += 1
        i += 1
    langs = {}
    for c in project['cards']:
        if not js_truthy(c.get('suspended')):
            langs[c['lang']] = langs.get(c['lang'], 0) + 1
    queue = build_queue(project, today)
    # The headline letter: the highest slip rate among letters you have written often enough to judge.
    judged = [L for L in letter_list if L['opp'] >= 15 and L['slips'] >= 3]
    judged.sort(key=cmp_to_key(lambda a, b: (b['rate'] > a['rate']) - (b['rate'] < a['rate']) or b['slips'] - a['slips'] or (-1 if a['letter'] < b['letter'] else 1)))
    top = judged[0] if judged else next((L for L in letter_list if L['opp'] >= 3 and L['slips'] > 0), None)
    return {
        'cards': len([c for c in project['cards'] if not js_truthy(c.get('suspended'))]), 'suspended': len([c for c in project['cards'] if js_truthy(c.get('suspended'))]),
        'langs': langs, 'started': started, 'learnt': learnt, 'meanRecall': round6(r_sum / r_n) if r_n else None,
        'dueToday': len([q for q in queue if q['kind'] != 'new']), 'newToday': len([q for q in queue if q['kind'] == 'new']),
        'answers': len(project['log']), 'daysActive': len(days), 'firstDay': days[0] if days else None, 'lastDay': days[-1] if days else None, 'streak': streak,
        'verdicts': verdicts, 'letters': letter_list, 'marks': sorted(marks.values(), key=cmp_to_key(lambda a, b: b['slips'] - a['slips'] or (-1 if js_lt(a['mark'], b['mark']) else 1))),
        'added': [{'letter': k, 'n': added[k]} for k in sorted(added, key=_u16)], 'iy': {'slips': iy, 'opp': iy_opp},
        'tones': {'opp': tone_opp, 'total': tone_total, 'matrix': conf, 'slips': tone_slips},
        'retention': {'all': ret['all'], 'recall': ret['recall'], 'produce': ret['produce'], 'byLang': ret_lang},
        'leeches': leeches, 'forecast': forecast, 'activity': activity, 'top': top
    }


# ---------------------------------------------------------------- things to take away

def esc(s):
    return js_str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


_TABS_NEWLINES = jsre(r'[\t\r\n]+')


def flat(s):
    return squash(_TABS_NEWLINES.sub(' ', js_str(s) if js_truthy(s) else ''))


_ANKI_SPECIAL = jsre('["\\t\\n]')


def anki_field(s):
    return '"' + s.replace('"', '""') + '"' if _ANKI_SPECIAL.search(s) else s


def pick_cards(project, filt=None):
    f = filt or {}
    return [c for c in project['cards'] if not js_truthy(c.get('suspended')) and (not f.get('lang') or c['lang'] == f['lang']) and (not f.get('tag') or f['tag'] in c['tags'])]


def to_anki(project, filt=None):
    lines = ['#separator:tab', '#html:true', '#notetype:Basic (and reversed card)', '#deck column:3', '#tags column:4']
    for c in pick_cards(project, filt):
        front = esc(flat(c['term'])) + ('<br>' + esc(flat(c['reading'])) if c.get('reading') else '')
        back = esc(flat(c['meaning'])) + ('<br><small>' + esc(flat(c['notes'])) + '</small>' if c.get('notes') else '')
        deck = 'H\u00e1\u010dek::' + lang_name(c['lang'])
        tags = ' '.join(['hacek'] + [_WS_RUN.sub('_', flat(t)) for t in c['tags']])
        lines.append('\t'.join(anki_field(x) for x in (front, back, deck, tags)))
    return '\n'.join(lines) + '\n'


def to_quizlet(project, filt=None):
    return '\n'.join(flat(c['term']) + (' (' + flat(c['reading']) + ')' if c.get('reading') else '') + '\t' + flat(c['meaning']) for c in pick_cards(project, filt)) + '\n'


_FORMULA_START = jsre(r'^([=+@]|-[\d=+@(])')
_CSV_SPECIAL = jsre('[",\\n\\r]')


def csv_cell(v):
    s = '' if v is None or v is UNDEF else js_str(v)
    if _FORMULA_START.search(s):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if _CSV_SPECIAL.search(s) else s


def to_csv(project, filt=None):
    head = ['id', 'language', 'word', 'pinyin', 'meaning', 'notes', 'tags', 'source', 'added', 'recall_state', 'recall_due', 'recall_stability_days', 'write_state', 'write_due', 'write_stability_days', 'lapses', 'suspended']
    rows = [head]
    f = {'all': True}
    f.update(filt or {})
    cards = pick_cards(project, f) + ([c for c in project['cards'] if js_truthy(c.get('suspended'))] if filt and js_truthy(filt.get('withSuspended')) else [])
    for c in cards:
        s = _or(project['states'].get(c['id']), {})
        r, p = _or(s.get('recall'), {}), _or(s.get('produce'), {})
        rows.append([c['id'], lang_name(c['lang']), c['term'], c['reading'], c['meaning'], c['notes'], _join('; ', c['tags']), c.get('source', UNDEF), c.get('added') or '',
                     r.get('st') or 'new', r.get('due') or '', '' if 's' not in r else r['s'], p.get('st') or 'new', p.get('due') or '', '' if 's' not in p else p['s'],
                     max(r.get('lapses') or 0, p.get('lapses') or 0), 'yes' if js_truthy(c.get('suspended')) else ''])
    return '\ufeff' + '\r\n'.join(','.join(csv_cell(x) for x in row) for row in rows) + '\r\n'


def ics_text(s):
    return js_str(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def ics_fold(line):
    out = []
    cur, nbytes = '', 0
    for ch in line:
        n = len(ch.encode('utf-8', 'surrogatepass'))
        if nbytes + n > 74:
            out.append(cur)
            cur = ' '
            nbytes = 1
        cur += ch
        nbytes += n
    out.append(cur)
    return '\r\n'.join(out)


_TIME_HM = jsre(r'^(\d{1,2}):(\d{2})$')


def to_ics(project, today, opts=None):
    o = {'time': project['settings'].get('reminderTime') or '19:30', 'days': 14, 'minutes': 15}
    o.update(opts or {})
    a = analyse(project, today)
    m = _TIME_HM.search(js_str(o['time']))
    hm = [m.group(0), m.group(1), m.group(2)] if m else [0, '19', '30']
    hh = js_str(min(23, js_to_number(hm[1]))).rjust(2, '0')
    mm = js_str(min(59, js_to_number(hm[2]))).rjust(2, '0')
    total = int(js_to_number(hh)) * 60 + math.trunc(js_to_number(mm) + _n(o['minutes']))
    end_days = total // 1440
    eh, em = '%02d' % (total % 1440 // 60), '%02d' % (total % 60)
    stamp = today.replace('-', '') + 'T000000Z'
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Hacek//Vocabulary reviews//EN', 'CALSCALE:GREGORIAN', 'X-WR-CALNAME:H\u00e1\u010dek reviews']
    events = 0
    for i, f in enumerate(_arr_slice(a['forecast'], 0, o['days'])):
        extra = a['newToday'] if i == 0 else project['settings'].get('newPerDay', UNDEF)
        if not f['due'] and not js_truthy(extra):
            continue
        d = f['date'].replace('-', '')
        summary = 'H\u00e1\u010dek: ' + js_str(f['due']) + ' review' + ('' if f['due'] == 1 else 's') + (' + up to ' + js_str(extra) + ' new' if js_truthy(extra) else '')
        lines.extend(['BEGIN:VEVENT', 'UID:hacek-' + d + '-' + fnv1a(js_str(len(project['cards'])) + ':' + d) + '@hacek.invalid', 'DTSTAMP:' + stamp,
                      'DTSTART:' + d + 'T' + hh + mm + '00', 'DTEND:' + day_str(day_num(f['date']) + end_days).replace('-', '') + 'T' + eh + em + '00', ics_fold('SUMMARY:' + ics_text(summary)),
                      ics_fold('DESCRIPTION:' + ics_text('Open your H\u00e1\u010dek deck and drill. Count worked out on ' + today + '; it changes as you review.')),
                      'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:PT0M', ics_fold('DESCRIPTION:' + ics_text(summary)), 'END:VALARM', 'END:VEVENT'])
        events += 1
    lines.append('END:VCALENDAR')
    return {'text': '\r\n'.join(lines) + '\r\n', 'events': events}


MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def long_date(iso):
    m = re.match(r'^(\d{4})-(\d{2})-(\d{2})', iso or '')
    return str(int(m.group(3))) + ' ' + MONTHS[int(m.group(2)) - 1] + ' ' + m.group(1) if m else js_str(iso)


TONE_WORDS = {0: 'no tone mark', 1: 'tone 1', 2: 'tone 2', 3: 'tone 3', 4: 'tone 4', 5: 'neutral tone'}


def slip_label(s):
    if s[0] == 'dropped':
        return mark_name(marks_of(s[1])) + ' missing on ' + s[1]
    if s[0] == 'swapped':
        return s[1] + ' written as ' + s[2]
    if s[0] == 'added':
        return 'extra accent: ' + s[2] + ' for ' + s[1]
    if s[0] == 'iy':
        return s[1] + ' written as ' + s[2]
    if s[0] == 'tone':
        return syllable_with_mark(s[3], s[1]) + ' written with ' + js_str(TONE_WORDS.get(s[2], UNDEF))
    if s[0] == 'tone-missing':
        return syllable_with_mark(s[3], s[1]) + ' written with no tone mark'
    return ' '.join('' if x is None or x is UNDEF else js_str(x) for x in s)


def session_summary(project, today):
    by_id = {c['id']: c for c in project['cards']}
    todays = [e for e in project['log'] if e.get('t') == today]
    if not todays:
        return 'No answers yet on ' + long_date(today) + '.'
    first = {}
    for e in todays:
        k = js_str(e.get('c', UNDEF)) + js_str(e.get('d', UNDEF))
        if k not in first:
            first[k] = e
    firsts = list(first.values())
    ok = len([e for e in firsts if _n(e.get('g')) >= 3])
    news = [c for c in (by_id.get(i) for i in dict.fromkeys(e.get('c') for e in todays if e.get('st') == 'n')) if c]
    slip_count = {}
    for e in todays:
        for s in e.get('sl') or []:
            k = slip_label(s)
            slip_count[k] = slip_count.get(k, 0) + 1
    shaky = [c for c in (by_id.get(i) for i in dict.fromkeys(e.get('c') for e in todays if e.get('g') == 1)) if c]
    lines = ['H\u00e1\u010dek, ' + long_date(today) + ': ' + str(len(todays)) + ' answers, ' + str(ok) + ' of ' + str(len(firsts)) + ' right first time (' + js_str(js_round(100 * ok / len(firsts))) + '%).']
    if news:
        lines.append('New words: ' + str(len(news)) + ' (' + ', '.join(c['term'] for c in news[:8]) + (', ...' if len(news) > 8 else '') + ').')
    sl = sorted(slip_count, key=cmp_to_key(lambda a, b: slip_count[b] - slip_count[a] or (-1 if js_lt(a, b) else 1)))
    if sl:
        lines.append('Slips: ' + '; '.join(k + (' (' + str(slip_count[k]) + ' times)' if slip_count[k] > 1 else '') for k in sl[:5]) + ('; and ' + str(len(sl) - 5) + ' more' if len(sl) > 5 else '') + '.')
    if shaky:
        lines.append('Still shaky: ' + ', '.join(c['term'] for c in shaky[:8]) + '.')
    return '\n'.join(lines)


def sheet_rows(project, filt=None):
    # Each sort key is worked out once: thousands of words sort in a blink.
    keyed = [(c['lang'] + '\u0000' + collation_key(c['term'], c['lang']), c) for c in pick_cards(project, filt)]
    keyed.sort(key=cmp_to_key(lambda a, b: js_cmp(a[0], b[0])))
    return [{'id': c['id'], 'lang': c['lang'], 'term': c['term'], 'reading': c['reading'], 'meaning': c['meaning'], 'notes': c['notes'], 'tags': c['tags']}
            for _, c in keyed]


# Practice words for your weakest letters: the ones you slipped on first, then others from your deck.
def practice_sets(project, analysis, limit=None):
    n = limit or 4
    out = []
    for L in _arr_slice([x for x in analysis['letters'] if x['slips'] > 0], 0, n):
        words = list(L['words'])
        for c in project['cards']:
            if not js_truthy(c.get('suspended')) and c['lang'] != 'zh' and L['letter'] in clusters(lower(c['term'])) and c['term'] not in words and len(words) < 10:
                words.append(c['term'])
        out.append({'letter': L['letter'], 'mark': L['mark'], 'slips': L['slips'], 'opp': L['opp'], 'words': words})
    return out


def template_csv():
    return ('\ufeffword,pinyin,meaning,notes,tags,language\r\n'
            + 'd\u011bkuji,,thank you,formal,Lesson 1,Czech\r\n'
            + '\u0159eka,,river,f.,Lesson 2,Czech\r\n'
            + '\u010fakujem,,thank you,,Phrases,Slovak\r\n'
            + '\u8c22\u8c22,xie4xie5,thank you,,HSK 1,Mandarin\r\n')


# ---------------------------------------------------------------- project files

def _json_ready(v):
    # Numbers as JSON.stringify writes them: 10 rather than 10.0, null for NaN and Infinity.
    if isinstance(v, float):
        if v != v or v in (math.inf, -math.inf):
            return None
        if v.is_integer() and abs(v) < 1e21:
            return int(v)
        return v
    if isinstance(v, dict):
        return {(js_str(k) if not isinstance(k, str) else k): _json_ready(x) for k, x in v.items() if x is not UNDEF}
    if isinstance(v, (list, tuple)):
        return [None if x is UNDEF else _json_ready(x) for x in v]
    return v


def serialise_project(project):
    return json.dumps(_json_ready(project), indent=1, ensure_ascii=False) + '\n'


def _reject_constant(name):
    raise ValueError(name)


def parse_project(text):
    try:
        p = json.loads(_BOM_START.sub('', js_str(text), count=1), parse_constant=_reject_constant)
    except ValueError:
        raise ValueError('This file is not valid JSON, so it cannot be a H\u00e1\u010dek deck.') from None
    if not isinstance(p, dict) or p.get('format') != 'hacek-project':
        raise ValueError('This file is not a saved H\u00e1\u010dek deck. To add words from it, bring it in under Words in instead.')
    if js_to_number(p.get('version', UNDEF)) > VERSION:
        raise ValueError('This deck was saved by a newer version of H\u00e1\u010dek.')
    out = empty_project(_or(p.get('asAt'), None))
    out['settings'] = default_settings()
    if isinstance(p.get('settings'), dict):
        out['settings'].update(p['settings'])

    def with_defaults(c):
        full = {'lang': 'xx', 'reading': '', 'meaning': '', 'notes': '', 'tags': [], 'source': '', 'line': 0, 'added': None}
        full.update(c)
        return full

    out['cards'] = [with_defaults(c) for c in p['cards'] if isinstance(c, dict) and js_truthy(c.get('id')) and js_truthy(c.get('term'))] if isinstance(p.get('cards'), list) else []
    # A JSON array is also an object to JavaScript; only a JSON object is kept here.
    out['states'] = p['states'] if isinstance(p.get('states'), dict) else {}
    out['log'] = [e for e in p['log'] if isinstance(e, dict) and js_truthy(e.get('c')) and js_truthy(e.get('t'))] if isinstance(p.get('log'), list) else []
    out['sources'] = p['sources'] if isinstance(p.get('sources'), list) else []
    if isinstance(p.get('aliases'), dict):
        out['aliases'] = p['aliases']
    return out


# Move every date in a saved deck by the same number of days (the bundled sample is kept current this way).
def rebase_project(project, today):
    if not project.get('asAt'):
        project['asAt'] = today
        return project
    shift = _n(day_num(today)) - _n(day_num(project['asAt']))
    if not shift:
        return project

    def mv(obj, key):
        if key in obj and js_truthy(obj[key]):
            obj[key] = add_days(obj[key], shift)

    for s in project['states'].values():
        for dir in ('recall', 'produce'):
            if js_truthy(s.get(dir)):
                mv(s[dir], 'due')
                mv(s[dir], 'last')
    for e in project['log']:
        mv(e, 't')
    for c in project['cards']:
        mv(c, 'added')
    for s in project['sources']:
        mv(s, 'at')
    project['asAt'] = today
    return project


__all__ = [
    'VERSION', 'nfc', 'strip_marks', 'squash', 'fnv1a', 'day_num', 'day_str', 'add_days', 'edit_distance', 'clusters', 'mark_name', 'collation_key', 'compare_terms',
    'decode_bytes', 'repair_mojibake', 'clean_field', 'parse_delimited', 'sniff_delimiter',
    'parse_pinyin', 'pinyin_marks', 'pinyin_numbers', 'looks_like_pinyin', 'syllable_with_mark', 'SYLLABLES',
    'guess_lang', 'lang_name', 'lang_from_name', 'letter_signals', 'LANGS',
    'detect_format', 'read_text', 'read_sheets', 'xlsx_sheets', 'zip_entries', 'split_grammar', 'map_columns',
    'empty_project', 'default_settings', 'entries_to_cards', 'merge_cards', 'import_text', 'import_sheets', 'card_key',
    'run_checks', 'apply_fix', 'apply_safe_fixes', 'meaning_alts', 'term_alts', 'core_meaning',
    'mark_answer', 'review_state', 'preview_intervals', 'retrievability', 'build_queue', 'grade_item', 'get_state', 'next_interval',
    'analyse', 'session_summary', 'slip_label', 'to_anki', 'to_quizlet', 'to_csv', 'to_ics', 'sheet_rows', 'practice_sets', 'template_csv',
    'serialise_project', 'parse_project', 'rebase_project', 'FORMAT_LABELS'
]
