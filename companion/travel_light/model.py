"""The Travel light model, ported from the browser app's JavaScript (src/model/).

Reading, cleaning, planning, naming and packing, with the standard library only.
The browser app and this module must give the same answers byte for byte, so the
places where JavaScript and Python disagree are written out the JavaScript way:

* Math.round rounds halves up (js_round); Number.prototype.toFixed rounds the exact
  binary value half away from zero (js_to_fixed); numbers print as 41, not 41.0 (js_str).
* String.prototype.trim and the regular expression class \\s use JavaScript's
  whitespace (which includes U+FEFF); \\d is ASCII only; $ means the very end.
* String lengths, slices and comparisons count UTF-16 code units.
* Reading past the end of the bytes gives `undefined` (None here) rather than an
  error, and arithmetic on it gives NaN, so damaged files are judged the same way.

Records are dictionaries with the same (camelCase) keys as the JavaScript objects.
"""

import decimal
import functools
import json
import math
import re
import zlib

VERSION = '1.0.0'
NAN = float('nan')
INF = float('inf')

# ---------------------------------------------------------------------------
# JavaScript rules
# ---------------------------------------------------------------------------

_WS = '\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'
S = '[' + _WS + ']'  # JavaScript's \s, for building patterns
NS = '[^' + _WS + ']'  # JavaScript's \S
_WS_CHARS = '\t\n\x0b\x0c\r \xa0\u1680' + ''.join(map(chr, range(0x2000, 0x200B))) + '\u2028\u2029\u202f\u205f\u3000\ufeff'


def js_trim(s):
    """String.prototype.trim."""
    return s.strip(_WS_CHARS)


def _isnum(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def js_truthy(v):
    """JavaScript truthiness: 0, NaN, '' and null are false; every list and dict is true."""
    if v is None or v is False:
        return False
    if v is True:
        return True
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def js_round(x):
    """Math.round: halves go up (towards +infinity), unlike Python's round."""
    if isinstance(x, int) or x != x or x in (INF, -INF):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_min(*a):
    return NAN if any(x != x for x in a) else min(a)


def js_div(a, b):
    """a / b with JavaScript's answers for a zero divisor."""
    if b == 0:
        if a != a or a == 0:
            return NAN
        return INF if (a > 0) == (math.copysign(1, b) > 0) else -INF
    return a / b


def js_to_fixed(x, digits):
    """Number.prototype.toFixed: the exact binary value, halves away from zero."""
    if x != x:
        return 'NaN'
    if abs(x) >= 1e21:
        return js_str(x)
    with decimal.localcontext() as ctx:
        ctx.prec = 200
        q = abs(decimal.Decimal(x)).quantize(decimal.Decimal(1).scaleb(-digits), rounding=decimal.ROUND_HALF_UP)
    return ('-' if x < 0 else '') + '{:f}'.format(q)


def _num_str(x):
    if x != x:
        return 'NaN'
    if x in (INF, -INF):
        return 'Infinity' if x > 0 else '-Infinity'
    if x == 0:
        return '0'
    if x.is_integer() and abs(x) < 1e21:
        return str(int(x))
    _, digits, exp = decimal.Decimal(repr(abs(x))).as_tuple()
    d = ''.join(map(str, digits))
    while d.endswith('0'):
        d = d[:-1]
        exp += 1
    k = len(d)
    n = exp + k
    sign = '-' if x < 0 else ''
    if k <= n <= 21:
        return sign + d + '0' * (n - k)
    if 0 < n <= 21:
        return sign + d[:n] + '.' + d[n:]
    if -6 < n <= 0:
        return sign + '0.' + '0' * -n + d
    e = n - 1
    return sign + (d if k == 1 else d[0] + '.' + d[1:]) + 'e' + ('+' if e >= 0 else '-') + str(abs(e))


def js_str(v):
    """String(v): how JavaScript turns a value into text when joining it into a string."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return _num_str(v)
    if isinstance(v, (list, tuple)):
        return ','.join('' if x is None else js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return str(v)


def _units(s):
    b = s.encode('utf-16-be', 'surrogatepass')
    return [(b[i] << 8) | b[i + 1] for i in range(0, len(b), 2)]


def _from_units(units):
    out, k, n = [], 0, len(units)
    while k < n:
        u = units[k]
        if 0xD800 <= u < 0xDC00 and k + 1 < n and 0xDC00 <= units[k + 1] < 0xE000:
            out.append(chr(0x10000 + ((u - 0xD800) << 10) + (units[k + 1] - 0xDC00)))
            k += 2
        else:
            out.append(chr(u))
            k += 1
    return ''.join(out)


def js_len(s):
    """String length in UTF-16 code units."""
    return len(s) + sum(1 for c in s if ord(c) > 0xFFFF)


def js_slice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    if js_len(s) == len(s):
        return s[start:end]
    return _from_units(_units(s)[start:end])


def u16key(s):
    """Sort key that orders strings as JavaScript compares them (by UTF-16 code units)."""
    return s.encode('utf-16-be', 'surrogatepass')


def _cmp(a, b):
    ka, kb = u16key(a), u16key(b)
    return -1 if ka < kb else 1 if ka > kb else 0


_INDEX_KEY = re.compile(r'(0|[1-9][0-9]*)\Z')


def js_keys(d):
    """Object.keys order: array-index keys ascending, then the rest as added."""
    idx = [k for k in d if _INDEX_KEY.match(k) and int(k) < 4294967295]
    return sorted(idx, key=int) + [k for k in d if k not in idx]


_PARSE_INT = re.compile(S + '*([+-]?[0-9]+)')
_PARSE_FLOAT = re.compile(S + r'*([+-]?(?:Infinity|(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?))')


def js_parse_int(v):
    m = _PARSE_INT.match(js_str(v))
    return int(m.group(1)) if m else NAN


def js_parse_float(v):
    m = _PARSE_FLOAT.match(js_str(v))
    if not m:
        return NAN
    t = m.group(1)
    if t.endswith('Infinity'):
        return -INF if t[0] == '-' else INF
    return float(t)


def to_uint32(x):
    if isinstance(x, float):
        if x != x or x in (INF, -INF):
            return 0
        x = int(x)
    return x & 0xFFFFFFFF


def _int32(x):
    x = to_uint32(x)
    return x - 4294967296 if x >= 2147483648 else x


# ---------------------------------------------------------------------------
# Bytes: readers, writers, text decoding, CRC-32 and inflate.
# ---------------------------------------------------------------------------

def to_bytes(b):
    return b if isinstance(b, bytes) else bytes(b)


def _at(b, i):
    """b[i] the JavaScript way: None (undefined) outside the array or for a NaN index."""
    if type(i) is int:
        return b[i] if 0 <= i < len(b) else None
    if isinstance(i, float) and i.is_integer():
        return _at(b, int(i))
    return None


def _z(b, i):
    """A byte where JavaScript would use it in bitwise arithmetic (undefined counts as 0)."""
    v = _at(b, i)
    return 0 if v is None else v


def rd16(b, o, le=False):
    if type(o) is int and 0 <= o and o + 2 <= len(b):
        return int.from_bytes(b[o:o + 2], 'little' if le else 'big')
    x, y = _z(b, o), _z(b, o + 1)
    return x | (y << 8) if le else (x << 8) | y


def rd32(b, o, le=False):
    """A 32-bit unsigned read; NaN where JavaScript's sum would meet an undefined byte."""
    if type(o) is int and 0 <= o and o + 4 <= len(b):
        return int.from_bytes(b[o:o + 4], 'little' if le else 'big')
    if le:
        top = _at(b, o + 3)
        if top is None:
            return NAN
        return (_z(b, o) | (_z(b, o + 1) << 8) | (_z(b, o + 2) << 16)) + top * 16777216
    first = _at(b, o)
    if first is None:
        return NAN
    return first * 16777216 + ((_z(b, o + 1) << 16) | (_z(b, o + 2) << 8) | _z(b, o + 3))


def rd24le(b, o):
    return _z(b, o) | (_z(b, o + 1) << 8) | (_z(b, o + 2) << 16)


def latin1(b, s, e):
    """Bytes s..e as characters 0 to 255 (the JavaScript ascii and latin1 helpers)."""
    if s != s or e != e:
        return ''
    end = min(e, len(b))
    if type(s) is int and type(end) is int and s >= 0:
        return ''.join(map(chr, b[s:end])) if s < end else ''
    out, i = [], s
    while i < e and i < len(b):
        out.append(chr(_z(b, i)))
        i += 1
    return ''.join(out)


def starts_with_ascii(b, o, text):
    if o != o or o + len(text) > len(b):
        return False
    return all(_at(b, o + i) == ord(ch) for i, ch in enumerate(text))


def _find(b, value, start):
    """TypedArray.prototype.indexOf for one byte."""
    if start != start:
        start = 0
    elif start < 0:
        start = max(0, len(b) + start)
    return b.find(bytes([value]), int(start))


_HIGH = re.compile(rb'[\x80-\xff]')


def utf8(b, s=0, e=None):
    """UTF-8 decoding that never fails. Each byte that does not start a valid sequence
    becomes one U+FFFD (Python's own 'replace' handler groups bytes differently)."""
    s = s if s == s and s else 0
    e = len(b) if e is None else js_min(e, len(b))
    if e != e:
        return ''
    out, i = [], s
    while i < e:
        if i < 0:
            out.append('\ufffd')
            i += 1
            continue
        m = _HIGH.search(b, i, e)
        j = m.start() if m else e
        if j > i:
            out.append(''.join(map(chr, b[i:j])))
            i = j
            continue
        c = b[i]
        if 0xC2 <= c <= 0xDF:
            need, cp, low = 1, c & 0x1F, 0x80
        elif 0xE0 <= c <= 0xEF:
            need, cp, low = 2, c & 0x0F, 0x800
        elif 0xF0 <= c <= 0xF4:
            need, cp, low = 3, c & 0x07, 0x10000
        else:
            out.append('\ufffd')
            i += 1
            continue
        ok = i + need < e
        k = 1
        while ok and k <= need:
            cc = b[i + k]
            if cc & 0xC0 != 0x80:
                ok = False
            else:
                cp = (cp << 6) | (cc & 0x3F)
            k += 1
        if not ok or cp < low or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
            out.append('\ufffd')
            i += 1
            continue
        out.append(chr(cp))
        i += need + 1
    return ''.join(out)


def utf16(b, s, e, le):
    units, i = [], s
    while i + 1 < e:
        c = rd16(b, i, le)
        if c == 0:
            break
        units.append(c)
        i += 2
    return _from_units(units)


def encode_utf8(s):
    return js_str(s).encode('utf-8', 'surrogatepass')


def ascii_bytes(s):
    return bytes(u & 0xFF for u in _units(s))


def concat_bytes(parts):
    return b''.join(bytes(p) for p in parts)


def be16(v):
    return bytes([(v >> 8) & 255, v & 255])


def be32(v):
    v = to_uint32(v)
    return bytes([(v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255])


def le16(v):
    return bytes([v & 255, (v >> 8) & 255])


def le32(v):
    v = to_uint32(v)
    return bytes([v & 255, (v >> 8) & 255, (v >> 16) & 255, (v >> 24) & 255])


def crc32(b, s=0, e=None):
    return zlib.crc32(b[s:e]) & 0xFFFFFFFF


class InflateError(ValueError):
    pass


def inflate_raw(src, limit=32 * 1024 * 1024):
    """Raw deflate, stopping at `limit` bytes so a hostile file cannot run away."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(bytes(src), limit + 1)
    except zlib.error:
        raise InflateError('The compressed data is damaged.') from None
    if len(out) > limit:
        raise InflateError('The compressed data is larger than this tool will unpack.')
    if not d.eof:
        raise InflateError('The compressed data ends early.')
    return out


def zlib_inflate(data, limit=None):
    if len(data) < 2 or (data[0] & 15) != 8 or ((data[0] << 8) | data[1]) % 31 != 0:
        raise InflateError('Not zlib-compressed data.')
    return inflate_raw(data[2:], limit or 32 * 1024 * 1024)


def _sub(b, s, e=None):
    """Uint8Array.prototype.subarray: clamped, negative from the end, NaN as 0."""
    n = len(b)

    def clamp(x):
        if x != x:
            return 0
        if x in (INF, -INF):
            return n if x > 0 else 0
        x = int(x)
        return max(n + x, 0) if x < 0 else min(x, n)
    return b[clamp(s):n if e is None else clamp(e)]


# ---------------------------------------------------------------------------
# What is this file? Judged by its first bytes, never by its name.
# ---------------------------------------------------------------------------

RAW_EXTS = ['dng', 'cr2', 'cr3', 'nef', 'nrw', 'arw', 'srf', 'sr2', 'orf', 'rw2', 'pef', 'raf', 'srw', 'raw', 'rwl', '3fr', 'iiq', 'x3f']

KINDS = {
    'jpeg': {'label': 'JPEG photo', 'mime': 'image/jpeg', 'ext': 'jpg', 'decode': 'yes', 'strip': True},
    'png': {'label': 'PNG image', 'mime': 'image/png', 'ext': 'png', 'decode': 'yes', 'strip': True},
    'webp': {'label': 'WebP image', 'mime': 'image/webp', 'ext': 'webp', 'decode': 'yes', 'strip': True},
    'gif': {'label': 'GIF image', 'mime': 'image/gif', 'ext': 'gif', 'decode': 'yes', 'strip': True},
    'heic': {'label': 'HEIC photo (iPhone and some Android phones)', 'mime': 'image/heic', 'ext': 'heic', 'decode': 'maybe', 'strip': False},
    'avif': {'label': 'AVIF image', 'mime': 'image/avif', 'ext': 'avif', 'decode': 'yes', 'strip': False},
    'bmp': {'label': 'BMP image', 'mime': 'image/bmp', 'ext': 'bmp', 'decode': 'yes', 'strip': False},
    'tiff': {'label': 'TIFF image', 'mime': 'image/tiff', 'ext': 'tif', 'decode': 'maybe', 'strip': False},
    'raw': {'label': 'camera RAW file', 'mime': 'application/octet-stream', 'ext': 'raw', 'decode': 'no', 'strip': False},
    'jxl': {'label': 'JPEG XL image', 'mime': 'image/jxl', 'ext': 'jxl', 'decode': 'maybe', 'strip': False},
    'ico': {'label': 'icon file', 'mime': 'image/x-icon', 'ext': 'ico', 'decode': 'yes', 'strip': False},
    'svg': {'label': 'SVG drawing', 'mime': 'image/svg+xml', 'ext': 'svg', 'decode': 'no', 'strip': False},
    'pdf': {'label': 'PDF document', 'mime': 'application/pdf', 'ext': 'pdf', 'decode': 'no', 'strip': False},
    'html': {'label': 'web page', 'mime': 'text/html', 'ext': 'html', 'decode': 'no', 'strip': False},
    'zip': {'label': 'zip archive', 'mime': 'application/zip', 'ext': 'zip', 'decode': 'no', 'strip': False},
    'video': {'label': 'video file', 'mime': 'video/mp4', 'ext': 'mp4', 'decode': 'no', 'strip': False},
    'empty': {'label': 'empty file', 'mime': 'application/octet-stream', 'ext': '', 'decode': 'no', 'strip': False},
    'unknown': {'label': 'file of an unknown kind', 'mime': 'application/octet-stream', 'ext': '', 'decode': 'no', 'strip': False},
}

EXPECTED_EXTS = {'jpeg': ['jpg', 'jpeg', 'jpe', 'jfif'], 'png': ['png'], 'webp': ['webp'], 'gif': ['gif'], 'heic': ['heic', 'heif', 'hif'],
                  'avif': ['avif'], 'tiff': ['tif', 'tiff'], 'bmp': ['bmp', 'dib']}


def ext_of(name):
    m = re.search(r'\.([A-Za-z0-9]{1,5})\Z', js_str(name or ''))
    return m.group(1).lower() if m else ''


def base_name(name):
    n = re.split(r'[\\/]', js_str(name or ''))[-1]
    i = n.rfind('.')
    return n[:i] if i > 0 else n


def sniff(data, name=None):
    b = to_bytes(data)
    ext = ext_of(name)
    kind, brand = 'unknown', ''
    if len(b) == 0:
        kind = 'empty'
    elif _at(b, 0) == 0xFF and _at(b, 1) == 0xD8 and _at(b, 2) == 0xFF:
        kind = 'jpeg'
    elif b[0] == 0x89 and starts_with_ascii(b, 1, 'PNG\r\n\x1a\n'):
        kind = 'png'
    elif starts_with_ascii(b, 0, 'GIF87a') or starts_with_ascii(b, 0, 'GIF89a'):
        kind = 'gif'
    elif starts_with_ascii(b, 0, 'RIFF') and starts_with_ascii(b, 8, 'WEBP'):
        kind = 'webp'
    elif len(b) >= 12 and starts_with_ascii(b, 4, 'ftyp'):
        brand = latin1(b, 8, 12)
        compat = latin1(b, 16, js_min(len(b), 8 + rd32(b, 0)))
        mif = re.match(r'(mif1|msf1)\Z', brand)
        if re.match(r'(heic|heix|hevc|hevx|heim|heis|hevm|hevs)\Z', brand) or (mif and re.search('hei|hev', compat)):
            kind = 'heic'
        elif re.match(r'(avif|avis)\Z', brand) or (mif and 'avif' in compat):
            kind = 'avif'
        elif brand == 'crx ':
            kind = 'raw'
        elif mif:
            kind = 'heic'
        else:
            kind = 'video'
    elif b[0] == 0x42 and _at(b, 1) == 0x4D and len(b) > 26:
        kind = 'bmp'
    elif ((starts_with_ascii(b, 0, 'II') and _at(b, 2) in (42, 0x55, 0x52) and _at(b, 3) == 0)
          or (starts_with_ascii(b, 0, 'MM') and _at(b, 2) == 0 and _at(b, 3) == 42)
          or starts_with_ascii(b, 0, 'IIRO')):
        classic = (_at(b, 0) == 0x49 and _at(b, 2) == 42) or (_at(b, 0) == 0x4D and _at(b, 3) == 42)
        kind = 'raw' if ext in RAW_EXTS or not classic else 'tiff'
    elif starts_with_ascii(b, 0, 'FUJIFILMCCD-RAW'):
        kind = 'raw'
    elif starts_with_ascii(b, 0, '%PDF'):
        kind = 'pdf'
    elif starts_with_ascii(b, 0, 'PK\x03\x04') or starts_with_ascii(b, 0, 'PK\x05\x06'):
        kind = 'zip'
    elif (b[0] == 0xFF and _at(b, 1) == 0x0A) or starts_with_ascii(b, 4, 'JXL '):
        kind = 'jxl'
    elif b[0] == 0 and _at(b, 1) == 0 and _at(b, 2) == 1 and _at(b, 3) == 0 and len(b) > 6:
        kind = 'ico'
    else:
        head = re.sub('^\ufeff|^\xef\xbb\xbf', '', latin1(b, 0, min(len(b), 512)), count=1).lstrip(_WS_CHARS).lower()
        if re.match(r'<\?xml[\s\S]*<svg|<svg', head):
            kind = 'svg'
        elif re.match('<!doctype html|<html|<head|<body', head):
            kind = 'html'
    k = KINDS[kind]
    notes = []
    expected = EXPECTED_EXTS.get(kind)
    if expected and ext and ext not in expected:
        notes.append('Named .' + ext + ' but it is really a ' + k['label'] + '. The packed copy gets the right ending.')
    return {'kind': kind, 'label': k['label'], 'mime': k['mime'], 'ext': k['ext'], 'decode': k['decode'], 'canStrip': k['strip'],
            'brand': js_trim(brand), 'nameExt': ext, 'notes': notes}


# ---------------------------------------------------------------------------
# EXIF: the TIFF-structured block cameras and phones write inside photos.
# ---------------------------------------------------------------------------

# Type 13 (IFD) is an offset, read like a LONG; RAW files use it for their extra images.
TYPE_SIZE = [0, 1, 1, 2, 4, 8, 1, 1, 2, 4, 8, 4, 8, 4]


def _idx(v, i):
    """v[i] for a list, None (undefined) otherwise."""
    return v[i] if isinstance(v, list) and 0 <= i < len(v) else None


def read_ifd(b, base, off, le, warnings):
    ab = base + off
    if off < 8 or ab + 2 > len(b):
        warnings.append('An EXIF directory points outside the file.')
        return None
    n = rd16(b, ab, le)
    if n > 1000 or ab + 2 + n * 12 > len(b):
        warnings.append('An EXIF directory is damaged.')
        return None
    entries = []
    for i in range(n):
        e = ab + 2 + i * 12
        tag, typ, count = rd16(b, e, le), rd16(b, e + 2, le), rd32(b, e + 4, le)
        ts = TYPE_SIZE[typ] if typ < len(TYPE_SIZE) else 0
        if not ts:
            continue
        size = ts * count
        val_at = e + 8 if size <= 4 else base + rd32(b, e + 8, le)
        if size > 4 and val_at + size > len(b):
            warnings.append('An EXIF value points outside the file.')
            continue
        entries.append({'tag': tag, 'type': typ, 'count': count, 'size': size, 'valAt': val_at,
                        'value': read_value(b, typ, count, val_at, le)})
    next_at = ab + 2 + n * 12
    nxt = rd32(b, next_at, le) if next_at + 4 <= len(b) else 0
    return {'entries': entries, 'next': nxt}


def _signed(v, bits):
    return v - (1 << bits) if v >= 1 << (bits - 1) else v


def read_value(b, typ, count, at, le):
    if typ == 2:
        z = b.find(b'\x00', at, at + count)
        return js_trim(utf8(b, at, z if z >= 0 else at + count))
    if typ in (7, 1, 6):
        if count > 4096:
            return {'bytesAt': at, 'length': count}
        return list(b[at:at + count])
    out = []
    for i in range(min(count, 64)):
        if typ == 3:
            out.append(rd16(b, at + i * 2, le))
        elif typ == 8:
            out.append(_signed(rd16(b, at + i * 2, le), 16))
        elif typ in (4, 13):
            out.append(rd32(b, at + i * 4, le))
        elif typ == 9:
            out.append(_signed(rd32(b, at + i * 4, le), 32))
        elif typ == 5:
            out.append([rd32(b, at + i * 8, le), rd32(b, at + i * 8 + 4, le)])
        elif typ == 10:
            out.append([_signed(rd32(b, at + i * 8, le), 32), _signed(rd32(b, at + i * 8 + 4, le), 32)])
        else:
            out.append(0)
    return out


def ratio(r):
    return r[0] / r[1] if isinstance(r, list) and len(r) > 1 and js_truthy(r[1]) and _isnum(r[0]) else 0


def dms(vals):
    if not isinstance(vals, list) or len(vals) < 3:
        return None
    return ratio(vals[0]) + ratio(vals[1]) / 60 + ratio(vals[2]) / 3600


def round6(x):
    return js_round(x * 1e6) / 1e6


def parse_tiff(data, base=0):
    """Parses a TIFF block (an EXIF payload or a whole TIFF/RAW file); `base` is where
    the II or MM byte-order mark sits. Returns raw directories and a plain summary."""
    b = to_bytes(data)
    warnings = []
    out = {'ok': False, 'littleEndian': False, 'ifds': {}, 'warnings': warnings, 'summary': None}
    if base + 8 > len(b):
        warnings.append('The EXIF block is too short.')
        return out
    if b[base] == 0x49 and b[base + 1] == 0x49:
        le = True
    elif b[base] == 0x4D and b[base + 1] == 0x4D:
        le = False
    else:
        warnings.append('The EXIF block has no byte-order mark.')
        return out
    if rd16(b, base + 2, le) not in (42, 0x55, 0x4F52):
        warnings.append('The EXIF block is damaged.')
        return out
    out['littleEndian'] = le
    seen = set()

    def load(name, off):
        # Offsets come from LONG or SHORT values; anything else is not followed.
        if type(off) is not int or not off or off in seen:
            return None
        seen.add(off)
        ifd = read_ifd(b, base, off, le, warnings)
        if ifd:
            out['ifds'][name] = ifd
        return ifd

    ifd0 = load('ifd0', rd32(b, base + 4, le))
    if not ifd0:
        return out
    out['ok'] = True
    exif_off, gps_off = tag_value(ifd0, 0x8769), tag_value(ifd0, 0x8825)
    if js_truthy(exif_off):
        load('exif', _idx(exif_off, 0))
    if js_truthy(gps_off):
        load('gps', _idx(gps_off, 0))
    if ifd0['next']:
        load('ifd1', ifd0['next'])
    out['summary'] = summarise_tiff(b, base, out['ifds'], le)
    return out


def tag_entry(ifd, tag):
    if not ifd:
        return None
    return next((e for e in ifd['entries'] if e['tag'] == tag), None)


def tag_value(ifd, tag):
    e = tag_entry(ifd, tag)
    return e['value'] if e else None


def _str(v):
    return js_trim(v) if isinstance(v, str) and js_trim(v) else ''


def _wrap(x, bits):
    """ToUint8 or ToUint16 of a value read from an IFD, as Uint8Array and String.fromCharCode
    apply it: damaged files can give a SHORT or a [numerator, denominator] pair (NaN, so 0)."""
    if isinstance(x, list):
        x = (x[0] if len(x) == 1 else NAN) if x else 0
    return to_uint32(x) & ((1 << bits) - 1)


def decode_user_comment(v, le):
    if not isinstance(v, list) or len(v) < 8:
        return ''
    head = ''.join(chr(_wrap(x, 16)) for x in v[:8])
    body = bytes(_wrap(x, 8) for x in v[8:])
    if head.startswith('ASCII'):
        text = latin1(body, 0, len(body))
    elif head.startswith('UNICODE'):
        text = utf16(body, 0, len(body), le)
    else:
        text = utf8(body, 0, len(body))
    return js_trim(re.sub(r'\x00+\Z', '', text))


def decode_xp(v):
    if not isinstance(v, list):
        return ''
    u = bytes(_wrap(x, 8) for x in v)
    return js_trim(utf16(u, 0, len(u), True))


def summarise_tiff(b, base, ifds, le):
    i0, ex, gp, i1 = ifds.get('ifd0'), ifds.get('exif'), ifds.get('gps'), ifds.get('ifd1')
    s = {
        'orientation': 1, 'make': '', 'model': '', 'software': '', 'hostComputer': '', 'description': '',
        'artist': '', 'copyright': '', 'owner': '', 'dateTime': '', 'dateTaken': '', 'dateDigitized': '', 'offsetTime': '',
        'lensMake': '', 'lensModel': '', 'bodySerial': '', 'lensSerial': '', 'uniqueId': '', 'userComment': '',
        'xpTitle': '', 'xpComment': '', 'xpAuthor': '', 'xpKeywords': '', 'xpSubject': '',
        'exposure': None, 'gps': None, 'gpsEmpty': False, 'makerNoteBytes': 0, 'thumbnail': None, 'rating': 0,
        'width': 0, 'height': 0,
    }
    o = _idx(tag_value(i0, 0x0112), 0)
    if _isnum(o) and 1 <= o <= 8:
        s['orientation'] = o
    for key, tag in (('make', 0x010F), ('model', 0x0110), ('software', 0x0131), ('hostComputer', 0x013C),
                     ('description', 0x010E), ('artist', 0x013B), ('copyright', 0x8298), ('dateTime', 0x0132)):
        s[key] = _str(tag_value(i0, tag))
    for key, tag in (('xpTitle', 0x9C9B), ('xpComment', 0x9C9C), ('xpAuthor', 0x9C9D), ('xpKeywords', 0x9C9E), ('xpSubject', 0x9C9F)):
        s[key] = decode_xp(tag_value(i0, tag))
    w0, h0 = tag_value(i0, 0x0100), tag_value(i0, 0x0101)
    if isinstance(w0, list) and isinstance(h0, list):
        s['width'], s['height'] = _idx(w0, 0), _idx(h0, 0)
    s['bodySerial'] = _str(tag_value(i0, 0xA431))
    if ex:
        s['dateTaken'] = _str(tag_value(ex, 0x9003))
        s['dateDigitized'] = _str(tag_value(ex, 0x9004))
        s['offsetTime'] = _str(tag_value(ex, 0x9011)) or _str(tag_value(ex, 0x9010))
        s['owner'] = _str(tag_value(ex, 0xA430))
        s['bodySerial'] = _str(tag_value(ex, 0xA431)) or s['bodySerial']
        s['lensSerial'] = _str(tag_value(ex, 0xA435))
        s['lensMake'] = _str(tag_value(ex, 0xA433))
        s['lensModel'] = _str(tag_value(ex, 0xA434))
        s['uniqueId'] = _str(tag_value(ex, 0xA420))
        s['userComment'] = decode_user_comment(tag_value(ex, 0x9286), le)
        mn = tag_entry(ex, 0x927C)
        if mn:
            s['makerNoteBytes'] = mn['count']
        et, fn, iso, fl = (tag_value(ex, t) for t in (0x829A, 0x829D, 0x8827, 0x920A))
        if js_truthy(et) or js_truthy(fn) or js_truthy(iso) or js_truthy(fl):
            s['exposure'] = {k: (_idx(v, 0) if isinstance(v, list) else None)
                             for k, v in (('time', et), ('fnumber', fn), ('iso', iso), ('focal', fl))}
        px, py = tag_value(ex, 0xA002), tag_value(ex, 0xA003)
        if isinstance(px, list) and isinstance(py, list) and not js_truthy(s['width']):
            s['width'], s['height'] = _idx(px, 0), _idx(py, 0)
    if gp:
        lat, lon = dms(tag_value(gp, 0x0002)), dms(tag_value(gp, 0x0004))
        lat_ref, lon_ref = _str(tag_value(gp, 0x0001)) or 'N', _str(tag_value(gp, 0x0003)) or 'E'
        if lat is not None and lon is not None:
            if lat == 0 and lon == 0:
                s['gpsEmpty'] = True
            elif lat <= 90 and lon <= 180:
                g = {'lat': round6(-lat if lat_ref.upper() == 'S' else lat), 'lon': round6(-lon if lon_ref.upper() == 'W' else lon),
                     'alt': None, 'accuracy': None, 'direction': None, 'date': ''}
                alt, alt_ref = tag_value(gp, 0x0006), tag_value(gp, 0x0005)
                if isinstance(alt, list):
                    g['alt'] = js_round(ratio(_idx(alt, 0)) * (-10 if _idx(alt_ref, 0) == 1 else 10)) / 10
                acc = tag_value(gp, 0x001F)
                if isinstance(acc, list):
                    g['accuracy'] = js_round(ratio(_idx(acc, 0)) * 10) / 10
                d = tag_value(gp, 0x0011)
                if isinstance(d, list):
                    g['direction'] = js_round(ratio(_idx(d, 0)))
                g['date'] = _str(tag_value(gp, 0x001D))
                s['gps'] = g
        elif gp['entries']:
            s['gpsEmpty'] = len(gp['entries']) <= 2
    if i1:
        off, ln = _idx(tag_value(i1, 0x0201), 0), _idx(tag_value(i1, 0x0202), 0)
        if _isnum(off) and _isnum(ln) and ln > 0 and base + off + ln <= len(b):
            s['thumbnail'] = {'offset': base + off, 'length': ln}
            f = jpeg_frame_size(b[base + off:base + off + ln])
            if f:
                s['thumbnail']['width'], s['thumbnail']['height'] = f['width'], f['height']
    r = tag_value(i0, 0x4746)
    if isinstance(r, list):
        s['rating'] = _idx(r, 0)
    return s


def is_sof(m):
    return 0xC0 <= m <= 0xC3 or 0xC5 <= m <= 0xC7 or 0xC9 <= m <= 0xCB or 0xCD <= m <= 0xCF


def jpeg_frame_size(b):
    """Just the frame size of a JPEG (used for embedded previews)."""
    if len(b) < 4 or b[0] != 0xFF or b[1] != 0xD8:
        return None
    o = 2
    while o + 4 <= len(b):
        if b[o] != 0xFF:
            return None
        m = b[o + 1]
        if m == 0xFF:
            o += 1
            continue
        if m == 0xD8 or 0xD0 <= m <= 0xD7 or m == 0x01:
            o += 2
            continue
        if m in (0xD9, 0xDA):
            return None
        ln = rd16(b, o + 2)
        if is_sof(m) and o + 9 <= len(b):
            return {'height': rd16(b, o + 5), 'width': rd16(b, o + 7), 'lossless': m in (0xC3, 0xC7, 0xCB, 0xCF)}
        o += 2 + ln
    return None


# ---------------------------------------------------------------------------
# XMP: Adobe's XML metadata packet, read with patterns as the app does.
# ---------------------------------------------------------------------------

def _from_code_point(n):
    return '\ufffd' if n > 0x10FFFF else chr(n)


def xml_unescape(s):
    s = re.sub('&#x([0-9a-fA-F]+);', lambda m: _from_code_point(int(m.group(1), 16)), js_str(s))
    s = re.sub('&#([0-9]+);', lambda m: _from_code_point(int(m.group(1))), s)
    return s.replace('&quot;', '"').replace('&apos;', "'").replace('&lt;', '<').replace('&gt;', '>').replace('&amp;', '&')


_RDF_LI = re.compile('<rdf:li(?:' + S + '[^>]*)?>([\\s\\S]*?)</rdf:li>')
_TAG = re.compile('<[^>]+>')


def xmp_values(xml, name):
    out = []
    n = re.escape(name)
    for m in re.finditer(S + n + S + '*=' + S + '*"([^"]*)"', xml):
        out.append(xml_unescape(m.group(1)))
    for m in re.finditer(S + n + S + "*=" + S + "*'([^']*)'", xml):
        out.append(xml_unescape(m.group(1)))
    for m in re.finditer('<' + n + '(' + S + '[^>]*)?>([\\s\\S]*?)</' + n + '>', xml):
        inner = m.group(2)
        if '<rdf:li' in inner:
            for k in _RDF_LI.finditer(inner):
                v = js_trim(_TAG.sub('', k.group(1)))
                if v:
                    out.append(xml_unescape(v))
        else:
            v = js_trim(_TAG.sub('', inner))
            if v:
                out.append(xml_unescape(v))
    return [v for v in out if v != '']


_XMP_COORD = re.compile('^' + S + r'*([0-9]+(?:\.[0-9]+)?)(?:,([0-9]+(?:\.[0-9]+)?))?(?:,([0-9]+(?:\.[0-9]+)?))?' + S + '*([NSEW])' + S + r'*\Z',
                        re.I | re.ASCII)


def xmp_coord(v):
    """XMP writes "51,30.1234N" or "51,30,7.4N" or a plain decimal."""
    m = _XMP_COORD.match(v or '')
    if m:
        d = float(m.group(1)) + (float(m.group(2)) / 60 if m.group(2) else 0) + (float(m.group(3)) / 3600 if m.group(3) else 0)
        if m.group(4).upper() in 'SW':
            d = -d
        return round6(d)
    f = js_parse_float(v)
    return round6(f) if f == f and f not in (INF, -INF) else None


def uniq(items):
    seen, out = set(), []
    for v in items:
        k = js_trim(js_str(v))
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out


_MOTION = re.compile('GCamera:MotionPhoto' + S + '*=' + S + '*["\']1|GCamera:MicroVideo' + S + '*=' + S + '*["\']1|<GCamera:MotionPhoto>1')
_AI_TOOL = re.compile(r'generat|diffusion|ai\b', re.I | re.ASCII)


def parse_xmp(xml):
    x = js_str(xml or '')

    def v(name):
        return xmp_values(x, name)

    def first(name):
        return (v(name) or [''])[0]
    tool = first('xmp:CreatorTool')
    s = {
        'creators': uniq(v('dc:creator')),
        'rights': first('dc:rights'),
        'title': first('dc:title'),
        'description': first('dc:description'),
        'keywords': uniq(v('dc:subject')),
        'creatorTool': tool,
        'rating': first('xmp:Rating'),
        'city': first('photoshop:City'),
        'state': first('photoshop:State'),
        'country': first('photoshop:Country'),
        'location': first('Iptc4xmpCore:Location'),
        'people': uniq(v('Iptc4xmpExt:PersonInImage') + v('mwg-rs:Name') + v('MPReg:PersonDisplayName')),
        'contact': uniq(v('Iptc4xmpCore:CiEmailWork') + v('Iptc4xmpCore:CiTelWork') + v('Iptc4xmpCore:CiAdrExtadr') + v('Iptc4xmpCore:CiUrlWork')),
        'gps': None,
        'historySteps': x.count('stEvt:action'),
        'historyAgents': uniq(v('stEvt:softwareAgent')),
        'documentIds': uniq(v('xmpMM:DocumentID') + v('xmpMM:OriginalDocumentID') + v('xmpMM:InstanceID')),
        'motionPhoto': bool(_MOTION.search(x)),
        'rawSettings': 'crs:Version' in x or 'crs:ProcessVersion' in x,
        'aiTool': tool if tool and _AI_TOOL.search(tool) else '',
        'bytes': js_len(x),
    }
    lat, lon = first('exif:GPSLatitude'), first('exif:GPSLongitude')
    if lat and lon:
        a, o = xmp_coord(lat), xmp_coord(lon)
        if a is not None and o is not None and not (a == 0 and o == 0):
            s['gps'] = {'lat': a, 'lon': o, 'alt': None, 'accuracy': None, 'direction': None, 'date': ''}
    return s


# ---------------------------------------------------------------------------
# IPTC (the older newsroom block, inside Photoshop's APP13 segment).
# ---------------------------------------------------------------------------

IPTC_FIELDS = {5: 'title', 25: 'keywords', 80: 'byline', 85: 'bylineTitle', 90: 'city', 92: 'sublocation', 95: 'province',
               101: 'country', 105: 'headline', 110: 'credit', 115: 'source', 116: 'copyright', 118: 'contact', 120: 'caption', 122: 'writer'}


def decode_maybe_utf8(b, s, e):
    t = utf8(b, s, e)
    return latin1(b, s, e) if '\ufffd' in t else t


def parse_iptc(b, s, e):
    out = {'keywords': []}
    o = s
    while o + 5 <= e:
        if b[o] != 0x1C:
            o += 1
            continue
        rec, ds = _at(b, o + 1), _at(b, o + 2)
        ln = rd16(b, o + 3)
        at = o + 5
        if ln & 0x8000:
            n, ln = ln & 0x7FFF, 0
            for i in range(n):
                byte = _at(b, at + i)
                if byte is None:
                    ln = NAN
                    break
                ln = ln * 256 + byte
            at += n
        if ln != ln:
            # JavaScript reads undefined bytes here: the value comes out empty and the loop ends.
            if rec == 2 and IPTC_FIELDS.get(ds) == 'keywords':
                out['keywords'].append('')
            break
        if at + ln > e:
            break
        if rec == 2 and ds in IPTC_FIELDS:
            val = js_trim(decode_maybe_utf8(b, at, at + ln))
            key = IPTC_FIELDS[ds]
            if key == 'keywords':
                out['keywords'].append(val)
            elif val and not out.get(key):
                out[key] = val
        o = at + ln
    return out


def parse_photoshop_irb(b, s, e):
    """"Photoshop 3.0\\0" then 8BIM resources. Resource 0x0404 is IPTC."""
    o, iptc, resources = s, None, 0
    while o + 12 <= e and starts_with_ascii(b, o, '8BIM'):
        rid = rd16(b, o + 4)
        name_len = b[o + 6]
        p = o + 7 + name_len
        if (name_len + 1) % 2:
            p += 1
        if p + 4 > e:
            break
        size = rd32(b, p)
        at = p + 4
        if at + size > e:
            break
        resources += 1
        if rid == 0x0404:
            iptc = parse_iptc(b, at, at + size)
        o = at + size + (size % 2)
    return {'iptc': iptc, 'resources': resources}


# ---------------------------------------------------------------------------
# ICC colour profiles: only the name is read ("Display P3", "sRGB IEC61966-2.1").
# ---------------------------------------------------------------------------

def icc_name(p):
    if not p or len(p) < 132:
        return ''
    n = rd32(p, 128)
    i = 0
    while i < n and 132 + i * 12 + 12 <= len(p):
        e = 132 + i * 12
        i += 1
        if not starts_with_ascii(p, e, 'desc'):
            continue
        off, size = rd32(p, e + 4), rd32(p, e + 8)
        if off + size > len(p) or size < 12:
            return ''
        if starts_with_ascii(p, off, 'desc'):
            ln = rd32(p, off + 8)
            return js_trim(re.sub(r'\x00+\Z', '', latin1(p, off + 12, js_min(off + 12 + ln, len(p)))))
        if starts_with_ascii(p, off, 'mluc'):
            if rd32(p, off + 8) < 1:
                return ''
            ln, so = rd32(p, off + 20), rd32(p, off + 24)
            return js_trim(utf16(p, off + so, js_min(off + so + ln, len(p)), False))
    return ''


# ---------------------------------------------------------------------------
# JPEG: walk the segments, find the frame, the scans, the end and anything after it.
# ---------------------------------------------------------------------------

STD_LUMA = [16, 11, 10, 16, 24, 40, 51, 61, 12, 12, 14, 19, 26, 58, 60, 55, 14, 13, 16, 24, 40, 57, 69, 56, 14, 17, 22, 29, 51, 87, 80, 62,
            18, 22, 37, 56, 68, 109, 103, 77, 24, 35, 55, 64, 81, 104, 113, 92, 49, 64, 78, 87, 103, 121, 120, 101, 72, 92, 95, 98, 112, 100, 103, 99]
ZIGZAG = [0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5, 12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
          35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51, 58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63]


def segment_type(b, seg):
    m, s = seg['marker'], seg['start']
    if m == 0xE0:
        return 'jfif' if starts_with_ascii(b, s, 'JFIF\x00') else 'jfxx' if starts_with_ascii(b, s, 'JFXX\x00') else 'app0'
    if m == 0xE1:
        if starts_with_ascii(b, s, 'Exif\x00'):
            return 'exif'
        if starts_with_ascii(b, s, 'http://ns.adobe.com/xap/1.0/\x00'):
            return 'xmp'
        if starts_with_ascii(b, s, 'http://ns.adobe.com/xmp/extension/\x00'):
            return 'xmpext'
        return 'app1'
    if m == 0xE2:
        if starts_with_ascii(b, s, 'ICC_PROFILE\x00'):
            return 'icc'
        if starts_with_ascii(b, s, 'MPF\x00'):
            return 'mpf'
        return 'app2'
    if m == 0xEB and starts_with_ascii(b, s, 'JP'):
        return 'jumbf'
    if m == 0xED:
        return 'photoshop' if starts_with_ascii(b, s, 'Photoshop 3.0\x00') else 'app13'
    if m == 0xEE:
        return 'adobe' if starts_with_ascii(b, s, 'Adobe') else 'app14'
    if m == 0xFE:
        return 'comment'
    if 0xE0 <= m <= 0xEF:
        return 'app' + str(m - 0xE0)
    return {0xDB: 'dqt', 0xC4: 'dht', 0xDD: 'dri', 0xDA: 'sos'}.get(m) or ('sof' if is_sof(m) else 'other')


def parse_jpeg(data):
    b = to_bytes(data)
    r = {'segments': [], 'frame': None, 'eoi': -1, 'truncated': False, 'damaged': '', 'trailing': 0, 'trailingKind': '', 'quality': None, 'scans': 0}
    n = len(b)
    if n < 4 or b[0] != 0xFF or b[1] != 0xD8:
        r['damaged'] = 'It does not start like a JPEG.'
        return r
    o = 2
    while o < n:
        if b[o] != 0xFF:
            r['damaged'] = 'The file has stray data at byte ' + str(o) + '.'
            break
        m = _at(b, o + 1)
        while m == 0xFF and o + 2 < n:
            o += 1
            m = b[o + 1]
        if o + 1 >= n:
            r['truncated'] = True
            break
        if m == 0xD8 or m == 0x01 or 0xD0 <= m <= 0xD7:
            o += 2
            continue
        if m == 0xD9:
            r['eoi'] = o
            break
        if o + 4 > n:
            r['truncated'] = True
            break
        ln = rd16(b, o + 2)
        if ln < 2:
            r['damaged'] = 'A segment has an impossible length.'
            break
        seg = {'marker': m, 'offset': o, 'start': o + 4, 'end': o + 2 + ln, 'type': ''}
        if seg['end'] > n:
            r['truncated'] = True
            seg['end'] = n
            seg['type'] = segment_type(b, seg)
            r['segments'].append(seg)
            break
        seg['type'] = segment_type(b, seg)
        if seg['type'] == 'sof' and not r['frame'] and ln >= 8:
            r['frame'] = {'precision': b[o + 4], 'height': rd16(b, o + 5), 'width': rd16(b, o + 7), 'components': b[o + 9],
                          'progressive': m in (0xC2, 0xC6, 0xCA, 0xCE), 'lossless': m in (0xC3, 0xC7, 0xCB, 0xCF), 'arithmetic': m >= 0xC9}
        if seg['type'] == 'dqt' and r['quality'] is None:
            r['quality'] = estimate_quality(b, seg['start'], seg['end'])
        if seg['type'] == 'sos':
            r['scans'] += 1
            p, found = seg['end'], False
            while p < n:
                p = b.find(b'\xff', p)
                if p < 0 or p + 1 >= n:
                    p = n
                    break
                nx = b[p + 1]
                if nx == 0x00 or 0xD0 <= nx <= 0xD7 or nx == 0xFF:
                    p += 1 if nx == 0xFF else 2
                    continue
                found = True
                break
            seg['scanEnd'] = p
            r['segments'].append(seg)
            if not found:
                r['truncated'] = True
                break
            o = p
            continue
        r['segments'].append(seg)
        o = seg['end']
    if r['eoi'] >= 0:
        r['trailing'] = n - (r['eoi'] + 2)
        if r['trailing'] > 0:
            r['trailingKind'] = trailing_kind(b, r['eoi'] + 2)
    elif not r['damaged']:
        r['truncated'] = True
    return r


def trailing_kind(b, at):
    n = len(b)
    lim = min(n, at + 64)
    for i in range(at, lim):
        if starts_with_ascii(b, i, 'ftyp') and i >= 4:
            return 'video'
        if b[i] == 0xFF and _at(b, i + 1) == 0xD8 and _at(b, i + 2) == 0xFF:
            return 'image'
    if n - at >= 4 and starts_with_ascii(b, n - 4, 'SEFT'):
        return 'samsung'
    return 'padding' if all(b[i] in (0, 0xFF) for i in range(at, lim)) else 'data'


def estimate_quality(b, s, e):
    """Compares the brightness table with the standard one to estimate the quality setting
    (the same idea as libjpeg's scaling, run backwards)."""
    o = s
    while o < e:
        pq, tq = b[o] >> 4, b[o] & 15
        size = 128 if pq else 64
        if o + 1 + size > e:
            return None
        if tq == 0:
            total = 0
            for i in range(64):
                q = rd16(b, o + 1 + i * 2) if pq else b[o + 1 + i]
                total += q * 100 / STD_LUMA[ZIGZAG[i]]
            scale = total / 64
            if scale <= 0:
                return None
            qual = (200 - scale) / 2 if scale <= 100 else 5000 / scale
            return max(1, min(100, js_round(qual)))
        o += 1 + size
    return None


def _problem(level, code, text, short=None):
    p = {'level': level, 'code': code, 'text': text}
    if short is not None:
        p['short'] = short
    return p


def inspect_jpeg(b, rec):
    j = parse_jpeg(b)
    rec['jpeg'] = j
    f = j['frame']
    if f:
        rec['storedWidth'], rec['storedHeight'] = f['width'], f['height']
        rec['progressive'] = f['progressive']
        rec['cmyk'] = f['components'] == 4
        if f['lossless'] or f['arithmetic']:
            rec['problems'].append(_problem('stop', 'jpeg-unusual', 'This JPEG uses a rare kind of compression (' + ('lossless' if f['lossless'] else 'arithmetic') + ') that most browsers cannot open.'))
    else:
        rec['problems'].append(_problem('stop', 'no-frame', 'No picture data was found in this JPEG; it may be damaged or cut off very early.'))
    rec['quality'] = j['quality']
    if j['truncated']:
        rec['problems'].append(_problem('warn', 'truncated', 'The file is cut short (it may not have finished downloading or copying). The bottom of the picture may be grey or missing.'))
    if j['damaged']:
        rec['problems'].append(_problem('warn', 'damaged', j['damaged']))
    icc_parts = []
    for seg in j['segments']:
        t = seg['type']
        rec['metaBytes'] += 0 if t in ('sof', 'sos', 'dqt', 'dht', 'dri') else seg['end'] - seg['offset']
        if t == 'exif':
            rec['exifRaw'] = parse_tiff(b[:seg['end']], seg['start'] + 6)
            rec['exif'] = rec['exifRaw']['summary']
        elif t == 'xmp':
            rec['xmpText'] += utf8(b, seg['start'] + 29, seg['end'])
        elif t == 'xmpext':
            rec['xmpExtended'] += seg['end'] - seg['start']
        elif t == 'icc':
            icc_parts.append({'seq': _at(b, seg['start'] + 12), 'data': b[seg['start'] + 14:seg['end']]})
        elif t == 'photoshop':
            irb = parse_photoshop_irb(b, seg['start'] + 14, seg['end'])
            if irb['iptc']:
                rec['iptc'] = irb['iptc']
        elif t == 'comment':
            c = js_trim(re.sub(r'\x00+\Z', '', decode_maybe_utf8(b, seg['start'], seg['end'])))
            if c:
                rec['comments'].append(c)
        elif t == 'jumbf':
            rec['contentCredentials'] = True
        elif t == 'mpf':
            rec['mpf'] = True
        elif re.match(r'app[0-9]+\Z', t):
            rec['otherAppBytes'] += seg['end'] - seg['offset']
    if icc_parts:
        def by_seq(a, c):
            if a['seq'] is None or c['seq'] is None:
                return 0
            return a['seq'] - c['seq']
        icc_parts.sort(key=functools.cmp_to_key(by_seq))
        rec['iccName'] = icc_name(concat_bytes(p['data'] for p in icc_parts)) or 'embedded profile'
    if j['trailing'] > 0:
        rec['trailing'] = {'bytes': j['trailing'], 'kind': j['trailingKind']}


# ---------------------------------------------------------------------------
# PNG: chunks.
# ---------------------------------------------------------------------------

def parse_png(data):
    b = to_bytes(data)
    r = {'chunks': [], 'ihdr': None, 'truncated': False, 'badCrc': 0, 'iend': False}
    o = 8
    while o + 8 <= len(b):
        ln = rd32(b, o)
        typ = latin1(b, o + 4, o + 8)
        if not re.match(r'[A-Za-z]{4}\Z', typ):
            r['truncated'] = True
            break
        start, end = o + 8, o + 8 + ln
        if end + 4 > len(b):
            r['truncated'] = True
            r['chunks'].append({'type': typ, 'offset': o, 'start': start, 'end': min(end, len(b)), 'len': ln, 'cut': True})
            break
        crc_ok = crc32(b, o + 4, end) == rd32(b, end)
        if not crc_ok:
            r['badCrc'] += 1
        r['chunks'].append({'type': typ, 'offset': o, 'start': start, 'end': end, 'len': ln, 'crcOk': crc_ok})
        if typ == 'IHDR' and ln >= 13:
            r['ihdr'] = {'width': rd32(b, start), 'height': rd32(b, start + 4), 'depth': b[start + 8], 'colourType': b[start + 9], 'interlace': b[start + 12]}
        o = end + 4
        if typ == 'IEND':
            r['iend'] = True
            break
    if not r['iend']:
        r['truncated'] = True
    r['trailing'] = len(b) - o if r['iend'] else 0
    return r


def png_text(b, ch):
    z = _find(b, 0, ch['start'])
    if z < 0 or z >= ch['end']:
        return None
    key = latin1(b, ch['start'], z)
    if ch['type'] == 'tEXt':
        return {'key': key, 'text': latin1(b, z + 1, ch['end'])}
    if ch['type'] == 'zTXt':
        try:
            d = zlib_inflate(_sub(b, z + 2, ch['end']), 4 * 1024 * 1024)
            return {'key': key, 'text': latin1(d, 0, len(d))}
        except InflateError as e:
            return {'key': key, 'text': '', 'error': str(e)}
    if ch['type'] == 'iTXt':
        comp = _at(b, z + 1)
        l1 = _find(b, 0, z + 3)
        if l1 < 0 or l1 >= ch['end']:
            return {'key': key, 'text': ''}
        l2 = _find(b, 0, l1 + 1)
        if l2 < 0 or l2 >= ch['end']:
            return {'key': key, 'text': ''}
        p = l2 + 1
        if comp:
            try:
                d = zlib_inflate(_sub(b, p, ch['end']), 4 * 1024 * 1024)
                return {'key': key, 'text': utf8(d, 0, len(d))}
            except InflateError as e:
                return {'key': key, 'text': '', 'error': str(e)}
        return {'key': key, 'text': utf8(b, p, ch['end'])}
    return None


def pad2(n):
    if n is None:
        return 'undefined'
    return ('0' if n < 10 else '') + js_str(n)


def _raw_profile_exif(text):
    hexdigits = re.sub('[^0-9a-f]', '', re.sub('^[\\s\\S]*?\n' + S + '*[0-9]+' + S + '*\n', '', text, count=1), flags=re.I | re.ASCII)
    return bytes(int(hexdigits[i * 2:i * 2 + 2], 16) for i in range(len(hexdigits) >> 1))


def inspect_png(b, rec):
    p = parse_png(b)
    rec['png'] = p
    if p['ihdr']:
        rec['storedWidth'], rec['storedHeight'] = p['ihdr']['width'], p['ihdr']['height']
        rec['hasAlpha'] = p['ihdr']['colourType'] in (4, 6)
        rec['bitDepth'] = p['ihdr']['depth']
    else:
        rec['problems'].append(_problem('stop', 'no-frame', 'This PNG has no header chunk; it is damaged.'))
    if p['truncated']:
        rec['problems'].append(_problem('warn', 'truncated', 'The file is cut short. Part of the picture may be missing.'))
    if p['badCrc']:
        rec['problems'].append(_problem('warn', 'damaged', str(p['badCrc']) + ' part' + ('' if p['badCrc'] == 1 else 's') + ' of this PNG fail their checksum; the file has been damaged.'))
    for ch in p['chunks']:
        t = ch['type']
        if t == 'tRNS':
            rec['hasAlpha'] = True
        if t == 'acTL':
            rec['animated'] = True
            rec['frames'] = rd32(b, ch['start'])
        if t in ('tEXt', 'zTXt', 'iTXt'):
            rec['metaBytes'] += ch['len'] + 12
            tx = png_text(b, ch)
            if not tx:
                continue
            if tx['key'] == 'XML:com.adobe.xmp':
                rec['xmpText'] += tx['text']
            elif re.match(r'Raw profile type (exif|APP1)\Z', tx['key'], re.I | re.ASCII):
                raw = _raw_profile_exif(tx['text'])
                t2 = parse_tiff(raw, 6 if starts_with_ascii(raw, 0, 'Exif\x00\x00') else 0)
                if t2['ok'] and not rec['exif']:
                    rec['exifRaw'], rec['exif'] = t2, t2['summary']
            else:
                rec['texts'].append(tx)
        if t == 'eXIf':
            rec['metaBytes'] += ch['len'] + 12
            at = ch['start'] + 6 if starts_with_ascii(b, ch['start'], 'Exif\x00\x00') else ch['start']
            rec['exifRaw'] = parse_tiff(b[:ch['end']], at)
            rec['exif'] = rec['exifRaw']['summary']
        if t == 'iCCP':
            z = _find(b, 0, ch['start'])
            rec['iccName'] = latin1(b, ch['start'], z) if ch['start'] < z < ch['end'] else 'embedded profile'
        if t == 'tIME':
            s = ch['start']
            rec['pngTime'] = js_str(rd16(b, s)) + '-' + pad2(_at(b, s + 2)) + '-' + pad2(_at(b, s + 3)) + ' ' + pad2(_at(b, s + 4)) + ':' + pad2(_at(b, s + 5))
        if t == 'caBX':
            rec['contentCredentials'] = True
            rec['metaBytes'] += ch['len'] + 12


# ---------------------------------------------------------------------------
# WebP: RIFF chunks.
# ---------------------------------------------------------------------------

def parse_webp(data):
    b = to_bytes(data)
    r = {'chunks': [], 'width': 0, 'height': 0, 'flags': 0, 'truncated': False, 'riffSize': rd32(b, 4, True)}
    o = 12
    while o + 8 <= len(b):
        typ = latin1(b, o, o + 4)
        ln = rd32(b, o + 4, True)
        start, end = o + 8, o + 8 + ln
        if end > len(b):
            r['truncated'] = True
            r['chunks'].append({'type': typ, 'offset': o, 'start': start, 'end': len(b), 'len': ln, 'cut': True})
            break
        r['chunks'].append({'type': typ, 'offset': o, 'start': start, 'end': end, 'len': ln})
        if typ == 'VP8X' and ln >= 10:
            r['flags'] = b[start]
            r['width'], r['height'] = rd24le(b, start + 4) + 1, rd24le(b, start + 7) + 1
        elif typ == 'VP8 ' and ln >= 10 and not r['width']:
            r['width'], r['height'] = rd16(b, start + 6, True) & 0x3FFF, rd16(b, start + 8, True) & 0x3FFF
        elif typ == 'VP8L' and ln >= 5 and not r['width']:
            v = rd32(b, start + 1, True)
            r['width'], r['height'] = (v & 0x3FFF) + 1, ((v >> 14) & 0x3FFF) + 1
        o = end + (ln & 1)
    if r['riffSize'] + 8 > len(b):
        r['truncated'] = True
    return r


def inspect_webp(b, rec):
    w = parse_webp(b)
    rec['webp'] = w
    rec['storedWidth'], rec['storedHeight'] = w['width'], w['height']
    if not w['width']:
        rec['problems'].append(_problem('stop', 'no-frame', 'No picture data was found in this WebP; it is damaged.'))
    if w['truncated']:
        rec['problems'].append(_problem('warn', 'truncated', 'The file is cut short. Part of the picture may be missing.'))
    rec['hasAlpha'] = bool(w['flags'] & 0x10) or any(c['type'] == 'ALPH' for c in w['chunks'])
    frames = sum(1 for c in w['chunks'] if c['type'] == 'ANMF')
    if frames:
        rec['frames'] = frames
    for ch in w['chunks']:
        if ch['type'] == 'ANIM':
            rec['animated'] = True
        if ch['type'] == 'EXIF':
            rec['metaBytes'] += ch['len'] + 8
            at = ch['start'] + 6 if starts_with_ascii(b, ch['start'], 'Exif\x00\x00') else ch['start']
            rec['exifRaw'] = parse_tiff(b[:ch['end']], at)
            rec['exif'] = rec['exifRaw']['summary']
        if ch['type'] == 'XMP ':
            rec['metaBytes'] += ch['len'] + 8
            rec['xmpText'] += utf8(b, ch['start'], ch['end'])
        if ch['type'] == 'ICCP':
            rec['iccName'] = icc_name(b[ch['start']:ch['end']]) or 'embedded profile'


# ---------------------------------------------------------------------------
# GIF: blocks.
# ---------------------------------------------------------------------------

def skip_sub_blocks(b, o):
    while o < len(b):
        n = b[o]
        if n == 0:
            return o + 1
        o += n + 1
    return -1


def parse_gif(data):
    b = to_bytes(data)
    r = {'width': rd16(b, 6, True), 'height': rd16(b, 8, True), 'frames': 0, 'comments': [], 'blocks': [], 'truncated': False, 'xmp': False, 'trailer': False}
    o = 13
    if _z(b, 10) & 0x80:
        o += 3 * (1 << ((b[10] & 7) + 1))
    while o < len(b):
        c = b[o]
        if c == 0x3B:
            r['trailer'] = True
            r['blocks'].append({'kind': 'trailer', 'start': o, 'end': o + 1})
            break
        if c == 0x21:
            label = _at(b, o + 1)
            kind = 'ext'
            if label == 0xFE:
                kind = 'comment'
            elif label == 0xF9:
                kind = 'gce'
            elif label == 0xFF:
                ident = latin1(b, o + 3, o + 14)
                kind = 'xmp' if ident.startswith('XMP Data') else 'loop' if ident.startswith(('NETSCAPE', 'ANIMEXTS')) else 'app'
            end = skip_sub_blocks(b, o + 2)
            if end < 0:
                r['truncated'] = True
                break
            if kind == 'comment':
                parts, p = [], o + 2
                while p < end - 1:
                    n = b[p]
                    parts.append(latin1(b, p + 1, p + 1 + n))
                    p += n + 1
                r['comments'].append(js_trim(''.join(parts)))
            if kind == 'xmp':
                r['xmp'] = True
            r['blocks'].append({'kind': kind, 'start': o, 'end': end})
            o = end
        elif c == 0x2C:
            p = o + 10
            if _z(b, o + 9) & 0x80:
                p += 3 * (1 << ((b[o + 9] & 7) + 1))
            end = skip_sub_blocks(b, p + 1)
            if end < 0:
                r['truncated'] = True
                break
            r['frames'] += 1
            r['blocks'].append({'kind': 'image', 'start': o, 'end': end})
            o = end
        else:
            r['truncated'] = True
            break
    if not r['trailer']:
        r['truncated'] = True
    return r


def inspect_gif(b, rec):
    g = parse_gif(b)
    rec['gif'] = g
    rec['storedWidth'], rec['storedHeight'] = g['width'], g['height']
    rec['frames'] = g['frames']
    rec['animated'] = g['frames'] > 1
    rec['hasAlpha'] = 'maybe'
    rec['comments'].extend(c for c in g['comments'] if c)
    for bl in g['blocks']:
        if bl['kind'] in ('comment', 'xmp'):
            rec['metaBytes'] += bl['end'] - bl['start']
    if g['xmp']:
        rec['xmpPresentNoText'] = True
    if g['truncated']:
        rec['problems'].append(_problem('warn', 'truncated', 'The file is cut short. Some frames may be missing.'))


# ---------------------------------------------------------------------------
# HEIC and AVIF: ISO boxes. The metadata can be read even without a decoder.
# ---------------------------------------------------------------------------

def boxes(b, s, e):
    out, o = [], s
    while o + 8 <= e:
        size = rd32(b, o)
        typ = latin1(b, o + 4, o + 8)
        hdr = 8
        if size == 1:
            if o + 16 > e:
                break
            size = rd32(b, o + 8) * 4294967296 + rd32(b, o + 12)
            hdr = 16
        elif size == 0:
            size = e - o
        if size < hdr or o + size > e:
            out.append({'type': typ, 'start': o + hdr, 'end': e, 'offset': o, 'cut': True})
            break
        out.append({'type': typ, 'start': o + hdr, 'end': o + size, 'offset': o})
        o += size
    return out


def read_uint_n(b, o, n):
    if n == 0:
        return 0
    if n == 4:
        return rd32(b, o)
    if n == 8:
        return rd32(b, o) * 4294967296 + rd32(b, o + 4)
    if n == 2:
        return rd16(b, o)
    v = _at(b, o)
    return NAN if v is None else v


def _first_box(items, typ):
    return next((x for x in items if x['type'] == typ), None)


def parse_heif(data):
    b = to_bytes(data)
    r = {'brand': '', 'width': 0, 'height': 0, 'rotation': 0, 'exif': None, 'xmp': '', 'items': 0, 'truncated': False}
    top = boxes(b, 0, len(b))
    ftyp = _first_box(top, 'ftyp')
    if ftyp:
        r['brand'] = js_trim(latin1(b, ftyp['start'], ftyp['start'] + 4))
    if any(x.get('cut') for x in top):
        r['truncated'] = True
    meta = _first_box(top, 'meta')
    if not meta:
        return r
    kids = boxes(b, meta['start'] + 4, meta['end'])
    pitm = _first_box(kids, 'pitm')
    primary = 0
    if pitm:
        primary = rd16(b, pitm['start'] + 4) if _at(b, pitm['start']) == 0 else rd32(b, pitm['start'] + 4)
    items = {}  # keyed the way JavaScript keys an object by number ('1', '2', 'NaN')
    iinf = _first_box(kids, 'iinf')
    if iinf:
        v = _at(b, iinf['start'])
        cnt = rd16(b, iinf['start'] + 4) if v == 0 else rd32(b, iinf['start'] + 4)
        entries = [x for x in boxes(b, iinf['start'] + 4 + (2 if v == 0 else 4), iinf['end']) if x['type'] == 'infe']
        r['items'] = cnt
        for infe in entries:
            iv = _at(b, infe['start'])
            if iv is not None and iv < 2:
                continue
            item_id = rd16(b, infe['start'] + 4) if iv == 2 else rd32(b, infe['start'] + 4)
            at = infe['start'] + 4 + (2 if iv == 2 else 4) + 2
            itype = latin1(b, at, at + 4)
            content = ''
            if itype == 'mime':
                z = _find(b, 0, at + 4)
                if 0 < z < infe['end']:
                    z2 = _find(b, 0, z + 1)
                    content = latin1(b, z + 1, z2 if 0 < z2 < infe['end'] else infe['end'])
            items[js_str(item_id)] = {'type': itype, 'content': content, 'extents': []}
    iloc = _first_box(kids, 'iloc')
    if iloc:
        v = _at(b, iloc['start'])
        p = iloc['start'] + 4
        off_size, len_size, base_size = _z(b, p) >> 4, _z(b, p) & 15, _z(b, p + 1) >> 4
        idx_size = _z(b, p + 1) & 15 if v in (1, 2) else 0
        p += 2
        small = v is not None and v < 2
        cnt = rd16(b, p) if small else rd32(b, p)
        p += 2 if small else 4
        i = 0
        while i < cnt and p < iloc['end']:
            i += 1
            item_id = rd16(b, p) if small else rd32(b, p)
            p += 2 if small else 4
            method = 0
            if v in (1, 2):
                method = rd16(b, p) & 15
                p += 2
            p += 2
            base_off = read_uint_n(b, p, base_size)
            p += base_size
            ext = rd16(b, p)
            p += 2
            exts = []
            for _ in range(ext):
                p += idx_size
                eo = read_uint_n(b, p, off_size)
                p += off_size
                el = read_uint_n(b, p, len_size)
                p += len_size
                exts.append({'offset': base_off + eo, 'length': el})
            it = items.get(js_str(item_id))
            if it and method == 0:
                it['extents'] = exts
    iprp = _first_box(kids, 'iprp')
    if iprp:
        ip = boxes(b, iprp['start'], iprp['end'])
        ipco, ipma = _first_box(ip, 'ipco'), _first_box(ip, 'ipma')
        props = boxes(b, ipco['start'], ipco['end']) if ipco else []
        if ipma:
            v, flags = _at(b, ipma['start']), _z(b, ipma['start'] + 3)
            p = ipma['start'] + 4
            cnt = rd32(b, p)
            p += 4
            i = 0
            while i < cnt and p < ipma['end']:
                i += 1
                small = v is not None and v < 1
                item_id = rd16(b, p) if small else rd32(b, p)
                p += 2 if small else 4
                n = _at(b, p) or 0
                p += 1
                for _ in range(n):
                    if flags & 1:
                        idx = rd16(b, p) & 0x7FFF
                        p += 2
                    else:
                        idx = _z(b, p) & 0x7F
                        p += 1
                    if item_id != primary or not idx or idx - 1 >= len(props):
                        continue
                    pr = props[idx - 1]
                    if pr['type'] == 'ispe':
                        r['width'], r['height'] = rd32(b, pr['start'] + 4), rd32(b, pr['start'] + 8)
                    if pr['type'] == 'irot':
                        r['rotation'] = (_z(b, pr['start']) & 3) * 90
    for k in js_keys(items):
        it = items[k]
        if not it['extents']:
            continue
        ex = it['extents'][0]
        if ex['offset'] + ex['length'] > len(b):
            r['truncated'] = True
            continue
        if it['type'] == 'Exif':
            at = ex['offset'] + 4 + rd32(b, ex['offset'])
            if at < ex['offset'] + ex['length']:
                r['exif'] = parse_tiff(_sub(b, 0, ex['offset'] + ex['length']), at)
        elif it['type'] == 'mime' and 'rdf+xml' in it['content']:
            r['xmp'] = utf8(b, ex['offset'], ex['offset'] + ex['length'])
    return r


def inspect_heif(b, rec):
    h = parse_heif(b)
    rec['heif'] = h
    rec['storedWidth'], rec['storedHeight'] = h['width'], h['height']
    rec['heifRotation'] = h['rotation']
    if h['exif'] and h['exif']['ok']:
        rec['exifRaw'], rec['exif'] = h['exif'], h['exif']['summary']
    if h['xmp']:
        rec['xmpText'] += h['xmp']
    if h['truncated']:
        rec['problems'].append(_problem('warn', 'truncated', 'The file is cut short.'))


def inspect_bmp(b, rec):
    rec['storedWidth'] = abs(_int32(rd32(b, 18, True)))
    rec['storedHeight'] = abs(_int32(rd32(b, 22, True)))
    rec['hasAlpha'] = 'maybe' if rd16(b, 28, True) == 32 else False


def raw_preview(data):
    """The largest JPEG preview a camera saved inside a RAW file, never the RAW data itself
    (often a lossless JPEG that browsers cannot open). None if there is none."""
    b = to_bytes(data)
    found = []

    def add(off, ln):
        if not (isinstance(off, int) and isinstance(ln, int)) or ln <= 0 or off < 8 or off + ln > len(b):
            return
        if b[off] != 0xFF or b[off + 1] != 0xD8:
            return
        f = jpeg_frame_size(b[off:off + ln])
        if not f or f['lossless'] or not f['width'] or not f['height']:
            return
        if any(c['offset'] == off for c in found):
            return
        found.append({'offset': off, 'length': ln, 'width': f['width'], 'height': f['height']})

    tiff = len(b) >= 8 and ((b[0] == 0x49 and b[1] == 0x49) or (b[0] == 0x4D and b[1] == 0x4D))
    if tiff:
        le = b[0] == 0x49
        seen = set()

        def visit(off, depth):
            if not off or off in seen or depth > 5 or off + 2 > len(b):
                return
            seen.add(off)
            ifd = read_ifd(b, 0, off, le, [])
            if not ifd:
                return
            jo, jl = tag_value(ifd, 0x0201), tag_value(ifd, 0x0202)
            comp, so, sc = tag_value(ifd, 0x0103), tag_value(ifd, 0x0111), tag_value(ifd, 0x0117)
            if isinstance(jo, list) and isinstance(jl, list) and jo and jl:
                add(jo[0], jl[0])
            if (isinstance(so, list) and isinstance(sc, list) and len(so) == 1 and sc
                    and isinstance(comp, list) and comp and comp[0] in (6, 7)):
                add(so[0], sc[0])
            jfr = tag_entry(ifd, 0x002E)
            if jfr and jfr['size'] > 4:
                add(jfr['valAt'], jfr['count'])
            subs = tag_value(ifd, 0x014A)
            if isinstance(subs, list):
                for s in subs:
                    visit(s, depth + 1)
            if ifd['next']:
                visit(ifd['next'], depth + 1)

        visit(rd32(b, 4, le), 0)
    elif starts_with_ascii(b, 4, 'ftyp'):
        # Canon CR3 keeps its preview in a box marked PRVW.
        at = b.find(b'PRVW', 0, min(len(b), 4 * 1024 * 1024))
        if at >= 0:
            k = b.find(b'\xff\xd8\xff', at + 4, min(at + 64 + 2, len(b)))
            if k >= 0 and k < min(at + 64, len(b) - 2):
                j = parse_jpeg(b[k:])
                if j['eoi'] > 0:
                    add(k, j['eoi'] + 2)
    found.sort(key=lambda c: (-(c['width'] * c['height']), c['offset']))
    return found[0] if found else None


def inspect_tiff_file(b, rec):
    t = parse_tiff(b, 0)
    if t['ok']:
        rec['exifRaw'], rec['exif'] = t, t['summary']
        rec['storedWidth'], rec['storedHeight'] = t['summary']['width'], t['summary']['height']


# ---------------------------------------------------------------------------
# One file, read in full: kind, size, orientation, problems and hidden details.
# ---------------------------------------------------------------------------

# The groups people choose to keep or remove. "pictures" and "extra" are always removed
# because they cannot be carried over safely.
GROUPS = [
    {'id': 'where', 'label': 'Where it was taken', 'short': 'Location', 'canKeep': True},
    {'id': 'people', 'label': 'Names, authors and contacts', 'short': 'Names', 'canKeep': True},
    {'id': 'serials', 'label': 'Serial numbers and owner', 'short': 'Serial numbers', 'canKeep': True},
    {'id': 'device', 'label': 'Phone or camera and settings', 'short': 'Device', 'canKeep': True},
    {'id': 'when', 'label': 'When it was taken', 'short': 'Date and time', 'canKeep': True},
    {'id': 'pictures', 'label': 'Hidden extra pictures', 'short': 'Extra pictures', 'canKeep': False},
    {'id': 'extra', 'label': 'Edit history, comments and other data', 'short': 'Other data', 'canKeep': False},
]

DEFAULT_POLICY = {'where': False, 'people': False, 'serials': False, 'device': False, 'when': False}


def blank_record(name, size):
    return {
        'name': js_str(name or 'untitled'), 'size': size or 0, 'kind': 'unknown', 'label': '', 'mime': '', 'ext': '',
        'decode': 'no', 'canStrip': False, 'storedWidth': 0, 'storedHeight': 0, 'width': 0, 'height': 0,
        'orientation': 1, 'hasAlpha': False, 'animated': False, 'frames': 1, 'progressive': False, 'cmyk': False,
        'quality': None, 'bitDepth': 8, 'iccName': '', 'exif': None, 'exifRaw': None, 'xmpText': '', 'xmpExtended': 0,
        'xmp': None, 'iptc': None, 'comments': [], 'texts': [], 'contentCredentials': False, 'mpf': False,
        'trailing': None, 'otherAppBytes': 0, 'metaBytes': 0, 'pngTime': '', 'heifRotation': 0,
        'problems': [], 'hidden': [], 'notes': [], 'location': None,
    }


def fmt_coord(g):
    return js_to_fixed(g['lat'], 5) + ', ' + js_to_fixed(g['lon'], 5)


MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']


def plain_date(s):
    """EXIF dates are "YYYY:MM:DD HH:MM:SS"; this gives "28 November 2026 at 14:51"."""
    m = re.match(r'([0-9]{4})[:-]([0-9][0-9])[:-]([0-9][0-9])[ T]([0-9][0-9]):([0-9][0-9])(?::([0-9][0-9]))?', s or '')
    if not m:
        return s or ''
    mi = int(m.group(2)) - 1
    if mi < 0 or mi > 11:
        return s
    return str(int(m.group(3))) + ' ' + MONTHS[mi] + ' ' + m.group(1) + ' at ' + m.group(4) + ':' + m.group(5)


def iso_date(s):
    m = re.match(r'([0-9]{4})[:-]([0-9][0-9])[:-]([0-9][0-9])(?:[ T]([0-9][0-9]):([0-9][0-9])(?::([0-9][0-9]))?)?', s or '')
    if not m:
        return None
    return {'y': m.group(1), 'mo': m.group(2), 'd': m.group(3), 'h': m.group(4) or '00', 'mi': m.group(5) or '00', 's': m.group(6) or '00'}


def human_bytes(n):
    if n < 1000:
        return js_str(n) + ' bytes'
    if n < 1e6:
        return js_to_fixed(n / 1e3, 1 if n < 1e4 else 0) + ' KB'
    if n < 1e9:
        return js_to_fixed(n / 1e6, 2 if n < 1e7 else 1) + ' MB'
    return js_to_fixed(n / 1e9, 2) + ' GB'


def add_hidden(rec, group, key, label, value, why=''):
    if value is None or value == '' or (isinstance(value, list) and not value):
        return
    text = ', '.join(js_str(v) for v in value) if isinstance(value, list) else js_str(value)
    rec['hidden'].append({'group': group, 'key': key, 'label': label, 'value': text, 'why': why or ''})


NOT_IMAGE = {
    'pdf': 'This is a PDF document, not a photo. Save the pages as pictures first, or use a PDF tool.',
    'html': 'This is a saved web page, not a photo. It often happens when a "Save image" link saved the page around the picture instead.',
    'zip': 'This is a zip archive. Unzip it and add the photos inside.',
    'video': 'This is a video file. This tool works on still pictures.',
    'svg': 'This is an SVG drawing (made of shapes, not pixels). It is usually already small; open it in a drawing program to export a PNG.',
    'empty': 'The file is empty (0 bytes). It may not have finished copying.',
    'unknown': 'This does not look like any picture format this tool knows.',
}
SHORT_NOT = {'pdf': 'a PDF, not a photo', 'html': 'a saved web page, not a photo', 'zip': 'a zip archive', 'video': 'a video',
             'svg': 'an SVG drawing', 'empty': 'an empty file', 'unknown': 'not a picture format this tool knows'}
ORIENTATION_WORDS = {2: 'mirrored', 3: 'upside down', 4: 'upside down and mirrored', 5: 'on its side and mirrored',
                     6: 'on its side (turned left)', 7: 'on its side and mirrored', 8: 'on its side (turned right)'}

_INSPECT = {'jpeg': inspect_jpeg, 'png': inspect_png, 'webp': inspect_webp, 'gif': inspect_gif, 'heic': inspect_heif,
            'avif': inspect_heif, 'bmp': inspect_bmp, 'tiff': inspect_tiff_file, 'raw': inspect_tiff_file}


def camera_name(ex):
    """Make and model, without the make twice ("Halden Halden P8" reads "Halden P8")."""
    return re.sub('^(' + NS + '+) \\1 ', '\\1 ', ' '.join(x for x in (ex['make'], ex['model']) if x), count=1)


def _cut160(text):
    return js_slice(text, 0, 160) + ('\u2026' if js_len(text) > 160 else '')


def analyse_file(data, name=None):
    """Reads one file in full: kind, size, orientation, problems and hidden details."""
    b = to_bytes(data)
    rec = blank_record(name, len(b))
    s = sniff(b, name)
    for k in ('kind', 'label', 'mime', 'ext', 'decode', 'canStrip', 'nameExt'):
        rec[k] = s[k]
    rec['notes'].extend(s['notes'])
    try:
        if s['kind'] in _INSPECT:
            _INSPECT[s['kind']](b, rec)
    except Exception as e:  # the app catches everything here too, and says so plainly
        rec['problems'].append(_problem('stop', 'damaged', 'The file could not be read: ' + (str(e) or 'it is damaged') + '.'))
    kind = s['kind']
    if kind in NOT_IMAGE:
        rec['problems'].append(_problem('stop', 'not-image', NOT_IMAGE[kind], SHORT_NOT[kind]))
    if kind == 'heic':
        rec['problems'].append(_problem('decode', 'heic', 'Most browsers cannot open HEIC photos (Safari on a Mac, iPhone or iPad can). The hidden details are listed below. To convert it, open this page in Safari, or use the companion script, or set the iPhone to save photos as "Most Compatible" (Settings, Camera, Formats).',
                                        'HEIC, which this browser cannot open (Safari can, and so can the companion script)'))
    if kind == 'avif':
        rec['notes'].append('AVIF opens in current browsers; the packed copy will be in the format you choose.')
    if kind == 'raw':
        pv = None if any(p['level'] == 'stop' for p in rec['problems']) else raw_preview(b)
        if pv:
            rec['preview'] = pv
            rec['decode'] = 'preview'
            rec['storedWidth'], rec['storedHeight'] = pv['width'], pv['height']
            small = max(pv['width'], pv['height']) < 1600
            rec['problems'].append(_problem(
                'info', 'raw-preview',
                'A camera RAW file. Browsers cannot develop RAW data, so the packed copy is made from the ' + js_str(pv['width']) + ' \u00d7 ' + js_str(pv['height'])
                + ' JPEG the camera saved inside it' + ('. That preview is small; for a bigger copy, export a JPEG from your camera software.' if small else ', the picture the camera showed on its screen.'),
                'packed from the JPEG inside the RAW file'))
        else:
            rec['problems'].append(_problem('stop', 'raw', 'This is a camera RAW file, the unprocessed sensor data, and no usable preview was found inside it. Export a JPEG from your camera software or phone first. Its hidden details are listed below.',
                                            'a camera RAW file with no preview inside; export a JPEG first'))
    if kind == 'tiff':
        rec['problems'].append(_problem('decode', 'tiff', 'Only Safari can open TIFF images in a browser. The hidden details are listed below; in another browser, save it as JPEG or PNG first.',
                                        'TIFF, which only Safari opens'))
    if kind == 'jxl':
        rec['problems'].append(_problem('decode', 'jxl', 'JPEG XL opens only in some browsers (Safari). If it does not show, convert it with the program that made it.',
                                        'JPEG XL, which this browser may not open'))

    if rec['xmpText']:
        rec['xmp'] = parse_xmp(rec['xmpText'])
    ex = rec['exif']
    if ex:
        rec['orientation'] = ex['orientation'] or 1
    if kind in ('heic', 'avif'):
        rec['orientation'] = 1
    swap = 5 <= rec['orientation'] <= 8
    rec['width'] = rec['storedHeight'] if swap else rec['storedWidth']
    rec['height'] = rec['storedWidth'] if swap else rec['storedHeight']
    if kind in ('heic', 'avif') and rec['heifRotation'] in (90, 270):
        rec['width'], rec['height'] = rec['storedHeight'], rec['storedWidth']
    # A RAW file's preview is stored as the sensor saw it; it is turned when drawn.
    if rec.get('preview'):
        rec['previewTurn'] = {3: 180, 6: 90, 8: 270}.get(rec['orientation'], 0)
    if rec['orientation'] != 1:
        rec['notes'].append('The picture is stored ' + ORIENTATION_WORDS[rec['orientation']] + ' with a note telling viewers to turn it. Packed copies are turned the right way for good, so programs that ignore the note show it correctly too.')
    if rec['animated']:
        rec['notes'].append('Animated (' + js_str(rec['frames'] if js_truthy(rec['frames']) else 'several') + ' frames). Shrinking it here would keep only the first frame, so it is packed as it is with its hidden details removed.')

    # Hidden details, grouped.
    x, ip = rec['xmp'], rec['iptc']
    gps = (ex and ex['gps']) or (x and x['gps']) or None
    if gps:
        rec['location'] = {'lat': gps['lat'], 'lon': gps['lon']}
        v = fmt_coord(gps)
        if js_truthy(gps['accuracy']):
            v += ' (to about ' + js_str(max(1, js_round(gps['accuracy']))) + ' m)'
        add_hidden(rec, 'where', 'gps', 'GPS position', v, 'Anyone with the file can put this on a map to the nearest few metres.')
        if gps['alt'] is not None:
            add_hidden(rec, 'where', 'altitude', 'Height above sea level', js_str(gps['alt']) + ' m')
        if gps['direction'] is not None:
            add_hidden(rec, 'where', 'direction', 'Direction the camera faced', js_str(gps['direction']) + '\xb0')
    elif ex and ex['gpsEmpty']:
        add_hidden(rec, 'where', 'gps-empty', 'Empty location tag', 'present but blank', 'Harmless, but removed anyway.')
    if x:
        add_hidden(rec, 'where', 'place', 'Place names', uniq([p for p in (x['location'], x['city'], x['state'], x['country']) if p]))
    if ip:
        add_hidden(rec, 'where', 'iptc-place', 'Place names (IPTC)', uniq([p for p in (ip.get('sublocation'), ip.get('city'), ip.get('province'), ip.get('country')) if p]))

    if ex:
        add_hidden(rec, 'people', 'artist', 'Author', ex['artist'] or ex['xpAuthor'])
        add_hidden(rec, 'people', 'copyright', 'Copyright line', ex['copyright'])
        add_hidden(rec, 'serials', 'owner', 'Camera owner\u2019s name', ex['owner'], 'Typed into the camera\u2019s settings once and written into every photo since.')
        add_hidden(rec, 'serials', 'body-serial', 'Camera serial number', ex['bodySerial'], 'Links every photo from this camera together, and to you if the camera was ever registered, repaired or sold.')
        add_hidden(rec, 'serials', 'lens-serial', 'Lens serial number', ex['lensSerial'])
        add_hidden(rec, 'serials', 'unique-id', 'Unique picture ID', ex['uniqueId'], 'Lets the original and every copy be matched up.')
        add_hidden(rec, 'device', 'camera', 'Phone or camera', camera_name(ex))
        add_hidden(rec, 'device', 'lens', 'Lens', ' '.join(p for p in (ex['lensMake'], ex['lensModel']) if p))
        add_hidden(rec, 'device', 'software', 'Software', ex['software'])
        add_hidden(rec, 'device', 'computer', 'Computer name', ex['hostComputer'], 'Computer names are often a person\u2019s name ("Sam\u2019s MacBook").')
        if ex['exposure']:
            add_hidden(rec, 'device', 'exposure', 'Camera settings', _exposure_text(ex['exposure']))
        add_hidden(rec, 'when', 'taken', 'Taken', plain_date(ex['dateTaken'] or ex['dateTime']) + (' (UTC' + ex['offsetTime'] + ')' if ex['offsetTime'] else ''))
        if ex['dateTime'] and ex['dateTaken'] and ex['dateTime'] != ex['dateTaken']:
            add_hidden(rec, 'when', 'modified', 'Last changed', plain_date(ex['dateTime']))
        if ex['gps'] and ex['gps']['date']:
            add_hidden(rec, 'when', 'gps-date', 'Satellite date', ex['gps']['date'].replace(':', '-'))
        add_hidden(rec, 'extra', 'description', 'Caption', ex['description'] or ex['xpTitle'] or ex['xpSubject'])
        add_hidden(rec, 'extra', 'comment', 'Comment', ex['userComment'] or ex['xpComment'])
        add_hidden(rec, 'extra', 'tags', 'Tags', ex['xpKeywords'])
        if ex['makerNoteBytes']:
            add_hidden(rec, 'extra', 'makernote', 'Maker notes', human_bytes(ex['makerNoteBytes']) + ' of private camera-maker data', 'Often includes more serial numbers, internal temperatures and face-detection data.')
        if ex['thumbnail']:
            _add_thumbnail(rec, ex['thumbnail'])
    if x:
        add_hidden(rec, 'people', 'creator', 'Creator', x['creators'])
        add_hidden(rec, 'people', 'rights', 'Rights', x['rights'])
        add_hidden(rec, 'people', 'tagged', 'People tagged in it', x['people'], 'Names given to faces in a photo app, saved into the file.')
        add_hidden(rec, 'people', 'contact', 'Contact details', x['contact'])
        add_hidden(rec, 'device', 'creator-tool', 'Made with', x['creatorTool'])
        if x['historySteps']:
            n = x['historySteps']
            add_hidden(rec, 'extra', 'history', 'Edit history', str(n) + ' saved step' + ('' if n == 1 else 's') + (' in ' + ', '.join(x['historyAgents']) if x['historyAgents'] else ''), 'A record of how the picture was edited.')
        if x['documentIds']:
            n = len(x['documentIds'])
            add_hidden(rec, 'serials', 'document-id', 'Document IDs', str(n) + ' ID' + ('' if n == 1 else 's') + ' linking this copy to its original', 'An edited copy can be matched to the original photo through these.')
        add_hidden(rec, 'extra', 'xmp-title', 'Title', x['title'])
        add_hidden(rec, 'extra', 'xmp-description', 'Description', x['description'])
        add_hidden(rec, 'extra', 'keywords', 'Keywords', x['keywords'])
        if x['rawSettings']:
            add_hidden(rec, 'extra', 'raw-settings', 'Editing settings', 'saved by a RAW editor')
        if x['motionPhoto'] and not rec['trailing']:
            add_hidden(rec, 'pictures', 'motion-flag', 'Motion photo marker', 'says a video clip belongs to this photo')
    if ip:
        add_hidden(rec, 'people', 'byline', 'Byline (IPTC)', ', '.join(p for p in (ip.get('byline'), ip.get('bylineTitle')) if p))
        add_hidden(rec, 'people', 'iptc-copyright', 'Copyright (IPTC)', ip.get('copyright'))
        add_hidden(rec, 'people', 'iptc-contact', 'Contact (IPTC)', ip.get('contact'))
        add_hidden(rec, 'people', 'iptc-writer', 'Caption writer (IPTC)', ip.get('writer'))
        add_hidden(rec, 'extra', 'iptc-caption', 'Caption (IPTC)', ip.get('caption') or ip.get('headline'))
        add_hidden(rec, 'extra', 'iptc-keywords', 'Keywords (IPTC)', ip['keywords'])
    for c in rec['comments']:
        add_hidden(rec, 'extra', 'file-comment', 'File comment', c)
    for t in rec['texts']:
        key = t['key']
        if re.match(r'(?:parameters|prompt|workflow|Dream|sd-metadata)\Z', key, re.I | re.ASCII):
            add_hidden(rec, 'extra', 'ai-prompt', 'Image generator prompt', _cut160(t['text']), 'Image generators save the full prompt and settings inside the PNG.')
        elif re.match(r'(author|copyright|disclaimer)\Z', key, re.I | re.ASCII):
            add_hidden(rec, 'people', 'png-' + key.lower(), key, t['text'])
        elif re.match(r'creation time\Z', key, re.I | re.ASCII):
            add_hidden(rec, 'when', 'png-created', 'Created', t['text'])
        elif re.match(r'software\Z', key, re.I | re.ASCII):
            add_hidden(rec, 'device', 'png-software', 'Software', t['text'])
        else:
            add_hidden(rec, 'extra', 'png-text', 'Text "' + key + '"', _cut160(t['text']))
    if rec['pngTime']:
        add_hidden(rec, 'when', 'png-time', 'Last saved', rec['pngTime'])
    tr = rec['trailing']
    if tr and tr['kind'] != 'padding':
        k = tr['kind']
        label = {'video': 'Video clip after the picture', 'image': 'Second picture after the photo', 'samsung': 'Phone maker\u2019s extra data'}.get(k, 'Unknown data after the picture')
        why = {'video': 'A motion or live photo: a short clip of the moments around the shot, with sound on some phones.',
               'image': 'Often a depth map or a larger preview; it can show more than the photo itself.'}.get(k, 'Bytes stored after the end of the picture that viewers do not show.')
        add_hidden(rec, 'pictures', 'trailing', label, human_bytes(tr['bytes']), why)
    if rec['mpf'] and not (tr and tr['kind'] == 'image'):
        add_hidden(rec, 'pictures', 'mpf', 'Multi-picture index', 'points to extra pictures stored in the file')
    if rec['contentCredentials']:
        add_hidden(rec, 'extra', 'c2pa', 'Content Credentials', 'a signed record of how the picture was made or edited', 'Some cameras and AI tools add these. Removing them is a choice: they can prove where a picture came from.')
    if rec['xmpExtended']:
        add_hidden(rec, 'extra', 'xmp-extended', 'Extended XMP', human_bytes(rec['xmpExtended']))
    if rec.get('xmpPresentNoText'):
        add_hidden(rec, 'extra', 'gif-xmp', 'XMP metadata', 'present')
    if rec['otherAppBytes'] > 0:
        add_hidden(rec, 'extra', 'app-data', 'Other maker data', human_bytes(rec['otherAppBytes']))

    # Extra problems worth saying in words.
    if rec.get('thumbMismatch'):
        rec['problems'].append(_problem('warn', 'thumb', 'The preview hidden inside this file is a different shape from the photo. It may still show what was cropped out. Packing removes it.'))
    if rec['cmyk']:
        rec['notes'].append('Saved in print colours (CMYK). Browsers convert it for the screen, so colours may shift slightly in the packed copy.')
    if rec['iccName'] and re.search('p3|adobe rgb|prophoto', rec['iccName'], re.I | re.ASCII):
        rec['notes'].append('Uses a wide colour space (' + rec['iccName'] + '). The packed copy is converted to standard sRGB, which every screen shows correctly; the most saturated colours may soften a little.')
    sw, sh = rec['storedWidth'], rec['storedHeight']
    if _isnum(sw) and _isnum(sh) and sw * sh > 100e6:
        rec['notes'].append('Very large picture (' + js_str(js_round(sw * sh / 1e6)) + ' megapixels). It is shrunk while it is read to save memory.')
    if js_truthy(rec['quality']) and rec['quality'] < 75 and kind == 'jpeg':
        rec['notes'].append('Already saved at a low quality (about ' + js_str(rec['quality']) + '). Saving it again lower would show; it is better resized than squeezed.')
    rec['hiddenBytes'] = rec['metaBytes'] + (tr['bytes'] if tr else 0)
    return rec


def _exposure_text(e):
    parts = []
    t = e['time']
    if js_truthy(t):
        t0, t1 = _idx(t, 0), _idx(t, 1)
        if js_truthy(t0) and js_truthy(t1):
            parts.append(js_to_fixed(t0 / t1, 1) + ' s' if t0 / t1 >= 1 else '1/' + js_str(js_round(t1 / t0)) + ' s')
        else:
            parts.append('')
    if js_truthy(e['fnumber']):
        parts.append('f/' + js_to_fixed(ratio(e['fnumber']), 1))
    if js_truthy(e['iso']):
        parts.append('ISO ' + js_str(e['iso']))
    if js_truthy(e['focal']):
        parts.append(js_str(js_round(ratio(e['focal']) * 10) / 10) + ' mm')
    return ', '.join(p for p in parts if p)


def _add_thumbnail(rec, th):
    tw = th.get('width')
    v = (js_str(tw) + ' \xd7 ' + js_str(th['height']) + ' preview' if js_truthy(tw) else 'small preview') + ', ' + human_bytes(th['length'])
    why = 'A small copy of the picture kept for quick previews.'
    w, h, sw, sh = rec['width'], rec['height'], rec['storedWidth'], rec['storedHeight']
    if js_truthy(tw) and js_truthy(w) and js_truthy(h) and all(_isnum(n) for n in (w, h, sw, sh)):
        a1, a2, a2s = js_div(tw, th['height']), w / h, js_div(sw, sh)
        if abs(a1 - a2) / a2 > 0.06 and js_div(abs(a1 - a2s), a2s) > 0.06:
            rec['thumbMismatch'] = True
            v += ' with a different shape from the photo'
            why = 'The preview is a different shape from the photo, so it was probably not updated after cropping: it may still show what you cropped out.'
    add_hidden(rec, 'pictures', 'thumbnail', 'Embedded preview', v, why)


def hidden_by_group(rec):
    out = {g['id']: [] for g in GROUPS}
    for h in rec['hidden']:
        out.setdefault(h['group'], []).append(h)
    return out


# ---------------------------------------------------------------------------
# Across the batch: where photos cluster, and which share a camera.
# ---------------------------------------------------------------------------

def haversine(a, b):
    r, to_r = 6371008.8, math.pi / 180
    d_lat, d_lon = (b['lat'] - a['lat']) * to_r, (b['lon'] - a['lon']) * to_r
    s1, s2 = math.sin(d_lat / 2), math.sin(d_lon / 2)
    s = s1 * s1 + math.cos(a['lat'] * to_r) * math.cos(b['lat'] * to_r) * s2 * s2
    return 2 * r * math.asin(min(1, math.sqrt(s)))


def cluster_places(records, threshold=150):
    pts = [{'i': i, 'name': r['name'], 'lat': r['location']['lat'], 'lon': r['location']['lon']} for i, r in enumerate(records) if r['location']]
    parent = list(range(len(pts)))

    def find(i):
        root = i
        while parent[root] != root:
            root = parent[root]
        while parent[i] != root:
            parent[i], i = root, parent[i]
        return root
    for a in range(len(pts)):
        for c in range(a + 1, len(pts)):
            if haversine(pts[a], pts[c]) <= threshold:
                parent[find(a)] = find(c)
    groups = {}
    for i, p in enumerate(pts):
        groups.setdefault(find(i), []).append(p)
    out = []
    for k in sorted(groups):
        g = groups[k]
        lat = lon = spread = 0
        for p in g:
            lat += p['lat']
        for p in g:
            lon += p['lon']
        c = {'lat': round6(lat / len(g)), 'lon': round6(lon / len(g))}
        for p in g:
            spread = max(spread, haversine(c, p))
        out.append({'lat': c['lat'], 'lon': c['lon'], 'count': len(g), 'spread': js_round(spread), 'files': [p['name'] for p in g], 'indexes': [p['i'] for p in g]})
    out.sort(key=functools.cmp_to_key(lambda a, b: (b['count'] - a['count']) or _cmp(a['files'][0], b['files'][0])))
    for c in out:
        c['fromFirst'] = js_round(haversine(out[0], c))
    return out


def shared_serials(records):
    by = {}
    for r in records:
        s = r['exif'] and r['exif']['bodySerial']
        if s:
            by.setdefault(s, []).append(r['name'])
    return [{'serial': k, 'files': by[k]} for k in sorted(by, key=u16key)]


def batch_summary(records):
    names = []
    for r in records:
        names.extend(h['value'] for h in r['hidden'] if h['group'] == 'people' or h['key'] == 'owner')
    return {
        'files': len(records),
        'bytes': sum(r['size'] for r in records),
        'hiddenBytes': sum(r.get('hiddenBytes') or 0 for r in records),
        'withLocation': sum(1 for r in records if r['location']),
        'places': cluster_places(records),
        'serials': shared_serials(records),
        'counts': {g['id']: sum(1 for r in records if any(h['group'] == g['id'] for h in r['hidden'])) for g in GROUPS},
        'names': uniq(names),
        'unreadable': sum(1 for r in records if any(p['level'] == 'stop' for p in r['problems'])),
        'needsBrowser': sum(1 for r in records if any(p['level'] == 'decode' for p in r['problems'])),
        'thumbMismatch': sum(1 for r in records if r.get('thumbMismatch')),
        'rotated': sum(1 for r in records if r['orientation'] != 1),
        'animated': sum(1 for r in records if r['animated']),
    }


# ---------------------------------------------------------------------------
# Writing EXIF: keeps the turn-the-picture note (and anything the person chooses
# to keep) when everything else is removed, and builds the samples.
# ---------------------------------------------------------------------------

def encode_tiff_value(typ, value):
    if typ == 2:
        return encode_utf8(js_str(value)) + b'\x00'
    if typ in (1, 6, 7):
        return value if isinstance(value, bytes) else bytes(v & 0xFF for v in value)
    vals = value if isinstance(value, list) else [value]
    size = TYPE_SIZE[typ]
    out = bytearray(size * len(vals))
    for i, v in enumerate(vals):
        o = i * size
        if typ in (3, 8):
            out[o:o + 2] = be16(v & 0xFFFF)
        elif typ in (4, 9):
            out[o:o + 4] = be32(v)
        elif typ in (5, 10):
            out[o:o + 4] = be32(v[0])
            out[o + 4:o + 8] = be32(v[1])
    return bytes(out)


def build_tiff(spec):
    """spec: {'ifd0': [[tag, type, value]], 'exif': [...], 'gps': [...], 'thumbnail': bytes}"""
    def mk(items):
        out = []
        for e in items or []:
            data = encode_tiff_value(e[1], e[2])
            count = len(data) if e[1] in (2, 1, 6, 7) else len(data) // TYPE_SIZE[e[1]]
            out.append({'tag': e[0], 'type': e[1], 'count': count, 'data': data})
        return sorted(out, key=lambda x: x['tag'])
    exif, gps = mk(spec.get('exif')), mk(spec.get('gps'))
    ifd0_list = list(spec.get('ifd0') or [])
    if exif:
        ifd0_list.append([0x8769, 4, [0]])
    if gps:
        ifd0_list.append([0x8825, 4, [0]])
    ifd0 = mk(ifd0_list)
    thumb = spec.get('thumbnail') or None
    ifd1 = mk([[0x0103, 3, [6]], [0x0201, 4, [0]], [0x0202, 4, [len(thumb)]]]) if thumb else []
    dirs = [{'name': 'ifd0', 'entries': ifd0}]
    for name, entries in (('exif', exif), ('gps', gps), ('ifd1', ifd1)):
        if entries:
            dirs.append({'name': name, 'entries': entries})
    pos = 8
    for d in dirs:
        d['at'] = pos
        pos += 2 + 12 * len(d['entries']) + 4
        for e in d['entries']:
            if len(e['data']) > 4:
                e['off'] = pos
                pos += len(e['data']) + (len(e['data']) & 1)
    thumb_at = pos
    if thumb:
        pos += len(thumb)
    at = {d['name']: d['at'] for d in dirs}
    for d in dirs:
        for e in d['entries']:
            if d['name'] == 'ifd0' and e['tag'] == 0x8769:
                e['data'] = be32(at.get('exif', 0))
            if d['name'] == 'ifd0' and e['tag'] == 0x8825:
                e['data'] = be32(at.get('gps', 0))
            if d['name'] == 'ifd1' and e['tag'] == 0x0201:
                e['data'] = be32(thumb_at)
    out = bytearray(pos)
    out[0:8] = b'MM\x00\x2a\x00\x00\x00\x08'
    for d in dirs:
        o = d['at']
        out[o:o + 2] = be16(len(d['entries']))
        o += 2
        for e in d['entries']:
            out[o:o + 2] = be16(e['tag'])
            out[o + 2:o + 4] = be16(e['type'])
            out[o + 4:o + 8] = be32(e['count'])
            if len(e['data']) <= 4:
                out[o + 8:o + 8 + len(e['data'])] = e['data']
            else:
                out[o + 8:o + 12] = be32(e['off'])
                out[e['off']:e['off'] + len(e['data'])] = e['data']
            o += 12
        out[o:o + 4] = be32(at['ifd1'] if d['name'] == 'ifd0' and ifd1 else 0)
    if thumb:
        out[thumb_at:thumb_at + len(thumb)] = thumb
    return bytes(out)


def exif_app1(tiff):
    ln = 2 + 6 + len(tiff)
    if ln > 65535:
        raise ValueError('The EXIF block is too large for a JPEG segment.')
    return b'\xff\xe1' + be16(ln) + b'Exif\x00\x00' + tiff


def gps_rationals(deg):
    a = abs(deg)
    d = math.floor(a)
    mf = (a - d) * 60
    m = math.floor(mf)
    s = js_round((mf - m) * 60 * 10000)
    return [[d, 1], [m, 1], [s, 10000]]


def _maker_note(n):
    # JavaScript multiplies in doubles, which round above 2**53; the bytes must match.
    out, s = bytearray(n), 12345
    for i in range(n):
        s = int(float(s) * 1103515245.0 + 12345.0) & 0x7FFFFFFF
        out[i] = (s >> 16) & 255
    return bytes(out)


def _null0(v):
    """null counts as 0 in JavaScript arithmetic."""
    return 0 if v is None else v


def exif_spec_from_fields(f):
    """Friendly fields (used to build the samples) to an EXIF spec."""
    ifd0, exif, gps = [], [], []
    g = f.get
    for key, tag in (('make', 0x010F), ('model', 0x0110)):
        if g(key):
            ifd0.append([tag, 2, g(key)])
    if g('orientation') and g('orientation') != 1:
        ifd0.append([0x0112, 3, [g('orientation')]])
    for key, tag in (('software', 0x0131), ('dateTime', 0x0132), ('artist', 0x013B), ('hostComputer', 0x013C), ('copyright', 0x8298), ('description', 0x010E)):
        if g(key):
            ifd0.append([tag, 2, g(key)])
    e = g('exposure')
    if e:
        if e.get('time'):
            exif.append([0x829A, 5, [e['time']]])
        if e.get('fnumber'):
            exif.append([0x829D, 5, [e['fnumber']]])
        if e.get('iso'):
            exif.append([0x8827, 3, [e['iso']]])
        if e.get('focal'):
            exif.append([0x920A, 5, [e['focal']]])
    if g('dateTaken'):
        exif.append([0x9003, 2, g('dateTaken')])
        exif.append([0x9004, 2, g('dateTaken')])
    if g('offset'):
        exif.append([0x9011, 2, g('offset')])
    if g('makerNoteBytes'):
        exif.append([0x927C, 7, _maker_note(g('makerNoteBytes'))])
    if g('userComment'):
        exif.append([0x9286, 7, ascii_bytes('ASCII\x00\x00\x00') + ascii_bytes(g('userComment'))])
    for key, tag in (('uniqueId', 0xA420), ('owner', 0xA430), ('bodySerial', 0xA431), ('lensModel', 0xA434), ('lensSerial', 0xA435)):
        if g(key):
            exif.append([tag, 2, g(key)])
    p = g('gps')
    if p:
        gps.append([0x0000, 1, [2, 3, 0, 0]])
        gps.append([0x0001, 2, 'S' if p['lat'] < 0 else 'N'])
        gps.append([0x0002, 5, gps_rationals(p['lat'])])
        gps.append([0x0003, 2, 'W' if p['lon'] < 0 else 'E'])
        gps.append([0x0004, 5, gps_rationals(p['lon'])])
        if 'alt' in p:
            gps.append([0x0005, 1, [1 if _null0(p['alt']) < 0 else 0]])
            gps.append([0x0006, 5, [[js_round(abs(_null0(p['alt'])) * 10), 10]]])
        if 'direction' in p:
            gps.append([0x0010, 2, 'T'])
            gps.append([0x0011, 5, [[js_round(_null0(p['direction']) * 100), 100]]])
        if p.get('date'):
            gps.append([0x001D, 2, p['date']])
        if 'accuracy' in p:
            gps.append([0x001F, 5, [[js_round(_null0(p['accuracy']) * 10), 10]]])
    return {'ifd0': ifd0, 'exif': exif, 'gps': gps, 'thumbnail': g('thumbnail') or None}


# Which EXIF tags each keep-choice carries over.
KEEP_TAGS = {
    'when': {'ifd0': [], 'exif': [0x9003, 0x9011]},
    'device': {'ifd0': [0x010F, 0x0110, 0x0131], 'exif': [0x829A, 0x829D, 0x8827, 0x920A, 0xA405, 0xA433, 0xA434]},
    'people': {'ifd0': [0x013B, 0x8298, 0x9C9D], 'exif': []},
    'serials': {'ifd0': [0xA431], 'exif': [0xA430, 0xA431, 0xA435, 0xA420]},
}


def copy_entry(b, e):
    v = e['value']
    if isinstance(v, dict):
        v = b[v['bytesAt']:v['bytesAt'] + v['length']]
    if e['type'] in (5, 10, 3, 4, 8, 9) and isinstance(v, list) and len(v) < e['count']:
        return None
    return [e['tag'], e['type'], v]


def kept_exif_spec(b, rec, policy, rotate_note):
    """The EXIF to write into a cleaned copy. `rotate_note` keeps the orientation tag
    (lossless copies keep the pixels as stored, so they still need it)."""
    raw = rec['exifRaw']
    spec = {'ifd0': [], 'exif': [], 'gps': []}
    o = rec['orientation'] or 1
    if rotate_note and o != 1:
        spec['ifd0'].append([0x0112, 3, [o]])
    if raw and raw['ok']:
        for grp in ('when', 'device', 'people', 'serials'):
            if not policy or not js_truthy(policy.get(grp)):
                continue
            for where in ('ifd0', 'exif'):
                ifd = raw['ifds'].get(where)
                if not ifd:
                    continue
                for tag in KEEP_TAGS[grp][where]:
                    e = tag_entry(ifd, tag)
                    if not e:
                        continue
                    c = copy_entry(b, e)
                    if c and not any(x[0] == tag for x in spec[where]):
                        spec[where].append(c)
        if policy and js_truthy(policy.get('where')) and raw['ifds'].get('gps'):
            # The satellite date and time belong to "when", so they stay only if that is kept too.
            for e in raw['ifds']['gps']['entries']:
                if e['tag'] in (0x0007, 0x001D) and not js_truthy(policy.get('when')):
                    continue
                c = copy_entry(b, e)
                if c:
                    spec['gps'].append(c)
    if not spec['ifd0'] and not spec['exif'] and not spec['gps']:
        return None
    return spec


# ---------------------------------------------------------------------------
# Removing hidden details without touching the picture (no re-saving, no quality loss).
# ---------------------------------------------------------------------------

PNG_KEEP = ['IHDR', 'PLTE', 'IDAT', 'IEND', 'tRNS', 'gAMA', 'cHRM', 'sRGB', 'iCCP', 'sBIT', 'pHYs', 'bKGD', 'acTL', 'fcTL', 'fdAT', 'cICP', 'mDCv', 'cLLi']


def png_chunk(typ, data):
    body = ascii_bytes(typ) + bytes(data)
    return be32(len(data)) + body + be32(crc32(body))


def _riff(chunks):
    parts = []
    for typ, data in chunks:
        parts += [ascii_bytes(typ), le32(len(data)), bytes(data)]
        if len(data) & 1:
            parts.append(b'\x00')
    body = b''.join(parts)
    return b'RIFF' + le32(len(body) + 4) + b'WEBP' + body


def strip_bytes(data, rec=None, policy=None):
    """Removes hidden details losslessly. Returns {'bytes': bytes or None, 'notes': [...]}."""
    b = to_bytes(data)
    rec = rec or analyse_file(b, 'file')
    notes = []
    spec = kept_exif_spec(b, rec, policy, True)
    kind = rec['kind']
    if kind == 'jpeg':
        j = rec.get('jpeg') or parse_jpeg(b)
        app1 = exif_app1(build_tiff(spec)) if spec else None
        parts, wrote = [b'\xff\xd8'], False
        for seg in j['segments']:
            is_app = 0xE0 <= seg['marker'] <= 0xEF or seg['marker'] == 0xFE
            if is_app and seg['type'] not in ('jfif', 'icc', 'adobe'):
                continue
            if seg['type'] != 'jfif' and app1 and not wrote:
                parts.append(app1)
                wrote = True
            # A scan cut off inside its header has no scanEnd; JavaScript's subarray then runs to the end.
            parts.append(b[seg['offset']:seg.get('scanEnd') if seg['type'] == 'sos' else seg['end']])
            if seg['type'] == 'jfif' and app1 and not wrote:
                parts.append(app1)
                wrote = True
        if app1 and not wrote:
            parts.append(app1)
        parts.append(b'\xff\xd9')
        if j['eoi'] < 0:
            notes.append('The original was cut short; the copy is given a proper ending so more programs open it, but the missing part of the picture cannot be brought back.')
        return {'bytes': b''.join(parts), 'notes': notes}
    if kind == 'png':
        p = rec.get('png') or parse_png(b)
        parts = [b[:8]]
        for ch in p['chunks']:
            if not (ord(ch['type'][0]) < 97 or ch['type'] in PNG_KEEP):
                continue
            if ch.get('cut'):
                parts.append(b[ch['offset']:ch['end']])
                continue
            parts.append(b[ch['offset']:ch['end'] + 4])
            if ch['type'] == 'IHDR' and spec:
                parts.append(png_chunk('eXIf', build_tiff(spec)))
        if not p['iend']:
            notes.append('The original was cut short; the copy keeps what was there.')
        return {'bytes': b''.join(parts), 'notes': notes}
    if kind == 'webp':
        w = rec.get('webp') or parse_webp(b)
        keep, vp8x = [], None
        for ch in w['chunks']:
            if ch['type'] in ('EXIF', 'XMP '):
                continue
            data = b[ch['start']:ch['end']]
            if ch['type'] == 'VP8X':
                vp8x = bytearray(data)
                keep.append([ch['type'], vp8x])
            else:
                keep.append([ch['type'], data])
        if vp8x is not None:
            if vp8x:
                vp8x[0] &= ~(0x08 | 0x04) & 0xFF
                if spec:
                    vp8x[0] |= 0x08
            if spec:
                keep.append(['EXIF', build_tiff(spec)])
        elif spec:
            notes.append('This simple WebP cannot carry a turn-the-picture note, so it is left as stored.')
        return {'bytes': _riff(keep), 'notes': notes}
    if kind == 'gif':
        g = rec.get('gif') or parse_gif(b)
        first = g['blocks'][0]['start'] if g['blocks'] else len(b)
        parts = [b[:first]] + [b[bl['start']:bl['end']] for bl in g['blocks'] if bl['kind'] not in ('comment', 'xmp')]
        if not g['trailer']:
            parts.append(b'\x3b')
        return {'bytes': b''.join(parts), 'notes': notes}
    if kind == 'bmp':
        return {'bytes': b, 'notes': ['BMP files carry no hidden details; copied as it is.']}
    return {'bytes': None, 'notes': ['Hidden details cannot be removed from a ' + rec['label'] + ' without converting it.']}


def verify_output(data, name, policy=None):
    """Checks a finished file: does anything the person asked to remove survive?"""
    rec = analyse_file(data, name)
    groups = {g['id']: g for g in GROUPS}
    left = []
    for h in rec['hidden']:
        g = groups.get(h['group'])
        if g and g['canKeep'] and policy and js_truthy(policy.get(g['id'])):
            continue
        left.append(h)
    return {'ok': not left and not any(p['level'] == 'stop' for p in rec['problems']), 'left': left,
            'width': rec['width'], 'height': rec['height'], 'kind': rec['kind'], 'orientation': rec['orientation'], 'problems': rec['problems']}


# ---------------------------------------------------------------------------
# Planning the packed copies: presets, sizes, formats, the size search.
# ---------------------------------------------------------------------------

PRESETS = [
    {'id': 'email', 'label': 'Email and chat', 'longEdge': 2048, 'format': 'jpeg', 'quality': 0.82, 'maxBytes': 0,
     'note': 'Sharp on any phone or laptop screen, small enough to send a dozen at once.'},
    {'id': 'portal', 'label': 'Upload form, 2 MB limit', 'longEdge': 4000, 'format': 'jpeg', 'quality': 0.9, 'limitMB': 2,
     'note': 'For application portals and forms that refuse anything over 2 MB.'},
    {'id': 'web', 'label': 'Web page', 'longEdge': 1600, 'format': 'webp', 'quality': 0.8, 'limitMB': 0.5,
     'note': 'Wide enough for a full-width picture on a website, light enough to load quickly.'},
    {'id': 'social', 'label': 'Social post, 4:5', 'aspect': [4, 5], 'width': 1080, 'height': 1350, 'format': 'jpeg', 'quality': 0.9,
     'note': 'Cropped to the tall 4:5 shape feeds show largest, at the size they display.'},
    {'id': 'original', 'label': 'Same pixels, nothing hidden', 'lossless': True, 'format': 'keep',
     'note': 'No resizing and no re-saving: only the hidden details are removed, so quality is untouched.'},
]


def limit_to_bytes(mb):
    """'2 MB' means 2,000,000 bytes on some sites and 2,097,152 on others, so aim under
    the smaller with a little room to spare."""
    if not js_truthy(mb) or mb <= 0:
        return 0
    v = mb * 1e6 * 0.97
    return v if v == INF else math.floor(v)


def resolve_preset(pid, custom=None):
    base = next((p for p in PRESETS if p['id'] == pid), PRESETS[0])
    p = dict(base)
    p.update(custom or {})
    p['maxBytes'] = 0 if js_truthy(p.get('lossless')) else limit_to_bytes(p.get('limitMB') or 0)
    return p


def plan_size(w, h, preset, focus=None):
    focus = focus or {'x': 0.5, 'y': 0.5}
    out = {'width': w, 'height': h, 'crop': None, 'scale': 1}
    if not js_truthy(w) or not js_truthy(h) or js_truthy(preset.get('lossless')):
        return out
    cw, ch, cx, cy = w, h, 0, 0
    if preset.get('aspect'):
        a = preset['aspect'][0] / preset['aspect'][1]
        if w / h > a:
            cw, ch = js_round(h * a), h
        else:
            cw, ch = w, js_round(w / a)
        cx = js_round(min(w - cw, max(0, focus['x'] * w - cw / 2)))
        cy = js_round(min(h - ch, max(0, focus['y'] * h - ch / 2)))
        if cw != w or ch != h:
            out['crop'] = {'x': cx, 'y': cy, 'width': cw, 'height': ch}
    scale = 1
    if js_truthy(preset.get('width')) and js_truthy(preset.get('height')):
        scale = js_min(1, js_div(preset['width'], cw), js_div(preset['height'], ch))
    elif js_truthy(preset.get('longEdge')):
        scale = min(1, preset['longEdge'] / max(cw, ch))
    out['scale'] = scale
    out['width'] = max(1, js_round(cw * scale))
    out['height'] = max(1, js_round(ch * scale))
    return out


# Shapes a packed copy can be cut to. "Keep" leaves the photo's own shape.
ASPECTS = [
    {'id': 'keep', 'label': 'Keep its shape', 'ratio': None},
    {'id': '4:5', 'label': '4:5, tall post', 'ratio': [4, 5]},
    {'id': '1:1', 'label': '1:1, square', 'ratio': [1, 1]},
    {'id': '16:9', 'label': '16:9, wide banner', 'ratio': [16, 9]},
    {'id': '3:2', 'label': '3:2, classic print', 'ratio': [3, 2]},
    {'id': '9:16', 'label': '9:16, story', 'ratio': [9, 16]},
]


def _aspect_match(ratio):
    if not isinstance(ratio, list) or len(ratio) < 2:
        return None
    return next((a for a in ASPECTS if a['ratio'] and a['ratio'][0] == ratio[0] and a['ratio'][1] == ratio[1]), None)


def aspect_id(ratio):
    if not ratio:
        return 'keep'
    a = _aspect_match(ratio)
    return a['id'] if a else 'keep'


def best_crop_focus(gray, w, h, ratio):
    """Where to cut a shape from a picture so the most detail stays in: slides the window
    along the long side over a small greyscale copy, scoring edges (|dx| + |dy|) with a
    gentle pull towards the middle. Returns the focus as fractions of width and height."""
    a = ratio[0] / ratio[1]
    centre = {'x': 0.5, 'y': 0.5}
    if not w or not h:
        return centre
    horiz = w / h > a
    win = js_round(h * a) if horiz else js_round(w / a)
    ln = w if horiz else h
    if win >= ln:
        return centre
    line = [0] * ln
    for y in range(h):
        for x in range(w):
            i = y * w + x
            e = (abs(gray[i + 1] - gray[i]) if x + 1 < w else 0) + (abs(gray[i + w] - gray[i]) if y + 1 < h else 0)
            line[x if horiz else y] += e
    total = sum(line[:win])
    slack = ln - win
    best, best_at, best_off = -1, 0, 2
    for at in range(slack + 1):
        if at > 0:
            total += line[at + win - 1] - line[at - 1]
        # A pull of up to 15% towards the middle; on a tie the more central place wins,
        # so flat pictures stay centred.
        off = abs(at - slack / 2) / (slack / 2)
        score = total * (1 - 0.15 * off)
        if score > best + 1e-9 or (abs(score - best) <= 1e-9 and off < best_off):
            best, best_at, best_off = score, at, off
    f = js_round((best_at + win / 2) / ln * 1000) / 1000
    return {'x': f, 'y': 0.5} if horiz else {'x': 0.5, 'y': f}


# ---------------------------------------------------------------------------
# Look-alikes: near-identical shots (bursts, a second try) and which is sharpest.
# ---------------------------------------------------------------------------

def dhash(gray):
    """A 64-bit difference hash from a 9 x 8 greyscale copy: each bit says whether a pixel is
    darker than its right-hand neighbour by more than a hair (2 levels), so flat sky and
    grass do not flip bits. Near-identical pictures differ in few bits."""
    hi = lo = 0
    for y in range(8):
        for x in range(8):
            bit = 1 if gray[y * 9 + x] + 2 < gray[y * 9 + x + 1] else 0
            if y < 4:
                hi = (hi * 2 + bit) & 0xFFFFFFFF
            else:
                lo = (lo * 2 + bit) & 0xFFFFFFFF
    return '%08x%08x' % (hi, lo)


def hamming(a, b):
    return sum(bin(int(a[i], 16) ^ int(b[i], 16)).count('1') for i in range(16))


def sharpness(gray, w, h):
    """How sharp a picture is: the variance of its Laplacian (edges), on a greyscale copy."""
    total = sq = n = 0
    for y in range(1, h - 1):
        row = y * w
        for x in range(1, w - 1):
            i = row + x
            v = 4 * gray[i] - gray[i - 1] - gray[i + 1] - gray[i - w] - gray[i + w]
            total += v
            sq += v * v
            n += 1
    if not n:
        return 0
    mean = total / n
    return js_round(sq / n - mean * mean)


LOOKALIKE_BITS = 10


def look_alike_groups(items, bits=None):
    """Groups near-identical shots. items: [{'hash': ...}]. Groups of two or more indexes."""
    bits = LOOKALIKE_BITS if bits is None else bits
    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for a in range(len(items)):
        if not items[a].get('hash'):
            continue
        for b in range(a + 1, len(items)):
            if items[b].get('hash') and hamming(items[a]['hash'], items[b]['hash']) <= bits:
                parent[find(b)] = find(a)
    groups = {}
    for i, it in enumerate(items):
        if it.get('hash'):
            groups.setdefault(find(i), []).append(i)
    return sorted((g for g in groups.values() if len(g) > 1), key=lambda g: g[0])


def sharpest_of(group, items):
    """The one to keep from a group: the sharpest, then the bigger file, then the first."""
    return sorted(group, key=lambda i: (-(items[i].get('sharpness') or 0), -(items[i].get('size') or 0), i))[0]


def classify_pixels(rgba, w, h):
    """Pixels to facts: transparency, and whether it is a photo or flat artwork/screenshot."""
    transparent = flat = pairs = 0
    seen = set()
    for y in range(h):
        row = y * w * 4
        for x in range(w):
            i = row + x * 4
            r, g, bl, a = rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3]
            if a < 250:
                transparent += 1
            seen.add(((r >> 3) << 10) | ((g >> 3) << 5) | (bl >> 3))
            if x + 1 < w:
                pairs += 1
                if r == rgba[i + 4] and g == rgba[i + 5] and bl == rgba[i + 6]:
                    flat += 1
    n = w * h or 1
    flat_share = flat / pairs if pairs else 0
    return {'hasAlpha': transparent / n > 0.001, 'alphaShare': js_round(transparent / n * 1000) / 1000, 'distinct': len(seen),
            'flatShare': js_round(flat_share * 1000) / 1000, 'isGraphic': flat_share >= 0.55}


def choose_format(rec, preset, facts=None, support=None):
    facts = facts or {}
    support = support or {'webp': True}
    if rec['animated']:
        return {'formats': ['keep'], 'reason': 'Animated, so it is kept as it is (re-saving would keep one frame).'}
    if js_truthy(preset.get('lossless')):
        return {'formats': ['keep'], 'reason': 'Same pixels: only hidden details are removed.'}
    webp = js_truthy(support.get('webp'))
    f = 'jpeg' if preset['format'] == 'webp' and not webp else preset['format']
    why = []
    if preset['format'] == 'webp' and not webp:
        why.append('This browser cannot save WebP, so JPEG is used instead.')
    if js_truthy(facts.get('hasAlpha')) and f == 'jpeg':
        return {'formats': ['png'], 'reason': 'Has see-through parts. JPEG would fill them with a solid colour, so it stays PNG.'}
    if js_truthy(facts.get('isGraphic')) and f == 'jpeg':
        return {'formats': ['png', 'jpeg'], 'reason': 'Looks like a screenshot or artwork: PNG keeps text and edges crisp. JPEG is used only if PNG comes out bigger.'}
    if f == 'png':
        return {'formats': ['png'], 'reason': 'PNG keeps every pixel.'}
    return {'formats': [f], 'reason': ' '.join(why) or ('WebP is smaller than JPEG at the same quality, and every current browser shows it.' if f == 'webp' else 'A photo: JPEG is what every program opens.')}


def format_fits(kind, preset):
    """Whether a file may go out in its own format under a preset: forms and email want JPEG,
    PNG or GIF; WebP is fine only when the preset itself makes WebP."""
    if js_truthy(preset.get('lossless')):
        return True
    return kind in ('jpeg', 'png', 'gif') or (kind == 'webp' and preset.get('format') == 'webp')


def fit_to_bytes(encode, opts):
    """Finds the best quality that fits a byte limit, shrinking the picture only if even the
    lowest acceptable quality is too big. `encode(quality, scale)` returns {'size': ...}."""
    q_hi = opts.get('quality') or 0.85
    q_lo = min(q_hi, opts.get('minQuality') or 0.55)
    limit = opts.get('maxBytes') or 0
    lossless = js_truthy(opts.get('lossless'))
    scale, tries, last, last_q = 1, 0, None, q_hi
    for _ in range(5):
        top = encode(q_hi, scale)
        tries += 1
        if not limit or top['size'] <= limit:
            return {'result': top, 'quality': q_hi, 'scale': scale, 'tries': tries, 'fits': True}
        if lossless:
            last, last_q = top, q_hi
            scale = scale * math.sqrt(limit / top['size']) * 0.95
            if scale < 0.05:
                break
            continue
        bottom = encode(q_lo, scale)
        tries += 1
        if bottom['size'] <= limit:
            lo, hi, best = q_lo, q_hi, bottom
            for _ in range(5):
                mid = js_round((lo + hi) * 50) / 100
                if mid <= lo or mid >= hi:
                    break
                r = encode(mid, scale)
                tries += 1
                if r['size'] <= limit:
                    best, lo = r, mid
                else:
                    hi = mid
            return {'result': best, 'quality': lo, 'scale': scale, 'tries': tries, 'fits': True}
        last, last_q = bottom, q_lo
        scale = scale * math.sqrt(limit / bottom['size']) * 0.95
        if scale < 0.05:
            break
    return {'result': last, 'quality': last_q, 'scale': scale, 'tries': tries, 'fits': False}


# ---------------------------------------------------------------------------
# The whole pack: fitting a total, or splitting into parts (one per email).
# ---------------------------------------------------------------------------

# Email services stop at 20 to 25 MB and sending adds about a third, so 14 MB of files
# is what reliably fits in one email.
EMAIL_MB = 14
WHOLE_MODES = ['none', 'shrink', 'split']
ZIP_ENTRY_BYTES = 300


def share_budget(items, total_bytes):
    """Shares a total among the photos that can still shrink, in proportion to their size
    now; photos that cannot (animations, same-pixel copies) keep theirs."""
    total = sum(it['size'] + ZIP_ENTRY_BYTES for it in items)
    if not total_bytes or total <= total_bytes:
        return {'fits': True, 'targets': [None for _ in items], 'factor': 1}
    fixed = sum(it['size'] + ZIP_ENTRY_BYTES for it in items if js_truthy(it.get('fixed')))
    flex = [it for it in items if not js_truthy(it.get('fixed'))]
    flex_bytes = sum(it['size'] for it in flex)
    room = total_bytes - fixed - len(flex) * ZIP_ENTRY_BYTES
    if room <= 0 or not flex_bytes:
        return {'fits': False, 'targets': [None if js_truthy(it.get('fixed')) else 1 for it in items], 'factor': 0}
    factor = room / flex_bytes
    return {'fits': False, 'targets': [None if js_truthy(it.get('fixed')) else max(1, math.floor(it['size'] * factor * 0.98)) for it in items],
            'factor': js_round(factor * 1000) / 1000}


def split_parts(sizes, limit):
    """Splits files into parts of at most `limit` bytes, keeping their order: each file goes in
    the current part if it fits, otherwise starts the next, so the emails go in order."""
    parts = []
    for i, size in enumerate(sizes):
        need = size + ZIP_ENTRY_BYTES
        part = parts[-1] if parts else None
        if part is None or part['bytes'] + need > limit or need > limit or part['over']:
            part = {'indexes': [], 'bytes': 22, 'over': need > limit}
            parts.append(part)
        part['indexes'].append(i)
        part['bytes'] += need
    return parts


# ---------------------------------------------------------------------------
# Names for the packed copies.
# ---------------------------------------------------------------------------

_RESERVED = re.compile(r'(con|prn|aux|nul|com[1-9]|lpt[1-9])\Z', re.I | re.ASCII)
_EDGES = '[' + _WS + r'.\-]+'


def safe_name(s):
    t = re.sub('[\\\\/:*?"<>|\x00-\x1f\x7f]+', '-', js_str(s))
    t = re.sub(r"[#%&{}$!'@+`=~^;,\[\]()]+", '-', t)
    t = re.sub('-{2,}', '-', t)
    t = re.sub('^' + _EDGES + '|' + _EDGES + r'\Z', '', t)
    if js_len(t) > 100:
        t = re.sub(_EDGES + r'\Z', '', js_slice(t, 0, 100), count=1)
    if not t:
        t = 'photo'
    if _RESERVED.match(t):
        t += '-photo'
    return t


OUT_EXT = {'jpeg': 'jpg', 'png': 'png', 'webp': 'webp', 'gif': 'gif'}
_TOKEN = re.compile(r'\{([a-z]+)\}', re.I | re.ASCII)


def plan_names(items, pattern='{name}', opts=None):
    """Names for the packed copies, from a pattern such as "{date} {n}"."""
    opts = opts or {}
    pattern = js_str(pattern or '{name}')
    order = opts.get('order') or 'taken'
    lst = [dict({'index': i}, **it) for i, it in enumerate(items)]
    if order == 'taken':
        def by_taken(a, b):
            da, db = a.get('date') or '', b.get('date') or ''
            if da and db and da != db:
                return _cmp(da, db)
            if da and not db:
                return -1
            if not da and db:
                return 1
            return _cmp(a['name'], b['name']) or a['index'] - b['index']
        lst.sort(key=functools.cmp_to_key(by_taken))
    elif order == 'name':
        lst.sort(key=functools.cmp_to_key(lambda a, b: _cmp(a['name'].lower(), b['name'].lower()) or a['index'] - b['index']))
    start = opts.get('start') or 1
    width = max(2, len(js_str(start + len(lst) - 1)))
    used, unknown = set(), {}
    out = [None] * len(items)
    for k, it in enumerate(lst):
        d = iso_date(it.get('date'))
        n = js_str(start + k)

        def token(m):
            t = m.group(1).lower()
            if t == 'name':
                return base_name(it['name'])
            if t == 'n':
                return n if len(n) >= width else '0' * (width - len(n)) + n
            if t == 'date':
                return d['y'] + '-' + d['mo'] + '-' + d['d'] if d else 'undated'
            if t == 'time':
                return d['h'] + d['mi'] + d['s'] if d else ''
            if t == 'year':
                return d['y'] if d else ''
            if t == 'month':
                return d['mo'] if d else ''
            if t == 'camera':
                return it.get('camera') or ''
            if t == 'w':
                return js_str(it.get('width') or '')
            if t == 'h':
                return js_str(it.get('height') or '')
            unknown[m.group(0)] = 1
            return m.group(0)
        base = _TOKEN.sub(token, pattern)
        if opts.get('lower'):
            base = base.lower()
        if opts.get('spaces') == 'hyphen':
            base = re.sub(S + '+', '-', base)
        elif opts.get('spaces') == 'underscore':
            base = re.sub(S + '+', '_', base)
        base = safe_name(base)
        ext = it.get('ext') or 'jpg'
        file = base + '.' + ext
        c = 2
        while file.lower() in used:
            file = base + '-' + str(c) + '.' + ext
            c += 1
        used.add(file.lower())
        out[it['index']] = {'index': it['index'], 'base': file[:len(file) - len(ext) - 1], 'ext': ext, 'file': file, 'order': k}
    return {'names': out, 'unknownTokens': list(unknown)}


# ---------------------------------------------------------------------------
# Zip (stored, not compressed: photos are already compressed) and CSV.
# ---------------------------------------------------------------------------

def dos_time(d=None):
    d = d or {'y': 2026, 'mo': 1, 'd': 1, 'h': 0, 'mi': 0, 's': 0}
    time = (d['h'] << 11) | (d['mi'] << 5) | math.floor(d['s'] / 2)
    date = ((max(1980, d['y']) - 1980) << 9) | (d['mo'] << 5) | d['d']
    return {'time': time, 'date': date}


def make_zip(entries, stamp=None):
    t = dos_time(stamp)
    local, central, offset = [], [], 0
    for e in entries:
        name = encode_utf8(e['name'])
        data = to_bytes(e['bytes'])
        crc = crc32(data)
        if len(data) >= 0xFFFFFFFF or offset >= 0xFFFFFFFF:
            raise ValueError('The zip would be over 4 GB; pack fewer files at once.')
        lh = b''.join([le32(0x04034B50), le16(20), le16(0x0800), le16(0), le16(t['time']), le16(t['date']), le32(crc),
                       le32(len(data)), le32(len(data)), le16(len(name)), le16(0), name])
        local += [lh, data]
        central.append(b''.join([le32(0x02014B50), le16(20), le16(20), le16(0x0800), le16(0), le16(t['time']), le16(t['date']), le32(crc),
                                 le32(len(data)), le32(len(data)), le16(len(name)), le16(0), le16(0), le16(0), le16(0), le32(0), le32(offset), name]))
        offset += len(lh) + len(data)
    cd = b''.join(central)
    end = b''.join([le32(0x06054B50), le16(0), le16(0), le16(len(entries)), le16(len(entries)), le32(len(cd)), le32(offset), le16(0)])
    return b''.join(local) + cd + end


def csv_cell(v):
    s = '' if v is None else js_str(v)
    if re.search('[",\r\n]', s) or re.match(r'[=+\-@]', s):
        return '"' + s.replace('"', '""') + '"'
    return s


def to_csv(rows):
    return '\ufeff' + '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


REPORT_HEAD = ['Original file', 'Packed as', 'What it is', 'Original size (bytes)', 'Packed size (bytes)', 'Saved', 'Original pixels',
               'Packed pixels', 'Format', 'Quality', 'Location found', 'Hidden details removed', 'Notes']


def report_rows(results):
    rows = [list(REPORT_HEAD)]
    for r in results:
        g = r.get
        saved = js_str(js_round((1 - g('outSize') / g('size')) * 100)) + '%' if js_truthy(g('outSize')) and js_truthy(g('size')) else ''
        rows.append([
            g('name'), g('outName') or '', g('label') or '', g('size'), g('outSize') or '', saved,
            js_str(g('width')) + 'x' + js_str(g('height')) if js_truthy(g('width')) and js_truthy(g('height')) else '',
            js_str(g('outWidth')) + 'x' + js_str(g('outHeight')) if js_truthy(g('outWidth')) else '',
            g('outFormat') or '', js_round(g('outQuality') * 100) if js_truthy(g('outQuality')) else '', 'yes' if js_truthy(g('location')) else 'no',
            '; '.join(g('removed') or []), ' '.join(g('notes') or []),
        ])
    return rows


# ---------------------------------------------------------------------------
# Saved settings (JSON.stringify and JSON.parse the way the browser does them).
# ---------------------------------------------------------------------------

_JSON_ESC = {'"': '\\"', '\\': '\\\\', '\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def _json_str(s):
    out = ['"']
    for ch in s:
        c = ord(ch)
        if ch in _JSON_ESC:
            out.append(_JSON_ESC[ch])
        elif c < 0x20 or 0xD800 <= c <= 0xDFFF:
            out.append('\\u%04x' % c)
        else:
            out.append(ch)
    out.append('"')
    return ''.join(out)


def js_json(v, indent=2, level=0):
    """JSON.stringify(v, null, indent)."""
    pad, inner = ' ' * indent * level, ' ' * indent * (level + 1)
    if v is None or v is True or v is False:
        return js_str(v)
    if isinstance(v, (int, float)):
        return 'null' if v != v or v in (INF, -INF) else js_str(v)
    if isinstance(v, str):
        return _json_str(v)
    if isinstance(v, (list, tuple)):
        if not v:
            return '[]'
        return '[\n' + ',\n'.join(inner + js_json(x, indent, level + 1) for x in v) + '\n' + pad + ']'
    if not v:
        return '{}'
    return '{\n' + ',\n'.join(inner + _json_str(k) + ': ' + js_json(v[k], indent, level + 1) for k in js_keys(v)) + '\n' + pad + '}'


def settings_to_json(s):
    obj = {'app': 'travel-light', 'version': 1}
    if 'preset' in s:
        obj['preset'] = s['preset']
    obj['custom'] = s.get('custom') if js_truthy(s.get('custom')) else {}
    obj['policy'] = dict(DEFAULT_POLICY, **(s.get('policy') or {}))
    obj['naming'] = dict({'pattern': '{name}', 'order': 'taken', 'lower': False, 'spaces': 'keep'}, **(s.get('naming') or {}))
    obj['whole'] = dict({'mode': 'none', 'mb': EMAIL_MB}, **(s.get('whole') or {}))
    return js_json(obj)


def _no_constant(name):
    raise ValueError(name)


def settings_from_json(text):
    try:
        # Numbers are read as JavaScript reads them (all doubles); NaN and Infinity are not JSON.
        o = json.loads(text, parse_int=float, parse_constant=_no_constant)
    except (ValueError, TypeError, RecursionError):
        return {'ok': False, 'error': 'That file is not valid settings (it is not JSON).'}
    if not isinstance(o, dict) or o.get('app') != 'travel-light':
        return {'ok': False, 'error': 'That file was not saved by Travel light.'}
    preset = o['preset'] if isinstance(o.get('preset'), str) and any(p['id'] == o['preset'] for p in PRESETS) else 'email'
    pol = o.get('policy')
    policy = {k: isinstance(pol, dict) and js_truthy(pol.get(k)) for k in DEFAULT_POLICY}
    c = o.get('custom') if isinstance(o.get('custom'), dict) else {}
    custom = {}
    if 'longEdge' in c:
        v = js_parse_int(c['longEdge'])
        custom['longEdge'] = max(0, min(20000, v if js_truthy(v) else 0))
    if 'quality' in c:
        v = js_parse_float(c['quality'])
        custom['quality'] = max(0.3, min(1, v if js_truthy(v) else 0.82))
    if 'limitMB' in c:
        v = js_parse_float(c['limitMB'])
        custom['limitMB'] = max(0, min(500, v if js_truthy(v) else 0))
    if isinstance(c.get('format'), str) and c['format'] in ('jpeg', 'webp', 'png'):
        custom['format'] = c['format']
    if 'aspect' in c and c['aspect'] is None:
        custom['aspect'] = None
    elif isinstance(c.get('aspect'), list):
        a = _aspect_match(c['aspect'])
        if a:
            custom['aspect'] = list(a['ratio'])
    n = o.get('naming') if isinstance(o.get('naming'), dict) else {}
    pattern = n.get('pattern')
    naming = {
        'pattern': pattern if isinstance(pattern, str) and js_len(pattern) < 200 else '{name}',
        'order': n['order'] if isinstance(n.get('order'), str) and n['order'] in ('taken', 'name', 'added') else 'taken',
        'lower': js_truthy(n.get('lower')),
        'spaces': n['spaces'] if isinstance(n.get('spaces'), str) and n['spaces'] in ('keep', 'hyphen', 'underscore') else 'keep',
    }
    wh = o.get('whole') if isinstance(o.get('whole'), dict) else {}
    mb = js_parse_float(wh.get('mb'))
    whole = {'mode': wh['mode'] if isinstance(wh.get('mode'), str) and wh['mode'] in WHOLE_MODES else 'none',
             'mb': mb if mb == mb and 0 < mb <= 1000 else EMAIL_MB}
    return {'ok': True, 'settings': {'preset': preset, 'custom': custom, 'policy': policy, 'naming': naming, 'whole': whole}}


# ---------------------------------------------------------------------------
# Sample files. The page paints each scene and encodes it with the browser; these
# functions add the invented hidden details a real phone or camera would have written.
# ---------------------------------------------------------------------------

def mulberry32(seed):
    state = [to_uint32(seed)]
    mask = 0xFFFFFFFF

    def rnd():
        state[0] = (state[0] + 0x6D2B79F5) & mask
        t = state[0]
        t = ((t ^ (t >> 15)) * (t | 1)) & mask
        t = t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & mask)) & mask)
        return ((t ^ (t >> 14)) & mask) / 4294967296
    return rnd


def xml_escape(s):
    return js_str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def build_xmp(o):
    attrs, body = [], []
    if o.get('creatorTool'):
        attrs.append('xmp:CreatorTool="' + xml_escape(o['creatorTool']) + '"')
    if o.get('city'):
        attrs.append('photoshop:City="' + xml_escape(o['city']) + '"')
    if o.get('country'):
        attrs.append('photoshop:Country="' + xml_escape(o['country']) + '"')
    if o.get('motionPhoto'):
        attrs.append('GCamera:MotionPhoto="1" GCamera:MotionPhotoVersion="1" GCamera:MotionPhotoPresentationTimestampUs="1066000"')
    if o.get('documentId'):
        attrs.append('xmpMM:DocumentID="' + xml_escape(o['documentId']) + '"')
    if o.get('originalDocumentId'):
        attrs.append('xmpMM:OriginalDocumentID="' + xml_escape(o['originalDocumentId']) + '"')
    if o.get('userComment'):
        attrs.append('exif:UserComment="' + xml_escape(o['userComment']) + '"')
    if js_truthy(o.get('creators')):
        body.append('<dc:creator><rdf:Seq>' + ''.join('<rdf:li>' + xml_escape(c) + '</rdf:li>' for c in o['creators']) + '</rdf:Seq></dc:creator>')
    if o.get('rights'):
        body.append('<dc:rights><rdf:Alt><rdf:li xml:lang="x-default">' + xml_escape(o['rights']) + '</rdf:li></rdf:Alt></dc:rights>')
    if js_truthy(o.get('people')):
        body.append('<Iptc4xmpExt:PersonInImage><rdf:Bag>' + ''.join('<rdf:li>' + xml_escape(c) + '</rdf:li>' for c in o['people']) + '</rdf:Bag></Iptc4xmpExt:PersonInImage>')
    if js_truthy(o.get('history')):
        body.append('<xmpMM:History><rdf:Seq>' + ''.join(
            '<rdf:li stEvt:action="' + xml_escape(h['action']) + '" stEvt:softwareAgent="' + xml_escape(h['agent']) + '" stEvt:when="' + xml_escape(h['when']) + '"/>'
            for h in o['history']) + '</rdf:Seq></xmpMM:History>')
    return ('<?xpacket begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"?>\n'
            '<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
            '<rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/"'
            ' xmlns:photoshop="http://ns.adobe.com/photoshop/1.0/" xmlns:xmpMM="http://ns.adobe.com/xap/1.0/mm/"'
            ' xmlns:stEvt="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#" xmlns:exif="http://ns.adobe.com/exif/1.0/"'
            ' xmlns:GCamera="http://ns.google.com/photos/1.0/camera/" xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/"'
            + (' ' + ' '.join(attrs) if attrs else '') + '>' + ''.join(body)
            + '</rdf:Description></rdf:RDF></x:xmpmeta>\n<?xpacket end="w"?>')


def fake_mp4(n, seed=7):
    rnd = mulberry32(seed or 7)
    ftyp = be32(24) + b'ftypmp42' + be32(0) + b'isommp42'
    return ftyp + be32(n + 8) + b'mdat' + bytes(int(rnd() * 256) for _ in range(n))


def jpeg_segment(marker, payload):
    return bytes([0xFF, marker]) + be16(len(payload) + 2) + bytes(payload)


def assemble_jpeg(jpeg, o):
    """Adds metadata to a freshly encoded JPEG (which starts SOI, then usually JFIF)."""
    b = to_bytes(jpeg)
    j = parse_jpeg(b)
    insert_at = j['segments'][0]['end'] if j['segments'] and j['segments'][0]['type'] == 'jfif' else 2
    add = []
    if o.get('exif'):
        add.append(exif_app1(build_tiff(o['exif'])))
    if o.get('xmp'):
        add.append(jpeg_segment(0xE1, b'http://ns.adobe.com/xap/1.0/\x00' + encode_utf8(o['xmp'])))
    if o.get('comment'):
        add.append(jpeg_segment(0xFE, encode_utf8(o['comment'])))
    out = b[:insert_at] + b''.join(add) + b[insert_at:]
    if o.get('trailing'):
        out += bytes(o['trailing'])
    if o.get('truncate'):
        out = out[:math.floor(len(out) * o['truncate'])]
    return out


def assemble_png(png, o):
    b = to_bytes(png)
    p = parse_png(b)
    ihdr = next((c for c in p['chunks'] if c['type'] == 'IHDR'), None)
    at = ihdr['end'] + 4 if ihdr else 8
    add = []
    for t in o.get('texts') or []:
        if t.get('type') == 'iTXt':
            add.append(png_chunk('iTXt', ascii_bytes(t['key']) + bytes(5) + encode_utf8(t['text'])))
        else:
            add.append(png_chunk('tEXt', ascii_bytes(t['key']) + b'\x00' + ascii_bytes(t['text'])))
    if o.get('time'):
        d = o['time']
        add.append(png_chunk('tIME', be16(d['y']) + bytes([d['mo'] & 255, d['d'] & 255, d['h'] & 255, d['mi'] & 255, d['s'] & 255])))
    if o.get('exif'):
        add.append(png_chunk('eXIf', build_tiff(o['exif'])))
    return b[:at] + b''.join(add) + b[at:]


def assemble_webp(webp, o):
    b = to_bytes(webp)
    w = parse_webp(b)
    chunks = [[c['type'], b[c['start']:c['end']]] for c in w['chunks'] if c['type'] != 'VP8X']
    flags = w['flags'] & ~(0x08 | 0x04)
    if o.get('exif'):
        flags |= 0x08
    if o.get('xmp'):
        flags |= 0x04
    if any(c[0] == 'ALPH' for c in chunks) or (any(c[0] == 'VP8L' for c in chunks) and o.get('alpha')):
        flags |= 0x10
    cw, chh = w['width'] - 1, w['height'] - 1
    vp8x = bytes([flags & 255, 0, 0, 0, cw & 255, (cw >> 8) & 255, (cw >> 16) & 255, chh & 255, (chh >> 8) & 255, (chh >> 16) & 255])
    lst = [['VP8X', vp8x]] + chunks
    if o.get('exif'):
        lst.append(['EXIF', build_tiff(o['exif'])])
    if o.get('xmp'):
        lst.append(['XMP ', encode_utf8(o['xmp'])])
    return _riff(lst)


def minimal_pdf():
    objs = [
        '<< /Type /Catalog /Pages 2 0 R >>',
        '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
        None,
        '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
    ]
    text = 'BT /F1 24 Tf 72 760 Td (Team sheet, Saturday) Tj ET'
    objs[3] = '<< /Length ' + str(len(text)) + ' >>\nstream\n' + text + '\nendstream'
    out = '%PDF-1.4\n'
    offs = []
    for i, o in enumerate(objs):
        offs.append(len(out))
        out += str(i + 1) + ' 0 obj\n' + o + '\nendobj\n'
    x = len(out)
    out += 'xref\n0 ' + str(len(objs) + 1) + '\n0000000000 65535 f \n' + ''.join(('000000000' + str(o))[-10:] + ' 00000 n \n' for o in offs)
    out += 'trailer\n<< /Size ' + str(len(objs) + 1) + ' /Root 1 0 R >>\nstartxref\n' + str(x) + '\n%%EOF\n'
    return ascii_bytes(out)


# The invented sample: a Saturday with a bake sale stall in a park in the morning, a rugby
# match in the afternoon, and a few files from a phone's downloads folder. Places are
# public parks and fields; names, makes and models are invented.
STALL = {'lat': 50.84117, 'lon': -0.14561}


def nudge(p, north, east):
    return {'lat': round6(p['lat'] + north / 111320), 'lon': round6(p['lon'] + east / (111320 * math.cos(p['lat'] * math.pi / 180)))}


def sample_recipes():
    phone = {'make': 'Halden', 'model': 'Halden P8', 'software': 'P8 Camera 6.1', 'lensModel': 'P8 back camera 6.9mm f/1.8'}
    cam = {'make': 'Korvo', 'model': 'Korvo Z6', 'bodySerial': '3041187', 'lensSerial': '0019552', 'owner': 'R. Okafor', 'artist': 'R. Okafor',
           'copyright': 'Copyright R. Okafor 2026', 'lensModel': 'Korvo 50mm f/1.8'}
    day = '2026:11:28 '

    def g(p, alt, acc, direction):
        return {'lat': p['lat'], 'lon': p['lon'], 'alt': alt, 'accuracy': acc, 'direction': direction, 'date': '2026:11:28'}
    return [
        {'name': 'DSC_0082.JPG', 'kind': 'jpeg', 'scene': 'ball', 'w': 6000, 'h': 4000, 'quality': 0.97, 'grain': 0.5, 'thumb': True,
         'exif': dict(cam, dateTime=day + '14:51:33', dateTaken=day + '14:51:33', offset='+00:00',
                      exposure={'time': [1, 1000], 'fnumber': [18, 10], 'iso': 400, 'focal': [50, 1]}, makerNoteBytes=24000),
         'xmp': {'people': ['Sam Reyes', 'Priya Nair'], 'creators': ['R. Okafor'], 'rights': 'Copyright R. Okafor 2026'}},
        {'name': 'IMG_4127.JPG', 'kind': 'jpeg', 'scene': 'stall', 'w': 4032, 'h': 3024, 'quality': 0.93, 'grain': 0.32, 'thumb': True,
         'exif': dict(phone, dateTime=day + '10:41:07', dateTaken=day + '10:41:07', offset='+00:00',
                      exposure={'time': [1, 240], 'fnumber': [18, 10], 'iso': 50, 'focal': [69, 10]}, gps=g(STALL, 41.2, 4.7, 212.5))},
        {'name': 'IMG_4129.JPG', 'kind': 'jpeg', 'scene': 'stall', 'variant': 3, 'w': 4032, 'h': 3024, 'quality': 0.93, 'grain': 0.32, 'thumb': True,
         'exif': dict(phone, dateTime=day + '10:41:08', dateTaken=day + '10:41:08', offset='+00:00',
                      exposure={'time': [1, 30], 'fnumber': [18, 10], 'iso': 50, 'focal': [69, 10]}, gps=g(nudge(STALL, 1, 1), 41.2, 4.9, 214))},
        {'name': 'IMG_4128.JPG', 'kind': 'jpeg', 'scene': 'cakes', 'w': 4032, 'h': 3024, 'orientation': 6, 'quality': 0.93, 'grain': 0.32, 'thumb': True,
         'exif': dict(phone, orientation=6, dateTime=day + '10:43:52', dateTaken=day + '10:43:52', offset='+00:00',
                      exposure={'time': [1, 120], 'fnumber': [18, 10], 'iso': 64, 'focal': [69, 10]}, gps=g(nudge(STALL, 9, -6), 41.0, 3.9, 30))},
        {'name': 'IMG_4131.JPG', 'kind': 'jpeg', 'scene': 'queue', 'w': 4032, 'h': 3024, 'quality': 0.92, 'grain': 0.32, 'thumb': True, 'motionVideo': 1900000,
         'exif': dict(phone, dateTime=day + '11:02:18', dateTaken=day + '11:02:18', offset='+00:00',
                      exposure={'time': [1, 500], 'fnumber': [18, 10], 'iso': 50, 'focal': [69, 10]}, gps=g(nudge(STALL, -14, 17), 40.6, 5.2, 118)),
         'xmp': {'motionPhoto': True}},
        {'name': 'IMG_4152.JPG', 'kind': 'jpeg', 'scene': 'pitch', 'w': 4032, 'h': 3024, 'quality': 0.92, 'grain': 0.3, 'thumb': True,
         'exif': dict(phone, dateTime=day + '14:22:40', dateTaken=day + '14:22:40', offset='+00:00',
                      exposure={'time': [1, 800], 'fnumber': [18, 10], 'iso': 50, 'focal': [69, 10]}, gps=g({'lat': 50.86143, 'lon': -0.13492}, 88.3, 6.1, 95))},
        {'name': 'DSC_0090-edit.jpg', 'kind': 'jpeg', 'scene': 'doorstep', 'w': 2400, 'h': 3000, 'quality': 0.9, 'grain': 0.3, 'thumb': 'uncropped',
         'exif': dict(cam, software='Lumen Studio 4.2', dateTime='2026:11:28 19:12:05', dateTaken=day + '17:05:10', offset='+00:00',
                      exposure={'time': [1, 125], 'fnumber': [28, 10], 'iso': 800, 'focal': [50, 1]}),
         'xmp': {'creatorTool': 'Lumen Studio 4.2', 'documentId': 'xmp.did:5d1c0e7a-2b94-4f61-a3c2-0f7b2f1e9a10',
                 'originalDocumentId': 'xmp.did:9a27b3d4-64e1-4c0e-8f55-1b2d6e0c7f31',
                 'history': [{'action': 'created', 'agent': 'Korvo Z6', 'when': '2026-11-28T17:05:10'},
                             {'action': 'saved', 'agent': 'Lumen Studio 4.2', 'when': '2026-11-28T19:10:44'},
                             {'action': 'cropped', 'agent': 'Lumen Studio 4.2', 'when': '2026-11-28T19:11:30'},
                             {'action': 'saved', 'agent': 'Lumen Studio 4.2', 'when': '2026-11-28T19:12:05'}]}},
        {'name': 'Screenshot 2026-11-29 at 09.14.22.png', 'kind': 'png', 'scene': 'screenshot', 'w': 1179, 'h': 2556,
         'texts': [{'key': 'Software', 'text': 'Screenshot'}, {'key': 'XML:com.adobe.xmp', 'type': 'iTXt', 'text': None}], 'xmp': {'userComment': 'Screenshot'},
         'time': {'y': 2026, 'mo': 11, 'd': 29, 'h': 9, 'mi': 14, 's': 22}},
        {'name': 'bake-club-logo.png', 'kind': 'png', 'scene': 'logo', 'w': 2000, 'h': 2000,
         'texts': [{'key': 'Author', 'text': 'Bake Club committee laptop'}, {'key': 'Software', 'text': 'Inkwell 1.4'}]},
        {'name': 'received_8817.webp', 'kind': 'webp', 'scene': 'park', 'w': 1600, 'h': 1200, 'quality': 0.86, 'grain': 0.25,
         'exif': {'make': 'Tessel', 'model': 'Tessel 5a', 'software': 'Tessel Camera 2.0', 'dateTime': '2026:11:27 16:20:11', 'dateTaken': '2026:11:27 16:20:11',
                  'offset': '+00:00', 'gps': {'lat': 51.50731, 'lon': -0.16572, 'alt': 24.0, 'accuracy': 8.2, 'date': '2026:11:27'}},
         'xmp': {'creatorTool': 'Tessel Camera 2.0'}},
        {'name': 'IMG_4188.HEIC', 'kind': 'embedded', 'embed': 'heic'},
        {'name': 'IMG_4190.JPG', 'kind': 'jpeg', 'scene': 'stall', 'variant': 2, 'w': 2016, 'h': 1512, 'quality': 0.9, 'grain': 0.3, 'truncate': 0.58,
         'exif': dict(phone, dateTime=day + '11:15:02', dateTaken=day + '11:15:02', offset='+00:00', gps=g(nudge(STALL, 4, 22), 41.1, 4.4, 250))},
        {'name': 'celebration.gif', 'kind': 'embedded', 'embed': 'gif'},
        {'name': 'team-sheet.jpg', 'kind': 'embedded', 'embed': 'pdf'},
    ]


def finish_sample(recipe, encoded, thumb_bytes=None):
    """Turns a recipe plus the browser's encoded pixels into the finished sample file."""
    r = recipe
    if r['kind'] == 'jpeg':
        f = dict(r.get('exif') or {})
        if thumb_bytes is not None:
            f['thumbnail'] = thumb_bytes
        return assemble_jpeg(encoded, {
            'exif': exif_spec_from_fields(f) if js_truthy(r.get('exif')) else None,
            'xmp': build_xmp(r['xmp']) if js_truthy(r.get('xmp')) else None,
            'trailing': fake_mp4(r['motionVideo'], 4131) if r.get('motionVideo') else None,
            'truncate': r.get('truncate') or 0,
        })
    if r['kind'] == 'png':
        texts = [{'key': t['key'], 'type': t.get('type'), 'text': build_xmp(r.get('xmp') or {})} if t['text'] is None else t for t in r.get('texts') or []]
        return assemble_png(encoded, {'texts': texts, 'time': r.get('time'), 'exif': exif_spec_from_fields(r['exif']) if js_truthy(r.get('exif')) else None})
    if r['kind'] == 'webp':
        return assemble_webp(encoded, {'exif': exif_spec_from_fields(r['exif']) if js_truthy(r.get('exif')) else None,
                                       'xmp': build_xmp(r['xmp']) if js_truthy(r.get('xmp')) else None})
    return to_bytes(encoded)
