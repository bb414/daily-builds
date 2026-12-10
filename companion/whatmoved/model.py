"""What moved: the model, ported from src/model.js.

Pure functions with no file or network access. For the same input every
number, string and ordering matches the JavaScript in the app; the agreement
test (tests/test_agreement.py) runs both and compares them. Money is held in
whole pence (minor units) so sums are exact; dates are ISO strings
(YYYY-MM-DD) so they compare as text.

The port keeps the JavaScript's shapes: tables, deals, pairs and issues are
dicts with the same camelCase keys. Where JavaScript and Python differ (regex
whitespace and \\b, rounding, number formatting, string order, object key
order) small helpers below reproduce the JavaScript behaviour.
"""

import base64
import codecs
import io
import json
import math
import re
import unicodedata
import zipfile
from datetime import datetime, timezone
from decimal import ROUND_HALF_UP, Decimal
from functools import cmp_to_key

VERSION = 1
_NAN = float('nan')
_INF = float('inf')

# ------------------------------------------------------------ JavaScript behaviour

# What JavaScript counts as white space in \s and String.prototype.trim.
_WS_CHARS = ('\t\n\x0b\x0c\r \xa0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b))
             + '\u2028\u2029\u202f\u205f\u3000\ufeff')
_WS_CLASS = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_DOT = r'[^\n\r\u2028\u2029]'


def _rx(src, flags=''):
    """Compiles a JavaScript regex source with JavaScript meaning.

    \\s becomes JavaScript's white space set, '.' stops at JavaScript's line
    terminators, '$' means the very end of the text, and \\d, \\w and \\b
    are ASCII only (re.ASCII), as they are in JavaScript.
    """
    out = []
    i = 0
    in_class = False
    while i < len(src):
        c = src[i]
        if c == '\\':
            nxt = src[i + 1]
            if nxt == 's':
                out.append(_WS_CLASS if in_class else '[' + _WS_CLASS + ']')
            elif nxt == 'S' and not in_class:
                out.append('[^' + _WS_CLASS + ']')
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
        elif c == '.':
            out.append(_DOT)
        elif c == '$':
            out.append(r'\Z')
        else:
            out.append(c)
        i += 1
    f = re.ASCII | (re.IGNORECASE if 'i' in flags else 0)
    return re.compile(''.join(out), f)


def js_trim(s):
    """String.prototype.trim."""
    return s.strip(_WS_CHARS)


def _jt(v):
    """JavaScript truthiness."""
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def js_num_str(x):
    """Number.prototype.toString for a number (shortest round-trip digits)."""
    if isinstance(x, bool):
        return 'true' if x else 'false'
    if isinstance(x, int) and abs(x) < 10 ** 21:
        return str(x)
    x = float(x)
    if x != x:
        return 'NaN'
    if x in (_INF, -_INF):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    sign = '-' if x < 0 else ''
    r = repr(abs(x))
    if 'e' in r:
        mant, exp = r.split('e')
        exp = int(exp)
    else:
        mant, exp = r, 0
    ip, _, fp = mant.partition('.')
    digits = ip + fp
    point = len(ip) + exp
    stripped = digits.lstrip('0')
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip('0') or '0'
    k, n = len(digits), point
    if k <= n <= 21:
        s = digits + '0' * (n - k)
    elif 0 < n <= 21:
        s = digits[:n] + '.' + digits[n:]
    elif -6 < n <= 0:
        s = '0.' + '0' * (-n) + digits
    else:
        e = n - 1
        es = ('+' if e >= 0 else '-') + str(abs(e))
        s = digits + 'e' + es if k == 1 else digits[0] + '.' + digits[1:] + 'e' + es
    return sign + s


def js_str(v):
    """String(v)."""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return js_num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None else js_str(x) for x in v)
    return '[object Object]'


_PARSE_FLOAT = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)', re.ASCII)
_NUMBER_LIT = re.compile(r'[+-]?(?:Infinity|(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)\Z', re.ASCII)


def parse_float(s):
    """parseFloat: reads a numeric prefix, so '12abc' gives 12; NaN when there is none."""
    s = js_str(s).lstrip(_WS_CHARS)
    m = _PARSE_FLOAT.match(s)
    if not m:
        return _NAN
    t = m.group(0)
    if t.endswith('Infinity'):
        return -_INF if t[0] == '-' else _INF
    return float(t)


def js_to_number(v):
    """The unary + operator (Number(v)); None stands for undefined, so NaN."""
    if v is None:
        return _NAN
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    s = js_trim(js_str(v))
    if s == '':
        return 0
    for prefix, base in (('0x', 16), ('0o', 8), ('0b', 2)):
        if s[:2].lower() == prefix:
            try:
                return int(s[2:], base) if re.fullmatch(r'[0-9a-fA-F]+', s[2:], re.ASCII) else _NAN
            except ValueError:
                return _NAN
    if _NUMBER_LIT.match(s):
        if s.endswith('Infinity'):
            return -_INF if s[0] == '-' else _INF
        return float(s)
    return _NAN


def _finite(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (_INF, -_INF)


def js_round(x):
    """Math.round: halves go towards plus infinity."""
    if not _finite(x):
        return x
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def js_to_fixed(x, digits):
    """Number.prototype.toFixed (ties go away from zero, on the exact binary value)."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return js_str(x)
    x = float(x)
    neg = x < 0
    q = Decimal(abs(x)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return ('-' if neg else '') + format(q, 'f')


def js_slice(s, start, end):
    """String.prototype.slice(start, end) for non-negative indexes, counted in UTF-16 units."""
    if not re.search('[\U00010000-\U0010ffff]', s):
        return s[start:end]
    u = s.encode('utf-16-le', 'surrogatepass')
    return u[2 * start:2 * end].decode('utf-16-le', 'surrogatepass')


def _u16(s):
    """Sort key giving JavaScript's string order (UTF-16 code units)."""
    return s.encode('utf-16-be', 'surrogatepass')


def round_half_up(x):
    """Math.floor(x + 0.5); NaN and infinities pass through as they do in JavaScript."""
    if not _finite(x):
        return x
    return math.floor(x + 0.5)


def cmp_text(a, b):
    """Plain string order as JavaScript's < compares strings."""
    if a is None or b is None:
        return 0
    ka, kb = _u16(a), _u16(b)
    return -1 if ka < kb else 1 if ka > kb else 0


_INDEX_KEY = re.compile(r'(?:0|[1-9][0-9]*)\Z', re.ASCII)


def _okeys(d):
    """Object.keys order: integer-like keys first, in number order, then the rest as inserted."""
    keys = list(d.keys())
    idx = [k for k in keys if isinstance(k, str) and _INDEX_KEY.match(k) and int(k) < 2 ** 32 - 1]
    if not idx:
        return keys
    rest = [k for k in keys if k not in set(idx)]
    return sorted(idx, key=int) + rest


def _num(v):
    """null in a JavaScript number comparison counts as 0."""
    return 0 if v is None else v


def _ge(a, b):
    """a >= b as JavaScript compares two numbers (null as 0, NaN never true)."""
    return _num(a) >= _num(b)


def _str_lt(a, b):
    """a < b for an ISO string a and a possibly missing string b (false when b is missing)."""
    return a is not None and b is not None and a < b


def _str_gt(a, b):
    return a is not None and b is not None and a > b


def _str_ge(a, b):
    return a is not None and b is not None and a >= b


# ------------------------------------------------------------ text

_ACCENTS = re.compile('[\u0300-\u036f]')
_NBSP = re.compile('[\u00a0\u2007\u202f]')
_WS_RUN = _rx(r'\s+')
_NON_ALNUM = re.compile('[^a-z0-9]+')


def strip_accents(s):
    return _ACCENTS.sub('', unicodedata.normalize('NFD', js_str(s)))


def clean(s):
    if s is None:
        return ''
    return js_trim(_WS_RUN.sub(' ', _NBSP.sub(' ', js_str(s))))


_HDR_PREFIX = _rx(r'^(deal|opportunity|opp)\s*[-:]\s*')
_HDR_WORD = _rx(r'^(deal|opportunity|opp) (.+)$')


def norm_header(h):
    s = strip_accents(clean(h)).lower().replace('&', ' and ')
    s = _HDR_PREFIX.sub('', s, count=1)
    s = js_trim(_NON_ALNUM.sub(' ', s))
    m = _HDR_WORD.search(s)
    if m:
        s = m.group(2)
    return s


COMPANY_TAIL = _rx(r'\b(ltd|limited|plc|llp|llc|inc|incorporated|co|company|group|gmbh|sa|bv|pte|pty)\b\.?')


_NORM_CACHE = {}


def norm_key(s):
    """Names and companies compared loosely; remembered, as large exports ask for the same names many times."""
    k = '' if s is None else (s if isinstance(s, str) else js_str(s))
    v = _NORM_CACHE.get(k)
    if v is None:
        t = strip_accents(clean(k)).lower().replace('&', ' and ')
        t = _NON_ALNUM.sub(' ', t)
        t = COMPANY_TAIL.sub(' ', t)
        v = js_trim(_WS_RUN.sub(' ', t))
        if len(_NORM_CACHE) > 200000:
            _NORM_CACHE.clear()
        _NORM_CACHE[k] = v
    return v


def bigrams(s):
    t = s.replace(' ', '')
    return [t[i:i + 2] for i in range(len(t) - 1)]


def similarity(a, b):
    """Dice coefficient on character pairs: 1 for the same text, 0 for nothing shared."""
    a = norm_key(a)
    b = norm_key(b)
    if not a and not b:
        return 1
    if a == b:
        return 1
    x, y = bigrams(a), bigrams(b)
    if not x or not y:
        return 0
    counts = {}
    for g in x:
        counts[g] = counts.get(g, 0) + 1
    both = 0
    for g in y:
        c = counts.get(g, 0)
        if c > 0:
            both += 1
            counts[g] = c - 1
    return (2 * both) / (len(x) + len(y))


# ------------------------------------------------------------ CSV

def strip_bom(text):
    return text[1:] if text[:1] == '\ufeff' else text


def sniff_delimiter(text):
    lines = []
    cur = []
    q = False
    i = 0
    n = len(text)
    while i < n and len(lines) < 40:
        c = text[i]
        if c == '"':
            q = not q
        if not q and (c == '\n' or c == '\r'):
            s = ''.join(cur)
            if js_trim(s):
                lines.append(s)
            cur = []
        else:
            cur.append(c)
        i += 1
    s = ''.join(cur)
    if js_trim(s) and len(lines) < 40:
        lines.append(s)
    best, best_score = ',', -1
    for d in (',', ';', '\t', '|'):
        counts = []
        for line in lines:
            k = 0
            inq = False
            for c in line:
                if c == '"':
                    inq = not inq
                elif c == d and not inq:
                    k += 1
            counts.append(k)
        with_any = [k for k in counts if k > 0]
        if not with_any:
            continue
        mx = max(with_any)
        mode_like = len([k for k in with_any if k == mx])
        score = mode_like * 10 + len(with_any) + mx / 100
        if score > best_score:
            best_score, best = score, d
    return best


def parse_csv(text, delim=None):
    text = strip_bom(js_str(text) if _jt(text) else '')
    d = delim or sniff_delimiter(text)
    rows = []
    row = []
    field = ''
    i = 0
    n = len(text)
    q = False
    plain = re.compile('[^"\r\n' + re.escape(d) + ']+')
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field += '"'
                    i += 2
                    continue
                q = False
                i += 1
                continue
            j = text.find('"', i)
            if j < 0:
                j = n
            field += text[i:j]
            i = j
            continue
        if c == '"' and js_trim(field) == '':
            q = True
            field = ''
            i += 1
            continue
        if c == d:
            row.append(field)
            field = ''
            i += 1
            continue
        if c == '\r' or c == '\n':
            row.append(field)
            rows.append(row)
            row = []
            field = ''
            if c == '\r' and i + 1 < n and text[i + 1] == '\n':
                i += 1
            i += 1
            continue
        m = plain.match(text, i)
        if m:
            field += m.group(0)
            i = m.end()
        else:
            field += c
            i += 1
    if field != '' or row:
        row.append(field)
        rows.append(row)
    return {'rows': rows, 'delimiter': d}


_CSV_QUOTE = _rx('[",\r\n]')
_CSV_EDGE = _rx(r'^\s|\s$')


def csv_cell(v):
    s = '' if v is None else js_str(v)
    if _CSV_QUOTE.search(s) or _CSV_EDGE.search(s):
        return '"' + s.replace('"', '""') + '"'
    return s


def to_csv(rows):
    return '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


# ------------------------------------------------------------ XLSX (read)

def unzip(data):
    """Reads the .xml and .rels entries of a zip file as text."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(bytes(data)))
    except zipfile.BadZipFile:
        raise ValueError('This is not a readable .xlsx file (no zip directory found).')
    out = {}
    with zf:
        for info in zf.infolist():
            if not re.search(r'\.xml\Z|\.rels\Z', info.filename):
                continue
            out[info.filename] = zf.read(info).decode('utf-8-sig', 'replace')
    return out


def _xml_char(n):
    """safeCodePoint: the character, or U+FFFD when the number is no character at all."""
    return chr(n) if 0 <= n <= 0x10ffff else '�'


def xml_decode(s):
    s = s.replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"').replace('&apos;', "'")
    s = re.sub(r'&#(\d+);', lambda m: _xml_char(int(m.group(1))), s, flags=re.ASCII)
    s = re.sub(r'&#x([0-9a-f]+);', lambda m: _xml_char(int(m.group(1), 16)), s, flags=re.ASCII | re.IGNORECASE)
    return s.replace('&amp;', '&')


def col_index(ref):
    m = re.match('[A-Z]+', ref)
    n = 0
    for c in m.group(0):
        n = n * 26 + (ord(c) - 64)
    return n - 1


_SI = _rx(r'<si>([\s\S]*?)<\/si>')
_PHONETIC = _rx(r'<rPh\b[\s\S]*?<\/rPh>')
_T = _rx(r'<t[^>]*>([\s\S]*?)<\/t>')
_REL1 = _rx(r'<Relationship[^>]*Id="([^"]+)"[^>]*Target="([^"]+)"')
_REL2 = _rx(r'<Relationship[^>]*Target="([^"]+)"[^>]*Id="([^"]+)"')
_SHEET = _rx(r'<sheet\b[^>]*?name="([^"]*)"[^>]*?r:id="([^"]+)"')
_SHEET_FILE = _rx(r'^xl\/worksheets\/sheet\d+\.xml$')
_ROW = _rx(r'<row\b([^>]*?)(?:\/>|>([\s\S]*?)<\/row>)')
_ROW_NUMBER = _rx(r'\br="(\d+)"')
_CELL = _rx(r'<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)')
_CELL_REF = _rx(r'r="([A-Z]+\d+)"')
_CELL_TYPE = _rx(r't="([^"]+)"')
_CELL_V = _rx(r'<v>([\s\S]*?)<\/v>')


def _rel_target(t):
    return re.sub(r'^/', '', re.sub(r'^/?xl/', '', t, count=1), count=1)


def read_xlsx(data):
    """Returns [{name, rows}] for each sheet with anything in it. Dates stay as Excel serial numbers."""
    x = unzip(data)
    shared = []
    for m in _SI.finditer(x.get('xl/sharedStrings.xml') or ''):
        body = _PHONETIC.sub('', m.group(1))  # phonetic readings are not part of the text
        shared.append(xml_decode(''.join(t.group(1) for t in _T.finditer(body))))
    wb = x.get('xl/workbook.xml') or ''
    rels = x.get('xl/_rels/workbook.xml.rels') or ''
    target = {}
    for m in _REL1.finditer(rels):
        target[m.group(1)] = _rel_target(m.group(2))
    for m in _REL2.finditer(rels):
        target[m.group(2)] = _rel_target(m.group(1))
    sheets = []
    for m in _SHEET.finditer(wb):
        sheets.append({'name': xml_decode(m.group(1)), 'path': 'xl/' + (target.get(m.group(2)) or '')})
    if not sheets:
        names = sorted((k for k in x if _SHEET_FILE.search(k)), key=_u16)
        for i, k in enumerate(names):
            sheets.append({'name': 'Sheet' + str(i + 1), 'path': k})
    out = []
    for sh in sheets:
        xml = x.get(sh['path'])
        if not xml:
            continue
        rows = []
        for rm in _ROW.finditer(xml):
            number = _ROW_NUMBER.search(rm.group(1))
            r = int(number.group(1)) - 1 if number else len(rows)
            cells = {}
            ci = 0
            for cm in _CELL.finditer(rm.group(2) or ''):
                attrs = cm.group(1)
                ref = _CELL_REF.search(attrs)
                idx = col_index(ref.group(1)) if ref else ci
                ci = idx + 1
                tm = _CELL_TYPE.search(attrs)
                typ = tm.group(1) if tm else 'n'
                body = cm.group(2) or ''
                vm = _CELL_V.search(body)
                if typ == 's':
                    v = ''
                    if vm:
                        k = js_to_number(vm.group(1))
                        if _finite(k) and k == int(k) and 0 <= k < len(shared):
                            v = shared[int(k)] or ''
                elif typ == 'inlineStr':
                    v = xml_decode(''.join(t.group(1) for t in _T.finditer(body)))
                elif typ == 'b':
                    v = 'TRUE' if vm and vm.group(1) == '1' else 'FALSE'
                else:
                    v = xml_decode(vm.group(1)) if vm else ''
                cells[idx] = v
            line = [cells.get(k, '') for k in range(max(cells) + 1)] if cells else []
            if r < 0:
                continue
            while len(rows) < r:
                rows.append([])
            if r < len(rows):
                rows[r] = line
            else:
                rows.append(line)
        if any(any(js_trim(js_str(c)) != '' for c in rw) for rw in rows):
            out.append({'name': sh['name'], 'rows': rows})
    return out


# ------------------------------------------------------------ dates

MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9,
          'oct': 10, 'nov': 11, 'dec': 12}
MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October',
               'November', 'December']


def _days_from_civil(y, m, d):
    y -= 1 if m <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    mp = (m + 9) % 12
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return y + (1 if m <= 2 else 0), m, d


def _utc_day(y, m0, d):
    """Date.UTC(y, m0, d) as a day number (0 is 1 Jan 1970), or None when not a date."""
    if not (_finite(y) and _finite(m0) and _finite(d)):
        return None
    y, m0, d = int(y), int(m0), int(d)
    if 0 <= y <= 99:
        y += 1900
    y += m0 // 12
    m0 %= 12
    return _days_from_civil(y, m0 + 1, 1) + d - 1


def _iso_parts(iso):
    p = iso.split('-')
    return [js_to_number(p[i]) if i < len(p) else _NAN for i in range(3)]


def _pad(n):
    return ('0' if n < 10 else '') + js_str(n)


def iso_of(y, m, d):
    if not (_finite(y) and _finite(m) and _finite(d)):
        return None
    if not (1900 <= y <= 2200 and 1 <= m <= 12 and 1 <= d <= 31):
        return None
    t = _utc_day(y, m - 1, d)
    if _civil_from_days(t)[1] != int(m):
        return None
    return js_str(y) + '-' + _pad(m) + '-' + _pad(d)


def month_num(s):
    t = js_str(s).lower()
    return MONTHS.get(t[:4]) or MONTHS.get(t[:3]) or 0


def year4(y):
    y = int(y)
    return 2000 + y if y < 100 else y


NUMERIC_DATE = _rx(r'^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{4}|\d{2})(?:[ ,T]+\d{1,2}[:.]\d{2}.*)?$')
_DAY_NAME = _rx(r'^(mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)[a-z]*,?\s+', 'i')
_ISO_DATE = _rx(r'^(\d{4})[\/.\-](\d{1,2})[\/.\-](\d{1,2})(?:[ T].*)?$')
_COMPACT_DATE = _rx(r'^(\d{4})(\d{2})(\d{2})$')
_DAY_MONTH_YEAR = _rx(r'^(\d{1,2})(?:st|nd|rd|th)?[\s\-]+([A-Za-z]{3,9})\.?,?[\s\-]+(\d{4}|\d{2})\b')
_MONTH_DAY_YEAR = _rx(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b')
_SERIAL = _rx(r'^(\d{5})(?:\.\d+)?$')


def parse_date(raw, order=None):
    s = clean(raw)
    if not s:
        return None
    s = _DAY_NAME.sub('', s, count=1)
    m = _ISO_DATE.search(s)
    if m:
        return iso_of(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _COMPACT_DATE.search(s)
    if m:
        return iso_of(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = NUMERIC_DATE.search(s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), year4(m.group(3))
        if order == 'mdy':
            return iso_of(y, a, b)
        return iso_of(y, b, a)
    m = _DAY_MONTH_YEAR.search(s)
    if m and month_num(m.group(2)):
        return iso_of(year4(m.group(3)), month_num(m.group(2)), int(m.group(1)))
    m = _MONTH_DAY_YEAR.search(s)
    if m and month_num(m.group(1)):
        return iso_of(int(m.group(3)), month_num(m.group(1)), int(m.group(2)))
    m = _SERIAL.search(s)
    if m and 20000 < int(m.group(1)) < 80000:
        y, mo, d = _civil_from_days(_days_from_civil(1899, 12, 30) + int(m.group(1)))
        return iso_of(y, mo, d)
    return None


def guess_date_order(values):
    """Day-first (UK) unless the values prove otherwise."""
    day_first = month_first = ambiguous = 0
    for v in values:
        m = NUMERIC_DATE.search(clean(v))
        if not m:
            continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12 and b <= 12:
            day_first += 1
        elif b > 12 and a <= 12:
            month_first += 1
        elif a != b:
            ambiguous += 1
    if month_first > day_first:
        return {'order': 'mdy', 'sure': day_first == 0, 'ambiguous': ambiguous}
    return {'order': 'dmy', 'sure': month_first == 0 and (day_first > 0 or ambiguous == 0), 'ambiguous': ambiguous}


def days_between(a, b):
    if not a or not b:
        return None
    pa, pb = _iso_parts(a), _iso_parts(b)
    da = _utc_day(pa[0], pa[1] - 1, pa[2])
    db = _utc_day(pb[0], pb[1] - 1, pb[2])
    if da is None or db is None:
        return _NAN
    return db - da


def add_days(iso, n):
    p = _iso_parts(iso)
    t = _utc_day(p[0], p[1] - 1, p[2])
    if t is None or not _finite(n):
        return None
    return iso_of(*_civil_from_days(t + int(n)))


def fmt_date(iso, with_year=None):
    if not iso:
        return 'no date'
    p = iso.split('-')
    mi = js_to_number(p[1]) - 1 if len(p) > 1 else _NAN
    if not (_finite(mi) and mi == int(mi) and 0 <= mi < 12):
        raise TypeError("Cannot read properties of undefined (reading 'slice')")
    day = js_to_number(p[2]) if len(p) > 2 else _NAN
    return js_str(day) + ' ' + MONTH_NAMES[int(mi)][:3] + ('' if with_year is False else ' ' + p[0])


def weekday(iso):
    p = _iso_parts(iso)
    t = _utc_day(p[0], p[1] - 1, p[2])
    if t is None:
        return 'undefined'
    return ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'][(t + 4) % 7]


# ------------------------------------------------------------ amounts

# JavaScript's /i makes 'zł' and 'Kč' match their capitals too; ASCII-only
# case folding here, so those two are spelt out.
CURRENCY_MARKS = [
    (_rx(r'US\$|\bUSD\b', 'i'), 'USD'), (_rx(r'(^|[^A-Za-z])CA?\$|\bCAD\b', 'i'), 'CAD'),
    (_rx(r'HK\$|\bHKD\b', 'i'), 'HKD'), (_rx(r'NZ\$|\bNZD\b', 'i'), 'NZD'),
    (_rx(r'(^|[^A-Za-z])S\$|\bSGD\b', 'i'), 'SGD'), (_rx(r'(^|[^A-Za-z])A\$|\bAUD\b', 'i'), 'AUD'),
    (_rx(r'£|\bGBP\b', 'i'), 'GBP'), (_rx(r'€|\bEUR\b', 'i'), 'EUR'), (_rx(r'¥|\bJPY\b', 'i'), 'JPY'),
    (_rx(r'\bCHF\b', 'i'), 'CHF'), (_rx(r'[zZ][łŁ]|\bPLN\b', 'i'), 'PLN'), (_rx(r'[kK][čČ]|\bCZK\b', 'i'), 'CZK'),
    (_rx(r'\$'), 'USD'),
]
_THREE_CAPS = _rx(r'\b([A-Z]{3})\b')
_THREE_LETTERS = _rx(r'^[A-Za-z]{3}$')


def detect_currency(s):
    for rx, code in CURRENCY_MARKS:
        if rx.search(s):
            return code
    m = _THREE_CAPS.search(s)
    return m.group(1) if m else None


def norm_currency(s):
    t = clean(s)
    if not t:
        return None
    if _THREE_LETTERS.search(t):
        return t.upper()
    return detect_currency(t)


_DC1 = _rx(r'\d\.\d{3},\d{1,2}\D*$')
_DC2 = _rx(r'^\D*\d{1,3},\d{1,2}\D*$')
_DC3 = _rx(r'\d,\d{1,2}\s*\D*$')
_DC4 = _rx(r'\d,\d{3}')
_DD1 = _rx(r'\d,\d{3}\.\d{1,2}\D*$')
_DD2 = _rx(r'\d\.\d{1,2}\D*$')


def detect_decimal_comma(values):
    comma = dot = 0
    for v in values:
        s = clean(v)
        if _DC1.search(s) or _DC2.search(s) or (_DC3.search(s) and not _DC4.search(s)):
            comma += 1
        elif _DD1.search(s) or _DD2.search(s):
            dot += 1
    with_digits = len([v for v in values if _DIGIT.search(clean(v))])
    return comma > dot and (comma >= 2 or comma == with_digits)


_AMOUNT_EMPTY = _rx(r'^(-|–|n\/?a|none|tbc|tbd|\?|null)$', 'i')
_AMOUNT_BRACKETS = _rx(r'^\(.*\)$')
_AMOUNT_MARKS = _rx(r'S\$|US\$|A\$|CA?\$|HK\$|NZ\$|zł|Kč|[£€$¥]|\b[A-Za-z]{3}\b(?=[\s\d\-(]|$)')
_AMOUNT_DASHES = _rx(r'^-|-$')
_AMOUNT_SUFFIX = _rx(r"^([\d.,'\s]+)\s*(k|m|mn|bn)$", 'i')
_AMOUNT_SPACES = _rx(r"[\s']")
_AMOUNT_CHARS = _rx(r'^[\d.,]+$')
_DIGIT = _rx(r'\d')
_THOUSANDS_COMMA = _rx(r'^\d{1,3}(,\d{3})+$')
_THOUSANDS_DOT = _rx(r'^\d{1,3}(\.\d{3})+$')
_COMMA_DECIMAL_END = _rx(r',\d{1,2}$')
_MULT = {'k': 1e3, 'm': 1e6, 'mn': 1e6, 'bn': 1e9}


def parse_amount(raw, decimal_comma=False):
    """Returns {value, currency} or {empty: True} or {error}."""
    s = clean(raw)
    if not s or _AMOUNT_EMPTY.search(s):
        return {'empty': True}
    currency = detect_currency(s)
    neg = False
    if _AMOUNT_BRACKETS.search(s):
        neg = True
        s = s[1:-1]
    s = js_trim(_AMOUNT_MARKS.sub(' ', s))
    if s.startswith('-') or s.endswith('-'):
        neg = True
        s = js_trim(_AMOUNT_DASHES.sub('', s))
    mult = 1
    sm = _AMOUNT_SUFFIX.search(s)
    if sm:
        s = sm.group(1)
        mult = _MULT[sm.group(2).lower()]
    s = _AMOUNT_SPACES.sub('', s)
    if not _AMOUNT_CHARS.search(s) or not _DIGIT.search(s):
        return {'error': 'not an amount'}
    last_comma, last_dot = s.rfind(','), s.rfind('.')
    if last_comma >= 0 and last_dot >= 0:
        if last_comma > last_dot:
            if s.count(',') > 1:
                return {'error': 'not an amount'}
            s = s.replace('.', '').replace(',', '.', 1)
        else:
            s = s.replace(',', '')
    elif last_comma >= 0:
        thousands = bool(_THOUSANDS_COMMA.search(s))
        if (decimal_comma or _COMMA_DECIMAL_END.search(s)) and not (thousands and not decimal_comma) and s.count(',') == 1:
            s = s.replace(',', '.', 1)
        else:
            s = s.replace(',', '')
    elif last_dot >= 0:
        dots = s.count('.')
        if dots > 1 or (decimal_comma and _THOUSANDS_DOT.search(s)):
            s = s.replace('.', '')
    v = parse_float(s)
    if not _finite(v):
        return {'error': 'not an amount'}
    return {'value': (-v if neg else v) * mult, 'currency': currency}


def parse_prob(raw, scale=None):
    s = clean(raw).replace('%', '', 1)
    if not s:
        return None
    v = parse_float(s.replace(',', '.', 1))
    if not _finite(v):
        return None
    p = v if scale == 'fraction' else v / 100
    return float(max(0, min(1, p)))


# ------------------------------------------------------------ columns

# Normalised header names for each field. "~" marks a weaker, second-choice name.
FIELDS = {
    'name': ['name', 'title', 'deal name', 'opportunity name', 'topic', 'deal', 'opportunity', '~item', '~project', '~subject'],
    'id': ['id', 'record id', 'deal id', 'opportunity id', '18 digit opportunity id', 'case safe id', '~row id', '~item id',
           '~reference', '~ref'],
    'stage': ['stage', 'stage name', 'deal stage', 'sales stage', 'pipeline stage', 'phase', '~status', '~sales status',
              '~progress'],
    'amount': ['amount', 'value', 'deal value', 'amount converted', 'opportunity amount', 'total contract value', 'tcv', 'acv',
               'annual contract value', 'contract value', 'est revenue', 'estimated revenue', 'est value', 'estimated value',
               'sponsorship value', 'package value', '~price', '~total', '~revenue', '~total amount', '~fee', '~budget'],
    'close': ['close date', 'expected close date', 'closing date', 'est close date', 'estimated close date', 'expected close',
              'target close date', 'expected by', 'close', 'decision date', '~target date', '~due date', '~expected date',
              '~deadline'],
    'owner': ['owner', 'owner name', 'deal owner', 'opportunity owner', 'assigned to', 'sales rep', 'rep', 'account manager',
              'salesperson', 'owned by', 'responsible', 'account owner', '~lead', '~person', '~committee lead', '~who'],
    'account': ['account name', 'account', 'company', 'associated company', 'organization', 'organisation',
                'organization name', 'organisation name', 'customer', 'client', 'potential customer', 'company name',
                'sponsor', 'associated company primary'],
    'status': ['status', 'deal status', 'state', 'outcome', 'result', 'status reason', 'is won', 'won'],
    'currency': ['currency', 'amount currency', 'currency code', 'opportunity currency', 'deal currency',
                 'deal currency code', 'currency iso code'],
    'created': ['create date', 'created date', 'created', 'deal created', 'created on', 'date created', 'date added',
                'created at', '~opened', '~added'],
    'lastActivity': ['last activity date', 'last activity', 'last contacted', 'last contact', 'last touch',
                     'last engagement date', 'last activity at', 'last contact date', '~last meeting'],
    'modified': ['last modified date', 'last modified', 'modified', 'updated', 'update time', 'last updated', 'modified on',
                 'updated at'],
    'nextStep': ['next step', 'next steps', 'next action', 'next activity subject', 'next activity', 'next step description',
                 '~actions', '~to do'],
    'nextDate': ['next activity date', 'next step date', 'next action date', 'follow up date', 'next activity due',
                 'next contact date'],
    'prob': ['probability', 'deal probability', 'win probability', 'likelihood', 'win chance', 'probability percent',
             '~confidence', '~chance'],
    'forecast': ['forecast category', 'forecast category name', 'forecast', 'forecast type', 'hubspot forecast category'],
    'stageSince': ['date entered current stage', 'last stage change date', 'stage change time', 'stage changed',
                   'stage since', 'last stage change', 'days in stage', 'stage duration', 'age in stage', 'stage age',
                   'time in stage'],
    'lossReason': ['closed lost reason', 'lost reason', 'loss reason', 'reason lost', 'reason for loss', '~reason'],
    'pushCount': ['push count', 'close date pushed', 'times pushed', 'close date push count'],
    'pipeline': ['pipeline', 'pipeline name', '~type', '~opportunity type', '~deal type', '~record type', '~business type'],
    'ownerEmail': ['owner email', 'rep email', 'deal owner email', 'opportunity owner email'],
}
FIELD_ORDER = ['name', 'id', 'stage', 'amount', 'close', 'owner', 'account', 'status', 'currency', 'created',
               'lastActivity', 'nextStep', 'nextDate', 'prob', 'forecast', 'stageSince', 'lossReason', 'pushCount',
               'pipeline', 'modified', 'ownerEmail']
FIELD_LABEL = {
    'name': 'Deal name', 'id': 'Deal ID', 'stage': 'Stage', 'amount': 'Amount', 'close': 'Close date', 'owner': 'Owner',
    'account': 'Company', 'status': 'Won/lost status', 'currency': 'Currency', 'created': 'Created',
    'lastActivity': 'Last activity', 'nextStep': 'Next step', 'nextDate': 'Next step date', 'prob': 'Probability',
    'forecast': 'Forecast category', 'stageSince': 'In stage since', 'lossReason': 'Loss reason',
    'pushCount': 'Push count', 'pipeline': 'Pipeline', 'modified': 'Last modified', 'ownerEmail': 'Owner email',
}
NEVER_MAP = ['expected revenue', 'expected amount', 'weighted amount', 'weighted value', 'amount weighted',
             'forecast amount']


def _words_in(h, syn):
    return (' ' + syn + ' ') in (' ' + h + ' ')


def map_columns(headers):
    norm = [norm_header(h) for h in headers]
    cands = []
    for i, h in enumerate(norm):
        if not h or h in NEVER_MAP:
            continue
        h_words = len(h.split(' '))
        for fi, f in enumerate(FIELD_ORDER):
            best = 0
            for raw in FIELDS[f]:
                weak = raw[0] == '~'
                syn = raw[1:] if weak else raw
                sc = 0
                if h == syn:
                    sc = 2.5 if weak else 3
                elif len(syn) >= 4 and _words_in(h, syn) and h_words <= len(syn.split(' ')) + 2:
                    sc = 1.5 if weak else 2
                if sc > best:
                    best = sc
            if best > 0:
                cands.append((best, fi, i, f))
    cands.sort(key=lambda c: (-c[0], c[1], c[2]))
    mapping, used = {}, set()
    for _sc, _fi, i, f in cands:
        if f in mapping or i in used:
            continue
        mapping[f] = i
        used.add(i)
    return mapping


def header_score(row):
    if is_targets_table([clean(c) for c in row]):
        return 3
    m = map_columns([clean(c) for c in row])
    core = len([k for k in ('name', 'stage', 'amount', 'close', 'id', 'account') if m.get(k) is not None])
    return len(m) + core if core >= 1 else 0


_PIPEDRIVE = _rx(r'^deal - ')
_EST_CLOSE = _rx(r'est\.? close date')


def detect_layout(headers):
    h = [clean(x).lower() for x in headers]

    def has(s):
        return s in h
    if len([x for x in h if _PIPEDRIVE.search(x)]) >= 3:
        return 'Pipedrive-style deals export'
    if has('deal name') and has('closing date'):
        return 'Zoho-style deals export'
    if has('deal name') and (has('deal stage') or has('record id')):
        return 'HubSpot-style deals export'
    if has('opportunity name') or has('opportunity owner'):
        return 'Salesforce-style opportunity report'
    if has('topic') and any(_EST_CLOSE.search(x) for x in h):
        return 'Dynamics-style opportunities export'
    if has('item') and has('status'):
        return 'Board export (monday.com style)'
    return 'Spreadsheet tracker'


FOOTER = _rx(r'^(grand\s+|report\s+)?totals?(\s*[(:]|\s*$|\s+\d|\s+records)|^sub-?totals?(\s*[(:]|\s*$|\s+\d)|'
             r'^count(\s*:|\s*$)|^confidential|^copyright|^generated (by|on|at)|^filtered by|^\(c\)|^©|^sum(\s*:|\s*$)', 'i')
_SUB = _rx(r'^sub', 'i')


def find_header(rows):
    """Finds the header row, skipping report titles and notes above it."""
    best, best_score = -1, 0
    for i in range(min(len(rows), 30)):
        non_empty = len([c for c in rows[i] if clean(c) != ''])
        if non_empty < 2:
            continue
        sc = header_score(rows[i])
        if sc > best_score:
            best_score, best = sc, i
    if best < 0:
        best = next((i for i, r in enumerate(rows) if any(clean(c) != '' for c in r)), -1)
    return best


_OWNER_HEADER = _rx(r'^(owner|rep|sales rep|name|person|salesperson|owner name|team member)$')
_TARGET_HEADER = _rx(r'\b(target|quota|goal|budget)\b')


def is_targets_table(headers):
    n = [norm_header(h) for h in headers]
    has_owner = any(_OWNER_HEADER.search(h) for h in n)
    has_target = any(_TARGET_HEADER.search(h) for h in n)
    m = map_columns(headers)
    return has_owner and has_target and m.get('stage') is None and m.get('close') is None


# ------------------------------------------------------------ reading a file

_NAME_DATE_1 = _rx(r'(20\d{2})[-_.]?([01]\d)[-_.]?([0-3]\d)')
_NAME_DATE_2 = _rx(r'([0-3]?\d)[-_.]([0-3]?\d)[-_.](20\d{2})')
_NAME_DATE_3 = _rx(r'([0-3]?\d)[\s_-]?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[\s_-]?(20\d{2})', 'i')


def snapshot_date_from_name(name, order=None):
    """The date in a file name. Day and month the right way round: as the file's own dates are written, unless one
    part is over 12."""
    m = _NAME_DATE_1.search(name)
    if m:
        d = iso_of(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            return d
    m = _NAME_DATE_2.search(name)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        month_first = a <= 12 and (b > 12 or (order == 'mdy' and b <= 12))
        d = iso_of(int(m.group(3)), a, b) if month_first else iso_of(int(m.group(3)), b, a)
        if d:
            return d
    m = _NAME_DATE_3.search(name)
    if m:
        d = iso_of(int(m.group(3)), month_num(m.group(2)), int(m.group(1)))
        if d:
            return d
    return None


def _cell(r, i):
    return r[i] if i is not None and 0 <= i < len(r) else None


_PREAMBLE_DATE = _rx(r'(\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4})')
_HEADING_DATE = _rx(r'(?:as of|as at|generated|exported|run on|report date|date)\s*:?\s*(.+)$', 'i')
_TIME_TAIL = _rx(r'\s+\d{1,2}[:.]\d{2}.*$')
_STAGE_DAYS = _rx(r'^\d+(\.\d+)?$')
_WHOLE = _rx(r'^\d+$')
_ISO_START = _rx(r'^\d{4}-\d{2}-\d{2}')
_DATE_FIELDS = ['close', 'created', 'lastActivity', 'modified', 'nextDate', 'stageSince']


def _whole_number(digits):
    """+digits in JavaScript: exact while it fits a double's integers, a rounded double beyond."""
    n = int(digits)
    return n if n <= 2 ** 53 else float(digits)


def read_table(file):
    """Reads one table into a snapshot of deals.

    file: {name, text?, rows?, date?, lastModified?, mapping?: {field: header}, order?: 'dmy'|'mdy'}
    """
    if file.get('rows') is not None:
        rows = [['' if c is None else js_str(c) for c in r] for r in file['rows']]
    else:
        rows = parse_csv(file.get('text') or '')['rows']
    notes, skipped = [], []
    h = find_header(rows)
    if h < 0 or not rows:
        return {'name': file.get('name'), 'kind': 'empty', 'headers': [], 'deals': [], 'skipped': [],
                'notes': ['The file is empty.'], 'rowsRead': 0}
    headers = [clean(c) for c in rows[h]]
    preamble = [x for x in (' '.join(y for y in (clean(c) for c in r) if y) for r in rows[:h]) if x]
    if is_targets_table(headers):
        return _read_targets(file, headers, rows[h + 1:], h)
    auto = map_columns(headers)
    mapping = {}
    wanted = file.get('mapping')
    for f in FIELD_ORDER:
        if _jt(wanted) and isinstance(wanted, dict) and f in wanted:
            want = wanted[f]
            idx = -1 if want is None or want == '' else (headers.index(want) if want in headers else -1)
            if idx >= 0:
                mapping[f] = idx
        elif auto.get(f) is not None:
            mapping[f] = auto[f]
    layout = detect_layout(headers)
    body = rows[h + 1:]

    def col(r, f):
        i = mapping.get(f)
        return '' if i is None else clean(_cell(r, i))

    # Date order from every date-like column together: one export uses one format.
    date_vals = []
    for r in body:
        for f in _DATE_FIELDS:
            v = col(r, f)
            if v:
                date_vals.append(v)
    for p in preamble:
        m = _PREAMBLE_DATE.search(p)
        if m:
            date_vals.append(m.group(1))
    guess = guess_date_order(date_vals)
    order = file.get('order') or guess['order']
    if not file.get('order') and guess['ambiguous'] > 0 and not guess['sure']:
        notes.append('Dates such as 03/04 could be read either way; read day first (UK). Change this in the file '
                     'settings if the export is American.')
    if order == 'mdy':
        notes.append('Dates read month first (US style), because some had a month above 12 in the second place.')
    close_vals = [v for v in (col(r, 'close') for r in body) if v]
    iso_count = len([v for v in close_vals if _ISO_START.search(v)])
    date_style = 'iso' if close_vals and iso_count * 2 >= len(close_vals) else order
    amount_vals = [v for v in (col(r, 'amount') for r in body) if v]
    decimal_comma = detect_decimal_comma(amount_vals)
    if decimal_comma:
        notes.append('Amounts use a decimal comma (12.500,00 means twelve thousand five hundred).')
    prob_vals = [parse_float(v.replace('%', '', 1).replace(',', '.', 1)) for v in (col(r, 'prob') for r in body) if v]
    prob_vals = [v for v in prob_vals if _finite(v)]
    prob_scale = 'fraction' if (prob_vals and all(v <= 1 for v in prob_vals)
                                and any('%' not in col(r, 'prob') for r in body)) else 'percent'

    def group_row(r):
        first = clean(next((c for c in r if clean(c) != ''), None) or '')
        return bool(FOOTER.search(first)) and bool(_SUB.search(first))
    grouped = any(group_row(r) for r in body)
    name_from_account = mapping.get('name') is None and mapping.get('account') is not None
    if name_from_account:
        notes.append('No deal name column, so each deal is named after its company.')
    missing = []
    if mapping.get('name') is None and mapping.get('id') is None and mapping.get('account') is None:
        missing.append('deal name')
    if mapping.get('amount') is None:
        missing.append('amount')
    if mapping.get('close') is None:
        missing.append('close date')
    if mapping.get('stage') is None and mapping.get('status') is None:
        missing.append('stage')
    deals = []
    seen_id = {}
    last_owner = ''
    blank = 0
    for k, r in enumerate(body):
        line = h + k + 2  # 1-based row number as a spreadsheet would show it
        non_empty = [c for c in r if clean(c) != '']
        if not non_empty:
            blank += 1
            continue
        first = clean(non_empty[0])
        if FOOTER.search(first):
            skipped.append({'line': line, 'reason': 'Totals or footer row', 'text': js_slice(first, 0, 60)})
            continue
        if len(non_empty) == 1 and len(r) > 2 and not (mapping.get('name') is not None and clean(_cell(r, mapping['name']))):
            skipped.append({'line': line, 'reason': 'A note or group heading, not a deal', 'text': js_slice(first, 0, 60)})
            continue
        did = col(r, 'id')
        name = col(r, 'name') or (col(r, 'account') if name_from_account else '') or ('Deal ' + did if did else '')
        if not name:
            skipped.append({'line': line, 'reason': 'No deal name or ID', 'text': js_slice(' | '.join(non_empty), 0, 60)})
            continue
        if did:
            earlier = seen_id.get(did)
            if earlier:
                skipped.append({'line': line, 'reason': 'Same ID as row ' + js_str(earlier) + ' (a repeated row)',
                                'text': js_slice(name, 0, 60)})
                continue
            seen_id[did] = line
        owner = col(r, 'owner')
        if not owner and grouped and last_owner:
            owner = last_owner
        if owner:
            last_owner = owner
        amt = parse_amount(col(r, 'amount'), decimal_comma)
        problems = []
        if amt.get('error'):
            problems.append('amount "' + col(r, 'amount') + '" is not a number')
        close_raw = col(r, 'close')
        close = parse_date(close_raw, order)
        if close_raw and not close:
            problems.append('close date "' + close_raw + '" is not a date')
        since_raw = col(r, 'stageSince')
        stage_since = stage_days = None
        if since_raw:
            if _STAGE_DAYS.search(since_raw) and float(since_raw) < 5000:
                stage_days = js_round(float(since_raw))
            else:
                stage_since = parse_date(since_raw, order)
        push_raw = col(r, 'pushCount')
        deals.append({
            'line': line, 'id': did, 'name': name, 'account': col(r, 'account'), 'owner': owner,
            'stage': col(r, 'stage'), 'statusRaw': col(r, 'status'),
            'amount': amt.get('value'), 'currency': norm_currency(col(r, 'currency')) or amt.get('currency') or None,
            'close': close, 'created': parse_date(col(r, 'created'), order),
            'lastActivity': parse_date(col(r, 'lastActivity'), order),
            'modified': parse_date(col(r, 'modified'), order), 'nextStep': col(r, 'nextStep'),
            'nextDate': parse_date(col(r, 'nextDate'), order),
            'crmProb': parse_prob(col(r, 'prob'), prob_scale), 'forecastRaw': col(r, 'forecast'),
            'lossReason': col(r, 'lossReason'), 'pipeline': col(r, 'pipeline'), 'ownerEmail': col(r, 'ownerEmail'),
            'stageSince': stage_since, 'stageDays': stage_days,
            'pushCount': _whole_number(push_raw) if _WHOLE.search(push_raw) else None, 'problems': problems,
        })
    if blank:
        notes.append(js_str(blank) + ' blank row' + ('' if blank == 1 else 's') + ' ignored.')
    if grouped:
        notes.append('Grouped report: subtotal rows skipped and owners carried down to the rows below them.')
    # Snapshot date
    date = file.get('date') or None
    date_source = 'set by you' if file.get('date') else ''
    if not date:
        date = snapshot_date_from_name(file.get('name') or '', order)
        if date:
            date_source = 'from the file name'
    if not date:
        for p in preamble:
            m = _HEADING_DATE.search(p)
            if m:
                d = parse_date(_TIME_TAIL.sub('', m.group(1), count=1), order)
                if d:
                    date, date_source = d, 'from the report heading'
                    break
    if not date and file.get('lastModified'):
        date, date_source = file['lastModified'], 'from when the file was saved'
    if not date:
        latest = None
        for d in deals:
            for k in ('lastActivity', 'modified', 'created'):
                if d[k] and (not latest or d[k] > latest):
                    latest = d[k]
        if latest:
            date, date_source = latest, 'from the latest activity in the file'
    return {
        'name': file.get('name'), 'kind': 'snapshot', 'layout': layout, 'headers': headers, 'mapping': mapping,
        'auto': auto, 'deals': deals, 'skipped': skipped, 'notes': notes, 'missing': missing, 'preamble': preamble,
        'date': date, 'dateSource': date_source if date else 'no date found', 'order': order, 'dateStyle': date_style,
        'decimalComma': decimal_comma, 'rowsRead': len(body),
    }


def _read_targets(file, headers, body, h):
    n = [norm_header(h) for h in headers]
    oi = next((i for i, h in enumerate(n) if _OWNER_HEADER.search(h)), -1)
    ti = next((i for i, h in enumerate(n) if _TARGET_HEADER.search(h)), -1)
    targets, skipped = {}, []
    dc = detect_decimal_comma([clean(_cell(r, ti)) for r in body])
    for k, r in enumerate(body):
        o = clean(_cell(r, oi))
        t = parse_amount(clean(_cell(r, ti)), dc)
        if not o and t.get('empty'):
            continue
        if not o or t.get('value') is None:
            skipped.append({'line': h + k + 2, 'reason': 'Needs an owner and a target',
                            'text': js_slice(' '.join(r), 0, 60)})
            continue
        targets[o] = t['value']
    return {'name': file.get('name'), 'kind': 'targets', 'headers': headers, 'targets': targets, 'skipped': skipped,
            'notes': [], 'deals': [], 'rowsRead': len(body)}


# ------------------------------------------------------------ owners

_EMAIL_USER = _rx(r'^([^@\s]+)@')
_EMAIL_SEPARATORS = _rx(r'[._\-]+')
_SURNAME_FIRST = _rx(r'^([^,]+),\s*([^,]+)$')
_NOT_NAME = re.compile('[^a-z0-9 ]+')


def owner_key(s):
    t = clean(s)
    if not t:
        return ''
    em = _EMAIL_USER.search(t)
    if em:
        t = _EMAIL_SEPARATORS.sub(' ', em.group(1))
    comma = _SURNAME_FIRST.search(t)
    if comma:
        t = comma.group(2) + ' ' + comma.group(1)
    t = _NOT_NAME.sub(' ', strip_accents(t).lower())
    return js_trim(_WS_RUN.sub(' ', t))


# ------------------------------------------------------------ stages

WON_RE = _rx(r'\b(closed\s*-?\s*won|closedwon|won|signed)\b|'
             r'^(agreed|confirmed|paid|purchased|invoiced|booked|sold|completed?|committed|yes)$', 'i')
LOST_RE = _rx(r'\b(closed\s*-?\s*lost|closedlost|lost|dead|declined|disqualified|cancell?ed|rejected|withdrawn|abandoned|'
              r'unqualified)\b|^(no decision|not interested|no go|no|refused|passed)$', 'i')
STAGE_HINTS = [
    (_rx(r'lead|new|prospect|identified|target|research|to contact|not contacted|cold|idea|backlog', 'i'), 1, 0.05),
    (_rx(r'contact|reached|outreach|emailed|attempt|replied|engaged|no reply|awaiting|introduc|first call', 'i'), 2, 0.1),
    (_rx(r'qualif|discovery|appointment|meeting|call booked|scheduled|interest|needs|scoping', 'i'), 3, 0.2),
    (_rx(r'demo|presentation|solution|value prop|analysis|pitch|perception|decision makers|evaluation|trial|pilot', 'i'),
     4, 0.35),
    (_rx(r'proposal|quote|pricing|price|offer|pack sent|sponsorship pack', 'i'), 5, 0.5),
    (_rx(r'negotiat|review|contract|legal|procurement|terms|bought.?in|shortlist|verbal|commit|in principle|paperwork|'
         r'approval', 'i'), 6, 0.75),
]
TEMPLATE_PROB = {
    'appointment scheduled': 0.2, 'qualified to buy': 0.4, 'presentation scheduled': 0.6, 'decision maker bought in': 0.8,
    'contract sent': 0.9, 'prospecting': 0.1, 'qualification': 0.1, 'needs analysis': 0.2, 'value proposition': 0.5,
    'id decision makers': 0.6, 'perception analysis': 0.7, 'proposal price quote': 0.75, 'negotiation review': 0.9,
}
_FIRST_STAGE = _rx(r'^(to contact|not contacted|not started|to do|new|lead|leads|idea|ideas|backlog|prospect|prospects)$', 'i')


def stage_kind(name):
    if LOST_RE.search(name):
        return 'lost'
    if WON_RE.search(name):
        return 'won'
    return 'open'


def stage_hint(name):
    if _FIRST_STAGE.search(clean(name)):
        return {'rank': 1, 'prob': 0.05}
    rank, prob = 0, None
    for rx, r, p in STAGE_HINTS:
        if rx.search(name) and r >= rank:
            rank, prob = r, p
    return {'rank': rank, 'prob': prob}


def median(xs):
    if not xs:
        return None
    s = sorted(xs)
    m = len(s) >> 1
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def stage_key_of(d):
    """The key a deal's stage is filed under: its stage, else its status, as written."""
    nm = d.get('stage') or d.get('statusRaw') or ''
    return norm_key(nm) or nm.lower()


def build_stages(snaps, saved=None):
    """The stage table: one row per stage name found, with its kind (open, won or
    lost), its place in the pipeline and its probability. Anything saved in
    `saved` (the user's own choices) wins over the guesses."""
    found = {}
    seq = 0
    for s in snaps:
        for d in s['deals']:
            nm = d.get('stage') or (d.get('statusRaw') if d.get('statusRaw') else '')
            if not nm:
                continue
            k = stage_key_of(d)
            if k not in found:
                found[k] = {'key': k, 'name': nm, 'first': seq, 'probs': [], 'count': 0}
                seq += 1
            e = found[k]
            e['count'] += 1
            if d.get('crmProb') is not None and not d.get('statusRaw'):
                e['probs'].append(d['crmProb'])
            elif d.get('crmProb') is not None and status_from_raw(d.get('statusRaw')) == 'open':
                e['probs'].append(d['crmProb'])
    saved_by = {}
    for i, s in enumerate(saved or []):
        entry = {'i': i}
        entry.update(s)
        saved_by[norm_key(s['name']) or s['name'].lower()] = entry
    stages = []
    for e in found.values():
        sv = saved_by.get(e['key'])
        kind = sv['kind'] if sv and _jt(sv.get('kind')) else stage_kind(e['name'])
        crm = median(e['probs'])
        tmpl = TEMPLATE_PROB.get(norm_key(e['name']))
        hint = stage_hint(e['name'])
        if kind == 'won':
            prob = 1
        elif kind == 'lost':
            prob = 0
        else:
            prob = crm if crm is not None else tmpl if tmpl is not None else hint['prob'] if hint['prob'] is not None else None
        if kind == 'won':
            pos = 2
        elif kind == 'lost':
            pos = 3
        else:
            pos = crm if crm is not None else tmpl if tmpl is not None else (hint['rank'] / 7 if hint['rank'] else None)
        source = 'crm' if crm is not None else 'template' if tmpl is not None else 'wording' if hint['prob'] is not None else 'spread'
        stages.append({'key': e['key'], 'name': e['name'], 'kind': kind, 'prob': prob, 'auto': prob, 'pos': pos,
                       'first': e['first'], 'count': e['count'], 'saved': sv, 'probSource': source})

    # The guessed order first: by position in the pipeline, then by first appearance.
    stages.sort(key=lambda s: (0.5 if s['pos'] is None else s['pos'], s['first']))
    # Saved stages keep their saved order; a new stage follows the saved stage it came after in the guess.
    if any(s['saved'] for s in stages):
        saved_list = sorted((s for s in stages if s['saved']), key=lambda s: s['saved']['i'])
        lead, after = [], {}
        anchor = None
        for s in stages:
            if s['saved']:
                anchor = s
            elif anchor is None:
                lead.append(s)
            else:
                after.setdefault(id(anchor), []).append(s)
        stages = lead + [x for s in saved_list for x in [s] + after.get(id(s), [])]
    open_ = [s for s in stages if s['kind'] == 'open']
    for i, s in enumerate(open_):
        if s['prob'] is None:
            s['prob'] = s['auto'] = js_round((0.1 + 0.7 * (i / (len(open_) - 1) if len(open_) > 1 else 0.5)) * 20) / 20
    for i, s in enumerate(stages):
        s['order'] = i
        if s['saved'] and s['saved'].get('prob') is not None and s['kind'] == 'open':
            s['prob'] = s['saved']['prob']
        del s['saved']
        del s['pos']
    return stages


_TRUE = _rx(r'^(true|yes|1)$')
_FALSE = _rx(r'^(false|no|0)$')
_DELETED = _rx(r'deleted|merged|removed')
_OPEN_WORDS = _rx(r'open|active|in progress|ongoing|live|pending')


def status_from_raw(raw):
    s = clean(raw).lower()
    if not s:
        return None
    if _TRUE.search(s):
        return 'won'
    if _FALSE.search(s):
        return None
    if _DELETED.search(s):
        return 'deleted'
    if LOST_RE.search(s):
        return 'lost'
    if WON_RE.search(s):
        return 'won'
    if _OPEN_WORDS.search(s):
        return 'open'
    return None


# ------------------------------------------------------------ settings

def default_settings():
    return {
        'base': None, 'rates': {}, 'fyStart': 1, 'window': {'mode': 'quarter', 'start': None, 'end': None},
        'staleDays': 21, 'stuckDays': 30, 'commitAt': 0.8, 'bestAt': 0.5, 'from': None, 'to': None,
        'stages': [], 'targets': {}, 'ownerAliases': {}, 'ownerEmails': {}, 'fuzzy': 0.75,
    }


def add_months(iso, n):
    p = iso.split('-')
    y, m = int(js_to_number(p[0])), int(js_to_number(p[1])) + n
    while m > 12:
        m -= 12
        y += 1
    while m < 1:
        m += 12
        y -= 1
    return iso_of(y, m, 1)


def quarter_of(iso, fy_start=1):
    p = iso.split('-')
    y, m = int(js_to_number(p[0])), int(js_to_number(p[1]))
    off = (m - fy_start + 12) % 12
    q = off // 3
    sm, sy = fy_start + q * 3, y
    if m < fy_start:
        sy = y - 1
    if sm > 12:
        sm -= 12
        sy += 1
    start = iso_of(sy, sm, 1)
    em, ey = sm + 3, sy
    if em > 12:
        em -= 12
        ey += 1
    end = add_days(iso_of(ey, em, 1), -1)
    fy_y = y if m >= fy_start else y - 1
    if fy_start == 1:
        label = 'Q' + str(q + 1) + ' ' + str(y)
    else:
        label = 'Q' + str(q + 1) + ' ' + str(fy_y) + '-' + str((fy_y + 1) % 100).rjust(2, '0')
    return {'start': start, 'end': end, 'label': label}


def _month_of(iso):
    return int(js_to_number(iso.split('-')[1]))


def window_for(settings, ref):
    w = settings.get('window') or {'mode': 'quarter'}
    fy = settings.get('fyStart') or 1
    mode = w.get('mode')

    def span(s, e):
        return MONTH_NAMES[_month_of(s) - 1][:3] + ' to ' + MONTH_NAMES[_month_of(e) - 1][:3] + ' ' + e.split('-')[0]
    if mode == 'all':
        return {'mode': 'all', 'start': '0000-01-01', 'end': '9999-12-31', 'label': 'all open deals', 'short': 'All open',
                'span': 'any close date'}
    if mode == 'custom' and w.get('start') and w.get('end'):
        label = fmt_date(w['start']) + ' to ' + fmt_date(w['end'])
        return {'mode': 'custom', 'start': w['start'], 'end': w['end'], 'label': label, 'short': 'Window', 'span': label}
    if mode == 'month':
        p = ref.split('-')
        y, m = int(js_to_number(p[0])), int(js_to_number(p[1]))
        start = iso_of(y, m, 1)
        end = add_days(iso_of(y + 1, 1, 1) if m == 12 else iso_of(y, m + 1, 1), -1)
        label = MONTH_NAMES[m - 1] + ' ' + p[0]
        return {'mode': 'month', 'start': start, 'end': end, 'label': label, 'short': MONTH_NAMES[m - 1], 'span': label}
    q = quarter_of(ref, fy)
    if mode == 'next-quarter':
        q = quarter_of(add_days(q['end'], 1), fy)
    if mode in ('half', 'year'):
        p = ref.split('-')
        y, m = int(js_to_number(p[0])), int(js_to_number(p[1]))
        off = (m - fy + 12) % 12
        fy_year = y if m >= fy else y - 1
        months = 6 if mode == 'half' else 12
        start_off = (off // 6) * 6 if mode == 'half' else 0
        start = add_months(iso_of(fy_year, fy, 1), start_off)
        end = add_days(add_months(start, months), -1)
        yl = str(fy_year) if fy == 1 else str(fy_year) + '-' + str((fy_year + 1) % 100).rjust(2, '0')
        label = (('H1 ' if start_off == 0 else 'H2 ') if mode == 'half' else 'FY ') + yl
        return {'mode': mode, 'start': start, 'end': end, 'label': label, 'short': label, 'span': span(start, end)}
    return {'mode': 'next-quarter' if mode == 'next-quarter' else 'quarter', 'start': q['start'], 'end': q['end'],
            'label': q['label'], 'short': q['label'].split(' ')[0], 'span': span(q['start'], q['end'])}


# ------------------------------------------------------------ resolving deals

def deal_key(d):
    return 'id:' + d['id'] if d.get('id') else 'nm:' + norm_key(d.get('name')) + '|' + norm_key(d.get('account'))


_FC_OMIT = _rx(r'omit|not forecast|exclude|none')
_FC_COMMIT = _rx(r'commit')
_FC_BEST = _rx(r'best')
_FC_PIPELINE = _rx(r'pipeline|upside|open|probable')
_FC_CLOSED = _rx(r'closed|won')


def forecast_from_raw(raw):
    s = clean(raw).lower()
    if not s:
        return None
    if _FC_OMIT.search(s):
        return 'omitted'
    if _FC_COMMIT.search(s):
        return 'commit'
    if _FC_BEST.search(s):
        return 'best'
    if _FC_PIPELINE.search(s):
        return 'pipeline'
    if _FC_CLOSED.search(s):
        return 'closed'
    return None


def resolve_snapshot(snap, ctx):
    """Adds status, stage order, probability, value in pence (base currency) and forecast category."""
    by_stage = ctx['stageBy']
    out = []
    for d0 in snap['deals']:
        d = dict(d0)
        d['stageKey'] = stage_key_of(d)
        st = by_stage.get(d['stageKey'])
        from_status = status_from_raw(d.get('statusRaw'))
        if from_status == 'deleted':
            continue
        d['status'] = from_status or (st['kind'] if st else 'open')
        d['stageName'] = st['name'] if st else (d.get('stage') or 'No stage')
        d['stageOrder'] = st['openIndex'] if st else -1
        if d['status'] == 'won':
            d['prob'] = 1
        elif d['status'] == 'lost':
            d['prob'] = 0
        else:
            d['prob'] = st['prob'] if st and st['kind'] == 'open' else (0.5 if st else 0.1)
        ok = owner_key(d.get('owner'))
        d['ownerName'] = (ctx['ownerAlias'].get(ok) or ctx['ownerDisplay'].get(ok) or d.get('owner')) if ok else 'No owner'
        cur = d.get('currency') or ctx['base']
        d['cur'] = cur
        if d.get('amount') is None:
            d['pence'] = 0
            d['unpriced'] = False
            d['noAmount'] = True
        else:
            rate = 1 if cur == ctx['base'] else ctx['rates'].get(cur)
            if rate is None or not (_num(rate) > 0):
                d['pence'] = 0
                d['unpriced'] = True
            else:
                d['pence'] = round_half_up(d['amount'] * rate * 100)
                d['unpriced'] = False
            d['noAmount'] = d['amount'] == 0
        fc = forecast_from_raw(d.get('forecastRaw'))
        d['fcSource'] = 'crm' if fc else 'stage'
        if d['status'] == 'won':
            d['fc'] = 'closed'
        elif d['status'] == 'lost':
            d['fc'] = 'lost'
        elif fc and fc != 'closed':
            d['fc'] = fc
        else:
            d['fc'] = 'commit' if d['prob'] >= ctx['commitAt'] else 'best' if d['prob'] >= ctx['bestAt'] else 'pipeline'
        d['key'] = deal_key(d)
        out.append(d)
    return out


# ------------------------------------------------------------ matching

def match_deals(A, B, fuzzy):
    """Pairs the deals of two snapshots. IDs first (when both files carry the
    same kind of ID), then the same name and company, then a close name at
    the same company. Deterministic: ties go to the earlier row."""
    pairs = []
    used_a, used_b = [False] * len(A), [False] * len(B)
    ids_a = [d for d in A if d.get('id')]
    ids_b = [d for d in B if d.get('id')]
    use_ids = False
    if ids_a and ids_b:
        set_a = set(d['id'] for d in ids_a)
        common = len([d for d in ids_b if d['id'] in set_a])
        use_ids = common >= max(1, min(len(ids_a), len(ids_b)) * 0.3)
    if use_ids:
        by_id = {}
        for j, d in enumerate(B):
            if d.get('id') and d['id'] not in by_id:
                by_id[d['id']] = j
        for i, d in enumerate(A):
            if not d.get('id') or d['id'] not in by_id:
                continue
            j = by_id[d['id']]
            if used_b[j]:
                continue
            used_a[i] = used_b[j] = True
            pairs.append({'a': d, 'b': B[j], 'how': 'id'})

    def nk(d):
        return norm_key(d.get('name')) + '|' + norm_key(d.get('account'))
    by_name = {}
    for j, d in enumerate(B):
        if used_b[j]:
            continue
        by_name.setdefault(nk(d), []).append(j)
    id_set_a = set(d['id'] for d in ids_a)
    for i, d in enumerate(A):
        if used_a[i]:
            continue
        lst = by_name.get(nk(d))
        if lst is None:
            continue
        # With IDs on both sides, a name match may not take a deal whose ID belongs to another deal.
        j = next((x for x in lst if not used_b[x] and not (use_ids and B[x].get('id') and B[x]['id'] in id_set_a)), None)
        if j is None:
            continue
        used_a[i] = used_b[j] = True
        pairs.append({'a': d, 'b': B[j], 'how': 'name'})
    threshold = 0 if fuzzy is None else fuzzy  # JavaScript compares s >= null as s >= 0
    cand = []
    open_b = {}  # company -> unmatched B rows, in order
    for j, e in enumerate(B):
        if not used_b[j]:
            open_b.setdefault(norm_key(e.get('account')), []).append(j)
    for i, d in enumerate(A):
        if used_a[i]:
            continue
        for j in open_b.get(norm_key(d.get('account')), []):
            e = B[j]
            if use_ids and d.get('id') and e.get('id'):
                continue
            s = similarity(d.get('name'), e.get('name'))
            if s >= threshold:
                cand.append((s, i, j))
    cand.sort(key=lambda c: (-c[0], c[1], c[2]))
    for _s, i, j in cand:
        if used_a[i] or used_b[j]:
            continue
        used_a[i] = used_b[j] = True
        pairs.append({'a': A[i], 'b': B[j], 'how': 'similar name'})
    for i, d in enumerate(A):
        if not used_a[i]:
            pairs.append({'a': d, 'b': None, 'how': ''})
    for j, d in enumerate(B):
        if not used_b[j]:
            pairs.append({'a': None, 'b': d, 'how': ''})
    return pairs


# ------------------------------------------------------------ compare

FLOW_ORDER = ['new', 'pulled', 'back', 'increased', 'decreased', 'pushed', 'won', 'lost', 'gone']
FLOW_LABEL = {
    'new': 'New', 'pulled': 'Pulled in', 'back': 'Back in', 'increased': 'Increased', 'decreased': 'Decreased',
    'pushed': 'Pushed out', 'won': 'Won', 'lost': 'Lost', 'gone': 'Gone', 'kept': 'No change', 'outside': 'Outside',
}
FLOW_SIGN = {'new': 1, 'pulled': 1, 'back': 1, 'increased': 1, 'decreased': -1, 'pushed': -1, 'won': -1, 'lost': -1,
             'gone': -1}


def in_window(d, w):
    return bool(d and d['status'] == 'open' and (w['mode'] == 'all' or (
        d.get('close') and d['close'] >= w['start'] and d['close'] <= w['end'])))


def describe_move(p, w):
    a, b, flow = p['a'], p['b'], p['flow']
    if flow == 'new':
        fresh = b.get('created') and p['since'] and b['created'] >= p['since']
        return ('New this week' if fresh else 'New to the export') + ', at ' + b['stageName']
    if flow == 'pulled':
        return 'Close date brought forward from ' + fmt_date(a['close']) + ' to ' + fmt_date(b['close'])
    if flow == 'back':
        if a['status'] != 'open':
            return 'Reopened (was ' + a['status'] + ')'
        if a.get('close'):
            return 'Close date moved from ' + fmt_date(a['close']) + ' to ' + fmt_date(b['close'])
        return 'Close date set to ' + fmt_date(b['close'])
    if flow in ('increased', 'decreased'):
        return 'Value changed'
    if flow == 'pushed':
        return 'Close date moved from ' + fmt_date(a['close']) + ' to ' + fmt_date(b['close'])
    if flow == 'won':
        return 'Won' + (' on ' + fmt_date(b['close']) if b.get('close') else '')
    if flow == 'lost':
        return 'Lost' + (': ' + b['lossReason'] if b.get('lossReason') else '')
    if flow == 'gone':
        if not b:
            return 'No longer in the export'
        return 'Close date moved before the window, to ' + fmt_date(b['close']) if b.get('close') else 'Close date removed'
    return ''


def _pair_value_name(x):
    p = x['p'] if 'p' in x and 'a' not in x else x
    d = p['b'] or p['a']
    return (-d['pence'], _u16(d['name']))


def compare(A, B, w, opts=None):
    opts = opts or {}
    fuzzy = opts.get('fuzzy')
    pairs = match_deals(A['deals'], B['deals'], 0.75 if fuzzy is None else fuzzy)
    bridge = {'start': 0, 'end': 0}
    for f in FLOW_ORDER:
        bridge[f] = 0
    counts = {f: 0 for f in FLOW_ORDER}
    rows = []
    for p in pairs:
        a, b = p['a'], p['b']
        ain, bin_ = in_window(a, w), in_window(b, w)
        va = a['pence'] if a else 0
        vb = b['pence'] if b else 0
        flow, delta = 'outside', 0
        if ain and bin_:
            delta = vb - va
            flow = 'increased' if delta > 0 else 'decreased' if delta < 0 else 'kept'
        elif ain:
            delta = -va
            if not b:
                flow = 'gone'
            elif b['status'] == 'won':
                flow = 'won'
            elif b['status'] == 'lost':
                flow = 'lost'
            elif b.get('close') and b['close'] > w['end']:
                flow = 'pushed'
            else:
                flow = 'gone'
        elif bin_:
            delta = vb
            if not a:
                flow = 'new'
            elif a['status'] != 'open':
                flow = 'back'
            elif a.get('close') and a['close'] > w['end']:
                flow = 'pulled'
            else:
                flow = 'back'
        if ain:
            bridge['start'] += va
        if bin_:
            bridge['end'] += vb
        if FLOW_SIGN.get(flow):
            bridge[flow] += abs(delta)
            counts[flow] += 1
        p['flow'], p['delta'], p['ain'], p['bin'], p['since'] = flow, delta, ain, bin_, A.get('date')
        d = b or a
        changes = []
        if a and b:
            if a['stageName'] != b['stageName']:
                changes.append('stage')
            if a['pence'] != b['pence']:
                changes.append('amount')
            if a.get('close') != b.get('close'):
                changes.append('close')
            if a['ownerName'] != b['ownerName']:
                changes.append('owner')
            if a['status'] != b['status']:
                changes.append('status')
        p['changes'] = changes
        p['key'] = d['key']
        p['owner'] = d['ownerName']
        p['text'] = describe_move(p, w)
        rows.append(p)
    check = bridge['start']
    for f in FLOW_ORDER:
        check += FLOW_SIGN[f] * bridge[f]
    bridge['balanced'] = check == bridge['end']
    slips, pulls, stage_moves, won_list, lost_list, created, value_changes, owner_changes = [], [], [], [], [], [], [], []
    for p in rows:
        a, b = p['a'], p['b']
        if (a and b and a['status'] == 'open' and b['status'] == 'open' and a.get('close') and b.get('close')
                and a['close'] != b['close']):
            days = days_between(a['close'], b['close'])
            if days > 0:
                slips.append({'p': p, 'days': days,
                              'out': a['close'] <= w['end'] and b['close'] > w['end'] and a['close'] >= w['start']})
            else:
                pulls.append({'p': p, 'days': -days})
        if (a and b and a['status'] == 'open' and b['status'] == 'open' and a['stageOrder'] >= 0 and b['stageOrder'] >= 0
                and a['stageOrder'] != b['stageOrder']):
            stage_moves.append({'p': p, 'steps': b['stageOrder'] - a['stageOrder']})
        if b and b['status'] == 'won' and (not a or a['status'] != 'won'):
            won_list.append(p)
        if b and b['status'] == 'lost' and (not a or a['status'] != 'lost'):
            lost_list.append(p)
        if not a and b:
            created.append(p)
        if a and b and a['pence'] != b['pence'] and b['status'] == 'open':
            value_changes.append(p)
        if a and b and a['ownerName'] != b['ownerName']:
            owner_changes.append(p)
    for lst in (slips, pulls, stage_moves, won_list, lost_list, created, value_changes, owner_changes):
        lst.sort(key=_pair_value_name)
    return {'pairs': rows, 'bridge': bridge, 'counts': counts, 'slips': slips, 'pulls': pulls, 'stageMoves': stage_moves,
            'won': won_list, 'lost': lost_list, 'created': created, 'valueChanges': value_changes,
            'ownerChanges': owner_changes, 'days': days_between(A.get('date'), B.get('date'))}


# ------------------------------------------------------------ history

def history(resolved, upto, fuzzy):
    """Threads deals through every snapshot up to `upto`, oldest first, and counts pushes and time in stage.

    Returns a dict keyed by id() of each deal in the last snapshot.
    """
    lst = [s for s in resolved if s.get('date') and s['date'] <= upto]
    thread = {}  # id(deal) -> thread id
    series = {}  # thread id -> [{date, d}]
    for i, s in enumerate(lst):
        if i == 0:
            for j, d in enumerate(s['deals']):
                t = 't0:' + str(j)
                thread[id(d)] = t
                series[t] = [{'date': s['date'], 'd': d}]
            continue
        prev = lst[i - 1]
        n = 0
        for p in match_deals(prev['deals'], s['deals'], fuzzy):
            if not p['b']:
                continue
            t = thread.get(id(p['a'])) if p['a'] else None
            if not t:
                t = 't' + str(i) + ':' + str(n)
                n += 1
                series[t] = []
            thread[id(p['b'])] = t
            series[t].append({'date': s['date'], 'd': p['b']})
    info = {}
    if not lst:
        return info
    last = lst[-1]
    for d in last['deals']:
        ser = series.get(thread.get(id(d))) or [{'date': last['date'], 'd': d}]
        pushes, first_push, first_close = 0, None, None
        for k in range(1, len(ser)):
            x, y = ser[k - 1]['d'], ser[k]['d']
            if (x['status'] == 'open' and y['status'] == 'open' and x.get('close') and y.get('close')
                    and y['close'] > x['close']):
                pushes += 1
                if not first_push:
                    first_push, first_close = ser[k]['date'], x['close']
        since, k = ser[-1]['date'], len(ser) - 1
        while k > 0 and ser[k - 1]['d']['stageName'] == d['stageName'] and ser[k - 1]['d']['status'] == d['status']:
            k -= 1
            since = ser[k]['date']
        since_known = k > 0  # the stage changed inside the files we have
        if d.get('stageSince'):
            since = d['stageSince'] if (d['stageSince'] < since or not since_known) else since
        elif d.get('stageDays') is not None:
            since = add_days(last['date'], -d['stageDays'])
        from_column = bool(d.get('stageSince') or d.get('stageDays') is not None)
        info[id(d)] = {
            'pushes': max(pushes, d.get('pushCount') or 0), 'firstPush': first_push, 'firstClose': first_close,
            'seen': len(ser), 'firstSeen': ser[0]['date'], 'stageSince': since, 'stageExact': since_known or from_column,
        }
    return info


# ------------------------------------------------------------ checks

SEVERITY = {'high': 0, 'medium': 1, 'low': 2}
CHECKS = {
    'overdue': 'Close date has passed', 'no-close': 'No close date', 'no-amount': 'No amount', 'unpriced': 'No exchange rate',
    'no-owner': 'No owner', 'quiet': 'Gone quiet', 'no-next-step': 'No next step', 'pushed-again': 'Pushed again and again',
    'backwards': 'Went backwards', 'jumped': 'Skipped stages', 'stuck': 'Stuck in stage', 'big-change': 'Big change in value',
    'prob-mismatch': 'Probability out of line', 'far-out': 'Close date far away', 'duplicate': 'Possible duplicate',
    'commit-risk': 'Commit at risk', 'gone': 'Disappeared', 'won-future': 'Won with a future date',
    'lost-no-reason': 'Lost with no reason', 'reopened': 'Reopened', 'late-new': 'New but already late stage',
    'past-next-step': 'Next step date has passed', 'not-updated': 'Agreed but not in the CRM',
}
_SYMBOLS = {'GBP': '£', 'EUR': '€', 'USD': '$', 'SGD': 'S$', 'AUD': 'A$', 'CAD': 'C$', 'HKD': 'HK$', 'NZD': 'NZ$',
            'JPY': '¥'}
_GROUPS = _rx(r'\B(?=(\d{3})+(?!\d))')


def money(p, cur=None):
    sym = _SYMBOLS.get(cur or 'GBP')
    v = round_half_up(p / 100)
    s = _GROUPS.sub(',', js_str(abs(v)))
    return ('-' if v < 0 else '') + (sym + s if sym is not None else s + ' ' + js_str(cur))


def run_checks(B, cmp, hist, w, settings, ctx):
    issues = []

    def add(code, sev, d, text, question):
        issues.append({'id': code + '@' + d['key'], 'code': code, 'title': CHECKS[code], 'severity': sev, 'key': d['key'],
                       'deal': d, 'owner': d['ownerName'], 'text': text, 'question': question})
    date = B.get('date')
    cur = ctx['base']
    mapping = B.get('mapping') or {}
    has_next = mapping.get('nextStep') is not None
    has_activity = mapping.get('lastActivity') is not None
    has_loss = mapping.get('lossReason') is not None
    has_prob_col = mapping.get('prob') is not None
    stale, stuck = settings.get('staleDays'), settings.get('stuckDays')
    commit_at, best_at = settings.get('commitAt'), settings.get('bestAt')
    pair_of = {}
    for p in cmp['pairs']:
        if p['b']:
            pair_of[id(p['b'])] = p
    open_ = [d for d in B['deals'] if d['status'] == 'open']

    def near_window(d):
        return d.get('close') and (in_window(d, w) or _ge(30, days_between(date, d['close'])))
    for d in open_:
        p = pair_of.get(id(d)) or {}
        pa = p.get('a')
        h = hist.get(id(d)) or {'pushes': 0}
        reasons = []
        if not d.get('close'):
            add('no-close', 'high', d, 'No close date, so it is missing from every forecast.', 'When do you expect this to close?')
        elif _str_lt(d['close'], date):
            n = days_between(d['close'], date)
            add('overdue', 'high' if near_window(d) else 'medium', d,
                'Close date ' + fmt_date(d['close']) + ' passed ' + js_str(n) + ' day' + ('' if n == 1 else 's') + ' ago.',
                'Is this still live, and what date will it really close?')
            reasons.append('its close date has passed')
        if d.get('amount') is None or d['amount'] == 0:
            add('no-amount', 'medium', d, 'No amount, so it counts as nothing.' if d.get('amount') is None else 'Amount is zero.',
                'What is it worth? A rough figure is better than none.')
        if d['unpriced']:
            add('unpriced', 'medium', d, 'Amount is in ' + js_str(d['cur']) + ' and no exchange rate is set, so it is left '
                'out of every total.', '')
        if d['ownerName'] == 'No owner':
            add('no-owner', 'medium', d, 'Nobody owns this deal.', 'Who is looking after this one?')
        if has_activity:
            last = d.get('lastActivity') or d.get('created')
            n = days_between(last, date) if last else None
            if n is None or n > _num(stale):
                add('quiet', 'high' if d['fc'] == 'commit' else 'medium', d,
                    'No activity has ever been logged.' if n is None else
                    'Nothing logged for ' + js_str(n) + ' days (last on ' + fmt_date(last) + ').',
                    'When did you last speak to them, and what is the next step?')
                reasons.append('no activity logged' if n is None else 'nothing logged for ' + js_str(n) + ' days')
        if has_next and not d.get('nextStep'):
            add('no-next-step', 'medium' if _ge(d['prob'], best_at) else 'low', d, 'No next step recorded.',
                'What is the next step, and when?')
        if d.get('nextDate') and _str_lt(d['nextDate'], date):
            add('past-next-step', 'low', d, 'The next step was due on ' + fmt_date(d['nextDate']) + '.',
                'Did it happen? What is the next step now?')
        if h['pushes'] >= 2:
            first_close = h.get('firstClose')
            add('pushed-again', 'high' if h['pushes'] >= 3 else 'medium', d,
                'Close date pushed ' + js_str(h['pushes']) + ' times'
                + (', from ' + fmt_date(first_close) + ' to ' + fmt_date(d.get('close')) if first_close else '') + '.',
                'What has changed with the buyer, and what would make this date hold?')
            reasons.append('pushed ' + js_str(h['pushes']) + ' times')
        if pa and pa['status'] == 'open' and pa['stageOrder'] >= 0 and d['stageOrder'] >= 0:
            steps = d['stageOrder'] - pa['stageOrder']
            if steps < 0:
                add('backwards', 'medium', d, 'Moved back from ' + pa['stageName'] + ' to ' + d['stageName'] + '.',
                    'What happened to move it back?')
            if steps >= 2:
                add('jumped', 'low', d, 'Moved ' + js_str(steps) + ' stages in one go, from ' + pa['stageName'] + ' to '
                    + d['stageName'] + '.', 'Did it really skip the stages in between?')
        if h.get('stageSince'):
            n = days_between(h['stageSince'], date)
            if _ge(n, stuck):
                add('stuck', 'medium', d, 'In ' + d['stageName'] + ' ' + ('since ' if h.get('stageExact') else 'since at least ')
                    + fmt_date(h['stageSince']) + ' (' + js_str(n) + ' days).', 'What is stopping it moving to the next stage?')
        if pa and pa['pence'] > 0 and d['pence'] > 0 and abs(d['pence'] - pa['pence']) / pa['pence'] >= 0.3:
            add('big-change', 'medium', d, 'Value moved from ' + money(pa['pence'], cur) + ' to ' + money(d['pence'], cur) + '.',
                'What changed the value?')
        if has_prob_col and d.get('crmProb') is not None:
            sp = (ctx['stageBy'].get(d['stageKey']) or {}).get('prob')
            if sp is not None and abs(d['crmProb'] - sp) >= 0.25:
                add('prob-mismatch', 'low', d, 'The CRM says ' + js_str(round_half_up(d['crmProb'] * 100)) + '% but '
                    + d['stageName'] + ' usually means ' + js_str(round_half_up(sp * 100)) + '%.',
                    'Which is right, the stage or the probability?')
        if d.get('close') and _num(days_between(date, d['close'])) > 365:
            add('far-out', 'low', d, 'Close date is ' + fmt_date(d['close']) + ', over a year away.',
                'Is this a real opportunity, or should it be parked?')
        if d['fc'] == 'commit':
            if d['prob'] < _num(commit_at) and d['fcSource'] == 'crm':
                reasons.append('its stage (' + d['stageName'] + ') is early for commit')
            if reasons and in_window(d, w):
                add('commit-risk', 'high', d, 'In commit for ' + w['label'] + ', but ' + ' and '.join(reasons) + '.',
                    'Is this really going to close in ' + w['label'] + '?')
        if (not pa and _ge(d['prob'], best_at) and cmp['days'] is not None and d.get('created')
                and _str_ge(d['created'], add_days(date, -14) if date else None)):
            add('late-new', 'low', d, 'Created on ' + fmt_date(d['created']) + ' and already at ' + d['stageName'] + '.',
                'Was this worked outside the CRM until now?')
        if pa and pa['status'] != 'open':
            add('reopened', 'low', d, 'Was ' + pa['status'] + ' last time, now open again at ' + d['stageName'] + '.',
                'Why was it reopened?')
    # Possible duplicates among open deals: same company, very similar name.
    seen_at = {}  # company -> open deals seen so far, in order
    for d in open_:
        seen = seen_at.setdefault(norm_key(d.get('account')), [])
        for e in seen:
            if similarity(e['name'], d['name']) >= 0.85:
                add('duplicate', 'medium', d, 'Looks like the same deal as "' + e['name'] + '" (' + e['ownerName'] + ', '
                    + money(e['pence'], cur) + ').', 'Are these the same opportunity? If so, merge them.')
                break
        seen.append(d)
    for d in B['deals']:
        if d['status'] == 'won' and d.get('close') and _str_gt(d['close'], date):
            add('won-future', 'low', d, 'Marked won but the close date is ' + fmt_date(d['close']) + '.',
                'Should the close date be the day it was won?')
    if has_loss:
        for p in cmp['lost']:
            if not p['b'].get('lossReason'):
                add('lost-no-reason', 'low', p['b'], 'Lost this week with no reason recorded.',
                    'Why was it lost? It helps the win and loss review.')
    for p in cmp['pairs']:
        if p['a'] and not p['b'] and p['a']['status'] == 'open':
            d = p['a']
            issues.append({'id': 'gone@' + d['key'], 'code': 'gone', 'title': CHECKS['gone'],
                           'severity': 'high' if p['ain'] else 'medium', 'key': d['key'], 'deal': d, 'owner': d['ownerName'],
                           'text': 'Was open at ' + d['stageName'] + ' (' + money(d['pence'], cur)
                           + ') and is not in the latest export.',
                           'question': 'Was it deleted, merged or filtered out of the export?'})
    issues.sort(key=_issue_order)
    return issues


def _issue_order(i):
    return SEVERITY[i['severity']], -i['deal']['pence'], _u16(i['deal']['name']), _u16(i['code'])


# ------------------------------------------------------------ forecast

_SUMMED = ['won', 'commit', 'best', 'pipeline', 'omitted', 'weighted', 'open', 'openCount', 'wonCount']


def _blank_forecast():
    return {'won': 0, 'commit': 0, 'best': 0, 'pipeline': 0, 'omitted': 0, 'weighted': 0, 'open': 0, 'openCount': 0,
            'wonCount': 0, 'target': None}


def _finish_forecast(o):
    o['commitForecast'] = o['won'] + o['commit']
    o['bestForecast'] = o['won'] + o['commit'] + o['best']
    o['weightedForecast'] = o['won'] + o['weighted']
    if o['target'] is not None:
        target = o['target'] if not isinstance(o['target'], str) else js_to_number(o['target'])
        tp = round_half_up(target * 100)
        o['targetPence'] = tp
        o['gap'] = max(0, tp - o['won'])
        o['coverage'] = o['open'] / o['gap'] if o['gap'] > 0 else None


def forecast(S, w, targets):
    owners = {}

    def get(o):
        if not owners.get(o):
            owners[o] = _blank_forecast()
        return owners[o]
    for d in S['deals']:
        o = get(d['ownerName'])
        if d['status'] == 'won' and (w['mode'] == 'all' or (d.get('close') and w['start'] <= d['close'] <= w['end'])):
            o['won'] += d['pence']
            o['wonCount'] += 1
        if in_window(d, w):
            o['open'] += d['pence']
            o['openCount'] += 1
            o[d['fc']] += d['pence']
            if d['fc'] != 'omitted':
                o['weighted'] += round_half_up(d['pence'] * d['prob'])
    targets = targets or {}
    for t in _okeys(targets):
        if t != '_team':
            get(t)['target'] = targets[t]
    for name in list(_okeys(owners)):
        o = owners[name]
        if not o['open'] and not o['won'] and o['target'] is None:
            del owners[name]
            continue
        _finish_forecast(o)
    total = _blank_forecast()
    values = [owners[k] for k in _okeys(owners)]
    for o in values:
        for k in _SUMMED:
            total[k] += o[k]
    own_targets = [o for o in values if o['target'] is not None]
    if targets.get('_team') is not None:
        total['target'] = targets['_team']
    elif own_targets:
        s = 0
        for o in own_targets:
            s = s + o['target']
        total['target'] = s
    else:
        total['target'] = None
    _finish_forecast(total)
    return {'owners': owners, 'total': total}


# ------------------------------------------------------------ people

def owner_merges(keys, display, keep=None):
    """Suggests which owner names are the same person written another way:
    "P Natarajan" or "Priya N" or plain "Priya" for "Priya Natarajan", when only
    one full name fits. Names the user asked to keep apart are left alone."""
    def is_full(k):
        w = k.split(' ')
        return len(w) >= 2 and len(w[0]) >= 2 and len(w[-1]) >= 2
    full = [k for k in keys if is_full(k)]
    out = []
    for k in keys:
        if k in full or (keep and k in keep):
            continue
        w = k.split(' ')
        hits, how = [], ''
        if len(w) == 2 and len(w[0]) == 1:
            hits = [f for f in full if f.split(' ')[-1] == w[1] and f.split(' ')[0][0] == w[0]]
            how = 'initial and surname'
        elif len(w) == 2 and len(w[1]) == 1:
            hits = [f for f in full if f.split(' ')[0] == w[0] and f.split(' ')[-1][0] == w[1]]
            how = 'first name and initial'
        elif len(w) == 1 and len(w[0]) >= 2:
            hits = [f for f in full if f.split(' ')[0] == w[0]]
            how = 'first name only'
        if len(hits) == 1:
            out.append({'key': k, 'from': display.get(k), 'to': display.get(hits[0]), 'toKey': hits[0], 'how': how})
    return out


# ------------------------------------------------------------ agreed last time

_PROMISE_RANK = {'not yet': 0, 'partly': 1, 'gone': 2, 'kept': 3, 'closed': 4, 'noted': 5}
PROMISE_FIELD = {'close': 'close date', 'stage': 'stage', 'amount': 'amount', 'nextStep': 'next step'}


_ISO_ONLY = _rx(r'^(\d{4})-(\d{2})-(\d{2})$')


def valid_iso(v):
    """A typed date that is a real day, as ISO: ISO first, then the usual UK forms (29/01/2027, 29 Jan 2027)."""
    t = js_trim(js_str('' if v is None else v))
    m = _ISO_ONLY.search(t)
    if m:
        return iso_of(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return parse_date(t, 'dmy') if t else None


def promises(B, agreed, ctx=None):
    """What the review agreed for each deal last time, checked against this week's
    export: did the new close date, stage, amount and next step reach the CRM?
    Only entries agreed before this export's date are checked."""
    out = []
    by_key = {}
    for d in B['deals']:
        by_key.setdefault(d['key'], d)
    agreed = agreed or {}
    for key in sorted(agreed, key=_u16):
        ag = agreed[key]
        if not isinstance(ag, dict) or not _jt(ag.get('on')) or not B.get('date') or ag['on'] >= B['date']:
            continue
        d = by_key.get(key)
        item = {'key': key, 'on': ag['on'], 'name': (d and d['name']) or (ag.get('name') if _jt(ag.get('name')) else key),
                'owner': (d and d['ownerName']) or (ag.get('owner') if _jt(ag.get('owner')) else 'No owner'),
                'deal': d, 'fields': [], 'status': ''}
        if not d:
            item['status'] = 'gone'
            out.append(item)
            continue
        if d['status'] != 'open':
            item['status'] = 'closed'
            out.append(item)
            continue
        fields = item['fields']
        close = valid_iso(ag.get('close'))
        amount = None if ag.get('amount') is None or ag.get('amount') == '' else js_to_number(ag['amount'])
        if close:
            fields.append({'field': 'close', 'want': close, 'now': d.get('close') or '', 'done': d.get('close') == close})
        if _jt(ag.get('stage')):
            fields.append({'field': 'stage', 'want': js_str(ag['stage']), 'now': d['stageName'],
                           'done': norm_key(d['stageName']) == norm_key(ag['stage'])})
        if amount is not None and _finite(amount):
            done = d.get('amount') is not None and abs(d['amount'] - amount) < 0.005
            fields.append({'field': 'amount', 'want': amount, 'now': d.get('amount'), 'done': done})
        if _jt(ag.get('nextStep')):
            now, want = norm_key(d.get('nextStep')), norm_key(ag['nextStep'])
            was = ag.get('was')
            changed = isinstance(was, dict) and was.get('nextStep') is not None and now != norm_key(was['nextStep'])
            fields.append({'field': 'nextStep', 'want': js_str(ag['nextStep']), 'now': d.get('nextStep'),
                           'done': bool(now) and (want in now or changed)})
        done = len([f for f in fields if f['done']])
        item['status'] = 'noted' if not fields else 'kept' if done == len(fields) else 'partly' if done else 'not yet'
        out.append(item)
    out.sort(key=lambda it: (_PROMISE_RANK[it['status']], _u16(it['owner']), _u16(it['name'])))
    return out


def promise_text(item, cur=None):
    """What was agreed and is still missing from the CRM, in one sentence, in the deal's own currency."""
    if item.get('deal') and item['deal'].get('cur'):
        cur = item['deal']['cur']
    miss = []
    for f in item['fields']:
        if f['done']:
            continue
        if f['field'] == 'close':
            miss.append('close date ' + fmt_date(f['want']) + ' (the CRM says ' + (fmt_date(f['now']) if f['now'] else 'no date') + ')')
        elif f['field'] == 'amount':
            now = 'none' if f['now'] is None else money(round_half_up(f['now'] * 100), cur)
            miss.append('amount ' + money(round_half_up(f['want'] * 100), cur) + ' (the CRM says ' + now + ')')
        elif f['field'] == 'stage':
            miss.append('stage ' + js_str(f['want']) + ' (the CRM says ' + js_str(f['now']) + ')')
        else:
            miss.append('next step "' + js_str(f['want']) + '"')
    return 'Agreed on ' + fmt_date(item['on']) + ': ' + '; '.join(miss) + '.'


# ------------------------------------------------------------ week by week

_HIT_FIELDS = ['due', 'dueValue', 'closed', 'won', 'lost', 'pushed', 'overdue', 'gone']


def week_by_week(dated, upto, w, fuzzy):
    """Every pair of consecutive exports up to B, with the same window: the bridge
    each week, and for each person how the deals they said would close by the
    next export actually ended (closed, pushed, or left with a past date)."""
    lst = [s for s in dated if s.get('date') and s['date'] <= upto]
    weeks = []
    people = {}
    for i in range(1, len(lst)):
        A, B = lst[i - 1], lst[i]
        if A['date'] == B['date']:
            continue
        c = compare(A, B, w, {'fuzzy': fuzzy})
        f = forecast(B, w, {})['total']
        weeks.append({'from': A['date'], 'to': B['date'], 'bridge': c['bridge'], 'counts': c['counts'], 'won': f['won'],
                      'commit': f['commit'], 'best': f['best'], 'weightedForecast': f['weightedForecast']})
        for p in c['pairs']:
            a, b = p['a'], p['b']
            # Each promised date is counted once: in the week it fell due.
            if not a or a['status'] != 'open' or not a.get('close') or a['close'] < A['date'] or a['close'] > B['date']:
                continue
            o = people.setdefault(a['ownerName'], {k: 0 for k in _HIT_FIELDS})
            o['due'] += 1
            o['dueValue'] += a['pence']
            if not b:
                o['gone'] += 1
            elif b['status'] == 'won':
                o['closed'] += 1
                o['won'] += 1
            elif b['status'] == 'lost':
                o['closed'] += 1
                o['lost'] += 1
            elif b.get('close') and b['close'] > a['close']:
                o['pushed'] += 1
            else:
                o['overdue'] += 1
    names = sorted(_okeys(people), key=_u16)
    total = {k: 0 for k in _HIT_FIELDS}
    for n in names:
        for k in _HIT_FIELDS:
            total[k] += people[n][k]

    def rate(o):
        return o['closed'] / o['due'] if o['due'] else None
    return {'weeks': weeks, 'people': [dict({'name': n, 'hitRate': rate(people[n])}, **people[n]) for n in names],
            'total': dict({'hitRate': rate(total)}, **total)}


# ------------------------------------------------------------ whole analysis

def _today():
    return datetime.now(timezone.utc).strftime('%Y-%m-%d')


def analyse(project):
    settings = default_settings()
    settings.update(project.get('settings') or {})
    tables = [f['table'] if f.get('table') and f['table'].get('kind') else read_table(f) for f in (project.get('files') or [])]
    all_snaps = [t for t in tables if t['kind'] == 'snapshot' and t['deals']]
    # Pipelines (HubSpot pipelines, Salesforce record types): every one unless the user picks some.
    pipe_count = {}
    for s in all_snaps:
        for d in s['deals']:
            if d.get('pipeline'):
                pipe_count[d['pipeline']] = pipe_count.get(d['pipeline'], 0) + 1
    chosen = settings.get('pipelines') if _jt(settings.get('pipelines')) and len(settings['pipelines']) else None
    pipelines = [{'name': n, 'deals': pipe_count[n], 'on': not chosen or n in chosen} for n in sorted(pipe_count, key=_u16)]
    pipes = set(chosen) if chosen else None
    if pipes is None:
        snaps = all_snaps
    else:
        snaps = [x for x in (dict(s, deals=[d for d in s['deals'] if not d.get('pipeline') or d['pipeline'] in pipes])
                             for s in all_snaps) if x['deals']]
    targets = dict(settings.get('targets') or {})
    for t in tables:
        if t['kind'] == 'targets':
            for k in _okeys(t['targets']):
                if targets.get(k) is None:
                    targets[k] = t['targets'][k]
    warnings = []
    if not all_snaps:
        return {'ok': False, 'tables': tables, 'warnings': ['Add at least one CRM export to start.'], 'settings': settings}
    if not snaps:
        return {'ok': False, 'tables': tables, 'settings': settings, 'pipelines': pipelines,
                'warnings': ['No deals are left in the pipelines chosen. Tick at least one pipeline under Exports.']}
    # Base currency: the user's choice, else the most common one written in the files, else GBP.
    cur_count = {}
    for s in snaps:
        for d in s['deals']:
            if d.get('currency'):
                cur_count[d['currency']] = cur_count.get(d['currency'], 0) + 1
    ranked = sorted(_okeys(cur_count), key=lambda c: (-cur_count[c], _u16(c)))
    base = settings.get('base') or (ranked[0] if ranked else None) or 'GBP'
    currencies = sorted((c for c in _okeys(cur_count) if c != base), key=_u16)
    stages = build_stages(snaps, settings.get('stages'))
    stage_by = {}
    oi = 0
    for s in stages:
        if s['kind'] == 'open':
            s['openIndex'] = oi
            oi += 1
        else:
            s['openIndex'] = -1
        stage_by[s['key']] = s
    # Owners: one display name per person, however each file writes it.
    owner_display, owner_alias = {}, {}
    sorted_snaps = sorted(snaps, key=cmp_to_key(
        lambda a, b: cmp_text(a.get('date') or '', b.get('date') or '') or cmp_text(a.get('name'), b.get('name'))))
    for s in sorted_snaps:
        for d in s['deals']:
            k = owner_key(d['owner'])
            if k and not owner_display.get(k) and '@' not in d['owner']:
                owner_display[k] = d['owner']
    for s in sorted_snaps:
        for d in s['deals']:
            k = owner_key(d['owner'])
            if k and not owner_display.get(k):
                owner_display[k] = d['owner']
    keep = [owner_key(k) for k in (settings.get('ownerKeep') or [])]
    merges = owner_merges(sorted(_okeys(owner_display), key=_u16), owner_display, keep)
    for m in merges:
        owner_alias[m['key']] = m['to']
    aliases = settings.get('ownerAliases') or {}
    for raw in _okeys(aliases):
        owner_alias[owner_key(raw)] = aliases[raw]
    tgt = {}
    for k in _okeys(targets):
        if k == '_team':
            tgt['_team'] = targets[k]
            continue
        ok = owner_key(k)
        tgt[owner_alias.get(ok) or owner_display.get(ok) or k] = targets[k]
    ctx = {'base': base, 'rates': settings.get('rates') or {}, 'stageBy': stage_by, 'ownerDisplay': owner_display,
           'ownerAlias': owner_alias, 'commitAt': settings.get('commitAt'), 'bestAt': settings.get('bestAt')}
    resolved = [dict(s, deals=resolve_snapshot(s, ctx)) for s in sorted_snaps]
    undated = [s for s in resolved if not s.get('date')]
    if undated:
        warnings.append(', '.join(js_str(s.get('name')) for s in undated)
                        + ': no date found. Set the date each export was taken.')
    dated = [s for s in resolved if s.get('date')]

    def by_name(n):
        return next((s for s in dated if s['name'] == n), None)
    B = (settings.get('to') and by_name(settings['to'])) or (dated[-1] if dated else None) or resolved[-1]
    earlier = [s for s in dated if s is not B and (not B.get('date') or s['date'] <= B['date'])]
    A = (settings.get('from') and by_name(settings['from'])) or (earlier[-1] if earlier else None) or None
    if A and B and A.get('date') and B.get('date') and A['date'] > B['date']:
        A, B = B, A
    if A and B and A.get('date') == B.get('date'):
        warnings.append(js_str(A['name']) + ' and ' + js_str(B['name']) + ' have the same date. Check the dates, or the '
                        'comparison shows no time passing.')
    gap = days_between(A['date'], B['date']) if A and B and A.get('date') and B.get('date') else 0
    if gap > 45:
        warnings.append(js_str(A['name']) + ' (' + fmt_date(A['date']) + ') and ' + js_str(B['name']) + ' ('
                        + fmt_date(B['date']) + ') are ' + js_str(gap) + ' days apart. If they are a week apart, '
                        'check the dates each export was taken.')
    w = window_for(settings, B.get('date') or _today())
    empty = {'deals': [], 'date': None, 'name': ''}
    cmp = compare(A or empty, B, w, {'fuzzy': settings.get('fuzzy')})
    hist = history(dated, B.get('date') or '9999', settings.get('fuzzy'))
    hist_b = {}
    for d in B['deals']:
        found = hist.get(id(d))
        if found:
            hist_b[id(d)] = found
        else:
            since = d.get('stageSince') or (add_days(B['date'], -d['stageDays'])
                                            if d.get('stageDays') is not None and B.get('date') else None)
            hist_b[id(d)] = {'pushes': d.get('pushCount') or 0, 'stageSince': since,
                             'stageExact': bool(d.get('stageSince') or d.get('stageDays') is not None)}
    issues = run_checks(B, cmp, hist_b, w, settings, ctx)
    kept = promises(B, project.get('agreed') or {}, ctx)
    for it in kept:
        if it['status'] in ('not yet', 'partly') and it['deal']:
            issues.append({'id': 'not-updated@' + it['key'], 'code': 'not-updated', 'title': CHECKS['not-updated'],
                           'severity': 'medium', 'key': it['key'], 'deal': it['deal'], 'owner': it['deal']['ownerName'],
                           'text': promise_text(it, base), 'question': 'Can the CRM be updated to match what was agreed?'})
    issues.sort(key=_issue_order)
    weekly = week_by_week(dated, B.get('date') or '9999', w, settings.get('fuzzy'))
    f_b = forecast(B, w, tgt)
    f_a = forecast(A, w, tgt) if A else None
    unpriced = len([d for d in B['deals'] if d['unpriced']])
    if unpriced:
        warnings.append(js_str(unpriced) + ' deal' + (' is' if unpriced == 1 else 's are') + ' in another currency with no '
                        'exchange rate, so ' + ('it is' if unpriced == 1 else 'they are') + ' left out of the totals.')
    names = [d['ownerName'] for d in B['deals']] + ([d['ownerName'] for d in A['deals']] if A else [])
    owners = sorted(dict.fromkeys(names), key=_u16)
    return {
        'ok': True, 'version': VERSION, 'tables': tables, 'snapshots': resolved, 'A': A, 'B': B, 'window': w, 'base': base,
        'currencies': currencies, 'stages': stages, 'cmp': cmp, 'hist': hist_b, 'issues': issues, 'forecastA': f_a,
        'forecastB': f_b, 'warnings': warnings, 'owners': owners, 'settings': settings, 'targets': tgt, 'promises': kept,
        'weekly': weekly, 'merges': merges, 'pipelines': pipelines,
    }


# ------------------------------------------------------------ words

def plural(n, one, many=None):
    return js_str(n) + ' ' + (one if n == 1 else (many or one + 's'))


_VERB = {'pushed': 'pushed out', 'won': 'won', 'lost': 'lost', 'gone': 'gone from the export or re-dated',
         'decreased': 'cut from deal values', 'new': 'new', 'pulled': 'pulled in', 'back': 'back in',
         'increased': 'added to deal values'}


def headline(r):
    """The one-sentence answer: what happened to the window's pipeline since last time."""
    if not r.get('ok') or not r.get('A'):
        return None
    b, cur = r['cmp']['bridge'], r['base']
    outs = [{'f': f, 'v': b[f]} for f in ('pushed', 'won', 'lost', 'gone', 'decreased') if b[f] > 0]
    outs.sort(key=lambda x: -x['v'])
    ins = [{'f': f, 'v': b[f]} for f in ('new', 'pulled', 'back', 'increased') if b[f] > 0]
    ins.sort(key=lambda x: -x['v'])
    text = ('Since ' + weekday(r['A']['date']) + ' ' + fmt_date(r['A']['date'], False) + ', ' + r['window']['label']
            + ' pipeline went from ' + money(b['start'], cur) + ' to ' + money(b['end'], cur)
            + (': ' + money(outs[0]['v'], cur) + ' ' + _VERB[outs[0]['f']] if outs else '')
            + (', ' + money(outs[1]['v'], cur) + ' ' + _VERB[outs[1]['f']] if len(outs) > 1 else '')
            + (' and ' + money(ins[0]['v'], cur) + ' ' + _VERB[ins[0]['f']] if ins else '') + '.')
    return {
        'from': r['A']['date'], 'to': r['B']['date'], 'start': b['start'], 'end': b['end'], 'change': b['end'] - b['start'],
        'biggestOut': {'flow': outs[0]['f'], 'value': outs[0]['v'], 'words': _VERB[outs[0]['f']]} if outs else None,
        'biggestIn': {'flow': ins[0]['f'], 'value': ins[0]['v'], 'words': _VERB[ins[0]['f']]} if ins else None,
        'text': text,
    }


# ------------------------------------------------------------ exports

def pounds(p):
    """Pence as a plain decimal string, by integer arithmetic so every language agrees."""
    a = abs(p)
    whole = math.floor(a / 100) if isinstance(a, float) else a // 100
    return ('-' if p < 0 else '') + js_str(whole) + '.' + js_str(a % 100).rjust(2, '0')


def ratio2(x):
    return js_to_fixed(round_half_up(x * 100) / 100, 2)


_MOVE_ORDER = FLOW_ORDER + ['kept', 'outside']


def movements_csv(r):
    out = [['Deal', 'Company', 'Owner', 'Movement', 'Value before', 'Value after', 'Change to window pipeline',
            'Stage before', 'Stage after', 'Close date before', 'Close date after', 'What happened', 'Matched by', 'Deal ID']]
    rows = [p for p in r['cmp']['pairs'] if p['flow'] != 'outside' or p.get('changes') or not p['a'] or not p['b']]
    rows.sort(key=lambda p: (_MOVE_ORDER.index(p['flow']), -abs(p['delta']), _u16((p['b'] or p['a'])['name'])))
    for p in rows:
        a, b = p['a'], p['b']
        d = b or a
        out.append([d['name'], d['account'], p['owner'], FLOW_LABEL[p['flow']], pounds(a['pence']) if a else '',
                    pounds(b['pence']) if b else '', pounds(p['delta']), a['stageName'] if a else '',
                    b['stageName'] if b else '', (a.get('close') or '') if a else '', (b.get('close') or '') if b else '',
                    p['text'] or ('Changed: ' + ', '.join(p['changes']) if p['changes'] else ''), p['how'], d.get('id') or ''])
    return to_csv(out)


def issues_csv(r, review=None):
    out = [['Severity', 'Check', 'Deal', 'Company', 'Owner', 'Value', 'What we found', 'Question for the owner', 'Status',
            'Deal ID']]
    for i in r['issues']:
        status = (review or {}).get(i['id']) if review else None
        out.append([i['severity'], i['title'], i['deal']['name'], i['deal']['account'], i['owner'], pounds(i['deal']['pence']),
                    i['text'], i['question'], status if _jt(status) else 'open', i['deal'].get('id') or ''])
    return to_csv(out)


def _forecast_line(name, o):
    return [name, '' if o.get('targetPence') is None else pounds(o['targetPence']), pounds(o['won']), pounds(o['commit']),
            pounds(o['best']), pounds(o['pipeline']), pounds(o['omitted']), pounds(o['weighted']),
            pounds(o['commitForecast']), pounds(o['bestForecast']), pounds(o['weightedForecast']),
            '' if o.get('gap') is None else pounds(o['gap']), '' if o.get('coverage') is None else ratio2(o['coverage'])]


def forecast_csv(r):
    f = r['forecastB']
    out = [['Owner', 'Target', 'Won', 'Commit', 'Best case', 'Pipeline', 'Omitted from the forecast', 'Weighted open deals', 'Won plus commit',
            'Won plus commit plus best case', 'Won plus weighted', 'Gap to target', 'Coverage of gap (open pipeline / gap)']]
    for name in sorted(f['owners'], key=_u16):
        out.append(_forecast_line(name, f['owners'][name]))
    out.append(_forecast_line('Total', f['total']))
    return to_csv(out)


def deals_csv(S):
    out = [['Deal ID', 'Deal', 'Company', 'Owner', 'Stage', 'Status', 'Amount', 'Currency', 'Value in base currency',
            'Close date', 'Created', 'Last activity', 'Next step', 'Probability', 'Forecast category']]
    for d in S['deals']:
        out.append([d['id'], d['name'], d['account'], d['ownerName'], d['stageName'], d['status'],
                    '' if d.get('amount') is None else d['amount'], d['cur'], pounds(d['pence']), d.get('close') or '',
                    d.get('created') or '', d.get('lastActivity') or '', d['nextStep'],
                    js_str(round_half_up(d['prob'] * 100)) + '%', d['fc']])
    return to_csv(out)


def owner_agenda(r, owner, review=None):
    """What to talk about with one owner: their issues plus the moves that cost the window."""
    items = {}

    def push(d, line, q, sev):
        k = d['key']
        if k not in items:
            items[k] = {'deal': d, 'lines': [], 'questions': [], 'sev': 9}
        it = items[k]
        if line and line not in it['lines']:
            it['lines'].append(line)
        if q and q not in it['questions'] and not ('next step' in q and any('next step' in x for x in it['questions'])):
            it['questions'].append(q)
        it['sev'] = min(it['sev'], sev)
    label, base = r['window']['label'], r['base']
    for p in r['cmp']['pairs']:
        if p['owner'] != owner:
            continue
        d = p['b'] or p['a']
        if p['flow'] == 'pushed':
            push(d, p['text'] + ' (out of ' + label + ').', 'What moved the date, and is ' + fmt_date(p['b']['close'])
                 + ' realistic?', 0)
        if p['flow'] == 'decreased':
            push(d, 'Value down from ' + money(p['a']['pence'], base) + ' to ' + money(p['b']['pence'], base) + '.',
                 'What changed the value?', 1)
        if p['flow'] == 'lost':
            push(d, p['text'] + '.', '', 2)
        if p['flow'] == 'won':
            push(d, 'Won: ' + money(p['b']['pence'], base) + '.', '', 3)
    for i in r['issues']:
        if i['owner'] != owner:
            continue
        st = review.get(i['id']) if review else None
        if _jt(st):
            continue
        push(i['deal'], i['text'], i['question'], SEVERITY[i['severity']])
    return sorted(items.values(), key=lambda it: (it['sev'], -it['deal']['pence'], _u16(it['deal']['name'])))


def owner_message(r, owner, review=None):
    items = owner_agenda(r, owner, review)
    f = r['forecastB']['owners'].get(owner)
    base = r['base']
    first = owner.split(' ')[0]
    lines = ['Hi ' + first + ',', '', 'Ahead of the pipeline review, a few deals to look at from the '
             + fmt_date(r['B']['date']) + ' export.']
    if f:
        lines.append('')
        lines.append(r['window']['label'] + ' so far: ' + money(f['won'], base) + ' won, ' + money(f['commit'], base)
                     + ' in commit, ' + money(f['best'], base) + ' best case'
                     + (', against a target of ' + money(f['targetPence'], base) if f['target'] is not None else '') + '.')
    if not items:
        lines += ['', 'Nothing to chase this week. Thank you.']
        return '\n'.join(lines)
    lines.append('')
    for n, it in enumerate(items):
        d = it['deal']
        lines.append(js_str(n + 1) + '. ' + d['name'] + ' (' + money(d['pence'], base) + ', ' + d['stageName']
                     + (', closing ' + fmt_date(d['close']) if d.get('close') else '') + ')')
        for line in it['lines']:
            lines.append('   ' + line)
        for q in it['questions']:
            lines.append('   > ' + q)
    lines += ['', 'If the CRM is out of date on any of these, could you update it before the meeting?', '', 'Thanks']
    return '\n'.join(lines)


_LONE_SURROGATE = re.compile('[\ud800-\udfff]')


def utf8_bytes(s):
    # TextEncoder writes a lone surrogate as U+FFFD.
    return _LONE_SURROGATE.sub('\ufffd', s).encode('utf-8')


def _b64(data):
    return base64.b64encode(data).decode('ascii')


def encode_header_utf8(s):
    return s if re.fullmatch('[\x20-\x7e]*', s) else '=?UTF-8?B?' + _b64(utf8_bytes(s)) + '?='


def eml_draft(to, subject, body):
    """An unsent email draft (.eml) Outlook and Apple Mail open ready to send."""
    b = re.sub('(.{76})', '\\1\r\n', _b64(utf8_bytes(body.replace('\n', '\r\n'))))
    return '\r\n'.join(['X-Unsent: 1', 'To: ' + (to or ''), 'Subject: ' + encode_header_utf8(subject), 'MIME-Version: 1.0',
                        'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: base64', '', b, ''])


def summary_markdown(r, review=None):
    b, cur, f = r['cmp']['bridge'], r['base'], r['forecastB']['total']
    L = []
    L.append('*Pipeline review: ' + r['window']['label'] + ', ' + fmt_date(r['A']['date'] if r.get('A') else r['B']['date'])
             + ' to ' + fmt_date(r['B']['date']) + '*')
    L.append('')
    h = headline(r)
    if h:
        L.append(h['text'])
    L.append('')
    L.append('*What moved*')
    L.append('- Start: ' + money(b['start'], cur))
    for k in FLOW_ORDER:
        if b[k]:
            L.append('- ' + FLOW_LABEL[k] + ': ' + ('+' if FLOW_SIGN[k] > 0 else '-') + money(b[k], cur) + ' ('
                     + plural(r['cmp']['counts'][k], 'deal') + ')')
    L.append('- End: ' + money(b['end'], cur))
    L.append('')
    L.append('*Forecast*')
    L.append('- Won so far: ' + money(f['won'], cur))
    L.append('- Won plus commit: ' + money(f['commitForecast'], cur))
    L.append('- Won plus commit plus best case: ' + money(f['bestForecast'], cur))
    L.append('- Weighted: ' + money(f['weightedForecast'], cur))
    if f['target'] is not None:
        L.append('- Target: ' + money(f['targetPence'], cur) + ', gap ' + money(f['gap'], cur)
                 + (', open pipeline covers it ' + js_to_fixed(round_half_up(f['coverage'] * 10) / 10, 1) + ' times'
                    if f['coverage'] is not None else ''))
    review = review or {}
    open_ = [i for i in r['issues'] if not _jt(review.get(i['id']))]
    high = [i for i in open_ if i['severity'] == 'high']
    L.append('')
    L.append('*To sort out*: ' + plural(len(open_), 'check') + ' open, ' + js_str(len(high)) + ' high')
    shown = set()
    for i in high:
        if i['key'] in shown or len(shown) >= 8:
            continue
        shown.add(i['key'])
        L.append('- ' + i['deal']['name'] + ' (' + i['owner'] + '): ' + i['text'])
    return '\n'.join(L) + '\n'


def export_date(iso, style):
    """An ISO date written the way an export writes its dates: ISO, day first or month first."""
    m = _ISO_ONLY.search(js_str(iso) if _jt(iso) else '')
    if not m or not style or style == 'iso':
        return iso
    return m.group(2) + '/' + m.group(3) + '/' + m.group(1) if style == 'mdy' else m.group(3) + '/' + m.group(2) + '/' + m.group(1)


def _agreed_cell(a, f, style):
    if a.get(f) is None:
        return ''
    if f == 'close':
        return export_date(valid_iso(a[f]) or js_str(a[f]), style)
    return js_str(a[f])


def crm_update_csv(r, agreed):
    """A file to bring agreed changes back into the CRM, using the export's own column names."""
    B = r['B']
    mapping = B['mapping']

    def hdr(f):
        return B['headers'][mapping[f]] if mapping.get(f) is not None else FIELD_LABEL[f]

    def current(a):
        """Agreed in this review: entries agreed before this export's date are left out."""
        return _jt(a) and isinstance(a, dict) and not (_jt(a.get('on')) and B.get('date') and a['on'] < B['date'])

    def given(a, f):
        return a.get(f) is not None and a.get(f) != ''
    used = [f for f in ('close', 'stage', 'amount', 'nextStep')
            if any(current(agreed.get(d['key'])) and given(agreed[d['key']], f) for d in B['deals'])]
    id_col = hdr('id') if mapping.get('id') is not None else None
    head = ([id_col] if id_col else []) + [hdr('name')] + [hdr(f) for f in used] + ['Note from review']
    out = [head]
    for d in B['deals']:
        a = agreed.get(d['key'])
        if not current(a):
            continue
        if not (any(given(a, f) for f in used) or _jt(a.get('note'))):
            continue
        out.append(([d['id']] if id_col else []) + [d['name']] + [_agreed_cell(a, f, B.get('dateStyle')) for f in used]
                   + [a['note'] if _jt(a.get('note')) else ''])
    return {'csv': to_csv(out), 'rows': len(out) - 1}


def ics_escape(t):
    return js_str(t).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\r\n', '\\n').replace('\n', '\\n')


def ics_fold(line):
    """Folds a calendar line at 75 bytes of UTF-8, never inside a character (RFC 5545)."""
    out = []
    cur, size = [], 0
    for ch in line:
        cp = ord(ch)
        n = 1 if cp < 0x80 else 2 if cp < 0x800 else 3 if cp < 0x10000 else 4
        if size + n > 75:
            out.append(''.join(cur))
            cur, size = [' '], 1
        cur.append(ch)
        size += n
    out.append(''.join(cur))
    return '\r\n'.join(out)


def fnv1a(t):
    """A short fingerprint of a deal key (32-bit FNV-1a over UTF-16 units), so similar keys get different event IDs."""
    h = 0x811c9dc5
    units = t.encode('utf-16-le', 'surrogatepass')
    for i in range(0, len(units), 2):
        h = ((h ^ (units[i] | units[i + 1] << 8)) * 0x01000193) & 0xffffffff
    return '%08x' % h


_NOT_UID = re.compile('[^A-Za-z0-9]+')


def follow_ups_ics(r, agreed, stamp=None):
    """A calendar (.ics) of the dates to watch: every open commit and best-case
    deal in the window on its close date (or the date agreed in the review),
    as all-day events with the owner and value in the title."""
    B, w = r['B'], r['window']
    L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//What moved//Pipeline review//EN', 'CALSCALE:GREGORIAN',
         'METHOD:PUBLISH', ics_fold('X-WR-CALNAME:' + ics_escape('Dates to watch, ' + w['label']))]
    n = 0
    for d in B['deals']:
        if d['status'] != 'open':
            continue
        ag = (agreed or {}).get(d['key'])
        ag_close = valid_iso(ag.get('close')) if isinstance(ag, dict) else None
        date = ag_close or d.get('close')
        if not date or not (d['fc'] in ('commit', 'best') or ag_close):
            continue
        if B.get('date') and date < B['date']:
            continue  # already past: the deal checks cover it
        if w['mode'] != 'all' and (date < w['start'] or date > w['end']) and not ag_close:
            continue
        day, nxt = date.replace('-', ''), add_days(date, 1).replace('-', '')
        kind = 'commit' if d['fc'] == 'commit' else 'best case' if d['fc'] == 'best' else 'agreed in review'
        when = '. Date agreed in the review on ' + fmt_date(valid_iso(ag.get('on')) or B['date']) + '.' if ag_close else '.'
        nxt_step = ' Next step: ' + d['nextStep'] if d.get('nextStep') else ''
        L += ['BEGIN:VEVENT', 'UID:' + _NOT_UID.sub('-', d['key'])[:40] + '-' + fnv1a(d['key']) + '@what-moved',
              'DTSTAMP:' + (stamp or '20260101T000000Z'), 'DTSTART;VALUE=DATE:' + day, 'DTEND;VALUE=DATE:' + nxt,
              ics_fold('SUMMARY:' + ics_escape('Due to close: ' + d['name'] + ' (' + d['ownerName'] + ', '
                                               + money(d['pence'], r['base']) + ')')),
              ics_fold('DESCRIPTION:' + ics_escape(d['stageName'] + ', ' + kind + when + nxt_step)),
              'TRANSP:TRANSPARENT', 'END:VEVENT']
        n += 1
    L.append('END:VCALENDAR')
    return {'ics': '\r\n'.join(L) + '\r\n', 'events': n}


def js_json(v):
    """JSON.stringify for plain data, with JavaScript's number format and key order."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, (int, float)):
        return js_num_str(v) if _finite(v) else 'null'
    if isinstance(v, str):
        return _LONE_SURROGATE.sub(lambda m: '\\u%04x' % ord(m.group(0)), json.dumps(v, ensure_ascii=False))
    if isinstance(v, (list, tuple)):
        return '[' + ','.join(js_json(x) for x in v) + ']'
    if isinstance(v, dict):
        return '{' + ','.join(js_json(str(k)) + ':' + js_json(v[k]) for k in _okeys(v)) + '}'
    return 'null'


def project_json(project):
    files = []
    for f in project.get('files') or []:
        e = {'name': f.get('name')}
        if f.get('text') is not None:
            e['text'] = f['text']
        elif f.get('rows') is not None:
            e['rows'] = f['rows']
        for k in ('date', 'lastModified', 'mapping', 'order'):
            if _jt(f.get(k)):
                e[k] = f[k]
        files.append(e)
    out = {'app': 'what-moved', 'version': VERSION, 'saved': project.get('saved') or None, 'files': files,
           'settings': project.get('settings') or {}, 'review': project.get('review') or {}}
    if _jt(project.get('reviewDate')):
        out['reviewDate'] = project['reviewDate']
    out['agreed'] = project.get('agreed') or {}
    return js_json(out)


def _no_constants(name):
    raise ValueError(name)


def _json_parse(text):
    return json.loads(text, parse_constant=_no_constants)


def read_project(text):
    try:
        p = _json_parse(text)
    except ValueError:
        raise ValueError('This file is not a What moved project (it is not valid JSON).')
    if not isinstance(p, dict) or p.get('app') != 'what-moved':
        raise ValueError('This file is not a What moved project.')
    if not isinstance(p.get('files'), list):
        raise ValueError('The project has no files in it.')
    return {'files': p['files'], 'settings': p['settings'] if _jt(p.get('settings')) else {},
            'review': p['review'] if _jt(p.get('review')) else {},
            'reviewDate': p['reviewDate'] if _jt(p.get('reviewDate')) else None,
            'agreed': p['agreed'] if _jt(p.get('agreed')) else {}}


def read_rates_file(text):
    """A stage-probability file written by the companion's history command."""
    try:
        p = _json_parse(text)
    except ValueError:
        return None
    if not isinstance(p, dict) or p.get('app') != 'what-moved' or p.get('kind') != 'stage-rates' \
            or not isinstance(p.get('stages'), list):
        return None
    out = []
    for s in p['stages']:
        if not (isinstance(s, dict) and _jt(s.get('name'))):
            continue
        rate = s.get('winRate')
        if not isinstance(rate, (int, float)) or isinstance(rate, bool):
            continue
        out.append({'name': s['name'], 'prob': max(0, min(1, rate)), 'deals': s.get('deals') or 0})
    return out


TEMPLATE = to_csv([
    ['Deal ID', 'Deal name', 'Company', 'Owner', 'Stage', 'Amount', 'Currency', 'Close date', 'Created', 'Last activity',
     'Next step', 'Forecast category'],
    ['D-1001', 'Example Ltd - annual licence', 'Example Ltd', 'Your Name', 'Proposal', '12500', 'GBP', '19/12/2026',
     '02/10/2026', '03/12/2026', 'Send revised quote', ''],
    ['D-1002', 'Sample Co - training day', 'Sample Co', 'Your Name', 'Closed won', '4000', 'GBP', '01/12/2026',
     '15/09/2026', '01/12/2026', '', ''],
])
TARGETS_TEMPLATE = to_csv([['Owner', 'Target'], ['Your Name', '50000']])


# ------------------------------------------------------------ reading files from disk

def _c1_bytes(err):
    # windows-1252 as browsers read it: the five unassigned bytes become C1 controls.
    return ''.join(chr(b) for b in err.object[err.start:err.end]), err.end


codecs.register_error('whatmoved-c1', _c1_bytes)


def decode_text(data):
    """Bytes to text as the app reads a dropped file: UTF-8, else Windows-1252, or UTF-16 with a BOM."""
    data = bytes(data)
    text = data.decode('utf-8', 'replace')
    if text[:1] == '\ufeff':
        text = text[1:]
    if '\ufffd' in text:
        text = data.decode('cp1252', 'whatmoved-c1')
    if data[:2] == b'\xff\xfe':
        text = data[2:].decode('utf-16-le', 'replace')
    return text
