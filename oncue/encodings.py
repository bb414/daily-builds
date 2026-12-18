"""Text encodings: telling UTF-8, UTF-16 and old Windows code pages apart.

The code page tables are copied from the WHATWG Encoding Standard (as the
browser app has them) rather than taken from Python's codecs, which leave
some bytes undefined where browsers map them to control characters.
"""

from .compat import js_regex, rnd

# The top half (bytes 0x80 to 0xFF) of each single-byte code page.
CODEPAGES = {
    'windows-1250': '\u20ac\u0081\u201a\u0083\u201e\u2026\u2020\u2021\u0088\u2030\u0160\u2039\u015a\u0164\u017d\u0179\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u0098\u2122\u0161\u203a\u015b\u0165\u017e\u017a\u00a0\u02c7\u02d8\u0141\u00a4\u0104\u00a6\u00a7\u00a8\u00a9\u015e\u00ab\u00ac\u00ad\u00ae\u017b\u00b0\u00b1\u02db\u0142\u00b4\u00b5\u00b6\u00b7\u00b8\u0105\u015f\u00bb\u013d\u02dd\u013e\u017c\u0154\u00c1\u00c2\u0102\u00c4\u0139\u0106\u00c7\u010c\u00c9\u0118\u00cb\u011a\u00cd\u00ce\u010e\u0110\u0143\u0147\u00d3\u00d4\u0150\u00d6\u00d7\u0158\u016e\u00da\u0170\u00dc\u00dd\u0162\u00df\u0155\u00e1\u00e2\u0103\u00e4\u013a\u0107\u00e7\u010d\u00e9\u0119\u00eb\u011b\u00ed\u00ee\u010f\u0111\u0144\u0148\u00f3\u00f4\u0151\u00f6\u00f7\u0159\u016f\u00fa\u0171\u00fc\u00fd\u0163\u02d9',
    'iso-8859-2': '\u0080\u0081\u0082\u0083\u0084\u0085\u0086\u0087\u0088\u0089\u008a\u008b\u008c\u008d\u008e\u008f\u0090\u0091\u0092\u0093\u0094\u0095\u0096\u0097\u0098\u0099\u009a\u009b\u009c\u009d\u009e\u009f\u00a0\u0104\u02d8\u0141\u00a4\u013d\u015a\u00a7\u00a8\u0160\u015e\u0164\u0179\u00ad\u017d\u017b\u00b0\u0105\u02db\u0142\u00b4\u013e\u015b\u02c7\u00b8\u0161\u015f\u0165\u017a\u02dd\u017e\u017c\u0154\u00c1\u00c2\u0102\u00c4\u0139\u0106\u00c7\u010c\u00c9\u0118\u00cb\u011a\u00cd\u00ce\u010e\u0110\u0143\u0147\u00d3\u00d4\u0150\u00d6\u00d7\u0158\u016e\u00da\u0170\u00dc\u00dd\u0162\u00df\u0155\u00e1\u00e2\u0103\u00e4\u013a\u0107\u00e7\u010d\u00e9\u0119\u00eb\u011b\u00ed\u00ee\u010f\u0111\u0144\u0148\u00f3\u00f4\u0151\u00f6\u00f7\u0159\u016f\u00fa\u0171\u00fc\u00fd\u0163\u02d9',
    'windows-1252': '\u20ac\u0081\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152\u008d\u017d\u008f\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153\u009d\u017e\u0178\u00a0\u00a1\u00a2\u00a3\u00a4\u00a5\u00a6\u00a7\u00a8\u00a9\u00aa\u00ab\u00ac\u00ad\u00ae\u00af\u00b0\u00b1\u00b2\u00b3\u00b4\u00b5\u00b6\u00b7\u00b8\u00b9\u00ba\u00bb\u00bc\u00bd\u00be\u00bf\u00c0\u00c1\u00c2\u00c3\u00c4\u00c5\u00c6\u00c7\u00c8\u00c9\u00ca\u00cb\u00cc\u00cd\u00ce\u00cf\u00d0\u00d1\u00d2\u00d3\u00d4\u00d5\u00d6\u00d7\u00d8\u00d9\u00da\u00db\u00dc\u00dd\u00de\u00df\u00e0\u00e1\u00e2\u00e3\u00e4\u00e5\u00e6\u00e7\u00e8\u00e9\u00ea\u00eb\u00ec\u00ed\u00ee\u00ef\u00f0\u00f1\u00f2\u00f3\u00f4\u00f5\u00f6\u00f7\u00f8\u00f9\u00fa\u00fb\u00fc\u00fd\u00fe\u00ff',
    'iso-8859-15': '\u0080\u0081\u0082\u0083\u0084\u0085\u0086\u0087\u0088\u0089\u008a\u008b\u008c\u008d\u008e\u008f\u0090\u0091\u0092\u0093\u0094\u0095\u0096\u0097\u0098\u0099\u009a\u009b\u009c\u009d\u009e\u009f\u00a0\u00a1\u00a2\u00a3\u20ac\u00a5\u0160\u00a7\u0161\u00a9\u00aa\u00ab\u00ac\u00ad\u00ae\u00af\u00b0\u00b1\u00b2\u00b3\u017d\u00b5\u00b6\u00b7\u017e\u00b9\u00ba\u00bb\u0152\u0153\u0178\u00bf\u00c0\u00c1\u00c2\u00c3\u00c4\u00c5\u00c6\u00c7\u00c8\u00c9\u00ca\u00cb\u00cc\u00cd\u00ce\u00cf\u00d0\u00d1\u00d2\u00d3\u00d4\u00d5\u00d6\u00d7\u00d8\u00d9\u00da\u00db\u00dc\u00dd\u00de\u00df\u00e0\u00e1\u00e2\u00e3\u00e4\u00e5\u00e6\u00e7\u00e8\u00e9\u00ea\u00eb\u00ec\u00ed\u00ee\u00ef\u00f0\u00f1\u00f2\u00f3\u00f4\u00f5\u00f6\u00f7\u00f8\u00f9\u00fa\u00fb\u00fc\u00fd\u00fe\u00ff',
    'windows-1251': '\u0402\u0403\u201a\u0453\u201e\u2026\u2020\u2021\u20ac\u2030\u0409\u2039\u040a\u040c\u040b\u040f\u0452\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u0098\u2122\u0459\u203a\u045a\u045c\u045b\u045f\u00a0\u040e\u045e\u0408\u00a4\u0490\u00a6\u00a7\u0401\u00a9\u0404\u00ab\u00ac\u00ad\u00ae\u0407\u00b0\u00b1\u0406\u0456\u0491\u00b5\u00b6\u00b7\u0451\u2116\u0454\u00bb\u0458\u0405\u0455\u0457\u0410\u0411\u0412\u0413\u0414\u0415\u0416\u0417\u0418\u0419\u041a\u041b\u041c\u041d\u041e\u041f\u0420\u0421\u0422\u0423\u0424\u0425\u0426\u0427\u0428\u0429\u042a\u042b\u042c\u042d\u042e\u042f\u0430\u0431\u0432\u0433\u0434\u0435\u0436\u0437\u0438\u0439\u043a\u043b\u043c\u043d\u043e\u043f\u0440\u0441\u0442\u0443\u0444\u0445\u0446\u0447\u0448\u0449\u044a\u044b\u044c\u044d\u044e\u044f',
    'windows-1253': '\u20ac\u0081\u201a\u0192\u201e\u2026\u2020\u2021\u0088\u2030\u008a\u2039\u008c\u008d\u008e\u008f\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u0098\u2122\u009a\u203a\u009c\u009d\u009e\u009f\u00a0\u0385\u0386\u00a3\u00a4\u00a5\u00a6\u00a7\u00a8\u00a9\u00aa\u00ab\u00ac\u00ad\u00ae\u2015\u00b0\u00b1\u00b2\u00b3\u0384\u00b5\u00b6\u00b7\u0388\u0389\u038a\u00bb\u038c\u00bd\u038e\u038f\u0390\u0391\u0392\u0393\u0394\u0395\u0396\u0397\u0398\u0399\u039a\u039b\u039c\u039d\u039e\u039f\u03a0\u03a1\ufffd\u03a3\u03a4\u03a5\u03a6\u03a7\u03a8\u03a9\u03aa\u03ab\u03ac\u03ad\u03ae\u03af\u03b0\u03b1\u03b2\u03b3\u03b4\u03b5\u03b6\u03b7\u03b8\u03b9\u03ba\u03bb\u03bc\u03bd\u03be\u03bf\u03c0\u03c1\u03c2\u03c3\u03c4\u03c5\u03c6\u03c7\u03c8\u03c9\u03ca\u03cb\u03cc\u03cd\u03ce\ufffd',
    'windows-1254': '\u20ac\u0081\u201a\u0192\u201e\u2026\u2020\u2021\u02c6\u2030\u0160\u2039\u0152\u008d\u008e\u008f\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u02dc\u2122\u0161\u203a\u0153\u009d\u009e\u0178\u00a0\u00a1\u00a2\u00a3\u00a4\u00a5\u00a6\u00a7\u00a8\u00a9\u00aa\u00ab\u00ac\u00ad\u00ae\u00af\u00b0\u00b1\u00b2\u00b3\u00b4\u00b5\u00b6\u00b7\u00b8\u00b9\u00ba\u00bb\u00bc\u00bd\u00be\u00bf\u00c0\u00c1\u00c2\u00c3\u00c4\u00c5\u00c6\u00c7\u00c8\u00c9\u00ca\u00cb\u00cc\u00cd\u00ce\u00cf\u011e\u00d1\u00d2\u00d3\u00d4\u00d5\u00d6\u00d7\u00d8\u00d9\u00da\u00db\u00dc\u0130\u015e\u00df\u00e0\u00e1\u00e2\u00e3\u00e4\u00e5\u00e6\u00e7\u00e8\u00e9\u00ea\u00eb\u00ec\u00ed\u00ee\u00ef\u011f\u00f1\u00f2\u00f3\u00f4\u00f5\u00f6\u00f7\u00f8\u00f9\u00fa\u00fb\u00fc\u0131\u015f\u00ff',
    'windows-1257': '\u20ac\u0081\u201a\u0083\u201e\u2026\u2020\u2021\u0088\u2030\u008a\u2039\u008c\u00a8\u02c7\u00b8\u0090\u2018\u2019\u201c\u201d\u2022\u2013\u2014\u0098\u2122\u009a\u203a\u009c\u00af\u02db\u009f\u00a0\ufffd\u00a2\u00a3\u00a4\ufffd\u00a6\u00a7\u00d8\u00a9\u0156\u00ab\u00ac\u00ad\u00ae\u00c6\u00b0\u00b1\u00b2\u00b3\u00b4\u00b5\u00b6\u00b7\u00f8\u00b9\u0157\u00bb\u00bc\u00bd\u00be\u00e6\u0104\u012e\u0100\u0106\u00c4\u00c5\u0118\u0112\u010c\u00c9\u0179\u0116\u0122\u0136\u012a\u013b\u0160\u0143\u0145\u00d3\u014c\u00d5\u00d6\u00d7\u0172\u0141\u015a\u016a\u00dc\u017b\u017d\u00df\u0105\u012f\u0101\u0107\u00e4\u00e5\u0119\u0113\u010d\u00e9\u017a\u0117\u0123\u0137\u012b\u013c\u0161\u0144\u0146\u00f3\u014d\u00f5\u00f6\u00f7\u0173\u0142\u015b\u016b\u00fc\u017c\u017e\u02d9'
}

ENCODING_LABELS = {
    'utf-8': 'UTF-8',
    'utf-8-bom': 'UTF-8 with byte order mark',
    'utf-16le': 'UTF-16 (little-endian)',
    'utf-16be': 'UTF-16 (big-endian)',
    'windows-1250': 'Central European (Windows-1250)',
    'iso-8859-2': 'Central European (ISO-8859-2)',
    'windows-1252': 'Western European (Windows-1252)',
    'iso-8859-15': 'Western European (ISO-8859-15)',
    'windows-1251': 'Cyrillic (Windows-1251)',
    'windows-1253': 'Greek (Windows-1253)',
    'windows-1254': 'Turkish (Windows-1254)',
    'windows-1257': 'Baltic (Windows-1257)',
}

_REVERSE = {}
_DECODE = {}


def reverse_table(enc):
    """Character to byte for one code page (the first byte wins for control characters)."""
    if enc in _REVERSE:
        return _REVERSE[enc]
    table, rev = CODEPAGES[enc], {}
    for i in range(128):
        ch = table[i]
        if not (0x80 <= ord(ch) <= 0x9f) or ch not in rev:
            rev[ch] = 128 + i
    _REVERSE[enc] = rev
    return rev


def decode_single(data, enc):
    """Bytes in a single-byte code page to text."""
    if enc not in _DECODE:
        _DECODE[enc] = {128 + i: ch for i, ch in enumerate(CODEPAGES[enc])}
    return bytes(data).decode('latin-1').translate(_DECODE[enc])


def decode_utf8(data, start=0):
    """Strict UTF-8: None at the first invalid sequence."""
    try:
        return bytes(data[start:]).decode('utf-8')
    except UnicodeDecodeError:
        return None


def decode_utf16(data, le, start=0):
    body = bytes(data[start:])
    if len(body) % 2:
        body = body[:-1]
    return body.decode('utf-16-le' if le else 'utf-16-be', 'surrogatepass')


def encode_utf8(text):
    return text.encode('utf-8', 'surrogatepass')


def unencodable(text, enc):
    """Characters a single-byte code page cannot hold, so the user can be told
    before saving rather than finding question marks on the television."""
    if enc not in CODEPAGES:
        return []
    rev, bad = reverse_table(enc), {}
    for ch in text:
        if ord(ch) >= 128 and ch not in rev:
            bad[ch] = bad.get(ch, 0) + 1
    return list(bad)


def encode_text(text, enc):
    """Text to bytes in the chosen encoding; a code page writes "?" for what it lacks."""
    if enc == 'utf-8':
        return encode_utf8(text)
    if enc == 'utf-8-bom':
        return b'\xef\xbb\xbf' + encode_utf8(text)
    if enc in ('utf-16le', 'utf-16be'):
        le = enc == 'utf-16le'
        return (b'\xff\xfe' if le else b'\xfe\xff') + text.encode('utf-16-le' if le else 'utf-16-be', 'surrogatepass')
    rev = reverse_table(enc)
    return bytes(ord(ch) if ord(ch) < 128 else rev.get(ch, 63) for ch in text)


# Letters each language uses beyond plain ASCII. Used to judge which code
# page turns a file's bytes into one language's letters rather than a mix.
LANG_LETTERS = {
    'cs': 'áčďéěíňóřšťúůýž', 'sk': 'áäčďéíĺľňóôŕšťúýž', 'pl': 'ąćęłńóśźż', 'hu': 'áéíóöőúüű', 'ro': 'ăâîșțşţ',
    'hr': 'čćđšž', 'sl': 'čšž', 'de': 'äöüß', 'fr': 'àâæçéèêëîïôœùûüÿ', 'es': 'áéíñóúü¡¿', 'it': 'àèéìíîòóùú',
    'pt': 'àáâãçéêíóôõú', 'nl': 'éëïöüè', 'da': 'æøåé', 'sv': 'åäöé', 'fi': 'äöå', 'tr': 'çğıöşüâî',
    'lt': 'ąčęėįšųūž', 'lv': 'āčēģīķļņšūž', 'et': 'äõöüšž',
    'ru': 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя', 'uk': 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя',
    'bg': 'абвгдежзийклмнопрстуфхцчшщъьюя', 'sr': 'абвгдђежзијклљмнњопрстћуфхцчџш',
    'el': 'αβγδεζηθικλμνξοπρστυφχψωάέήίόύώςϊϋΐΰ',
}
LANG_NAMES = {
    'cs': 'Czech', 'sk': 'Slovak', 'pl': 'Polish', 'hu': 'Hungarian', 'ro': 'Romanian', 'hr': 'Croatian',
    'sl': 'Slovenian', 'de': 'German', 'fr': 'French', 'es': 'Spanish', 'it': 'Italian', 'pt': 'Portuguese',
    'nl': 'Dutch', 'da': 'Danish or Norwegian', 'sv': 'Swedish', 'fi': 'Finnish', 'tr': 'Turkish',
    'lt': 'Lithuanian', 'lv': 'Latvian', 'et': 'Estonian', 'ru': 'Russian', 'uk': 'Ukrainian', 'bg': 'Bulgarian',
    'sr': 'Serbian', 'el': 'Greek', 'en': 'English',
}
_CENTRAL = ['cs', 'sk', 'pl', 'hu', 'ro', 'hr', 'sl']
_WESTERN = ['de', 'fr', 'es', 'it', 'pt', 'nl', 'da', 'sv', 'fi']
ENC_LANGS = {
    'windows-1250': _CENTRAL, 'iso-8859-2': _CENTRAL, 'windows-1252': _WESTERN, 'iso-8859-15': _WESTERN,
    'windows-1251': ['ru', 'uk', 'bg', 'sr'], 'windows-1253': ['el'], 'windows-1254': ['tr'],
    'windows-1257': ['lt', 'lv', 'et'],
}
ENC_ORDER = ['windows-1252', 'windows-1250', 'windows-1251', 'iso-8859-2', 'windows-1253', 'windows-1254',
             'windows-1257', 'iso-8859-15']
_SUBTITLE_PUNCTUATION = '\u2018\u2019\u201c\u201d\u2013\u2014\u2026\u00a0\u266a\u00bf\u00a1\u00ab\u00bb'


def _ascii_letter(b):
    return 65 <= b <= 90 or 97 <= b <= 122


def score_single(data, enc):
    """How well a code page turns the high bytes into one language's letters."""
    table, counts = CODEPAGES[enc], {}
    letters = junk = total = mixed = 0
    n = len(data)
    for i, b in enumerate(data):
        if b < 128:
            continue
        total += 1
        ch = table[b - 128]
        code = ord(ch)
        if 0x80 <= code <= 0x9f or code == 0xfffd:
            junk += 2
            continue
        low = ch.lower()
        if low != ch.upper():
            letters += 1
            counts[low] = counts.get(low, 0) + 1
            # A Cyrillic or Greek letter jammed against plain Latin letters
            # ("Mбme") is what a wrong code page produces, not a real word.
            if 0x370 <= code < 0x530:
                pv = data[i - 1] if i > 0 else 32
                nx = data[i + 1] if i + 1 < n else 32
                if _ascii_letter(pv) or _ascii_letter(nx):
                    mixed += 1
        elif ch not in _SUBTITLE_PUNCTUATION:
            junk += 1
    if not total:
        return {'score': 1, 'lang': '', 'letters': 0}
    best, best_lang = 0, ''
    for lang in ENC_LANGS.get(enc, []):
        letter_set = LANG_LETTERS[lang]
        hit = sum(v for k, v in counts.items() if k in letter_set)
        cov = hit / letters if letters else 0
        if cov > best + 1e-12:
            best, best_lang = cov, lang
    score = best * (letters / (letters + junk + 1e-9)) * ((1 - mixed / letters) if letters else 1)
    return {'score': score, 'lang': best_lang, 'letters': letters}


def _certain(text, enc, reason, label=None, confidence='certain'):
    return {'text': text, 'encoding': enc, 'label': label or ENCODING_LABELS[enc], 'confidence': confidence,
            'reason': reason, 'alternatives': []}


def detect_encoding(data, forced=None):
    """Decide how a file's bytes were written. Returns the text plus a plain
    account of the decision and the runners-up, so the user can overrule it."""
    n = len(data)
    if forced and forced != 'auto':
        return decode_as(data, forced, 'chosen by you', 'certain')
    if n >= 3 and data[0] == 0xEF and data[1] == 0xBB and data[2] == 0xBF:
        t8 = decode_utf8(data, 3)
        if t8 is not None:
            return _certain(t8, 'utf-8-bom', 'the file starts with a UTF-8 marker')
    if n >= 2 and data[0] == 0xFF and data[1] == 0xFE:
        return _certain(decode_utf16(data, True, 2), 'utf-16le', 'the file starts with a UTF-16 marker')
    if n >= 2 and data[0] == 0xFE and data[1] == 0xFF:
        return _certain(decode_utf16(data, False, 2), 'utf-16be', 'the file starts with a UTF-16 marker')
    lim = min(n, 4096)
    zero_even = zero_odd = 0
    for i in range(lim):
        if data[i] == 0:
            if i % 2:
                zero_odd += 1
            else:
                zero_even += 1
    pattern = 'every other byte is empty, the pattern UTF-16 leaves'
    if lim > 8 and zero_odd > lim * 0.2 and zero_even < lim * 0.02:
        return _certain(decode_utf16(data, True, 0), 'utf-16le', pattern, confidence='likely')
    if lim > 8 and zero_even > lim * 0.2 and zero_odd < lim * 0.02:
        return _certain(decode_utf16(data, False, 0), 'utf-16be', pattern, confidence='likely')
    if not any(b >= 128 for b in data):
        return _certain(decode_single(data, 'windows-1252'), 'utf-8',
                        'every character is plain ASCII, so any setting reads it', label='UTF-8 (plain ASCII)')
    u = decode_utf8(data, 0)
    if u is not None:
        return _certain(u, 'utf-8', 'every accented character is valid UTF-8')
    scored = []
    for k, enc in enumerate(ENC_ORDER):
        s = score_single(data, enc)
        scored.append({'enc': enc, 'score': s['score'], 'lang': s['lang'], 'order': k})
    scored.sort(key=lambda s: (-s['score'], s['order']))
    top, second = scored[0], scored[1]
    margin = top['score'] - second['score']
    conf = 'likely' if top['score'] > 0.9 and margin > 0.15 else 'guess'
    lang_name = LANG_NAMES.get(top['lang'], '')
    # a handful of accented letters (a "café" and a pound sign) says which
    # family of languages, not which language
    if sum(1 for b in data if b >= 128) < 20:
        reason = ('it is not valid UTF-8, and read this way its few accented letters fit '
                  + _FAMILY.sub('', ENCODING_LABELS[top['enc']]) + ' languages')
    else:
        reason = ('it is not valid UTF-8, and read this way its accented letters '
                  + ('all fit ' if top['score'] > 0.9 else 'mostly fit ') + (lang_name or 'one language'))
    res = decode_as(data, top['enc'], reason, conf)
    res['lang'] = top['lang']
    res['alternatives'] = [{'encoding': s['enc'], 'label': ENCODING_LABELS[s['enc']], 'score': rnd(s['score'] * 100) / 100}
                           for s in scored[1:4] if s['score'] > 0]
    return res


def decode_as(data, enc, reason, conf):
    """Read the bytes in one named encoding."""
    if enc in ('utf-8', 'utf-8-bom'):
        st = 3 if bytes(data[:3]) == b'\xef\xbb\xbf' else 0
        text = decode_utf8(data, st)
        if text is None:
            text = decode_single(data, 'windows-1252')
            reason, conf = 'chosen by you, but it is not valid UTF-8, so some letters are wrong', 'guess'
    elif enc in ('utf-16le', 'utf-16be'):
        s0 = 2 if bytes(data[:2]) in (b'\xff\xfe', b'\xfe\xff') else 0
        text = decode_utf16(data, enc == 'utf-16le', s0)
    else:
        text = decode_single(data, enc)
    return {'text': text, 'encoding': enc, 'label': ENCODING_LABELS.get(enc) or enc, 'confidence': conf,
            'reason': reason, 'alternatives': []}


# Text that was UTF-8, read as Windows-1252 or 1250 and saved again
# ("JiÅ™Ã­" for "Jiří"). Lines that read better when turned back are fixed.
_FAMILY = js_regex(r' \(.*\)$')
MOJIBAKE = js_regex(r'(?:[\u00c2-\u00c5\u00e2\u0102\u0139\u0143\u0154\u0158][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122\u0104-\u017c])', 'g')


def _mojibake_hits(s):
    return sum(1 for _ in MOJIBAKE.finditer(s))


def fix_mojibake(text):
    fixed = 0
    out = []
    for line in text.split('\n'):
        hits = _mojibake_hits(line)
        if hits:
            for enc in ('windows-1252', 'windows-1250'):
                rev, raw, ok = reverse_table(enc), bytearray(), True
                for ch in line:
                    c = ord(ch)
                    if c < 128:
                        raw.append(c)
                    elif ch in rev:
                        raw.append(rev[ch])
                    elif 0x80 <= c <= 0xff:
                        raw.append(c)
                    else:
                        ok = False
                        break
                if not ok:
                    continue
                back = decode_utf8(raw)
                if back is not None and back != line and _mojibake_hits(back) < hits:
                    fixed += 1
                    line = back
                    break
        out.append(line)
    return {'text': '\n'.join(out), 'lines': fixed}
