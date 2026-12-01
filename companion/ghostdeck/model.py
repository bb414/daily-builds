"""Ghost deck: the model, ported function by function from src/model.js.

Given the same input, every function here returns what its JavaScript
namesake returns: the same slides, roles, verdicts, sections, issues (ids,
severities, messages and fixes), timing figures and output text. Data are
plain dicts and lists keyed exactly like the JavaScript objects (camelCase
inside the data), so the two can be compared as JSON; tests/test_parity.py
does that for every sample.

Porting notes, so the parity holds:
- Regular expressions are written as in the JavaScript and compiled by _rx,
  which gives \\s, $ and . their JavaScript meanings (re.ASCII covers \\w, \\b
  and \\d).
- Lengths and cuts the JavaScript measures in UTF-16 code units use js_len
  and _js_head; string sorts compare UTF-16 code units through _u16key.
- Rounding goes through round_half_up (Math.floor(x + 0.5)), never round(),
  and floats are summed left to right, never with sum().
- Zip parts are listed with zipfile and inflated with zlib, with the
  JavaScript reader's error codes and messages.
"""

import base64
import bisect
import io
import json
import math
import re
import zipfile
import zlib

APP_ID = 'ghost-deck'
FILE_VERSION = 1

DEFAULTS = {
    'mode': 'live',          # 'live' (presented) or 'read' (sent round to read)
    'minutes': 10,           # time slot for a presented deck
    'wpm': 140,              # speaking rate for notes
    'speakers': [],          # names, in speaking order
    'appendixFrom': 'auto',  # 'auto', 'none' or a slide number
    'includeHidden': False,
    'brief': '',             # the case brief or the client's questions, pasted
}


class DeckError(Exception):
    """An error the interface can explain in plain words."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ----------------------------------------------------------------------
# JavaScript semantics the port relies on
# ----------------------------------------------------------------------
_JS_WS_CLASS = r'\t\n\x0b\x0c\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
_JS_WS = '\t\n\x0b\x0c\r \u00a0\u1680' + ''.join(chr(c) for c in range(0x2000, 0x200b)) + '\u2028\u2029\u202f\u205f\u3000\ufeff'
_JS_DOT = r'[^\n\r\u2028\u2029]'


def _rx(src, flags=''):
    """Compile a JavaScript regular expression source with JavaScript meanings."""
    out, i, in_class = [], 0, False
    while i < len(src):
        c = src[i]
        if c == '\\':
            nxt = src[i + 1]
            if nxt == 's':
                out.append(_JS_WS_CLASS if in_class else '[' + _JS_WS_CLASS + ']')
            elif nxt == 'S' and not in_class:
                out.append('[^' + _JS_WS_CLASS + ']')
            else:
                out.append(src[i:i + 2])
            i += 2
            continue
        if in_class:
            in_class = c != ']'
            out.append(c)
        elif c == '[':
            in_class = True
            out.append(c)
        elif c == '$':
            out.append(r'\Z')
        elif c == '.':
            out.append(_JS_DOT)
        else:
            out.append(c)
        i += 1
    return re.compile(''.join(out), re.ASCII | (re.IGNORECASE if 'i' in flags else 0))


def _truthy(v):
    """JavaScript truthiness."""
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def js_trim(s):
    """String.prototype.trim."""
    return s.strip(_JS_WS)


def js_len(s):
    """String length in UTF-16 code units."""
    return len(s) + sum(1 for c in s if ord(c) > 0xFFFF)


def _js_head(s, n):
    """s.slice(0, n), counting UTF-16 code units."""
    if js_len(s) == len(s):
        return s[:max(n, 0)]
    return s.encode('utf-16-le', 'surrogatepass')[:2 * max(n, 0)].decode('utf-16-le', 'surrogatepass')


def _u16key(s):
    """Sort key that orders strings by UTF-16 code units, as Array.prototype.sort does."""
    return s.encode('utf-16-be', 'surrogatepass')


def js_num_str(x):
    """String(number), as JavaScript writes it."""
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
    if x < 0:
        return '-' + js_num_str(-x)
    mant, _, exp = repr(x).partition('e')
    whole, _, frac = mant.partition('.')
    digits = whole + frac
    point = len(whole) + (int(exp) if exp else 0)
    stripped = digits.lstrip('0')
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip('0') or '0'
    k = len(digits)
    if k <= point <= 21:
        return digits + '0' * (point - k)
    if 0 < point <= 21:
        return digits[:point] + '.' + digits[point:]
    if -6 < point <= 0:
        return '0.' + '0' * (-point) + digits
    e = point - 1
    return digits[0] + ('.' + digits[1:] if k > 1 else '') + 'e' + ('+' if e >= 0 else '-') + str(abs(e))


def js_str(v):
    """String(v) for the values the model handles."""
    if v is None:
        return 'null'
    if isinstance(v, str):
        return v
    if isinstance(v, (bool, int, float)):
        return js_num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if e is None else js_str(e) for e in v)
    return '[object Object]'


_JS_RADIX_LITERAL = re.compile(r'0([xXoObB])([0-9a-fA-F]+)\Z', re.ASCII)
_JS_NUM_LITERAL = re.compile(r'[+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)\Z', re.ASCII)


def js_number(v):
    """Number(v)."""
    if v is None:
        return 0
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, (int, float)):
        return v
    if not isinstance(v, str):
        return js_number(js_str(v)) if isinstance(v, (list, tuple)) else math.nan
    t = js_trim(v)
    if t == '':
        return 0
    m = _JS_RADIX_LITERAL.match(t)
    if m:
        try:
            return int(m.group(2), {'x': 16, 'o': 8, 'b': 2}[m.group(1).lower()])
        except ValueError:
            return math.nan
    if t in ('Infinity', '+Infinity'):
        return math.inf
    if t == '-Infinity':
        return -math.inf
    return float(t) if _JS_NUM_LITERAL.match(t) else math.nan


_PARSE_INT_RE = re.compile(r'[+-]?\d+', re.ASCII)


def js_parse_int(v):
    """parseInt(v, 10); NaN comes back as math.nan."""
    m = _PARSE_INT_RE.match(js_str(v).lstrip(_JS_WS))
    return int(m.group(0)) if m else math.nan


def _int_or(v, default):
    """parseInt(v, 10) || default."""
    n = js_parse_int(v)
    return default if n != n or n == 0 else n


def _tidy(v):
    """Keep whole numbers as ints, so they print as JavaScript prints them."""
    return int(v) if isinstance(v, float) and v.is_integer() else v


# ----------------------------------------------------------------------
# Bytes and text
# ----------------------------------------------------------------------
def _to_bytes(x):
    if isinstance(x, (bytes, bytearray, memoryview)):
        return bytes(x)
    raise DeckError('bytes', 'Expected the bytes of a file.')


def _strip_bom(s):
    """TextDecoder drops one leading byte order mark for the Unicode encodings."""
    return s[1:] if s[:1] == '\ufeff' else s


# Windows-1252 as browsers read it: the five unassigned bytes stay as C1 controls
_CP1252 = {i: bytes([i]).decode('cp1252') for i in range(0x80, 0xA0) if i not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)}


def decode_text(data):
    """UTF-16 with a byte order mark, else strict UTF-8, else Windows-1252."""
    b = _to_bytes(data)
    if b[:2] == b'\xff\xfe':
        return _strip_bom(b[2:].decode('utf-16-le', 'replace'))
    if b[:2] == b'\xfe\xff':
        return _strip_bom(b[2:].decode('utf-16-be', 'replace'))
    if b[:3] == b'\xef\xbb\xbf':
        b = b[3:]
    try:
        return _strip_bom(b.decode('utf-8'))
    except UnicodeDecodeError:
        # Excel's "CSV (Comma delimited)" on Windows writes Windows-1252.
        return b.decode('latin-1').translate(_CP1252)


def _encode_utf8(s):
    """TextEncoder: UTF-8, with any lone surrogate written as U+FFFD."""
    return s.encode('utf-16', 'surrogatepass').decode('utf-16', 'replace').encode('utf-8')


def bytes_to_base64(data):
    return base64.b64encode(_to_bytes(data)).decode('ascii')


_B64_CHARS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
_B64_MAP = {c: i for i, c in enumerate(_B64_CHARS)}


def base64_to_bytes(s):
    """Lenient base64 decoding, as the JavaScript does it."""
    clean = re.sub(r'[^A-Za-z0-9+/]', '', js_str(s))
    out = bytearray()
    size = len(clean) * 3 // 4
    for i in range(0, len(clean), 4):
        a = _B64_MAP.get(clean[i], 0)
        b = _B64_MAP.get(clean[i + 1], 0) if i + 1 < len(clean) else 0
        c = _B64_MAP.get(clean[i + 2], 0) if i + 2 < len(clean) else 0
        d = _B64_MAP.get(clean[i + 3], 0) if i + 3 < len(clean) else 0
        n = (a << 18) | (b << 12) | (c << 6) | d
        if len(out) < size:
            out.append((n >> 16) & 255)
        if i + 2 < len(clean) and len(out) < size:
            out.append((n >> 8) & 255)
        if i + 3 < len(clean) and len(out) < size:
            out.append(n & 255)
    return bytes(out)


def sniff(data):
    """What kind of file is this, from its first bytes?"""
    b = _to_bytes(data)
    if not b:
        return 'empty'
    if len(b) >= 4 and b[0] == 0x50 and b[1] == 0x4B and b[2] in (3, 5) and b[3] in (4, 6):
        return 'zip'
    if len(b) >= 8 and b[:4] == b'\xd0\xcf\x11\xe0':
        return 'ole'
    if len(b) >= 5 and b[:4] == b'%PDF':
        return 'pdf'
    if len(b) >= 5 and b[:5] == b'{\\rtf':
        return 'rtf'
    utf16 = b[0] in (0xFF, 0xFE)
    for i in range(min(len(b), 2048)):
        if b[i] == 0 and not (i % 2 == 1 and utf16):
            return 'binary'
    return 'text'


# ----------------------------------------------------------------------
# Zip: list the parts with zipfile, inflate them with zlib
# ----------------------------------------------------------------------
def _u16(b, p):
    return b[p] | (b[p + 1] << 8)


def _u32(b, p):
    return b[p] | (b[p + 1] << 8) | (b[p + 2] << 16) | (b[p + 3] << 24)


def read_zip(data):
    """The zip's entries, in central directory order, with the bytes kept for reading."""
    b = _to_bytes(data)
    eocd = b.rfind(b'PK\x05\x06', max(0, len(b) - 22 - 65535), len(b) - 18) if len(b) >= 22 else -1
    if eocd < 0:
        raise DeckError('zip', 'The file looks cut short: its table of contents is missing. Try downloading or exporting it again.')
    if _u16(b, eocd + 10) == 0xFFFF or _u32(b, eocd + 16) == 0xFFFFFFFF:
        raise DeckError('zip64', 'This file is too large to open here (over 4 GB).')
    try:
        infos = zipfile.ZipFile(io.BytesIO(b)).infolist()
    except (zipfile.BadZipFile, EOFError, OSError, ValueError):
        raise DeckError('zip', 'The file is damaged: part of its table of contents is unreadable.') from None
    entries, by_name = [], {}
    for info in infos:
        name = info.filename if info.flag_bits & 0x800 else info.filename.encode('cp437').decode('latin-1')
        entry = {'name': name, 'flags': info.flag_bits, 'method': info.compress_type, 'crc': info.CRC,
                 'csize': info.compress_size, 'usize': info.file_size, 'offset': info.header_offset}
        entries.append(entry)
        by_name[name] = entry
    return {'bytes': b, 'entries': entries, 'byName': by_name}


def _zip_raw(z, entry):
    b, p = z['bytes'], entry['offset']
    if p + 30 > len(b) or _u32(b, p) != 0x04034B50:
        raise DeckError('zip', 'The file is damaged: ' + entry['name'] + ' cannot be found inside it.')
    start = p + 30 + _u16(b, p + 26) + _u16(b, p + 28)
    if start + entry['csize'] > len(b):
        raise DeckError('zip', 'The file looks cut short: ' + entry['name'] + ' is incomplete.')
    return b[start:start + entry['csize']]


def _inflate(raw):
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(raw) + d.flush()
    except zlib.error:
        raise DeckError('inflate', 'The compressed data is damaged.') from None
    if not d.eof:
        raise DeckError('inflate', 'The compressed data ends too early.')
    return out


def _entry_data(z, entry):
    if entry['flags'] & 1:
        raise DeckError('encrypted', 'This deck is password protected. Open it, remove the password (File, Info, Protect presentation) and save it again.')
    raw = _zip_raw(z, entry)
    if entry['method'] == 0:
        return raw
    if entry['method'] == 8:
        return _inflate(raw)
    raise DeckError('zip-method', entry['name'] + ' uses a compression method this tool cannot read.')


def zip_data(z, name):
    """The uncompressed bytes of one part, or None when the zip has no such part."""
    entry = z['byName'].get(name)
    return None if entry is None else _entry_data(z, entry)


# ----------------------------------------------------------------------
# A small XML reader that keeps each element's position in the source,
# so a title can be rewritten in place without touching anything else
# ----------------------------------------------------------------------
class XmlElement:
    """An element; its children are elements and strings (text)."""

    __slots__ = ('name', 'local', 'attrs', 'children', 'parent', 'start', 'open_end', 'close_start', 'end')

    def __init__(self, name, local, attrs, parent, start, open_end, close_start, end):
        self.name, self.local, self.attrs, self.children, self.parent = name, local, attrs, [], parent
        self.start, self.open_end, self.close_start, self.end = start, open_end, close_start, end


_ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'"}
_ENTITY_RE = _rx(r'&(#x[0-9a-fA-F]+|#[0-9]+|[A-Za-z]+);')
_ATTR_RE = _rx(r'''([^\s=]+)\s*=\s*(?:"([^"]*)"|'([^']*)')''')
_WS_RE = _rx(r'\s')


def _entity(m):
    e = m.group(1)
    if e[0] == '#':
        cp = int(e[2:], 16) if e[1] in 'xX' else int(e[1:], 10)
        return chr(cp) if 0 < cp <= 0x10FFFF else m.group(0)
    return _ENTITIES.get(e, m.group(0))


def decode_entities(s):
    return s if '&' not in s else _ENTITY_RE.sub(_entity, s)


def escape_xml(s):
    return js_str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def parse_xml(src):
    """Parse XML into XmlElements; offsets are indices into src."""
    n = len(src)
    root = XmlElement('#document', '#document', {}, None, 0, 0, n, n)
    cur, i = root, 0
    while i < n:
        lt = src.find('<', i)
        if lt < 0:
            cur.children.append(decode_entities(src[i:]))
            break
        if lt > i:
            cur.children.append(decode_entities(src[i:lt]))
        c1 = src[lt + 1] if lt + 1 < n else ''
        if c1 == '!':
            if src.startswith('<!--', lt):
                e = src.find('-->', lt + 4)
                i = n if e < 0 else e + 3
                continue
            if src.startswith('<![CDATA[', lt):
                e = src.find(']]>', lt + 9)
                cur.children.append(src[lt + 9:n if e < 0 else e])
                i = n if e < 0 else e + 3
                continue
            e = src.find('>', lt)
            i = n if e < 0 else e + 1
            continue
        if c1 == '?':
            e = src.find('?>', lt)
            i = n if e < 0 else e + 2
            continue
        if c1 == '/':
            gt = src.find('>', lt)
            cname = js_trim(src[lt + 2:n if gt < 0 else gt])
            node = cur
            while node is not root and node.name != cname:
                node = node.parent
            if node is not root:
                x = cur
                while x is not node:
                    x.close_start = x.end = lt
                    x = x.parent
                node.close_start = lt
                node.end = n if gt < 0 else gt + 1
                cur = node.parent
            i = n if gt < 0 else gt + 1
            continue
        j, q = lt + 1, ''
        while j < n:
            c = src[j]
            if q:
                if c == q:
                    q = ''
            elif c in '"\'':
                q = c
            elif c == '>':
                break
            j += 1
        self_close = src[j - 1] == '/'
        body = src[lt + 1:j - 1 if self_close else j]
        sp_m = _WS_RE.search(body)
        name = body if sp_m is None else body[:sp_m.start()]
        attrs = {}
        if sp_m is not None:
            for m in _ATTR_RE.finditer(body[sp_m.start():]):
                attrs[m.group(1)] = decode_entities(m.group(2) if m.group(2) is not None else m.group(3))
        colon = name.find(':')
        el = XmlElement(name, name if colon < 0 else name[colon + 1:], attrs, cur, lt, j + 1,
                        j + 1 if self_close else -1, j + 1 if self_close else -1)
        cur.children.append(el)
        if not self_close:
            cur = el
        i = j + 1
    while cur is not root:
        cur.close_start = cur.end = n
        cur = cur.parent
    return root


def kids(el, local=None):
    if el is None:
        return []
    return [c for c in el.children if isinstance(c, XmlElement) and (local is None or c.local == local)]


def kid(el, local):
    if el is None:
        return None
    for c in el.children:
        if isinstance(c, XmlElement) and c.local == local:
            return c
    return None


def find_all(el, local, out=None):
    out = [] if out is None else out
    if el is None:
        return out
    for c in el.children:
        if isinstance(c, XmlElement):
            if c.local == local:
                out.append(c)
            find_all(c, local, out)
    return out


def find_first(el, local):
    if el is None:
        return None
    for c in el.children:
        if isinstance(c, XmlElement):
            if c.local == local:
                return c
            d = find_first(c, local)
            if d is not None:
                return d
    return None


def text_of(el):
    if el is None:
        return ''
    return ''.join(text_of(c) if isinstance(c, XmlElement) else c for c in el.children)


def _first_element(doc):
    k = kids(doc)
    return k[0] if k else None


def attr(el, name):
    """An attribute by name, with or without its namespace prefix."""
    if el is None:
        return None
    if name in el.attrs:
        return el.attrs[name]
    for k in js_keys(el.attrs):
        c = k.find(':')
        if c >= 0 and k[c + 1:] == name:
            return el.attrs[k]
    return None


def rel_id_of(el):
    for k in js_keys(el.attrs):
        if k.endswith(':id'):
            return el.attrs[k]
    return None


def _array_index(k):
    s = k if isinstance(k, str) else js_str(k)
    return s.isascii() and s.isdigit() and (s == '0' or s[0] != '0') and int(s) < 4294967295


def js_keys(obj):
    """Object.keys order: integer-like keys ascending, then the rest as inserted."""
    keys = list(obj)
    index = sorted((k for k in keys if _array_index(k)), key=lambda k: int(js_str(k)))
    return index + [k for k in keys if not _array_index(k)] if index else keys


# ----------------------------------------------------------------------
# Text clean-up shared by every reader
# ----------------------------------------------------------------------
_NORM_TABLE = str.maketrans({
    '\u00a0': ' ', '\u2007': ' ', '\u202f': ' ', '\u2009': ' ', '\u200a': ' ', '\u2002': ' ', '\u2003': ' ',
    '\t': ' ', '\x0b': ' ', '\x0c': ' ',
    '\u200b': None, '\u200c': None, '\u200d': None, '\ufeff': None, '\u00ad': None,
    '\u2018': "'", '\u2019': "'", '\u201b': "'", '\u2032': "'",
    '\u201c': '"', '\u201d': '"', '\u201f': '"', '\u2033': '"',
    '\u2013': '-', '\u2012': '-', '\u2212': '-',
    '\u2014': ' - ', '\u2015': ' - ',
    '\u2026': '...',
    '\u2022': None, '\u25aa': None, '\u25cf': None, '\u2023': None, '\u2043': None,
})
_SPACES_RE = re.compile('[ \r\n]+')


def norm(s):
    """Plain spaces, straight quotes, hyphens; no bullets or doubled spaces."""
    t = '' if s is None else js_str(s)
    return js_trim(_SPACES_RE.sub(' ', t.translate(_NORM_TABLE)))


def _dir_of(path):
    i = path.rfind('/')
    return '' if i < 0 else path[:i + 1]


def _resolve_path(base, target):
    if target[:1] == '/':
        return target[1:]
    out = []
    for part in (_dir_of(base) + target).split('/'):
        if part == '..':
            if out:
                out.pop()
        elif part not in ('.', ''):
            out.append(part)
    return '/'.join(out)


def _xml_part(z, name):
    data = zip_data(z, name)
    if data is None:
        return None
    text = decode_text(data)
    return {'src': text, 'doc': parse_xml(text)}


def _rels_for(z, part):
    rel_path = _dir_of(part) + '_rels/' + part[len(_dir_of(part)):] + '.rels'
    x = _xml_part(z, rel_path)
    rels = {}
    if x is None:
        return rels
    for r in find_all(x['doc'], 'Relationship'):
        if r.attrs.get('TargetMode') == 'External':
            continue
        rtype = (r.attrs.get('Type') or '').split('/')[-1]
        rels[r.attrs.get('Id')] = {'type': rtype, 'target': _resolve_path(part, r.attrs.get('Target') or '')}
    return rels


def _rel_of_type(rels, rtype):
    for k in js_keys(rels):
        if rels[k]['type'] == rtype:
            return rels[k]
    return None


def _paragraph_text(p):
    """Runs, fields and line breaks, in document order."""
    s = ''
    for c in p.children:
        if not isinstance(c, XmlElement):
            continue
        if c.local == 'r':
            s += text_of(kid(c, 't'))
        elif c.local == 'br':
            s += ' '
        elif c.local == 'fld':
            t = (c.attrs.get('type') or '').lower()
            if not t.startswith('slidenum') and not t.startswith('datetime'):
                s += text_of(kid(c, 't'))
    return norm(s)


def _paragraph_size(p):
    r = kid(p, 'r')
    rpr = kid(r, 'rPr') if r is not None else None
    if rpr is not None and _truthy(rpr.attrs.get('sz')):
        return _int_or(rpr.attrs['sz'], 0)
    end = kid(p, 'endParaRPr')
    if end is not None and _truthy(end.attrs.get('sz')) and r is None:
        return _int_or(end.attrs['sz'], 0)
    return 0


def _paragraph_level(p):
    ppr = kid(p, 'pPr')
    lvl = js_parse_int(ppr.attrs['lvl']) if ppr is not None and _truthy(ppr.attrs.get('lvl')) else 0
    return 0 if lvl != lvl else max(0, min(8, lvl))


_SOURCE_RE = _rx(r'^(sources?|data sources?|data|source data|based on|adapted from|note|notes|footnotes?)\s*[:\-]', 'i')
_NOTE_START_RE = _rx(r'^(note|notes|footnotes?)', 'i')
_FOOT_RE = _rx(r'^(\*+|\u2020|\u2021|\(\d+\)|\[\d+\])\s*\S')


def _para_kind(text, kind):
    if _SOURCE_RE.search(text):
        return 'note' if _NOTE_START_RE.search(text) else 'source'
    if _FOOT_RE.search(text):
        return 'note'
    return kind


def _error_text(e):
    return e.message if isinstance(e, DeckError) else str(e)


# ----------------------------------------------------------------------
# .pptx reader (PowerPoint, Google Slides, Keynote and Canva exports)
# ----------------------------------------------------------------------
def read_pptx(data, file_name=''):
    """Read a .pptx into a deck: slides with titles, body text, tables, charts and notes."""
    kind = sniff(data)
    if kind == 'empty':
        raise DeckError('empty', 'The file is empty.')
    if kind == 'ole':
        raise DeckError('ole', 'This looks like an older .ppt file or a password-protected deck. Open it in PowerPoint and use Save As to save a .pptx with no password.')
    if kind == 'pdf':
        raise DeckError('pdf', 'This is a PDF. PDFs keep the look of a deck but not which text is a title, so export the deck as .pptx (PowerPoint, Google Slides and Keynote can all do this), or paste the titles as an outline.')
    if kind != 'zip':
        raise DeckError('not-pptx', 'This file is not a .pptx deck. Load a .pptx, a ghost-deck CSV, or paste an outline.')
    z = read_zip(data)
    names = z['byName']
    if 'ppt/presentation.xml' not in names:
        if 'content.xml' in names and 'mimetype' in names:
            mime = js_trim(decode_text(zip_data(z, 'mimetype')))
            if mime == 'application/vnd.oasis.opendocument.presentation':
                return read_odp(z, file_name)
            raise DeckError('odf', 'This is an OpenDocument file but not a presentation. Load a deck (.pptx or .odp), a CSV or an outline.')
        if any(e['name'].startswith('Index/') or e['name'] == 'index.apxl' for e in z['entries']):
            raise DeckError('keynote', 'This is a Keynote file. In Keynote choose File, Export To, PowerPoint, and load the .pptx.')
        if 'word/document.xml' in names:
            raise DeckError('docx', 'This is a Word document, not a deck. Paste its headings as an outline instead.')
        if 'xl/workbook.xml' in names:
            raise DeckError('xlsx', 'This is a spreadsheet. Save it as CSV in the ghost-deck layout (download the template) and load that.')
        raise DeckError('not-pptx', 'This zip file does not contain a PowerPoint deck.')
    warnings = []
    pres_part = 'ppt/presentation.xml'
    pres = _xml_part(z, pres_part)
    pres_el = _first_element(pres['doc'])
    pres_rels = _rels_for(z, pres_part)
    sz = find_first(pres_el, 'sldSz')
    width = _int_or(sz.attrs.get('cx'), 12192000) if sz is not None else 12192000
    height = _int_or(sz.attrs.get('cy'), 6858000) if sz is not None else 6858000

    section_of, sections = {}, []
    for sec in find_all(pres_el, 'section'):
        nm = norm(sec.attrs.get('name') or '')
        sections.append(nm)
        for s in find_all(sec, 'sldId'):
            section_of[s.attrs.get('id')] = nm

    title = ''
    core = _xml_part(z, 'docProps/core.xml')
    if core is not None:
        title = norm(text_of(find_first(core['doc'], 'title')))

    slides = []
    for i, s in enumerate(kids(kid(pres_el, 'sldIdLst'), 'sldId')):
        rel = pres_rels.get(rel_id_of(s))
        n = i + 1
        if rel is None:
            warnings.append({'slide': n, 'message': 'Slide %d is listed but its file is missing, so it was skipped.' % n})
            continue
        slide = _read_slide(z, rel['target'], n, width, height, warnings)
        slide['section'] = section_of.get(s.attrs.get('id')) or ''
        slides.append(slide)
    if not slides:
        raise DeckError('no-slides', 'The deck has no slides to read.')
    return {
        'kind': 'pptx', 'name': file_name or 'deck.pptx', 'title': title, 'slides': slides,
        'sectionSource': 'pptx' if sections else 'none', 'warnings': warnings,
        'size': {'width': width, 'height': height},
    }


def new_slide(n):
    return {
        'n': n, 'hidden': False, 'layout': '', 'title': '', 'titleSource': 'none', 'ctrTitle': False,
        'paras': [], 'tables': [], 'charts': [], 'notes': '', 'images': 0, 'smallText': 0, 'section': '', 'titleEdit': None,
    }


def _shape_text(sh):
    return ' '.join(p['text'] for p in sh['paras'])


def _read_slide(z, part, n, width, height, warnings):
    slide = new_slide(n)
    slide['part'] = part
    try:
        x = _xml_part(z, part)
    except Exception as e:  # the JavaScript catches anything here
        x = None
        warnings.append({'slide': n, 'message': 'Slide %d could not be read (%s).' % (n, _error_text(e))})
    if x is None:
        slide['unreadable'] = True
        return slide
    sld = _first_element(x['doc'])
    if sld is not None and sld.attrs.get('show') in ('0', 'false'):
        slide['hidden'] = True
    rels = _rels_for(z, part)
    lay = _rel_of_type(rels, 'slideLayout')
    if lay is not None:
        try:
            lx = _xml_part(z, lay['target'])
            csld = find_first(lx['doc'], 'cSld') if lx is not None else None
            slide['layout'] = norm(csld.attrs.get('name') or '') if csld is not None else ''
        except Exception:  # the layout name is a hint only
            pass
    notes_rel = _rel_of_type(rels, 'notesSlide')
    if notes_rel is not None:
        try:
            slide['notes'] = _read_notes(z, notes_rel['target'])
        except Exception:
            warnings.append({'slide': n, 'message': 'The speaker notes on slide %d could not be read.' % n})
    shapes = []
    _walk_shapes(find_first(sld, 'spTree'), shapes, slide, z, rels, warnings)

    title_shape = next((sh for sh in shapes if sh['ph'] in ('title', 'ctrTitle')), None)
    if title_shape is not None:
        slide['ctrTitle'] = title_shape['ph'] == 'ctrTitle'
        slide['title'] = norm(_shape_text(title_shape))
        slide['titleSource'] = 'placeholder' if slide['title'] else 'empty'
    else:
        cands = [sh for sh in shapes
                 if not (sh['ph'] and sh['ph'] not in ('body', 'obj', 'other')) and 1 <= count_words(_shape_text(sh)) <= 30]
        positioned = [sh for sh in cands if sh['y'] is not None]
        if positioned:
            top = sorted((sh for sh in positioned if sh['y'] < height * 0.3), key=lambda sh: (-sh['size'], sh['y']))
            title_shape = top[0] if top else None
        elif cands and count_words(cands[0]['paras'][0]['text'] if cands[0]['paras'] else '') <= 15:
            title_shape = cands[0]
        if title_shape is not None:
            slide['title'] = norm(_shape_text(title_shape))
            slide['titleSource'] = 'guessed'
    if title_shape is not None and title_shape['txBody'] is not None:
        ps = kids(title_shape['txBody'], 'p')
        if ps:
            first_r = find_first(ps[0], 'r')
            rpr = kid(first_r, 'rPr') if first_r is not None else None
            ppr = kid(ps[0], 'pPr')
            slide['titleEdit'] = {
                'part': part, 'from': ps[0].start, 'to': ps[-1].end,
                'prefix': ps[0].name.split(':')[0] if ':' in ps[0].name else '',
                'pPr': x['src'][ppr.start:ppr.end] if ppr is not None else '',
                'rPr': x['src'][rpr.start:rpr.end] if rpr is not None else '',
            }
    for sh in shapes:
        if sh is title_shape:
            continue
        base_kind = 'subtitle' if sh['ph'] == 'subTitle' else (sh.get('kind') or 'body')
        for p in sh['paras']:
            k = _para_kind(p['text'], base_kind)
            slide['paras'].append({'text': p['text'], 'level': p['level'], 'kind': k})
            if k == 'body' and 0 < p['size'] < 1200:
                slide['smallText'] += 1
    return slide


_SKIP_PH = frozenset(('dt', 'ftr', 'sldNum', 'hdr', 'sldImg'))


def _walk_shapes(node, out, slide, z, rels, warnings):
    if node is None:
        return
    for c in node.children:
        if not isinstance(c, XmlElement):
            continue
        if c.local == 'grpSp':
            _walk_shapes(c, out, slide, z, rels, warnings)
        elif c.local == 'AlternateContent':
            pick = kid(c, 'Choice') or kid(c, 'Fallback')
            if pick is not None:
                _walk_shapes(pick, out, slide, z, rels, warnings)
        elif c.local == 'pic':
            slide['images'] += 1
        elif c.local == 'sp':
            _read_text_shape(c, out)
        elif c.local == 'graphicFrame':
            _read_frame(c, out, slide, z, rels, warnings)


def _placeholder_type(sp):
    nvpr = find_first(kid(sp, 'nvSpPr'), 'nvPr')
    ph = kid(nvpr, 'ph') if nvpr is not None else None
    return (ph.attrs.get('type') or 'obj') if ph is not None else None


def _read_text_shape(sp, out):
    ph_type = _placeholder_type(sp)
    if ph_type and ph_type in _SKIP_PH:
        return
    tx_body = kid(sp, 'txBody')
    if tx_body is None:
        return
    off = find_first(kid(sp, 'spPr'), 'off')
    paras = []
    for p in kids(tx_body, 'p'):
        t = _paragraph_text(p)
        if t:
            paras.append({'text': t, 'level': _paragraph_level(p), 'size': _paragraph_size(p)})
    if not paras and ph_type not in ('title', 'ctrTitle'):
        return
    size = 0
    for p in paras:
        if p['size'] > size:
            size = p['size']
    out.append({
        'ph': ph_type, 'paras': paras, 'txBody': tx_body, 'size': size,
        'y': js_parse_int(off.attrs['y']) if off is not None and 'y' in off.attrs else None,
    })


def _read_frame(frame, out, slide, z, rels, warnings):
    gd = find_first(frame, 'graphicData')
    if gd is None:
        return
    uri = gd.attrs.get('uri') or ''
    if uri.endswith('/table'):
        rows = [[norm(' '.join(_paragraph_text(p) for p in find_all(tc, 'p'))) for tc in kids(tr, 'tc')]
                for tr in kids(find_first(gd, 'tbl'), 'tr')]
        if rows:
            slide['tables'].append({'rows': rows})
        return
    if uri.endswith('/chart'):
        ch = find_first(gd, 'chart')
        rel = rels.get(rel_id_of(ch)) if ch is not None else None
        if rel is None:
            return
        try:
            chart = _read_chart(z, rel['target'])
            if chart is not None:
                slide['charts'].append(chart)
        except Exception:  # the JavaScript catches anything here
            warnings.append({'slide': slide['n'], 'message': 'A chart on slide %d could not be read, so its numbers were not checked.' % slide['n']})
        return
    if uri.endswith('/diagram'):
        ids = find_first(gd, 'relIds')
        dm_id = attr(ids, 'dm') if ids is not None else None
        drel = rels.get(dm_id) if _truthy(dm_id) else None
        if drel is None:
            return
        try:
            dx = _xml_part(z, drel['target'])
            paras = []
            for pt in find_all(dx['doc'], 'pt'):
                if (pt.attrs.get('type') or 'node') != 'node':
                    continue
                for p in kids(kid(pt, 't'), 'p'):
                    txt = _paragraph_text(p)
                    if txt:
                        paras.append({'text': txt, 'level': 0, 'size': 0})
            if paras:
                out.append({'ph': None, 'kind': 'smartart', 'paras': paras, 'txBody': None, 'size': 0, 'y': None})
        except Exception:  # the JavaScript catches anything here
            warnings.append({'slide': slide['n'], 'message': 'A SmartArt graphic on slide %d could not be read.' % slide['n']})


_NUMERIC_RE = _rx(r'^-?\d+(\.\d+)?([eE][-+]?\d+)?$')


def num_from_string(s):
    t = js_trim('' if s is None else js_str(s))
    if not _NUMERIC_RE.search(t):
        return None
    return _tidy(float(t))


def _chart_points(el):
    if el is None:
        return []
    cache = (find_first(el, 'strCache') or find_first(el, 'numCache') or find_first(el, 'strLit')
             or find_first(el, 'numLit'))
    if cache is None:
        return []
    cnt = kid(cache, 'ptCount')
    n = _int_or(cnt.attrs.get('val'), 0) if cnt is not None else 0
    pts = kids(cache, 'pt')
    for p in pts:
        idx = js_parse_int(p.attrs.get('idx'))
        if idx + 1 > n:
            n = idx + 1
    arr = [None] * n
    for p in pts:
        idx = js_parse_int(p.attrs.get('idx'))
        if idx == idx and 0 <= idx < n:
            arr[idx] = norm(text_of(kid(p, 'v')))
    return arr


def _read_chart(z, part):
    x = _xml_part(z, part)
    if x is None:
        return None
    plot = find_first(x['doc'], 'plotArea')
    if plot is None:
        return None
    type_el = next((c for c in kids(plot) if c.local.endswith('Chart')), None)
    if type_el is None:
        return None
    chart_el = find_first(x['doc'], 'chart')
    title_el = kid(chart_el, 'title') if chart_el is not None else None
    title = norm(' '.join(text_of(t) for t in find_all(title_el, 't'))) if title_el is not None else ''
    bar_dir = kid(type_el, 'barDir')
    series = []
    for ser in kids(type_el, 'ser'):
        tx = kid(ser, 'tx')
        name = ''
        if tx is not None:
            v = find_first(tx, 'v')
            name = norm(text_of(v) if v is not None else text_of(tx))
        cats = _chart_points(kid(ser, 'cat') or kid(ser, 'xVal'))
        vals = [num_from_string(v) for v in _chart_points(kid(ser, 'val') or kid(ser, 'yVal'))]
        series.append({'name': name, 'cats': ['' if c is None else c for c in cats], 'vals': vals})
    ctype = re.sub(r'3D\Z', '', re.sub(r'Chart\Z', '', type_el.local, count=1), count=1)
    return {'type': ctype, 'dir': (bar_dir.attrs.get('val') or '') if bar_dir is not None else '', 'title': title, 'series': series}


def _read_notes(z, part):
    x = _xml_part(z, part)
    if x is None:
        return ''
    lines = []
    for sp in find_all(x['doc'], 'sp'):
        if _placeholder_type(sp) not in ('body', 'obj'):
            continue
        for p in kids(kid(sp, 'txBody'), 'p'):
            s = _paragraph_text(p)
            if s:
                lines.append(s)
    return '\n'.join(lines)


# ----------------------------------------------------------------------
# .odp reader (LibreOffice Impress, and Google Slides' OpenDocument download)
# ----------------------------------------------------------------------
_ODF_LENGTH_RE = _rx(r'^\s*(-?[\d.]+)\s*(cm|mm|in|pt|pc|px)?\s*$')
_ODF_PER_CM = {'cm': 1, 'mm': 0.1, 'in': 2.54, 'pt': 2.54 / 72, 'pc': 2.54 / 6, 'px': 2.54 / 96}
_ODF_SHAPES_RE = _rx(r'^(custom-shape|rect|ellipse|polygon|path|text|caption)$')
_ODF_HEX_RE = _rx(r'_([0-9a-f]{2})_', 'i')


def _odf_length_cm(v):
    m = _ODF_LENGTH_RE.match('' if v is None else str(v))
    if not m:
        return None
    try:
        x = float(m.group(1))
    except ValueError:
        return None
    return x * _ODF_PER_CM[m.group(2) or 'cm']


def _odf_para_text(p):
    """Text of a text:p or text:h, with spaces, tabs and line breaks."""
    out = []

    def walk(el):
        for c in el.children:
            if not isinstance(c, XmlElement):
                out.append(c)
                continue
            if c.local == 's':
                k = js_parse_int(c.attrs.get('text:c'))
                out.append(' ' * (1 if isinstance(k, float) and math.isnan(k) else max(1, min(k, 50))))
                continue
            if c.local in ('tab', 'line-break'):
                out.append(' ')
                continue
            if c.local in ('note', 'page-number', 'date', 'time', 'bookmark-ref'):
                continue
            walk(c)
    walk(p)
    return norm(''.join(out))


def _odf_paras(box):
    """Paragraphs of a text box, with list depth as the bullet level."""
    out = []

    def walk(el, depth):
        for c in el.children:
            if not isinstance(c, XmlElement):
                continue
            if c.local in ('p', 'h'):
                t = _odf_para_text(c)
                if t:
                    out.append({'text': t, 'level': max(0, min(8, depth)), 'size': 0})
            elif c.local == 'list':
                walk(c, depth + 1)
            elif c.local in ('list-item', 'list-header', 'section'):
                walk(c, depth)
    walk(box, -1)
    return out


def _odf_chart(z, href):
    folder = href[2:] if href.startswith('./') else href
    if folder.endswith('/'):
        folder = folder[:-1]
    x = _xml_part(z, folder + '/content.xml')
    if x is None:
        return None
    chart = find_first(x['doc'], 'chart')
    if chart is None or chart.name != 'chart:chart':
        found = [c for c in find_all(x['doc'], 'chart') if c.name == 'chart:chart']
        chart = found[0] if found else None
    if chart is None:
        return None
    cls = str(chart.attrs.get('chart:class') or '')
    if cls.startswith('chart:'):
        cls = cls[6:]
    ctype = 'pie' if cls in ('circle', 'ring') else cls if cls in ('line', 'area') else 'scatter' if cls == 'scatter' else 'bar'
    title_el = kid(chart, 'title')
    table = find_first(chart, 'table')
    rows = []
    for tr in find_all(table, 'table-row'):
        cells = []
        for tc in kids(tr, 'table-cell'):
            rep_n = js_parse_int(tc.attrs.get('table:number-columns-repeated'))
            val = num_from_string(tc.attrs['office:value']) if 'office:value' in tc.attrs else None
            txt = norm(' '.join(_odf_para_text(p) for p in find_all(tc, 'p')))
            for _ in range(1 if isinstance(rep_n, float) and math.isnan(rep_n) else min(rep_n, 50)):
                cells.append({'text': txt, 'value': val})
        rows.append(cells)
    if len(rows) < 2:
        return None
    head, body = rows[0], rows[1:]
    series = []
    for c in range(1, len(head)):
        vals = []
        for r in body:
            if c < len(r):
                vals.append(r[c]['value'] if r[c]['value'] is not None else num_from_string(r[c]['text']))
            else:
                vals.append(None)
        series.append({'name': head[c]['text'], 'cats': [r[0]['text'] if r else '' for r in body], 'vals': vals})
    title = norm(' '.join(_odf_para_text(p) for p in find_all(title_el, 'p'))) if title_el is not None else ''
    return {'type': ctype, 'dir': '', 'title': title, 'series': series}


def read_odp(z, file_name=''):
    """Read an OpenDocument presentation into a deck."""
    warnings = []
    content = _xml_part(z, 'content.xml')
    hidden_style = set()
    for st in find_all(content['doc'], 'style'):
        if st.attrs.get('style:family') != 'drawing-page':
            continue
        pr = kid(st, 'drawing-page-properties')
        if pr is not None and pr.attrs.get('presentation:visibility') == 'hidden':
            hidden_style.add(st.attrs.get('style:name'))
    page_h = 19.05
    styles_x = _xml_part(z, 'styles.xml')
    pl = find_first(styles_x['doc'], 'page-layout-properties') if styles_x is not None else None
    if pl is not None and _odf_length_cm(pl.attrs.get('fo:page-height')):
        page_h = _odf_length_cm(pl.attrs.get('fo:page-height'))
    title = ''
    meta = _xml_part(z, 'meta.xml')
    if meta is not None:
        title = norm(text_of(find_first(meta['doc'], 'title')))
    pres = [e for e in find_all(content['doc'], 'presentation') if e.name == 'office:presentation']
    pages = kids(pres[0], 'page') if pres else []
    slides = []
    for i, pg in enumerate(pages):
        slide = new_slide(i + 1)
        slide['hidden'] = pg.attrs.get('draw:style-name') in hidden_style
        master = str(pg.attrs.get('draw:master-page-name') or '').replace('_20_', ' ')
        slide['layout'] = norm(_ODF_HEX_RE.sub(lambda m: chr(int(m.group(1), 16)), master))
        shapes = []

        def walk(el):
            for c in el.children:
                if not isinstance(c, XmlElement):
                    continue
                if c.local == 'notes':
                    texts = ['\n'.join(p['text'] for p in _odf_paras(kid(c2, 'text-box') or c2))
                             for c2 in find_all(c, 'frame') if c2.attrs.get('presentation:class') == 'notes']
                    slide['notes'] = '\n'.join(t for t in texts if t)
                    continue
                if c.local == 'g':
                    walk(c)
                    continue
                cls = c.attrs.get('presentation:class') or None
                if cls in ('page-number', 'footer', 'date-time', 'header', 'page'):
                    continue
                y = _odf_length_cm(c.attrs.get('svg:y'))
                if c.local == 'frame':
                    obj, tbl, box, img = kid(c, 'object'), kid(c, 'table'), kid(c, 'text-box'), kid(c, 'image')
                    if obj is not None:
                        try:
                            ch = _odf_chart(z, obj.attrs.get('xlink:href') or '')
                            if ch:
                                slide['charts'].append(ch)
                        except Exception:
                            warnings.append({'slide': slide['n'], 'message': 'A chart on slide %d could not be read, so its numbers were not checked.' % slide['n']})
                        continue
                    if tbl is not None:
                        rows = [[norm(' '.join(_odf_para_text(p) for p in find_all(tc, 'p'))) for tc in kids(tr, 'table-cell')]
                                for tr in kids(tbl, 'table-row') + find_all(kid(tbl, 'table-rows'), 'table-row')]
                        if rows:
                            slide['tables'].append({'rows': rows})
                        continue
                    if box is not None:
                        shapes.append({'cls': cls, 'paras': _odf_paras(box), 'y': y})
                        continue
                    if img is not None:
                        slide['images'] += 1
                    continue
                if _ODF_SHAPES_RE.search(c.local):
                    paras = _odf_paras(c)
                    if paras:
                        shapes.append({'cls': cls, 'paras': paras, 'y': y})
        walk(pg)
        title_shape = next((sh for sh in shapes if sh['cls'] == 'title'), None)
        if title_shape is not None:
            slide['title'] = norm(' '.join(p['text'] for p in title_shape['paras']))
            slide['titleSource'] = 'placeholder' if slide['title'] else 'empty'
        else:
            cands = [sh for sh in shapes
                     if (not sh['cls'] or sh['cls'] in ('outline', 'text'))
                     and 1 <= count_words(' '.join(p['text'] for p in sh['paras'])) <= 30
                     and sh['y'] is not None and sh['y'] < page_h * 0.3]
            cands = sorted(cands, key=lambda sh: sh['y'])
            if cands:
                title_shape = cands[0]
                slide['title'] = norm(' '.join(p['text'] for p in title_shape['paras']))
                slide['titleSource'] = 'guessed'
        for sh in shapes:
            if sh is title_shape:
                continue
            base = 'subtitle' if sh['cls'] == 'subtitle' else 'body'
            for p in sh['paras']:
                slide['paras'].append({'text': p['text'], 'level': p['level'], 'kind': _para_kind(p['text'], base)})
        slides.append(slide)
    if not slides:
        raise DeckError('no-slides', 'The deck has no slides to read.')
    return {'kind': 'odp', 'name': file_name or 'deck.odp', 'title': title, 'slides': slides,
            'sectionSource': 'none', 'warnings': warnings, 'size': None}


# ----------------------------------------------------------------------
# Pasted outlines: Markdown, numbered lists, "Slide 3:" lines, --- breaks
# ----------------------------------------------------------------------
_HEAD_COUNT_RE = _rx(r'^\s{0,3}(#{1,6})\s+\S')
_BREAK_RE = _rx(r'^\s*(-{3,}|\*{3,}|_{3,})\s*$')
_HEAD_RE = _rx(r'^\s{0,3}(#{1,6})\s+(.*)$')
_HEAD_TAIL_RE = _rx(r'\s+#+\s*$')
_BULLET_RE = _rx(r'^(\s*)([-*+\u2022\u25aa\u25cf\u2013\u2023o]|\d+[.)]|[a-z][.)])\s+(.*)$')
_NUMBERED_TITLE_RE = _rx(r'^\s*(?:slide\s*)?(\d+)\s*(?:[.):\-]|\s-)\s*(.+)$', 'i')
_SECTION_LINE_RE = _rx(r'^\s*(?:section|part|chapter)\s*(?:\d+)?\s*[:\-]\s*(.+)$', 'i')
_NOTES_LINE_RE = _rx(r'^\s*(?:>\s*|(?:speaker\s+)?notes?\s*:\s*)(.*)$', 'i')
_QUOTE_LINE_RE = _rx(r'^\s*>')
_NOTES_WORD_RE = _rx(r'notes?\s*:', 'i')
_TABLE_LINE_RE = _rx(r'^\s*\|.*\|\s*$')
_TABLE_RULE_RE = _rx(r'^\s*\|[\s:\-|]+\|\s*$')
_TRAILING_WS_RE = _rx(r'\s+$')
_LEADING_WS_RE = _rx(r'^(\s*)')
_DASH_BULLET_RE = _rx(r'^\s*[-*+\u2022]')
_NEWLINES_RE = _rx(r'\r\n?')


def read_outline(text, name=''):
    """Read a pasted outline: Markdown headings, numbered titles, or one title per line."""
    raw = _NEWLINES_RE.sub('\n', re.sub('\\A\ufeff', '', '' if text is None else js_str(text)))
    lines = raw.split('\n')
    warnings = []
    if not norm(raw):
        raise DeckError('empty', 'There is no text to read. Paste your slide titles, one per line, or a Markdown outline.')
    head_levels = {}
    for line in lines:
        m = _HEAD_COUNT_RE.search(line)
        if m:
            head_levels[len(m.group(1))] = head_levels.get(len(m.group(1)), 0) + 1
    levels = sorted(head_levels)
    slide_level = section_level = deck_title_level = 0
    if len(levels) >= 2:
        slide_level, section_level = levels[1], levels[0]
        if head_levels[levels[0]] == 1 and len(levels) >= 3:
            deck_title_level, section_level, slide_level = levels[0], levels[1], levels[2]
        elif head_levels[levels[0]] == 1:
            deck_title_level, section_level = levels[0], 0
    elif len(levels) == 1:
        slide_level = levels[0]
    has_breaks = any(_BREAK_RE.search(line) for line in lines)
    slides = []
    cur, section, deck_title = None, '', ''
    in_notes = section_seen = False
    pending_break = True

    def start(title):
        sl = new_slide(len(slides) + 1)
        sl['title'] = norm(title)
        sl['titleSource'] = 'outline' if sl['title'] else 'empty'
        sl['section'] = section
        slides.append(sl)
        return sl

    for line in lines:
        t = _TRAILING_WS_RE.sub('', line, count=1)
        if not norm(t):
            continue
        if _BREAK_RE.search(t):
            pending_break = True
            cur = None if has_breaks else cur
            continue
        h = _HEAD_RE.search(t)
        if h:
            lvl, txt = len(h.group(1)), _HEAD_TAIL_RE.sub('', h.group(2), count=1)
            if deck_title_level and lvl == deck_title_level and not deck_title:
                deck_title = norm(txt)
            elif section_level and lvl == section_level:
                section, section_seen, cur = norm(txt), True, None
            elif lvl == slide_level or not slide_level:
                cur, in_notes, pending_break = start(txt), False, False
            elif cur is not None:
                _add_para(cur, norm(txt), 0)
            continue
        sec = _SECTION_LINE_RE.search(t)
        if sec:
            section, section_seen, cur = norm(sec.group(1)), True, None
            continue
        nt = _NOTES_LINE_RE.search(t)
        if nt and cur is not None and (_QUOTE_LINE_RE.search(t) or _NOTES_WORD_RE.search(t)):
            cur['notes'] = cur['notes'] + '\n' + norm(nt.group(1)) if cur['notes'] else norm(nt.group(1))
            in_notes = bool(_NOTES_WORD_RE.search(t))
            continue
        if _TABLE_LINE_RE.search(t) and cur is not None:
            if _TABLE_RULE_RE.search(t):
                continue
            cells = [norm(c) for c in re.sub(r'\|\Z', '', re.sub(r'\A\|', '', js_trim(t), count=1), count=1).split('|')]
            if not cur['tables'] or cur.get('_tableEnded'):
                cur['tables'].append({'rows': []})
                cur['_tableEnded'] = False
            cur['tables'][-1]['rows'].append(cells)
            continue
        if cur is not None:
            cur['_tableEnded'] = True
        b = _BULLET_RE.search(t)
        if slide_level or has_breaks:
            if (has_breaks and pending_break and not slide_level) or cur is None:
                cur, in_notes, pending_break = start(b.group(3) if b else t), False, False
            elif in_notes and not b:
                cur['notes'] += '\n' + norm(t)
            else:
                indent = len(b.group(1).replace('\t', '  ')) if b else 0
                _add_para(cur, norm(b.group(3) if b else t), min(8, indent // 2))
            continue
        # No headings or breaks: each top-level line is a slide title, indented bullets are its body
        indent2 = len((_LEADING_WS_RE.search(t).group(1) or '').replace('\t', '  '))
        if indent2 >= 2 and cur is not None:
            _add_para(cur, norm(b.group(3) if b else t), min(8, indent2 // 2 - 1))
            continue
        nm = _NUMBERED_TITLE_RE.search(t)
        if nm:
            cur, in_notes = start(nm.group(2)), False
            continue
        if b and cur is not None and _DASH_BULLET_RE.search(t):
            _add_para(cur, norm(b.group(3)), 0)
            continue
        cur, in_notes = start(b.group(3) if b else t), False
    for s in slides:
        s.pop('_tableEnded', None)
    slides = [s for s in slides if s['title'] or s['paras'] or s['notes']]
    for i, s in enumerate(slides):
        s['n'] = i + 1
    if not slides:
        raise DeckError('empty', 'No slide titles were found. Put each title on its own line, or use # headings.')
    return {
        'kind': 'outline', 'name': name or 'outline.md', 'title': deck_title, 'slides': slides,
        'sectionSource': 'headings' if section_seen else 'none', 'warnings': warnings, 'size': None,
    }


def _add_para(slide, text, level):
    slide['paras'].append({'text': text, 'level': level, 'kind': _para_kind(text, 'body')})


# ----------------------------------------------------------------------
# CSV: a ghost deck kept in a spreadsheet, in any column order
# ----------------------------------------------------------------------
_LINE_SPLIT_RE = _rx(r'\r?\n')


def parse_csv(text):
    """Rows of cells; the delimiter (comma, semicolon or tab) is read from the first line."""
    src = re.sub('\\A\ufeff', '', '' if text is None else js_str(text))
    first_line = _LINE_SPLIT_RE.split(src)[0]
    counts = {',': 0, ';': 0, '\t': 0}
    q = False
    for ch in first_line:
        if ch == '"':
            q = not q
        elif not q and ch in counts:
            counts[ch] += 1
    delim = ','
    if counts['\t'] > counts[delim]:
        delim = '\t'
    if counts[';'] > counts[delim]:
        delim = ';'
    rows, row, field, in_q, j, n = [], [], '', False, 0, len(src)
    while j < n:
        c = src[j]
        if in_q:
            if c == '"':
                if src[j + 1:j + 2] == '"':
                    field += '"'
                    j += 2
                    continue
                in_q = False
                j += 1
                continue
            field += c
            j += 1
            continue
        if c == '"' and not field.strip(_JS_WS):
            in_q = True
            field = ''
        elif c == delim:
            row.append(field)
            field = ''
        elif c == '\n':
            row.append(field)
            rows.append(row)
            row, field = [], ''
        elif c != '\r':
            field += c
        j += 1
    if field != '' or row:
        row.append(field)
        rows.append(row)
    return {'rows': rows, 'delimiter': delim, 'unclosedQuote': in_q}


CSV_COLUMNS = {
    'n': _rx(r'^(slide|slide ?(no|number|#)|no\.?|number|#|order|page)$'),
    'section': _rx(r'^(section|part|chapter|act|module|block)$'),
    'title': _rx(r'^((action |slide |headline )?titles?|headlines?|heading|so what|key message|message|takeaway)$'),
    'body': _rx(r'^(body|content|contents|text|bullets?|bullet points|points?|key points|main points|details?|supporting points?|evidence|description)$'),
    'notes': _rx(r'^((speaker |presenter )?notes?|script|talk track|talking points|voiceover)$'),
    'source': _rx(r'^(sources?|data sources?|reference|references)$'),
    'speaker': _rx(r'^(speakers?|speaker\(s\)|presenters?|presenter\(s\)|presented by)$'),
    'chart': _rx(r'^(chart|visual|exhibit|graphic)$'),
}
_HEAD_PUNCT_RE = re.compile('[_:]+')
_HEAD_DOTS_RE = re.compile(r'[.]+\Z')
_WS_RUN_RE = _rx(r'\s+')
_CSV_BODY_SPLIT_RE = _rx(r'\r\n|\r|\n|;\s+|\s+\|\s+')
_CSV_BULLET_RE = _rx(r'^(\s*)(?:[-*+\u2022]|\d+[.)])?\s*([\s\S]*)$')
_SOURCE_WORD_RE = _rx(r'^source', 'i')


def read_ghost_csv(text, name=''):
    """Read a ghost deck kept as CSV: one row per slide, columns found by their headings."""
    parsed = parse_csv(text)
    # Keep each record's spreadsheet row number (blank rows count) for the warnings
    numbered = [(i, r) for i, r in enumerate(parsed['rows'], 1) if any(norm(c) != '' for c in r)]
    rows, row_numbers = [r for _, r in numbered], [i for i, _ in numbered]
    if not rows:
        raise DeckError('empty', 'The CSV file is empty.')
    warnings = []
    if parsed['unclosedQuote']:
        warnings.append({'slide': None, 'message': 'A quoted cell is never closed, so the last rows may have run together. Check the file in a spreadsheet.'})
    head = [js_trim(_WS_RUN_RE.sub(' ', _HEAD_DOTS_RE.sub('', _HEAD_PUNCT_RE.sub(' ', norm(h).lower()), count=1))) for h in rows[0]]
    col = {}
    for i, h in enumerate(head):
        for k, rx in CSV_COLUMNS.items():
            if k not in col and rx.search(h):
                col[k] = i
    if 'title' not in col:
        # No header row: assume Slide, Section, Title, Body like the template, or one title per row
        if not col:
            col = {'n': 0, 'section': 1, 'title': 2, 'body': 3, 'notes': 4} if len(rows[0]) >= 3 else {'title': len(rows[0]) - 1}
            if len(rows[0]) >= 3 and num_from_string(rows[0][0]) is None:
                col = {'title': 0, 'body': 1, 'notes': 2}
            layout = 'Slide, Section, Title, Body, Notes' if 'n' in col else 'Title, Body, Notes' if 'body' in col else 'one title per row'
            warnings.append({'slide': None, 'message': 'No header row was found, so the columns were read as ' + layout + '.'})
        else:
            raise DeckError('csv-no-title', 'The CSV has no Title column. Name one column "Title" (the template shows the layout).')
    else:
        rows, row_numbers = rows[1:], row_numbers[1:]
        used = set(col.values())
        ignored = [h for i, h in enumerate(head) if h and i not in used]
        if ignored:
            warnings.append({'slide': None, 'message': 'Columns not used: ' + ', '.join(ignored)
                             + '. Columns are read when named Slide, Section, Title, Body, Notes, Source, Speaker or Chart.'})

    def cell(r, k):
        i = col.get(k)
        return '' if i is None or i >= len(r) else r[i]

    items = []
    for i, r in enumerate(rows):
        t = norm(cell(r, 'title'))
        body = js_str(cell(r, 'body'))
        if not t and not norm(body):
            warnings.append({'slide': None, 'message': 'Row %d has no title or body, so it was skipped.' % row_numbers[i]})
            continue
        items.append({'row': i, 'num': num_from_string(norm(cell(r, 'n'))), 'title': t, 'section': norm(cell(r, 'section')),
                      'body': body, 'notes': js_str(cell(r, 'notes')), 'source': norm(cell(r, 'source')),
                      'speaker': norm(cell(r, 'speaker')), 'chart': norm(cell(r, 'chart'))})
    if not items:
        raise DeckError('empty', 'No slides were found in the CSV.')
    if all(it['num'] is not None for it in items):
        seen = set()
        for it in items:
            if it['num'] in seen:
                warnings.append({'slide': None, 'message': 'Slide number ' + js_num_str(it['num']) + ' appears twice; both rows are kept in file order.'})
            seen.add(it['num'])
        items.sort(key=lambda it: (it['num'], it['row']))
    section_seen = False
    slides = []
    for i, it in enumerate(items):
        s = new_slide(i + 1)
        s['title'] = it['title']
        s['titleSource'] = 'outline' if it['title'] else 'empty'
        s['section'] = it['section']
        if it['section']:
            section_seen = True
        for line in _CSV_BODY_SPLIT_RE.split(it['body']):
            b = _CSV_BULLET_RE.search(line)
            txt = norm(b.group(2))
            if txt:
                s['paras'].append({'text': txt, 'level': min(8, len(b.group(1)) // 2), 'kind': _para_kind(txt, 'body')})
        if it['source']:
            s['paras'].append({'text': it['source'] if _SOURCE_WORD_RE.search(it['source']) else 'Source: ' + it['source'], 'level': 0, 'kind': 'source'})
        if it['chart']:
            s['charts'].append({'type': 'planned', 'dir': '', 'title': it['chart'], 'series': []})
        notes = it['notes']
        s['notes'] = '\n'.join(v for v in (norm(x) for x in _NEWLINES_RE.sub('\n', notes).split('\n')) if v) if norm(notes) else ''
        s['speaker'] = it['speaker']
        slides.append(s)
    return {
        'kind': 'csv', 'name': name or 'ghost-deck.csv', 'title': '', 'slides': slides,
        'sectionSource': 'csv' if section_seen else 'none', 'warnings': warnings, 'size': None,
    }


_CSV_EXT_RE = _rx(r'\.(csv|tsv)$')
_PPTX_EXT_RE = _rx(r'\.(pptx|ppt|potx|ppsx|key|odp|pdf)$')
_CSV_HEAD_RE = _rx(r'(^|[,;\t])\s*"?(action )?title"?\s*([,;\t]|$)')
_CSV_DELIM_RE = _rx(r'[,;\t]')


def read_any(data, name=''):
    """One entry point for any file (bytes) or pasted text (str)."""
    nm = js_str(name) if _truthy(name) else ''
    lower = nm.lower()
    if isinstance(data, str):
        if _CSV_EXT_RE.search(lower) or looks_like_csv(data):
            return read_ghost_csv(data, nm or 'pasted.csv')
        return read_outline(data, nm or 'pasted outline')
    b = _to_bytes(data)
    kind = sniff(b)
    if kind in ('zip', 'ole', 'pdf', 'empty') or _PPTX_EXT_RE.search(lower):
        return read_pptx(b, nm)
    if kind == 'rtf':
        raise DeckError('rtf', 'This is an RTF outline. Copy its text and paste it into the outline box instead.')
    if kind == 'binary':
        raise DeckError('binary', 'This file type cannot be read. Load a .pptx, a CSV or a Markdown or text outline.')
    text = decode_text(b)
    if _CSV_EXT_RE.search(lower) or looks_like_csv(text):
        return read_ghost_csv(text, nm)
    return read_outline(text, nm)


def looks_like_csv(text):
    first = _LINE_SPLIT_RE.split(re.sub('\\A\ufeff', '', js_str(text)))[0]
    return bool(_CSV_HEAD_RE.search(first.lower()) and _CSV_DELIM_RE.search(first))


# ----------------------------------------------------------------------
# Words, stems and the small grammar used to tell a point from a label
# ----------------------------------------------------------------------
_WORD_RE = _rx("[A-Za-z0-9\u00c0-\u024f][A-Za-z0-9\u00c0-\u024f'&\\-]*")
_WORD_TAIL_RE = _rx(r"['\-]+$")


def words(s):
    return [_WORD_TAIL_RE.sub('', w, count=1) for w in _WORD_RE.findall(js_str(s) if _truthy(s) else '')]


def count_words(s):
    return len(words(s))


def _set_of(text):
    return frozenset(text.split())


STOP = _set_of(
    'a an the and or but nor of in on at to for from by with without into onto over under about above below '
    'as is are was were be been being am it its this that these those there their them they we our us you your he she his her '
    'i me my not no so than then too very can could should would will shall may might must do does did done has have had '
    'which who whom whose what when where why how all any each every both either neither more most less least much many few '
    'some such own same other another only just also yet still even per vs versus via across between within through during '
    'after before up down out off again further once here s if while because until against among upon one')

_POSSESSIVE_RE = re.compile(r"'s\Z")
_PLURAL_ES_RE = re.compile(r'(ches|shes|sses|xes|zes)\Z')
_NOT_PLURAL_S_RE = re.compile(r'(ss|us|is)\Z')


def stem(w):
    s = _POSSESSIVE_RE.sub('', js_str(w).lower(), count=1).replace("'", '')
    if len(s) > 4 and s.endswith('ies'):
        return s[:-3] + 'y'
    if len(s) > 4 and _PLURAL_ES_RE.search(s):
        return s[:-2]
    if len(s) > 3 and s.endswith('s') and not _NOT_PLURAL_S_RE.search(s):
        s = s[:-1]
    if len(s) > 5 and s.endswith('ing'):
        return s[:-3]
    if len(s) > 4 and s.endswith('ed'):
        return s[:-2]
    return s


def content_stems(s):
    out = []
    for w in words(s):
        lw = w.lower()
        if lw in STOP or lw[0] in '0123456789' or len(lw) < 2:
            continue
        out.append(stem(lw))
    return out


def uniq(arr):
    """First occurrence of each value, compared as strings as the JavaScript keys them."""
    seen, out = set(), []
    for x in arr:
        k = js_str(x)
        if k in seen:
            continue
        seen.add(k)
        out.append(x)
    return out


def jaccard(a, b):
    ua, ub = uniq(a), uniq(b)
    if not ua or not ub:
        return 0
    set_b = set(ub)
    inter = sum(1 for x in ua if x in set_b)
    return inter / (len(ua) + len(ub) - inter)


AUX = _set_of(
    'is are was were be been am will would can could should must may might shall has have had does do did '
    "isn't aren't wasn't weren't won't wouldn't can't cannot couldn't shouldn't mustn't hasn't haven't hadn't doesn't don't didn't "
    "it's we're they're there's that's we'll we've we'd needn't")

IRREGULAR_PAST = _set_of(
    'grew grown fell fallen rose risen made took taken gave given won lost saw seen came went gone '
    'brought bought sold drove driven led left kept met paid spent shrank shrunk found became began begun held stood thought '
    'told wrote written ran sent built felt meant knew known chose chosen showed shown outgrew undercut overtook overtaken')

VERBS_STRONG = (
    'outperform underperform exceed outweigh remain become deliver generate double triple quadruple halve reach beat lag trail '
    'overtake enable prevent require depend struggle account represent accelerate shrink expand widen narrow improve worsen '
    'reduce save unlock outpace dominate prefer want expect believe show suggest indicate prove confirm explain mean give make '
    'take keep win lose pay buy sell choose stay outsell capture convert attract retain recover peak plateau stall slip decline '
    'soar surge jump climb slump collapse rebound drag hurt boost lift raise lower ease tighten offset justify outlast '
    'undercut miss hit dwarf matter work fail succeed help allow let need cost rise fall grow increase decrease drop '
    'cut use offer lead drive support change launch pilot test fund risk spend return target focus serve recommend propose '
    'advise urge clash halt shift outgrow lag find get vary come say see seem tend agree earn belong continue begin favour enjoy avoid ignore rely like know join fit subscribe trust care back run open feel leave rank look start stop switch rent book visit').split(' ')

# Verbs that are just as often nouns ("revenue forecast", "cost base", "trade show")
AMBIGUOUS = _set_of(
    'need cost rise fall increase decrease drop cut use offer lead drive support change launch pilot test fund '
    'risk spend return target focus serve help work matter plan forecast price share demand report review rate value trade '
    'design model process control impact budget mix split pay win hit miss save lift ease raise lower boost slip peak stall '
    'plateau decline surge jump slump drag show mean rebound climb lag shift halt clash double trust care back run open feel leave rank look start stop switch rent book visit favour find get see know join fit subscribe')
# Nouns far more often than verbs in a title ("customer care", "store visits"): a verb only with a
# subject before and an object after ("commuters care about price", "the council backs the scheme")
WEAK_VERBS = _set_of('trust care back run open feel leave rank look start stop switch rent book visit favour know join fit subscribe')
_LOWER_START_RE = _rx(r'^[a-z]')
_NAME_START_RE = _rx(r'^[A-Z][a-z]')
# irregular verbs whose regular past would be another word ("seed")
NO_ED = _set_of('see come begin get find say feel leave run know')
CONJUNCTIONS = _set_of('when as because if while unless since whenever so')


def _verb_forms():
    forms = {}

    def add(w, base):
        if w not in forms:
            forms[w] = base

    for v in VERBS_STRONG:
        add(v, v)
        if re.search(r'(s|sh|ch|x|z)\Z', v):
            add(v + 'es', v)
        elif re.search(r'[^aeiou]y\Z', v):
            add(v[:-1] + 'ies', v)
        else:
            add(v + 's', v)
        if v in NO_ED:
            continue
        if v.endswith('e'):
            add(v + 'd', v)
        elif re.search(r'[^aeiou]y\Z', v):
            add(v[:-1] + 'ied', v)
        elif v in ('drop', 'slip', 'plan', 'stop', 'ship', 'step'):
            add(v + v[-1] + 'ed', v)
        else:
            add(v + 'ed', v)
    for v in ('cut', 'hit', 'cost', 'let', 'set', 'put', 'spread', 'beat'):
        add(v, v)
    return forms


VERB_FORMS = _verb_forms()

ADJ_ED = _set_of(
    'proposed estimated projected expected required selected based related detailed limited united advanced '
    'dedicated integrated automated targeted planned combined fixed mixed added shared tailored blended preferred recommended '
    'given updated revised assumed implied adjusted indexed annualised annualized weighted forecasted budgeted committed '
    'unused untapped underserved unmet discounted bundled connected managed listed')

DETERMINERS = _set_of('the a an our their its this that these those every each most more less fewer half twice')
PRONOUNS = _set_of('we they you it i he she customers students users people')
# words that open a noun phrase, so a participle after them describes the noun
NOUN_DETS = _set_of('the a an our their its this these those every each my your his her')
PEOPLE = _set_of('members staff parents residents visitors buyers shoppers riders commuters graduates employees voters fans '
                 'attendees volunteers women men adults families children teachers students customers users people')
SINGULAR_PRONOUNS = _set_of('it he she this that which who everyone everybody nobody')
LINKING = _set_of('look feel')
ADVERBS = _set_of('never always often still also only usually rarely seldom now just mostly mainly already')
COMPARATIVES = _set_of('more less fewer faster slower further higher lower better worse cheaper dearer larger smaller bigger little much nothing sooner later earlier longer')

_NUMBER_TOKEN_RE = _rx(r'^[£$€]?\d')
_LOWER_WORD_RE = _rx(r'^[a-z]+$')
_MONEY_SIGN_RE = _rx(r'[£$€]')
_FOLLOW_PREPS = frozenset(('by', 'to', 'from', 'than', 'up', 'down', 'back', 'out', 'off', 'ahead', 'behind', 'almost', 'nearly',
                           'over', 'between', 'at', 'in', 'after', 'before', 'around', 'above', 'below', 'under'))
_PARTICLES = frozenset(('up', 'down', 'back', 'out', 'off', 'ahead', 'behind'))
_NOT_PLURAL_SUBJECT_RE = re.compile(r'(ss|us|is|sales|news|analysis|basis)\Z')


def _is_number_token(w):
    return bool(_NUMBER_TOKEN_RE.search(w))


def verb_evidence(title):
    """The word that shows the title makes a claim, or '' if there is none."""
    raw = _MONEY_SIGN_RE.sub(r' \g<0> ', norm(title))
    orig = words(raw)
    toks = [w.lower() for w in orig]
    for i, w in enumerate(toks):
        prev = toks[i - 1] if i > 0 else ''
        nxt = toks[i + 1] if i + 1 < len(toks) else ''
        nxt2 = toks[i + 2] if i + 2 < len(toks) else ''
        if w in AUX:
            return w
        if i > 0 and w in IRREGULAR_PAST:
            return w
        if (i > 0 and prev in ('we', 'they', 'you', 'i') and _LOWER_WORD_RE.search(w) and w not in STOP
                and not w.endswith(('ing', 'ly'))):
            return w
        if (i > 0 and len(w) > 4 and w.endswith('ed') and w not in ADJ_ED and prev not in DETERMINERS
                and prev not in ('by', 'of', 'for', 'to', 'in', 'on', 'with', 'and')):
            return w
        base = VERB_FORMS.get(w)
        if not base:
            continue
        third_or_past = w != base
        follower_ok = (nxt in DETERMINERS or _is_number_token(nxt) or nxt.endswith('ly') or nxt in COMPARATIVES
                       or nxt in PRONOUNS or nxt in CONJUNCTIONS
                       or (nxt in _FOLLOW_PREPS and (_is_number_token(nxt2) or nxt2 in DETERMINERS or nxt == 'than' or nxt in _PARTICLES)))
        subject_ok = i > 0 and (prev in PRONOUNS or (prev.endswith('s') and not _NOT_PLURAL_SUBJECT_RE.search(prev) and i + 1 < len(toks)))
        # a past participle after "the", "our" or "a" describes a noun ("the agreed budget")
        if third_or_past and w.endswith('ed') and prev in NOUN_DETS:
            continue
        # "like" is as often a preposition ("brands like Lime"): only after people, with an object
        if base == 'like':
            if i > 0 and (prev in PRONOUNS or prev in PEOPLE or prev in SINGULAR_PRONOUNS) and follower_ok:
                return w
            continue
        if base in WEAK_VERBS:
            if i == 0:
                continue
            if third_or_past and w.endswith('ed'):
                if prev not in ('by', 'of', 'for', 'to', 'in', 'on', 'with', 'and'):
                    return w
                continue
            k = i - 1
            while k > 0 and toks[k] in ADVERBS:
                k -= 1
            subj = toks[k]
            plural = subj in PRONOUNS or subj in PEOPLE or (subj.endswith('s') and not _NOT_PLURAL_SUBJECT_RE.search(subj))
            object_next = (nxt in DETERMINERS or nxt in PRONOUNS or _is_number_token(nxt) or nxt.endswith('ly') or nxt in COMPARATIVES
                           or nxt in ('out', 'up', 'down', 'back', 'off', 'like'))
            prep_next = nxt in ('about', 'with', 'for', 'on', 'to', 'from', 'over', 'than', 'into', 'at', 'in', 'by', 'within', 'across',
                                'between', 'under', 'after', 'before', 'during', 'until')
            # a name after a verb written in lower case ("graduates leave London")
            name_next = (bool(_LOWER_START_RE.search(orig[i])) and i + 1 < len(orig)
                         and bool(_NAME_START_RE.search(orig[i + 1])))
            if third_or_past:
                # "it feels like a club", "the council backs the scheme", "the cafe runs at a loss", "cash runs out"
                if not w.endswith('s'):
                    continue
                single = subj in SINGULAR_PRONOUNS or (not plural and subj not in DETERMINERS)
                noun_phrase = subj in SINGULAR_PRONOUNS or (k > 0 and toks[k - 1] in NOUN_DETS)
                if single and (object_next or (noun_phrase and prep_next)):
                    return w
                continue
            # "students join for the socials", "prices look high", "young buyers trust reviews"
            if plural and (object_next or prep_next or name_next or base in LINKING or (nxt.endswith('s') and not nxt.endswith('ss'))):
                return w
            continue
        if base not in AMBIGUOUS:
            if i == 0 and not third_or_past:
                return w
            if i > 0:
                return w
            continue
        if i == 0 and not third_or_past and (nxt in DETERMINERS or nxt in PRONOUNS or nxt in ('in', 'on', 'with', 'now', 'first', 'early')):
            return w
        if i > 0 and (follower_ok or subject_ok):
            return w
    return ''


HEDGES = _set_of('might maybe perhaps possibly potentially arguably somewhat seemingly likely unlikely could')
VAGUE = _set_of(
    'significant significantly substantial substantially considerable considerably various several numerous '
    'robust leverage leveraging synergy synergies holistic best-in-class world-class game-changing cutting-edge seamless '
    'impactful')

AGENDA_RE = _rx(r"^(agenda|contents|table of contents|today'?s (agenda|discussion|session)|outline|structure|overview of (this|the|today'?s) (deck|presentation|session)|what we('ll| will) cover|plan for today|roadmap for today)\b", 'i')
CLOSE_RE = _rx(r"^(thank you|thanks|questions|q ?& ?a|any questions|contact( us| details)?|the end|appreciate your time)\b", 'i')
REFERENCES_RE = _rx(r'^(references|reference list|bibliography|works cited|sources)[:.]?$', 'i')
APPENDIX_RE = _rx(r'^(appendix|appendices|annex|annexes|backup|back-up|back up|supporting (analysis|material|slides|data)|additional (analysis|material|slides))\b|^(references|reference list|bibliography|works cited|sources)[:.]?$', 'i')
SUMMARY_RE = _rx(r'^(executive summary|exec\.? summary|summary|key (messages|findings|takeaways|points)|in brief|at a glance|the answer|bottom line|our answer|in short|overview and recommendation)\b|executive summary', 'i')
REC_RE = _rx(r'\b(recommend|recommends|recommended|recommendation|recommendations|we propose|proposal|should|must)\b', 'i')
NEXT_RE = _rx(r"^(next steps|roadmap|implementation( plan| roadmap)?|timeline|action plan|the ask|our ask|decisions? (needed|required|for today)|how we get there|what happens next|road ?map)\b|\bnext steps\b|\bwe ask\b|\bdecision needed\b", 'i')
DIVIDER_LAYOUT_RE = _rx(r'section|divider', 'i')
TITLE_LAYOUT_RE = _rx(r'^title slide$|^title$|cover', 'i')

# ----------------------------------------------------------------------
# Figures: find every number with its currency, scale and unit
# ----------------------------------------------------------------------
NUM_RE = _rx(
    r'(^|[^A-Za-z0-9_.\u00a3$\u20ac])((?:[\u00a3$\u20ac]|(?:GBP|USD|EUR|SGD|S\$)\s?)?)([+-]?)(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?'
    r'(?:\s?(k|m|mn|bn|b|tn|thousand|million|billion|trillion))?(?:\s?(%|pp|bps|x|percent|per cent|percentage points))?(?![A-Za-z0-9_])',
    'i')
SCALES = {'k': 1e3, 'thousand': 1e3, 'm': 1e6, 'mn': 1e6, 'million': 1e6, 'b': 1e9, 'bn': 1e9, 'billion': 1e9, 'tn': 1e12, 'trillion': 1e12}
CURRENCY = {'£': 'GBP', '$': 'USD', '€': 'EUR', 'gbp': 'GBP', 'usd': 'USD', 'eur': 'EUR', 'sgd': 'SGD', 's$': 'SGD'}
_WS_ALL_RE = _rx(r'\s')
_YEAR_RE = _rx(r'^(19|20)\d\d$')
_RANGE_GAP_RE = _rx(r'^\s*(-|to)\s*$', 'i')


def _pow10(n):
    v = 1.0
    for _ in range(n):
        v *= 10
    return v


# A day of the month ("31 January", "March 31,") is a date, not a figure. Month names need
# their capital ("30 may leave" is a figure), and a number before a noun stays a figure
# ("since January 30 volunteers").
_MONTHS_SRC = (r'(Jan(uary)?|Feb(ruary)?|Mar(ch)?|Apr(il)?|May|June?|July?|Aug(ust)?|Sept?(ember)?|Oct(ober)?|Nov(ember)?|Dec(ember)?'
               r'|JAN(UARY)?|FEB(RUARY)?|MAR(CH)?|APR(IL)?|MAY|JUNE?|JULY?|AUG(UST)?|SEPT?(EMBER)?|OCT(OBER)?|NOV(EMBER)?|DEC(EMBER)?)')
_DAY_THEN_MONTH_RE = _rx(r'^\s+(of\s+)?' + _MONTHS_SRC + r'\b')
_MONTH_THEN_DAY_RE = _rx(r'\b' + _MONTHS_SRC + r'\.?\s+$')
_THE_MONTH_RE = _rx(r'\b[Tt]he\s+' + _MONTHS_SRC + r'\.?\s+$')
_DATE_END_RE = _rx(r'^\s*($|[,.;:)!?]|\d{4}\b|(and|or|to|until|till|at|for|from|in|on|by|with|before|after)\b)')


def find_numbers(text):
    """Every figure in the text, with its value, unit, scale and rounding tolerance."""
    s = js_str(text) if _truthy(text) else ''
    out = []
    for m in NUM_RE.finditer(s):
        start = m.start() + len(m.group(1))
        cur = _WS_ALL_RE.sub('', m.group(2)).lower()
        digits, dec = m.group(4), m.group(5) or ''
        scale_word, unit_word = (m.group(6) or '').lower(), (m.group(7) or '').lower()
        value = float(digits.replace(',', '') + ('.' + dec if dec else ''))
        if m.group(3) == '-':
            value = -value
        scale = SCALES[scale_word] if scale_word else 1
        unit = 'num'
        if cur:
            unit = CURRENCY.get(cur) or 'GBP'
        elif unit_word in ('%', 'percent', 'per cent'):
            unit = 'pct'
        elif unit_word in ('pp', 'percentage points'):
            unit = 'pp'
        elif unit_word == 'bps':
            unit = 'bps'
        elif unit_word == 'x':
            unit = 'mult'
        plain = digits.replace(',', '')
        if unit == 'num' and not scale_word and not dec and ',' not in digits and _YEAR_RE.search(plain):
            unit = 'year'
        if (unit == 'num' and not scale_word and not dec and not unit_word and 1 <= value <= 31
                and (_DAY_THEN_MONTH_RE.search(s[m.end():m.end() + 16])
                     or (_MONTH_THEN_DAY_RE.search(s[max(0, start - 16):start])
                         and (_DATE_END_RE.search(s[m.end():m.end() + 16]) or _THE_MONTH_RE.search(s[max(0, start - 20):start]))))):
            continue
        if dec:
            tol = 0.5 / _pow10(len(dec))
        else:
            tz = len(plain) - len(plain.rstrip('0'))
            if tz >= len(plain):
                tz = 0
            tol = 0.5 * _pow10(tz) if (len(plain) >= 4 or (scale_word and len(plain) >= 3)) else 0.5
        out.append({
            'text': js_trim(s[start:m.end()]), 'start': start, 'end': m.end(),
            'value': value * scale, 'unit': unit, 'scale': scale, 'scaleWord': scale_word, 'decimals': len(dec), 'tol': tol * scale,
            'currencyText': js_trim(m.group(2)), 'range': False,
        })
    # "£3-4m", "10-15%" and "10 to 15%": the first figure takes the second's unit
    for a, b in zip(out, out[1:]):
        between = s[a['end']:b['start']]
        if _RANGE_GAP_RE.search(between) and (a['unit'] == 'num' or a['unit'] == b['unit'] or (a['unit'] != 'year' and b['unit'] == 'num')):
            if a['unit'] == 'num' and b['unit'] not in ('num', 'year'):
                a['unit'] = b['unit']
            if b['unit'] == 'num' and a['unit'] not in ('num', 'year'):
                b['unit'] = a['unit']
            if not a['scaleWord'] and b['scaleWord']:
                a['value'] *= b['scale']
                a['tol'] *= b['scale']
                a['scale'] = b['scale']
                a['scaleWord'] = b['scaleWord']
            a['range'] = b['range'] = True
    return out


ANCHOR_WORDS = (
    'market revenue revenues sales profit profits margin margins cost costs price prices user users customer customers '
    'subscriber subscribers member members student students rider riders store stores outlet outlets shop shops share churn growth cagr '
    'budget investment saving savings payback npv irr roi ebitda headcount staff employee employees attendance attendees ticket tickets '
    'sponsor sponsorship fee fees rent wage wages salary conversion retention demand volume orders visitor visitors downloads valuation '
    'funding loss losses breakeven capex opex tam sam som fleet bike bikes subscription subscriptions uplift penetration adoption '
    'hire grant grants donation donations deposit prize balance balances cash reserve reserves surplus deficit debt debts overdraft '
    'utilisation utilization occupancy footfall basket aov ltv cac arpu income spend spending turnover').split(' ')
ANCHORS = frozenset(stem(w) for w in ANCHOR_WORDS)
_SENTENCE_END_RE = _rx(r'[.!?;](\s|$)')


def figures_in(text, where):
    """Each figure with the metric it describes and any year beside it."""
    s = js_str(text) if _truthy(text) else ''
    nums = find_numbers(s)
    if not nums:
        return []
    toks = [(m.group(0), m.start(), m.end()) for m in _WORD_RE.finditer(s)]
    bounds = [m.start() for m in _SENTENCE_END_RE.finditer(s)]

    def sentence_of(pos):
        return bisect.bisect_left(bounds, pos)

    out, ctx_of = [], {}
    for idx, num in enumerate(nums):
        sent = sentence_of(num['start'])
        prev_end = nums[idx - 1]['end'] if idx > 0 else -1
        next_start = nums[idx + 1]['start'] if idx + 1 < len(nums) else len(s) + 1
        before = [t for t in toks if t[2] <= num['start'] and t[1] >= prev_end and sentence_of(t[1]) == sent]
        after = [t for t in toks if t[1] >= num['end'] and t[2] <= next_start and sentence_of(t[1]) == sent]
        anchor, anchor_word, best = '', '', 99
        for d, t in enumerate(reversed(before[-5:]), 1):
            st = stem(t[0])
            if st in ANCHORS and d < best:
                anchor, anchor_word, best = st, t[0].lower(), d
                break
        for d, t in enumerate(after[:5], 1):
            st = stem(t[0])
            if st in ANCHORS and d < best:
                anchor, anchor_word, best = st, t[0].lower(), d
                break
        years = [o['value'] for o in nums if o['unit'] == 'year' and sentence_of(o['start']) == sent]
        if sent not in ctx_of:
            # the sentence's words, to tell apart percentages of different things
            ctx_of[sent] = uniq([stem(t[0]) for t in toks
                                 if sentence_of(t[1]) == sent and t[0][0] not in '0123456789' and t[0].lower() not in STOP])
        out.append({
            'text': num['text'], 'value': num['value'], 'unit': num['unit'], 'tol': num['tol'], 'decimals': num['decimals'],
            'scaleWord': num['scaleWord'], 'range': num['range'], 'anchor': anchor, 'anchorWord': anchor_word,
            'years': years, 'ctx': list(ctx_of[sent]), 'where': where,
        })
    return out


def round_half_up(x):
    """Math.floor(x + 0.5)."""
    v = x + 0.5
    return v if v != v or v in (math.inf, -math.inf) else math.floor(v)


def fixed(x, d):
    """Round half up to d decimals and write them all out, like the JavaScript fixed()."""
    v = round_half_up(x * _pow10(d)) / _pow10(d)
    return js_num_str(v) if v != v or abs(v) >= 1e21 else '%.*f' % (d, v)


def fmt_pct(x):
    return re.sub(r'\.0\Z', '', fixed(x, 1 if abs(x) < 10 else 0), count=1) + '%'


def fmt_time(sec):
    s = max(0, round_half_up(sec))
    m, r = s // 60, s % 60
    return '%s:%s%s' % (m, '0' if r < 10 else '', r)


_AN_NUMBER_RE = re.compile(r'(8|1[18](?!\d))', re.ASCII)


def a_or_an(text):
    """The article for a number as spoken: "an 8 min slot", "an 11:00 slot", "a 10 min slot"."""
    return 'an' if _AN_NUMBER_RE.match(js_str(text)) else 'a'


def fmt_duration(sec):
    s = max(0, round_half_up(sec))
    m, r = s // 60, s % 60
    if not m:
        return '%s s' % r
    return '%s min %s s' % (m, r) if r else '%s min' % m


# ----------------------------------------------------------------------
# The checks
# ----------------------------------------------------------------------
CHECKS = {
    'missing-title': {'area': 'storyline', 'label': 'No title'},
    'label-title': {'area': 'storyline', 'label': 'Title is a label, not a point'},
    'question-title': {'area': 'storyline', 'label': 'Title asks instead of answers'},
    'long-title': {'area': 'storyline', 'label': 'Title runs past two lines'},
    'vague-title': {'area': 'storyline', 'label': 'Vague or hedged title'},
    'duplicate-title': {'area': 'storyline', 'label': 'Two slides make the same point'},
    'title-style': {'area': 'storyline', 'label': 'Titles mix styles'},
    'no-answer-first': {'area': 'storyline', 'label': 'The answer comes late'},
    'no-close': {'area': 'storyline', 'label': 'No next steps or ask at the end'},
    'agenda-mismatch': {'area': 'storyline', 'label': 'Agenda and sections disagree'},
    'summary-unbacked': {'area': 'storyline', 'label': 'Summary point no slide backs up'},
    'after-close': {'area': 'storyline', 'label': 'Content after the closing slide'},
    'guessed-title': {'area': 'storyline', 'label': 'Titles not in title boxes'},
    'placeholder': {'area': 'slide', 'label': 'Placeholder text left in'},
    'chart-claim': {'area': 'slide', 'label': 'Title and chart disagree'},
    'title-figure': {'area': 'slide', 'label': 'Title figure not shown on the slide'},
    'dense': {'area': 'slide', 'label': 'Too many words'},
    'no-source': {'area': 'slide', 'label': 'Figures with no source'},
    'long-bullet': {'area': 'slide', 'label': 'Bullets too long'},
    'deep-bullets': {'area': 'slide', 'label': 'Bullets nested three deep'},
    'small-text': {'area': 'slide', 'label': 'Text under 12 pt'},
    'figure-mismatch': {'area': 'numbers', 'label': 'Same figure, different numbers'},
    'shares-total': {'area': 'numbers', 'label': 'Shares do not add to 100%'},
    'currency-mix': {'area': 'numbers', 'label': 'Two currencies'},
    'scale-style': {'area': 'numbers', 'label': 'Millions or billions written different ways'},
    'acronym': {'area': 'numbers', 'label': 'Acronym never spelt out'},
    'spelling': {'area': 'numbers', 'label': 'Same word spelt two ways'},
    'over-time': {'area': 'timing', 'label': 'Runs over the slot'},
    'under-time': {'area': 'timing', 'label': 'Well under the slot'},
    'slide-hog': {'area': 'timing', 'label': 'One slide takes a big share of the time'},
    'notes-gap': {'area': 'timing', 'label': 'Some slides have no speaker notes'},
    'brief-missing': {'area': 'storyline', 'label': 'A question in the brief goes unanswered'},
    'brief-buried': {'area': 'storyline', 'label': 'An answer to the brief is buried'},
    'brief-number': {'area': 'storyline', 'label': 'The brief asks for a number the slide does not give'},
}
CHECK_ORDER = list(CHECKS)
SEV_RANK = {'high': 0, 'medium': 1, 'low': 2}
STRUCTURAL = frozenset(('title', 'agenda', 'divider', 'close', 'appendix', 'summary', 'nextsteps'))
CONTENTISH = frozenset(('content', 'recommendation', 'summary', 'nextsteps'))
_SPEAKER_SPLIT_RE = re.compile('[,\n]')


def settings_from(x=None):
    """Complete and clamp settings, as the JavaScript settingsFrom does."""
    s = dict(DEFAULTS)
    if isinstance(x, dict):
        for k in DEFAULTS:
            if x.get(k) is not None:
                s[k] = x[k]
    s['mode'] = 'read' if s['mode'] == 'read' else 'live'
    for key, lo, hi in (('minutes', 1, 240), ('wpm', 60, 260)):
        v = js_number(s[key])
        s[key] = _tidy(max(lo, min(hi, v if _truthy(v) else DEFAULTS[key])))
    sp = s['speakers']
    items = sp if isinstance(sp, (list, tuple)) else _SPEAKER_SPLIT_RE.split(js_str(sp) if _truthy(sp) else '')
    s['speakers'] = [v for v in (norm(i) for i in items) if v][:12]
    if s['appendixFrom'] not in ('auto', 'none'):
        a = js_parse_int(s['appendixFrom'])
        s['appendixFrom'] = 'auto' if a != a or a < 1 else a
    s['includeHidden'] = _truthy(s['includeHidden'])
    s['brief'] = _js_head('' if s['brief'] is None else js_str(s['brief']), 8000)
    return s


_WH_START_RE = _rx(r'^(what|how|who|why|where|when|which)\s', 'i')
_WH_POINT_RE = _rx(r'\b(is|are|was|were|will|would|should|must|can|could)\b', 'i')


def looks_like_point(title):
    w = count_words(title)
    if not w:
        return False
    t = norm(title)
    # "What we offer" names a topic; "Why Brighton is the best city" makes a point
    if _WH_START_RE.search(t) and ':' not in t and ',' not in t and not _WH_POINT_RE.search(' '.join(words(t)[2:])):
        return False
    if w >= 4 and verb_evidence(title):
        return True
    return w >= 6 and any(f['unit'] != 'year' for f in find_numbers(title))


def _slide_info(sl):
    body_paras = [p for p in sl['paras'] if p['kind'] in ('body', 'subtitle', 'smartart')]
    x = {
        'n': sl['n'], 'title': sl.get('title') or '', 'titleSource': sl.get('titleSource'), 'hidden': _truthy(sl.get('hidden')),
        'layout': sl.get('layout') or '', 'section': sl.get('section') or '', 'bodyParas': body_paras,
        'sources': [p for p in sl['paras'] if p['kind'] == 'source'], 'notes': sl.get('notes') or '',
        'words': 0, 'notesWords': count_words(sl.get('notes')), 'titleWords': count_words(sl.get('title')),
        'tables': len(sl['tables']), 'charts': sum(1 for c in sl['charts'] if c['type'] != 'planned'),
        'plannedCharts': sum(1 for c in sl['charts'] if c['type'] == 'planned'),
        'images': sl.get('images') or 0, 'smallText': sl.get('smallText') or 0, 'speaker': sl.get('speaker') or '',
        'ctrTitle': _truthy(sl.get('ctrTitle')),
        'figTitle': figures_in(sl.get('title'), 'title'), 'figBody': [], 'figNotes': figures_in(sl.get('notes'), 'notes'), 'figTables': [],
        'raw': sl,
    }
    for p in body_paras:
        x['words'] += count_words(p['text'])
    for p in sl['paras']:
        x['figBody'] += figures_in(p['text'], 'source' if p['kind'] in ('source', 'note') else 'body')
    for t in sl['tables']:
        for r in t['rows']:
            for c in r:
                x['figTables'] += figures_in(c, 'table')
    return x


def _mark_roles(deck, info, s):
    first_visible = next((i for i, x in enumerate(info) if not x['hidden']), -1)
    for i, x in enumerate(info):
        t = x['title']
        plain = not x['tables'] and not x['charts']
        if x['ctrTitle'] and i == first_visible:
            role = 'title'
        elif APPENDIX_RE.search(t):
            role = 'appendix'
        elif AGENDA_RE.search(t):
            role = 'agenda'
        elif CLOSE_RE.search(t):
            role = 'close'
        elif SUMMARY_RE.search(t):
            role = 'summary'
        elif i == first_visible and (TITLE_LAYOUT_RE.search(x['layout']) or (x['words'] <= 15 and plain and not looks_like_point(t))):
            role = 'title'
        elif DIVIDER_LAYOUT_RE.search(x['layout']) and x['words'] <= 20 and plain:
            role = 'divider'
        elif (deck.get('kind') == 'pptx' and x['words'] == 0 and plain and not x['images'] and 1 <= x['titleWords'] <= 6
              and not looks_like_point(t)):
            role = 'divider'
        elif deck.get('kind') != 'pptx' and x['words'] == 0 and x['section'] and norm(x['section']).lower() == norm(t).lower():
            role = 'divider'
        elif NEXT_RE.search(t):
            role = 'nextsteps'
        elif REC_RE.search(t):
            role = 'recommendation'
        else:
            role = 'content'
        x['role'] = role
    # A references slide is back matter, unless the talk carries on after it to its ending (a
    # recommendation, next steps or the closing slide): then it is a slide like any other.
    starts_at = next((a for a in range(1, len(info))
                      if (info[a]['role'] == 'appendix' and not REFERENCES_RE.search(info[a]['title']))
                      or (info[a]['section'] and APPENDIX_RE.search(info[a]['section']))), len(info))
    for i, x in enumerate(info):
        if x['role'] == 'appendix' and REFERENCES_RE.search(x['title']):
            if any(not info[j]['hidden'] and info[j]['role'] in ('close', 'recommendation', 'nextsteps', 'summary') for j in range(i + 1, starts_at)):
                x['role'] = 'content'
    start = -1
    if s['appendixFrom'] == 'auto':
        start = next((k for k in range(1, len(info))
                      if info[k]['role'] == 'appendix' or (info[k]['section'] and APPENDIX_RE.search(info[k]['section']))), -1)
    elif s['appendixFrom'] != 'none':
        start = next((j for j, x in enumerate(info) if x['n'] >= s['appendixFrom']), -1)
    for i, x in enumerate(info):
        x['inAppendix'] = start >= 0 and i >= start
        x['presented'] = (not x['hidden'] or s['includeHidden']) and not x['inAppendix']


DEFAULT_SECTION_RE = _rx(r'^(default section|untitled section|section \d+|)$', 'i')


def _build_sections(deck, info):
    sections, current = [], None
    use_named = deck.get('sectionSource') != 'none'
    for x in info:
        divides = x['role'] in ('divider', 'appendix')
        if use_named:
            name = x['section'] or ''
        elif divides:
            name = x['title']
        else:
            name = current['name'] if current else ''
        if current is None or current['name'] != name or (not use_named and divides):
            current = {'name': name, 'slides': [], 'fromDivider': not use_named and divides}
            sections.append(current)
        current['slides'].append(x['n'])
        x['sectionName'] = name
    return sections


def _title_key(t):
    return '-'.join(content_stems(t)[:8]) or 'blank'


def analyse(deck, settings_in=None, opts=None):
    """Review a deck: roles, verdicts, sections, issues, timing and the storyline.

    opts may carry 'newTitles' ({slide number: title}), which the brief check reads.
    """
    s = settings_from(settings_in)
    new_titles = opts['newTitles'] if isinstance(opts, dict) and _truthy(opts.get('newTitles')) else {}
    info = [_slide_info(sl) for sl in deck['slides']]
    _mark_roles(deck, info, s)
    sections = _build_sections(deck, info)
    by_n = {x['n']: x for x in info}
    issues, ids = [], set()
    # An issue id names its slide by the title's words, made unique with the slide number when
    # two slides share them or the title is blank
    key_count = {}
    for x in info:
        x['tkey'] = _title_key(x['title'])
        key_count[x['tkey']] = key_count.get(x['tkey'], 0) + 1
    for x in info:
        if x['tkey'] == 'blank' or key_count[x['tkey']] > 1:
            x['tkey'] = x['tkey'] + '@' + js_str(x['n'])

    def add(check, severity, slide, key, message, fix, slides=None, detail=None):
        iid = check + '|' + (by_n[slide]['tkey'] if slide else 'deck') + '|' + (key or '')
        if iid in ids:
            return
        ids.add(iid)
        issue = {
            'id': iid, 'check': check, 'area': CHECKS[check]['area'], 'label': CHECKS[check]['label'], 'severity': severity,
            'slide': slide or None, 'slides': slides if slides is not None else ([slide] if slide else []),
            'message': message, 'fix': fix or '',
        }
        if detail:
            issue['detail'] = detail
        issues.append(issue)

    presented = [x for x in info if x['presented']]
    flow = [x for x in presented if x['role'] not in ('title', 'agenda', 'divider', 'close', 'appendix')]

    _storyline_checks(deck, info, presented, flow, sections, s, add)
    brief = _brief_checks(deck, info, s, add, new_titles)
    _slide_checks(info, s, add)
    _number_checks(info, add)
    _term_checks(info, add)
    timing = _plan_timing(info, sections, s)
    _timing_checks(info, timing, s, add)

    issues.sort(key=lambda it: (SEV_RANK[it['severity']], it['slide'] or 0, CHECK_ORDER.index(it['check']), _u16key(it['id'])))
    counts = {'high': 0, 'medium': 0, 'low': 0}
    for it in issues:
        counts[it['severity']] += 1
    checked = [x for x in info if x['presented'] and x['role'] in ('content', 'recommendation')]
    read_across = ' '.join(x['title'] if _END_PUNCT_RE.search(x['title']) else x['title'] + '.' for x in flow if x['title'])
    verdict = 'not-yet' if counts['high'] else 'nearly' if counts['medium'] > 3 else 'ready'
    return {
        'app': APP_ID, 'settings': s, 'deckName': deck.get('name'), 'deckTitle': deck.get('title') or (info[0]['title'] if info else ''),
        'slides': [_public_info(x) for x in info], 'sections': sections, 'issues': issues, 'timing': timing,
        'storyline': {'readAcross': read_across, 'flow': [x['n'] for x in flow]},
        'figures': _figure_ledger(info),
        'brief': brief,
        'summary': {
            'slides': len(info), 'presented': len(presented),
            'appendix': sum(1 for x in info if x['inAppendix']), 'hidden': sum(1 for x in info if x['hidden']),
            'checkedTitles': len(checked), 'actionTitles': sum(1 for x in checked if x.get('verdict') == 'action'),
            'labelTitles': sum(1 for x in checked if x.get('verdict') == 'label'),
            'counts': counts, 'verdict': verdict,
        },
        'warnings': deck.get('warnings') or [],
    }


_END_PUNCT_RE = _rx(r'[.!?]$')


def _figure_ledger(info):
    """Every figure that is not a year, for the ledger of what each figure measures."""
    out = []
    for x in info:
        if x['hidden']:
            continue
        for f in x['figTitle'] + x['figBody'] + x['figTables']:
            if f['unit'] == 'year' or f['where'] == 'source':
                continue
            out.append({'n': x['n'], 'text': f['text'], 'value': f['value'], 'unit': f['unit'], 'anchor': f['anchor'],
                        'anchorWord': f['anchorWord'], 'where': f['where']})
    return out


def _public_info(x):
    return {
        'n': x['n'], 'title': x['title'], 'titleSource': x['titleSource'], 'role': x['role'], 'verdict': x.get('verdict') or 'structural',
        'verdictWhy': x.get('verdictWhy') or '', 'hidden': x['hidden'], 'inAppendix': x['inAppendix'], 'presented': x['presented'],
        'section': x.get('sectionName') or '', 'layout': x['layout'], 'words': x['words'], 'notesWords': x['notesWords'],
        'tables': x['tables'], 'charts': x['charts'], 'plannedCharts': x['plannedCharts'], 'images': x['images'], 'sources': len(x['sources']),
        'backed': _truthy(x.get('backed')), 'speaker': x['speaker'],
        'body': [{'text': p['text'], 'level': p['level']} for p in x['bodyParas']],
        'sourceText': [p['text'] for p in x['sources']], 'notes': x['notes'],
    }


_QUESTION_RE = _rx(r'\?\s*$')
_LETTERS_ONLY_RE = _rx(r'^[A-Za-z]+$')
_CAPS_ONLY_RE = _rx(r'^[A-Z]+$')
_CAP_START_RE = _rx(r'^[A-Z]')
_STOP_END_RE = _rx(r'\.$')
_AGENDA_NUMBER_RE = _rx(r'^\d+[.)]\s*')


def _storyline_checks(deck, info, presented, flow, sections, s, add):
    guessed = []
    for x in info:
        if x['titleSource'] == 'guessed':
            guessed.append(x['n'])
        if not x['presented'] or x['role'] in STRUCTURAL:
            x['verdict'] = 'appendix' if x['inAppendix'] else 'structural'
            continue
        t, n, tw = x['title'], x['n'], x['titleWords']
        if not t:
            x['verdict'], x['verdictWhy'] = 'missing', 'No title.'
            add('missing-title', 'high', n, '', 'Slide %s has no title, so it drops out of the storyline when the deck is read title by title.' % n,
                'Write the one sentence this slide proves, and put it in the title box.')
            continue
        if _QUESTION_RE.search(t):
            x['verdict'], x['verdictWhy'] = 'question', 'Asks a question.'
            add('question-title', 'low', n, '', 'The title asks "' + t + '" rather than giving the answer.',
                'Give the answer as the title and let the slide prove it. Keep questions for a hypothesis tree or a divider.')
        elif not looks_like_point(t):
            x['verdict'] = 'label'
            x['verdictWhy'] = ('Only %s%s: names a topic.' % (tw, ' word' if tw == 1 else ' words') if tw < 4
                               else 'No verb: names a topic rather than saying what about it.')
            add('label-title', 'medium', n, '', '"' + t + '" names a topic but does not say what about it. Read title by title, this slide adds nothing to the story.',
                'Rewrite it as a full sentence with the so-what, ideally with the number that proves it.')
        else:
            x['verdict'], x['verdictWhy'] = 'action', 'Makes a point.'
        if tw > 25:
            add('long-title', 'medium', n, '', 'The title is %s words long, which runs to three or more lines on most slides.' % tw,
                'Cut it to one sentence of 15 words or fewer; move the detail into the body.')
        elif tw > 15 or js_len(t) > 100:
            add('long-title', 'low', n, '', 'The title is %s words (%s characters), more than two lines on most slides.' % (tw, js_len(t)),
                'Aim for 15 words or fewer: one clear claim.')
        lw = [w.lower() for w in words(t)]
        hedges = uniq([w for w in lw if w in HEDGES])
        has_fig = any(f['unit'] != 'year' for f in x['figTitle'])
        vague = [] if has_fig else uniq([w for w in lw if w in VAGUE])
        if hedges or vague:
            bits = []
            if hedges:
                bits.append('hedges (' + ', '.join(hedges) + ')')
            if vague:
                bits.append('uses vague words with no number to back them (' + ', '.join(vague) + ')')
            if x['verdict'] == 'action':
                add('vague-title', 'low', n, '-'.join(hedges + vague), 'The title ' + ' and '.join(bits) + '.',
                    'Say how much or how sure: put the figure in, or commit to the claim.')
    if guessed:
        add('guessed-title', 'low', None, '', 'On ' + plural(len(guessed), 'slide') + ' (' + list_slides(guessed) + ') the title is ordinary text rather than a title box, so it was taken from the biggest text near the top.',
            "Put titles in the layout's title box: screen readers, PowerPoint's outline view and this tool all rely on it.", guessed)

    # Two slides making the same point
    titled = [x for x in flow if x['title'] and x['role'] in ('content', 'recommendation')]
    for i, xi in enumerate(titled):
        for xj in titled[i + 1:]:
            a, b = content_stems(xi['title']), content_stems(xj['title'])
            if len(uniq(a)) >= 3 and len(uniq(b)) >= 3 and jaccard(a, b) >= 0.8:
                add('duplicate-title', 'medium', xj['n'], js_str(xi['n']), 'Slides %s and %s have almost the same title, so the story repeats itself.' % (xi['n'], xj['n']),
                    'Merge them, or sharpen each title to the different thing it proves.', [xi['n'], xj['n']])

    # Title Case against sentence case, and full stops
    styles = {'title': [], 'sentence': []}
    stops = {'yes': [], 'no': []}
    for x in titled:
        if x['titleWords'] < 4:
            continue
        tc = lc = 0
        for k, w in enumerate(words(x['title'])):
            if k == 0 or len(w) < 4 or not _LETTERS_ONLY_RE.search(w) or _CAPS_ONLY_RE.search(w):
                continue
            if _CAP_START_RE.search(w):
                tc += 1
            else:
                lc += 1
        if tc + lc >= 2:
            if tc / (tc + lc) >= 0.7:
                styles['title'].append(x['n'])
            elif tc / (tc + lc) <= 0.3:
                styles['sentence'].append(x['n'])
        (stops['yes'] if _STOP_END_RE.search(x['title']) else stops['no']).append(x['n'])
    if len(styles['title']) >= 2 and len(styles['sentence']) >= 2:
        fewer = styles['title'] if len(styles['title']) <= len(styles['sentence']) else styles['sentence']
        add('title-style', 'low', None, 'case', 'Titles mix Title Case (' + plural(len(styles['title']), 'slide') + ') and sentence case (' + plural(len(styles['sentence']), 'slide') + ').',
            'Pick one. Sentence case reads faster for action titles. Odd ones out: ' + list_slides(fewer) + '.', fewer)
    if len(stops['yes']) >= 2 and len(stops['no']) >= 2:
        odd = stops['yes'] if len(stops['yes']) <= len(stops['no']) else stops['no']
        add('title-style', 'low', None, 'stops', 'Some titles end with a full stop (' + plural(len(stops['yes']), 'slide') + ') and some do not (' + plural(len(stops['no']), 'slide') + ').',
            'Choose one rule for the whole deck. Odd ones out: ' + list_slides(odd) + '.', odd)

    # Answer first, and a close
    if len(flow) >= 6:
        if not any(x['role'] in ('summary', 'recommendation') for x in flow[:3]):
            first_rec = next((x for x in flow if x['role'] in ('summary', 'recommendation')), None)
            if first_rec is not None:
                position = next(k for k, x in enumerate(flow) if x is first_rec)
                message = ('The recommendation first appears on slide %s, after %s. A reader who stops early never hears the answer.'
                           % (first_rec['n'], plural(position, 'content slide')))
            else:
                message = 'No slide gives the answer up front: there is no executive summary or recommendation slide.'
            add('no-answer-first', 'high', None, '', message,
                'Open with the answer: an executive summary or recommendation slide straight after the title, then the slides that prove it.')
        if not any(x['role'] in ('nextsteps', 'recommendation') for x in flow[-3:]):
            add('no-close', 'medium', None, '', 'The last content slides do not say what should happen next.', 'End with next steps or the decision you need, with owners and dates.')
    close_idx = next((k for k, x in enumerate(presented) if x['role'] == 'close'), -1)
    if close_idx >= 0:
        after = [x['n'] for x in presented[close_idx + 1:] if x['role'] not in ('close', 'appendix')]
        if after:
            add('after-close', 'low', None, '', plural(len(after), 'slide') + ' (' + list_slides(after) + ')'
                + (' comes after the closing slide but is not marked as an appendix, so it counts towards the time.' if len(after) == 1
                   else ' come after the closing slide but are not marked as an appendix, so they count towards the time.'),
                'Add an "Appendix" divider before ' + ('it' if len(after) == 1 else 'them') + ', or set where the appendix starts.', after)

    # Agenda against sections
    agenda = next((x for x in presented if x['role'] == 'agenda'), None)
    sec_names = [sc['name'] for sc in sections if agenda is not None and sc['slides'][0] > agenda['n']]
    sec_names = [nm for nm in sec_names if nm and not DEFAULT_SECTION_RE.search(nm) and not APPENDIX_RE.search(nm) and not CLOSE_RE.search(nm)]
    if agenda is not None and len(sec_names) < 2:
        listed = sum(1 for p in agenda['bodyParas'] if p['level'] == 0 and count_words(p['text']) >= 1)
        if listed >= 3:
            add('agenda-mismatch', 'low', agenda['n'], 'no-sections', 'The agenda lists %d parts, but the deck has %s to show where each part starts.'
                % (listed, 'only one section divider' if sec_names else 'no section dividers'),
                'Add a divider (or a PowerPoint section) for each agenda item, or drop the agenda.')
    if agenda is not None and len(sec_names) >= 2:
        items = [_AGENDA_NUMBER_RE.sub('', p['text'], count=1) for p in agenda['bodyParas'] if p['level'] == 0 and count_words(p['text']) >= 1]
        if len(items) >= 2:
            match_sec = []
            for it in items:
                best, best_score = -1, 0
                for k, nm in enumerate(sec_names):
                    sc = jaccard(content_stems(it), content_stems(nm))
                    li, ln = it.lower(), nm.lower()
                    if ln in li or li in ln:
                        sc = max(sc, 0.9)
                    if sc > best_score:
                        best_score, best = sc, k
                match_sec.append(best if best_score >= 0.5 else -1)
            missing_items = [it for k, it in enumerate(items) if match_sec[k] < 0]
            missing_secs = [nm for k, nm in enumerate(sec_names) if k not in match_sec]
            order = [k for k in match_sec if k >= 0]
            out_of_order = any(q > 0 and k < order[q - 1] for q, k in enumerate(order))
            if missing_items or missing_secs or out_of_order:
                parts = []
                if missing_items:
                    parts.append('on the agenda but with no section: ' + ', '.join(quote(v) for v in missing_items))
                if missing_secs:
                    parts.append('sections not on the agenda: ' + ', '.join(quote(v) for v in missing_secs))
                if out_of_order:
                    parts.append('the sections run in a different order from the agenda')
                add('agenda-mismatch', 'medium', agenda['n'], '', 'The agenda and the deck disagree: ' + '; '.join(parts) + '.',
                    'Make the agenda list exactly the sections, in order, using the same words as the dividers.')

    # Every executive summary point should be a later slide's title
    summary = next((x for x in presented if x['role'] == 'summary'), None)
    if summary is not None:
        later = [x for x in flow if x['n'] > summary['n'] and x['title'] and x['role'] != 'summary']
        # points are numbered as the reader counts them, short ones included
        tops = [p for p in summary['bodyParas'] if p['level'] == 0]
        for k, b in enumerate(tops):
            if count_words(b['text']) < 4:
                continue
            bs = uniq(content_stems(b['text']))
            bf = [f for f in figures_in(b['text'], 'body') if f['unit'] != 'year']
            best, best_score, best_shared = None, 0, 0
            for x in later:
                ts = set(content_stems(x['title']))
                shared = sum(1 for w in bs if w in ts)
                score = shared / len(bs) if bs else 0
                fig_match = any(g['unit'] == f['unit'] and abs(g['value'] - f['value']) <= max(g['tol'], f['tol'])
                                for f in bf for g in x['figTitle'])
                if fig_match:
                    score += 0.5
                if score > best_score:
                    best_score, best, best_shared = score, x, shared + (2 if fig_match else 0)
            if best is not None and best_score >= 0.4 and best_shared >= 2:
                best['backed'] = True
            else:
                add('summary-unbacked', 'medium', summary['n'], '-'.join(bs[:6]) or js_str(k),
                    'Executive summary point %s, "%s", is not the title of any later slide, so nothing in the deck visibly proves it.' % (k + 1, clip(b['text'], 90)),
                    'Give it a slide whose title makes the same claim, or cut it from the summary.')


# ----------------------------------------------------------------------
# Against the brief: every question the brief asks should have a slide
# whose title answers it
# ----------------------------------------------------------------------
_ASK_START_RE = _rx(r'^(recommend|assess|estimate|identify|propose|evaluate|outline|explain|describe|consider|advise|set out|analyse|analyze|determine|decide|calculate|suggest|develop|design|size|quantify|prioritise|prioritize|compare|plan|present|show)\b', 'i')
_ASK_BULLET_RE = _rx(r'^([-*+\u2022]|\(?\d+[.)]|\(?[a-h][.)])\s+', 'i')
_ASK_GENERIC = _set_of('what which how why when who whom should would could team please provide include presentation slide deck case '
                       'recommend recommendation main key need consider assess identify explain describe outline discuss give make firm company client also each any '
                       'answer question set out present show think best way now today currently')
_NUMBER_CUE_RE = _rx(r'\b(how (large|big|much|many|long)|size|sizing|estimate|forecast|cost|costs|price|pricing|charge|revenue|budget|payback|pay back|investment|invest|return|profit|margin|market share|break ?even|npv|roi)\b', 'i')
_ASK_Q_RE = _rx(r'[^?]*\?')
_ASK_LEAD_RE = _rx(r'^[,;:.\s]+')
_ASK_TAIL_RE = _rx(r'[.;:]+$')
_NL_RE = _rx(r'\r\n?')


def read_brief(text):
    """The questions and tasks in a pasted brief."""
    asks = []
    for line in _NL_RE.sub('\n', '' if text is None else str(text)).split('\n'):
        raw = norm(line)
        if not raw:
            continue
        bullet = bool(_ASK_BULLET_RE.search(raw))
        t = _ASK_BULLET_RE.sub('', raw, count=1)
        if '?' in t:
            for q in _ASK_Q_RE.findall(t):
                q = norm(_ASK_LEAD_RE.sub('', q, count=1))
                if count_words(q) >= 3:
                    asks.append(q)
            continue
        if (bullet or _ASK_START_RE.search(t)) and count_words(t) >= 4:
            asks.append(_ASK_TAIL_RE.sub('', t, count=1))
    return asks[:20]


def quote_list(ws):
    """"a", "a" and "b", "a", "b" and "c"."""
    q = ['"' + w + '"' for w in ws]
    return ''.join(q) if len(q) < 2 else ', '.join(q[:-1]) + ' and ' + q[-1]


def _brief_checks(deck, info, s, add, new_titles):
    asks = read_brief(s['brief'])
    if not asks:
        return {'asks': []}
    cands = [x for x in info if (x['presented'] or x['inAppendix']) and not x['hidden'] and x['role'] in CONTENTISH]
    sets = []
    for x in cands:
        nt = norm(_new_title(new_titles, x['n']))
        t = set(content_stems(nt or x['title']))
        body = [p['text'] for p in x['raw']['paras']]
        for tb in x['raw']['tables']:
            for r in tb['rows']:
                body += r
        for c in x['raw']['charts']:
            body.append(c['title'])
            body += [se['name'] for se in c['series']]
        b = set(content_stems(' '.join(body)))
        title_figs = figures_in(nt, 'title') if nt else x['figTitle']
        figs = len([f for f in title_figs + x['figBody'] + x['figTables'] if f['unit'] != 'year']) + x['charts']
        sets.append({'x': x, 't': t, 'b': b, 'figs': figs})
    df = {}
    for st in sets:
        for w in st['t'] | st['b']:
            df[w] = df.get(w, 0) + 1
    # a word on most slides (usually the company's name) says nothing about where an answer is
    common = {w for w, k in df.items() if len(sets) >= 3 and k * 5 >= len(sets) * 3}
    out = []
    for qi, q in enumerate(asks):
        stems = [w for w in uniq(content_stems(q)) if w not in _ASK_GENERIC and w not in common]
        if not stems:
            continue
        best, best_score, best_t, best_all = None, 0, 0, 0
        for st in sets:
            t_shared = all_ = 0
            score = 0
            for w in stems:
                if w in st['t']:
                    t_shared += 1
                    all_ += 1
                    score += 2 / df[w]
                elif w in st['b']:
                    all_ += 1
                    score += 1 / df[w]
            if st['x']['inAppendix']:
                score = score / 2
            if score > best_score:
                best, best_score, best_t, best_all = st, score, t_shared, all_
        # the question's own words that the nearest slide shares, as the brief wrote them
        said = {}
        for w in words(q):
            lw = w.lower()
            if lw in STOP or lw[0] in '0123456789' or len(lw) < 2:
                continue
            said.setdefault(stem(lw), w)
        shared = [said.get(w, w) for w in stems if w in best['t'] or w in best['b']] if best else []
        n, status = len(stems), 'missing'
        if best and not best['x']['inAppendix'] and best_t * 2 >= n:
            status = 'answered'
        elif best and (best_all * 2 >= n or (best_t > 0 and best_all * 3 >= n)):
            status = 'buried'
        needs_number = bool(_NUMBER_CUE_RE.search(q))
        has_number = best['figs'] > 0 if best else False
        out.append({'text': q, 'status': status, 'slide': None if status == 'missing' else best['x']['n'], 'near': best['x']['n'] if best else None,
                    'nearWords': shared, 'needsNumber': needs_number, 'hasNumber': has_number, 'appendix': bool(best and best['x']['inAppendix'])})
        key = '-'.join(stems[:6]) or str(qi)
        if status == 'missing':
            add('brief-missing', 'high', None, key, 'The brief asks "' + clip(q, 120) + '", but no slide answers it'
                + (' (slide %s mentions %s).' % (best['x']['n'], quote_list(shared)) if best
                   else ': no slide uses its words. If one answers it in other words, mark this Fine as it is.'),
                'Add a slide whose title gives the answer, or say on the summary slide why it is out of scope.')
        elif status == 'buried':
            n = best['x']['n']
            add('brief-buried', 'medium', n, key, 'The brief asks "' + clip(q, 120) + '". Slide ' + str(n)
                + (' answers it, but only in the appendix.' if best['x']['inAppendix'] else ' touches on it only in its body, so a reader skimming the titles never sees the answer.'),
                'Give the answer its own title, for example on slide ' + str(n) + '.')
        if status != 'missing' and needs_number and not has_number:
            n = best['x']['n']
            add('brief-number', 'medium', n, key, 'The brief asks "' + clip(q, 120) + '", which needs a figure, but slide ' + str(n) + ' gives none.',
                'Put the number on the slide, with how it was worked out and its source.')
    return {'asks': out}


def plural(n, w):
    return '%s %s%s' % (n, w, '' if n == 1 else 's')


def quote(s):
    return '"' + s + '"'


_CLIP_TAIL_RE = _rx(r'\s+\S*$')


def clip(s, n):
    s = js_str(s)
    return s if js_len(s) <= n else _CLIP_TAIL_RE.sub('', _js_head(s, n - 3), count=1) + '...'


def list_slides(ns):
    """Slide numbers as "1-3, 5, 7, 8"."""
    a, out, i = sorted(ns), [], 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and a[j + 1] == a[j] + 1:
            j += 1
        out.append(js_str(a[i]) + '-' + js_str(a[j]) if j - i >= 2 else js_str(a[i]) + ', ' + js_str(a[j]) if j > i else js_str(a[i]))
        i = j + 1
    return ', '.join(out)


PLACEHOLDER_RE = _rx(r'\b(lorem ipsum|click to (add|edit)[a-z ]*|insert (text|chart|graph|image|picture|logo|number|figure|name|date|title) ?(here)?|placeholder|to be confirmed|to be decided|tbc|tbd)\b|\[(insert|add|tbc|tbd|xx|todo|to do)[^\]]*\]|\?{2,}|(^|[^A-Za-z])(xx+|XX+)([^A-Za-z]|$)', 'i')
GROWTH_UP = _rx(r'\b(grow|grows|grew|grown|growing|growth|rise|rises|rose|risen|rising|increase|increases|increased|increasing|up|climb|climbs|climbed|jump|jumps|jumped|surge|surges|surged|soar|soars|soared|gain|gains|gained|expand|expands|expanded|doubl\w*|tripl\w*)\b', 'i')
GROWTH_DOWN = _rx(r'\b(fall|falls|fell|fallen|falling|decline|declines|declined|declining|drop|drops|dropped|down|shrink|shrinks|shrank|shrunk|slump|slumps|slumped|halv\w*|reduce|reduces|reduced|cut|cuts|lower)\b', 'i')
_PLACEHOLDER_TRIM_RE = _rx(r'^[^A-Za-z?\[]+|[^A-Za-z?\]]+$')
_SOURCES_WORD_RE = _rx(r'\bsources?\b', 'i')


def _chart_series_change(series):
    pts = [(i, v) for i, v in enumerate(series['vals']) if v is not None and v == v]
    if len(pts) < 2 or pts[0][1] == 0:
        return None
    first, last = pts[0], pts[-1]
    steps = last[0] - first[0]
    ratio = last[1] / first[1]
    return {
        'change': (ratio - 1) * 100, 'cagr': (math.pow(ratio, 1 / steps) - 1) * 100 if steps > 0 and ratio > 0 else None,
        'ratio': ratio, 'from': _cat(series, first[0]), 'to': _cat(series, last[0]), 'first': first[1], 'last': last[1],
        'prev': pts[-2][1] if len(pts) > 2 else None, 'steps': steps,
    }


def _cat(series, i):
    return series['cats'][i] if i < len(series['cats']) and series['cats'][i] else ''


def _slide_checks(info, s, add):
    for x in info:
        if x['hidden'] and not s['includeHidden']:
            continue
        sl, n = x['raw'], x['n']
        # Placeholder text anywhere a reader will see it
        seen = [x['title']] + [p['text'] for p in sl['paras']]
        for t in sl['tables']:
            for r in t['rows']:
                seen += r
        for text in seen:
            m = PLACEHOLDER_RE.search(text)
            if m:
                found = norm(_PLACEHOLDER_TRIM_RE.sub('', m.group(0)))
                add('placeholder', 'high', n, found.lower(), 'Slide %s still has placeholder text: "%s" in "%s".' % (n, found, clip(text, 80)),
                    'Fill in the real figure or wording, or delete it.')
                break
        if x['role'] in STRUCTURAL and x['role'] not in ('summary', 'nextsteps', 'appendix'):
            continue
        if x['role'] == 'appendix':
            continue
        live = s['mode'] == 'live'
        if x['presented']:
            limit = 75 if live else 170
            if x['words'] > limit:
                add('dense', 'medium' if x['words'] > limit * 1.6 else 'low', n, '',
                    'Slide %s has %s words of body text%s (the guide for a %s deck is about %s).'
                    % (n, x['words'], ', a lot to read while someone is talking' if live else '', 'presented' if live else 'read', limit),
                    'Keep the claim and two or three supporting points; move the rest to the notes or the appendix.' if live
                    else 'Cut repetition and split it across two slides if it makes two points.')
            bullet_limit = 30 if live else 45
            long_ones = [p for p in x['bodyParas'] if count_words(p['text']) > bullet_limit]
            if long_ones:
                add('long-bullet', 'low', n, '', '%s on slide %s%s past %s words, e.g. "%s".'
                    % (plural(len(long_ones), 'bullet'), n, ' runs' if len(long_ones) == 1 else ' run', bullet_limit, clip(long_ones[0]['text'], 70)),
                    'Make each bullet one idea in one line; lead with the point.')
            if any(p['level'] >= 2 for p in x['bodyParas']):
                add('deep-bullets', 'low', n, '', 'Slide %s has bullets three levels deep, which reads as an essay rather than a slide.' % n,
                    'Flatten to two levels, or turn the sub-points into a table.')
            if live and x['smallText'] > 0:
                add('small-text', 'low', n, '', '%s of body text on slide %s%s set below 12 pt, too small to read from the back of a room.'
                    % (plural(x['smallText'], 'line'), n, ' is' if x['smallText'] == 1 else ' are'),
                    'Use 14 pt or more for anything the audience must read, or move it to the notes.')
        # Figures need a source
        table_figs = sum(1 for f in x['figTables'] if f['unit'] != 'year')
        body_figs = sum(1 for f in x['figBody'] if f['unit'] != 'year' and f['where'] == 'body')
        has_source = len(x['sources']) > 0 or bool(_SOURCES_WORD_RE.search(x['notes'])) or x['role'] == 'summary' or x['inAppendix']
        if not has_source and (x['charts'] > 0 or table_figs >= 2):
            shown = ('a chart' if x['charts'] == 1 else '%s charts' % x['charts']) if x['charts'] else 'a table of figures'
            add('no-source', 'medium', n, '', 'Slide %s shows %s with no source line.' % (n, shown),
                'Add "Source: ..." under the exhibit: where the data came from and when.')
        elif not has_source and body_figs >= 3 and x['role'] not in ('recommendation', 'nextsteps'):
            add('no-source', 'low', n, '', 'Slide %s quotes %s figures but says nowhere where they come from.' % (n, body_figs),
                'Add a source line, even if it is "Team analysis of the 2026 survey".')
        # The title and the chart should tell the same story
        claim = _chart_check(x)
        if claim is not None:
            x['chartClaim'] = True
            add('chart-claim', 'high', n, claim['key'], claim['message'], claim['fix'])

    # Figures in a title should be visible on the slide
    everywhere = [(f, x['n']) for x in info if x['role'] != 'summary' for f in x['figBody'] + x['figTables']]
    in_summary = [(f, x['n']) for x in info if x['role'] == 'summary' for f in x['figBody'] + x['figTables']]
    for x in info:
        if not x['presented'] or x['role'] in STRUCTURAL:
            continue
        for f in x['figTitle']:
            if x.get('chartClaim') and f['unit'] in ('pct', 'mult'):
                continue
            if f['unit'] in ('year', 'bps', 'pp'):
                continue
            if f['unit'] == 'num' and not f['scaleWord'] and abs(f['value']) <= 12 and not f['decimals']:
                continue
            if _figure_on_slide(f, x):
                continue
            elsewhere = [en for g, en in everywhere if en != x['n'] and _same_figure(f, g)]
            if elsewhere:
                add('title-figure', 'low', x['n'], f['text'], 'The title figure %s is not on slide %s itself; it appears on %s%s.'
                    % (f['text'], x['n'], 'slide ' if len(elsewhere) == 1 else 'slides ', list_slides(uniq(elsewhere))),
                    'Show it on this slide too (a callout or the chart label), so the title is proved where it is claimed.')
            else:
                summary_only = any(en != x['n'] and _same_figure(f, g) for g, en in in_summary)
                add('title-figure', 'low' if f['unit'] == 'num' and not f['scaleWord'] else 'medium', x['n'], f['text'], 'The title figure ' + _fig_word(f, x['title'])
                    + (' appears only in the executive summary: no slide shows where it comes from.' if summary_only
                       else ' cannot be traced: it is not in the body, a table, a chart or the notes of any slide.'),
                    'Show where it comes from: put the number and its source on the slide.')


def _fig_word(f, title):
    """A plain number with the word after it in the title ("14 months"), so the message reads."""
    if f['unit'] != 'num' or f['scaleWord']:
        return f['text']
    i = title.find(f['text'])
    if i < 0:
        return f['text']
    m = re.match("[ \u00a0]+([A-Za-z][A-Za-z'-]*)", title[i + len(f['text']):])
    return f['text'] + ' ' + m.group(1) if m and m.group(1).lower() not in STOP else f['text']


def _same_figure(a, b):
    if a['unit'] != b['unit']:
        return False
    return abs(a['value'] - b['value']) <= max(a['tol'], b['tol']) + 1e-9 * abs(b['value'])


def _figure_on_slide(f, x):
    for g in x['figBody'] + x['figTables'] + x['figNotes']:
        if g['unit'] == f['unit'] or g['unit'] == 'num' or f['unit'] == 'num':
            if abs(g['value'] - f['value']) <= max(g['tol'], f['tol']) + 1e-9 * abs(f['value']):
                return True
            if g['unit'] == 'num' and f['unit'] not in ('pct', 'pp'):
                for sc in (1e3, 1e6, 1e9):
                    if abs(g['value'] * sc - f['value']) <= f['tol'] + 1e-9 * abs(f['value']):
                        return True
    for chart in x['raw']['charts']:
        for ser in chart['series']:
            for cat in ser['cats']:
                if any(cf['unit'] != 'year' and _same_figure(f, cf) for cf in find_numbers(cat)):
                    return True
            for val in ser['vals']:
                if val is None:
                    continue
                cands = [val, val * 100] if f['unit'] in ('pct', 'pp') else [val, val * 1e3, val * 1e6, val * 1e9]
                if any(abs(c - f['value']) <= f['tol'] + 1e-9 * abs(f['value']) for c in cands):
                    return True
            if f['unit'] == 'pct':
                ch = _chart_series_change(ser)
                if ch:
                    ch['series'] = ser['name']
                    if _pct_fits(f, ch, x['title']):
                        return True
    return False


_DOUBLE_RE = _rx(r'\bdoubl', 'i')
_TRIPLE_RE = _rx(r'\btripl', 'i')
_HALVE_RE = _rx(r'\bhalv', 'i')
_DIRECTION_FIX = 'Check which way the data goes, and that the chart shows the series the title talks about.'


def _yearly(change):
    # categories that are consecutive years, so the average step is a yearly rate
    a, b = str(change['from']).strip(), str(change['to']).strip()
    return bool(re.match(r'^[0-9]{4}$', a)) and bool(re.match(r'^[0-9]{4}$', b)) and int(b) - int(a) == change['steps']


def _chart_check(x):
    t = x['title']
    if not t or not x['raw']['charts']:
        return None
    up, down = bool(GROWTH_UP.search(t)), bool(GROWTH_DOWN.search(t))
    if not up and not down:
        return None
    pcts = [f for f in x['figTitle'] if f['unit'] == 'pct']
    mult = 2 if _DOUBLE_RE.search(t) else 3 if _TRIPLE_RE.search(t) else 0.5 if _HALVE_RE.search(t) else 0
    # every line and bar series on the slide; the ones the title names are the ones it talks about
    in_title = set(content_stems(t))
    all_ = []
    for ch in x['raw']['charts']:
        if ch['type'] in ('pie', 'doughnut', 'planned'):
            continue
        for ser in ch['series']:
            cc = _chart_series_change(ser)
            if not cc:
                continue
            cc['series'] = ser['name']
            cc['named'] = any(w in in_title for w in content_stems(ser['name'] or ''))
            all_.append(cc)
    if not all_:
        return None
    named = [c for c in all_ if c['named']]
    cands = named or all_
    change = cands[0]
    span = ' from ' + change['from'] + ' to ' + change['to'] if change['from'] and change['to'] else ''
    base = ("the chart's " + ('"' + change['series'] + '" ' if change['series'] else '') + 'figures '
            + ('rise ' if change['change'] >= 0 else 'fall ') + fmt_pct(abs(change['change'])) + span)
    actual = base + (' (' + fmt_pct(abs(change['cagr'])) + (' a year' if _yearly(change) else ' a period') + ' on average)'
                     if change['cagr'] is not None and change['steps'] > 1 else '')
    # the way it moves is wrong only when no series the title could mean goes that way
    if up and not down and all(c['change'] < 0 for c in cands):
        return {'key': 'direction', 'message': 'The title says up, but ' + actual + '.', 'fix': _DIRECTION_FIX}
    if down and not up and not mult and all(c['change'] > 0 for c in cands):
        return {'key': 'direction', 'message': 'The title says down, but ' + actual + '.', 'fix': _DIRECTION_FIX}
    if mult:
        if any(abs(c['ratio'] - mult) / mult <= 0.1 for c in cands):
            return None
        said = 'doubled' if mult == 2 else 'tripled' if mult == 3 else 'halved'
        return {'key': 'mult', 'message': 'The title says ' + said + ', but ' + base + ' (' + fixed(change['ratio'], 2) + ' times).',
                'fix': 'Use the multiple the chart shows, or check the data.'}
    if not pcts:
        return None
    for f in pcts:
        if any(_pct_fits(f, c, t) for c in cands):
            return None
    return {'key': pcts[0]['text'], 'message': 'The title says ' + pcts[0]['text'] + ', but ' + actual + '.',
            'fix': 'Make the title and the chart agree: fix the figure, say whether it is total or yearly growth (or percentage points), or chart the series the title means.'}


def _pct_fits(f, c, title):
    """A title percentage agrees with a series when it is the total or average change; the latest
    step, when the title names the latest period ("grew 25% in 2026"); for a chart of percentages,
    the change in points; or the level the title says the series moved to or from ("rose to
    81%", "from 12% to 18%", "reaching 64%")."""
    v, tol = abs(f['value']), f['tol'] + 0.5

    def near(w):
        return abs(v - w) <= tol or abs(v - w * 100) <= tol
    if abs(v - abs(c['change'])) <= tol:
        return True
    if c['cagr'] is not None and abs(v - abs(c['cagr'])) <= tol:
        return True
    if (c['prev'] is not None and c['prev'] != 0 and _names_period(title, c['to'])
            and abs(v - abs((c['last'] / c['prev'] - 1) * 100)) <= tol):
        return True
    # a chart of percentages: "up 3%" may mean three points
    if _is_pct_series(c) and near(abs(c['last'] - c['first'])):
        return True
    level = _says_level(f, title)
    return near(c['first']) if level == 'from' else near(c['last']) if level == 'to' else False


_PCT_SERIES_RE = _rx(r'%|\bper ?cent', 'i')


def _is_pct_series(c):
    return bool(_PCT_SERIES_RE.search(c.get('series') or '')) or (0 <= c['first'] <= 1 and 0 <= c['last'] <= 1)


# "to 81%", "to a record 34%", "reaching 64%", "now 81%" (the end); "from 12%" (the start)
_LEVEL_BEFORE_RE = _rx(r'\b(from|to|at|reach|reaches|reached|reaching|now|hit|hits|hitting)\s+((a|an|the)\s+)?((record|new|high|low|nearly'
                       r'|almost|about|around|over|under|just|roughly|some|only|below|above|more than|less than|fewer than)\s+){0,2}$', 'i')


def _says_level(f, title):
    t = js_str(title or '')
    i = t.find(f['text'])
    if i < 0:
        return ''
    m = _LEVEL_BEFORE_RE.search(t[max(0, i - 40):i])
    return ('from' if m.group(1).lower() == 'from' else 'to') if m else ''


def _names_period(title, cat):
    w = norm(js_str(cat or '')).lower()
    return bool(w) and (' ' + w + ' ') in (' ' + ' '.join(words(title or '')).lower() + ' ')


def _flatten(lists):
    return [v for sub in lists for v in sub]


def _add_left(vals):
    """Add left to right, as Array.prototype.reduce does (sum() compensates)."""
    total = 0
    for v in vals:
        total += v
    return total


_PCT_CELL_RE = _rx(r'^[+-]?\d+(\.\d+)?\s?%$')
_TOTAL_ROW_RE = _rx(r'total|all', 'i')
_PCT_STRIP_RE = _rx(r'[%\s+]')
_CURRENCY_UNIT_RE = _rx(r'^(GBP|USD|EUR|SGD)$')
_MILLION_RE = _rx(r'^(m|mn|million)$')
_BILLION_RE = _rx(r'^(b|bn|billion)$')
CURRENCY_NAMES = {'GBP': 'pounds', 'USD': 'dollars', 'EUR': 'euros', 'SGD': 'Singapore dollars'}


def _number_checks(info, add):
    # The same metric quoted with different values on different slides
    groups = {}
    for x in info:
        if x['hidden']:
            continue
        for f in x['figTitle'] + x['figBody']:
            if not f['anchor'] or f['range'] or f['unit'] in ('year', 'bps') or f['where'] == 'source':
                continue
            if f['unit'] == 'num' and not f['scaleWord'] and abs(f['value']) < 100:
                continue
            groups.setdefault(f['anchor'] + '|' + f['unit'], []).append((f, x['n']))
    for key in sorted(groups, key=_u16key):
        items = sorted(groups[key], key=lambda it: (it[0]['value'], it[1]))
        clusters = []
        for it in items:
            if clusters and _same_figure(clusters[-1][0][0], it[0]):
                clusters[-1].append(it)
            else:
                clusters.append([it])
        if len(clusters) < 2:
            continue
        pairs = []
        for i, a_items in enumerate(clusters):
            for j in range(i + 1, len(clusters)):
                b_items = clusters[j]
                lo, hi = abs(a_items[0][0]['value']), abs(b_items[0][0]['value'])
                if min(lo, hi) == 0 or max(lo, hi) / min(lo, hi) > 1.5:
                    continue
                clash = any(an != bn and not (af['years'] and bf['years'] and not any(y in bf['years'] for y in af['years']))
                            and not (af['unit'] == 'pct' and jaccard(af['ctx'], bf['ctx']) < 0.34)
                            for af, an in a_items for bf, bn in b_items)
                if clash:
                    pairs.append([i, j])
        if not pairs:
            continue
        involved = uniq(_flatten(pairs))
        parts = []
        for ci in involved:
            ns = uniq([n for _, n in clusters[ci]])
            parts.append(clusters[ci][0][0]['text'] + ' (' + ('slide ' if len(ns) == 1 else 'slides ') + list_slides(ns) + ')')
        slides = sorted(uniq(_flatten([n for _, n in clusters[ci]] for ci in involved)))
        in_title = any(f['where'] == 'title' for ci in involved for f, _ in clusters[ci])
        word = clusters[involved[0]][0][0]['anchorWord'] or key.split('|')[0]
        detail = {'key': key, 'metric': word, 'values': [
            {'text': clusters[ci][0][0]['text'], 'slides': sorted(uniq([n for _, n in clusters[ci]]))} for ci in involved]}
        add('figure-mismatch', 'high' if in_title else 'medium', None, key, 'The ' + word + ' figure changes across the deck: ' + ', '.join(parts) + '.',
            'Decide which is right and use it everywhere; if they are different measures (a different year or scope), say so in the wording.', slides, detail)

    # Shares that should add to 100%
    for x in info:
        if x['hidden']:
            continue
        for ch in x['raw']['charts']:
            if ch['type'] not in ('pie', 'doughnut'):
                continue
            for ser in ch['series']:
                vals = [v for v in ser['vals'] if v is not None]
                if len(vals) < 2 or any(v < 0 for v in vals):
                    continue
                total = _add_left(vals)
                as_pct = total if 85 <= total <= 115 else total * 100 if 0.85 <= total <= 1.15 else None
                if as_pct is not None and abs(as_pct - 100) > 1.5:
                    add('shares-total', 'medium', x['n'], 'chart-' + (ser['name'] or ''), 'The slices of the pie chart on slide %s add up to %s, not 100%%.' % (x['n'], fmt_pct(as_pct)),
                        'Check for a missing "Other" slice or a typo in one share.')
        for ti, t in enumerate(x['raw']['tables']):
            width = 0
            for r in t['rows']:
                width = max(width, len(r))
            for c in range(width):
                vals = []
                for r in t['rows']:
                    cell_text = norm((r[c] if c < len(r) else '') or '')
                    if not _PCT_CELL_RE.search(cell_text):
                        continue
                    if _TOTAL_ROW_RE.search((r[0] if r else '') or '') and c > 0:
                        continue
                    vals.append(float(_PCT_STRIP_RE.sub('', cell_text)))
                if len(vals) < 3:
                    continue
                total = _add_left(vals)
                if 85 <= total <= 115 and abs(total - 100) > 1.5:
                    first_row = t['rows'][0] if t['rows'] else []
                    head = norm((first_row[c] if c < len(first_row) else '') or '')
                    add('shares-total', 'medium', x['n'], 'table-%s-%s' % (ti, c), 'The percentages in the %s on slide %s add up to %s, not 100%%.'
                        % ('"' + head + '" column' if head else 'table', x['n'], fmt_pct(total)),
                        'Check for a missing row or a typo; if rounding, say "may not add to 100% due to rounding".')

    # Two currencies, and millions written different ways
    currencies, scales = {}, {'million': {}, 'billion': {}}
    for x in info:
        if x['hidden']:
            continue
        for f in x['figTitle'] + x['figBody'] + x['figTables']:
            if _CURRENCY_UNIT_RE.search(f['unit']):
                currencies.setdefault(f['unit'], []).append(x['n'])
            if _MILLION_RE.search(f['scaleWord']):
                scales['million'].setdefault(f['scaleWord'], []).append(x['n'])
            if _BILLION_RE.search(f['scaleWord']):
                scales['billion'].setdefault(f['scaleWord'], []).append(x['n'])
    cur = sorted(currencies, key=_u16key)
    if len(cur) >= 2:
        named = [CURRENCY_NAMES[c] + ' (' + ('slide ' if len(uniq(currencies[c])) == 1 else 'slides ') + list_slides(uniq(currencies[c])) + ')' for c in cur]
        add('currency-mix', 'low', None, '-'.join(cur), 'Figures are in ' + ' and '.join(named) + '.',
            'Use one currency, or label the conversion and rate where you switch.', uniq(_flatten(currencies[c] for c in cur)))
    for kind in ('million', 'billion'):
        forms = sorted(scales[kind], key=_u16key)
        if len(forms) >= 2:
            add('scale-style', 'low', None, kind, kind[0].upper() + kind[1:] + 's are written as ' + ', '.join('"' + f + '" (' + list_slides(uniq(scales[kind][f])) + ')' for f in forms) + '.',
                'Pick one style (for example "m" and "bn") and use it on every slide.', uniq(_flatten(scales[kind][f] for f in forms)))


KNOWN_ACRONYMS = _set_of(
    'UK US USA EU UN AI ML CEO CFO COO CTO CMO CIO HR IT PR OK TV PC PDF FAQ KPI KPIS ROI GDP VAT NHS BBC CV MBA PHD '
    'Q1 Q2 Q3 Q4 H1 H2 FY YOY YTD MOM B2B B2C SME SMES API APIS SAAS CRM ERP ESG CO2 NPV IRR EBITDA P&L Q&A AM PM GMT BST UTC USD GBP EUR SGD '
    'ID URL SMS GPS LED UX UI MVP PLC LTD INC NGO GCSE A-LEVEL UCAS LLM LLMS GPT NB PS AKA ETC TBC TBD DIY CEOS II III IV VI VII VIII IX XI XII')
_DEFINED_RE = _rx(r'\(([A-Z][A-Za-z0-9&]{1,6})\)|\b([A-Z][A-Z0-9&]{1,6})s?\s*(?:\(|:|=|\s-\s)\s*[A-Za-z]')
_ACRONYM_RE = _rx(r'(^|[^A-Za-z0-9&])([A-Z][A-Z0-9&]{1,5})(s?)(?![A-Za-z0-9&])')
_TRAILING_S_RE = _rx(r'S$')
_NOT_LETTER_RE = re.compile('[^A-Za-z]')
_NOT_CAPITAL_RE = re.compile('[^A-Z]')
_TWO_CAPS_RE = _rx(r'[A-Z].*[A-Z]')
_LETTER_DIGITS_RE = _rx(r'^[A-Z]\d+$')
# a module or course code such as MN2031, not an acronym
_COURSE_CODE_RE = _rx(r'^[A-Z]+\d{2,}$')
_XS_RE = _rx(r'^X+$')
_YZ_RE = _rx(r'yz(e|ed|es|ing)$')
_IZ_RE = _rx(r'iz(e|ed|es|ing|ation|ations)$')
_OUR_RE = _rx(r'(colo|behavio|favo|labo|neighbo|hono|harbo)r')
_RE_RE = _rx(r'(cent|met|theat|fib)er(s?)$')
_INNER_CAP_RE = _rx(r'[A-Z]')
_ALL_CAPS_WORD_RE = _rx(r'^[A-Z0-9&-]+$')
_ISE_RE = _rx(r'is(e|ed|es|ing|ation)')


def _term_checks(info, add):
    defined, uses, all_text = set(), {}, []
    for x in info:
        if x['hidden']:
            continue
        texts = [x['title']] + [p['text'] for p in x['raw']['paras']]
        for t in x['raw']['tables']:
            for r in t['rows']:
                texts += r
        all_text += [(t, x['n'], False) for t in texts]
        if x['notes']:
            all_text.append((x['notes'], x['n'], True))
    for t, n, is_notes in all_text:
        for m in _DEFINED_RE.finditer(t):
            defined.add(_TRAILING_S_RE.sub('', (m.group(1) or m.group(2)).upper(), count=1))
        if is_notes:
            continue
        letters, upper = _NOT_LETTER_RE.sub('', t), _NOT_CAPITAL_RE.sub('', t)
        if len(letters) >= 12 and len(upper) / len(letters) > 0.6:
            continue
        for m in _ACRONYM_RE.finditer(t):
            a = m.group(2)
            if not _TWO_CAPS_RE.search(a) or _LETTER_DIGITS_RE.search(a) or _COURSE_CODE_RE.search(a) or _XS_RE.search(a):
                continue
            if a in KNOWN_ACRONYMS or a + m.group(3).upper() in KNOWN_ACRONYMS:
                continue
            uses.setdefault(a, []).append(n)
    for a in sorted(uses, key=_u16key):
        if a in defined or _TRAILING_S_RE.sub('', a, count=1) in defined:
            continue
        ns = sorted(uniq(uses[a]))
        add('acronym', 'low', None, a, '"' + a + '" is used on ' + ('slide ' if len(ns) == 1 else 'slides ') + list_slides(ns) + ' but never spelt out.',
            'Spell it out the first time it appears, with the short form in brackets after it, or add a glossary to the appendix.', ns)

    # The same word spelt two ways (e-bike and ebike, organisation and organization)
    forms = {}
    for t, n, is_notes in all_text:
        if is_notes:
            continue
        for w in words(t):
            if len(w) < 4 or w[0] in '0123456789':
                continue
            low = w.lower()
            key = _YZ_RE.sub(r'ys\1', low.replace('-', ''), count=1)
            key = _IZ_RE.sub(r'is\1', key, count=1)
            key = _OUR_RE.sub(r'\1ur', key, count=1)
            key = _RE_RE.sub(r'\1re\2', key, count=1)
            surface = w if _INNER_CAP_RE.search(w[1:]) and not _ALL_CAPS_WORD_RE.search(w) else low
            forms.setdefault(key, {}).setdefault(surface, []).append(n)
    for key in sorted(forms, key=_u16key):
        f = forms[key]
        variants = sorted(f, key=_u16key)
        if len(variants) < 2:
            continue
        case_only = len(uniq([v.lower() for v in variants])) == 1
        if case_only and all(not _INNER_CAP_RE.search(v[1:]) for v in variants):
            continue
        ns = sorted(uniq(_flatten(f[v] for v in variants)))
        add('spelling', 'low', None, key, 'Spelt ' + ' and '.join('"' + v + '" (' + list_slides(uniq(f[v])) + ')' for v in variants) + '.',
            'Choose one spelling and use it throughout' + ('; British English uses -ise.' if _ISE_RE.search(key) else '.'), ns)


# ----------------------------------------------------------------------
# Timing: how long each slide takes, who speaks when, what to cut
# ----------------------------------------------------------------------
ROLE_SECONDS = {'title': 20, 'agenda': 25, 'divider': 8, 'summary': 60, 'recommendation': 50, 'nextsteps': 30, 'close': 10, 'content': 40}


def _slide_seconds(x, s):
    if not x['presented']:
        return 0
    if x['notesWords'] >= 15:
        from_notes = round_half_up(x['notesWords'] / s['wpm'] * 60) + 5
        return max(20, from_notes) if x['role'] in CONTENTISH else from_notes
    base = ROLE_SECONDS.get(x['role'], 40)
    return round_half_up(min(240, base + x['words'] * 0.3 + 15 * (x['charts'] + x['tables'] + x['plannedCharts'])))


def _plan_timing(info, sections, s):
    section_start = {sc['slides'][0] for sc in sections}
    rows = []
    for x in info:
        x['secs'] = _slide_seconds(x, s)
        if x['presented']:
            rows.append({'n': x['n'], 'title': x['title'], 'role': x['role'], 'secs': x['secs'], 'fromNotes': x['notesWords'] >= 15,
                         'sectionStart': x['n'] in section_start, 'section': x.get('sectionName') or ''})
    total = _add_left(r['secs'] for r in rows)
    limit = s['minutes'] * 60
    cuts = []
    if total > limit * 1.05:
        cand = sorted((x for x in info if x['presented'] and x['role'] == 'content'),
                      key=lambda x: (1 if x.get('verdict') == 'action' else 0, 1 if x.get('backed') else 0, -x['secs'], x['n']))
        over = total - limit
        for x in cand:
            if over <= 0:
                break
            cuts.append({'n': x['n'], 'secs': x['secs'], 'title': x['title']})
            over -= x['secs']
    from_deck = not s['speakers'] and any(x['presented'] and x['speaker'] for x in info)
    speakers = _speakers_from_deck(rows, info) if from_deck else _split_speakers(rows, s['speakers'])
    clock = 0
    for r in rows:
        r['start'] = clock
        clock += r['secs']
    return {'rows': rows, 'total': total, 'limit': limit, 'over': total - limit, 'cuts': cuts, 'speakers': speakers,
            'speakersFromDeck': from_deck, 'fromNotes': sum(1 for r in rows if r['fromNotes'])}


def _has_section_breaks(rows):
    """A deck with section breaks after its first slide, where a handover can fall."""
    return any(r['sectionStart'] for r in rows[1:])


def _speakers_from_deck(rows, info):
    """The Speaker column of a ghost-deck CSV, used when no presenters are set: a blank carries
    on the name before it, and anyone who speaks twice is counted once with both parts."""
    by_n = {x['n']: x['speaker'] for x in info if x['speaker']}
    cur = next((by_n[r['n']] for r in rows if r['n'] in by_n), '')
    sections, out, idx = _has_section_breaks(rows), [], {}
    for j, r in enumerate(rows):
        name = by_n.get(r['n'], cur)
        handover = j > 0 and name != cur
        cur = name
        r['speaker'] = name
        if name not in idx:
            idx[name] = len(out)
            out.append({'name': name, 'slides': [], 'secs': 0, 'handoverMidSection': False})
        sp = out[idx[name]]
        sp['slides'].append(r['n'])
        sp['secs'] += r['secs']
        if handover and sections and not r['sectionStart']:
            sp['handoverMidSection'] = True
    return out


def _split_speakers(rows, names):
    """Split the slides into one run per speaker, as even as possible, preferring section breaks."""
    k = min(len(names), len(rows))
    if k <= 1:
        only = {'name': names[0] if names else '', 'slides': [r['n'] for r in rows], 'secs': _add_left(r['secs'] for r in rows)}
        for r in rows:
            r['speaker'] = only['name']
        return [only] if names else []
    n = len(rows)
    pre = [0]
    for r in rows:
        pre.append(pre[-1] + r['secs'])
    # handing over at a section break is worth up to 20 s of imbalance, when there are sections
    sections = _has_section_breaks(rows)
    pen = 20 if sections else 0
    dp = [dict() for _ in range(k + 1)]
    choice = [dict() for _ in range(k + 1)]
    for i in range(1, n + 1):
        dp[1][i] = pre[i]
    for j in range(2, k + 1):
        for i in range(j, n + 1):
            best, best_p = math.inf, -1
            for p in range(j - 1, i):
                if p not in dp[j - 1]:
                    continue
                load = max(dp[j - 1][p], pre[i] - pre[p]) + (0 if rows[p]['sectionStart'] else pen)
                if load < best:
                    best, best_p = load, p
            dp[j][i], choice[j][i] = best, best_p
    cuts_at, at = [], n
    for j in range(k, 1, -1):
        at = choice[j][at]
        cuts_at.insert(0, at)
    bounds = [0] + cuts_at + [n]
    out = []
    for q in range(k):
        part = rows[bounds[q]:bounds[q + 1]]
        for r in part:
            r['speaker'] = names[q]
        out.append({'name': names[q], 'slides': [r['n'] for r in part], 'secs': pre[bounds[q + 1]] - pre[bounds[q]],
                    'handoverMidSection': sections and q > 0 and not rows[bounds[q]]['sectionStart']})
    return out


def _timing_checks(info, timing, s, add):
    if s['mode'] != 'live':
        return
    limit = timing['limit']
    if not timing['rows']:
        return
    if timing['total'] > limit * 1.05:
        cuts = timing['cuts']
        add('over-time', 'high', None, '', 'At the pace estimated, the deck takes about %s for %s %s slot: %s over.'
            % (fmt_duration(timing['total']), a_or_an(fmt_duration(limit)), fmt_duration(limit), fmt_duration(timing['total'] - limit)),
            ('Move ' + ('slide ' if len(cuts) == 1 else 'slides ') + list_slides([c['n'] for c in cuts]) + ' to the appendix (titles that make no point go first, then slides the executive summary does not lean on), or cut words from the notes.')
            if cuts else 'Cut words from the notes or move detail to the appendix.')
    elif timing['total'] < limit * 0.6 and limit >= 300:
        add('under-time', 'low', None, '', 'The deck takes about %s of %s %s slot, leaving a lot of time unused.'
            % (fmt_duration(timing['total']), a_or_an(fmt_duration(limit)), fmt_duration(limit)),
            'Fine if you want long questions; otherwise add the evidence a sceptic would ask for.')
    for r in timing['rows']:
        if r['secs'] > max(90, limit * 0.2) and r['role'] != 'title':
            add('slide-hog', 'low', r['n'], '', 'Slide %s takes about %s, %s of the slot.' % (r['n'], fmt_duration(r['secs']), fmt_pct(r['secs'] / limit * 100)),
                'Split it into two slides with one point each, or trim the notes.')
    content = [x for x in info if x['presented'] and x['role'] in CONTENTISH]
    with_notes = [x for x in content if x['notesWords'] > 0]
    if len(content) >= 4 and len(with_notes) >= len(content) * 0.4 and len(with_notes) < len(content):
        missing = [x['n'] for x in content if x['notesWords'] == 0]
        add('notes-gap', 'low', None, '', plural(len(missing), 'content slide') + ' (' + list_slides(missing) + ')' + (' has' if len(missing) == 1 else ' have')
            + ' no speaker notes, while the rest do, so whoever presents them is improvising and their timing is a guess.',
            'Write a few lines of notes for each, even just the three things to say.', missing)


# ----------------------------------------------------------------------
# Help rewriting a label into a point, from the slide's own words
# ----------------------------------------------------------------------
_LINE_END_PUNCT_RE = _rx(r'[.;:]+$')
_FOLLOWING_WORDS_RE = _rx(r'^\s+([^\s,.;:()]+)(?:\s+([^\s,.;:()]+))?')


def title_help(deck, n):
    """Lines from slide n that already make a point, and the figures it quotes."""
    sl = None
    for x in deck['slides']:
        if x['n'] == n:
            sl = x
    if sl is None:
        return {'lines': [], 'figures': []}
    lines = [{'text': _LINE_END_PUNCT_RE.sub('', p['text'], count=1), 'figures': sum(1 for f in find_numbers(p['text']) if f['unit'] != 'year')}
             for p in sl['paras']
             if p['kind'] in ('body', 'smartart') and 5 <= count_words(p['text']) <= 24 and looks_like_point(p['text'])]
    lines.sort(key=lambda ln: (-ln['figures'], count_words(ln['text'])))
    # each figure with the words that follow it, as written ("18% of subscribers")
    figures = []
    for p in sl['paras']:
        if p['kind'] in ('source', 'note'):
            continue
        for f in find_numbers(p['text']):
            if f['unit'] == 'year' or f['range']:
                continue
            nxt = _FOLLOWING_WORDS_RE.search(p['text'][f['end']:])
            tail = ''
            if nxt:
                w1, w2 = nxt.group(1), nxt.group(2) or ''
                stop2 = not w2 or w2.lower() in STOP or w2[0] in '0123456789'
                if w1.lower() in ('of', 'per', 'a', 'an'):
                    tail = '' if stop2 else ' ' + w1 + ' ' + w2
                elif w1.lower() not in STOP and w1[0] not in '0123456789':
                    tail = ' ' + w1 + ('' if stop2 else ' ' + w2)
            phrase = norm(f['text'] + tail)
            if phrase not in figures:
                figures.append(phrase)
    return {'lines': [ln['text'] for ln in lines[:3]], 'figures': figures[:6]}


# ----------------------------------------------------------------------
# Outputs
# ----------------------------------------------------------------------
_FORMULA_RE = _rx(r'^[=+@]')
_DASH_TEXT_RE = _rx(r'^-[^0-9]')
_CSV_QUOTE_RE = re.compile('[",\r\n]')


def csv_cell(v):
    s = '' if v is None else js_str(v)
    if _FORMULA_RE.search(s) or _DASH_TEXT_RE.search(s):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if _CSV_QUOTE_RE.search(s) else s


def csv_line(cells):
    return ','.join(csv_cell(c) for c in cells)


STATUS_LABEL = {'open': 'Open', 'fixed': 'Fixed', 'fine': 'Fine as it is'}
AREA_LABEL = {'storyline': 'Storyline', 'slide': 'Slide', 'numbers': 'Numbers and words', 'timing': 'Timing'}
SEV_LABEL = {'high': 'Fix first', 'medium': 'Fix', 'low': 'Consider'}


def _mark_of(marks, iid):
    m = marks.get(iid) if isinstance(marks, dict) else None
    m = m if isinstance(m, dict) else {}
    return {'status': m['status'] if m.get('status') in STATUS_LABEL else 'open',
            'note': js_str(m['note']) if _truthy(m.get('note')) else ''}


def issues_csv(analysis, marks=None):
    lines = [csv_line(['Slide', 'Priority', 'Area', 'Check', 'Issue', 'Suggested fix', 'Status', 'Note'])]
    for it in analysis['issues']:
        m = _mark_of(marks, it['id'])
        where = it['slide'] if it['slide'] else (list_slides(it['slides']) if it['slides'] else 'Whole deck')
        lines.append(csv_line([where, SEV_LABEL[it['severity']], AREA_LABEL[it['area']], it['label'], it['message'], it['fix'],
                               STATUS_LABEL[m['status']], m['note']]))
    return '\r\n'.join(lines) + '\r\n'


def _new_title(new_titles, n):
    """newTitles[n], where JavaScript reads keys 3 and "3" as the same."""
    if not isinstance(new_titles, dict):
        return None
    return new_titles[n] if n in new_titles else new_titles.get(js_str(n))


def _clean_new_title(new_titles, n):
    v = _new_title(new_titles, n)
    return norm(v) if _truthy(v) else ''


def _slides_by_n(analysis):
    """Slides by their number; numbers can skip when a slide's file is missing."""
    by_n = {}
    for s in analysis['slides']:
        by_n.setdefault(s['n'], s)
    return by_n


def effective_title(analysis, new_titles, n):
    t = _clean_new_title(new_titles, n)
    if t:
        return t
    x = next((s for s in analysis['slides'] if s['n'] == n), None)
    return x['title'] if x is not None else ''


VERDICT_NOTE = {'label': 'label, not a point', 'question': 'question, not an answer', 'missing': 'no title'}


def _with_stop(t):
    return t if _END_PUNCT_RE.search(t) else t + '.'


def points_with_new_titles(analysis, new_titles=None):
    """Content titles that make a point once the rewritten titles are counted."""
    k = 0
    for x in analysis['slides']:
        if not x['presented'] or x['role'] not in ('content', 'recommendation'):
            continue
        nt = norm(_new_title(new_titles, x['n']))
        if (looks_like_point(nt) if nt else x['verdict'] == 'action'):
            k += 1
    return k


def storyline_markdown(analysis, new_titles=None):
    out = ['# ' + js_str(analysis['deckTitle'] or analysis['deckName']) + ': storyline', '']
    sm = analysis['summary']
    by_n = _slides_by_n(analysis)
    out.append('Read title by title: %s of %s content titles make a point. %s slides presented%s.'
               % (points_with_new_titles(analysis, new_titles), sm['checkedTitles'], sm['presented'], ', %s in the appendix' % sm['appendix'] if sm['appendix'] else ''))
    for sc in analysis['sections']:
        shown = [n for n in sc['slides'] if n in by_n and not by_n[n]['hidden']]
        if not shown:
            continue
        out += ['', '## ' + (sc['name'] or 'Opening'), '']
        for n in shown:
            x = by_n[n]
            nt = _clean_new_title(new_titles, n)
            line = js_str(n) + '. ' + (nt or x['title'] or '(no title)')
            if not nt and x['verdict'] in VERDICT_NOTE:
                line += ' _(' + VERDICT_NOTE[x['verdict']] + ')_'
            if nt:
                line += ' _(was: ' + (x['title'] or 'no title') + ')_'
            if x['inAppendix']:
                line += ' _(appendix)_'
            out.append(line)
    out += ['', '## Read across', '']
    titles = (effective_title(analysis, new_titles, n) for n in analysis['storyline']['flow'])
    out.append(' '.join(_with_stop(t) for t in titles if t))
    return '\n'.join(out) + '\n'


_FINAL_STOP_RE = _rx(r'[.]$')


def _one_stop(t):
    return _FINAL_STOP_RE.sub('', t, count=1) + '.'


_NEXT_PREFIX_RE = _rx(r'^next steps?\s*[:\-]\s*', 'i')


def exec_summary(analysis, new_titles=None):
    """A draft executive summary from the titles that make a point."""
    recs, points, nxt = [], [], []
    by_n = _slides_by_n(analysis)
    for x in [by_n[n] for n in analysis['storyline']['flow']]:
        t = effective_title(analysis, new_titles, x['n'])
        if not t:
            continue
        is_point = looks_like_point(t) if _truthy(_new_title(new_titles, x['n'])) else x['verdict'] == 'action'
        if x['role'] == 'recommendation' and is_point:
            recs.append(t)
        elif x['role'] == 'nextsteps':
            nxt.append(t)
        elif x['role'] == 'content' and is_point:
            points.append(t)
    lines = []
    if recs:
        lines.append(_one_stop(recs[0]))
    lines += ['- ' + _one_stop(p) for p in points]
    lines += ['- ' + _one_stop(r) for r in recs[1:]]
    pointed = [t for t in nxt if looks_like_point(t)]
    if pointed:
        lines.append('Next: ' + _one_stop(_NEXT_PREFIX_RE.sub('', pointed[0], count=1)))
    return '\n'.join(lines) + '\n' if lines else ''


def run_sheet_csv(analysis, new_titles=None):
    lines = [csv_line(['Start', 'Slide', 'Title', 'Speaker', 'Seconds', 'Ends at', 'Timed from'])]
    for r in analysis['timing']['rows']:
        lines.append(csv_line([fmt_time(r['start']), r['n'], effective_title(analysis, new_titles, r['n']), r.get('speaker') or '', r['secs'], fmt_time(r['start'] + r['secs']),
                               'Speaker notes' if r['fromNotes'] else 'Estimate']))
    return '\r\n'.join(lines) + '\r\n'


def title_changes(analysis, new_titles=None):
    out, by_n = [], _slides_by_n(analysis)
    numbers = [_tidy(js_number(k)) for k in js_keys(new_titles or {})]
    for n in sorted(v for v in numbers if v == v):
        nt = norm(_new_title(new_titles, n))
        x = by_n.get(n)
        if not nt or x is None or nt == x['title']:
            continue
        out.append('Slide %s\n  was: %s\n  now: %s' % (js_str(n), x['title'] or '(no title)', nt))
    return '\n\n'.join(out) + ('\n' if out else '')


_UTF16_DECLARATION_RE = _rx(r'''^(\s*<\?xml[^>]*?\bencoding\s*=\s*["'])utf-16(?:le|be)?(["'])''', 'i')


def retitle_pptx(data, deck, new_titles):
    """Write the new titles into a copy of the .pptx; every other part keeps its content."""
    z = read_zip(data)
    by_part, skipped, changed = {}, [], []
    for sl in deck['slides']:
        nt = _clean_new_title(new_titles, sl['n'])
        if not nt or nt == sl['title']:
            continue
        edit = sl.get('titleEdit')
        if not edit or edit['part'] not in z['byName']:
            skipped.append(sl['n'])
            continue
        by_part.setdefault(edit['part'], []).append({'edit': edit, 'title': nt, 'n': sl['n']})
    replaced = {}
    for part, edits in by_part.items():
        src = decode_text(zip_data(z, part))
        for e in sorted(edits, key=lambda e: -e['edit']['from']):
            p = (e['edit']['prefix'] or 'a') + ':'
            rpr = e['edit']['rPr'] or '<' + p + 'rPr lang="en-GB" dirty="0"/>'
            xml = ('<' + p + 'p>' + (e['edit']['pPr'] or '') + '<' + p + 'r>' + rpr + '<' + p + 't>' + escape_xml(e['title'])
                   + '</' + p + 't></' + p + 'r></' + p + 'p>')
            src = src[:e['edit']['from']] + xml + src[e['edit']['to']:]
            changed.append(e['n'])
        # The part is written back as UTF-8, so its declaration must say so
        src = _UTF16_DECLARATION_RE.sub(r'\g<1>UTF-8\g<2>', src, count=1)
        replaced[part] = _encode_utf8(src)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zw:
        for en in z['entries']:
            body = replaced[en['name']] if en['name'] in replaced else _entry_data(z, en)
            zw.writestr(zipfile.ZipInfo(en['name'], date_time=(1980, 1, 1, 0, 0, 0)), body, zipfile.ZIP_DEFLATED)
    return {'bytes': out.getvalue(), 'changed': sorted(changed), 'skipped': skipped}


# ----------------------------------------------------------------------
# The review as PowerPoint comments: each open issue becomes a comment on
# its slide, by an author called "Ghost deck review"
# ----------------------------------------------------------------------
REL_BASE = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
CT_BASE = 'application/vnd.openxmlformats-officedocument.presentationml.'
NS_P = 'http://schemas.openxmlformats.org/presentationml/2006/main'
COMMENT_AUTHOR = 'Ghost deck review'
_REL_ID_RE = _rx(r'Id="([^"]*)"')
_COMMENTS_TYPE_RE = _rx(r'/comments$')
_COMMENT_PART_RE = _rx(r'^ppt/comments/comment\d+\.xml$')


def comment_plan(deck, analysis, marks):
    """[{n, texts}] in slide order: the open issues for each slide."""
    visible = [sl for sl in deck['slides'] if not sl['hidden']]
    first = visible[0]['n'] if visible else (deck['slides'][0]['n'] if deck['slides'] else None)
    known = {sl['n'] for sl in deck['slides']}
    per, order = {}, []
    for it in analysis['issues']:
        if _mark_of(marks, it['id'])['status'] != 'open':
            continue
        targets = [it['slide']] if it['slide'] else (it['slides'] if it['slides'] else [first])
        text = SEV_LABEL[it['severity']] + ': ' + it['label'] + '. ' + it['message'] + (' Fix: ' + it['fix'] if it['fix'] else '')
        for n in targets:
            if n is None or n not in known:
                continue
            if n not in per:
                per[n] = []
                order.append(n)
            per[n].append(text)
    return [{'n': n, 'texts': per[n]} for n in sorted(order)]


def _rels_path_of(part):
    return _dir_of(part) + '_rels/' + part[len(_dir_of(part)):] + '.rels'


def _rel_target(from_part, to_part):
    a = [x for x in _dir_of(from_part).split('/') if x]
    b = to_part.split('/')
    i = 0
    while i < len(a) and i < len(b) - 1 and a[i] == b[i]:
        i += 1
    return '/'.join(['..'] * (len(a) - i) + b[i:])


def _fresh_rel_id(src):
    used = set(_REL_ID_RE.findall(src))
    k = 1
    while 'rIdGd%d' % k in used:
        k += 1
    return 'rIdGd%d' % k


def _add_rel(src, rid, rtype, target):
    rel = '<Relationship Id="%s" Type="%s%s" Target="%s"/>' % (rid, REL_BASE, rtype, escape_xml(target))
    at = src.rfind('</Relationships>')
    return src if at < 0 else src[:at] + rel + src[at:]


def _add_override(src, part, ctype):
    if 'PartName="/' + part + '"' in src:
        return src
    at = src.rfind('</Types>')
    return src[:at] + '<Override PartName="/%s" ContentType="%s%s"/>' % (escape_xml(part), CT_BASE, ctype) + src[at:]


def export_pptx(data, deck, analysis, opts=None):
    """A copy of the .pptx with new titles and, optionally, the open issues as comments."""
    opts = opts or {}
    titled = {'changed': [], 'skipped': []}
    b = data
    if opts.get('newTitles'):
        titled = retitle_pptx(data, deck, opts['newTitles'])
        b = titled['bytes']
    if not opts.get('comments'):
        return {'bytes': b, 'changed': titled['changed'], 'skipped': titled['skipped'], 'commented': [], 'comments': 0}
    z = read_zip(b)
    plan = comment_plan(deck, analysis, opts.get('marks') or {})
    when = opts.get('when') or '2026-01-01T00:00:00.000'
    changed, added = {}, []

    def text(name):
        return changed[name] if name in changed else decode_text(zip_data(z, name))

    def put(name, src):
        if name not in z['byName'] and name not in changed:
            added.append(name)
        changed[name] = src

    ct = text('[Content_Types].xml')
    authors_part, author_id, next_idx = 'ppt/commentAuthors.xml', 0, 1
    pres_rels = 'ppt/_rels/presentation.xml.rels'
    if authors_part in z['byName']:
        authors_src = text(authors_part)
        max_id, mine = -1, None
        for a in find_all(parse_xml(authors_src), 'cmAuthor'):
            aid = js_parse_int(a.attrs.get('id'))
            if not (isinstance(aid, float) and math.isnan(aid)) and aid > max_id:
                max_id = aid
            if a.attrs.get('name') == COMMENT_AUTHOR and mine is None:
                mine = a
        if mine is not None:
            aid, last = js_parse_int(mine.attrs.get('id')), js_parse_int(mine.attrs.get('lastIdx'))
            author_id = 0 if isinstance(aid, float) else aid
            next_idx = (0 if isinstance(last, float) else last) + 1
        else:
            author_id = max_id + 1
            close = authors_src.rfind('</')
            authors_src = (authors_src[:close] + '<p:cmAuthor xmlns:p="%s" id="%d" name="%s" initials="GD" lastIdx="0" clrIdx="%d"/>'
                           % (NS_P, author_id, COMMENT_AUTHOR, author_id) + authors_src[close:])
    else:
        authors_src = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:cmAuthorLst xmlns:p="%s"><p:cmAuthor id="0" name="%s" '
                       'initials="GD" lastIdx="0" clrIdx="0"/></p:cmAuthorLst>' % (NS_P, COMMENT_AUTHOR))
        pr = text(pres_rels)
        put(pres_rels, _add_rel(pr, _fresh_rel_id(pr), 'commentAuthors', 'commentAuthors.xml'))
        ct = _add_override(ct, authors_part, 'commentAuthors+xml')
    count, commented = 0, []
    used = {e['name'] for e in z['entries']}
    by_n = {sl['n']: sl for sl in deck['slides']}
    for p in plan:
        sl = by_n.get(p['n'])
        if sl is None or not sl.get('part') or sl['part'] not in z['byName']:
            continue
        cms = ''
        for j, t in enumerate(p['texts']):
            cms += ('<p:cm authorId="%d" dt="%s" idx="%d"><p:pos x="%d" y="%d"/><p:text>%s</p:text></p:cm>'
                    % (author_id, escape_xml(when), next_idx, 10 + 6 * j, 10 + 96 * j, escape_xml(t)))
            next_idx += 1
        rels_path = _rels_path_of(sl['part'])
        if rels_path in z['byName'] or rels_path in changed:
            rels_src = text(rels_path)
        else:
            rels_src = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships '
                        'xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>')
        existing = None
        for r in find_all(parse_xml(rels_src), 'Relationship'):
            if existing is None and _COMMENTS_TYPE_RE.search(r.attrs.get('Type') or '') and r.attrs.get('TargetMode') != 'External':
                existing = _resolve_path(sl['part'], r.attrs.get('Target') or '')
        if existing and (existing in z['byName'] or existing in changed):
            cs = text(existing)
            at = cs.rfind('</')
            put(existing, cs[:at] + cms.replace('<p:cm ', '<p:cm xmlns:p="%s" ' % NS_P) + cs[at:])
        else:
            k = 1
            while 'ppt/comments/comment%d.xml' % k in used:
                k += 1
            part = 'ppt/comments/comment%d.xml' % k
            used.add(part)
            put(part, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<p:cmLst xmlns:p="%s">%s</p:cmLst>' % (NS_P, cms))
            put(rels_path, _add_rel(rels_src, _fresh_rel_id(rels_src), 'comments', _rel_target(sl['part'], part)))
            ct = _add_override(ct, part, 'comments+xml')
        count += len(p['texts'])
        commented.append(p['n'])
    authors_src = re.sub(r'(<p:cmAuthor[^>]*name="%s"[^>]*lastIdx=")\d*(")' % re.escape(COMMENT_AUTHOR),
                         lambda m: m.group(1) + str(next_idx - 1) + m.group(2), authors_src, count=1)
    put(authors_part, authors_src)
    put('[Content_Types].xml', ct)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zw:
        for en in z['entries']:
            body = _encode_utf8(changed[en['name']]) if en['name'] in changed else _entry_data(z, en)
            zw.writestr(zipfile.ZipInfo(en['name'], date_time=(1980, 1, 1, 0, 0, 0)), body, zipfile.ZIP_DEFLATED)
        for name in added:
            zw.writestr(zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)), _encode_utf8(changed[name]), zipfile.ZIP_DEFLATED)
    return {'bytes': out.getvalue(), 'changed': titled['changed'], 'skipped': titled['skipped'], 'commented': commented, 'comments': count}


def read_comments(data):
    """Every legacy comment in a .pptx: [{part, text}]."""
    z = read_zip(data)
    out = []
    for e in z['entries']:
        if not _COMMENT_PART_RE.search(e['name']):
            continue
        for cm in find_all(parse_xml(decode_text(zip_data(z, e['name']))), 'cm'):
            out.append({'part': e['name'], 'text': text_of(kid(cm, 'text'))})
    return out


# ----------------------------------------------------------------------
# Project files: save a review and open it again later
# ----------------------------------------------------------------------
def _strip_deck(deck):
    return {
        'kind': deck.get('kind'), 'name': deck.get('name'), 'title': deck.get('title'), 'sectionSource': deck.get('sectionSource'),
        'warnings': deck.get('warnings'), 'size': deck.get('size'), 'slides': [dict(sl) for sl in deck['slides']],
    }


def _json_ready(v):
    """Values as JSON.stringify writes them: whole numbers without '.0', key order as Object.keys."""
    if isinstance(v, dict):
        keys = js_keys(v)
        return {js_str(k) if not isinstance(k, str) else k: _json_ready(v[k]) for k in keys}
    if isinstance(v, (list, tuple)):
        return [_json_ready(e) for e in v]
    if isinstance(v, float):
        if v != v or v in (math.inf, -math.inf):
            return None
        return int(v) if v.is_integer() and abs(v) < 1e21 else v
    return v


def project_file(state):
    """A saved review as JSON text, as JSON.stringify(out, null, 1) writes it."""
    out = {
        'app': APP_ID, 'version': FILE_VERSION, 'savedAt': state.get('savedAt') or '',
        'settings': settings_from(state.get('settings')), 'deck': _strip_deck(state['deck']),
        'marks': state.get('marks') or {}, 'newTitles': state.get('newTitles') or {}, 'rehearsals': clean_runs(state.get('rehearsals')),
        'original': bytes_to_base64(state['original']) if state.get('original') is not None else '',
    }
    return json.dumps(_json_ready(out), indent=1, ensure_ascii=False)


def _reject_constant(name):
    raise ValueError(name)


def read_project(text):
    """Open a saved review."""
    try:
        o = json.loads(text if isinstance(text, str) else decode_text(text), parse_constant=_reject_constant)
    except ValueError:
        raise DeckError('project', 'This is not a Ghost deck review file: it is not valid JSON.') from None
    deck = o.get('deck') if isinstance(o, dict) else None
    if not isinstance(o, dict) or o.get('app') != APP_ID or not _truthy(deck) or not isinstance(deck, dict) or not isinstance(deck.get('slides'), list):
        raise DeckError('project', 'This JSON file is not a Ghost deck review.')
    version = o['version'] if 'version' in o else math.nan
    if js_number(version) > FILE_VERSION:
        raise DeckError('project', 'This review was saved by a newer version of Ghost deck.')
    for i, sl in enumerate(deck['slides']):
        for k, v in new_slide(i + 1).items():
            if k not in sl:
                sl[k] = v
    return {
        'settings': settings_from(o.get('settings')), 'deck': deck, 'marks': o.get('marks') or {}, 'newTitles': o.get('newTitles') or {},
        'rehearsals': clean_runs(o.get('rehearsals')),
        'original': base64_to_bytes(o['original']) if _truthy(o.get('original')) else None, 'savedAt': o.get('savedAt') or '',
    }


# ----------------------------------------------------------------------
# Rehearsals: seconds per slide from a timed run, against the plan
# ----------------------------------------------------------------------
def _finite(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def clean_runs(runs):
    """Keep well-formed runs, with whole seconds."""
    if not isinstance(runs, list):
        return []
    out = []
    for r in runs:
        if not isinstance(r, dict) or not isinstance(r.get('slides'), list):
            continue
        slides = []
        for x in r['slides']:
            if not isinstance(x, dict) or _finite(x.get('n')) is None or _finite(x.get('secs')) is None:
                continue
            n = _finite(x['n'])
            slides.append({'n': int(n) if n.is_integer() else n, 'secs': max(0, round_half_up(_finite(x['secs'])))})
        out.append({'at': str(r.get('at') or ''), 'slides': slides})
    return out


def rehearsal_summary(analysis, runs_in):
    """Each run's total, and the last run slide by slide against the plan, with advice."""
    runs, t = clean_runs(runs_in), analysis['timing']
    out = {'runs': [], 'last': None, 'advice': ''}
    last_n = t['rows'][-1]['n'] if t['rows'] else None
    for i, run in enumerate(runs):
        total = sum(x['secs'] for x in run['slides'])
        complete = any(x['n'] == last_n for x in run['slides'])
        out['runs'].append({'label': 'Run %d' % (i + 1), 'at': run['at'], 'total': total, 'over': total - t['limit'],
                            'slides': len(run['slides']), 'complete': complete})
    if not runs:
        return out
    actual = {}
    for x in runs[-1]['slides']:
        actual[x['n']] = actual.get(x['n'], 0) + x['secs']
    rows = []
    for r in t['rows']:
        a = actual.get(r['n'])
        rows.append({'n': r['n'], 'title': r['title'], 'planned': r['secs'], 'actual': a, 'diff': None if a is None else a - r['secs']})
    total = out['runs'][-1]['total']
    worst = sorted([r for r in rows if r['diff'] is not None and r['diff'] >= 15], key=lambda r: (-r['diff'], r['n']))[:3]
    last_timed = -1
    for i, r in enumerate(rows):
        if r['actual'] is not None:
            last_timed = i
    skipped = [r['n'] for i, r in enumerate(rows) if r['actual'] is None and i < last_timed]
    not_reached = [r['n'] for i, r in enumerate(rows) if i > last_timed]
    planned_timed = sum(r['planned'] for r in rows if r['actual'] is not None)
    out['last'] = {'rows': rows, 'total': total, 'planned': t['total'], 'limit': t['limit'], 'over': total - t['limit'],
                   'worst': worst, 'skipped': skipped, 'notReached': not_reached, 'complete': not not_reached}
    bits = []
    if last_timed < 0:
        out['advice'] = 'Your last run has no timed slides yet.'
        return out
    if not_reached:
        bits.append('Your last run stopped after slide %s: %s for slides planned at %s, so %s%s still use the estimate.'
                    % (rows[last_timed]['n'], fmt_time(total), fmt_time(planned_timed), 'slide ' if len(not_reached) == 1 else 'slides ', list_slides(not_reached)))
    else:
        bits.append('Your last run took ' + fmt_time(total) + ' against ' + a_or_an(fmt_time(t['limit'])) + ' ' + fmt_time(t['limit']) + ' slot'
                    + (': ' + fmt_duration(total - t['limit']) + ' over.' if total > t['limit'] else ': ' + fmt_duration(t['limit'] - total) + ' to spare.'))
    earlier = [r for r in out['runs'][:-1] if r['complete']]
    if earlier and not not_reached:
        prev = earlier[-1]['total']
        if prev != total:
            bits.append(fmt_duration(abs(prev - total)) + (' faster' if total < prev else ' slower') + ' than your last full run.')
    marks = ', '.join('%s (+%s)' % (r['n'], fmt_duration(r['diff'])) for r in worst)
    if worst and total > t['limit'] and not not_reached:
        bits.append(('Slide ' if len(worst) == 1 else 'Slides ') + marks + ' ran furthest past the plan: trim those first.')
    elif worst:
        bits.append(('Slide ' if len(worst) == 1 else 'Slides ') + marks + ' ran longest past the plan.')
    if skipped:
        bits.append(('Slide ' if len(skipped) == 1 else 'Slides ') + list_slides(skipped) + (' was' if len(skipped) == 1 else ' were') + ' skipped in this run.')
    out['advice'] = ' '.join(bits)
    return out


def rehearsal_csv(analysis, runs_in, new_titles=None):
    """Planned seconds per slide beside every run."""
    runs = clean_runs(runs_in)
    head = ['Slide', 'Title', 'Planned seconds'] + ['Run %d seconds' % (i + 1) for i in range(len(runs))]
    lines = [csv_line(head)]
    per = []
    for r in runs:
        m = {}
        for x in r['slides']:
            m[x['n']] = m.get(x['n'], 0) + x['secs']
        per.append(m)
    for row in analysis['timing']['rows']:
        lines.append(csv_line([row['n'], effective_title(analysis, new_titles, row['n']), row['secs']] + [m.get(row['n'], '') for m in per]))
    lines.append(csv_line(['', 'Total', analysis['timing']['total']] + [sum(x['secs'] for x in r['slides']) for r in runs]))
    return '\r\n'.join(lines) + '\r\n'


def template_csv():
    return '\r\n'.join([
        csv_line(['Slide', 'Section', 'Title', 'Body', 'Notes', 'Source', 'Speaker']),
        csv_line([1, '', 'Your deck title', 'Team name; date', '', '', '']),
        csv_line([2, '', 'Executive summary', 'First point the deck proves; Second point; What we recommend', 'Open with the answer.', '', '']),
        csv_line([3, 'The problem', 'One full sentence that says what this slide proves', 'Supporting point with a figure; Second supporting point', 'What you will say, in a few lines.', 'Where the figures come from', '']),
        csv_line([4, 'The answer', 'We recommend doing X because it does Y', 'Reason one; Reason two', '', '', '']),
        csv_line([5, 'The answer', 'Next steps: decide X by date Y', 'Owner and date for each step', '', '', '']),
    ]) + '\r\n'
