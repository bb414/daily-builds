"""Bytes: text decoding, CRC-32, inflate (RFC 1951) and a small zip reader and
writer.

Inflate uses zlib and keeps whatever it managed to unpack when a download was
cut short, as the browser app does. When zlib finds a stream damaged part way,
a step-by-step inflate written the same way as the browser app's takes over,
so the part kept from a damaged stream is the same in both.
"""

import struct
import zlib

from .jscompat import clean_text, from_code_point, units

EMPTY = b''


def latin1(b, start=0, end=None):
    """Bytes as text, one character per byte."""
    if end is None:
        end = len(b)
    return bytes(b[start:end]).decode('latin-1')


def from_latin1(s):
    """Text back to bytes, one byte per character (the low 8 bits)."""
    return bytes(ord(c) & 255 for c in s)


def utf8_encode(s):
    """UTF-8 for a string of UTF-16 code units; a lone surrogate (one not part
    of a pair) is written as U+FFFD, as in the browser app."""
    return clean_text(s).encode('utf-8')


def utf8_decode(b):
    """A forgiving UTF-8 decoder that answers exactly as the browser app's:
    bad bytes become U+FFFD and the result is UTF-16 code units."""
    try:
        # well-formed UTF-8 reads the same either way, and far faster like this
        return units(bytes(b).decode('utf-8'))
    except UnicodeDecodeError:
        pass
    out = []
    i = 0
    n_b = len(b)
    while i < n_b:
        c0 = b[i]
        c = c0
        n = 0
        if 0xf0 <= c0 < 0xf8:
            c = c0 & 7
            n = 3
        elif c0 >= 0xe0:
            c = c0 & 15
            n = 2
        elif c0 >= 0xc0:
            c = c0 & 31
            n = 1
        elif c0 >= 0x80:
            out.append('\ufffd')
            i += 1
            continue
        if i + n >= n_b + (0 if n else 1):
            out.append('\ufffd')
            break
        ok = True
        for k in range(1, n + 1):
            t = b[i + k]
            if (t & 0xc0) != 0x80:
                ok = False
                break
            c = (c << 6) | (t & 63)
        if not ok or c > 0x10ffff:
            out.append('\ufffd')
            i += 1
            continue
        out.append(from_code_point(c))
        i += n + 1
    return ''.join(out)


def utf16be_decode(b, start=0):
    """Big-endian UTF-16 bytes to code units (a final odd byte is dropped)."""
    end = start + max(0, len(b) - start) // 2 * 2
    return units(bytes(b[start:end]).decode('utf-16-be', 'surrogatepass'))


def concat(parts):
    return b''.join(bytes(p) for p in parts)


def crc32(b):
    return zlib.crc32(bytes(b)) & 0xffffffff


def hex8(n):
    return '%08x' % (int(n) & 0xffffffff)


# ---- inflate -----------------------------------------------------------------

LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195,
            227, 258]
LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
             4097, 6145, 8193, 12289, 16385, 24577]
DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def _zlib_header(src):
    return len(src) >= 2 and (src[0] & 0x0f) == 8 and ((src[0] << 8) | src[1]) % 31 == 0


def inflate(src):
    """Returns (data, complete). complete is False when the stream stopped
    early (a cut-short download) or was damaged part way; data holds what came
    out before that. A valid two-byte zlib header is skipped; otherwise the
    bytes are read as raw deflate. The checksum at the end is not checked."""
    src = bytes(src)
    pos = 2 if _zlib_header(src) else 0
    d = zlib.decompressobj(-15)
    try:
        data = d.decompress(src[pos:] if pos else src)
    except zlib.error:
        return _inflate_steps(src, pos)
    return data, d.eof


class _Stop(Exception):
    """The stream ran out or was damaged."""


def _huffman(lengths, n):
    count = [0] * 16
    symbol = [0] * n
    for s in range(n):
        count[lengths[s]] += 1
    count[0] = 0
    offs = [0] * 16
    for ln in range(1, 15):
        offs[ln + 1] = offs[ln] + count[ln]
    for s in range(n):
        ln = lengths[s]
        if ln:
            symbol[offs[ln]] = s
            offs[ln] += 1
    return count, symbol


_FIXED = None


def _fixed_tables():
    global _FIXED
    if _FIXED is None:
        lit = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
        _FIXED = (_huffman(lit, 288), _huffman([5] * 30, 30))
    return _FIXED


def _inflate_steps(src, start):
    """The browser app's inflate, step by step, used for damaged streams so
    exactly the same part is kept."""
    st = {'pos': start, 'buf': 0, 'cnt': 0}
    out = bytearray()
    n_src = len(src)

    def bits(n):
        while st['cnt'] < n:
            if st['pos'] >= n_src:
                raise _Stop()
            st['buf'] |= src[st['pos']] << st['cnt']
            st['pos'] += 1
            st['cnt'] += 8
        v = st['buf'] & ((1 << n) - 1)
        st['buf'] >>= n
        st['cnt'] -= n
        return v

    def decode(h):
        count, symbol = h
        code = first = index = 0
        for ln in range(1, 16):
            code |= bits(1)
            c = count[ln]
            if code - c < first:
                return symbol[index + (code - first)]
            index += c
            first += c
            first <<= 1
            code <<= 1
        raise _Stop()

    def codes(lit, dist):
        while True:
            sym = decode(lit)
            if sym < 256:
                out.append(sym)
                continue
            if sym == 256:
                return
            sym -= 257
            if sym >= 29:
                raise _Stop()
            length = LEN_BASE[sym] + bits(LEN_EXTRA[sym])
            ds = decode(dist)
            if ds >= 30:
                raise _Stop()
            d = DIST_BASE[ds] + bits(DIST_EXTRA[ds])
            if d > len(out):
                raise _Stop()
            for _ in range(length):
                out.append(out[-d])

    complete = True
    try:
        last = 0
        while not last:
            last = bits(1)
            kind = bits(2)
            if kind == 0:
                st['buf'] = 0
                st['cnt'] = 0
                pos = st['pos']
                if pos + 4 > n_src:
                    raise _Stop()
                ln = src[pos] | (src[pos + 1] << 8)
                pos += 4
                take = min(ln, n_src - pos)
                out += src[pos:pos + take]
                st['pos'] = pos + take
                if take < ln:
                    raise _Stop()
            elif kind == 1:
                lit, dist = _fixed_tables()
                codes(lit, dist)
            elif kind == 2:
                nlen = bits(5) + 257
                ndist = bits(5) + 1
                ncode = bits(4) + 4
                lengths = [0] * 320
                for i in range(ncode):
                    lengths[CL_ORDER[i]] = bits(3)
                lencode = _huffman(lengths, 19)
                idx = 0
                ll = [0] * 320
                while idx < nlen + ndist:
                    sym = decode(lencode)
                    if sym < 16:
                        ll[idx] = sym
                        idx += 1
                        continue
                    val = 0
                    if sym == 16:
                        if not idx:
                            raise _Stop()
                        val = ll[idx - 1]
                        rep = 3 + bits(2)
                    elif sym == 17:
                        rep = 3 + bits(3)
                    else:
                        rep = 11 + bits(7)
                    if idx + rep > nlen + ndist:
                        raise _Stop()
                    for _ in range(rep):
                        ll[idx] = val
                        idx += 1
                lit = _huffman(ll[:nlen], nlen)
                dist = _huffman(ll[nlen:nlen + ndist], ndist)
                codes(lit, dist)
            else:
                raise _Stop()
    except _Stop:
        complete = False
    return bytes(out), complete


# ---- zip ----------------------------------------------------------------------

def _u16(b, o):
    return (b[o] if o < len(b) else 0) | ((b[o + 1] if o + 1 < len(b) else 0) << 8)


def _u32(b, o):
    v = 0
    for k in range(4):
        if 0 <= o + k < len(b):
            v |= b[o + k] << (8 * k)
    return v


def unzip(data):
    """Reads a zip into [{'name', 'data', 'problem'}]. Falls back to walking the
    local headers when the central directory at the end is missing (a
    cut-short zip). Names are UTF-16 code units."""
    data = bytes(data)
    entries = []
    eocd = -1
    i = len(data) - 22
    while i >= max(0, len(data) - 66000):
        if _u32(data, i) == 0x06054b50:
            eocd = i
            break
        i -= 1

    def name_of(o, n, utf):
        raw = data[o:o + n]
        return utf8_decode(raw) if utf else latin1(raw)

    def take(name, method, flags, csize, at):
        if name.endswith('/'):
            return
        if flags & 1:
            entries.append({'name': name, 'data': None, 'problem': 'locked'})
            return
        raw = data[at:min(len(data), at + csize)]
        if method == 0:
            entries.append({'name': name, 'data': raw, 'problem': 'cut short' if len(raw) < csize else None})
        elif method == 8:
            out, complete = inflate(raw)
            entries.append({'name': name, 'data': out, 'problem': None if complete else 'cut short'})
        else:
            entries.append({'name': name, 'data': None,
                            'problem': 'packed in a way this cannot open (method %d)' % method})

    if eocd >= 0:
        count = _u16(data, eocd + 10)
        p = _u32(data, eocd + 16)
        k = 0
        while k < count and p + 46 <= len(data) and _u32(data, p) == 0x02014b50:
            flags = _u16(data, p + 8)
            method = _u16(data, p + 10)
            csize = _u32(data, p + 20)
            nlen = _u16(data, p + 28)
            xlen = _u16(data, p + 30)
            clen = _u16(data, p + 32)
            local = _u32(data, p + 42)
            name = name_of(p + 46, nlen, flags & 0x800)
            if local + 30 <= len(data) and _u32(data, local) == 0x04034b50:
                at = local + 30 + _u16(data, local + 26) + _u16(data, local + 28)
                take(name, method, flags, csize, at)
            p += 46 + nlen + xlen + clen
            k += 1
        if entries:
            return entries
    p = 0
    while p + 30 <= len(data):
        if _u32(data, p) != 0x04034b50:
            p += 1
            continue
        flags = _u16(data, p + 6)
        method = _u16(data, p + 8)
        csize = _u32(data, p + 18)
        nlen = _u16(data, p + 26)
        xlen = _u16(data, p + 28)
        name = name_of(p + 30, nlen, flags & 0x800)
        at = p + 30 + nlen + xlen
        if (flags & 8) and csize == 0:
            q = at
            while q + 4 <= len(data) and _u32(data, q) != 0x04034b50 and _u32(data, q) != 0x02014b50:
                q += 1
            csize = q - at
        take(name, method, flags, csize, at)
        p = at + max(csize, 1)
    return entries


def _dos_time(when):
    y, mo, d, h, mi, s = when
    return (h << 11) | (mi << 5) | (s >> 1), ((y - 1980) << 9) | (mo << 5) | d


def zip_files(files, when=None):
    """Writes a zip of stored (uncompressed) files: [{'name', 'data'}], where
    data is bytes or a string of code units. when is (y, m, d, h, mi, s),
    by default noon on 1 January 2026 as in the browser app."""
    t, d = _dos_time(when or (2026, 1, 1, 12, 0, 0))
    locals_ = []
    central = []
    offset = 0
    for f in files:
        name = utf8_encode(f['name'])
        data = f['data']
        data = utf8_encode(data) if isinstance(data, str) else bytes(data)
        crc = crc32(data)
        h = struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0x800, 0, t, d, crc, len(data), len(data), len(name), 0) + name
        c = struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0x800, 0, t, d, crc, len(data), len(data),
                        len(name), 0, 0, 0, 0, 0, offset) + name
        locals_.append(h)
        locals_.append(data)
        central.append(c)
        offset += len(h) + len(data)
    csize = sum(len(c) for c in central)
    end = struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(files), len(files), csize, offset, 0)
    return b''.join(locals_ + central + [end])
