"""Bytes, text, checksums, character sets and dates, as the browser model has them.

JavaScript strings count UTF-16 code units and its regular expressions treat
white space and line ends slightly differently from Python's, so the helpers
at the top of this module let the rest of the package say exactly what the
JavaScript says.
"""

import base64
import binascii
import codecs
import hashlib
import math
import re
import struct
import zlib

# ---------------------------------------------------------------------------
# JavaScript string and regular expression behaviour

WS = r'\t\n\x0b\x0c\r \xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff'  # JS \s, inside [...]
WS_CHARS = '\t\n\x0b\x0c\r \xa0\u1680' + ''.join(map(chr, range(0x2000, 0x200B))) + '\u2028\u2029\u202f\u205f\u3000\ufeff'
LT = r'\n\r\u2028\u2029'  # line terminators: what JS '.' will not match and where the m flag's ^ and $ apply
DOT = '[^' + LT + ']'
BOL = '(?:\\A|(?<=[' + LT + ']))'  # ^ with the m flag
EOL = '(?=[' + LT + ']|\\Z)'  # $ with the m flag
_SURR = re.compile('[\ud800-\udfff]')
_WS_RUN = re.compile('[' + WS + ']+')


def rx(pattern, flags=0):
    """Compile with ASCII \\b, \\d and \\w as in JavaScript; \\s is spelt out with WS."""
    return re.compile(pattern, flags | re.ASCII)


def trim(s):
    return s.strip(WS_CHARS)


def squash(s):
    """s.replace(/\\s+/g, ' ').trim()"""
    return trim(_WS_RUN.sub(' ', s))


def fix_surrogates(s):
    """Join surrogate halves that sit next to each other, as a JS string would read them."""
    if _SURR.search(s):
        return s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')
    return s


def units(s):
    b = s.encode('utf-16-le', 'surrogatepass')
    return struct.unpack('<%dH' % (len(b) // 2), b)


def js_len(s):
    return len(s.encode('utf-16-le', 'surrogatepass')) // 2


def js_slice(s, start, end=None):
    """String.prototype.slice, counting UTF-16 code units."""
    b = s.encode('utf-16-le', 'surrogatepass')
    if len(b) == 2 * len(s):
        return s[start:end]
    n = len(b) // 2
    start = max(0, n + start) if start < 0 else min(start, n)
    end = n if end is None else (max(0, n + end) if end < 0 else min(end, n))
    return b[2 * start:2 * max(start, end)].decode('utf-16-le', 'surrogatepass')


def utf8_bytes(s):
    """TextEncoder: lone surrogates become U+FFFD."""
    try:
        return s.encode('utf-8')
    except UnicodeEncodeError:
        return _SURR.sub('\ufffd', s).encode('utf-8')


def js_parse_int(s, radix=10):
    s = s.lstrip(WS_CHARS)
    sign = 1
    if s[:1] in ('+', '-'):
        sign = -1 if s[0] == '-' else 1
        s = s[1:]
    if radix == 16 and s[:2] in ('0x', '0X'):
        s = s[2:]
    m = re.match('[0-9a-fA-F]+' if radix == 16 else '[0-9]+', s)
    if not m:
        return math.nan
    v = int(m.group(), radix)
    if v > 2 ** 53:
        v = int(float(v))
    return sign * v


def to_uint16(x):
    if isinstance(x, float) and not math.isfinite(x):
        return 0
    return int(x) % 65536


def to_int32(x):
    if isinstance(x, float) and not math.isfinite(x):
        return 0
    v = int(x) % 2 ** 32
    return v - 2 ** 32 if v >= 2 ** 31 else v


def js_round(x):
    r = math.floor(x)
    return int(r + 1 if x - r >= 0.5 else r)


def to_fixed(x, digits):
    """Number.prototype.toFixed: ties go to the larger number, on the exact binary value."""
    from decimal import Decimal, ROUND_HALF_UP
    return str(Decimal(x).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def js_sorted(keys):
    """Array.prototype.sort() on strings: by UTF-16 code units."""
    return sorted(keys, key=lambda k: k.encode('utf-16-be', 'surrogatepass'))


def js_keys(d):
    """The order a JS object lists its keys: array indices first, in number order."""
    idx = [k for k in d if k.isdigit() and str(int(k)) == k and int(k) < 2 ** 32 - 1]
    return sorted(idx, key=int) + [k for k in d if k not in set(idx)]


# ---------------------------------------------------------------------------
# Bytes

def latin1(b, start=0, end=None):
    return bytes(b[start:end]).decode('latin-1')


def latin1_bytes(s):
    try:
        return s.encode('latin-1')
    except UnicodeEncodeError:
        return bytes(u & 0xFF for u in units(s))


def starts_with(b, prefix, at=0):
    return len(b) - at >= len(prefix) and b[at:at + len(prefix)] == bytes(prefix)


def _byte(b, o):
    return b[o] if 0 <= o < len(b) else 0


def u16(b, o):
    if 0 <= o and o + 2 <= len(b):
        return b[o] | b[o + 1] << 8
    return _byte(b, o) | _byte(b, o + 1) << 8


def u32(b, o):
    if 0 <= o and o + 4 <= len(b):
        return struct.unpack_from('<I', b, o)[0]
    return _byte(b, o) | _byte(b, o + 1) << 8 | _byte(b, o + 2) << 16 | _byte(b, o + 3) << 24


def i32(b, o):
    v = u32(b, o)
    return v - 2 ** 32 if v >= 2 ** 31 else v


def u64(b, o):
    return u32(b, o) + u32(b, o + 4) * 4294967296


# Base64 that keeps going past damage and says so.
B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
B64_INDEX = [-1] * 256
for _i, _c in enumerate(B64):
    B64_INDEX[ord(_c)] = _i
B64_INDEX[ord('-')] = 62  # URL-safe variants turn up in some exports
B64_INDEX[ord('_')] = 63
_URLSAFE = bytes.maketrans(b'-_', b'+/')
_NOT_B64 = re.compile(rb'[^A-Za-z0-9+/\-_=]')


def base64_decode(data):
    """Returns (bytes, damaged, leftover). Invalid characters are skipped and
    counted; a run of data after '=' padding starts afresh, as when chunks
    encoded separately are joined together."""
    if isinstance(data, str):
        data = latin1_bytes(data)
    data = bytes(data).translate(None, b' \t\r\n')
    clean = _NOT_B64.sub(b'', data)
    out, leftover = [], False
    for seg in clean.split(b'='):
        if not seg:
            continue
        seg = seg.translate(_URLSAFE)
        r = len(seg) % 4
        out.append(binascii.a2b_base64(seg[:len(seg) - r]) if len(seg) >= 4 else b'')
        v = [B64_INDEX[c] for c in seg[len(seg) - r:]]
        if r >= 2:
            out.append(bytes([(v[0] << 2 | v[1] >> 4) & 0xFF]))
        if r == 3:
            out.append(bytes([((v[1] & 15) << 4 | v[2] >> 2) & 0xFF]))
        leftover = r == 1
    return b''.join(out), len(clean) != len(data), leftover


def base64_encode(data, line_length=0):
    s = base64.b64encode(bytes(data)).decode('ascii')
    if not line_length:
        return s
    return '\r\n'.join(s[i:i + line_length] for i in range(0, len(s), line_length))


def hex_val(c):
    if 48 <= c <= 57:
        return c - 48
    if 65 <= c <= 70:
        return c - 55
    if 97 <= c <= 102:
        return c - 87
    return -1


_QP = re.compile(rb'=(?:[ \t]*(?:\r\n|\n|\Z)|([0-9A-Fa-f]{2}))')


def qp_decode(src):
    return _QP.sub(lambda m: bytes([int(m.group(1), 16)]) if m.group(1) else b'', bytes(src))


def uu_decode_lines(lines):
    out = bytearray()
    for line in lines:
        if not line:
            continue
        u = units(line)
        n = (u[0] - 32) & 63
        if n == 0:
            break
        got = []
        for i in range(1, len(u), 4):
            c = [((u[i + k] - 32) & 63) if i + k < len(u) else 0 for k in range(4)]
            got += [(c[0] << 2) | (c[1] >> 4), ((c[1] & 15) << 4) | (c[2] >> 2), ((c[2] & 3) << 6) | c[3]]
        out += bytes(x & 0xFF for x in got[:n])
    return bytes(out)


def crc32(data, seed=0):
    return zlib.crc32(bytes(data), seed) & 0xFFFFFFFF


def sha256(data):
    return hashlib.sha256(bytes(data)).hexdigest()


# ---------------------------------------------------------------------------
# Character sets. Labels follow the WHATWG Encoding Standard, which is what
# browsers' TextDecoder uses.

CHARSET_ALIASES = {
    'utf8': 'utf-8', 'unicode-1-1-utf-8': 'utf-8', 'x-unicode20utf8': 'utf-8',
    'cp1250': 'windows-1250', 'cp1251': 'windows-1251', 'cp1252': 'windows-1252', 'cp1253': 'windows-1253',
    'cp1254': 'windows-1254', 'cp1255': 'windows-1255', 'cp1256': 'windows-1256', 'cp1257': 'windows-1257',
    'cp1258': 'windows-1258', 'win-1250': 'windows-1250', 'win-1252': 'windows-1252', 'x-cp1250': 'windows-1250',
    'cp936': 'gbk', 'cp932': 'shift_jis', 'cp949': 'euc-kr', 'cp950': 'big5', 'x-gbk': 'gbk',
    'iso8859-1': 'windows-1252', 'iso8859-2': 'iso-8859-2', 'iso8859-15': 'iso-8859-15',
    'latin-2': 'iso-8859-2', 'latin2': 'iso-8859-2', 'ascii': 'windows-1252', 'us-ascii': 'windows-1252',
    'iso-8859-1': 'windows-1252', 'latin1': 'windows-1252', 'latin-1': 'windows-1252', 'ansi_x3.4-1968': 'windows-1252',
}

CODEPAGES = {
    65001: 'utf-8', 1200: 'utf-16le', 1201: 'utf-16be', 20127: 'windows-1252', 28591: 'windows-1252',
    28592: 'iso-8859-2', 28593: 'iso-8859-3', 28594: 'iso-8859-4', 28595: 'iso-8859-5', 28596: 'iso-8859-6',
    28597: 'iso-8859-7', 28598: 'iso-8859-8', 28599: 'windows-1254', 28605: 'iso-8859-15',
    874: 'windows-874', 932: 'shift_jis', 936: 'gbk', 949: 'euc-kr', 950: 'big5', 20866: 'koi8-r', 21866: 'koi8-u',
    10000: 'macintosh', 50220: 'iso-2022-jp', 51932: 'euc-jp', 51949: 'euc-kr', 54936: 'gb18030', 866: 'ibm866',
}
for _cp in range(1250, 1259):
    CODEPAGES[_cp] = 'windows-%d' % _cp


def codepage_label(cp):
    return CODEPAGES.get(cp if isinstance(cp, int) and not isinstance(cp, bool) else None, 'windows-1252')


# The WHATWG label table: encoding name, then every label that means it.
_LABELS = """utf-8 unicode-1-1-utf-8 unicode11utf8 unicode20utf8 utf8 x-unicode20utf8
ibm866 866 cp866 csibm866
iso-8859-2 csisolatin2 iso-ir-101 iso8859-2 iso88592 iso_8859-2 iso_8859-2:1987 l2 latin2
iso-8859-3 csisolatin3 iso-ir-109 iso8859-3 iso88593 iso_8859-3 iso_8859-3:1988 l3 latin3
iso-8859-4 csisolatin4 iso-ir-110 iso8859-4 iso88594 iso_8859-4 iso_8859-4:1988 l4 latin4
iso-8859-5 csisolatincyrillic cyrillic iso-ir-144 iso8859-5 iso88595 iso_8859-5 iso_8859-5:1988
iso-8859-6 arabic asmo-708 csiso88596e csiso88596i csisolatinarabic ecma-114 iso-8859-6-e iso-8859-6-i iso-ir-127 iso8859-6 iso88596 iso_8859-6 iso_8859-6:1987
iso-8859-7 csisolatingreek ecma-118 elot_928 greek greek8 iso-ir-126 iso8859-7 iso88597 iso_8859-7 iso_8859-7:1987 sun_eu_greek
iso-8859-8 csiso88598e csisolatinhebrew hebrew iso-8859-8-e iso-ir-138 iso8859-8 iso88598 iso_8859-8 iso_8859-8:1988 visual
iso-8859-8-i csiso88598i logical
iso-8859-10 csisolatin6 iso-ir-157 iso8859-10 iso885910 l6 latin6
iso-8859-13 iso8859-13 iso885913
iso-8859-14 iso8859-14 iso885914
iso-8859-15 csisolatin9 iso8859-15 iso885915 iso_8859-15 l9
iso-8859-16
koi8-r cskoi8r koi koi8 koi8_r
koi8-u koi8-ru
macintosh csmacintosh mac x-mac-roman
windows-874 dos-874 iso-8859-11 iso8859-11 iso885911 tis-620
windows-1250 cp1250 x-cp1250
windows-1251 cp1251 x-cp1251
windows-1252 ansi_x3.4-1968 ascii cp1252 cp819 csisolatin1 ibm819 iso-8859-1 iso-ir-100 iso8859-1 iso88591 iso_8859-1 iso_8859-1:1987 l1 latin1 us-ascii x-cp1252
windows-1253 cp1253 x-cp1253
windows-1254 cp1254 csisolatin5 iso-8859-9 iso-ir-148 iso8859-9 iso88599 iso_8859-9 iso_8859-9:1989 l5 latin5 x-cp1254
windows-1255 cp1255 x-cp1255
windows-1256 cp1256 x-cp1256
windows-1257 cp1257 x-cp1257
windows-1258 cp1258 x-cp1258
x-mac-cyrillic x-mac-ukrainian
gbk chinese csgb2312 csiso58gb231280 gb2312 gb_2312 gb_2312-80 iso-ir-58 x-gbk
gb18030
big5 big5-hkscs cn-big5 csbig5 x-x-big5
euc-jp cseucpkdfmtjapanese x-euc-jp
iso-2022-jp csiso2022jp
shift_jis csshiftjis ms932 ms_kanji shift-jis sjis windows-31j x-sjis
euc-kr cseuckr csksc56011987 iso-ir-149 korean ks_c_5601-1987 ks_c_5601-1989 ksc5601 ksc_5601 windows-949
replacement csiso2022kr hz-gb-2312 iso-2022-cn iso-2022-cn-ext iso-2022-kr
utf-16be unicodefffe
utf-16le csunicode iso-10646-ucs-2 ucs-2 unicode unicodefeff utf-16
x-user-defined"""
LABELS = {}
for _line in _LABELS.split('\n'):
    _names = _line.split()
    for _n in _names:
        LABELS[_n] = _names[0]

_PY_CODEC = {'ibm866': 'cp866', 'koi8-r': 'koi8_r', 'koi8-u': 'koi8_u', 'macintosh': 'mac_roman',
             'windows-874': 'cp874', 'x-mac-cyrillic': 'mac_cyrillic', 'iso-8859-8-i': 'iso8859_8'}
_MULTI = {'gbk': 'gb18030', 'gb18030': 'gb18030', 'big5': 'big5hkscs', 'euc-jp': 'euc_jp',
          'iso-2022-jp': 'iso2022_jp_ext', 'shift_jis': 'cp932', 'euc-kr': 'cp949'}


def _gb_errors(e):
    # The WHATWG gb18030 decoder reads a lone 0x80 as the euro sign.
    if e.end - e.start == 1 and e.object[e.start] == 0x80:
        return '\u20ac', e.end
    return '\ufffd', e.end


codecs.register_error('carboncopy-gb18030', _gb_errors)


def _single_byte_table(enc):
    if enc == 'x-user-defined':
        return ''.join(map(chr, range(128))) + ''.join(chr(0xF780 + i) for i in range(128))
    py = _PY_CODEC.get(enc) or (enc.replace('iso-8859-', 'iso8859_') if enc.startswith('iso') else enc.replace('windows-', 'cp'))
    table = [chr(i) for i in range(128)]
    for b in range(128, 256):
        try:
            table.append(bytes([b]).decode(py))
        except UnicodeDecodeError:
            # Bytes Microsoft left undefined read as the C1 control of the same number.
            table.append(chr(b) if enc.startswith('windows-') and b < 0xA0 else '\ufffd')
    if enc == 'windows-1253':
        table[0xAA] = '\u00aa'
    if enc == 'windows-874':
        for b, c in zip(list(range(0xDB, 0xDF)) + list(range(0xFC, 0x100)), range(0xF8C1, 0xF8C9)):
            table[b] = chr(c)
    return ''.join(table)


def _bom(text):
    return text[1:] if text[:1] == '\ufeff' else text


_decoders = {}


def get_decoder(label):
    """A function that decodes bytes as TextDecoder(label) would, or None."""
    if label in _decoders:
        return _decoders[label]
    enc = LABELS.get(str(label).strip('\t\n\x0c\r ').lower())
    dec = None
    if enc == 'utf-8':
        dec = lambda b: _bom(bytes(b).decode('utf-8', 'replace'))  # noqa: E731
    elif enc in ('utf-16le', 'utf-16be'):
        py = enc.replace('le', '-le').replace('be', '-be')
        dec = lambda b, py=py: _bom(bytes(b).decode(py, 'replace'))  # noqa: E731
    elif enc in _MULTI:
        err = 'carboncopy-gb18030' if _MULTI[enc] == 'gb18030' else 'replace'
        dec = lambda b, c=_MULTI[enc], err=err: bytes(b).decode(c, err)  # noqa: E731
    elif enc and enc != 'replacement':
        table = _single_byte_table(enc)
        dec = lambda b, t=table: codecs.charmap_decode(bytes(b), 'strict', t)[0]  # noqa: E731
    _decoders[label] = dec
    return dec


def normalise_charset(label):
    l = re.sub(r'^["\']|["\']\Z', '', trim(str(label or '')).lower())  # noqa: E741
    l = l.split('*')[0]  # noqa: E741
    return CHARSET_ALIASES.get(l, l)


def utf7_decode(data):
    s = latin1(data)
    out = []
    i = 0
    while i < len(s):
        ch = s[i]
        if ch != '+':
            out.append(ch)
            i += 1
            continue
        j = i + 1
        if s[j:j + 1] == '-':
            out.append('+')
            i = j + 1
            continue
        acc = bits = 0
        got = []
        while j < len(s) and B64_INDEX[ord(s[j])] >= 0 and s[j] not in '-_':
            acc = (acc << 6) | B64_INDEX[ord(s[j])]
            bits += 6
            if bits >= 16:
                bits -= 16
                got.append((acc >> bits) & 0xFFFF)
            j += 1
        out.append(struct.pack('<%dH' % len(got), *got).decode('utf-16-le', 'surrogatepass'))
        i = (j if s[j:j + 1] == '-' else j - 1) + 1
    return fix_surrogates(''.join(out))


def is_valid_utf8(data):
    try:
        bytes(data).decode('utf-8')
        return True
    except UnicodeDecodeError:
        return False


def has_high_bytes(data):
    return not bytes(data).isascii()


def decode_text(data, label):
    """Decode bytes in a named character set, falling back sensibly.
    Returns (text, charset, note) where note is None or a note code."""
    want = normalise_charset(label)
    if want in ('utf-7', 'unicode-1-1-utf-7'):
        return utf7_decode(data), 'utf-7', None
    if want in ('utf-16', 'unicode'):
        # The byte order mark decides; without one, RFC 2781 says big-endian, Microsoft's "unicode" little-endian.
        b = bytes(data[:2])
        label = 'utf-16be' if b == b'\xfe\xff' else 'utf-16le' if b == b'\xff\xfe' else 'utf-16le' if want == 'unicode' else 'utf-16be'
        return get_decoder(label)(data), label, None
    if not want:
        if not has_high_bytes(data):
            return latin1(data), 'us-ascii', None
        if is_valid_utf8(data):
            return get_decoder('utf-8')(data), 'utf-8', None
        return get_decoder('windows-1252')(data), 'windows-1252', 'no-charset'
    if want == 'utf-8' and has_high_bytes(data) and not is_valid_utf8(data):
        return get_decoder('windows-1252')(data), 'windows-1252', 'wrong-charset'
    dec = get_decoder(want)
    if dec:
        return dec(data), want, None
    if not has_high_bytes(data):
        return latin1(data), 'us-ascii', None
    if is_valid_utf8(data):
        return get_decoder('utf-8')(data), 'utf-8', 'unknown-charset'
    return get_decoder('windows-1252')(data), 'windows-1252', 'unknown-charset'


def decode_codepage(data, cp):
    return decode_text(bytes(data).rstrip(b'\0'), codepage_label(cp))[0]


def utf16le(data):
    data = bytes(data)
    end = len(data) - len(data) % 2
    while end >= 2 and data[end - 1] == 0 and data[end - 2] == 0:
        end -= 2
    return get_decoder('utf-16le')(data[:end])


# ---------------------------------------------------------------------------
# Notes are short codes with plain-English text, so both versions can be compared.

NOTE_TEXT = {
    'no-charset': 'No character set was given, so the text was read as Western European (Windows-1252).',
    'wrong-charset': 'The text said it was UTF-8 but was not, so it was read as Western European (Windows-1252).',
    'unknown-charset': 'The text uses a character set this tool does not know, so a close match was used.',
    'damaged-base64': 'Part of an attachment was damaged in transit; what could be read was kept, but the file may not open.',
    'no-end-boundary': 'The message has no closing marker after its last part, so it may have been cut short.',
    'cut-short': 'This message stops part-way through, so the last part is incomplete.',
    'no-date': 'The message has no date, so it sorts to the end.',
    'date-guessed': 'The date was written in an unusual way and was read as closely as possible.',
    'signed': 'The sender signed this message digitally. The text is shown; the signature itself is not checked here.',
    'encrypted': 'This message is encrypted (S/MIME or PGP). Only the recipient\u2019s mail app, with their private key, can open it.',
    'rights-protected': 'This message is protected by Microsoft rights management and can only be opened in Outlook by the people it was sent to.',
    'tnef-opened': 'Outlook wrapped this message\u2019s attachments in winmail.dat. It has been opened and the files inside are listed.',
    'rtf-body': 'The text was stored as Outlook rich text (RTF) and has been converted.',
    'html-from-rtf': 'The formatted text was stored inside Outlook rich text and has been unwrapped.',
    'by-reference': 'An attachment was a link to a file on the sender\u2019s computer, so the file itself was never sent.',
    'ole-object': 'An embedded Office object could not be extracted on its own.',
    'deleted': 'Your mail program had deleted this message but not yet cleared it from the file.',
    'uuencoded': 'An old-style (uuencoded) attachment was found in the text and taken out as a file.',
    'nested-limit': 'Messages were attached inside messages too many levels deep; the innermost ones were not opened.',
    'meeting': 'This is a meeting or calendar item rather than an ordinary email.',
    'emlx-partial': 'Apple Mail kept this message\u2019s attachments in separate files next to it, so they are not inside this one.',
    'locked-zip': 'This zip is locked with a password, so the files inside could not be read.',
    'not-a-message': 'Outlook item of a kind other than an email (for example a contact or task); what could be read is shown.',
}


class Note:
    __slots__ = ('code', 'text', 'extra')

    def __init__(self, code, extra=''):
        self.code, self.text, self.extra = code, NOTE_TEXT.get(code, code), extra or ''

    def __repr__(self):
        return 'Note(%r)' % self.code


# ---------------------------------------------------------------------------
# Dates as JavaScript's Date.UTC counts them: proleptic Gregorian, milliseconds
# since 1970, with days, hours and months that overflow into the next unit.

MAX_TIME = 8.64e15


def _days_from_civil(y, m, d):
    y -= m <= 2
    era = y // 400
    yoe = y - era * 400
    doy = (153 * (m + (-3 if m > 2 else 9)) + 2) // 5 + d - 1
    return era * 146097 + yoe * 365 + yoe // 4 - yoe // 100 + doy - 719468


def _civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return yoe + era * 400 + (m <= 2), m, d


def date_utc(year, month, day=1, hour=0, minute=0, second=0):
    """Date.UTC: month counts from 0; years 0 to 99 mean 1900 to 1999. None stands for NaN."""
    if 0 <= year <= 99:
        year += 1900
    days = _days_from_civil(year + month // 12, month % 12 + 1, 1) + day - 1
    ms = days * 86400000 + hour * 3600000 + minute * 60000 + second * 1000
    return None if abs(ms) > MAX_TIME else ms


def time_parts(ms):
    """(year, month 1-12, day, hour, minute, second, millisecond, weekday 0=Sunday)"""
    days, rem = divmod(int(ms), 86400000)
    y, mo, d = _civil_from_days(days)
    h, rem = divmod(rem, 3600000)
    mi, rem = divmod(rem, 60000)
    s, milli = divmod(rem, 1000)
    return y, mo, d, h, mi, s, milli, (days + 4) % 7


def iso_utc(ms):
    y, mo, d, h, mi, s, milli, _ = time_parts(ms)
    year = '%04d' % y if 0 <= y <= 9999 else ('+' if y > 0 else '-') + '%06d' % abs(y)
    out = '%s-%02d-%02dT%02d:%02d:%02d.%03dZ' % (year, mo, d, h, mi, s, milli)
    return out.replace('.000Z', 'Z', 1)
