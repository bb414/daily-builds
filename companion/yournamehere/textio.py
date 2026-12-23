"""Bytes, text encodings and zip files."""
import base64
import codecs
import io
import re
import zipfile
import zlib

from .jslike import code_units


class UserError(Exception):
    """Something the person can put right; the message is shown as it is."""


class Encrypted(Exception):
    """A zip entry needs a password."""


def utf8(s):
    try:
        return s.encode('utf-8')
    except UnicodeEncodeError:
        # join split pairs; a half on its own becomes the replacement character
        return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'replace').encode('utf-8')


def from_utf8(data):
    return bytes(data).removeprefix(codecs.BOM_UTF8).decode('utf-8', 'replace')


CP1252_HIGH = [0x20AC, 0xFFFD, 0x201A, 0x0192, 0x201E, 0x2026, 0x2020, 0x2021, 0x02C6, 0x2030, 0x0160,
               0x2039, 0x0152, 0xFFFD, 0x017D, 0xFFFD, 0xFFFD, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014,
               0x02DC, 0x2122, 0x0161, 0x203A, 0x0153, 0xFFFD, 0x017E, 0x0178]
_CP1252 = {0x80 + i: cp for i, cp in enumerate(CP1252_HIGH)}


def from_cp1252(data):
    return bytes(data).decode('latin-1').translate(_CP1252)


def _utf16(data, little):
    return data[:len(data) // 2 * 2].decode('utf-16-le' if little else 'utf-16-be', 'surrogatepass')


def decode_text(data):
    """Work out how a text file was saved and decode it: (text, encoding).

    Spreadsheet programs save CSV files as UTF-8 (with or without a byte order
    mark), as Windows-1252 ("CSV" in older Excel) or as UTF-16 ("Unicode text").
    """
    if isinstance(data, str):
        return data, 'text'
    if data.startswith(codecs.BOM_UTF8):
        return from_utf8(data[3:]), 'UTF-8 with byte order mark'
    if data.startswith(b'\xff\xfe'):
        return _utf16(data[2:], True), 'UTF-16'
    if data.startswith(b'\xfe\xff'):
        return _utf16(data[2:], False), 'UTF-16'
    # UTF-16 without a mark: every other byte is zero in mostly-Latin text
    probe = data[:400]
    even, odd = probe[::2].count(0), probe[1::2].count(0)
    if len(probe) > 8 and odd > len(probe) * 0.3 and even == 0:
        return _utf16(data, True), 'UTF-16'
    if len(probe) > 8 and even > len(probe) * 0.3 and odd == 0:
        return _utf16(data, False), 'UTF-16'
    try:
        return data.decode('utf-8'), 'UTF-8'
    except UnicodeDecodeError:
        return from_cp1252(data), 'Windows-1252'


# Names web browsers use for encodings that Python knows by another name.
_CHARSETS = {'iso-8859-9': 'cp1254', 'gb2312': 'gbk', 'shift_jis': 'cp932', 'shift-jis': 'cp932',
             'ks_c_5601-1987': 'cp949', 'euc-kr': 'cp949', 'tis-620': 'cp874', 'utf-16': 'utf-16-le'}


def decode_charset(data, charset):
    cs = (charset or 'utf-8').lower()
    if re.search(r'utf-?8|us-ascii|ascii', cs):
        return from_utf8(data)
    if re.search(r'1252|8859-1|latin1|latin-1', cs):
        return from_cp1252(data)
    try:
        return data.decode(_CHARSETS.get(cs, cs), 'replace')
    except LookupError:
        return decode_text(data)[0]


def b64decode(s):
    clean = re.sub(r'[^A-Za-z0-9+/]', '', s)
    if len(clean) % 4 == 1:
        clean = clean[:-1]
    return base64.b64decode(clean + '=' * (-len(clean) % 4))


def b64encode(data):
    return base64.b64encode(data).decode('ascii')


def qp_bytes(s, cut=False):
    """Undo quoted-printable text. Characters past ASCII become UTF-8, or are cut to one byte."""
    raw = re.sub(r'=\r?\n', '', s)
    out = bytearray()
    i = 0
    while i < len(raw):
        if raw[i] == '=' and re.fullmatch(r'[0-9A-Fa-f]{2}', raw[i + 1:i + 3]):
            out.append(int(raw[i + 1:i + 3], 16))
            i += 3
            continue
        for u in code_units(raw[i]):
            out += bytes([u & 255]) if cut or u < 128 else utf8(chr(u))
        i += 1
    return bytes(out)


# ---------------------------------------------------------------- zip files

class Zip:
    """What could be read from a zip: (name, data) pairs and plain notes about the rest."""

    def __init__(self):
        self.entries = []
        self.notes = []
        self.damaged = False

    def get(self, name):
        for n, data in self.entries:
            if n == name:
                return data
        for n, data in self.entries:
            if n.lower() == name.lower():
                return data
        return None


def _u16(b, p):
    return int.from_bytes(b[p:p + 2], 'little')


def _u32(b, p):
    return int.from_bytes(b[p:p + 4], 'little')


def _entry_name(flags, raw):
    return from_utf8(raw) if flags & 0x800 else decode_text(raw)[0]


def _unpack(method, data):
    if method == 0:
        return data
    if method != 8:
        raise ValueError(f'unknown packing method {method}')
    d = zlib.decompressobj(-15)
    out = d.decompress(data)
    if not d.eof:
        raise ValueError('compressed data ends early')
    return out


def read_zip(data):
    """Read a zip (Word, Excel, PowerPoint and OpenDocument files are zips).

    Python's zipfile refuses a file that was cut short, because the directory
    is at the end. Here the local headers are walked from the start instead,
    and every complete entry is kept.
    """
    out = Zip()
    end = data.rfind(b'PK\x05\x06', max(0, len(data) - 65557), max(0, len(data) - 18))
    if end >= 0 and _u32(data, end + 16) < len(data):
        _read_directory(data, end, out)
    else:
        out.damaged = True
        _walk_local_headers(data, out)
    return out


def _read_directory(data, end, out):
    p = _u32(data, end + 16)
    for _ in range(_u16(data, end + 10)):
        if p + 46 > len(data):
            break
        if data[p:p + 4] != b'PK\x01\x02':
            out.damaged = True
            break
        flags, method, csize = _u16(data, p + 8), _u16(data, p + 10), _u32(data, p + 20)
        nlen, xlen, clen, local = _u16(data, p + 28), _u16(data, p + 30), _u16(data, p + 32), _u32(data, p + 42)
        name = _entry_name(flags, data[p + 46:p + 46 + nlen])
        p += 46 + nlen + xlen + clen
        if flags & 1:
            raise Encrypted()
        if name.endswith('/'):
            continue
        if local + 30 > len(data) or data[local:local + 4] != b'PK\x03\x04':
            out.damaged = True
            out.notes.append(f'{name} is missing from the file')
            continue
        start = local + 30 + _u16(data, local + 26) + _u16(data, local + 28)
        try:
            out.entries.append((name, _unpack(method, data[start:start + csize])))
        except (ValueError, zlib.error):
            out.damaged = True
            out.notes.append(f'{name} could not be unpacked')


def _walk_local_headers(data, out):
    p = 0
    while p + 30 <= len(data) and data[p:p + 4] == b'PK\x03\x04':
        flags, method, csize = _u16(data, p + 6), _u16(data, p + 8), _u32(data, p + 18)
        nlen, xlen = _u16(data, p + 26), _u16(data, p + 28)
        name = _entry_name(flags, data[p + 30:p + 30 + nlen])
        start = p + 30 + nlen + xlen
        if flags & 1:
            raise Encrypted()
        if flags & 8 and csize == 0:
            # sizes come after the data: look for the next header signature
            found = [q for q in (data.find(b'PK\x07\x08', start), data.find(b'PK\x03\x04', start)) if q >= 0]
            csize = (min(found) if found else max(start, len(data) - 3)) - start
        if start + csize > len(data):
            out.notes.append(f'{name} is cut short')
            break
        try:
            if not name.endswith('/'):
                out.entries.append((name, _unpack(method, data[start:start + csize])))
        except (ValueError, zlib.error):
            out.notes.append(f'{name} could not be unpacked')
        p = start + csize
        if flags & 8:
            p += 16 if data[p:p + 4] == b'PK\x07\x08' else 12


def write_zip(files):
    """Write (name, data, stored) files as a zip; every entry gets the same time so outputs are repeatable."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data, stored in files:
            info = zipfile.ZipInfo(name, (2026, 12, 23, 9, 0, 0))
            info.compress_type = zipfile.ZIP_STORED if stored or len(data) <= 64 else zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)
    return buf.getvalue()
