"""Zip files: .xlsx and .ods are zips, people zip up a term's worth of rotas,
and several calendars go back out as one zip. A small inflate (RFC 1951)
and a store-only zip writer (a port of src/model/10-zip.js).

inflate_raw() uses the standard library's zlib when it can and falls back
to the ported decoder, so damaged data gives the same message as the app.
"""

import struct
import zlib

from .core import cp1252_decode, utf8_decode, utf8_encode, valid_utf8
from .jscompat import JSError

LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258]
LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0]
DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
             4097, 6145, 8193, 12289, 16385, 24577]
DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13]
CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15]


def build_huffman(lengths):
    counts = [0] * 16
    offs = [0] * 16
    for v in lengths:
        counts[v] += 1
    counts[0] = 0
    for i in range(1, 16):
        offs[i] = (offs[i - 1] + counts[i - 1]) & 0xffff
    symbols = [0] * len(lengths)
    for i, v in enumerate(lengths):
        if v:
            symbols[offs[v]] = i
            offs[v] += 1
    return {'counts': counts, 'symbols': symbols}


def _inflate_port(data):
    out = bytearray()
    st = {'pos': 0, 'buf': 0, 'cnt': 0}
    n = len(data)

    def bits(k):
        while st['cnt'] < k:
            if st['pos'] >= n:
                raise JSError('The compressed data ends too soon.')
            st['buf'] |= data[st['pos']] << st['cnt']
            st['pos'] += 1
            st['cnt'] += 8
        v = st['buf'] & ((1 << k) - 1)
        st['buf'] >>= k
        st['cnt'] -= k
        return v

    def decode(h):
        code = first = index = 0
        counts, symbols = h['counts'], h['symbols']
        for ln in range(1, 16):
            code |= bits(1)
            count = counts[ln]
            if code - count < first:
                k = index + (code - first)
                return symbols[k] if k < len(symbols) else 0
            index += count
            first += count
            first <<= 1
            code <<= 1
        raise JSError('Damaged compressed data.')

    fixed_lit = fixed_dist = None
    final = 0
    while not final:
        final = bits(1)
        typ = bits(2)
        if typ == 0:
            st['buf'] = 0
            st['cnt'] = 0
            pos = st['pos']
            if pos + 4 > n:
                raise JSError('The compressed data ends too soon.')
            ln = data[pos] | (data[pos + 1] << 8)
            nlen = data[pos + 2] | (data[pos + 3] << 8)
            if (ln ^ 0xffff) != nlen:
                raise JSError('Damaged compressed data.')
            pos += 4
            if pos + ln > n:
                raise JSError('The compressed data ends too soon.')
            out += data[pos:pos + ln]
            st['pos'] = pos + ln
            continue
        if typ == 1:
            if fixed_lit is None:
                lens = [8] * 144 + [9] * 112 + [7] * 24 + [8] * 8
                fixed_lit = build_huffman(lens)
                fixed_dist = build_huffman([5] * 30)
            lit, dist = fixed_lit, fixed_dist
        elif typ == 2:
            hlit = bits(5) + 257
            hdist = bits(5) + 1
            hclen = bits(4) + 4
            cl = [0] * 19
            for i in range(hclen):
                cl[CL_ORDER[i]] = bits(3)
            clh = build_huffman(cl)
            lens = [0] * (hlit + hdist)
            i = 0
            total = hlit + hdist
            while i < total:
                sym = decode(clh)
                if sym < 16:
                    lens[i] = sym
                    i += 1
                elif sym == 16:
                    prev = lens[i - 1] if i > 0 else 0
                    r = 3 + bits(2)
                    for _ in range(r):
                        if i < total:
                            lens[i] = prev
                        i += 1
                elif sym == 17:
                    r = 3 + bits(3)
                    i += r
                else:
                    r = 11 + bits(7)
                    i += r
            lit = build_huffman(lens[:hlit])
            dist = build_huffman(lens[hlit:])
        else:
            raise JSError('Damaged compressed data.')
        while True:
            sym = decode(lit)
            if sym < 256:
                out.append(sym)
            elif sym == 256:
                break
            else:
                li = sym - 257
                if li >= len(LEN_BASE):
                    raise JSError('Damaged compressed data.')
                ln = LEN_BASE[li] + bits(LEN_EXTRA[li])
                di = decode(dist)
                if di >= len(DIST_BASE):
                    raise JSError('Damaged compressed data.')
                d = DIST_BASE[di] + bits(DIST_EXTRA[di])
                if d > len(out):
                    raise JSError('Damaged compressed data.')
                for _ in range(ln):
                    out.append(out[-d])
    return bytes(out)


def inflate_raw(data, size_hint=None):
    data = bytes(data)
    try:
        d = zlib.decompressobj(-15)
        out = d.decompress(data)
        if d.eof:
            return out
    except zlib.error:
        pass
    return _inflate_port(data)


def crc32(b):
    return zlib.crc32(bytes(b)) & 0xffffffff


def is_zip(b):
    return len(b) > 4 and b[0] == 0x50 and b[1] == 0x4b and (b[2] == 3 or b[2] == 5)


def _u16(b, i):
    return (b[i] if 0 <= i < len(b) else 0) | ((b[i + 1] if 0 <= i + 1 < len(b) else 0) << 8)


def _u32(b, i):
    return (_u16(b, i) | (_u16(b, i + 2) << 16)) & 0xffffffff


def read_zip(b):
    """Returns [{'name', 'size', 'encrypted', 'method', 'bytes': callable}].

    Read from the central directory at the end.
    """
    b = bytes(b)
    eocd = -1
    i = len(b) - 22
    stop = max(0, len(b) - 66000)
    while i >= stop:
        if b[i] == 0x50 and b[i + 1] == 0x4b and b[i + 2] == 5 and b[i + 3] == 6:
            eocd = i
            break
        i -= 1
    if eocd < 0:
        raise JSError('This zip file is cut short: its table of contents is missing.')
    count = _u16(b, eocd + 10)
    p = _u32(b, eocd + 16)
    entries = []
    for _ in range(count):
        if _u32(b, p) != 0x02014b50:
            raise JSError('This zip file is damaged.')
        method, flags = _u16(b, p + 10), _u16(b, p + 8)
        csize, usize = _u32(b, p + 20), _u32(b, p + 24)
        nlen, xlen, clen = _u16(b, p + 28), _u16(b, p + 30), _u16(b, p + 32)
        local = _u32(b, p + 42)
        name_bytes = b[p + 46:p + 46 + nlen]
        name = utf8_decode(name_bytes) if (flags & 0x800) or valid_utf8(name_bytes, 0) else cp1252_decode(name_bytes)
        p += 46 + nlen + xlen + clen
        if name.endswith('/'):
            continue

        def reader(local=local, method=method, csize=csize, usize=usize, flags=flags):
            if flags & 1:
                raise JSError('This zip is locked with a password.')
            start = local + 30 + _u16(b, local + 26) + _u16(b, local + 28)
            raw = b[start:start + csize]
            if method == 0:
                return raw
            if method == 8:
                return inflate_raw(raw, usize)
            raise JSError('This zip uses a kind of compression this tool does not read (method %d).' % method)
        entries.append({'name': name, 'size': usize, 'encrypted': bool(flags & 1), 'method': method, 'bytes': reader})
    return entries


def zip_entry(entries, name):
    low = name.lower()
    for e in entries:
        if e['name'].lower() == low:
            return e
    return None


def write_zip(files, when=None):
    """Store-only zip writer. files: [{'name', 'data' (str or bytes)}].

    Every entry gets the same DOS date and time, 2027-01-01 12:00 unless
    `when` ({'y', 'm', 'd', 'h', 'mi'}) says otherwise, so the bytes are
    the same each time.
    """
    dt = when or {'y': 2027, 'm': 1, 'd': 1, 'h': 12, 'mi': 0}
    dos_time = ((dt['h'] << 11) | (dt['mi'] << 5)) & 0xffff
    dos_date = (((dt['y'] - 1980) << 9) | (dt['m'] << 5) | dt['d']) & 0xffff
    parts, central = [], []
    offset = 0
    for f in files:
        data = utf8_encode(f['data']) if isinstance(f['data'], str) else bytes(f['data'])
        name_b = utf8_encode(f['name'])
        crc = crc32(data)
        head = struct.pack('<IHHHHHIIIHH', 0x04034b50, 20, 0x800, 0, dos_time, dos_date, crc,
                           len(data) & 0xffffffff, len(data) & 0xffffffff, len(name_b) & 0xffff, 0)
        parts += [head, name_b, data]
        central.append((struct.pack('<IHHHHHHIIIHHHHHII', 0x02014b50, 20, 20, 0x800, 0, dos_time, dos_date, crc,
                                    len(data) & 0xffffffff, len(data) & 0xffffffff, len(name_b) & 0xffff,
                                    0, 0, 0, 0, 0, offset & 0xffffffff), name_b))
        offset += len(head) + len(name_b) + len(data)
    csize = 0
    for c, nb in central:
        parts += [c, nb]
        csize += len(c) + len(nb)
    parts.append(struct.pack('<IHHHHIIH', 0x06054b50, 0, 0, len(files) & 0xffff, len(files) & 0xffff,
                             csize & 0xffffffff, offset & 0xffffffff, 0))
    return b''.join(parts)
