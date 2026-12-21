"""Fonts: turning the codes in a page's text into letters, and knowing how wide
each one is so words and columns land in the right place. Handles simple
fonts (standard, TrueType, Type 1, Type 3) with their encodings and
Differences, composite fonts (Identity-H and embedded CMaps) and ToUnicode
maps, which is how most bank statements' subset fonts carry their letters.

Letters are kept as UTF-16 code units, as the browser app keeps them.
"""

import re
import unicodedata

from .jscompat import (code_point_at, from_char_code, from_code_point, is_int, is_num, jsre, num, test, text,
                       to_int32, truthy, units)
from .pdf import Lexer, PName, POp, PStr, PStream, is_obj, prop
from .stdwidths import STD_WIDTHS


def _win_ansi():
    t = list(range(256))
    hi = [0x20ac, 0x2022, 0x201a, 0x192, 0x201e, 0x2026, 0x2020, 0x2021, 0x2c6, 0x2030, 0x160, 0x2039, 0x152,
          0x2022, 0x17d, 0x2022, 0x2022, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x2dc, 0x2122,
          0x161, 0x203a, 0x153, 0x2022, 0x17e, 0x178]
    for i in range(32):
        t[128 + i] = hi[i]
    t[0xad] = 0x2d
    return t


def _mac_roman():
    t = list(range(128))
    hi = [0xc4, 0xc5, 0xc7, 0xc9, 0xd1, 0xd6, 0xdc, 0xe1, 0xe0, 0xe2, 0xe4, 0xe3, 0xe5, 0xe7, 0xe9, 0xe8,
          0xea, 0xeb, 0xed, 0xec, 0xee, 0xef, 0xf1, 0xf3, 0xf2, 0xf4, 0xf6, 0xf5, 0xfa, 0xf9, 0xfb, 0xfc,
          0x2020, 0xb0, 0xa2, 0xa3, 0xa7, 0x2022, 0xb6, 0xdf, 0xae, 0xa9, 0x2122, 0xb4, 0xa8, 0x2260, 0xc6, 0xd8,
          0x221e, 0xb1, 0x2264, 0x2265, 0xa5, 0xb5, 0x2202, 0x2211, 0x220f, 0x3c0, 0x222b, 0xaa, 0xba, 0x3a9, 0xe6,
          0xf8, 0xbf, 0xa1, 0xac, 0x221a, 0x192, 0x2248, 0x2206, 0xab, 0xbb, 0x2026, 0xa0, 0xc0, 0xc3, 0xd5, 0x152,
          0x153, 0x2013, 0x2014, 0x201c, 0x201d, 0x2018, 0x2019, 0xf7, 0x25ca, 0xff, 0x178, 0x2044, 0x20ac, 0x2039,
          0x203a, 0xfb01, 0xfb02, 0x2021, 0xb7, 0x201a, 0x201e, 0x2030, 0xc2, 0xca, 0xc1, 0xcb, 0xc8, 0xcd, 0xce,
          0xcf, 0xcc, 0xd3, 0xd4, 0xf8ff, 0xd2, 0xda, 0xdb, 0xd9, 0x131, 0x2c6, 0x2dc, 0xaf, 0x2d8, 0x2d9, 0x2da,
          0xb8, 0x2dd, 0x2db, 0x2c7]
    return t + hi


def _standard():
    t = list(range(128)) + [0] * 128
    t[0x27] = 0x2019
    t[0x60] = 0x2018
    hi = {0xa1: 0xa1, 0xa2: 0xa2, 0xa3: 0xa3, 0xa4: 0x2044, 0xa5: 0xa5, 0xa6: 0x192, 0xa7: 0xa7, 0xa8: 0xa4,
          0xa9: 0x27, 0xaa: 0x201c, 0xab: 0xab, 0xac: 0x2039, 0xad: 0x203a, 0xae: 0xfb01, 0xaf: 0xfb02,
          0xb1: 0x2013, 0xb2: 0x2020, 0xb3: 0x2021, 0xb4: 0xb7, 0xb6: 0xb6, 0xb7: 0x2022, 0xb8: 0x201a,
          0xb9: 0x201e, 0xba: 0x201d, 0xbb: 0xbb, 0xbc: 0x2026, 0xbd: 0x2030, 0xbf: 0xbf, 0xc1: 0x60, 0xc2: 0xb4,
          0xc3: 0x2c6, 0xc4: 0x2dc, 0xc5: 0xaf, 0xc6: 0x2d8, 0xc7: 0x2d9, 0xc8: 0xa8, 0xca: 0x2da, 0xcb: 0xb8,
          0xcd: 0x2dd, 0xce: 0x2db, 0xcf: 0x2c7, 0xd0: 0x2014, 0xe1: 0xc6, 0xe3: 0xaa, 0xe8: 0x141, 0xe9: 0xd8,
          0xea: 0x152, 0xeb: 0xba, 0xf1: 0xe6, 0xf5: 0x131, 0xf8: 0x142, 0xf9: 0xf8, 0xfa: 0x153, 0xfb: 0xdf}
    for k, v in hi.items():
        t[k] = v
    return t


WIN_ANSI = _win_ansi()
MAC_ROMAN = _mac_roman()
STANDARD = _standard()
ENCODINGS = {'WinAnsiEncoding': WIN_ANSI, 'MacRomanEncoding': MAC_ROMAN, 'StandardEncoding': STANDARD,
             'PDFDocEncoding': WIN_ANSI}

GLYPHS = {
    'space': 32, 'exclam': 33, 'quotedbl': 34, 'numbersign': 35, 'dollar': 36, 'percent': 37, 'ampersand': 38,
    'quotesingle': 39, 'quoteright': 0x2019, 'parenleft': 40, 'parenright': 41, 'asterisk': 42, 'plus': 43,
    'comma': 44, 'hyphen': 45, 'period': 46, 'slash': 47, 'zero': 48, 'one': 49, 'two': 50, 'three': 51,
    'four': 52, 'five': 53, 'six': 54, 'seven': 55, 'eight': 56, 'nine': 57, 'colon': 58, 'semicolon': 59,
    'less': 60, 'equal': 61, 'greater': 62, 'question': 63, 'at': 64, 'bracketleft': 91, 'backslash': 92,
    'bracketright': 93, 'asciicircum': 94, 'underscore': 95, 'grave': 96, 'quoteleft': 0x2018, 'braceleft': 123,
    'bar': 124, 'braceright': 125, 'asciitilde': 126, 'exclamdown': 0xa1, 'cent': 0xa2, 'sterling': 0xa3,
    'currency': 0xa4, 'yen': 0xa5, 'brokenbar': 0xa6, 'section': 0xa7, 'dieresis': 0xa8, 'copyright': 0xa9,
    'ordfeminine': 0xaa, 'guillemotleft': 0xab, 'logicalnot': 0xac, 'registered': 0xae, 'macron': 0xaf,
    'degree': 0xb0, 'plusminus': 0xb1, 'acute': 0xb4, 'mu': 0xb5, 'paragraph': 0xb6, 'periodcentered': 0xb7,
    'cedilla': 0xb8, 'ordmasculine': 0xba, 'guillemotright': 0xbb, 'onequarter': 0xbc, 'onehalf': 0xbd,
    'threequarters': 0xbe, 'questiondown': 0xbf, 'multiply': 0xd7, 'divide': 0xf7, 'germandbls': 0xdf,
    'AE': 0xc6, 'ae': 0xe6, 'Oslash': 0xd8, 'oslash': 0xf8, 'OE': 0x152, 'oe': 0x153, 'Lslash': 0x141,
    'lslash': 0x142, 'Eth': 0xd0, 'eth': 0xf0, 'Thorn': 0xde, 'thorn': 0xfe, 'dotlessi': 0x131, 'Euro': 0x20ac,
    'endash': 0x2013, 'emdash': 0x2014, 'bullet': 0x2022, 'quotedblleft': 0x201c, 'quotedblright': 0x201d,
    'quotesinglbase': 0x201a, 'quotedblbase': 0x201e, 'ellipsis': 0x2026, 'dagger': 0x2020, 'daggerdbl': 0x2021,
    'perthousand': 0x2030, 'guilsinglleft': 0x2039, 'guilsinglright': 0x203a, 'trademark': 0x2122, 'fi': 0xfb01,
    'fl': 0xfb02, 'minus': 0x2212, 'florin': 0x192, 'fraction': 0x2044, 'circumflex': 0x2c6, 'tilde': 0x2dc,
    'nbspace': 0xa0, 'nonbreakingspace': 0xa0, 'uni00A0': 0xa0, 'sfthyphen': 0xad, 'softhyphen': 0xad,
    'twosuperior': 0xb2, 'threesuperior': 0xb3, 'onesuperior': 0xb9, 'ring': 0x2da, 'caron': 0x2c7,
    'breve': 0x2d8, 'dotaccent': 0x2d9, 'hungarumlaut': 0x2dd, 'ogonek': 0x2db, 'numero': 0x2116,
    'rupee': 0x20b9, 'dong': 0x20ab, 'lira': 0x20a4,
}
ACCENTS = [('acute', 0x301), ('grave', 0x300), ('circumflex', 0x302), ('dieresis', 0x308), ('tilde', 0x303),
           ('ring', 0x30a), ('cedilla', 0x327), ('caron', 0x30c), ('macron', 0x304), ('breve', 0x306),
           ('ogonek', 0x328), ('dotaccent', 0x307), ('hungarumlaut', 0x30b), ('commaaccent', 0x326)]

_LETTER = jsre('[A-Za-z]')
_UNI = jsre('^uni([0-9A-Fa-f]{4,})$')
_U = jsre('^u([0-9A-Fa-f]{4,6})$')


def glyph_to_unicode(name):
    """The letters a glyph name stands for, or None."""
    if not name:
        return None
    if name in GLYPHS:
        return from_code_point(GLYPHS[name])
    if len(name) == 1 and test(_LETTER, name):
        return name
    m = _UNI.search(name)
    if m and len(m.group(1)) % 4 == 0:
        h = m.group(1)
        return ''.join(chr(int(h[i:i + 4], 16)) for i in range(0, len(h), 4))
    m = _U.search(name)
    if m:
        cp = int(m.group(1), 16)
        return from_code_point(cp) if cp <= 0x10ffff else None
    dot = name.find('.')
    if dot > 0:
        return glyph_to_unicode(name[:dot])
    if name.find('_') > 0:
        parts = [glyph_to_unicode(p) for p in name.split('_')]
        return ''.join(parts) if all(parts) else None
    for a, mark in ACCENTS:
        if len(name) > len(a) and name.endswith(a):
            base = name[:len(name) - len(a)]
            if len(base) == 1 and test(_LETTER, base):
                return units(unicodedata.normalize('NFC', text(base + chr(mark))))
    return None


# ---- CMaps ----------------------------------------------------------------------

_TWO53 = 9007199254740992


def code_of(b):
    """The bytes as one big-endian number, with JavaScript's precision."""
    v = 0
    for x in b:
        v = v * 256 + x
        if type(v) is int and v > _TWO53:
            v = float(v)
    return v


def _utf16(b):
    out = [chr((b[i] << 8) | b[i + 1]) for i in range(0, len(b) - 1, 2)]
    if len(b) % 2:
        out.append(chr(b[-1]))
    return ''.join(out)


def cmap_key(length, code):
    return length * 4294967296 + code


# ---- letters from inside an embedded TrueType font ---------------------------------

def true_type_maps(data):
    """Some statement systems embed a font but leave out the map saying which
    letter each glyph is. The font itself still has a character map ('cmap'),
    so reading it backwards gives glyph number to letter. Returns {'uni':
    {gid: letter}, 'code': {code: gid}} or None."""
    if not data or len(data) < 12:
        return None
    n_d = len(data)

    def byte(o):
        return data[o] if 0 <= o < n_d else 0

    def u16(o):
        return (byte(o) << 8) | byte(o + 1)

    def u32(o):
        return (byte(o) << 24) + ((byte(o + 1) << 16) | (byte(o + 2) << 8) | byte(o + 3))

    n = u16(4)
    cmap_at = -1
    i = 0
    while i < n and 12 + i * 16 + 16 <= n_d:
        rec = 12 + i * 16
        if data[rec:rec + 4] == b'cmap':
            cmap_at = u32(rec + 8)
        i += 1
    if cmap_at < 0 or cmap_at + 4 > n_d:
        return None
    uni = {}
    code = {}
    count = u16(cmap_at + 2)

    def read(off, sink):
        if off + 4 > n_d:
            return
        fmt = u16(off)
        if fmt == 4:
            seg_x2 = u16(off + 6)
            seg = seg_x2 / 2
            ends = off + 14
            starts = ends + seg_x2 + 2
            deltas = starts + seg_x2
            ranges = deltas + seg_x2
            if ranges + seg_x2 > n_d:
                return
            k = 0
            while k < seg:
                end, start = u16(ends + k * 2), u16(starts + k * 2)
                delta, ro = u16(deltas + k * 2), u16(ranges + k * 2)
                if start <= end and end - start <= 20000:
                    c = start
                    while c <= end and c != 0xffff:
                        if not ro:
                            g = (c + delta) & 0xffff
                        else:
                            spot = ranges + k * 2 + ro + 2 * (c - start)
                            if spot + 2 > n_d:
                                c += 1
                                continue
                            g = u16(spot)
                            if g:
                                g = (g + delta) & 0xffff
                        if g:
                            sink(c, g)
                        c += 1
                k += 1
        elif fmt == 12:
            groups = u32(off + 12)
            k = 0
            while k < groups and off + 16 + k * 12 + 12 <= n_d and k < 5000:
                g0 = off + 16 + k * 12
                a, b, sg = u32(g0), u32(g0 + 4), u32(g0 + 8)
                c = a
                while c <= b and c - a < 20000:
                    sink(c, sg + c - a)
                    c += 1
                k += 1
        elif fmt == 0:
            c = 0
            while c < 256 and off + 6 + c < n_d:
                if data[off + 6 + c]:
                    sink(c, data[off + 6 + c])
                c += 1

    def to_letter(c, g):
        if g not in uni and 32 <= c <= 0x10ffff:
            uni[g] = from_code_point(c)

    def symbol_code(c, g):
        k = c - 0xf000 if c >= 0xf000 else c
        if k < 256 and k not in code:
            code[k] = g

    def mac_code(c, g):
        if c < 256 and c not in code:
            code[c] = g

    for i in range(count):
        rec = cmap_at + 4 + i * 8
        if rec + 8 > n_d:
            break
        pid, eid, off = u16(rec), u16(rec + 2), cmap_at + u32(rec + 4)
        if (pid == 3 and eid in (1, 10)) or pid == 0:
            read(off, to_letter)
        elif pid == 3 and eid == 0:
            read(off, symbol_code)
        elif pid == 1 and eid == 0:
            read(off, mac_code)
    return {'uni': uni, 'code': code} if (uni or code) else None


def embedded_true_type(doc, desc):
    """The letter maps of the TrueType font a font descriptor embeds, or None."""
    if not truthy(desc) or not is_obj(desc):
        return None
    ff = doc.r(prop(desc, 'FontFile2'))
    if not truthy(ff):
        ff = doc.r(prop(desc, 'FontFile3'))
    if not isinstance(ff, PStream):
        return None
    try:
        return true_type_maps(doc.decode_stream(ff).data)
    except Exception:
        return None


class CMap:
    """A parsed CMap: code space ranges, codes to letters, codes to CIDs."""

    __slots__ = ('ranges', 'uni', 'cid')

    def __init__(self):
        self.ranges = []
        self.uni = {}
        self.cid = {}


def parse_cmap(data):
    lx = Lexer(data)
    cm = CMap()
    toks = []
    while True:
        t = lx.next()
        if t is None:
            break
        if t == '[':
            arr = []
            while True:
                u = lx.next()
                if u is None or u == ']':
                    break
                arr.append(u)
            toks.append(arr)
            continue
        if isinstance(t, POp):
            op = t.op
            if op == 'endcodespacerange':
                for i in range(0, len(toks) - 1, 2):
                    if isinstance(toks[i], PStr) and isinstance(toks[i + 1], PStr):
                        cm.ranges.append((len(toks[i].bytes), code_of(toks[i].bytes), code_of(toks[i + 1].bytes)))
            elif op == 'endbfchar':
                for i in range(0, len(toks) - 1, 2):
                    s, d = toks[i], toks[i + 1]
                    if not isinstance(s, PStr):
                        continue
                    k = cmap_key(len(s.bytes), code_of(s.bytes))
                    if isinstance(d, PStr):
                        cm.uni[k] = _utf16(d.bytes)
                    elif isinstance(d, PName):
                        g = glyph_to_unicode(d.name)
                        if g:
                            cm.uni[k] = g
            elif op == 'endbfrange':
                for i in range(0, len(toks) - 2, 3):
                    lo, hi, d = toks[i], toks[i + 1], toks[i + 2]
                    if not isinstance(lo, PStr) or not isinstance(hi, PStr) or len(lo.bytes) > 4:
                        continue
                    ln = len(lo.bytes)
                    a = code_of(lo.bytes)
                    b = min(code_of(hi.bytes), a + 65535)
                    if isinstance(d, PStr):
                        base = d.bytes
                        c = a
                        while c <= b:
                            out = bytearray(base)
                            carry = int(c - a)
                            j = len(out) - 1
                            while j >= 0 and carry:
                                v = out[j] + carry
                                out[j] = v & 255
                                carry = v >> 8
                                j -= 1
                            cm.uni[cmap_key(ln, c)] = _utf16(out)
                            c += 1
                    elif isinstance(d, list):
                        c = a
                        while c <= b and c - a < len(d):
                            item = d[int(c - a)]
                            if isinstance(item, PStr):
                                cm.uni[cmap_key(ln, c)] = _utf16(item.bytes)
                            c += 1
            elif op == 'endcidchar':
                for i in range(0, len(toks) - 1, 2):
                    if isinstance(toks[i], PStr) and is_num(toks[i + 1]):
                        cm.cid[cmap_key(len(toks[i].bytes), code_of(toks[i].bytes))] = toks[i + 1]
            elif op == 'endcidrange':
                for i in range(0, len(toks) - 2, 3):
                    lo, hi, c0 = toks[i], toks[i + 1], toks[i + 2]
                    if not isinstance(lo, PStr) or not isinstance(hi, PStr) or not is_num(c0) or len(lo.bytes) > 4:
                        continue
                    ln = len(lo.bytes)
                    a = code_of(lo.bytes)
                    b = min(code_of(hi.bytes), a + 65535)
                    c = a
                    while c <= b:
                        cm.cid[cmap_key(ln, c)] = c0 + c - a
                        c += 1
            toks = []
            continue
        toks.append(t)
    return cm


# ---- fonts ------------------------------------------------------------------------

_COURIER = jsre('courier|mono', 'i')
_SERIF = jsre('times|georgia|serif|garamond', 'i')
_SANS = jsre('sans', 'i')
_BOLD = jsre('bold|black|heavy|semibold|demi', 'i')
_ITALIC = jsre('italic|oblique', 'i')
_SUBSET = re.compile('^[A-Z]{6}\\+')
_UCS = jsre('UCS2|UTF16', 'i')
_VERTICAL = jsre('-V$')
_SYMBOL = jsre('^(Symbol|ZapfDingbats)')


def std_key(base, bold, italic):
    if test(_COURIER, base):
        return 'Courier'
    if test(_SERIF, base) and not test(_SANS, base):
        if bold and italic:
            return 'Times-BoldItalic'
        return 'Times-' + ('Bold' if bold else 'Italic' if italic else 'Roman')
    return 'Helvetica-Bold' if bold else 'Helvetica'


WIN_ANSI_OF = {}
for _i in range(255, 31, -1):
    WIN_ANSI_OF[WIN_ANSI[_i]] = _i


class Glyph:
    """One decoded code: the letters (or None), the advance in thousandths of
    the font size, and whether it is the single-byte space (word spacing)."""

    __slots__ = ('code', 'uni', 'w', 'space')

    def __init__(self, code, uni, w, space):
        self.code = code
        self.uni = uni
        self.w = w
        self.space = space


class Font:
    """A loaded font: decode(bytes) gives Glyphs. from_font_file is True when
    its letters come from the cmap inside the embedded font file."""

    __slots__ = ('name', 'bold', 'kind', 'vertical', 'unicode_known', 'decode', 'from_font_file')

    def __init__(self, name, bold, kind, unicode_known, decode, vertical=False, from_font_file=False):
        self.name = name
        self.bold = bold
        self.kind = kind
        self.unicode_known = unicode_known
        self.decode = decode
        self.vertical = vertical
        self.from_font_file = from_font_file


def is_bold(base, desc):
    if test(_BOLD, base):
        return True
    if truthy(desc) and is_obj(desc):
        if num(prop(desc, 'FontWeight'), 400) >= 600:
            return True
        if to_int32(num(prop(desc, 'Flags'), 0)) & 262144:
            return True
    return False


def load_font(doc, ref):
    """Loads a font dictionary into a Font whose decode(bytes) gives Glyphs."""
    fd = doc.r(ref)
    if not truthy(fd) or not is_obj(fd):
        return fallback_font()
    st = prop(fd, 'Subtype')
    subtype = st.name if isinstance(st, PName) else 'Type1'
    bf = prop(fd, 'BaseFont')
    base = bf.name if isinstance(bf, PName) else ''
    base = _SUBSET.sub('', base, count=1)
    desc = doc.r(prop(fd, 'FontDescriptor'))
    to_uni = None
    tu = doc.r(prop(fd, 'ToUnicode'))
    if isinstance(tu, PStream):
        try:
            to_uni = parse_cmap(doc.decode_stream(tu).data)
        except Exception:
            to_uni = None
    if subtype == 'Type0':
        return _type0(doc, fd, base, desc, to_uni)
    return _simple(doc, fd, subtype, base, desc, to_uni)


def _type0(doc, fd, base, desc, to_uni):
    kids = doc.r(prop(fd, 'DescendantFonts'))
    cid_font = {}
    if isinstance(kids, list):
        cid_font = doc.r(kids[0]) if kids else None
        if not truthy(cid_font):
            cid_font = {}
    d2 = doc.r(prop(cid_font, 'FontDescriptor'))
    if truthy(d2):
        desc = d2
    enc = doc.r(prop(fd, 'Encoding'))
    cmap = None
    enc_name = enc.name if isinstance(enc, PName) else ''
    if isinstance(enc, PStream):
        try:
            cmap = parse_cmap(doc.decode_stream(enc).data)
        except Exception:
            cmap = None
    widths = {}
    W = doc.r(prop(cid_font, 'W'))
    if isinstance(W, list):
        i = 0
        while i < len(W):
            a = doc.r(W[i])
            b = doc.r(W[i + 1]) if i + 1 < len(W) else None
            if not is_num(a):
                i += 1
                continue
            if isinstance(b, list):
                for k, w in enumerate(b):
                    widths[a + k] = num(doc.r(w), 0)
                i += 2
            else:
                w = doc.r(W[i + 2]) if i + 2 < len(W) else None
                if is_num(b):
                    c = a
                    while c <= b and c - a < 65536:
                        widths[c] = num(w, 0)
                        c += 1
                i += 3
    dw = num(doc.r(prop(cid_font, 'DW')), 1000)
    ucs = bool(_UCS.search(enc_name))
    bold = is_bold(base, desc)
    known = to_uni is not None or ucs
    inside = None
    cid_to_gid = None
    if not known:
        inside = embedded_true_type(doc, desc)
        if inside is not None and inside['uni']:
            known = True
            gid_map = doc.r(prop(cid_font, 'CIDToGIDMap'))
            if isinstance(gid_map, PStream):
                cid_to_gid = doc.decode_stream(gid_map).data
        else:
            inside = None
    inside_uni = inside['uni'] if inside is not None else None
    ranges = cmap.ranges if cmap is not None else []
    cids = cmap.cid if cmap is not None else {}
    uni_map = to_uni.uni if to_uni is not None else None

    def decode(b):
        out = []
        i = 0
        n = len(b)
        while i < n:
            ln = 2
            if ranges:
                ln = 0
                for l in range(1, 5):
                    if ln:
                        break
                    if i + l > n:
                        break
                    c = code_of(b[i:i + l])
                    for r in ranges:
                        if r[0] == l and r[1] <= c <= r[2]:
                            ln = l
                            break
                if not ln:
                    ln = 1
            if i + ln > n:
                ln = n - i
            code = code_of(b[i:i + ln])
            cidv = code
            if cids:
                c = cids.get(cmap_key(ln, code))
                if c is not None:
                    cidv = c
            u = uni_map.get(cmap_key(ln, code)) if uni_map is not None else None
            if u is None and ucs:
                u = from_char_code(code)
            if u is None and inside_uni is not None:
                if cid_to_gid is not None:
                    gid = (_at(cid_to_gid, cidv * 2) << 8) | _at(cid_to_gid, cidv * 2 + 1) \
                        if cidv * 2 + 1 < len(cid_to_gid) else 0
                else:
                    gid = cidv
                v = inside_uni.get(gid)
                if v is not None:
                    u = v
            w = widths[cidv] if cidv in widths else dw
            out.append(Glyph(code, u, w, ln == 1 and code == 32))
            i += ln
        return out

    return Font(base, bold, 'type0', known, decode, vertical=bool(_VERTICAL.search(enc_name)),
                from_font_file=inside is not None)


def _at(arr, i):
    """A typed-array read as the bit operators see it: 0 outside the array."""
    if (type(i) is int or (type(i) is float and i.is_integer())) and 0 <= i < len(arr):
        return arr[int(i)]
    return 0


def _simple(doc, fd, subtype, base, desc, to_uni):
    is_type3 = subtype == 'Type3'
    font_matrix = 0.001
    if is_type3:
        fm = doc.r(prop(fd, 'FontMatrix'))
        if isinstance(fm, list):
            font_matrix = num(doc.r(fm[0]) if fm else None, 0.001)
    bold = is_bold(base, desc)
    italic = test(_ITALIC, base) or (truthy(desc) and bool(to_int32(num(prop(desc, 'Flags'), 0)) & 64))
    flags = num(doc.r(prop(desc, 'Flags')), 0) if truthy(desc) else 0
    flags_i = to_int32(flags)
    symbolic = bool(flags_i & 4) and not (flags_i & 32)
    table = None
    diffs = {}
    enc = doc.r(prop(fd, 'Encoding'))
    if isinstance(enc, PName):
        table = ENCODINGS.get(enc.name)
    elif truthy(enc) and is_obj(enc):
        be = doc.r(prop(enc, 'BaseEncoding'))
        if isinstance(be, PName):
            table = ENCODINGS.get(be.name)
        d = doc.r(prop(enc, 'Differences'))
        if isinstance(d, list):
            code = 0
            for item0 in d:
                item = doc.r(item0)
                if is_num(item):
                    code = item
                elif isinstance(item, PName):
                    diffs[code] = item.name
                    code += 1
    std_font = bool(_SYMBOL.search(base))
    if table is None:
        table = WIN_ANSI if (subtype == 'TrueType' or symbolic) else (None if std_font else STANDARD)
    if table is None:
        table = WIN_ANSI
    widths_arr = doc.r(prop(fd, 'Widths'))
    first = num(doc.r(prop(fd, 'FirstChar')), 0)
    missing = num(doc.r(prop(desc, 'MissingWidth')), 0) if truthy(desc) else 0
    sk = std_key(base, bold, italic)
    std = STD_WIDTHS.get(sk)
    inside = None
    if to_uni is None and symbolic and subtype == 'TrueType' and not diffs:
        inside = embedded_true_type(doc, desc)
        if inside is not None and not (inside['code'] and inside['uni']):
            inside = None
    unicode_known = to_uni is not None or not symbolic or len(diffs) > 0 or inside is not None
    uni_map = to_uni.uni if to_uni is not None else None
    cache = {}

    def glyph(code):
        g = cache.get(code)
        if g is not None:
            return g
        u = None
        if uni_map is not None:
            v = uni_map.get(cmap_key(1, code))
            if v is not None:
                u = v
        if u is None and code in diffs:
            u = glyph_to_unicode(diffs[code])
        if u is None and inside is not None:
            gid = inside['code'].get(code)
            if gid is not None and gid in inside['uni']:
                u = inside['uni'][gid]
        if u is None and table[code]:
            u = from_code_point(table[code])
        w = None
        if isinstance(widths_arr, list) and code >= first and code - first < len(widths_arr):
            k = code - first
            if is_int(k):
                v = doc.r(widths_arr[int(k)])
                if is_num(v):
                    w = v * font_matrix * 1000
        if w is None and truthy(missing):
            w = missing
        if w is None:
            if sk == 'Courier':
                w = 600
            elif std is not None and truthy(u):
                wc = WIN_ANSI_OF.get(code_point_at(u, 0))
                w = std[wc - 32] if wc is not None else 556
            else:
                w = 500
        g = Glyph(code, u, w, code == 32)
        cache[code] = g
        return g

    def decode(b):
        return [glyph(x) for x in b]

    return Font(base, bold, 'type3' if is_type3 else 'simple', unicode_known, decode,
                from_font_file=inside is not None)


def fallback_font():
    def decode(b):
        return [Glyph(x, from_char_code(WIN_ANSI[x]), 556, x == 32) for x in b]

    return Font('unknown', False, 'simple', True, decode)
