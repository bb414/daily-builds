"""Bytes and text: encodings, inflating, zip files (damaged ones too) and pictures (00-core.js)."""

import base64
import codecs
import datetime as _dt
import struct
import zlib

from .compat import js_number, rx, test, utf16_units

# ---------------------------------------------------------------- bytes and text


def utf8_encode(s):
    return s.encode('utf-8', 'surrogatepass')


# WHATWG encoding labels (what the browser's TextDecoder accepts) and the Python codec for each
_LABELS = {
    'utf-8': ('utf-8', 'utf8', 'unicode-1-1-utf-8', 'unicode11utf8', 'unicode20utf8', 'x-unicode20utf8'),
    'cp866': ('866', 'cp866', 'csibm866', 'ibm866'),
    'iso8859_2': ('csisolatin2', 'iso-8859-2', 'iso-ir-101', 'iso8859-2', 'iso88592', 'iso_8859-2', 'iso_8859-2:1987', 'l2', 'latin2'),
    'iso8859_3': ('csisolatin3', 'iso-8859-3', 'iso-ir-109', 'iso8859-3', 'iso88593', 'iso_8859-3', 'iso_8859-3:1988', 'l3', 'latin3'),
    'iso8859_4': ('csisolatin4', 'iso-8859-4', 'iso-ir-110', 'iso8859-4', 'iso88594', 'iso_8859-4', 'iso_8859-4:1988', 'l4', 'latin4'),
    'iso8859_5': ('csisolatincyrillic', 'cyrillic', 'iso-8859-5', 'iso-ir-144', 'iso8859-5', 'iso88595', 'iso_8859-5', 'iso_8859-5:1988'),
    'iso8859_6': ('arabic', 'asmo-708', 'csiso88596e', 'csiso88596i', 'csisolatinarabic', 'ecma-114', 'iso-8859-6', 'iso-8859-6-e', 'iso-8859-6-i', 'iso-ir-127', 'iso8859-6', 'iso88596', 'iso_8859-6', 'iso_8859-6:1987'),
    'iso8859_7': ('csisolatingreek', 'ecma-118', 'elot_928', 'greek', 'greek8', 'iso-8859-7', 'iso-ir-126', 'iso8859-7', 'iso88597', 'iso_8859-7', 'iso_8859-7:1987', 'sun_eu_greek'),
    'iso8859_8': ('csiso88598e', 'csisolatinhebrew', 'hebrew', 'iso-8859-8', 'iso-8859-8-e', 'iso-ir-138', 'iso8859-8', 'iso88598', 'iso_8859-8', 'iso_8859-8:1988', 'visual', 'csiso88598i', 'iso-8859-8-i', 'logical'),
    'iso8859_10': ('csisolatin6', 'iso-8859-10', 'iso-ir-157', 'iso8859-10', 'iso885910', 'l6', 'latin6'),
    'iso8859_13': ('iso-8859-13', 'iso8859-13', 'iso885913'),
    'iso8859_14': ('iso-8859-14', 'iso8859-14', 'iso885914'),
    'iso8859_15': ('csisolatin9', 'iso-8859-15', 'iso8859-15', 'iso885915', 'iso_8859-15', 'l9'),
    'iso8859_16': ('iso-8859-16',),
    'koi8_r': ('cskoi8r', 'koi', 'koi8', 'koi8-r', 'koi8_r'),
    'koi8_u': ('koi8-ru', 'koi8-u'),
    'mac_roman': ('csmacintosh', 'mac', 'macintosh', 'x-mac-roman'),
    'cp874': ('dos-874', 'iso-8859-11', 'iso8859-11', 'iso885911', 'tis-620', 'windows-874'),
    'cp1250': ('cp1250', 'windows-1250', 'x-cp1250'),
    'cp1251': ('cp1251', 'windows-1251', 'x-cp1251'),
    'cp1252': ('ansi_x3.4-1968', 'ascii', 'cp1252', 'cp819', 'csisolatin1', 'ibm819', 'iso-8859-1', 'iso-ir-100', 'iso8859-1', 'iso88591', 'iso_8859-1', 'iso_8859-1:1987', 'l1', 'latin1', 'us-ascii', 'windows-1252', 'x-cp1252'),
    'cp1253': ('cp1253', 'windows-1253', 'x-cp1253'),
    'cp1254': ('cp1254', 'csisolatin5', 'iso-8859-9', 'iso-ir-148', 'iso8859-9', 'iso88599', 'iso_8859-9', 'iso_8859-9:1989', 'l5', 'latin5', 'windows-1254', 'x-cp1254'),
    'cp1255': ('cp1255', 'windows-1255', 'x-cp1255'),
    'cp1256': ('cp1256', 'windows-1256', 'x-cp1256'),
    'cp1257': ('cp1257', 'windows-1257', 'x-cp1257'),
    'cp1258': ('cp1258', 'windows-1258', 'x-cp1258'),
    'mac_cyrillic': ('x-mac-cyrillic', 'x-mac-ukrainian'),
    'gbk': ('chinese', 'csgb2312', 'csiso58gb231280', 'gb2312', 'gb_2312', 'gb_2312-80', 'gbk', 'iso-ir-58', 'x-gbk'),
    'gb18030': ('gb18030',),
    'big5hkscs': ('big5', 'big5-hkscs', 'cn-big5', 'csbig5', 'x-x-big5'),
    'euc_jp': ('cseucpkdfmtjapanese', 'euc-jp', 'x-euc-jp'),
    'iso2022_jp': ('csiso2022jp', 'iso-2022-jp'),
    'cp932': ('csshiftjis', 'ms932', 'ms_kanji', 'shift-jis', 'shift_jis', 'sjis', 'windows-31j', 'x-sjis'),
    'cp949': ('cseuckr', 'csksc56011987', 'euc-kr', 'iso-ir-149', 'korean', 'ks_c_5601-1987', 'ks_c_5601-1989', 'ksc5601', 'ksc_5601', 'windows-949'),
    'utf-16-be': ('unicodefffe', 'utf-16be'),
    'utf-16-le': ('csunicode', 'iso-10646-ucs-2', 'ucs-2', 'unicode', 'unicodefeff', 'utf-16', 'utf-16le'),
}
LABEL_CODEC = {label: codec for codec, labels in _LABELS.items() for label in labels}
_BOM_STRIPPED = {'utf-8', 'utf-16-le', 'utf-16-be'}


def _c1_errors(exc):
    """The browser's single-byte tables give bytes 0x80-0x9F that have no letter their own code point."""
    if isinstance(exc, UnicodeDecodeError):
        bad = exc.object[exc.start:exc.end]
        return ''.join(chr(b) if 0x80 <= b <= 0x9f else '\ufffd' for b in bad), exc.end
    raise exc


codecs.register_error('pocket-c1', _c1_errors)


def decode_as(data, encoding):
    """TextDecoder(encoding).decode(data): never fails, Windows-1252 when the name is unknown."""
    codec = LABEL_CODEC.get(str(encoding).strip().lower(), 'cp1252')
    data = bytes(data)
    if codec in _BOM_STRIPPED:
        text = data.decode(codec, 'replace')
        return text[1:] if text.startswith('\ufeff') else text
    return data.decode(codec, 'pocket-c1' if codec.startswith(('cp125', 'cp874')) else 'replace')


def is_valid_utf8(b, start=0, end=None):
    """True when the bytes read as UTF-8; a character cut short at the very end is fine."""
    n = len(b) if end is None else end
    if start == 0 and n == len(b):
        try:
            bytes(b).decode('utf-8')
            return True
        except UnicodeDecodeError:
            pass
    i = start
    while i < n:
        c = b[i]
        if c < 0x80:
            i += 1
            continue
        if 0xC2 <= c <= 0xDF:
            need = 1
        elif 0xE0 <= c <= 0xEF:
            need = 2
        elif 0xF0 <= c <= 0xF4:
            need = 3
        else:
            return False
        if i + need >= n:
            return True
        for k in range(1, need + 1):
            if (b[i + k] & 0xC0) != 0x80:
                return False
        i += need + 1
    return True


def _at(b, o):
    return b[o] if 0 <= o < len(b) else 0


def u16be(b, o):
    return (_at(b, o) << 8) | _at(b, o + 1)


def u32be(b, o):
    return (_at(b, o) << 24) + (_at(b, o + 1) << 16) + (_at(b, o + 2) << 8) + _at(b, o + 3)


def u16le(b, o):
    return _at(b, o) | (_at(b, o + 1) << 8)


def u32le(b, o):
    return _at(b, o) | (_at(b, o + 1) << 8) | (_at(b, o + 2) << 16) | (_at(b, o + 3) << 24)


def bytes_start_with(b, sig, at=0):
    if isinstance(sig, str):
        sig = sig.encode('latin-1')
    return bytes(b[at:at + len(sig)]) == bytes(sig)


def latin1(b, start, end):
    """Bytes as one character each; positions past the end read as NUL, as they do in the browser."""
    part = bytes(b[max(0, start):max(0, end)])
    return part.decode('latin-1') + '\x00' * max(0, end - max(start, len(b)))


def b64encode(data):
    return base64.b64encode(bytes(data)).decode('ascii')


def b64decode(s):
    """Forgiving base64: anything that is not a base64 letter is skipped, URL-safe letters too."""
    clean = rx(r'[^A-Za-z0-9+/_-]').sub('', str(s)).replace('-', '+').replace('_', '/')
    r = len(clean) % 4
    if r == 1:
        clean = clean[:-1]
    elif r:
        clean += '=' * (4 - r)
    return base64.b64decode(clean)


def fnv(s, seed=0x811c9dc5):
    """A short, stable fingerprint (FNV-1a, 32 bits) of a string's UTF-16 code units."""
    h = seed
    for c in utf16_units(s):
        h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
    return h


def fnv_bytes(b):
    h = 0x811c9dc5
    for c in bytes(b):
        h = ((h ^ c) * 0x01000193) & 0xFFFFFFFF
    return h


def hex8(n):
    return '%08x' % (n & 0xFFFFFFFF)


def stable_uuid(text):
    """An ID that stays the same when a book is made again."""
    a, b = hex8(fnv(text)), hex8(fnv(text, 0x12345678))
    c, d = hex8(fnv(text, 0x9e3779b9)), hex8(fnv(text, 0x7f4a7c15))
    return '%s-%s-4%s-a%s-%s%s' % (a, b[0:4], b[5:8], c[1:4], c[4:], d)


# ---------------------------------------------------------------- guessing a text encoding

LANG_LETTERS = {
    'cs': 'áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ', 'sk': 'áäčďéíĺľňóôŕšťúýžÁÄČĎÉÍĹĽŇÓÔŔŠŤÚÝŽ', 'pl': 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻ',
    'hu': 'áéíóöőúüűÁÉÍÓÖŐÚÜŰ', 'hr': 'čćđšžČĆĐŠŽ', 'ro': 'ăâîșțşţĂÂÎȘȚŞŢ', 'de': 'äöüßÄÖÜ', 'fr': 'àâæçèéêëîïôœùûüÿÀÂÆÇÈÉÊËÎÏÔŒÙÛÜŸ',
    'es': 'áéíñóúüÁÉÍÑÓÚÜ¿¡', 'it': 'àèéìíòóùÀÈÉÌÒÙ', 'pt': 'àáâãçéêíóôõúÀÁÂÃÇÉÊÍÓÔÕÚ', 'nl': 'éëïöüÉËÏÖÜ', 'da': 'æøåÆØÅéÉ', 'sv': 'åäöÅÄÖéÉ',
    'ru': 'абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ', 'uk': 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюяАБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ',
}
ENCODING_LANGS = {
    'windows-1250': ['cs', 'sk', 'pl', 'hu', 'hr', 'ro'], 'iso-8859-2': ['cs', 'sk', 'pl', 'hu', 'hr', 'ro'],
    'windows-1252': ['de', 'fr', 'es', 'it', 'pt', 'nl', 'da', 'sv'], 'windows-1251': ['ru', 'uk'], 'koi8-r': ['ru'],
}
NEUTRAL = set('“”„‘’‚«»–…•€£§°©®™ \u00a0·×÷±¹²³½¼¾')
ENCODING_NAMES = {
    'windows-1250': 'Windows-1250 (Central European)', 'iso-8859-2': 'ISO-8859-2 (Central European)',
    'windows-1252': 'Windows-1252 (Western European)', 'windows-1251': 'Windows-1251 (Cyrillic)', 'koi8-r': 'KOI8-R (Russian)',
}


def encoding_score(text):
    """How well a reading fits the best-fitting language: (score, language)."""
    counts = {}
    for ch in text:
        if ord(ch) > 127:
            counts[ch] = counts.get(ch, 0) + 1
    best, best_lang = -float('inf'), None
    for lang, letters in LANG_LETTERS.items():
        s = 0
        for ch, n in counts.items():
            if ch in letters:
                s += n * 2
            elif ch in NEUTRAL:
                pass
            elif '\u0080' <= ch <= '\u009f' or ch == '\ufffd':
                s -= n * 8
            else:
                s -= n * 4
        if s > best:
            best, best_lang = s, lang
    return best, best_lang


def decode_unknown(data, hint=None):
    """Read bytes of unknown encoding: returns a dict with encoding, text, why and perhaps lang."""
    b = bytes(data)
    if b[:3] == b'\xef\xbb\xbf':
        return {'encoding': 'utf-8', 'text': decode_as(b[3:], 'utf-8'), 'why': 'marked as UTF-8 at the start of the file'}
    if b[:2] == b'\xff\xfe':
        return {'encoding': 'utf-16le', 'text': decode_as(b[2:], 'utf-16le'), 'why': 'marked as UTF-16 at the start of the file'}
    if b[:2] == b'\xfe\xff':
        return {'encoding': 'utf-16be', 'text': decode_as(b[2:], 'utf-16be'), 'why': 'marked as UTF-16 at the start of the file'}
    if len(b) > 8:
        # UTF-16 without a mark: every other byte zero
        n = min(len(b), 2000)
        z_even = sum(1 for i in range(0, n, 2) if b[i] == 0)
        z_odd = sum(1 for i in range(1, n, 2) if b[i] == 0)
        if z_odd > n * 0.3 and z_even < n * 0.02:
            return {'encoding': 'utf-16le', 'text': decode_as(b, 'utf-16le'), 'why': 'looks like UTF-16 without a marker'}
        if z_even > n * 0.3 and z_odd < n * 0.02:
            return {'encoding': 'utf-16be', 'text': decode_as(b, 'utf-16be'), 'why': 'looks like UTF-16 without a marker'}
    if hint:
        h = normalise_encoding_name(hint)
        if h and h != 'utf-8':
            return {'encoding': h, 'text': decode_as(b, h), 'why': 'the file says it is %s' % h}
    if is_valid_utf8(b):
        return {'encoding': 'utf-8', 'text': decode_as(b, 'utf-8'), 'why': 'reads cleanly as UTF-8'}
    best = None
    for enc, langs in ENCODING_LANGS.items():
        text = decode_as(b, enc)
        score, lang = encoding_score(text)
        if lang not in langs:
            score -= 5
        if best is None or score > best['score']:
            best = {'encoding': enc, 'text': text, 'score': score, 'lang': lang}
    return {'encoding': best['encoding'], 'text': best['text'], 'lang': best['lang'],
            'why': 'not UTF-8; the letters only make sense as %s' % ENCODING_NAMES[best['encoding']]}


def normalise_encoding_name(name):
    """The encoding a file names, in the form the browser uses, or None."""
    n = rx(r'^x-').sub('', str(name or '').strip().lower(), count=1)
    if not n:
        return None
    if test(r'^utf-?8$', n):
        return 'utf-8'
    if test(r'^(cp|windows-?)125([0-8])$', n):
        return 'windows-125' + n[-1]
    if test(r'^(iso-?8859-?|latin)(\d+)$', n):
        m = rx(r'(\d+)$').search(n).group(1)
        return 'windows-1252' if m == '1' else 'iso-8859-' + m
    if n in ('ascii', 'us-ascii'):
        return 'windows-1252'
    if test(r'^utf-?16', n):
        return 'utf-16be' if 'be' in n else 'utf-16le'
    if n in ('koi8-r', 'koi8r'):
        return 'koi8-r'
    return n if n in LABEL_CODEC else None


# ---------------------------------------------------------------- inflate, using zlib; a cut-short stream gives what was there


def inflate_raw(src, start=0, size_hint=0, first=0):
    """Inflate raw deflate data from `start`: returns (out, end, complete).

    Like the browser's own inflater it reads on past `first` bytes when the stream has not
    ended, keeps whatever came out of a damaged or cut-short stream, and `end` is where the
    stream stopped.
    """
    mv = memoryview(src)
    n = len(src)
    d = zlib.decompressobj(-15)
    out = []
    pos = start
    step = first if first > 0 else 65536
    while pos < n:
        chunk = mv[pos:pos + step]
        step = 65536
        saved = d.copy()
        try:
            out.append(d.decompress(chunk))
        except zlib.error:
            # go again a byte at a time, to keep everything before the fault
            d = saved
            for k in range(len(chunk)):
                try:
                    out.append(d.decompress(chunk[k:k + 1]))
                except zlib.error:
                    return b''.join(out), pos + k, False
                if d.eof:
                    return b''.join(out), pos + k + 1, True
            pos += len(chunk)
            continue
        if d.eof:
            return b''.join(out), pos + len(chunk) - len(d.unused_data), True
        pos += len(chunk)
    try:
        out.append(d.flush())
    except zlib.error:
        pass
    return b''.join(out), pos, False


def gunzip(data):
    b = bytes(data)
    if b[:2] != b'\x1f\x8b':
        raise ValueError('not gzip')
    flg = b[3]
    p = 10
    if flg & 4:
        p += 2 + u16le(b, p)
    if flg & 8:
        while p < len(b) and b[p]:
            p += 1
        p += 1
    if flg & 16:
        while p < len(b) and b[p]:
            p += 1
        p += 1
    if flg & 2:
        p += 2
    return inflate_raw(b, p)[0]


def deflate_raw(data):
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    return c.compress(bytes(data)) + c.flush()


def crc32(data):
    return zlib.crc32(bytes(data)) & 0xFFFFFFFF


# ---------------------------------------------------------------- zip files: reading (damaged ones too) and writing

CP437 = ('ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀'
         'αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■\u00a0')
SIG_LOCAL, SIG_CENTRAL, SIG_END = 0x04034b50, 0x02014b50, 0x06054b50


def zip_name(raw, utf8flag):
    if utf8flag or is_valid_utf8(raw):
        return decode_as(raw, 'utf-8')
    return ''.join(chr(c) if c < 128 else CP437[c - 128] for c in bytes(raw))


class ZipEntry:
    """One file listed in a zip."""

    def __init__(self, data, name, method, size, csize, flags, local, crc, rescued=False):
        self._data = data
        self.name, self.method, self.size, self.csize, self.flags = name, method, size, csize, flags
        self.encrypted = bool(flags & 1)
        self.local, self.crc, self.rescued = local, crc, rescued

    def read(self):
        return read_zip_entry(self._data, self)


class Zip:
    def __init__(self, entries, notes, damaged):
        self.entries, self.notes, self.damaged = entries, notes, damaged


def find_sig(data, start, sig):
    return data.find(struct.pack('<I', sig), max(0, start))


def read_zip(data):
    """Read a zip's list of files, walking the local headers as a rescue when its directory is gone."""
    b = bytes(data)
    n = len(b)
    notes = []
    eocd = b.rfind(b'PK\x05\x06', max(0, n - 65557), max(0, n - 18)) if n >= 22 else -1
    entries = []
    damaged = False
    if eocd >= 0:
        count, cd_off = u16le(b, eocd + 10), u32le(b, eocd + 16)
        # zip64
        if (count == 0xFFFF or cd_off == 0xFFFFFFFF) and eocd >= 20 and u32le(b, eocd - 20) == 0x07064b50:
            z64 = u32le(b, eocd - 12) + u32le(b, eocd - 8) * 4294967296
            if u32le(b, z64) == 0x06064b50:
                count = u32le(b, z64 + 32)
                cd_off = u32le(b, z64 + 48) + u32le(b, z64 + 52) * 4294967296
        p = cd_off
        shift = 0
        # a zip glued onto something else: shift by the difference
        if u32le(b, p) != SIG_CENTRAL:
            guess = eocd - u32le(b, eocd + 12)
            if guess >= 0 and u32le(b, guess) == SIG_CENTRAL:
                shift = guess - cd_off
                p = guess
                notes.append({'code': 'zip-shifted', 'shift': shift})
        ok = True
        for _ in range(count):
            if p + 46 > n or u32le(b, p) != SIG_CENTRAL:
                ok = False
                break
            flags, method = u16le(b, p + 8), u16le(b, p + 10)
            csize, size = u32le(b, p + 20), u32le(b, p + 24)
            nlen, elen, clen = u16le(b, p + 28), u16le(b, p + 30), u16le(b, p + 32)
            off = u32le(b, p + 42)
            raw_name = b[p + 46:p + 46 + nlen]
            # zip64 extra field
            e = p + 46 + nlen
            e_end = e + elen
            while e + 4 <= e_end:
                xid, sz = u16le(b, e), u16le(b, e + 2)
                if xid == 1:
                    q = e + 4
                    if size == 0xFFFFFFFF:
                        size = u32le(b, q) + u32le(b, q + 4) * 4294967296
                        q += 8
                    if csize == 0xFFFFFFFF:
                        csize = u32le(b, q) + u32le(b, q + 4) * 4294967296
                        q += 8
                    if off == 0xFFFFFFFF:
                        off = u32le(b, q) + u32le(b, q + 4) * 4294967296
                e += 4 + sz
            entries.append(ZipEntry(b, zip_name(raw_name, flags & 0x800), method, size, csize, flags, off, u32le(b, p + 16)))
            p += 46 + nlen + elen + clen
        if not ok:
            damaged = True
            entries = []
        if shift:
            for en in entries:
                en.local += shift
    else:
        damaged = True
    if damaged:
        # no usable directory: walk the local headers from the front, as a rescue
        entries = []
        p = 0
        while p + 30 <= n:
            if u32le(b, p) != SIG_LOCAL:
                nxt = find_sig(b, p + 1, SIG_LOCAL)
                if nxt < 0:
                    break
                p = nxt
                continue
            flags, method = u16le(b, p + 6), u16le(b, p + 8)
            csize, size = u32le(b, p + 18), u32le(b, p + 22)
            nlen, elen = u16le(b, p + 26), u16le(b, p + 28)
            name = zip_name(b[p + 30:p + 30 + nlen], flags & 0x800)
            data_start = p + 30 + nlen + elen
            if flags & 8 or (csize == 0 and method == 8):
                # sizes come after the data: find where the data stops
                if method == 8:
                    out, end, _ = inflate_raw(b, data_start)
                    csize, size = end - data_start, len(out)
                else:
                    nx = find_sig(b, data_start, SIG_LOCAL)
                    csize = (n if nx < 0 else nx) - data_start
                    size = csize
            entries.append(ZipEntry(b, name, method, size, csize, flags, p, u32le(b, p + 14), rescued=True))
            p = data_start + csize
    return Zip(entries, notes, damaged)


def read_zip_entry(b, en):
    """The bytes of one entry: a dict with data and complete (and encrypted or unsupported)."""
    p = en.local
    if u32le(b, p) != SIG_LOCAL:
        return {'data': b'', 'complete': False}
    start = p + 30 + u16le(b, p + 26) + u16le(b, p + 28)
    end = min(len(b), start + en.csize)
    if en.encrypted:
        return {'data': b[start:end], 'complete': False, 'encrypted': True}
    if en.method == 0:
        return {'data': b[start:end], 'complete': end - start == en.csize}
    if en.method == 8:
        out, _, complete = inflate_raw(b, start, en.size, first=en.csize)
        return {'data': out, 'complete': complete and start + en.csize <= len(b)}
    return {'data': b'', 'complete': False, 'unsupported': en.method}


def dos_time(when):
    d = when.astimezone() if when.tzinfo else when
    t = (d.hour << 11) | (d.minute << 5) | (d.second >> 1)
    dd = ((d.year - 1980) << 9) | (d.month << 5) | d.day
    return t, dd


def write_zip(files, when=None):
    """A zip of files ({'name', 'data' (bytes or str), 'store'}), in order, as the browser writes it."""
    t, d = dos_time(when or _dt.datetime(2026, 1, 1, 12, 0, 0))
    parts, central = [], []
    offset = 0
    for f in files:
        raw = f['data'].encode('utf-8') if isinstance(f['data'], str) else bytes(f['data'])
        name = f['name'].encode('utf-8')
        utf = 0x800 if any(not (0x20 <= ord(ch) <= 0x7e) for ch in f['name']) else 0
        method, body = 0, raw
        if not f.get('store') and len(raw) > 64:
            z = deflate_raw(raw)
            if len(z) < len(raw):
                method, body = 8, z
        crc = crc32(raw)
        lh = struct.pack('<IHHHHHIIIHH', SIG_LOCAL, 20, utf, method, t, d, crc, len(body), len(raw), len(name), 0) + name
        attrs = 0x10 if f['name'].endswith('/') else 0x81A40000
        ch = struct.pack('<IHHHHHHIIIHHHHHII', SIG_CENTRAL, 20, 20, utf, method, t, d, crc, len(body), len(raw),
                         len(name), 0, 0, 0, 0, attrs, offset) + name
        parts += [lh, body]
        central.append(ch)
        offset += len(lh) + len(body)
    cd = b''.join(central)
    end = struct.pack('<IHHHHIIH', SIG_END, 0, 0, len(files), len(files), len(cd), offset, 0)
    return b''.join(parts) + cd + end


# ---------------------------------------------------------------- pictures: what kind and how big, from the bytes alone


def sniff_image(b):
    """The kind and size of a picture: a dict with mime, ext, width and height, or None."""
    if not b or len(b) < 4:
        return None
    b = bytes(b)
    if b[0] == 0xFF and b[1] == 0xD8:
        p = 2
        while p + 9 < len(b):
            if b[p] != 0xFF:
                p += 1
                continue
            m = b[p + 1]
            if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                return {'mime': 'image/jpeg', 'ext': 'jpg', 'height': u16be(b, p + 5), 'width': u16be(b, p + 7)}
            if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                p += 2
                continue
            p += 2 + u16be(b, p + 2)
        return {'mime': 'image/jpeg', 'ext': 'jpg', 'width': 0, 'height': 0}
    if bytes_start_with(b, b'\x89PNG'):
        return {'mime': 'image/png', 'ext': 'png', 'width': u32be(b, 16), 'height': u32be(b, 20)}
    if bytes_start_with(b, 'GIF8'):
        return {'mime': 'image/gif', 'ext': 'gif', 'width': u16le(b, 6), 'height': u16le(b, 8)}
    if bytes_start_with(b, 'BM'):
        h = u32le(b, 22)
        return {'mime': 'image/bmp', 'ext': 'bmp', 'width': u32le(b, 18), 'height': abs(h - (1 << 32) if h >= 1 << 31 else h)}
    if bytes_start_with(b, 'RIFF') and bytes_start_with(b, 'WEBP', 8):
        w = h = 0
        if bytes_start_with(b, 'VP8X', 12):
            w = 1 + (_at(b, 24) | (_at(b, 25) << 8) | (_at(b, 26) << 16))
            h = 1 + (_at(b, 27) | (_at(b, 28) << 8) | (_at(b, 29) << 16))
        elif bytes_start_with(b, 'VP8 ', 12):
            w, h = u16le(b, 26) & 0x3fff, u16le(b, 28) & 0x3fff
        elif bytes_start_with(b, 'VP8L', 12):
            v = u32le(b, 21)
            w, h = (v & 0x3fff) + 1, ((v >> 14) & 0x3fff) + 1
        return {'mime': 'image/webp', 'ext': 'webp', 'width': w, 'height': h}
    if (b[0] == 0x49 and b[1] == 0x49 and b[2] == 42) or (b[0] == 0x4D and b[1] == 0x4D and b[3] == 42):
        return {'mime': 'image/tiff', 'ext': 'tif', 'width': 0, 'height': 0}
    if b[0] == 1 and b[1] == 0 and b[2] == 0 and b[3] == 0 and bytes_start_with(b, ' EMF', 40):
        return {'mime': 'image/emf', 'ext': 'emf', 'width': 0, 'height': 0}
    if bytes_start_with(b, b'\xd7\xcd\xc6\x9a'):
        return {'mime': 'image/wmf', 'ext': 'wmf', 'width': 0, 'height': 0}
    head = latin1(b, 0, min(len(b), 400))
    if test(r'<svg[\s>]', head, 'i'):
        w, h = rx(r'\swidth="([\d.]+)').search(head), rx(r'\sheight="([\d.]+)').search(head)
        return {'mime': 'image/svg+xml', 'ext': 'svg', 'width': js_number(w.group(1)) if w else 0,
                'height': js_number(h.group(1)) if h else 0}
    return None


READER_IMAGES = {'image/jpeg', 'image/png', 'image/gif', 'image/svg+xml'}
