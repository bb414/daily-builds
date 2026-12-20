"""Bytes and text: decoding, base64, quoted-printable, zip, CSV, XML and xlsx.

A port of the "bytes", "base64", "CRC and zip", "CSV", "XML", "XLSX" and
"quoted-printable" parts of the browser model. Strings are ordinary Python
strings (code points); JavaScript's UTF-16 strings only differ for characters
outside the Basic Multilingual Plane, which the helpers in ``jsc`` handle where
it matters.
"""

import base64
import datetime
import zlib

from .jsc import (exec_, from_char_code, is_finite, js_re, js_round, jlen, jslice, num_str, parse_float,
                  parse_int, sub, test, to_number, trim)


class ModelError(Exception):
    """An error the model reports to the person, with its message as written."""

    @property
    def message(self):
        return self.args[0] if self.args else ''


# ------------------------------------------------------------------ bytes

def to_bytes(x):
    if isinstance(x, (bytes, bytearray, memoryview)):
        return bytes(x)
    if isinstance(x, str):
        return utf8_encode(x)
    raise TypeError('Expected bytes')


def utf8_encode(s):
    return s.encode('utf-8', 'surrogatepass')


def utf8_decode_strict(b, start=0, end=None):
    """Strict UTF-8: None when the bytes are not valid UTF-8."""
    try:
        return bytes(b[start:end]).decode('utf-8')
    except UnicodeDecodeError:
        return None


def utf8_decode(b):
    s = utf8_decode_strict(b)
    return decode_single_byte(b, 'windows-1252') if s is None else s


# The two Windows code pages people's old exports turn up in. Bytes the code
# page leaves undefined become U+FFFD.
CP1252_HIGH = [0x20ac, 0xfffd, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030, 0x0160, 0x2039, 0x0152, 0xfffd, 0x017d, 0xfffd,
               0xfffd, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0xfffd, 0x017e, 0x0178]
CP1250_HIGH = [0x20ac, 0xfffd, 0x201a, 0xfffd, 0x201e, 0x2026, 0x2020, 0x2021, 0xfffd, 0x2030, 0x0160, 0x2039, 0x015a, 0x0164, 0x017d, 0x0179,
               0xfffd, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0xfffd, 0x2122, 0x0161, 0x203a, 0x015b, 0x0165, 0x017e, 0x017a,
               0x00a0, 0x02c7, 0x02d8, 0x0141, 0x00a4, 0x0104, 0x00a6, 0x00a7, 0x00a8, 0x00a9, 0x015e, 0x00ab, 0x00ac, 0x00ad, 0x00ae, 0x017b,
               0x00b0, 0x00b1, 0x02db, 0x0142, 0x00b4, 0x00b5, 0x00b6, 0x00b7, 0x00b8, 0x0105, 0x015f, 0x00bb, 0x013d, 0x02dd, 0x013e, 0x017c,
               0x0154, 0x00c1, 0x00c2, 0x0102, 0x00c4, 0x0139, 0x0106, 0x00c7, 0x010c, 0x00c9, 0x0118, 0x00cb, 0x011a, 0x00cd, 0x00ce, 0x010e,
               0x0110, 0x0143, 0x0147, 0x00d3, 0x00d4, 0x0150, 0x00d6, 0x00d7, 0x0158, 0x016e, 0x00da, 0x0170, 0x00dc, 0x00dd, 0x0162, 0x00df,
               0x0155, 0x00e1, 0x00e2, 0x0103, 0x00e4, 0x013a, 0x0107, 0x00e7, 0x010d, 0x00e9, 0x0119, 0x00eb, 0x011b, 0x00ed, 0x00ee, 0x010f,
               0x0111, 0x0144, 0x0148, 0x00f3, 0x00f4, 0x0151, 0x00f6, 0x00f7, 0x0159, 0x016f, 0x00fa, 0x0171, 0x00fc, 0x00fd, 0x0163, 0x02d9]

_TABLE_1252 = {0x80 + i: chr(cp) for i, cp in enumerate(CP1252_HIGH)}
_TABLE_1250 = {0x80 + i: chr(cp) for i, cp in enumerate(CP1250_HIGH)}


def decode_single_byte(b, which):
    table = _TABLE_1250 if which == 'windows-1250' else _TABLE_1252
    return bytes(b).decode('latin-1').translate(table)


def decode_utf16(b, little):
    b = bytes(b)
    n = len(b) - len(b) % 2
    return b[:n].decode('utf-16-le' if little else 'utf-16-be', 'surrogatepass')


# Letters that point to Central European (1250) or Western (1252) text.
CE_LETTERS = '\u011b\u0161\u010d\u0159\u017e\u00fd\u016f\u0165\u010f\u0148\u013e\u013a\u0155\u0105\u0119\u0142\u0144\u015b\u017a\u017c\u0151\u0171\u011a\u0160\u010c\u0158\u017d\u00dd\u016e\u0164\u010e\u0147\u013d\u0139\u0154\u0104\u0118\u0141\u0143\u015a\u0179\u017b\u0150\u0170'
WE_LETTERS = '\u00e0\u00e2\u00e6\u00e7\u00e8\u00ea\u00eb\u00ee\u00ef\u00f1\u00f2\u00f4\u0153\u00f9\u00fb\u00fc\u00ff\u00df\u00e9\u00e1\u00ed\u00f3\u00fa\u00e4\u00f6\u00c0\u00c2\u00c6\u00c7\u00c8\u00ca\u00cb\u00ce\u00cf\u00d1\u00d2\u00d4\u0152\u00d9\u00db\u00dc\u0178\u00c9\u00c1\u00cd\u00d3\u00da\u00c4\u00d6'
ODD_1252 = '\u00f8\u00f0\u00fe\u00de\u00d0\u00d8\u00b9\u00b2\u00b3\u00bc\u00bd\u00be\u00a4\u00a6\u00a8\u00af\u00b8\u00aa\u00ba'
ODD_1250 = '\u02c7\u02d8\u02db\u02dd\u02d9\u0162\u0163\u0102\u0103\u015e\u015f'


def score_text(s, good, odd):
    n = 0
    for ch in s:
        if ch in good:
            n += 1
        elif ch in odd:
            n -= 3
        elif ch == '\ufffd':
            n -= 5
    return n


def decode_text(data):
    """Works out how a file's bytes are written. Returns {text, encoding, why}."""
    b = to_bytes(data)
    if len(b) >= 3 and b[0] == 0xef and b[1] == 0xbb and b[2] == 0xbf:
        t = utf8_decode_strict(b, 3)
        if t is None:
            return {'text': decode_single_byte(b[3:], 'windows-1252'), 'encoding': 'windows-1252', 'why': 'marked as UTF-8 but is not'}
        return {'text': t, 'encoding': 'utf-8', 'why': 'marked as UTF-8'}
    if len(b) >= 2 and b[0] == 0xff and b[1] == 0xfe:
        return {'text': decode_utf16(b[2:], True), 'encoding': 'utf-16le', 'why': 'marked as UTF-16'}
    if len(b) >= 2 and b[0] == 0xfe and b[1] == 0xff:
        return {'text': decode_utf16(b[2:], False), 'encoding': 'utf-16be', 'why': 'marked as UTF-16'}
    # UTF-16 without a mark: every other byte zero in the first few hundred
    zero_even = zero_odd = 0
    lim = min(len(b), 400)
    for i in range(lim):
        if b[i] == 0:
            if i % 2:
                zero_odd += 1
            else:
                zero_even += 1
    if lim >= 8 and zero_odd > lim * 0.3:
        return {'text': decode_utf16(b, True), 'encoding': 'utf-16le', 'why': 'every other byte empty'}
    if lim >= 8 and zero_even > lim * 0.3:
        return {'text': decode_utf16(b, False), 'encoding': 'utf-16be', 'why': 'every other byte empty'}
    u = utf8_decode_strict(b)
    if u is not None:
        ascii_only = all(x <= 127 for x in b)
        return {'text': u, 'encoding': 'ascii' if ascii_only else 'utf-8', 'why': 'plain letters only' if ascii_only else 'valid UTF-8'}
    w = decode_single_byte(b, 'windows-1252')
    c = decode_single_byte(b, 'windows-1250')
    sw = score_text(w, WE_LETTERS, ODD_1252)
    sc = score_text(c, CE_LETTERS, ODD_1250)
    if sc > sw:
        return {'text': c, 'encoding': 'windows-1250', 'why': 'Central European letters (as Czech, Slovak or Polish Windows save)'}
    return {'text': w, 'encoding': 'windows-1252', 'why': 'Western letters (as Excel on Windows saves)'}


def bytes_to_text(data, charset):
    cs = (charset or 'utf-8').lower().replace('_', '-')
    if cs in ('utf-8', 'utf8'):
        return utf8_decode(data)
    if cs in ('windows-1250', 'cp1250', 'iso-8859-2', 'latin2'):
        return decode_single_byte(data, 'windows-1250')
    return decode_single_byte(data, 'windows-1252')


# ---------------------------------------------------------------- base64

B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
B64_INDEX = {ch: i for i, ch in enumerate(B64)}
B64_INDEX['-'] = 62
B64_INDEX['_'] = 63


def b64_encode(data):
    return base64.b64encode(to_bytes(data)).decode('ascii')


def b64_decode(s):
    """Returns None when the text is not base64 at all."""
    clean = sub(r'[\s=]+', '', str(s), 'g')
    if not test(r'^[A-Za-z0-9+/_-]*$', clean):
        return None
    n = len(clean)
    if n % 4 == 1:
        return None
    whole = n - n % 4
    out = bytearray(base64.b64decode(clean[:whole].replace('-', '+').replace('_', '/'))) if whole else bytearray()
    rest = clean[whole:]
    idx = B64_INDEX
    if len(rest) == 2:
        v = (idx[rest[0]] << 18) | (idx[rest[1]] << 12)
        out.append(v >> 16)
    elif len(rest) == 3:
        v = (idx[rest[0]] << 18) | (idx[rest[1]] << 12) | (idx[rest[2]] << 6)
        out.append(v >> 16)
        out.append((v >> 8) & 255)
    return bytes(out)


# ------------------------------------------------------------ CRC and zip

def crc32(b):
    return zlib.crc32(bytes(b)) & 0xffffffff


def inflate_raw(src, expected=None):
    """A plain DEFLATE decoder (RFC 1951) for zips and .xlsx files. Uses zlib,
    reporting the same two failures as the browser's own decoder."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(bytes(src))
    except zlib.error:
        raise ModelError('damaged')
    if not d.eof:
        raise ModelError('cut short')
    return out


def _u16(b, p):
    if p < 0:
        return 0
    lo = b[p] if p < len(b) else 0
    hi = b[p + 1] if p + 1 < len(b) else 0
    return lo | (hi << 8)


def _u32(b, p):
    if p < 0:
        return 0
    v = 0
    for k in range(4):
        if p + k < len(b):
            v |= b[p + k] << (8 * k)
    return v


class Zip:
    """A read zip: entries (dicts with name, method, csize, size, offset,
    encrypted), read(entry or name) and find(name)."""

    def __init__(self, b, entries):
        self.b = b
        self.entries = entries

    def read(self, entry):
        b = self.b
        if isinstance(entry, str):
            entry = self.find(entry)
            if not entry:
                return None
        if entry['encrypted']:
            raise ModelError('locked with a password')
        lp = entry['offset']
        if _u32(b, lp) != 0x04034b50:
            raise ModelError('damaged')
        start = lp + 30 + _u16(b, lp + 26) + _u16(b, lp + 28)
        data = b[start:min(len(b), start + entry['csize'])]
        if entry['method'] == 0:
            return data
        if entry['method'] == 8:
            return inflate_raw(data, entry['size'])
        raise ModelError('packed in a way this page cannot unpack (method ' + str(entry['method']) + ')')

    def find(self, name):
        for e in self.entries:
            if e['name'] == name:
                return e
        low = name.lower()
        for e in self.entries:
            if e['name'].lower() == low:
                return e
        return None


def unzip(data):
    """Reads a zip. Returns a Zip with entries, read(name) and find(name)."""
    b = to_bytes(data)
    e = -1
    entries = []
    i = len(b) - 22
    stop = max(0, len(b) - 65557)
    while i >= stop:
        if _u32(b, i) == 0x06054b50:
            e = i
            break
        i -= 1
    if e >= 0:
        count = _u16(b, e + 10)
        p = _u32(b, e + 16)
        i = 0
        while i < count and p + 46 <= len(b):
            if _u32(b, p) != 0x02014b50:
                break
            flags = _u16(b, p + 8)
            nlen = _u16(b, p + 28)
            xlen = _u16(b, p + 30)
            clen = _u16(b, p + 32)
            name_bytes = b[p + 46:p + 46 + nlen]
            if flags & 0x800:
                name = utf8_decode(name_bytes)
            else:
                name = utf8_decode_strict(name_bytes) or decode_single_byte(name_bytes, 'windows-1252')
            entries.append({'name': name, 'method': _u16(b, p + 10), 'csize': _u32(b, p + 20), 'size': _u32(b, p + 24),
                            'offset': _u32(b, p + 42), 'encrypted': bool(flags & 1)})
            p += 46 + nlen + xlen + clen
            i += 1
    if not entries:
        # No directory at the end (a cut-short download): walk the local headers instead.
        p = 0
        while p + 30 <= len(b) and _u32(b, p) == 0x04034b50:
            fl = _u16(b, p + 6)
            nl = _u16(b, p + 26)
            xl = _u16(b, p + 28)
            cs = _u32(b, p + 18)
            if fl & 8:
                break
            entries.append({'name': utf8_decode(b[p + 30:p + 30 + nl]), 'method': _u16(b, p + 8), 'csize': cs, 'size': _u32(b, p + 22),
                            'offset': p, 'encrypted': bool(fl & 1)})
            p += 30 + nl + xl + cs
        if not entries:
            raise ModelError('not a zip')
    return Zip(b, entries)


def _le(n, size):
    out = []
    for _ in range(size):
        out.append(n & 255)
        n //= 256
    return bytes(out)


def zip_store(files, when=None):
    """Writes a zip with stored (unpacked) entries: every program opens these.
    files: [{name, data}]; when: a datetime (UTC), 1 January 2026 12:00 if left out."""
    d = when or datetime.datetime(2026, 1, 1, 12, 0, 0)
    dos_time = (d.hour << 11) | (d.minute << 5) | (d.second >> 1)
    dos_date = ((d.year - 1980) << 9) | (d.month << 5) | d.day
    chunks = []
    central = []
    offset = 0
    for f in files:
        name = utf8_encode(f['name'])
        data = to_bytes(f['data'])
        crc = crc32(data)
        head = (_le(0x04034b50, 4) + _le(20, 2) + _le(0x800, 2) + _le(0, 2) + _le(dos_time, 2) + _le(dos_date, 2) + _le(crc, 4)
                + _le(len(data), 4) + _le(len(data), 4) + _le(len(name), 2) + _le(0, 2))
        chunks.extend([head, name, data])
        central.append(_le(0x02014b50, 4) + _le(20, 2) + _le(20, 2) + _le(0x800, 2) + _le(0, 2) + _le(dos_time, 2) + _le(dos_date, 2)
                       + _le(crc, 4) + _le(len(data), 4) + _le(len(data), 4) + _le(len(name), 2) + _le(0, 2) + _le(0, 2) + _le(0, 2)
                       + _le(0, 2) + _le(0, 4) + _le(offset, 4))
        central.append(name)
        offset += len(head) + len(name) + len(data)
    cd_size = sum(len(c) for c in central)
    end = (_le(0x06054b50, 4) + _le(0, 2) + _le(0, 2) + _le(len(files), 2) + _le(len(files), 2) + _le(cd_size, 4)
           + _le(offset, 4) + _le(0, 2))
    return b''.join(chunks + central + [end])


# ------------------------------------------------------------------- CSV

class Rows(list):
    """Rows from parse_csv; unclosed_quote is True when a quote never closed."""
    unclosed_quote = False


def sniff_delimiter(text):
    best = ','
    best_score = 0
    sample = jslice(text, 0, 20000)
    for d in [',', ';', '\t', '|']:
        rows = [r for r in parse_csv(sample, d)[:15] if trim(''.join(r)) != '']
        if not rows:
            continue
        counts = {}
        for r in rows:
            counts[len(r)] = counts.get(len(r), 0) + 1
        mode = 0
        mode_n = 0
        for k in sorted(counts):
            if counts[k] > mode_n or (counts[k] == mode_n and k > mode):
                mode = k
                mode_n = counts[k]
        if mode < 2:
            continue
        score = (mode_n / len(rows)) * min(mode, 40)
        if score > best_score:
            best_score = score
            best = d
    return best


def parse_csv(text, delim=None):
    if not delim:
        delim = sniff_delimiter(text)
    rows = Rows()
    row = []
    field = ''
    i = 0
    n = len(text)
    in_q = False
    specials = '"' + delim + '\r\n'
    while i < n:
        if in_q:
            j = text.find('"', i)
            if j < 0:
                field += text[i:]
                i = n
                break
            field += text[i:j]
            if j + 1 < n and text[j + 1] == '"':
                field += '"'
                i = j + 2
                continue
            in_q = False
            i = j + 1
            continue
        j = i
        while j < n and text[j] not in specials:
            j += 1
        if j > i:
            field += text[i:j]
            i = j
            if i >= n:
                break
        c = text[i]
        if c == '"' and trim(field) == '':
            in_q = True
            field = ''
            i += 1
            continue
        if c == delim:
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
        field += c
        i += 1
    if field != '' or row:
        row.append(field)
        rows.append(row)
    rows.unclosed_quote = in_q
    return rows


def csv_field(v, delim=None):
    v = '' if v is None else str(v)
    if (delim or ',') in v or test(r'["\r\n]', v) or v != trim(v):
        return '"' + v.replace('"', '""') + '"'
    return v


def csv_text(rows, delim=None):
    d = delim or ','
    return '\r\n'.join(d.join(csv_field(v, delim) for v in r) for r in rows) + '\r\n'


# ------------------------------------------------------------------- XML

def _entity(m):
    e = m.group(1)
    if e == 'amp':
        return '&'
    if e == 'lt':
        return '<'
    if e == 'gt':
        return '>'
    if e == 'quot':
        return '"'
    if e == 'apos':
        return "'"
    cp = int(e[2:], 16) if e[1] == 'x' else int(e[1:], 10)
    if cp > 0xffff:
        hi = (0xd800 + ((cp - 0x10000) >> 10)) & 0xffff
        lo = (0xdc00 + ((cp - 0x10000) & 1023)) & 0xffff
        if 0xd800 <= hi <= 0xdbff:
            return chr(0x10000 + ((hi - 0xd800) << 10) + (lo - 0xdc00))
        return chr(hi) + chr(lo)
    return from_char_code(cp)


def xml_decode(s):
    return sub(r'&(#x[0-9a-fA-F]+|#\d+|amp|lt|gt|quot|apos);', _entity, str(s), 'g')


def xml_escape(s):
    return str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def attr(tag, name):
    m = exec_('(?:^|\\s)' + name.replace(':', '\\:') + '\\s*=\\s*("([^"]*)"|\'([^\']*)\')', tag)
    if not m:
        return None
    return xml_decode(m.group(2) if m.group(2) is not None else m.group(3))


def text_runs(xml):
    """All <t> runs, leaving out phonetic guides (<rPh>)."""
    s = sub(r'<rPh\b[\s\S]*?<\/rPh>', '', xml, 'g')
    out = []
    for m in js_re(r'<t\b[^>]*>([\s\S]*?)<\/t>|<t\b[^>]*\/>').finditer(s):
        out.append(xml_decode(m.group(1)) if m.group(1) else '')
    return ''.join(out)


# ------------------------------------------------------------------ XLSX

def col_index(ref):
    m = exec_(r'^([A-Z]+)', ref or '')
    if not m:
        return -1
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


DATE_FORMAT_IDS = {14, 15, 16, 17, 18, 19, 20, 21, 22, 27, 30, 36, 45, 46, 47, 50, 57}


def _civil_from_days(z):
    z += 719468
    era = (z if z >= 0 else z - 146096) // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    y = yoe + era * 400
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return (y + 1 if m <= 2 else y), m, d


def pad2(n):
    return ('0' if n < 10 else '') + str(n)


def serial_to_iso(serial, date1904):
    base_days = -24107 if date1904 else -25569   # 1 January 1904 / 30 December 1899, in days from 1970
    secs = js_round(serial * 86400)
    days = base_days + secs // 86400
    y, m, d = _civil_from_days(days)
    return str(y) + '-' + pad2(m) + '-' + pad2(d)


def read_xlsx(data):
    """Reads every sheet of an .xlsx into rows of strings."""
    z = unzip(data)

    def text(name):
        d = z.read(name)
        return utf8_decode(d) if d is not None else None

    wb = text('xl/workbook.xml')
    if not wb:
        raise ModelError('no workbook inside')
    rels = text('xl/_rels/workbook.xml.rels') or ''
    rel_map = {}
    for m in js_re(r'<Relationship\b[^>]*>').finditer(rels):
        rel_map[_key(attr(m.group(0), 'Id'))] = attr(m.group(0), 'Target')
    date1904 = test(r'date1904\s*=\s*"(1|true)"', wb)
    shared = []
    sst = text('xl/sharedStrings.xml')
    if sst:
        for m in js_re(r'<si\b[^>]*\/>|<si\b[^>]*>([\s\S]*?)<\/si>').finditer(sst):
            shared.append(text_runs(m.group(1)) if m.group(1) else '')
    styles = text('xl/styles.xml') or ''
    custom = {}
    xf_date = []
    for m in js_re(r'<numFmt\b[^>]*>').finditer(styles):
        custom[_key(attr(m.group(0), 'numFmtId'))] = attr(m.group(0), 'formatCode') or ''
    cell_xfs = exec_(r'<cellXfs\b[^>]*>([\s\S]*?)<\/cellXfs>', styles)
    if cell_xfs:
        for m in js_re(r'<xf\b[^>]*>').finditer(cell_xfs.group(1)):
            fid = attr(m.group(0), 'numFmtId') or '0'
            code = custom.get(fid)
            num = to_number(fid)
            is_date = (is_finite(num) and num in DATE_FORMAT_IDS) or (
                code is not None and test(r'[dmy]', sub(r'\[[^\]]*\]|"[^"]*"|\\.', '', code, 'g'), 'i')
                and not test(r'^[#0.,%\s]*$', code))
            xf_date.append(is_date)
    sheets = []
    for m in js_re(r'<sheet\b[^>]*>').finditer(wb):
        target = rel_map.get(_key(attr(m.group(0), 'r:id'))) or ''
        path = target[1:] if target[:1] == '/' else 'xl/' + sub(r'^\.\/', '', target)
        sheets.append({'name': attr(m.group(0), 'name') or 'Sheet', 'path': path, 'state': attr(m.group(0), 'state') or 'visible'})
    for sh in sheets:
        xml = text(sh['path']) or ''
        rows = []
        data_m = exec_(r'<sheetData\b[^>]*>([\s\S]*?)<\/sheetData>', xml)
        xml = data_m.group(1) if data_m else ''
        for rm in js_re(r'<row\b([^>]*?)\/>|<row\b([^>]*)>([\s\S]*?)<\/row>').finditer(xml):
            rattrs = rm.group(1) if rm.group(1) is not None else rm.group(2)
            rnum = parse_int(attr(rattrs, 'r') or '0') if rattrs else 0
            row = []
            nxt = 0
            body = rm.group(3) or ''
            for cm in js_re(r'<c\b([^>]*?)(?:\/>|>([\s\S]*?)<\/c>)').finditer(body):
                a = cm.group(1)
                inner = cm.group(2) or ''
                ci = col_index(attr(a, 'r'))
                t = attr(a, 't') or 'n'
                s = parse_int(attr(a, 's') or '0')
                if ci < 0:
                    ci = nxt
                nxt = ci + 1
                v = exec_(r'<v\b[^>]*>([\s\S]*?)<\/v>', inner)
                val = ''
                if t == 's':
                    if v:
                        k = parse_int(v.group(1))
                        val = (shared[k] if k is not None and 0 <= k < len(shared) else '') or ''
                elif t == 'inlineStr':
                    val = text_runs(inner)
                elif t == 'str':
                    val = xml_decode(v.group(1)) if v else ''
                elif t == 'b':
                    val = ('TRUE' if v.group(1) == '1' else 'FALSE') if v else ''
                elif t == 'e':
                    val = ''
                elif v:
                    num = parse_float(v.group(1))
                    is_date = s is not None and 0 <= s < len(xf_date) and xf_date[s]
                    if is_date and is_finite(num) and 0 < num < 2958466:
                        val = serial_to_iso(num, date1904)
                    elif is_finite(num) and float(int(num)) == num and abs(num) < 1e15:
                        val = num_str(num)
                    else:
                        val = xml_decode(v.group(1))
                while len(row) < ci:
                    row.append('')
                if ci == len(row):
                    row.append(val)
                else:
                    row[ci] = val
            if rnum is not None and rnum > 0:
                while len(rows) < rnum - 1:
                    rows.append([])
            rows.append(row)
        sh['rows'] = rows
    return sheets


def ods_text(xml):
    """The text of a LibreOffice cell: paragraphs, spaces, tabs and line breaks."""
    t = sub(r'<text:s\b[^>]*?text:c="(\d+)"[^>]*\/>', lambda m: ' ' * min(parse_int(m.group(1)) or 0, 200), xml, 'g')
    t = sub(r'<text:s\b[^>]*\/>', ' ', t, 'g')
    t = sub(r'<text:tab\b[^>]*\/>', '\t', t, 'g')
    t = sub(r'<text:line-break\b[^>]*\/>', '\n', t, 'g')
    t = sub(r'<\/text:p>\s*<text:p\b[^>]*>', '\n', t, 'g')
    t = sub(r'<[^>]+>', '', t, 'g')
    return xml_decode(t)


def read_ods(data):
    """Reads every sheet of a LibreOffice or OpenOffice spreadsheet (.ods)."""
    z = unzip(data)
    content = z.read('content.xml')
    if content is None:
        raise ModelError('no content inside')
    xml = utf8_decode(content)
    sheets = []
    for tm in js_re(r'<table:table\b([^>]*)>([\s\S]*?)<\/table:table>').finditer(xml):
        rows = []
        for rm in js_re(r'<table:table-row\b([^>]*?)\/>|<table:table-row\b([^>]*)>([\s\S]*?)<\/table:table-row>').finditer(tm.group(2)):
            ra = rm.group(1) if rm.group(1) is not None else rm.group(2)
            rrep = parse_int(attr(ra, 'table:number-rows-repeated') or '1') or 1
            row = []
            cell_re = js_re(r'<table:(?:covered-)?table-cell\b([^>]*?)\/>|<table:(?:covered-)?table-cell\b([^>]*)>([\s\S]*?)<\/table:(?:covered-)?table-cell>')
            for cm in cell_re.finditer(rm.group(3) or ''):
                ca = cm.group(1) if cm.group(1) is not None else cm.group(2)
                crep = parse_int(attr(ca, 'table:number-columns-repeated') or '1') or 1
                kind = attr(ca, 'office:value-type') or ''
                if kind == 'date':
                    v = (attr(ca, 'office:date-value') or '')[:10]
                elif kind in ('float', 'percentage', 'currency'):
                    raw = attr(ca, 'office:value') or ''
                    num = parse_float(raw)
                    v = num_str(num) if is_finite(num) and float(int(num)) == num and abs(num) < 1e15 else raw
                else:
                    v = ods_text(cm.group(3) or '')
                row.extend([v] * min(crep, 200))
            while row and row[-1] == '':
                row.pop()
            for _ in range(min(rrep, 10000) if row else 1):
                rows.append(list(row))
        while rows and not ''.join(rows[-1]):
            rows.pop()
        sheets.append({'name': attr(tm.group(1), 'table:name') or 'Sheet', 'rows': rows, 'state': 'visible'})
    return sheets


def _key(v):
    """An attribute value as a JavaScript object key (null becomes 'null')."""
    return 'null' if v is None else v


def write_xlsx(sheet_name, rows):
    """Writes a one-sheet .xlsx in which every cell is text, so nothing a phone
    number holds (a leading 0, a plus sign) is changed by Excel."""
    def col(i):
        s = ''
        i += 1
        while i:
            r = (i - 1) % 26
            s = chr(65 + r) + s
            i = (i - 1) // 26
        return s

    body_parts = []
    for ri, r in enumerate(rows):
        cells = []
        for ci, v in enumerate(r):
            if v == '' or v is None:
                continue
            cells.append('<c r="' + col(ci) + str(ri + 1) + '" t="inlineStr"' + (' s="1"' if ri == 0 else '')
                         + '><is><t xml:space="preserve">'
                         + xml_escape(sub('[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f]', '', str(v), 'g')) + '</t></is></c>')
        body_parts.append('<row r="' + str(ri + 1) + '">' + ''.join(cells) + '</row>')
    body = ''.join(body_parts)
    widths = []
    for ci in range(len(rows[0]) if rows else 0):
        w = 8
        for r in rows[:200]:
            cell = r[ci] if ci < len(r) else None
            w = max(w, min(50, jlen(str(cell or '')) + 2))
        widths.append('<col min="' + str(ci + 1) + '" max="' + str(ci + 1) + '" width="' + str(w) + '" customWidth="1"/>')
    widths = ''.join(widths)
    X = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    files = [
        {'name': '[Content_Types].xml', 'data': X + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>'},
        {'name': '_rels/.rels', 'data': X + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'},
        {'name': 'xl/workbook.xml', 'data': X + '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="' + xml_escape(jslice(sheet_name, 0, 31)) + '" sheetId="1" r:id="rId1"/></sheets></workbook>'},
        {'name': 'xl/_rels/workbook.xml.rels', 'data': X + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'},
        {'name': 'xl/styles.xml', 'data': X + '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="2"><xf numFmtId="49" fontId="0" fillId="0" borderId="0" applyNumberFormat="1"/><xf numFmtId="49" fontId="1" fillId="0" borderId="0" applyFont="1" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'},
        {'name': 'xl/worksheets/sheet1.xml', 'data': X + '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>' + widths + '</cols><sheetData>' + body + '</sheetData></worksheet>'},
    ]
    return zip_store([{'name': f['name'], 'data': utf8_encode(f['data'])} for f in files])


# ------------------------------------------------------ quoted-printable

def qp_decode_bytes(s):
    out = bytearray()
    s = sub(r'=\r?\n', '', s, 'g')
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == '=' and test(r'^[0-9A-Fa-f]{2}$', s[i + 1:i + 3]):
            out.append(int(s[i + 1:i + 3], 16))
            i += 3
            continue
        if c == '=' and i == n - 1:
            i += 1
            continue
        h = ord(c)
        if h < 128:
            out.append(h)
        elif h > 0xffff:
            # JavaScript walks UTF-16 units, so each half of the pair is
            # written on its own.
            h -= 0x10000
            out += chr(0xd800 + (h >> 10)).encode('utf-8', 'surrogatepass')
            out += chr(0xdc00 + (h & 1023)).encode('utf-8', 'surrogatepass')
        else:
            out += utf8_encode(c)
        i += 1
    return bytes(out)


def qp_encode(text):
    b = utf8_encode(text)
    out = []
    line = ''
    n = len(b)
    for i, c in enumerate(b):
        if (33 <= c <= 126 and c != 61) or (c == 32 and i < n - 1):
            piece = chr(c)
        else:
            piece = '=' + ('0' if c < 16 else '') + format(c, 'X')
        if len(line) + len(piece) > 73:
            out.append(line + '=\r\n')
            line = ''
        line += piece
    return ''.join(out) + line
