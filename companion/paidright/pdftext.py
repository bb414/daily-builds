"""Text out of simple text-based PDF payslips, with the standard library only.

Payroll software writes payslips as ordinary PDFs: a page whose content stream
(usually compressed with Flate) draws text runs with fonts. This module finds
the pages, decompresses their content, follows the text operators (BT and ET,
Tf, Td, TD, Tm, T*, Tj, TJ, ' and ", with q, Q and cm for the page transform,
and Do for text inside form XObjects), works out where each run starts and
ends, then puts runs on the same baseline into one line, left to right, with
spaces for the gaps between them (two or more for a column gap, which is what
the payslip reader looks for in a header row).

Characters come from the font's ToUnicode map (bfchar and bfrange) when it has
one; otherwise from its encoding (WinAnsi, MacRoman or a Differences list), and
failing that from the bytes themselves.

It copes with ordinary payroll PDFs, not every PDF. When it cannot get text
out (an encrypted file, a scanned image, fonts without a usable character map)
it raises PdfTextError with a message that says so in plain words.
"""
import base64
import math
import re
import zlib


class PdfTextError(Exception):
    """The PDF could not be read as text. The message says why, for the person reading it."""


class Ref:
    __slots__ = ('num', 'gen')

    def __init__(self, num, gen):
        self.num, self.gen = num, gen


class Name(str):
    """A PDF name such as /Font (kept apart from strings, which are bytes)."""


class Keyword(str):
    """A bare word in a PDF: an operator in a content stream, or obj, stream, R and so on."""


class Stream:
    def __init__(self, info, raw):
        self.info, self.raw = info, raw


WHITESPACE = b'\x00\t\n\x0c\r '
DELIMITERS = b'()<>[]{}/%'
_NUMBER = re.compile(rb'[+-]?(?:\d+\.?\d*|\.\d+)')
_OBJ_HEADER = re.compile(rb'(?<![0-9])(\d+)\s+(\d+)\s+obj\b')
_TRAILER = re.compile(rb'trailer\s*<<')
_REF_TAIL = re.compile(rb'\s+(\d+)\s+R(?![A-Za-z])')
_INLINE_DATA = re.compile(rb'\sID\s')
_INLINE_END = re.compile(rb'\sEI(?=\s|$)')
_ESCAPES = {ord('n'): b'\n', ord('r'): b'\r', ord('t'): b'\t', ord('b'): b'\b', ord('f'): b'\f', ord('('): b'(',
            ord(')'): b')', ord('\\'): b'\\'}


class Lexer:
    """Reads PDF objects from bytes: numbers, names, strings, arrays, dictionaries,
    references and keywords."""

    def __init__(self, data, pos=0, refs=True):
        self.data, self.pos, self.refs = data, pos, refs

    def skip_space(self):
        data, n = self.data, len(self.data)
        while self.pos < n:
            c = data[self.pos]
            if c in WHITESPACE:
                self.pos += 1
            elif c == 0x25:  # % comment
                while self.pos < n and data[self.pos] not in b'\r\n':
                    self.pos += 1
            else:
                break

    def next(self):
        """The next object, or a Keyword, or None at the end of the data."""
        self.skip_space()
        data, n = self.data, len(self.data)
        if self.pos >= n:
            return None
        c = data[self.pos]
        if c == 0x2F:  # /
            return self._name()
        if c == 0x28:  # (
            return self._literal()
        if c == 0x3C:  # <
            if data[self.pos + 1:self.pos + 2] == b'<':
                self.pos += 2
                return self._dict()
            return self._hex()
        if c == 0x5B:  # [
            self.pos += 1
            return self._array()
        if data[self.pos:self.pos + 2] == b'>>':
            self.pos += 2
            return Keyword('>>')
        if c in b'>]{})':
            self.pos += 1
            return Keyword(chr(c))
        m = _NUMBER.match(data, self.pos)
        if m and (m.end() >= n or data[m.end()] in WHITESPACE or data[m.end()] in DELIMITERS):
            self.pos = m.end()
            text = m.group(0)
            value = float(text) if b'.' in text else int(text)
            if self.refs and isinstance(value, int):
                ref = self._maybe_ref(value)
                if ref:
                    return ref
            return value
        start = self.pos
        while self.pos < n and data[self.pos] not in WHITESPACE and data[self.pos] not in DELIMITERS:
            self.pos += 1
        if self.pos == start:
            self.pos += 1
        word = data[start:self.pos].decode('latin-1')
        return {'true': True, 'false': False, 'null': None}.get(word, Keyword(word))

    def _maybe_ref(self, num):
        m = _REF_TAIL.match(self.data, self.pos)
        if m:
            self.pos = m.end()
            return Ref(num, int(m.group(1)))
        return None

    def _name(self):
        data, n = self.data, len(self.data)
        self.pos += 1
        start = self.pos
        while self.pos < n and data[self.pos] not in WHITESPACE and data[self.pos] not in DELIMITERS:
            self.pos += 1
        raw = data[start:self.pos]
        raw = re.sub(rb'#([0-9A-Fa-f]{2})', lambda m: bytes([int(m.group(1), 16)]), raw)
        return Name(raw.decode('latin-1'))

    def _literal(self):
        data, n = self.data, len(self.data)
        self.pos += 1
        depth, out = 1, bytearray()
        while self.pos < n:
            c = data[self.pos]
            self.pos += 1
            if c == 0x5C:  # backslash
                if self.pos >= n:
                    break
                e = data[self.pos]
                self.pos += 1
                if e in _ESCAPES:
                    out += _ESCAPES[e]
                elif 0x30 <= e <= 0x37:
                    digits = bytes([e])
                    while len(digits) < 3 and self.pos < n and 0x30 <= data[self.pos] <= 0x37:
                        digits += bytes([data[self.pos]])
                        self.pos += 1
                    out.append(int(digits, 8) & 0xFF)
                elif e == 0x0D:
                    if data[self.pos:self.pos + 1] == b'\n':
                        self.pos += 1
                elif e != 0x0A:
                    out.append(e)
            elif c == 0x28:
                depth += 1
                out.append(c)
            elif c == 0x29:
                depth -= 1
                if depth == 0:
                    break
                out.append(c)
            else:
                out.append(c)
        return bytes(out)

    def _hex(self):
        end = self.data.find(b'>', self.pos)
        if end < 0:
            end = len(self.data)
        digits = re.sub(rb'[^0-9A-Fa-f]', b'', self.data[self.pos + 1:end])
        self.pos = end + 1
        if len(digits) % 2:
            digits += b'0'
        return bytes.fromhex(digits.decode('ascii'))

    def _array(self):
        out = []
        while True:
            v = self.next()
            if v is None or (isinstance(v, Keyword) and v == ']'):
                return out
            out.append(v)

    def _dict(self):
        out = {}
        while True:
            k = self.next()
            if k is None or (isinstance(k, Keyword) and k == '>>'):
                return out
            v = self.next()
            if isinstance(k, Name):
                out[str(k)] = v
            if isinstance(v, Keyword) and v == '>>':
                return out


class Document:
    """The objects of a PDF file, found by scanning for 'n g obj', plus those packed
    in object streams, and the trailer."""

    def __init__(self, data):
        if b'%PDF-' not in data[:1024]:
            raise PdfTextError('This is not a PDF file.')
        self.data = data
        self.objects = {}
        self.trailer = {}
        self._scan()
        if 'Encrypt' in self.trailer:
            raise PdfTextError('This PDF is encrypted (password-protected or restricted), so its text cannot be read here.'
                               ' Open it in a PDF viewer, select all the text, copy it into a .txt file and check that.')
        self._unpack_object_streams()

    def _scan(self):
        data, pos = self.data, 0
        while True:
            m = _OBJ_HEADER.search(data, pos)
            if not m:
                break
            lex = Lexer(data, m.end())
            try:
                value = lex.next()
            except (IndexError, ValueError):
                pos = m.end()
                continue
            end = lex.pos
            if isinstance(value, dict):
                lex.skip_space()
                if data.startswith(b'stream', lex.pos):
                    value, end = self._read_stream(value, lex.pos + 6)
                    if isinstance(value.info.get('Type'), Name) and value.info['Type'] == 'XRef':
                        self.trailer.update(value.info)
            self.objects[int(m.group(1))] = value
            pos = max(end, m.end())
        for m in _TRAILER.finditer(data):
            lex = Lexer(data, m.end() - 2)
            t = lex.next()
            if isinstance(t, dict):
                self.trailer.update(t)

    def _read_stream(self, info, pos):
        data = self.data
        if data[pos:pos + 2] == b'\r\n':
            pos += 2
        elif data[pos:pos + 1] in (b'\n', b'\r'):
            pos += 1
        length = info.get('Length')
        if isinstance(length, int) and 0 <= length <= len(data) - pos:
            after = data[pos + length:pos + length + 20].lstrip(b'\r\n \t')
            if after.startswith(b'endstream'):
                end = data.find(b'endstream', pos + length)
                return Stream(info, data[pos:pos + length]), end + 9
        end = data.find(b'endstream', pos)
        if end < 0:
            end = len(data)
        raw = data[pos:end]
        if raw.endswith(b'\r\n'):
            raw = raw[:-2]
        elif raw.endswith((b'\n', b'\r')):
            raw = raw[:-1]
        return Stream(info, raw), end + 9

    def _unpack_object_streams(self):
        for num, obj in list(self.objects.items()):
            if not isinstance(obj, Stream) or obj.info.get('Type') != 'ObjStm':
                continue
            try:
                body = self.stream_data(obj)
            except PdfTextError:
                continue
            count, first = self.resolve(obj.info.get('N')), self.resolve(obj.info.get('First'))
            if not isinstance(count, int) or not isinstance(first, int):
                continue
            head = Lexer(body, 0, refs=False)
            pairs = [(head.next(), head.next()) for _ in range(count)]
            for obj_num, offset in pairs:
                if isinstance(obj_num, int) and isinstance(offset, int) and obj_num not in self.objects:
                    self.objects[obj_num] = Lexer(body, first + offset).next()

    def resolve(self, v, depth=0):
        while isinstance(v, Ref) and depth < 32:
            v = self.objects.get(v.num)
            depth += 1
        return v

    def stream_data(self, stream):
        """The decoded bytes of a stream, after its filters."""
        filters = self.resolve(stream.info.get('Filter'))
        params = self.resolve(stream.info.get('DecodeParms'))
        if not isinstance(filters, list):
            filters = [filters] if filters else []
        if not isinstance(params, list):
            params = [params] * len(filters)
        data = stream.raw
        for f, p in zip(filters, params + [None] * len(filters)):
            data = _decode(str(self.resolve(f)), data, self.resolve(p) if isinstance(p, (dict, Ref)) else None, self)
        return data

    def pages(self):
        """The page dictionaries in reading order, with inherited resources filled in."""
        root = self.resolve(self.trailer.get('Root'))
        out = []
        if isinstance(root, dict):
            self._walk(self.resolve(root.get('Pages')), {}, out, set())
        if not out:
            for num in sorted(self.objects):
                obj = self.objects[num]
                if isinstance(obj, dict) and obj.get('Type') == 'Page':
                    out.append(obj)
        return out

    def _walk(self, node, inherited, out, seen):
        if not isinstance(node, dict) or id(node) in seen:
            return
        seen.add(id(node))
        here = dict(inherited)
        if 'Resources' in node:
            here['Resources'] = node['Resources']
        kids = self.resolve(node.get('Kids'))
        if node.get('Type') == 'Page' or (not isinstance(kids, list) and 'Contents' in node):
            page = dict(here)
            page.update(node)
            out.append(page)
            return
        for kid in kids or []:
            self._walk(self.resolve(kid), here, out, seen)


def _decode(name, data, params, doc):
    if name in ('FlateDecode', 'Fl'):
        try:
            out = zlib.decompress(data)
        except zlib.error:
            try:
                out = zlib.decompressobj().decompress(data)
            except zlib.error:
                try:
                    out = zlib.decompressobj(-15).decompress(data)
                except zlib.error:
                    raise PdfTextError('A compressed part of this PDF is damaged, so its text cannot be read.')
        return _predict(out, params, doc)
    if name in ('ASCIIHexDecode', 'AHx'):
        digits = re.sub(rb'[^0-9A-Fa-f]', b'', data.split(b'>')[0])
        return bytes.fromhex((digits + b'0' * (len(digits) % 2)).decode('ascii'))
    if name in ('ASCII85Decode', 'A85'):
        body = data.strip()
        if body.startswith(b'<~'):
            body = body[2:]
        try:
            return base64.a85decode(re.sub(rb'\s', b'', body.split(b'~>')[0]))
        except ValueError:
            raise PdfTextError('An ASCII85 part of this PDF is damaged, so its text cannot be read.')
    raise PdfTextError('Part of this PDF uses ' + name + ' compression, which this reader does not handle.')


def _predict(data, params, doc):
    """Undo a PNG predictor (used by some producers on compressed streams)."""
    if not isinstance(params, dict):
        return data
    predictor = doc.resolve(params.get('Predictor')) or 1
    if predictor < 10:
        return data
    colors = doc.resolve(params.get('Colors')) or 1
    bpc = doc.resolve(params.get('BitsPerComponent')) or 8
    columns = doc.resolve(params.get('Columns')) or 1
    bpp = max(1, colors * bpc // 8)
    row_len = (colors * bpc * columns + 7) // 8
    out, prev = bytearray(), bytearray(row_len)
    for i in range(0, len(data), row_len + 1):
        kind, row = data[i], bytearray(data[i + 1:i + 1 + row_len])
        for j in range(len(row)):
            left = row[j - bpp] if j >= bpp else 0
            up = prev[j] if j < len(prev) else 0
            up_left = prev[j - bpp] if j >= bpp else 0
            if kind == 1:
                row[j] = (row[j] + left) & 0xFF
            elif kind == 2:
                row[j] = (row[j] + up) & 0xFF
            elif kind == 3:
                row[j] = (row[j] + (left + up) // 2) & 0xFF
            elif kind == 4:
                p = left + up - up_left
                pa, pb, pc = abs(p - left), abs(p - up), abs(p - up_left)
                row[j] = (row[j] + (left if pa <= pb and pa <= pc else up if pb <= pc else up_left)) & 0xFF
        out += row
        prev = row
    return bytes(out)


# Widths of the standard Helvetica glyphs for codes 32 to 126, in thousandths of the font size.
HELVETICA = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556,
             556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278,
             500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469,
             556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500,
             278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]

GLYPHS = {
    'space': ' ', 'exclam': '!', 'quotedbl': '"', 'numbersign': '#', 'dollar': '$', 'percent': '%', 'ampersand': '&',
    'quotesingle': "'", 'quoteright': '’', 'quoteleft': '‘', 'parenleft': '(', 'parenright': ')',
    'asterisk': '*', 'plus': '+', 'comma': ',', 'hyphen': '-', 'period': '.', 'slash': '/', 'zero': '0', 'one': '1',
    'two': '2', 'three': '3', 'four': '4', 'five': '5', 'six': '6', 'seven': '7', 'eight': '8', 'nine': '9',
    'colon': ':', 'semicolon': ';', 'less': '<', 'equal': '=', 'greater': '>', 'question': '?', 'at': '@',
    'bracketleft': '[', 'backslash': '\\', 'bracketright': ']', 'asciicircum': '^', 'underscore': '_', 'grave': '`',
    'braceleft': '{', 'bar': '|', 'braceright': '}', 'asciitilde': '~', 'sterling': '£', 'Euro': '€',
    'endash': '\u2013', 'emdash': '\u2014', 'bullet': '\u2022', 'quotedblleft': '\u201c', 'quotedblright': '\u201d',
    'ellipsis': '…', 'minus': '−', 'nbspace': '\xa0', 'degree': '°', 'multiply': '×',
    'divide': '÷', 'copyright': '©', 'registered': '®', 'section': '§', 'fi': 'fi', 'fl': 'fl',
}


def glyph_text(name):
    if name in GLYPHS:
        return GLYPHS[name]
    if len(name) == 1:
        return name
    m = re.fullmatch(r'uni([0-9A-Fa-f]{4})+', name)
    if m:
        return ''.join(chr(int(name[i:i + 4], 16)) for i in range(3, len(name), 4))
    m = re.fullmatch(r'u([0-9A-Fa-f]{4,6})', name)
    if m:
        return chr(int(m.group(1), 16))
    return ''


def parse_cmap(text):
    """A ToUnicode CMap: {code bytes: text}, and the code lengths its codespace allows."""
    mapping, lengths = {}, set()

    def hex_bytes(h):
        return bytes.fromhex(h if len(h) % 2 == 0 else h + '0')

    def utf16(b):
        return b.decode('utf-16-be', 'replace')
    for block in re.findall(r'begincodespacerange(.*?)endcodespacerange', text, re.S):
        for lo, _hi in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>', block):
            lengths.add(len(hex_bytes(lo)))
    for block in re.findall(r'beginbfchar(.*?)endbfchar', text, re.S):
        for src, dst in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>', block):
            mapping[hex_bytes(src)] = utf16(hex_bytes(dst))
    for block in re.findall(r'beginbfrange(.*?)endbfrange', text, re.S):
        for lo, hi, rest in re.findall(r'<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]*>)', block):
            lo_b, size = hex_bytes(lo), len(hex_bytes(lo))
            start, end = int.from_bytes(lo_b, 'big'), int.from_bytes(hex_bytes(hi), 'big')
            if end - start > 65535:
                continue
            if rest.startswith('['):
                for k, dst in enumerate(re.findall(r'<([0-9A-Fa-f]*)>', rest)):
                    mapping[(start + k).to_bytes(size, 'big')] = utf16(hex_bytes(dst))
            else:
                base = hex_bytes(rest[1:-1])
                for k in range(end - start + 1):
                    dst = (int.from_bytes(base, 'big') + k).to_bytes(len(base), 'big') if base else b''
                    mapping[(start + k).to_bytes(size, 'big')] = utf16(dst)
    return mapping, sorted(lengths)


_MAC_ROMAN = bytes(range(256)).decode('mac_roman')
# Windows-1252 as browsers decode it: the five bytes it leaves undefined stay as control characters.
WIN_ANSI = bytes(range(256)).decode('latin-1').translate(
    {b: bytes([b]).decode('cp1252') for b in range(0x80, 0xA0) if b not in (0x81, 0x8D, 0x8F, 0x90, 0x9D)})


class Font:
    """How to turn a font's codes into text and widths."""

    def __init__(self, doc, info):
        info = info if isinstance(info, dict) else {}
        self.base = str(doc.resolve(info.get('BaseFont')) or '')
        self.composite = doc.resolve(info.get('Subtype')) == 'Type0'
        self.cmap, self.code_lengths = {}, [2] if self.composite else [1]
        to_unicode = doc.resolve(info.get('ToUnicode'))
        if isinstance(to_unicode, Stream):
            try:
                self.cmap, lengths = parse_cmap(doc.stream_data(to_unicode).decode('latin-1'))
                if lengths:
                    self.code_lengths = lengths
            except PdfTextError:
                self.cmap = {}
        self.encoding = self._encoding(doc, doc.resolve(info.get('Encoding')))
        self.widths, self.default_width = {}, None
        if self.composite:
            self._cid_widths(doc, info)
        else:
            first = doc.resolve(info.get('FirstChar'))
            widths = doc.resolve(info.get('Widths'))
            if isinstance(first, int) and isinstance(widths, list):
                for k, w in enumerate(widths):
                    w = doc.resolve(w)
                    if isinstance(w, (int, float)):
                        self.widths[first + k] = w
        spaces = [c for c, t in self.cmap.items() if t == ' ']
        if spaces:
            self.space = self.width_of(int.from_bytes(spaces[0], 'big'))
        else:
            self.space = 278 if self.composite else self.width_of(32)

    def _encoding(self, doc, enc):
        base = _MAC_ROMAN if (enc == 'MacRomanEncoding' or (isinstance(enc, dict)
                                                           and enc.get('BaseEncoding') == 'MacRomanEncoding')) else WIN_ANSI
        table = {i: base[i] for i in range(256)}
        if isinstance(enc, dict):
            code = 0
            for item in doc.resolve(enc.get('Differences')) or []:
                if isinstance(item, int):
                    code = item
                elif isinstance(item, Name):
                    table[code] = glyph_text(str(item))
                    code += 1
        return table

    def _cid_widths(self, doc, info):
        kids = doc.resolve(info.get('DescendantFonts'))
        desc = doc.resolve(kids[0]) if isinstance(kids, list) and kids else None
        if not isinstance(desc, dict):
            return
        dw = doc.resolve(desc.get('DW'))
        self.default_width = dw if isinstance(dw, (int, float)) else 1000
        w = doc.resolve(desc.get('W')) or []
        i = 0
        while i < len(w):
            first = doc.resolve(w[i])
            nxt = doc.resolve(w[i + 1]) if i + 1 < len(w) else None
            if isinstance(nxt, list):
                for k, width in enumerate(nxt):
                    self.widths[first + k] = doc.resolve(width)
                i += 2
            elif i + 2 < len(w):
                for c in range(first, nxt + 1):
                    self.widths[c] = doc.resolve(w[i + 2])
                i += 3
            else:
                break

    def width_of(self, code):
        """Glyph width in thousandths of the font size."""
        if code in self.widths:
            return self.widths[code]
        if self.default_width is not None:
            return self.default_width
        name = self.base.lower()
        if 'courier' in name or 'mono' in name:
            return 600
        if 32 <= code <= 126:
            return HELVETICA[code - 32]
        return 556

    def codes(self, data):
        """Split a string into (code bytes, code number, text) for each glyph."""
        out, i, n = [], 0, len(data)
        while i < n:
            size = None
            for length in self.code_lengths:
                if data[i:i + length] in self.cmap:
                    size = length
                    break
            if size is None:
                size = self.code_lengths[0] if self.composite or len(self.code_lengths) == 1 else min(self.code_lengths)
            chunk = data[i:i + size]
            i += size
            code = int.from_bytes(chunk, 'big')
            if chunk in self.cmap:
                text = self.cmap[chunk]
            elif self.composite:
                text = chr(code) if 32 <= code < 0xD800 else ''
            else:
                text = self.encoding.get(code, '')
            out.append((chunk, code, text))
        return out


def _mul(a, b):
    return (a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5])


IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


class _State:
    def __init__(self):
        self.ctm = IDENTITY
        self.font, self.size, self.char_space, self.word_space, self.scale, self.leading, self.rise = \
            None, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0

    def copy(self):
        s = _State()
        s.__dict__.update(self.__dict__)
        return s


class PageReader:
    """Follows one page's content stream and collects its text runs."""

    def __init__(self, doc):
        self.doc, self.runs, self.images, self.fonts = doc, [], 0, {}

    def font(self, resources, name):
        fonts = self.doc.resolve((resources or {}).get('Font')) or {}
        ref = fonts.get(name)
        key = (ref.num if isinstance(ref, Ref) else id(fonts), name)
        if key not in self.fonts:
            self.fonts[key] = Font(self.doc, self.doc.resolve(ref))
        return self.fonts[key]

    def run(self, content, resources, ctm=IDENTITY, depth=0):
        resources = self.doc.resolve(resources) or {}
        gs = _State()
        gs.ctm = ctm
        stack, operands = [], []
        tm = tlm = IDENTITY
        lex = Lexer(content, 0, refs=False)
        while True:
            tok = lex.next()
            if tok is None:
                break
            if not isinstance(tok, Keyword):
                operands.append(tok)
                continue
            op = str(tok)
            try:
                if op == 'BI':
                    self._skip_inline_image(lex)
                elif op == 'q':
                    stack.append(gs.copy())
                elif op == 'Q' and stack:
                    gs = stack.pop()
                elif op == 'cm' and len(operands) >= 6:
                    gs.ctm = _mul(tuple(float(v) for v in operands[-6:]), gs.ctm)
                elif op == 'BT':
                    tm = tlm = IDENTITY
                elif op == 'Tf' and len(operands) >= 2:
                    gs.font, gs.size = self.font(resources, str(operands[-2])), float(operands[-1])
                elif op == 'Tc' and operands:
                    gs.char_space = float(operands[-1])
                elif op == 'Tw' and operands:
                    gs.word_space = float(operands[-1])
                elif op == 'Tz' and operands:
                    gs.scale = float(operands[-1]) / 100
                elif op == 'TL' and operands:
                    gs.leading = float(operands[-1])
                elif op == 'Ts' and operands:
                    gs.rise = float(operands[-1])
                elif op in ('Td', 'TD') and len(operands) >= 2:
                    tx, ty = float(operands[-2]), float(operands[-1])
                    if op == 'TD':
                        gs.leading = -ty
                    tlm = _mul((1, 0, 0, 1, tx, ty), tlm)
                    tm = tlm
                elif op == 'Tm' and len(operands) >= 6:
                    tm = tlm = tuple(float(v) for v in operands[-6:])
                elif op == 'T*':
                    tlm = _mul((1, 0, 0, 1, 0, -gs.leading), tlm)
                    tm = tlm
                elif op in ('Tj', "'", '"') and operands:
                    if op != 'Tj':
                        if op == '"' and len(operands) >= 3:
                            gs.word_space, gs.char_space = float(operands[-3]), float(operands[-2])
                        tlm = _mul((1, 0, 0, 1, 0, -gs.leading), tlm)
                        tm = tlm
                    if isinstance(operands[-1], bytes):
                        tm = self.show(gs, tm, [operands[-1]])
                elif op == 'TJ' and operands and isinstance(operands[-1], list):
                    tm = self.show(gs, tm, operands[-1])
                elif op == 'Do' and operands:
                    self._xobject(resources, str(operands[-1]), gs, depth)
            except (TypeError, ValueError, IndexError):
                pass
            operands = []

    def _skip_inline_image(self, lex):
        self.images += 1
        m = _INLINE_DATA.search(lex.data, lex.pos)
        end = _INLINE_END.search(lex.data, m.end()) if m else None
        lex.pos = end.end() if end else len(lex.data)

    def _xobject(self, resources, name, gs, depth):
        xobjects = self.doc.resolve(resources.get('XObject')) or {}
        obj = self.doc.resolve(xobjects.get(name))
        if not isinstance(obj, Stream):
            return
        subtype = obj.info.get('Subtype')
        if subtype == 'Image':
            self.images += 1
        elif subtype == 'Form' and depth < 8:
            matrix = self.doc.resolve(obj.info.get('Matrix'))
            ctm = _mul(tuple(float(v) for v in matrix), gs.ctm) if isinstance(matrix, list) and len(matrix) == 6 else gs.ctm
            self.run(self.doc.stream_data(obj), obj.info.get('Resources') or resources, ctm, depth + 1)

    def show(self, gs, tm, parts):
        """Draw a string (or a TJ array), recording runs; returns the moved text matrix."""
        font = gs.font
        if font is None:
            return tm
        text, start = [], None

        def flush(end_tm):
            if not text or start is None:
                return
            m0 = _mul(start, gs.ctm)
            m1 = _mul(end_tm, gs.ctm)
            if abs(m0[1]) > abs(m0[0]) * 0.2:  # rotated text, such as a watermark
                return
            scale_x, scale_y = math.hypot(m0[0], m0[1]), math.hypot(m0[2], m0[3])
            origin = _mul((1, 0, 0, 1, 0, gs.rise), m0)
            em = gs.size * gs.scale * scale_x
            self.runs.append({'x': origin[4], 'y': origin[5], 'end': m1[4], 'size': gs.size * scale_y, 'em': em,
                              'space': max(font.space * em / 1000, 0.5), 'text': ''.join(text)})
        for part in parts:
            if isinstance(part, (int, float)):
                shift = -part / 1000 * gs.size * gs.scale
                if shift > 0.15 * gs.size:
                    flush(tm)
                    text, start = [], None
                tm = _mul((1, 0, 0, 1, shift, 0), tm)
                continue
            if not isinstance(part, bytes):
                continue
            for chunk, code, ch in font.codes(part):
                if start is None:
                    start = tm
                text.append(ch)
                w = font.width_of(code) / 1000 * gs.size
                spacing = gs.char_space + (gs.word_space if len(chunk) == 1 and code == 32 else 0)
                tm = _mul((1, 0, 0, 1, (w + spacing) * gs.scale, 0), tm)
        flush(tm)
        return tm


def _join_line(runs):
    """One line of text from its runs: a gap of a column or more becomes two or more
    spaces, a word gap one space, and touching runs are joined."""
    out, last, reach = [], None, None
    for r in sorted(runs, key=lambda r: r['x']):
        if last is not None:
            if r['text'] == last['text'] and abs(r['x'] - last['x']) < 0.3 * max(r['size'], 1):
                continue  # the same text drawn twice, slightly offset, to look bold
            gap, space = r['x'] - reach, last['space']
            if gap >= 1.6 * space:
                out.append(' ' * max(2, min(60, int(round(gap / max(0.5 * last['em'], space))))))
            elif gap >= 0.3 * space and not out[-1].endswith(' ') and not r['text'].startswith(' '):
                out.append(' ')
        out.append(r['text'])
        last, reach = r, r['end'] if reach is None else max(reach, r['end'])
    return ''.join(out).rstrip()


def runs_to_text(runs):
    """Put runs on the same baseline into lines, top to bottom, left to right."""
    runs = [r for r in runs if r['text'].strip()]
    if not runs:
        return ''
    runs.sort(key=lambda r: (-r['y'], r['x']))
    lines = []
    for r in runs:
        if lines and abs(lines[-1]['y'] - r['y']) <= max(1.0, 0.4 * max(r['size'], lines[-1]['size'])):
            lines[-1]['runs'].append(r)
        else:
            lines.append({'y': r['y'], 'size': r['size'], 'runs': [r]})
    gaps = sorted(a['y'] - b['y'] for a, b in zip(lines, lines[1:]))
    usual = gaps[(len(gaps) - 1) // 2] if gaps else 0
    out = []
    for i, line in enumerate(lines):
        if i and usual and lines[i - 1]['y'] - line['y'] > 1.6 * usual:
            out.append('')
        out.append(_join_line(line['runs']))
    return '\n'.join(out)


def extract_pages(data):
    """The text of each page of a PDF (bytes), as a list of strings."""
    doc = Document(data)
    pages = doc.pages()
    if not pages:
        raise PdfTextError('No pages could be found in this PDF. The file may be damaged.')
    texts, images = [], 0
    for page in pages:
        reader = PageReader(doc)
        contents = doc.resolve(page.get('Contents'))
        parts = contents if isinstance(contents, list) else [contents]
        body = b'\n'.join(doc.stream_data(s) for s in (doc.resolve(p) for p in parts) if isinstance(s, Stream))
        reader.run(body, page.get('Resources'))
        texts.append(runs_to_text(reader.runs))
        images += reader.images
    joined = ''.join(texts)
    if not joined.strip():
        if images:
            raise PdfTextError('This PDF has no text in it, only pictures: it looks like a scanned payslip. Paid right'
                               ' cannot read pictures of text. Ask your employer for the payslip as a text PDF, or type the'
                               ' figures into the payslips template (samples/templates/payslips-template.csv).')
        raise PdfTextError('No text was found in this PDF.')
    readable = sum(1 for ch in joined if (ch.isprintable() or ch in '\n\t') and not 0xE000 <= ord(ch) <= 0xF8FF)
    if readable < 0.8 * len(joined):
        raise PdfTextError('The text in this PDF uses fonts without a character map, so it comes out as nonsense. Open'
                           ' it in a PDF viewer, copy the text into a .txt file and check that instead.')
    return texts


def extract_text(data):
    """All the text of a PDF (bytes), pages separated by a blank line."""
    return '\n\n'.join(extract_pages(data))


def read_pdf(path):
    with open(path, 'rb') as f:
        return extract_pages(f.read())
