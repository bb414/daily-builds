"""Language codes: the two-letter codes in file names and the ISO 639-2
codes film containers use for subtitle tracks."""

# For each two-letter code, the bibliographic ISO 639-2 code (which Matroska
# uses) and the terminological one (which MP4 uses).
ISO639_2 = {
    'en': ('eng', 'eng'), 'cs': ('cze', 'ces'), 'sk': ('slo', 'slk'), 'pl': ('pol', 'pol'), 'hu': ('hun', 'hun'),
    'ro': ('rum', 'ron'), 'hr': ('hrv', 'hrv'), 'sl': ('slv', 'slv'), 'de': ('ger', 'deu'), 'fr': ('fre', 'fra'),
    'es': ('spa', 'spa'), 'it': ('ita', 'ita'), 'pt': ('por', 'por'), 'nl': ('dut', 'nld'), 'da': ('dan', 'dan'),
    'sv': ('swe', 'swe'), 'fi': ('fin', 'fin'), 'tr': ('tur', 'tur'), 'lt': ('lit', 'lit'), 'lv': ('lav', 'lav'),
    'et': ('est', 'est'), 'ru': ('rus', 'rus'), 'uk': ('ukr', 'ukr'), 'bg': ('bul', 'bul'), 'sr': ('srp', 'srp'),
    'el': ('gre', 'ell'), 'no': ('nor', 'nor'), 'nb': ('nob', 'nob'), 'is': ('ice', 'isl'), 'ga': ('gle', 'gle'),
    'cy': ('wel', 'cym'), 'ja': ('jpn', 'jpn'), 'zh': ('chi', 'zho'), 'ko': ('kor', 'kor'), 'ar': ('ara', 'ara'),
    'he': ('heb', 'heb'), 'hi': ('hin', 'hin'), 'ca': ('cat', 'cat'), 'eu': ('baq', 'eus'), 'gl': ('glg', 'glg'),
    'mk': ('mac', 'mkd'), 'sq': ('alb', 'sqi'), 'bs': ('bos', 'bos'), 'vi': ('vie', 'vie'), 'th': ('tha', 'tha'),
    'id': ('ind', 'ind'), 'ms': ('may', 'msa'), 'fa': ('per', 'fas'), 'ta': ('tam', 'tam'), 'te': ('tel', 'tel'),
}
KNOWN = set(ISO639_2) | {code for pair in ISO639_2.values() for code in pair} | {'und', 'zxx', 'mul'}


def is_language_code(word):
    """True for a code such as 'en', 'cze' or 'pt-BR' (judged by its first part)."""
    return word.split('-')[0].lower() in KNOWN


def track_tag(code, container):
    """The ISO 639-2 code a film container wants for a language ('und' when unknown)."""
    code = (code or '').lower()
    if len(code) == 3:
        return code
    pair = ISO639_2.get(code)
    return (pair[1] if container in ('mp4', 'mov') else pair[0]) if pair else 'und'
