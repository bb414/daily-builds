"""Reading a PDF file: objects, the cross-reference table (classic tables, xref
streams and object streams), filters, the standard password handler and the
page tree. When the cross-reference table is missing or wrong (a damaged or
cut-short file) the objects are found by walking the file instead.
"""

import math
import re

from . import crypto
from .bytesutil import concat, from_latin1, inflate, latin1, utf8_encode
from .jscompat import (JS_SPACE, at, is_int, is_num, jsre, js_round, num, num_str, parse_int, test, to_int32,
                       trunc_index, truthy, units)


class PName:
    """A PDF name such as /Type."""

    __slots__ = ('name',)

    def __init__(self, name):
        self.name = name


class PRef:
    """A reference to another object: "12 0 R"."""

    __slots__ = ('num', 'gen')

    def __init__(self, n, g):
        self.num = n
        self.gen = g


class PStr:
    """A PDF string as bytes; hex is True for <...> strings."""

    __slots__ = ('bytes', 'hex')

    def __init__(self, b, hexa=False):
        self.bytes = b
        self.hex = bool(hexa)


class POp:
    """A keyword or content-stream operator."""

    __slots__ = ('op',)

    def __init__(self, op):
        self.op = op


class PStream:
    """A stream: its dictionary, its raw bytes and, once decoded, a Decoded."""

    __slots__ = ('dict', 'raw', 'num', 'gen', 'decoded')

    def __init__(self, d, raw, n, g):
        self.dict = d
        self.raw = raw
        self.num = n
        self.gen = g
        self.decoded = None


PDF_TYPES = (dict, list, PName, PRef, PStr, POp, PStream)


def is_obj(v):
    """typeof v === 'object' for a non-null PDF value."""
    return isinstance(v, PDF_TYPES)


def prop(v, key):
    """v.key for a PDF value: only dictionaries have keys."""
    if type(v) is dict:
        return v.get(key)
    return None


def name_of(v):
    return v.name if isinstance(v, PName) else ''


WS = bytearray(256)
for _c in (0, 9, 10, 12, 13, 32):
    WS[_c] = 1
DELIM = bytearray(256)
for _c in b'()<>[]{}/%':
    DELIM[_c] = 1

_NUM_PREFIX = re.compile(r'[+-]?(?:\d+\.?\d*|\.\d+)')
_TWO53 = 9007199254740992


def _parse_float(s):
    """parseFloat for the digit runs the lexer collects."""
    m = _NUM_PREFIX.match(s)
    if not m:
        return None
    v = float(m.group(0))
    if math.isfinite(v) and v.is_integer() and abs(v) <= _TWO53:
        return int(v)
    return v


_HEX_DIGITS = '0123456789abcdefABCDEF'


def _parse_hex(s):
    """parseInt(s, 16): leading white space, a sign, an optional 0x, then hex
    digits; None where JavaScript gives NaN."""
    s = s.lstrip(JS_SPACE)
    sign = 1
    if s[:1] in ('+', '-'):
        sign = -1 if s[0] == '-' else 1
        s = s[1:]
    if s[:2] in ('0x', '0X'):
        s = s[2:]
    k = 0
    while k < len(s) and s[k] in _HEX_DIGITS:
        k += 1
    if not k:
        return None
    return sign * int(s[:k], 16)


class Lexer:
    """Tokens from PDF bytes: numbers, PName, PStr, POp (keywords and
    operators), or one of '[' ']' '<<' '>>' '{' '}'. None at the end."""

    __slots__ = ('b', 'pos', 'end')

    def __init__(self, b, pos=0, end=None):
        self.b = b
        self.pos = pos
        n = len(b)
        self.end = n if end is None or end > n else end

    def _at(self, i):
        b = self.b
        return b[i] if 0 <= i < len(b) else -1

    def skip_space(self):
        b = self.b
        end = self.end
        pos = self.pos
        while True:
            while pos < end and WS[b[pos]]:
                pos += 1
            if pos < end and b[pos] == 37:
                while pos < end and b[pos] != 10 and b[pos] != 13:
                    pos += 1
            else:
                break
        self.pos = pos

    def next(self):
        b = self.b
        while True:
            self.skip_space()
            if self.pos >= self.end:
                return None
            c = b[self.pos]
            if c == 91:
                self.pos += 1
                return '['
            if c == 93:
                self.pos += 1
                return ']'
            if c == 123:
                self.pos += 1
                return '{'
            if c == 125:
                self.pos += 1
                return '}'
            if c == 60:
                if self._at(self.pos + 1) == 60:
                    self.pos += 2
                    return '<<'
                return self.hex_string()
            if c == 62:
                if self._at(self.pos + 1) == 62:
                    self.pos += 2
                    return '>>'
                self.pos += 1
                continue
            if c == 40:
                return self.literal_string()
            if c == 47:
                self.pos += 1
                parts = []
                end = self.end
                while self.pos < end and not WS[b[self.pos]] and not DELIM[b[self.pos]]:
                    ch = b[self.pos]
                    if ch == 35 and self.pos + 2 < end:
                        h = _parse_hex(chr(b[self.pos + 1]) + chr(b[self.pos + 2]))
                        if h is not None:
                            parts.append(chr(h & 0xffff))
                            self.pos += 3
                            continue
                    parts.append(chr(ch))
                    self.pos += 1
                return PName(''.join(parts))
            if 48 <= c <= 57 or c == 43 or c == 45 or c == 46:
                start = self.pos
                self.pos += 1
                end = self.end
                while self.pos < end:
                    d = b[self.pos]
                    if 48 <= d <= 57 or d == 46:
                        self.pos += 1
                    else:
                        break
                s = latin1(b, start, self.pos)
                if s in ('-', '+', '.', '-.'):
                    return 0
                if s.find('-', 1) > 0:
                    s = s[:s.find('-', 1)]
                v = _parse_float(s)
                return 0 if v is None else v
            start = self.pos
            end = self.end
            while self.pos < end and not WS[b[self.pos]] and not DELIM[b[self.pos]]:
                self.pos += 1
            if self.pos == start:
                self.pos += 1
                continue
            return POp(latin1(b, start, self.pos))

    def hex_string(self):
        b = self.b
        self.pos += 1
        out = bytearray()
        hi = -1
        end = self.end
        while self.pos < end and b[self.pos] != 62:
            c = b[self.pos]
            self.pos += 1
            if 48 <= c <= 57:
                v = c - 48
            elif 65 <= c <= 70:
                v = c - 55
            elif 97 <= c <= 102:
                v = c - 87
            else:
                continue
            if hi < 0:
                hi = v
            else:
                out.append((hi << 4) | v)
                hi = -1
        if hi >= 0:
            out.append((hi << 4) & 255)
        self.pos += 1
        return PStr(bytes(out), True)

    def literal_string(self):
        b = self.b
        self.pos += 1
        out = bytearray()
        depth = 1
        while self.pos < self.end:
            c = b[self.pos]
            self.pos += 1
            if c == 40:
                depth += 1
            elif c == 41:
                depth -= 1
                if depth == 0:
                    break
            elif c == 92:
                c = self._at(self.pos)
                self.pos += 1
                if c == 110:
                    c = 10
                elif c == 114:
                    c = 13
                elif c == 116:
                    c = 9
                elif c == 98:
                    c = 8
                elif c == 102:
                    c = 12
                elif c == 13:
                    if self._at(self.pos) == 10:
                        self.pos += 1
                    continue
                elif c == 10:
                    continue
                elif 48 <= c <= 55:
                    v = c - 48
                    k = 0
                    while k < 2 and 48 <= self._at(self.pos) <= 55:
                        v = v * 8 + self._at(self.pos) - 48
                        self.pos += 1
                        k += 1
                    c = v & 255
                elif c < 0:
                    c = 0
            out.append(c)
        return PStr(bytes(out), False)


class Parser:
    """Parser over a lexer; resolves "n g R" into PRef."""

    __slots__ = ('lx', 'buf')

    def __init__(self, lexer):
        self.lx = lexer
        self.buf = []

    def tok(self):
        if self.buf:
            return self.buf.pop(0)
        return self.lx.next()

    def peek(self, k):
        while len(self.buf) <= k:
            t = self.lx.next()
            if t is None:
                return None
            self.buf.append(t)
        return self.buf[k]

    def obj(self, depth=0):
        t = self.tok()
        if t is None:
            return None
        if depth > 200:
            return None
        if is_num(t):
            if is_int(t) and t >= 0:
                g = self.peek(0)
                r = self.peek(1)
                if is_num(g) and is_int(g) and isinstance(r, POp) and r.op == 'R':
                    del self.buf[0:2]
                    return PRef(t, g)
            return t
        if t == '[':
            arr = []
            while True:
                p = self.peek(0)
                if p is None:
                    break
                if p == ']':
                    self.tok()
                    break
                if isinstance(p, POp) and (p.op == 'endobj' or p.op == 'stream'):
                    break
                arr.append(self.obj(depth + 1))
            return arr
        if t == '<<':
            d = {}
            while True:
                k = self.peek(0)
                if k is None:
                    break
                if k == '>>':
                    self.tok()
                    break
                if isinstance(k, POp) and (k.op == 'endobj' or k.op == 'stream'):
                    break
                key = self.tok()
                if not isinstance(key, PName):
                    continue
                nxt = self.peek(0)
                if nxt == '>>' or nxt is None:
                    d[key.name] = None
                    continue
                d[key.name] = self.obj(depth + 1)
            return d
        if isinstance(t, POp):
            if t.op == 'true':
                return True
            if t.op == 'false':
                return False
            if t.op == 'null':
                return None
        return t


# ---- filters ------------------------------------------------------------------

def _unpredict(data, parms):
    """Undoes a TIFF or PNG predictor (used on xref streams and pictures)."""
    pred = num(prop(parms, 'Predictor'), 1)
    if pred < 2:
        return data
    colors = num(prop(parms, 'Colors'), 1)
    bpc = num(prop(parms, 'BitsPerComponent'), 8)
    cols = num(prop(parms, 'Columns'), 1)
    width = colors * bpc * cols / 8
    if not width > 0:
        return data
    if not math.isfinite(width):
        return data if pred == 2 else b''
    bpp = max(1, math.ceil(colors * bpc / 8))
    row_len = math.ceil(width)
    if pred == 2:
        out = bytearray(data)
        r = 0
        while r + row_len <= len(out):
            for i in range(bpp, row_len):
                out[r + i] = (out[r + i] + out[r + i - bpp]) & 255
            r += row_len
        return bytes(out)
    rows = len(data) // (row_len + 1)
    out = bytearray(rows * row_len)
    prev = 0
    have_prev = False
    for r in range(rows):
        kind = data[r * (row_len + 1)]
        base = r * (row_len + 1) + 1
        cur = r * row_len
        for i in range(row_len):
            a = out[cur + i - bpp] if i >= bpp else 0
            up = out[prev + i] if have_prev else 0
            c = out[prev + i - bpp] if (have_prev and i >= bpp) else 0
            v = data[base + i]
            if kind == 1:
                v += a
            elif kind == 2:
                v += up
            elif kind == 3:
                v += (a + up) >> 1
            elif kind == 4:
                p = a + up - c
                pa, pb, pc = abs(p - a), abs(p - up), abs(p - c)
                v += a if (pa <= pb and pa <= pc) else (up if pb <= pc else c)
            out[cur + i] = v & 255
        prev = cur
        have_prev = True
    return bytes(out)


def _lzw_decode(data, early):
    out = bytearray()
    table = [bytes([i]) for i in range(256)] + [None, None]
    bit_pos = 0
    width = 9
    prev = None
    total = len(data) * 8
    while bit_pos + width <= total:
        code = 0
        for k in range(width):
            byte = data[(bit_pos + k) >> 3]
            code = (code << 1) | ((byte >> (7 - ((bit_pos + k) & 7))) & 1)
        bit_pos += width
        if code == 256:
            table = [bytes([i]) for i in range(256)] + [None, None]
            width = 9
            prev = None
            continue
        if code == 257:
            break
        if code < len(table) and table[code]:
            entry = table[code]
        elif prev:
            entry = prev + prev[:1]
        else:
            break
        out += entry
        if prev:
            table.append(prev + entry[:1])
        prev = entry
        lim = len(table) + early
        if lim >= 2048:
            width = 12
        elif lim >= 1024:
            width = 11
        elif lim >= 512:
            width = 10
        if len(table) >= 4096:
            width = 12
    return bytes(out)


def _ascii85(data):
    out = bytearray()
    group = []
    for c in data:
        if c == 126:
            break
        if WS[c]:
            continue
        if c == 122 and not group:
            out += b'\x00\x00\x00\x00'
            continue
        if c < 33 or c > 117:
            continue
        group.append(c - 33)
        if len(group) == 5:
            v = 0
            for g in group:
                v = v * 85 + g
            v &= 0xffffffff
            out += bytes(((v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255))
            group = []
    if len(group) > 1:
        n = len(group)
        group += [84] * (5 - n)
        v = 0
        for g in group:
            v = v * 85 + g
        v &= 0xffffffff
        b = ((v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255)
        out += bytes(b[:n - 1])
    return bytes(out)


def _ascii_hex(data):
    lx = Lexer(b'<' + bytes(data) + b'>')
    return lx.hex_string().bytes


def _run_length(data):
    out = bytearray()
    i = 0
    n_d = len(data)
    while i < n_d:
        n = data[i]
        i += 1
        if n == 128:
            break
        if n < 128:
            k = 0
            while k <= n and i < n_d:
                out.append(data[i])
                i += 1
                k += 1
        else:
            v = data[i] if i < n_d else 0
            i += 1
            out += bytes([v]) * (257 - n)
    return bytes(out)


IMAGE_FILTERS = {'DCTDecode', 'DCT', 'JPXDecode', 'CCITTFaxDecode', 'CCF', 'JBIG2Decode'}


class Decoded:
    """A stream's bytes after its filters, whether all of it came out, and the
    image filter (if any) that was left undecoded."""

    __slots__ = ('data', 'complete', 'image', 'unknown')

    def __init__(self, data, complete, image=None, unknown=None):
        self.data = data
        self.complete = complete
        self.image = image
        self.unknown = unknown


def decode_filters(raw, filters, parms):
    data = bytes(raw)
    complete = True
    for i, f in enumerate(filters):
        p = at(parms, i)
        if not truthy(p):
            p = None
        if f in ('FlateDecode', 'Fl'):
            out, ok = inflate(data)
            if not ok:
                complete = False
            data = _unpredict(out, p)
        elif f in ('LZWDecode', 'LZW'):
            data = _unpredict(_lzw_decode(data, num(prop(p, 'EarlyChange'), 1)), p)
        elif f in ('ASCII85Decode', 'A85'):
            data = _ascii85(data)
        elif f in ('ASCIIHexDecode', 'AHx'):
            data = _ascii_hex(data)
        elif f in ('RunLengthDecode', 'RL'):
            data = _run_length(data)
        elif f == 'Crypt':
            continue
        elif f in IMAGE_FILTERS:
            return Decoded(data, complete, image=f)
        else:
            return Decoded(b'', False, unknown=f)
    return Decoded(data, complete)


# ---- the document ---------------------------------------------------------------

class PdfError(Exception):
    """A file that cannot be read, with a code and a plain message."""

    def __init__(self, code, message):
        Exception.__init__(self, message)
        self.code = code
        self.message = message


_STARTXREF = jsre(r'startxref\s+(\d+)')
_ENDSTREAM = jsre(r'^\s*endstream')
_OBJ_RE = re.compile(rb'(\d+)[ \t\r\n\f\x00]+(\d+)[ \t\r\n\f\x00]+obj\b')
_OBJSTM_RE = jsre(r'\/Type\s*\/ObjStm')
_XREF_TYPE_RE = jsre(r'\/Type\s*\/XRef')

PAD = from_latin1('\x28\xBF\x4E\x5E\x4E\x75\x8A\x41\x64\x00\x4E\x56\xFF\xFA\x01\x08'
                  '\x2E\x2E\x00\xB6\xD0\x68\x3E\x80\x2F\x0C\xA9\xFE\x64\x53\x69\x7A')


def _pad_password(pw):
    b = from_latin1(pw or '')
    n = min(32, len(b))
    return b[:n] + PAD[:32 - n]


def _str_bytes(v):
    return v.bytes if isinstance(v, PStr) else b''


def _bytes_eq(a, b):
    return bytes(a) == bytes(b)


def hash_r6(pw, salt, udata, R):
    """The AES-256 password hash (revision 5 is a single SHA-256)."""
    K = crypto.sha256(bytes(pw) + bytes(salt) + bytes(udata))
    if R == 5:
        return K
    i = 0
    while True:
        unit = bytes(pw) + K + bytes(udata)
        E = crypto.aes_encrypt_cbc_nopad(K[:16], K[16:32], unit * 64)
        m = sum(E[:16]) % 3
        K = crypto.sha256(E) if m == 0 else crypto.sha384(E) if m == 1 else crypto.sha512(E)
        i += 1
        if i >= 64 and E[-1] <= i - 32:
            break
    return K[:32]


class PdfDoc:
    """An open PDF: its objects, password handling and pages."""

    def __init__(self, data, password=''):
        self.bytes = bytes(data)
        self.xref = {}
        self.cache = {}
        self.obj_stms = {}
        self.trailer = None
        self.notes = []
        self.rebuilt = False
        self.crypt = None
        self.cut_short = False
        self.locked = None
        self.unlocked_with = None
        self._pages = None
        b = self.bytes
        head = latin1(b, 0, min(len(b), 1024))
        k = head.find('%PDF-')
        if k < 0:
            raise PdfError('not-pdf', 'This is not a PDF file.')
        self.version = head[k + 5:k + 8]
        tail = latin1(b, max(0, len(b) - 2048))
        if '%%EOF' not in tail:
            self.cut_short = True
        try:
            ok = self.read_xref()
        except Exception:
            ok = False
        if ok:
            ok = self.xref_looks_right()
        if not ok:
            self.rebuild()
        if self.trailer is None:
            self.trailer = {}
        if self.cut_short and self.rebuilt:
            self.notes = [n for n in self.notes if 'index of contents' not in n]
        if not truthy(prop(self.trailer, 'Root')) and not self.xref:
            raise PdfError('damaged', 'The file is too damaged to read: no part of it could be found.')
        self.setup_crypt(password)

    # -- the index of contents

    def read_xref(self):
        b = self.bytes
        tail = latin1(b, max(0, len(b) - 1100))
        k = tail.rfind('startxref')
        if k < 0:
            return False
        m = _STARTXREF.search(tail[k:])
        if not m:
            return False
        offset = parse_int(m.group(1))
        seen = set()
        trailer = None
        while 0 <= offset < len(b) and offset not in seen:
            if not is_int(offset):
                return False
            offset = int(offset)
            seen.add(offset)
            lx = Lexer(b, offset)
            lx.skip_space()
            if latin1(b, lx.pos, lx.pos + 4) == 'xref':
                lx.pos += 4
                t = self.read_xref_table(lx)
                if t is not None and is_num(prop(t, 'XRefStm')):
                    self.read_xref_stream(t['XRefStm'])
            else:
                t = self.read_xref_stream(offset)
            if not truthy(t):
                return False
            if not truthy(trailer):
                trailer = t
            prev = prop(t, 'Prev')
            offset = prev if is_num(prev) else -1
        self.trailer = trailer
        return bool(trailer is not None and truthy(prop(trailer, 'Root')))

    def read_xref_table(self, lx):
        p = Parser(lx)
        while True:
            a = p.peek(0)
            if isinstance(a, POp) and a.op == 'trailer':
                p.tok()
                break
            if not is_num(a):
                return None
            start = p.tok()
            count = p.tok()
            if not is_num(count):
                return None
            i = 0
            while i < count:
                off = p.tok()
                gen = p.tok()
                kind = p.tok()
                if not is_num(off) or not isinstance(kind, POp):
                    return None
                n = start + i
                if kind.op == 'n' and n not in self.xref and off > 0:
                    self.xref[n] = {'type': 1, 'offset': off, 'gen': gen}
                elif n not in self.xref:
                    self.xref[n] = {'type': 0}
                i += 1
        d = p.obj()
        return d if (truthy(d) and is_obj(d)) else None

    def read_xref_stream(self, offset):
        o = self.parse_indirect_at(offset, True)
        if not o or not isinstance(o['value'], PStream):
            return None
        st = o['value']
        d = st.dict
        W = prop(d, 'W')
        if not truthy(W) or not isinstance(W, list):
            return None
        data = self.decode_stream(st, True).data
        w = [num(x, 0) for x in W] + [None, None, None]
        index = prop(d, 'Index')
        if not isinstance(index, list):
            index = [0, num(prop(d, 'Size'), 0)]
        nan = float('nan')
        row_len = w[0] + w[1] + w[2] if (w[0] is not None and w[1] is not None and w[2] is not None) else nan
        state = {'pos': 0}

        def field(n, dflt):
            if n is None or not truthy(n):
                return dflt
            v = 0
            k = 0
            while k < n:
                pos = state['pos']
                v = v * 256 + data[pos] if (0 <= pos < len(data) and v == v) else nan
                state['pos'] = pos + 1
                k += 1
            return v

        s = 0
        while s + 1 < len(index):
            start, count = index[s], index[s + 1]
            if is_num(start) and is_num(count):
                i = 0
                while i < count:
                    if state['pos'] + row_len > len(data):
                        break
                    kind = field(w[0], 1)
                    f2 = field(w[1], 0)
                    f3 = field(w[2], 0)
                    n = start + i
                    i += 1
                    if n in self.xref:
                        continue
                    if kind == 1:
                        self.xref[n] = {'type': 1, 'offset': f2, 'gen': f3}
                    elif kind == 2:
                        self.xref[n] = {'type': 2, 'stream': f2, 'index': f3}
                    else:
                        self.xref[n] = {'type': 0}
            s += 2
        return d

    def xref_looks_right(self):
        checked = 0
        bad = 0
        b = self.bytes
        for n, e in self.xref.items():
            if e['type'] != 1:
                continue
            checked += 1
            if checked > 40:
                break
            off = e['offset']
            if off != off:
                bad += 1
                continue
            off = trunc_index(off)
            s = latin1(b, off, min(len(b), off + 32))
            try:
                ok = test(jsre(r'^\s*' + num_str(n) + r'\s+\d+\s+obj'), s)
            except re.error:
                ok = False
            if not ok:
                bad += 1
        if checked and bad > max(1, checked / 10):
            self.notes.append('Its index of contents pointed to the wrong places, so the file was read object by object.')
            return False
        return True

    def rebuild(self):
        """Walks the whole file for "n g obj" when the index is missing or wrong."""
        self.rebuilt = True
        self.xref = {}
        self.cache = {}
        b = self.bytes
        for m in _OBJ_RE.finditer(b):
            i = m.start()
            if i > 0 and 48 <= b[i - 1] <= 57:
                continue
            self.xref[parse_int(m.group(1))] = {'type': 1, 'offset': i, 'gen': parse_int(m.group(2))}
        trailer = None
        t = b.rfind(b'trailer')
        while t >= 0 and trailer is None:
            try:
                d = Parser(Lexer(b, t + 7)).obj()
                if truthy(d) and truthy(prop(d, 'Root')):
                    trailer = d
            except Exception:
                pass
            t = b.rfind(b'trailer', 0, t - 1 + 7) if t > 0 else -1
        for n, e in list(self.xref.items()):
            head = latin1(b, e['offset'], e['offset'] + 200)
            if test(_OBJSTM_RE, head):
                try:
                    st = self.get(n)
                    if isinstance(st, PStream):
                        pairs = self.obj_stm_index(n, st)
                        for i, pair in enumerate(pairs):
                            if pair[0] not in self.xref:
                                self.xref[pair[0]] = {'type': 2, 'stream': n, 'index': i}
                except Exception:
                    pass
            if trailer is None and test(_XREF_TYPE_RE, head):
                try:
                    st = self.get(n)
                    if isinstance(st, PStream) and truthy(prop(st.dict, 'Root')):
                        trailer = st.dict
                except Exception:
                    pass
        if trailer is None:
            for n in list(self.xref.keys()):
                try:
                    o = self.get(n)
                    if truthy(o) and isinstance(prop(o, 'Type'), PName) and o['Type'].name == 'Catalog':
                        trailer = {'Root': PRef(n, 0)}
                        break
                except Exception:
                    pass
        if trailer is not None and not truthy(prop(trailer, 'Encrypt')):
            k = b.rfind(b'/Encrypt')
            if k >= 0:
                d = Parser(Lexer(b, k + 8)).obj()
                if isinstance(d, PRef) or (truthy(d) and is_obj(d)):
                    trailer['Encrypt'] = d
        if trailer is not None and not truthy(prop(trailer, 'ID')):
            k = b.rfind(b'/ID')
            if k >= 0:
                d = Parser(Lexer(b, k + 3)).obj()
                if isinstance(d, list):
                    trailer['ID'] = d
        self.trailer = trailer
        if not self.cut_short:
            self.notes.append('Its index of contents was missing or broken, so the file was read object by object.')

    # -- objects

    def parse_indirect_at(self, offset, no_decrypt=False):
        if not is_int(offset):
            return None
        offset = int(offset)
        if offset < 0:
            offset = 0
        lx = Lexer(self.bytes, offset)
        p = Parser(lx)
        n = p.tok()
        g = p.tok()
        kw = p.tok()
        if not is_num(n) or not is_num(g) or not isinstance(kw, POp) or kw.op != 'obj':
            return None
        value = p.obj()
        after = p.peek(0)
        if isinstance(after, POp) and after.op == 'stream' and truthy(value) and is_obj(value) \
                and not isinstance(value, list):
            p.buf = []
            pos = lx.pos
            b = self.bytes
            nb = len(b)
            if pos + 1 < nb and b[pos] == 13 and b[pos + 1] == 10:
                pos += 2
            elif pos < nb and (b[pos] == 10 or b[pos] == 13):
                pos += 1
            length = prop(value, 'Length')
            if isinstance(length, PRef):
                try:
                    length = self.get(length)
                except Exception:
                    length = None
            end = -1
            if is_num(length) and length >= 0 and pos + length <= nb:
                e0 = trunc_index(pos + length)
                check = latin1(b, e0, min(nb, e0 + 24))
                if test(_ENDSTREAM, check):
                    end = e0
            if end < 0:
                span = max(4096, (length if is_num(length) else 0) + 4096)
                limit = trunc_index(min(nb, pos + span))
                k = b.find(b'endstream', pos, max(pos, limit))
                if k < 0:
                    k = b.find(b'endstream', pos)
                    if k < 0:
                        k = nb
                        self.cut_short = True
                end = k
                while end > pos and (b[end - 1] == 10 or b[end - 1] == 13):
                    end -= 1
            value = PStream(value, b[pos:end], n, g)
        if not no_decrypt and self.crypt is not None:
            value = self.decrypt_obj(value, n, g)
        return {'num': n, 'gen': g, 'value': value}

    def obj_stm_index(self, n, st):
        if n in self.obj_stms:
            return self.obj_stms[n]['pairs']
        data = self.decode_stream(st).data
        count = num(prop(st.dict, 'N'), 0)
        first = num(prop(st.dict, 'First'), 0)
        lx = Lexer(data, 0, first)
        pairs = []
        i = 0
        while i < count:
            a = lx.next()
            o = lx.next()
            if not is_num(a) or not is_num(o):
                break
            pairs.append((a, o))
            i += 1
        self.obj_stms[n] = {'pairs': pairs, 'data': data, 'first': first}
        return pairs

    def get(self, ref):
        n = ref.num if isinstance(ref, PRef) else ref
        try:
            if n in self.cache:
                return self.cache[n]
        except TypeError:
            return None
        e = self.xref.get(n)
        v = None
        self.cache[n] = None
        if e is not None and e['type'] == 1:
            o = self.parse_indirect_at(e['offset'])
            if o and o['num'] == n:
                v = o['value']
        elif e is not None and e['type'] == 2:
            st = self.get(e['stream'])
            if isinstance(st, PStream):
                self.obj_stm_index(e['stream'], st)
                info = self.obj_stms[e['stream']]
                idx = e['index']
                pair = info['pairs'][idx] if (is_int(idx) and 0 <= idx < len(info['pairs'])) else None
                if pair is None or pair[0] != n:
                    pair = next((q for q in info['pairs'] if q[0] == n), None)
                if pair is not None:
                    start = info['first'] + pair[1]
                    if is_int(start) and start >= 0:
                        v = Parser(Lexer(info['data'], int(start))).obj()
        self.cache[n] = v
        return v

    def r(self, v):
        """Follows references until a direct value."""
        guard = 0
        while isinstance(v, PRef) and guard < 32:
            guard += 1
            v = self.get(v)
        return v

    def decode_stream(self, st, raw=False):
        if not isinstance(st, PStream):
            return Decoded(b'', False)
        if st.decoded is not None and not raw:
            return st.decoded
        d = st.dict
        filters = self.r(prop(d, 'Filter'))
        parms = self.r(prop(d, 'DecodeParms'))
        if not truthy(parms):
            parms = self.r(prop(d, 'DP'))
        if not isinstance(filters, list):
            filters = [filters] if truthy(filters) else []
        if not isinstance(parms, list):
            parms = [parms]
        names = [name_of(self.r(f)) for f in filters]
        ps = []
        for i in range(len(names)):
            v = self.r(at(parms, i))
            ps.append(v if truthy(v) else None)
        res = decode_filters(st.raw, names, ps)
        if not raw:
            st.decoded = res
        return res

    # -- passwords

    def setup_crypt(self, password):
        enc = self.r(prop(self.trailer, 'Encrypt'))
        if not truthy(enc):
            return
        flt = name_of(prop(enc, 'Filter'))
        if flt != 'Standard':
            raise PdfError('cert', 'This PDF is locked to a certificate or a digital rights system, not a password, '
                                   'so it cannot be opened here.')
        V = num(prop(enc, 'V'), 0)
        R = num(prop(enc, 'R'), 2)
        O = _str_bytes(prop(enc, 'O'))
        U = _str_bytes(prop(enc, 'U'))
        P = to_int32(num(prop(enc, 'P'), -1))
        ids = prop(self.trailer, 'ID')
        id0 = _str_bytes(self.r(at(ids, 0))) if isinstance(ids, list) else b''
        method = 'rc4'
        length = num(prop(enc, 'Length'), 40) / 8
        encrypt_meta = prop(enc, 'EncryptMetadata') is not False
        stm_identity = str_identity = False
        if V >= 4:
            cf = self.r(prop(enc, 'CF'))
            if not truthy(cf):
                cf = {}

            def pick(name_obj):
                nm = name_obj.name if isinstance(name_obj, PName) else 'Identity'
                if nm == 'Identity':
                    return 'identity'
                f = prop(cf, nm)
                if not truthy(f):
                    f = {}
                cfm = name_of(prop(f, 'CFM')) if isinstance(prop(f, 'CFM'), PName) else 'None'
                if cfm == 'AESV2':
                    return 'aes128'
                if cfm == 'AESV3':
                    return 'aes256'
                if cfm == 'V2':
                    return 'rc4'
                return 'identity'

            sm = pick(prop(enc, 'StmF'))
            sm2 = pick(prop(enc, 'StrF'))
            stm_identity = sm == 'identity'
            str_identity = sm2 == 'identity'
            method = sm if sm != 'identity' else sm2
            if method == 'aes128':
                length = 16
            if V == 4 and method == 'rc4':
                std = prop(cf, 'StdCF')
                length = num(prop(std, 'Length') if truthy(std) else None, 16)
            if length > 16 and method != 'aes256':
                length = length / 8
        key = None
        self.unlocked_with = None
        pw_units = units(password or '')
        if R >= 5:
            def try_pw(pw):
                p = utf8_encode(pw)[:127]
                val_salt, key_salt = U[32:40], U[40:48]
                if _bytes_eq(hash_r6(p, val_salt, b'', R), U[:32]):
                    k = hash_r6(p, key_salt, b'', R)
                    return crypto.aes_decrypt(k, _str_bytes(prop(enc, 'UE')), bytes(16), True)
                u48 = U[:48]
                if _bytes_eq(hash_r6(p, O[32:40], u48, R), O[:32]):
                    k = hash_r6(p, O[40:48], u48, R)
                    return crypto.aes_decrypt(k, _str_bytes(prop(enc, 'OE')), bytes(16), True)
                return None

            key = try_pw('')
            if key is not None:
                self.unlocked_with = 'none'
            elif pw_units:
                key = try_pw(pw_units)
                if key is not None:
                    self.unlocked_with = 'password'
            method = 'aes256'
        else:
            n_len = 5 if R == 2 else length
            n_cut = trunc_index(n_len)
            p_bytes = bytes((P & 255, (P >> 8) & 255, (P >> 16) & 255, (P >> 24) & 255))

            def user_key(pw):
                parts = [_pad_password(pw), O[:32], p_bytes, id0]
                if R >= 4 and not encrypt_meta:
                    parts.append(b'\xff\xff\xff\xff')
                h = crypto.md5(concat(parts))
                if R >= 3:
                    for _ in range(50):
                        h = crypto.md5(h[:max(0, n_cut)])
                k = h[:max(0, n_cut)]
                if R == 2:
                    ok = _bytes_eq(crypto.rc4(k, PAD), U[:32]) if k else False
                else:
                    if not k:
                        return None
                    x = crypto.rc4(k, crypto.md5(PAD + id0))
                    for i in range(1, 20):
                        x = crypto.rc4(bytes(b ^ i for b in k), x)
                    ok = _bytes_eq(x, U[:16])
                return k if ok else None

            def owner_to_user(pw):
                h = crypto.md5(_pad_password(pw))
                if R >= 3:
                    for _ in range(50):
                        h = crypto.md5(h)
                k = h[:max(0, n_cut)]
                if not k:
                    return ''
                x = O[:32]
                if R == 2:
                    x = crypto.rc4(k, x)
                else:
                    for i in range(19, -1, -1):
                        x = crypto.rc4(bytes(b ^ i for b in k), x)
                s = latin1(x)
                pad_at = latin1(PAD)
                for cut in range(0, 33):
                    if pad_at.startswith(s[cut:]):
                        s = s[:cut]
                        break
                return s

            key = user_key('')
            if key is not None:
                self.unlocked_with = 'none'
            elif pw_units:
                key = user_key(pw_units)
                if key is not None:
                    self.unlocked_with = 'password'
                else:
                    key = user_key(owner_to_user(pw_units))
                    if key is not None:
                        self.unlocked_with = 'owner'
        if key is None:
            if pw_units:
                raise PdfError('wrong-password', 'That password does not open this file.')
            raise PdfError('password', 'This statement is locked with a password.')
        enc_ref = prop(self.trailer, 'Encrypt')
        self.crypt = {'key': key, 'method': method, 'R': R, 'stmIdentity': stm_identity, 'strIdentity': str_identity,
                      'encryptMeta': encrypt_meta, 'encNum': enc_ref.num if isinstance(enc_ref, PRef) else -1}
        self.cache = {}
        self.obj_stms = {}
        self.locked = {'R': R, 'method': method, 'needed': self.unlocked_with != 'none'}

    def obj_key(self, n, g):
        c = self.crypt
        if c['method'] == 'aes256':
            return c['key']
        n = to_int32(n)
        g = to_int32(g)
        parts = [c['key'], bytes((n & 255, (n >> 8) & 255, (n >> 16) & 255, g & 255, (g >> 8) & 255))]
        if c['method'] == 'aes128':
            parts.append(b'sAlT')
        return crypto.md5(concat(parts))[:min(16, len(c['key']) + 5)]

    def decrypt_bytes(self, data, n, g, is_stream):
        c = self.crypt
        if (is_stream and c['stmIdentity']) or (not is_stream and c['strIdentity']):
            return data
        k = self.obj_key(n, g)
        if c['method'] == 'rc4':
            return crypto.rc4(k, data)
        if len(data) < 16:
            return data
        return crypto.aes_decrypt(k, data)

    def decrypt_obj(self, v, n, g):
        if n == self.crypt['encNum']:
            return v

        def walk(x, depth):
            if depth > 64:
                return x
            if isinstance(x, PStr):
                return PStr(self.decrypt_bytes(x.bytes, n, g, False), x.hex)
            if isinstance(x, list):
                return [walk(y, depth + 1) for y in x]
            if isinstance(x, PStream):
                d = walk(x.dict, depth + 1)
                kind = name_of(prop(d, 'Type'))
                if kind == 'XRef':
                    return x
                if kind == 'Metadata' and not self.crypt['encryptMeta']:
                    return PStream(d, x.raw, n, g)
                return PStream(d, self.decrypt_bytes(x.raw, n, g, True), n, g)
            if type(x) is dict:
                return {k: walk(val, depth + 1) for k, val in x.items()}
            return x

        return walk(v, 0)

    # -- pages

    def pages(self):
        if self._pages is not None:
            return self._pages
        out = []
        seen = set()
        inherit = ('Resources', 'MediaBox', 'CropBox', 'Rotate')

        def walk(ref, inherited, depth):
            if depth > 64:
                return
            key = ref.num if isinstance(ref, PRef) else None
            if key is not None:
                if key in seen:
                    return
                seen.add(key)
            node = self.r(ref)
            if not truthy(node) or not is_obj(node):
                return
            inh = dict(inherited)
            if type(node) is dict:
                for k in inherit:
                    if k in node:
                        inh[k] = node[k]
            kind = name_of(prop(node, 'Type'))
            kids = self.r(prop(node, 'Kids'))
            if kind == 'Pages' or (isinstance(kids, list) and kind != 'Page'):
                if isinstance(kids, list):
                    for k in kids:
                        walk(k, inh, depth + 1)
            else:
                res = self.r(inh.get('Resources'))
                out.append({'node': node, 'ref': key, 'Resources': res if truthy(res) else {},
                            'MediaBox': self.r(inh.get('MediaBox')), 'CropBox': self.r(inh.get('CropBox')),
                            'Rotate': num(self.r(inh.get('Rotate')), 0)})

        try:
            root = self.r(self.trailer['Root']) if truthy(prop(self.trailer, 'Root')) else None
        except Exception:
            root = None
        if truthy(root) and truthy(prop(root, 'Pages')):
            walk(root['Pages'], {}, 0)
        if not out:
            for n in sorted(self.xref.keys()):
                try:
                    o = self.get(n)
                except Exception:
                    o = None
                if truthy(o) and is_obj(o) and isinstance(prop(o, 'Type'), PName) and o['Type'].name == 'Page':
                    parent = self.r(o.get('Parent'))
                    if not truthy(parent):
                        parent = {}
                    res = self.r(o.get('Resources'))
                    if not truthy(res):
                        res = self.r(prop(parent, 'Resources'))
                    if not truthy(res):
                        res = {}
                    mb = self.r(o.get('MediaBox'))
                    if not truthy(mb):
                        mb = self.r(prop(parent, 'MediaBox'))
                    rot = o['Rotate'] if 'Rotate' in o else prop(parent, 'Rotate')
                    out.append({'node': o, 'ref': n, 'Resources': res, 'MediaBox': mb,
                                'CropBox': self.r(o.get('CropBox')), 'Rotate': num(self.r(rot), 0)})
            if out:
                self.notes.append('Its list of pages was missing, so the pages were found one by one.')
        if not out:
            raise PdfError('damaged', 'The file stops before any of its pages: the download was cut short too early '
                                      'to rescue anything. Download it again.' if self.cut_short else
                           'No pages could be found in this file: it is too damaged to read.')
        for p in out:
            crop = p['CropBox']
            box = crop if isinstance(crop, list) and len(crop) == 4 else p['MediaBox']
            if not isinstance(box, list) or len(box) != 4:
                box = [0, 0, 595.28, 841.89]
            box = [num(self.r(v), 0) for v in box]
            p['box'] = [min(box[0], box[2]), min(box[1], box[3]), max(box[0], box[2]), max(box[1], box[3])]
            p['rotate'] = ((js_round(p['Rotate'] / 90) * 90) % 360 + 360) % 360
        self._pages = out
        return out

    def page_content(self, page):
        """The bytes of a page's content streams joined, and whether any were cut."""
        contents = prop(page['node'], 'Contents')
        c = self.r(contents)
        if not truthy(c):
            return b'', True, truthy(contents)
        if not isinstance(c, list):
            c = [c]
        parts = []
        complete = True
        missing = False
        for s in c:
            st = self.r(s)
            if not isinstance(st, PStream):
                missing = True
                continue
            res = self.decode_stream(st)
            if not res.complete:
                complete = False
            parts.append(res.data)
            parts.append(b'\n')
        return b''.join(parts), complete, missing

