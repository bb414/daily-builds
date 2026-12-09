"""The model of In their words, ported from the browser app.

Every function mirrors one in app/model.part.js (the ITW object) under the
same name in snake_case. A project is a plain dict with exactly the keys the
browser app uses, including its camelCase ones (lastTime, formatLabel,
refTid), so a project saved here opens in the app and the other way round.
Where JavaScript behaves in a way Python would not by default (rounding,
regular expressions, sort tie-breaks, key order) the helpers in jsutil keep
the two in step; tests/test_parity.py checks that they agree.
"""

import bisect
import functools
import io
import json
import math
import operator
import re
import struct
import zipfile
import zlib
from datetime import datetime, timezone

from .jsutil import (S, astral_positions, chain, fsum, jlen, jsre, js_ci_pattern, js_keys, js_max, js_min,
                     js_round, js_slice, js_string, locale_int, math_round, num_str, plain, sign,
                     str_lt, sub, to_fixed, to_num, trim, u16)

VERSION = 1
APP = 'in-their-words'
cmp_key = functools.cmp_to_key

# Property names every plain JavaScript object inherits. The model's lookup
# tables have no such names now, but three lookups still use plain objects
# (mergeRedactions, locateIn and transcriptsZip), where these names are
# found even though nothing put them there; the port keeps that.
_PROTO = frozenset(['constructor', '__proto__', 'toString', 'toLocaleString', 'valueOf', 'hasOwnProperty',
                    'isPrototypeOf', 'propertyIsEnumerable', '__defineGetter__', '__defineSetter__',
                    '__lookupGetter__', '__lookupSetter__'])


def _in(table, key):
    """`table[key]` truthiness for the model's lookup tables."""
    return bool(table.get(key))


def _at(row, i):
    """row[i] in JavaScript: None (undefined) when out of range."""
    return row[i] if 0 <= i < len(row) else None


# ----------------------------------------------------------------------
# Text basics
# ----------------------------------------------------------------------
def strip_bom(s):
    return s[1:] if s and s[0] == '\ufeff' else (s or '')


_RE_CRLF = re.compile('\r\n?')
_RE_SQUASH = re.compile('[\u00a0\u2007\u202f\t\n\r\x0c\x0b ]+')


def norm_newlines(s):
    return _RE_CRLF.sub('\n', s)


def squash(s):
    """Collapse runs of spaces, tabs, line breaks and non-breaking spaces, then trim."""
    return trim(_RE_SQUASH.sub(' ', js_string(s) if s else ''))


def words(s):
    t = squash(s)
    return t.split(' ') if t else []


def word_count(s):
    return len(words(s))


def pad2(n):
    return ('0' if n < 10 else '') + num_str(n)


_RE_HEX_ENTITY = jsre(r'&#x([0-9a-f]{1,6});', 'i')
_RE_NUM_ENTITY = jsre(r'&#(\d{1,7});')


def _code_point(m, base):
    c = int(m.group(1), base)
    return chr(c) if c <= 0x10FFFF else m.group(0)  # String.fromCodePoint; beyond Unicode it stays as written


def decode_entities(s):
    s = s.replace('&nbsp;', ' ').replace('&lt;', '<').replace('&gt;', '>').replace('&quot;', '"')
    s = s.replace('&#39;', "'").replace('&apos;', "'")
    s = _RE_HEX_ENTITY.sub(lambda m: _code_point(m, 16), s)
    s = _RE_NUM_ENTITY.sub(lambda m: _code_point(m, 10), s)
    return s.replace('&amp;', '&')


_RE_SLUG = re.compile('[^a-z0-9]+')
_RE_DASH_ENDS = re.compile(r'^-+|-+\Z')


def slug(s):
    t = _RE_DASH_ENDS.sub('', _RE_SLUG.sub('-', js_string(s).lower() if s else ''))
    return t or 'item'


def unique_id(base, taken):
    i, n = base, 2
    while taken.get(i):
        i = base + '-' + str(n)
        n += 1
    taken[i] = True
    return i


_RE_NORMKEY = re.compile('[^a-z0-9\u00e0-\u024f]+')


def norm_key(s):
    return trim(_RE_NORMKEY.sub(' ', (js_string(s) if s else '').lower()))


# ----------------------------------------------------------------------
# Bytes: decoding, zip reading
# ----------------------------------------------------------------------
_CP1252 = {128: 8364, 130: 8218, 131: 402, 132: 8222, 133: 8230, 134: 8224, 135: 8225, 136: 710, 137: 8240,
           138: 352, 139: 8249, 140: 338, 142: 381, 145: 8216, 146: 8217, 147: 8220, 148: 8221, 149: 8226,
           150: 8211, 151: 8212, 152: 732, 153: 8482, 154: 353, 155: 8250, 156: 339, 158: 382, 159: 376}


def decode_bytes(data):
    """UTF-16 with a byte order mark (some Windows tools) first, read pair by
    pair; then strict UTF-8 (a leading byte order mark is dropped); otherwise
    Windows-1252 by the model's own table, where the five bytes that code page
    leaves undefined pass through as the same code point."""
    data = bytes(data)
    if len(data) >= 2 and data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        body = data[2:2 + (len(data) - 2) // 2 * 2]  # an odd last byte is left out
        codec = 'utf-16-le' if data[0] == 0xFF else 'utf-16-be'
        return {'text': body.decode(codec, 'surrogatepass'), 'encoding': 'utf-16'}
    try:
        t = data.decode('utf-8')
        if t.startswith('\ufeff'):
            t = t[1:]
        return {'text': t, 'encoding': 'utf-8'}
    except UnicodeDecodeError:
        return {'text': ''.join(chr(_CP1252.get(b) or b) for b in data), 'encoding': 'windows-1252'}


def inflate_raw(data):
    """Raw DEFLATE (RFC 1951), as used inside .docx and .zip files."""
    d = zlib.decompressobj(-15)
    try:
        out = d.decompress(bytes(data))
    except zlib.error:
        raise ValueError('Bad compressed data')
    if not d.eof:
        raise ValueError('Compressed data ended early')
    return out


class ZipReader:
    """The model's readZip: entry names as the model decodes them, and
    read(name) giving the first entry of that name, without a CRC check."""

    def __init__(self, data):
        self.data = bytes(data)
        try:
            zf = zipfile.ZipFile(io.BytesIO(self.data))
            infos = zf.infolist()
        except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, OSError):
            raise ValueError('This does not look like a zip or Word file')
        self.entries = []
        for info in infos:
            enc = 'utf-8' if info.flag_bits & 0x800 else 'cp437'
            try:
                raw = info.orig_filename.encode(enc)
            except UnicodeEncodeError:
                raw = info.orig_filename.encode('utf-8', 'surrogateescape')
            self.entries.append((decode_bytes(raw)['text'], info))
        self.names = [n for n, _ in self.entries]

    def read(self, name):
        for n, info in self.entries:
            if n != name:
                continue
            off = info.header_offset
            lnl, lxl = struct.unpack('<HH', self.data[off + 26:off + 30])
            start = off + 30 + lnl + lxl
            raw = self.data[start:start + info.compress_size]
            if info.compress_type == 0:
                return raw
            if info.compress_type == 8:
                return inflate_raw(raw)
            raise ValueError('Unsupported compression in ' + name)
        return None


def read_zip(data):
    return ZipReader(data)


_RE_W_P = re.compile(r'<w:p[ >][\s\S]*?</w:p>|<w:p/>')
_RE_W_BR = re.compile(r'<w:br[^>]*/>')
_RE_W_T = re.compile(r'<w:t(?: [^>]*)?>([\s\S]*?)</w:t>|(\t|\n)')


def docx_text(data):
    """The text of a Word document, one line per paragraph."""
    z = read_zip(data)
    xml = z.read('word/document.xml')
    if xml is None:
        raise ValueError('No document text found in this Word file')
    s = decode_bytes(xml)['text']
    paras = []
    for m in _RE_W_P.finditer(s):
        p = m.group(0).replace('<w:tab/>', '\t')
        p = _RE_W_BR.sub('\n', p).replace('<w:cr/>', '\n')
        text = ''
        for t in _RE_W_T.finditer(p):
            text += decode_entities(t.group(1)) if t.group(1) is not None else t.group(2)
        paras.append(text)
    return '\n'.join(paras)


def make_zip(files, date_time=(2026, 1, 1, 0, 0, 0)):
    """files: [(name, str or bytes)] -> bytes of a valid zip (stored entries)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_STORED) as zf:
        for name, data in files:
            info = zipfile.ZipInfo(name, date_time=date_time)
            info.compress_type = zipfile.ZIP_STORED
            zf.writestr(info, data.encode('utf-8') if isinstance(data, str) else data)
    return buf.getvalue()


# ----------------------------------------------------------------------
# CSV
# ----------------------------------------------------------------------
def sniff_delimiter(text):
    line, in_q, counts = '', False, {',': 0, ';': 0, '\t': 0}
    for c in text:
        if c == '"':
            in_q = not in_q
        elif not in_q and c == '\n':
            if trim(line):
                break
            line = ''
            continue
        elif not in_q and c in counts:
            counts[c] += 1
        line += c
    best = ','
    for d in (';', '\t'):
        if counts[d] > counts[best]:
            best = d
    return best


def parse_csv(text, delim=None):
    """Rows of fields. Quotes may hold commas and line breaks; "" is a quote."""
    t = norm_newlines(strip_bom(text))
    d = delim or sniff_delimiter(t)
    rows, row, field, in_q, i, n = [], [], [], False, 0, len(t)
    while i < n:
        c = t[i]
        if in_q:
            if c == '"':
                if i + 1 < n and t[i + 1] == '"':
                    field.append('"')
                    i += 2
                    continue
                in_q = False
                i += 1
                continue
            field.append(c)
            i += 1
            continue
        if c == '"' and trim(''.join(field)) == '':
            field = []
            in_q = True
            i += 1
            continue
        if c == d:
            row.append(''.join(field))
            field = []
            i += 1
            continue
        if c == '\n':
            row.append(''.join(field))
            rows.append(row)
            row, field = [], []
            i += 1
            continue
        field.append(c)
        i += 1
    if field or row:
        row.append(''.join(field))
        rows.append(row)
    return [r for r in rows if any(trim(x) != '' for x in r)]


_RE_FORMULA = re.compile('^[=+\\-@]')
_RE_PLAIN_NUMBER = re.compile(r'^-?[0-9]+(?:\.[0-9]+)?\Z')
_RE_NEEDS_QUOTES = re.compile('[",\n\r]')


def csv_cell(v):
    s = '' if v is None else js_string(v)
    if _RE_FORMULA.search(s) and not _RE_PLAIN_NUMBER.search(s):
        s = "'" + s  # keep spreadsheets from running cells as formulas
    return '"' + s.replace('"', '""') + '"' if _RE_NEEDS_QUOTES.search(s) else s


def to_csv(rows):
    return '\ufeff' + '\r\n'.join(','.join(csv_cell(c) for c in r) for r in rows) + '\r\n'


def guess_columns(header, spec):
    """spec: [(field, [aliases])] in priority order. Exact match first, then contains."""
    keys = [norm_key(h) for h in header]
    used, out = {}, {}
    for f in spec:
        out[f[0]] = -1
    for pas in (0, 1):
        for f in spec:
            if out[f[0]] >= 0:
                continue
            found = False
            for a in f[1]:
                for i, k in enumerate(keys):
                    if used.get(i) or not k:
                        continue
                    hit = k == a if pas == 0 else (' ' + a + ' ') in (' ' + k + ' ')
                    if hit:
                        out[f[0]] = i
                        used[i] = True
                        found = True
                        break
                if found:
                    break
    return out


# ----------------------------------------------------------------------
# Times
# ----------------------------------------------------------------------
_RE_TIME = jsre(r'^[\[(]?\s*(?:(\d{1,2}):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?\s*[\])]?$')


def parse_time(s):
    m = _RE_TIME.search(trim(js_string(s)))
    if not m:
        return None
    h = int(m.group(1)) if m.group(1) else 0
    mi, se = int(m.group(2)), int(m.group(3))
    ms = int((m.group(4) + '00')[:3]) if m.group(4) else 0
    if se > 59 or (m.group(1) and mi > 59):
        return None
    return h * 3600 + mi * 60 + se + ms / 1000


def fmt_time(sec):
    if sec is None or isinstance(sec, bool) or (isinstance(sec, float) and sec != sec):
        return ''
    t = int(sec // 1)
    h, m, s = t // 3600, (t % 3600) // 60, t % 60
    return str(h) + ':' + pad2(m) + ':' + pad2(s) if h else str(m) + ':' + pad2(s)


_RE_DATE_ISO = jsre(r'^(\d{4})-(\d{1,2})-(\d{1,2})')
_RE_DATE_NUM = jsre(r'^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2,4})$')
_RE_DATE_DAY_MONTH = jsre(r'^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3})[a-z]*\.?,?\s+(\d{4})', 'i')
_RE_DATE_MONTH_DAY = jsre(r'^([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})', 'i')
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10,
          'nov': 11, 'dec': 12}


def ymd(y, mo, d):
    """YYYY-MM-DD for a real calendar date, else None."""
    if mo < 1 or mo > 12 or d < 1:
        return None
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    days = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][mo - 1]
    return str(y) + '-' + pad2(mo) + '-' + pad2(d) if d <= days else None


def parse_date(s):
    """An interview date as YYYY-MM-DD. Numeric dates are read day first (UK
    order), or month first when only that makes a date; "14th October 2026"
    and "October 14, 2026" are read too."""
    t = trim(js_string(s) if s else '')
    m = _RE_DATE_ISO.search(t)
    if m:
        return ymd(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    m = _RE_DATE_NUM.search(t)
    if m:
        y = 2000 + int(m.group(3)) if len(m.group(3)) == 2 else int(m.group(3))
        a, b = int(m.group(1)), int(m.group(2))
        r = ymd(y, b, a)  # UK order: day first
        if not r and a <= 12 and b > 12:
            r = ymd(y, a, b)  # clearly month first, as US tools write it
        return r
    m = _RE_DATE_DAY_MONTH.search(t)
    if m and MONTHS.get(m.group(2).lower()):
        return ymd(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
    m = _RE_DATE_MONTH_DAY.search(t)
    if m and MONTHS.get(m.group(1).lower()):
        return ymd(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    return None


# ----------------------------------------------------------------------
# Sentences
# ----------------------------------------------------------------------
ABBREV = dict.fromkeys(['mr', 'mrs', 'ms', 'dr', 'prof', 'st', 'vs', 'e.g', 'i.e', 'eg', 'ie', 'approx', 'no',
                        'ltd', 'inc', 'co', 'jr', 'sr', 'dept', 'fig', 'u.k', 'u.s', 'a.m', 'p.m', 'cf', 'govt'], 1)
LONG_SENTENCE = 60
_RE_CLAUSE_END = jsre(r'[,;:]$')
_RE_SENT_END = jsre('([.!?\\u2026]+)(["\'\\u201d\\u2019)\\]]*)( +)(?=["\'\\u201c\\u2018(\\[]?[A-Z0-9\\u00c0-\\u00de\\u0100-\\u024f])')
_RE_LAST_WORD = jsre(r'([A-Za-z.]+)$')
_RE_DIGIT = re.compile('[0-9]')
_RE_ONE_LETTER = jsre(r'^[a-z]$')


def split_long(s):
    """Split a sentence of more than 60 words at the clause break nearest its middle."""
    w = s.split(' ')
    if len(w) <= LONG_SENTENCE:
        return [s]
    mid, best, best_d = len(w) / 2, -1, 1e9
    for i in range(2, len(w) - 2):
        if _RE_CLAUSE_END.search(w[i]) and abs(i + 1 - mid) < best_d:
            best, best_d = i, abs(i + 1 - mid)
    cut = best + 1 if best >= 0 else int(mid // 1)
    return split_long(' '.join(w[:cut])) + split_long(' '.join(w[cut:]))


def split_sentences(text):
    """Sentences end at . ! ? or an ellipsis before a capital or digit, except
    after a known abbreviation ("no" only before a digit) or a single initial
    ("J. Smith"; a lone "I" is a word, so "did I." ends a sentence)."""
    t = squash(text)
    if not t:
        return []
    out, start = [], 0
    for m in _RE_SENT_END.finditer(t):
        stop = m.start() + len(m.group(1)) + len(m.group(2))
        before = t[start:m.start()]
        lw = _RE_LAST_WORD.search(before)
        last = re.sub(r'\.\Z', '', lw.group(1).lower(), count=1) if lw else ''
        next_ch = t[m.end():m.end() + 1]
        initial = bool(_RE_ONE_LETTER.search(last)) and lw.group(1) != 'I'
        if m.group(1) == '.' and ((_in(ABBREV, last) and (last != 'no' or _RE_DIGIT.search(next_ch))) or initial):
            continue
        out.append(trim(t[start:stop]))
        start = stop + len(m.group(3))
    if start < len(t):
        out.append(trim(t[start:]))
    res = []
    for s in out:
        if s:
            res.extend(split_long(s))
    return res


# ----------------------------------------------------------------------
# Reading transcripts
# ----------------------------------------------------------------------
ROLE_WORDS = {'interviewer': 'interviewer', 'int': 'interviewer', 'q': 'interviewer', 'moderator': 'interviewer',
              'facilitator': 'interviewer', 'researcher': 'interviewer', 'question': 'interviewer',
              'a': 'participant', 'answer': 'participant', 'interviewee': 'participant', 'respondent': 'participant',
              'participant': 'participant'}
META_LABELS = dict.fromkeys(['date', 'time', 'present', 'attendees', 'location', 'duration', 'title', 'subject', 'note',
                             'notes', 'recording', 'transcript', 'participants', 'place', 'venue', 'project', 'study',
                             'interview', 'file', 'length', 'started', 'ended'], 1)
RE_TS_PREFIX = jsre(r'^\s*[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)[\])]?\s*[-\u2013]?\s*')
RE_TIME_ONLY = jsre(r'^\s*[\[(]?(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)[\])]?\s*$')
RE_SPEAKER_TIME = jsre(r"^\s*([A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f.'\u2019\- ]{0,58}?(?: \d{1,3})?)\s+"
                       r"[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2})[\])]?\s*$")
RE_LABEL = jsre(r"^\s*(?:\*\*|__)?([A-Za-z\u00c0-\u024f][A-Za-z\u00c0-\u024f.'\u2019\- ]{0,38}?(?: \d{1,3})?|"
                r"[A-Z]{1,3}\d{1,3})(?:\*\*|__)?\s*:(?:\*\*|__)?(?:\s+(.*)|\s*$)")
RE_NOISE_LINE = jsre(r'^\s*[\[(][^\])]{1,40}[\])]\s*$')
# A line of dashes, stars or equals signs, or a page number, between turns.
RE_SEPARATOR = jsre('^(?:[-=*_~#.\u2022\u00b7]{3,}|\\[?page [0-9]+(?: of [0-9]+)?\\]?)$', 'i')
SEPARATOR_REASON = 'A separator or page number, not speech'
RE_NOTE_CAPS = jsre(r'^[^a-z]*[A-Z]{2,}[^a-z]*$')
RE_FOOTER = jsre(r'^(?:meeting ended|recording (?:started|stopped|ended)|transcription (?:started|stopped|ended)|'
                 r'end of (?:recording|transcript|interview)|this transcript was|transcribed by\b)', 'i')
RE_BARE_NAME = jsre(r"^[A-Z\u00c0-\u00de][A-Za-z\u00c0-\u024f'\u2019\-]+(?: [A-Z\u00c0-\u00de][A-Za-z\u00c0-\u024f'\u2019\-]+){1,3}$")
RE_CUE_NAME = jsre(r'^[A-Z\u00c0-\u00de0-9]\S*(?: [A-Z\u00c0-\u00de0-9]\S*)*$')
_RE_WSPLIT = re.compile(S + '+')


def label_ok(label):
    l = trim(label)
    if not l or len(_RE_WSPLIT.split(l)) > 5:
        return False
    return not _in(META_LABELS, norm_key(l))


_RE_VOICE_OPEN = jsre(r'<v(?:\.[^ >]+)?\s+[^>]*>')
_RE_VOICE_NAME = jsre(r'<v(?:\.[^ >]+)?\s+([^>]+)>')
_RE_TAG = re.compile('<[^>]+>')
_RE_BLANK_LINES = jsre(r'\n\s*\n')


def clean_cue_text(s):
    return squash(decode_entities(_RE_TAG.sub('', _RE_VOICE_OPEN.sub('', s))))


_RE_NUMBER_LINE = jsre(r'^\s*\d+\s*$')


# "Priya:" or "Sam Ellery:" at the start of a caption names the speaker;
# "Bottom line:" or "One more point:" do not.
_NOT_NAMES = dict.fromkeys((
    'bottom line point note answer question summary problem issue thing key main short long story result reason truth '
    'fact upshot first second third finally basically honestly look listen well yes no okay ok so and but update example '
    'step part').split(' '), 1)


def looks_like_name(label):
    if not RE_CUE_NAME.search(label):
        return False
    ws = norm_key(label).split(' ')
    return len(ws) <= 3 and not any(w in _NOT_NAMES or w in STOP for w in ws)


def parse_cues(text, warnings):
    """WebVTT and SubRip captions: one turn per cue. The speaker comes from a
    <v Name> voice tag, or a "Name:" prefix when that is a speaker already
    met, a prefix used in two or more cues, or looks like a name ("and one
    more point: the data" is not), else the previous cue's speaker."""
    turns, speaker, no_label, known, seen = [], None, 0, {}, {}
    blocks = _RE_BLANK_LINES.split(norm_newlines(text))
    for block in blocks:  # "Name:" prefixes used in two or more cues are names too
        m = RE_LABEL.search(clean_cue_text(' '.join(l for l in block.split('\n')
                                                      if '-->' not in l and not _RE_NUMBER_LINE.search(l))))
        if m and m.group(2) is not None:
            seen[norm_key(m.group(1))] = seen.get(norm_key(m.group(1)), 0) + 1
    for block in blocks:
        lines = [l for l in block.split('\n') if trim(l) != '']
        ti = next((i for i, l in enumerate(lines) if '-->' in l), -1)
        if ti < 0:
            continue  # WEBVTT header, NOTE, STYLE or a number on its own
        start = parse_time(trim(lines[ti].split('-->')[0]).split(' ')[0])
        body = ' '.join(lines[ti + 1:])
        who = None
        m = _RE_VOICE_NAME.search(body)
        if m:
            who = squash(m.group(1))
            known[norm_key(who)] = True
        txt = clean_cue_text(body)
        if not who:
            lm = RE_LABEL.search(txt)
            if (lm and label_ok(lm.group(1)) and lm.group(2) is not None and len(lm.group(1).split(' ')) <= 4
                    and (known.get(norm_key(lm.group(1))) or seen.get(norm_key(lm.group(1)), 0) >= 2
                         or looks_like_name(squash(lm.group(1))))):
                who = squash(lm.group(1))
                txt = squash(lm.group(2) or '')
                known[norm_key(who)] = True
        if not who:
            who = speaker
            no_label += 1
        if not txt:
            continue
        speaker = who
        turns.append({'speaker': who or 'Unknown speaker', 'start': start, 'text': txt})
    if no_label and turns and no_label == len(turns):
        warnings.append({'line': 0, 'text': '',
                         'reason': 'No speaker names in the captions, so every caption is read as one unknown speaker.'})
    return turns


_RE_TRANSCRIPTION = jsre(r'\b(started|stopped) transcription\b', 'i')
_FOOTER_REASON = 'A note from the recording tool, not speech'


def parse_speaker_time(text, skipped):
    """Otter and Teams Word exports: a "Name  0:03" heading above each turn."""
    lines = norm_newlines(text).split('\n')
    counts = {}
    for l in lines:
        m = RE_SPEAKER_TIME.search(l)
        if m and label_ok(m.group(1)):
            k = norm_key(m.group(1))
            counts[k] = counts.get(k, 0) + 1
    turns, cur = [], None
    for i, l in enumerate(lines):
        line = trim(l)
        if not line:
            continue
        if _RE_TRANSCRIPTION.search(line):
            skipped.append({'line': i + 1, 'text': line, 'reason': 'Transcription started or stopped'})
            continue
        m = RE_SPEAKER_TIME.search(line)
        if m and counts.get(norm_key(m.group(1)), 0) >= 2:
            cur = {'speaker': squash(m.group(1)), 'start': parse_time(m.group(2)), 'parts': []}
            turns.append(cur)
            continue
        if not cur:
            skipped.append({'line': i + 1, 'text': line, 'reason': 'Header line before the first speaker'})
            continue
        if RE_FOOTER.search(line):
            skipped.append({'line': i + 1, 'text': line, 'reason': _FOOTER_REASON})
            continue
        if RE_SEPARATOR.search(line):
            skipped.append({'line': i + 1, 'text': line, 'reason': SEPARATOR_REASON})
            continue
        cur['parts'].append(line)
    return join_parts(turns)


def join_parts(turns):
    """Each turn's lines joined into its text; turns left empty are dropped."""
    for t in turns:
        t['text'] = squash(' '.join(t['parts']))
        del t['parts']
    return [t for t in turns if t['text']]


_RE_BULLET = jsre(r'^\s*[>*\-]\s+')
_RE_PR = jsre(r'^(p|r)\d{1,3}$')
_RE_SPEAKER_N = jsre(r'^(speaker|participant|respondent|interviewee) \d{1,3}$')
_RE_HEADING = jsre(r'^#{1,6}\s')
_RE_TRAILING_NOTE = jsre(r'\s*\([^)]*\)\s*$')  # "Sam Ellery (researcher)"
_RE_TRAILING_ROLE = jsre(r'\s*,.*$')  # "Sam Ellery, researcher"
_RE_ENDS_PUNCT = jsre(r'[.?!,]$')


def parse_labelled(text, skipped, noise, roles=None):
    """Typed transcripts with "Name:" labels. A label counts as a speaker when
    it is used twice, is a role word or a numbered speaker, is a full name
    used once beside a role-word speaker, or (second pass) is a longer or
    shorter form of a label used more often. "Interviewer: Sam Ellery" lines
    before the first speaker say who is who (a note in brackets or after a
    comma is dropped); they go into roles and are not speech."""
    roles = {} if roles is None else roles
    lines = norm_newlines(text).split('\n')
    counts, parsed, saw_label = {}, [], False
    for raw in lines:
        line, time = _RE_BULLET.sub('', raw, count=1), None
        m = RE_TIME_ONLY.search(line)
        if m:
            parsed.append({'kind': 'time', 'time': parse_time(m.group(1))})
            continue
        m = RE_TS_PREFIX.search(line)
        if m and len(m.group(0)) < len(line):
            time = parse_time(m.group(1))
            line = line[len(m.group(0)):]
        lm = RE_LABEL.search(line)
        if lm and label_ok(lm.group(1)):
            lab, said = squash(lm.group(1)), lm.group(2) or ''
            tm = RE_TS_PREFIX.search(said) if time is None else None
            if tm and len(tm.group(0)) < len(said):
                time = parse_time(tm.group(1))
                said = said[len(tm.group(0)):]
            bare = _RE_TRAILING_ROLE.sub('', _RE_TRAILING_NOTE.sub('', squash(said), count=1), count=1)
            if not saw_label and ROLE_WORDS.get(norm_key(lab)) and RE_BARE_NAME.search(bare):
                parsed.append({'kind': 'header', 'label': lab, 'text': bare, 'raw': raw})
                continue
            counts[norm_key(lab)] = counts.get(norm_key(lab), 0) + 1
            saw_label = True
            parsed.append({'kind': 'label', 'label': lab, 'text': said, 'time': time, 'raw': raw})
        else:
            parsed.append({'kind': 'text', 'text': line, 'time': time, 'raw': raw})

    def basic(k):
        return (counts.get(k, 0) >= 2 or _in(ROLE_WORDS, k) or bool(_RE_PR.search(k))
                or bool(_RE_SPEAKER_N.search(k)))
    strong = [k for k in js_keys(counts) if basic(k)]

    def accepted(lab):
        k = norm_key(lab)
        if basic(k):
            return True
        toks = k.split(' ')
        if len(toks) >= 2 and RE_BARE_NAME.search(squash(lab)) and any(ROLE_WORDS.get(o) for o in strong):
            return True
        for o in strong:
            ot = o.split(' ')
            if not _in(ROLE_WORDS, o) and (all(x in ot for x in toks) or all(x in toks for x in ot)):
                return True
        return False

    turns, cur, last_time = [], None, None
    for i, p in enumerate(parsed):
        if p['kind'] == 'time':
            last_time = p['time']
            continue
        if p['kind'] == 'header':
            roles[norm_key(p['text'])] = ROLE_WORDS.get(norm_key(p['label']))
            skipped.append({'line': i + 1, 'text': trim(p['raw']), 'reason': 'Says who is who; not speech'})
            continue
        t = trim(p['text'] or '')
        if p['kind'] == 'label' and accepted(p['label']):
            cur = {'speaker': p['label'], 'start': p['time'] if p['time'] is not None else last_time, 'parts': [t]}
            last_time = None
            turns.append(cur)
            continue
        whole = trim(p['raw']) if p['kind'] == 'label' else t
        if not whole:
            continue
        if cur and RE_SEPARATOR.search(whole):
            skipped.append({'line': i + 1, 'text': whole, 'reason': SEPARATOR_REASON})
            continue
        if RE_NOISE_LINE.search(whole):
            noise.append(whole)
            if cur:
                cur['parts'].append(whole)
            continue
        if not cur:
            skipped.append({'line': i + 1, 'text': whole, 'reason': 'Header line before the first speaker'})
            continue
        if RE_FOOTER.search(whole):
            skipped.append({'line': i + 1, 'text': whole, 'reason': _FOOTER_REASON})
            continue
        if _RE_HEADING.search(whole):
            skipped.append({'line': i + 1, 'text': whole, 'reason': 'A heading, not speech'})
            continue
        if RE_NOTE_CAPS.search(whole) and len(_RE_WSPLIT.split(whole)) >= 2 and not _RE_ENDS_PUNCT.search(whole):
            skipped.append({'line': i + 1, 'text': whole, 'reason': 'A note in capitals, not speech'})
            continue
        cur['parts'].append(whole)
    return join_parts(turns)


def parse_plain(text):
    paras = [squash(p) for p in _RE_BLANK_LINES.split(norm_newlines(text))]
    return [{'speaker': 'Unknown speaker', 'start': None, 'text': p} for p in paras if p]


TRANSCRIPT_COLS = [('speaker', ['speaker', 'speaker name', 'name', 'who', 'person']),
                   ('start', ['start', 'start time', 'time', 'timestamp', 'begin', 'in']),
                   ('text', ['text', 'transcript', 'utterance', 'content', 'words', 'caption'])]


def parse_csv_transcript(text, warnings):
    rows = parse_csv(text)
    if not rows:
        return []
    cols = guess_columns(rows[0], TRANSCRIPT_COLS)
    turns = []
    for i, r in enumerate(rows[1:]):
        txt = squash(_at(r, cols['text']) or '') if cols['text'] >= 0 else ''
        if not txt:
            warnings.append({'line': i + 2, 'text': js_slice(', '.join(r), 0, 80), 'reason': 'No text in this row'})
            continue
        turns.append({'speaker': (squash(_at(r, cols['speaker'])) or 'Unknown speaker') if cols['speaker'] >= 0
                      else 'Unknown speaker',
                      'start': parse_time(_at(r, cols['start']) or '') if cols['start'] >= 0 else None,
                      'text': txt})
    return turns


_RE_LEAD_WS = jsre(r'^\s+')
_RE_WEBVTT = re.compile('^WEBVTT')
_RE_SRT = jsre(r'^\d+\s*\r?\n\s*\d{1,2}:\d{2}:\d{2}[,.]\d{1,3}\s*-->')
# A cue timing at the start of any line (the m flag): captions with the header missing.
_RE_CUE_TIMING = re.compile('(?:^|(?<=[\n\r\u2028\u2029]))' + S + '*[0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?([.,])[0-9]{1,3}'
                            + S + '*-->')
_RE_CSV_NAME = jsre(r'\.(csv|tsv)$')


def detect_format(name, text):
    t = _RE_LEAD_WS.sub('', strip_bom(text), count=1)
    lower = js_string(name).lower() if name else ''
    if _RE_WEBVTT.search(t):
        return 'vtt'
    if _RE_SRT.search(t):
        return 'srt'
    cue = _RE_CUE_TIMING.search(t)
    if cue:
        return 'srt' if cue.group(1) == ',' else 'vtt'
    if _RE_CSV_NAME.search(lower):
        return 'csv'
    st = lab = time_only = 0
    for l in norm_newlines(t).split('\n'):
        if RE_SPEAKER_TIME.search(l):
            st += 1
        elif RE_TIME_ONLY.search(l):
            time_only += 1
        else:
            m = RE_LABEL.search(RE_TS_PREFIX.sub('', l, count=1))
            if m and label_ok(m.group(1)):
                lab += 1
    if st >= 2 and st >= lab:
        return 'speaker-time'
    if lab >= 2:
        return 'timestamped' if time_only >= 1 else 'labelled'
    return 'plain'


FORMAT_LABELS = {
    'vtt': 'WebVTT captions (Teams, Zoom, Meet)', 'srt': 'SubRip captions (.srt)',
    'speaker-time': 'Speaker and time headings (Otter, Teams Word)', 'labelled': 'Typed transcript with speaker labels',
    'timestamped': 'Speaker labels with time marks (Meet)', 'csv': 'Table of turns (CSV)',
    'plain': 'Plain text with no speaker labels', 'docx': 'Word document'}

_RE_THREE = re.compile('[a-z]{2,3}')
_RE_TITLE = jsre(r"(^|[\s\-'])([a-z\u00e0-\u024f])")


def merge_speakers(turns, decisions):
    """Speaker labels written several ways in one file are the same person:
    "Aisha" and "AISHA KARIM" join "Aisha Karim", "SE" joins "Sam Ellery"."""
    by_key, order = {}, []
    for t in turns:
        k = norm_key(t['speaker']) or 'unknown speaker'
        if k not in by_key:
            by_key[k] = {'key': k, 'labels': {}, 'turns': 0}
            order.append(k)
        labels = by_key[k]['labels']
        labels[t['speaker']] = labels.get(t['speaker'], 0) + 1
        by_key[k]['turns'] += 1
    target = {}
    for k in order:
        toks = k.split(' ')
        supers = []
        for o in order:
            if o == k:
                continue
            ot = o.split(' ')
            if all(x in ot for x in toks) and len(ot) > len(toks):
                supers.append(o)
            elif len(toks) == 1 and len(ot) == 1 and len(k) >= 3 and o.startswith(k):
                supers.append(o)
            elif (len(toks) == 1 and _RE_THREE.fullmatch(k) and len(ot) == len(k)
                  and ''.join(x[:1] for x in ot) == k):
                supers.append(o)
        if len(supers) == 1:
            target[k] = supers[0]

    def root(k):
        seen = set()
        while target.get(k) and k not in seen:
            seen.add(k)
            k = target[k]
        return k
    groups, gorder = {}, []
    for k in order:
        r = root(k)
        if r not in groups:
            groups[r] = {'key': r, 'members': []}
            gorder.append(r)
        groups[r]['members'].append(k)
    display = {}
    for r in gorder:
        labels, lorder = {}, []
        for k in groups[r]['members']:
            for l in js_keys(by_key[k]['labels']):
                if not labels.get(l):
                    labels[l] = 0
                    lorder.append(l)
                labels[l] += by_key[k]['labels'][l]

        def cmp(a, b):
            wa, wb = len(a.split(' ')), len(b.split(' '))
            if wa != wb:
                return wb - wa
            ca = 1 if a != a.upper() or jlen(a) < 4 else 0
            cb = 1 if b != b.upper() or jlen(b) < 4 else 0
            if ca != cb:
                return cb - ca
            if jlen(b) != jlen(a):
                return jlen(b) - jlen(a)
            return chain(labels[b] - labels[a], -1 if str_lt(a, b) else 1)
        names = sorted(lorder, key=cmp_key(cmp))
        top = names[0]
        if top == top.upper() and jlen(top) >= 4:
            tc = _RE_TITLE.sub(lambda m: m.group(1) + m.group(2).upper(), top.lower())
            if tc in names:
                names.remove(tc)
            names.insert(0, tc)
        display[r] = {'label': names[0], 'aliases': names[1:]}
        if len(names) > 1:
            decisions.append('Read ' + ' and '.join('\u201c' + n + '\u201d' for n in names[1:])
                             + ' as the same person as \u201c' + names[0] + '\u201d.')
    return {'root': root, 'display': display, 'order': gorder}


_RE_Q_END = jsre('\\?["\'\\u201d\\u2019)]*$')


def question_share(turns):
    if not turns:
        return 0
    n = sum(1 for t in turns if _RE_Q_END.search(trim(t['text'])) or '?' in js_slice(t['text'], -60))
    return n / len(turns)


_RE_INAUDIBLE = jsre(r'\[(?:inaudible|unclear|indistinct)[^\]]*\]', 'i')
_RE_CROSSTALK = jsre(r'\[(?:crosstalk|overlapping|talking over)[^\]]*\]', 'i')
_RE_DOCX_NAME = re.compile(r'\.docx\Z')
_RE_TEXT_NAME = re.compile(r'\.(txt|md|markdown|vtt|srt|csv|tsv)\Z')


def parse_transcript(name, data):
    """Read one transcript (text, or bytes for Word files) into turns,
    speakers with roles, and sentences."""
    warnings, skipped, noise, decisions, roles = [], [], [], [], {}
    fmt, encoding = None, 'utf-8'
    lower = js_string(name).lower() if name else ''
    if isinstance(data, (bytes, bytearray)):
        zipped = len(data) >= 4 and bytes(data[:4]) == b'PK\x03\x04' and not _RE_TEXT_NAME.search(lower)
        if _RE_DOCX_NAME.search(lower) or zipped:
            text = docx_text(data)
            fmt = 'docx'
        else:
            d = decode_bytes(data)
            text, encoding = d['text'], d['encoding']
    else:
        text = js_string(data)
    text = norm_newlines(strip_bom(text))
    sub_fmt = detect_format(name, text)
    if not fmt:
        fmt = sub_fmt
    if sub_fmt in ('vtt', 'srt'):
        raw = parse_cues(text, warnings)
    elif sub_fmt == 'speaker-time':
        raw = parse_speaker_time(text, skipped)
    elif sub_fmt in ('labelled', 'timestamped'):
        raw = parse_labelled(text, skipped, noise, roles)
    elif sub_fmt == 'csv':
        raw = parse_csv_transcript(text, warnings)
    else:
        raw = parse_plain(text)
    if sub_fmt == 'plain' and raw:
        warnings.append({'line': 0, 'text': '', 'reason': 'No speaker labels found, so the text is read as one unknown '
                         'speaker. Add "Name:" at the start of each turn to split it.'})
    if encoding == 'windows-1252':
        warnings.append({'line': 0, 'text': '', 'reason': 'Read as Windows-1252 text because it is not valid UTF-8. '
                         'Check curly quotes and accents.'})

    merged = merge_speakers(raw, decisions)
    spk, speakers = {}, []
    for i, r in enumerate(merged['order']):
        s = {'id': 's' + str(i + 1), 'label': merged['display'][r]['label'], 'aliases': merged['display'][r]['aliases'],
             'role': 'participant', 'words': 0, 'turns': 0}
        spk[r] = s
        speakers.append(s)
    turns = []
    for t in raw:
        s = spk[merged['root'](norm_key(t['speaker']) or 'unknown speaker')]
        if turns and turns[-1]['speaker'] == s['id']:
            turns[-1]['parts'].append(t['text'])
            continue
        turns.append({'speaker': s['id'], 'start': t['start'], 'parts': [t['text']]})
    for t in turns:
        t['text'] = squash(' '.join(t['parts']))
        del t['parts']
    # Roles: a header naming who is who wins, then a role word; otherwise
    # whoever asks the most questions.
    role_set = False
    for s in speakers:
        k = norm_key(s['label'])
        toks = k.split(' ')
        r = ROLE_WORDS.get(k)
        for nk in js_keys(roles):
            nt = nk.split(' ')
            if nk == k or all(x in nt for x in toks):
                r = roles[nk]
        if r:
            s['role'] = r
            if r == 'interviewer':
                role_set = True
    if not role_set and len(speakers) > 1:
        best, best_q = None, -1
        for s in speakers:
            ts = [t for t in turns if t['speaker'] == s['id']]
            q = question_share(ts)
            if len(ts) >= 2 and q > best_q + 1e-9:
                best, best_q = s, q
        if best and best_q >= 0.4:
            best['role'] = 'interviewer'
    sentences = []
    for ti, t in enumerate(turns):
        ss = split_sentences(t['text'])
        t['s0'] = len(sentences)
        t['n'] = len(ss)
        sentences.extend({'turn': ti, 'text': s} for s in ss)
        sp = next(x for x in speakers if x['id'] == t['speaker'])
        sp['words'] += word_count(t['text'])
        sp['turns'] += 1
    times = [t['start'] for t in turns if t['start'] is not None]
    if not turns:
        warnings.append({'line': 0, 'text': '', 'reason': 'No speech found in this file.'})
    return {
        'file': name, 'format': fmt, 'reader': sub_fmt, 'formatLabel': FORMAT_LABELS.get(fmt) or FORMAT_LABELS.get(sub_fmt),
        'speakers': speakers, 'turns': turns, 'sentences': sentences, 'warnings': warnings, 'skipped': skipped,
        'decisions': decisions,
        'noise': {'inaudible': len(_RE_INAUDIBLE.findall(text)), 'crosstalk': len(_RE_CROSSTALK.findall(text)),
                  'lines': len(noise)},
        'lastTime': js_max(times) if times else None, 'words': word_count(' '.join(t['text'] for t in turns))}


# ----------------------------------------------------------------------
# Projects
# ----------------------------------------------------------------------
PALETTE = ['yellow', 'pink', 'blue', 'green', 'violet', 'lime', 'aqua', 'rose']


def new_project(name=None):
    return {'app': APP, 'version': VERSION, 'name': name or 'Untitled study', 'transcripts': [],
            'codebook': {'themes': [], 'codes': []}, 'segments': [], 'redactions': [], 'attributes': {'names': []},
            'notes': {}, 'rejected': {}, 'done': {}, 'second': None, 'guide': [],
            'settings': {'anonymise': True, 'base': 4, 'run': 2, 'threshold': 0.05, 'unit': 'participant',
                         'attribution': 'pid'}, 'log': []}


def speaker_of(t, sid):
    for s in t['speakers']:
        if s['id'] == sid:
            return s
    return None


def main_participant(t):
    ps = sorted((s for s in t['speakers'] if s.get('role') == 'participant'), key=cmp_key(lambda a, b: b['words'] - a['words']))
    return ps[0] if ps else None


def transcript_by_id(p, tid):
    for t in p['transcripts']:
        if t['id'] == tid:
            return t
    return None


def is_participant_sentence(t, si):
    sp = speaker_of(t, t['turns'][t['sentences'][si]['turn']]['speaker'])
    return bool(sp) and sp.get('role') == 'participant'


_RE_NUMBER_NAME = jsre(r'(?:^|[^a-z])(?:interview|participant|int|p)[\s_\-#]*0*(\d{1,3})(?![0-9])', 'i')


def number_from_name(name):
    m = _RE_NUMBER_NAME.search(js_string(name) if name else '')
    return int(m.group(1)) if m else None


def apply_known_interviewers(p):
    """Someone who interviews in one transcript (whether read that way or set
    by hand) is the interviewer wherever they appear. Each label counts the
    transcripts it interviews in; in a transcript, the speaker matching the
    highest count becomes the interviewer (on a tie, one already read as the
    interviewer is kept) and other non-role-word interviewers become participants."""
    keys = {}
    for t in p['transcripts']:
        for s in t['speakers']:
            if s.get('role') == 'interviewer':
                k = norm_key(s['label'])
                keys[k] = keys.get(k, 0) + 1
    lst = [k for k in js_keys(keys) if ROLE_WORDS.get(k) != 'interviewer']

    def weight(s):
        k = norm_key(s['label'])
        toks = k.split(' ')
        w = 0
        for o in lst:
            if o == k or all(x in o.split(' ') for x in toks):
                w = max(w, keys[o])
        return w
    for t in p['transcripts']:
        if any(s.get('fixed') for s in t['speakers']):
            continue
        best, bw = None, 0
        for s in t['speakers']:
            w = weight(s)
            if w > bw or (w == bw and w > 0 and s.get('role') == 'interviewer' and best
                          and best.get('role') != 'interviewer'):
                best, bw = s, w
        if not best:
            continue
        for s in t['speakers']:
            if s is best:
                s['role'] = 'interviewer'
            elif not ROLE_WORDS.get(norm_key(s['label'])) and s.get('role') == 'interviewer':
                s['role'] = 'participant'


def assign_pids(p):
    """P01, P02 ... taken from the file name where it gives a unique number."""
    taken, n, nums, num_of = {}, len(p['transcripts']), {}, {}
    for t in p['transcripts']:
        k = number_from_name(t['file'])
        if k and k <= 999:
            nums[k] = nums.get(k, 0) + 1
    for t in p['transcripts']:
        if t.get('pidFixed'):
            taken[to_num(t['pid'][1:])] = True
            continue
        k = number_from_name(t['file'])
        num_of[id(t)] = k if k and nums.get(k) == 1 and not taken.get(k) else None
        if num_of[id(t)]:
            taken[k] = True
    nxt = 1
    for t in p['transcripts']:
        if t.get('pidFixed'):
            continue
        k = num_of[id(t)]
        if not k:
            while taken.get(nxt):
                nxt += 1
            k = nxt
            taken[k] = True
        t['pid'] = 'P' + ('0' if k < 10 else '') + str(k)
    if n >= 100:
        for t in p['transcripts']:
            if not t.get('pidFixed'):
                t['pid'] = 'P' + ('00' + num_str(to_num(t['pid'][1:])))[-3:]
    p['transcripts'].sort(key=cmp_key(lambda a, b: sign(sub(to_num(a['pid'][1:]), to_num(b['pid'][1:])))))


def refresh_transcript_names(p):
    for t in p['transcripts']:
        m = main_participant(t)
        t['name'] = m['label'] if m else t['file']


def refresh_identifiers(p):
    """Look for names and identifiers across the whole study again."""
    p['redactions'] = merge_redactions(p['redactions'], find_identifiers(p))


_RE_CONTROL = re.compile('[\x00-\x08\x0e-\x1f\x7f\ufffd]')
_RE_PDF = re.compile(r'^%PDF')
_RE_PICTURE = re.compile('^[\u0089\u2030\ufffd]PNG|^\u00ff\u00d8\u00ff|^\ufffd\ufffd\ufffd|^GIF8')
_RE_DOCX_NAME = re.compile(r'\.docx\Z', re.I)


def file_problem(name, data):
    """Why a file cannot be a transcript, or '' if it may be one: pictures and
    PDFs renamed to .txt or .docx, and empty files. data is text or bytes."""
    raw = data if isinstance(data, (bytes, bytearray)) else None
    head = raw[:8].decode('latin-1') if raw is not None else js_slice(js_string(data) if data else '', 0, 8)
    if _RE_PDF.search(head):
        return ('This is a PDF, whatever its name says. Save it as Word (.docx) or plain text (.txt) from your PDF '
                'reader, or copy the text and use Paste a transcript.')
    if _RE_PICTURE.search(head):
        return 'This is a picture, not text. Transcripts need to be text: .vtt, .srt, .txt, .md, .docx or .csv.'
    if _RE_DOCX_NAME.search(js_string(name) if name else ''):
        return ('This is not a Word file inside, whatever its name says. Open it and save it again as .docx or plain '
                'text.' if raw and not head.startswith('PK') else '')
    text = decode_bytes(raw)['text'] if raw is not None else (js_string(data) if data else '')
    if not trim(text):
        return 'The file is empty.'
    h = js_slice(text, 0, 4000)
    if len(_RE_CONTROL.findall(h)) * 20 > jlen(h):
        return 'It is not a text file (it may be a picture, a PDF or a damaged file).'
    return ''


def add_transcript(p, name, data, opts=None):
    """Read a transcript into the project. Ids are never reused (p['seq'] is
    the highest so far), so notes about a removed transcript cannot attach to
    a new one. When adding many at once, pass {'defer': True} and call
    refresh_identifiers once at the end. A file that cannot be a transcript,
    or has no speech in it, is refused with the reason (ValueError)."""
    problem = file_problem(name, data)
    if problem:
        raise ValueError(problem)
    t = parse_transcript(name, data)
    if not t['turns'] and not t['skipped']:
        raise ValueError('No speech found in this file, so it was not added.')
    top = p.get('seq') or 0
    for x in p['transcripts']:
        k = to_num(js_string(x['id'])[1:])
        if k == k and k > top:
            top = k
    p['seq'] = top + 1
    t['id'] = 't' + num_str(p['seq'])
    t['attrs'] = {}
    p['transcripts'].append(t)
    apply_known_interviewers(p)
    assign_pids(p)
    refresh_transcript_names(p)
    if not (opts and opts.get('defer')):
        refresh_identifiers(p)
    return t


def remove_transcript(p, tid):
    p['transcripts'] = [t for t in p['transcripts'] if t['id'] != tid]
    p['segments'] = [s for s in p['segments'] if s['tid'] != tid]
    p['done'].pop(tid, None)
    if isinstance(p.get('guideMap'), dict):
        p['guideMap'].pop(tid, None)
    for k in [k for k in p['notes'] if k.split('|')[0] == tid]:
        del p['notes'][k]
    for k in [k for k in p['rejected'] if k.split(':')[0] == tid]:
        del p['rejected'][k]
    if p.get('second'):
        for it in p['second']['items']:
            if it.get('tid') == tid:
                it['tid'] = None
                it['status'] = 'missing'
        compare_second(p)


def set_speaker_role(p, tid, sid, role):
    t = transcript_by_id(p, tid)
    s = t and speaker_of(t, sid)
    if not s:
        return
    s['role'] = role
    s['fixed'] = True
    refresh_transcript_names(p)


# ----------------------------------------------------------------------
# Codebook
# ----------------------------------------------------------------------
CODEBOOK_COLS = [
    ('code', ['code', 'code name', 'codes', 'name', 'label', 'sub theme', 'subtheme', 'node', 'tag', 'nodes', 'tags',
              'labels', 'names', 'sub themes', 'subthemes']),
    ('theme', ['theme', 'category', 'parent', 'group', 'parent code', 'main theme', 'family', 'area', 'domain',
               'parent theme', 'overarching theme', 'cluster']),
    ('definition', ['definition', 'description', 'meaning', 'what it means', 'explanation', 'what we mean',
                    'what this means', 'what it covers', 'scope']),
    # Exclude comes before include, so "Do not use when" is never taken for "Use when".
    ('exclude', ['exclude when', 'exclude', 'exclusion', 'exclusion criteria', 'when not to use', 'do not use when',
                 'do not use', 'dont use when', 'not when']),
    ('include', ['include when', 'include', 'inclusion', 'inclusion criteria', 'when to use', 'use when', 'use it when',
                 'use for']),
    ('keywords', ['keywords', 'key words', 'terms', 'search terms', 'cue words', 'examples', 'example words',
                  'trigger words', 'triggers', 'indicators', 'signal words']),
    ('colour', ['colour', 'color', 'highlighter'])]
_RE_LIST_SPLIT = jsre(r'[;|\n]|,(?=\s)')


def split_list(s):
    return [x for x in (squash(v) for v in _RE_LIST_SPLIT.split(js_string(s) if s else '')) if x]


def _col(r, cols, name):
    return squash(_at(r, cols[name]) or '') if cols[name] >= 0 else ''


def codebook_from_rows(rows, warnings):
    cb = {'themes': [], 'codes': []}
    if not rows:
        return cb
    cols = guess_columns(rows[0], CODEBOOK_COLS)
    if cols['code'] < 0:
        warnings.append({'line': 1, 'text': ', '.join(rows[0]),
                         'reason': 'No column that looks like code names (Code, Name or Label).'})
        return cb
    used = {cols[f] for f, _ in CODEBOOK_COLS if cols[f] >= 0}
    ignored = [squash(h) for i, h in enumerate(rows[0]) if i not in used and squash(h)]
    if ignored:
        one = len(ignored) == 1
        warnings.append({'line': 1, 'text': ', '.join(ignored),
                         'reason': ('This column was' if one else 'These columns were') + ' not used. Rename to Theme, '
                         'Code, Definition, Include when, Exclude when or Keywords to bring ' + ('it' if one else 'them')
                         + ' in.'})
    theme_ids, code_ids, by_name, seen = {}, {}, {}, {}

    def theme(name, colour):
        n = squash(name) or 'Ungrouped'
        k = norm_key(n)
        if by_name.get(k):
            return by_name[k]
        th = {'id': unique_id('th-' + slug(n), theme_ids), 'name': n,
              'colour': colour if colour in PALETTE else PALETTE[len(cb['themes']) % len(PALETTE)]}
        by_name[k] = th
        cb['themes'].append(th)
        return th
    for i, r in enumerate(rows[1:]):
        name = squash(_at(r, cols['code']) or '')
        tname = _col(r, cols, 'theme')
        if not name:
            if any(trim(x) for x in r):
                warnings.append({'line': i + 2, 'text': js_slice(', '.join(r), 0, 80), 'reason': 'No code name in this row'})
            continue
        if not tname and ' > ' in name:
            parts = name.split(' > ')
            tname = squash(parts[0])
            name = squash(' > '.join(parts[1:]))
        colour = norm_key(_at(r, cols['colour']) or '') if cols['colour'] >= 0 else ''
        th = theme(tname, colour)
        k = norm_key(name)
        if seen.get(k):
            warnings.append({'line': i + 2, 'text': name, 'reason': 'This code appears twice; the second row was skipped'})
            continue
        seen[k] = True
        cb['codes'].append({'id': unique_id('c-' + slug(name), code_ids), 'name': name, 'theme': th['id'],
                            'definition': _col(r, cols, 'definition'), 'include': _col(r, cols, 'include'),
                            'exclude': _col(r, cols, 'exclude'),
                            'keywords': split_list(_at(r, cols['keywords'])) if cols['keywords'] >= 0 else []})
    return cb


_RE_LEADING_BLANK = jsre(r'^\s*\n')
_RE_TRAILING_WS = jsre(r'\s+$')
_RE_DELIM = re.compile('[,;\t]')
_RE_HEADER_WORD = jsre(r'\b(codes?|themes?|names?|labels?|categor(y|ies)|definitions?|descriptions?|nodes?|tags?|'
                       r'groups?|parents?|sub ?themes?|keywords?)\b')
_RE_CODES_HEADER = jsre(r'^(codes?|code names?)$')
_RE_INDENTED = jsre(r'^(\s{2,}|\t|\s*[-*\u2022+]\s|\s*\d+[.)]\s)')
_RE_MD_HEADING = jsre(r'^\s*#{1,6}\s')
_RE_LIST_MARK = jsre(r'^\s*(?:[-*\u2022+#]+|\d+[.)])\s*')


def parse_codebook(text):
    """A codebook from a CSV (when the first line has a delimiter and either a
    header word or every line has a delimiter), or a pasted list: theme lines with indented, bulleted or numbered
    codes under them, "## Theme" headings, "Theme:" lines or "Theme > Code"."""
    warnings = []
    t = _RE_TRAILING_WS.sub('', _RE_LEADING_BLANK.sub('', norm_newlines(strip_bom(text)), count=1), count=1)
    first = t.split('\n')[0]
    head = norm_key(first)
    table = [l for l in t.split('\n') if trim(l)]
    if _RE_DELIM.search(first) and (_RE_HEADER_WORD.search(head)
                                    or (len(table) >= 2 and all(_RE_DELIM.search(l) for l in table))):
        rows = parse_csv(t)
    else:
        rows = [['Theme', 'Code']]
        lines = [l for l in t.split('\n') if trim(l)]
        if _RE_CODES_HEADER.search(head):
            lines = lines[1:]
        theme_name = ''
        for i, l in enumerate(lines):
            indented = _RE_INDENTED.search(l)
            heading = _RE_MD_HEADING.search(l)
            name = squash(_RE_LIST_MARK.sub('', l, count=1))
            next_indented = i + 1 < len(lines) and _RE_INDENTED.search(lines[i + 1])
            if ' > ' in name:
                parts = name.split(' > ')
                rows.append([parts[0], ' > '.join(parts[1:])])
            elif heading or (not indented and name.endswith(':')) or (not indented and next_indented):
                theme_name = name[:-1] if name.endswith(':') else name
            else:
                rows.append([theme_name, name])
    return {'codebook': codebook_from_rows(rows, warnings), 'warnings': warnings}


def theme_by_id(p, tid):
    for t in p['codebook']['themes']:
        if t['id'] == tid:
            return t
    return None


def code_by_id(p, cid):
    for c in p['codebook']['codes']:
        if c['id'] == cid:
            return c
    return None


def merge_codebook(p, cb):
    """Add themes and codes by name; keep existing ones. Returns codes added."""
    t_by_name, c_by_name, t_ids, c_ids, added, mp = {}, {}, {}, {}, 0, {}
    for t in p['codebook']['themes']:
        t_by_name[norm_key(t['name'])] = t
        t_ids[t['id']] = True
    for c in p['codebook']['codes']:
        c_by_name[norm_key(c['name'])] = c
        c_ids[c['id']] = True
    for t in cb['themes']:
        ex = t_by_name.get(norm_key(t['name']))
        if ex:
            mp[t['id']] = ex['id']
            continue
        nt = {'id': unique_id(t['id'], t_ids), 'name': t['name'], 'colour': t['colour']}
        p['codebook']['themes'].append(nt)
        t_by_name[norm_key(t['name'])] = nt
        mp[t['id']] = nt['id']
    for c in cb['codes']:
        ex = c_by_name.get(norm_key(c['name']))
        if ex:
            for f in ('definition', 'include', 'exclude'):
                if not ex.get(f) and c.get(f):
                    ex[f] = c[f]
            if not ex['keywords']:
                ex['keywords'] = list(c['keywords'])
            continue
        nc = {'id': unique_id(c['id'], c_ids), 'name': c['name'], 'theme': mp.get(c.get('theme')),
              'definition': c['definition'], 'include': c['include'], 'exclude': c['exclude'],
              'keywords': list(c['keywords'])}
        if nc['theme'] is None:
            del nc['theme']
        p['codebook']['codes'].append(nc)
        c_by_name[norm_key(c['name'])] = nc
        added += 1
    return added


def add_theme(p, name):
    ids = {t['id']: True for t in p['codebook']['themes']}
    th = {'id': unique_id('th-' + slug(name), ids), 'name': squash(name) or 'New theme',
          'colour': PALETTE[len(p['codebook']['themes']) % len(PALETTE)]}
    p['codebook']['themes'].append(th)
    return th


def add_code(p, name, theme_id=None):
    ids = {c['id']: True for c in p['codebook']['codes']}
    if not theme_id:
        theme_id = (p['codebook']['themes'][0] if p['codebook']['themes'] else add_theme(p, 'Ungrouped'))['id']
    c = {'id': unique_id('c-' + slug(name), ids), 'name': squash(name) or 'New code', 'theme': theme_id,
         'definition': '', 'include': '', 'exclude': '', 'keywords': []}
    p['codebook']['codes'].append(c)
    return c


def merge_codes(p, from_id, into_id):
    if from_id == into_id:
        return
    for s in p['segments']:
        if s['code'] == from_id:
            s['code'] = into_id
    into, frm = code_by_id(p, into_id), code_by_id(p, from_id)
    if into and frm:
        for k in frm['keywords']:
            if k not in into['keywords']:
                into['keywords'].append(k)
    p['codebook']['codes'] = [c for c in p['codebook']['codes'] if c['id'] != from_id]
    normalise_segments(p)
    if p.get('second'):
        for k in js_keys(p['second']['codeMap']):
            if p['second']['codeMap'][k] == from_id:
                p['second']['codeMap'][k] = into_id


def delete_code(p, cid):
    p['segments'] = [s for s in p['segments'] if s['code'] != cid]
    p['codebook']['codes'] = [c for c in p['codebook']['codes'] if c['id'] != cid]
    if p.get('second'):
        for k in js_keys(p['second']['codeMap']):
            if p['second']['codeMap'][k] == cid:
                p['second']['codeMap'][k] = None


def delete_theme(p, tid):
    if len(p['codebook']['themes']) < 2:
        return False
    other = [t for t in p['codebook']['themes'] if t['id'] != tid][0]
    for c in p['codebook']['codes']:
        if c.get('theme') == tid:
            c['theme'] = other['id']
    p['codebook']['themes'] = [t for t in p['codebook']['themes'] if t['id'] != tid]
    return True


# ----------------------------------------------------------------------
# Coding
# ----------------------------------------------------------------------
def normalise_segments(p):
    """Join overlapping or touching segments of the same code; keep memos and stars."""
    groups = {}
    for s in p['segments']:
        groups.setdefault(js_string(s['tid']) + '|' + js_string(s['code']), []).append(s)
    out = []
    for k in js_keys(groups):
        lst = sorted(groups[k], key=cmp_key(lambda a, b: sign(chain(a['from'] - b['from'], a['to'] - b['to']))))
        cur = None
        for s in lst:
            if cur and s['from'] <= cur['to'] + 1:
                cur['to'] = max(cur['to'], s['to'])
                if s.get('memo') and cur['memo'] != s['memo'] and s['memo'] not in cur['memo'].split(' / '):
                    cur['memo'] = cur['memo'] + ' / ' + s['memo'] if cur['memo'] else s['memo']
                cur['star'] = cur['star'] or s.get('star')
                if cur['origin'] != s.get('origin'):
                    cur['origin'] = 'me' if cur['origin'] == 'me' or s.get('origin') == 'me' else cur['origin']
            else:
                cur = {'tid': s['tid'], 'from': s['from'], 'to': s['to'], 'code': s['code'], 'memo': s.get('memo') or '',
                       'star': bool(s.get('star')), 'origin': s.get('origin') or 'me'}
                out.append(cur)
    order = {t['id']: i for i, t in enumerate(p['transcripts'])}
    corder = {}
    for i, c in enumerate(p['codebook']['codes']):
        corder[c['id']] = i
    out.sort(key=cmp_key(lambda a, b: sign(chain(sub(order.get(a['tid']), order.get(b['tid'])), a['from'] - b['from'],
                                                 sub(corder.get(a['code']), corder.get(b['code'])), a['to'] - b['to']))))
    p['segments'] = out


def add_coding(p, tid, frm, to, code, origin=None, memo=None):
    if frm > to:
        frm, to = to, frm
    p['segments'].append({'tid': tid, 'from': frm, 'to': to, 'code': code, 'memo': memo or '', 'star': False,
                          'origin': origin or 'me'})
    normalise_segments(p)


def remove_coding(p, tid, frm, to, code):
    if frm > to:
        frm, to = to, frm
    out = []
    for s in p['segments']:
        if s['tid'] != tid or s['code'] != code or s['to'] < frm or s['from'] > to:
            out.append(s)
            continue
        if s['from'] < frm:
            out.append({'tid': tid, 'from': s['from'], 'to': frm - 1, 'code': code, 'memo': s.get('memo'),
                        'star': s.get('star'), 'origin': s.get('origin')})
        if s['to'] > to:
            out.append({'tid': tid, 'from': to + 1, 'to': s['to'], 'code': code, 'memo': s.get('memo'),
                        'star': s.get('star'), 'origin': s.get('origin')})
    p['segments'] = out
    normalise_segments(p)


def sentence_index(p):
    idx = {}
    for i, s in enumerate(p['segments']):
        for k in range(s['from'], s['to'] + 1):
            idx.setdefault(s['tid'] + ':' + str(k), []).append(i)
    return idx


def segment_text(p, s, anon=False):
    t = transcript_by_id(p, s['tid'])
    if not t:
        return ''
    n = len(t['sentences'])
    txt = ' '.join(t['sentences'][k]['text'] for k in range(s['from'], s['to'] + 1) if 0 <= k < n)
    return redact(p, txt) if anon else txt


# ----------------------------------------------------------------------
# Stems and code suggestions
# ----------------------------------------------------------------------
STOP = dict.fromkeys(('the a an and or of to in on for with it is was be by at as that this from no not nobody could '
                      'can after before about its their our we they you i are were has have had did do does so but if '
                      'then than there which who what when how all any into out up down over just very really one'
                      ).split(), 1)
SUFFIXES = ['ements', 'ement', 'ations', 'ation', 'ments', 'ment', 'ings', 'ing', 'ship', 'ies', 'ied', 'ers', 'er',
            'ed', 'es', 'ly', 's', 'e']
_RE_APOS = re.compile("[\u2019']")
_RE_POSS = re.compile(r"'s\Z")
_RE_NOT_ALNUM = re.compile('[^a-z0-9]')
_RE_QUOTES_LR = re.compile('[\u2019\u2018]')
_RE_TOKEN_SPLIT = re.compile("[^a-z0-9']+")
_RE_EDGE_APOS = re.compile(r"^'+|'+\Z")


@functools.lru_cache(maxsize=65536)
def stem(w):
    """A light suffix stripper (two passes) so "measuring" meets "measure"."""
    s = _RE_NOT_ALNUM.sub('', _RE_POSS.sub('', _RE_APOS.sub("'", w.lower()), count=1))
    for _ in range(2):
        for suf in SUFFIXES:
            if len(s) - len(suf) >= 3 and s.endswith(suf):
                s = s[:-len(suf)] + ('y' if suf in ('ies', 'ied') else '')
                break
    return s


def tokens(s):
    t = _RE_QUOTES_LR.sub("'", (js_string(s) if s else '').lower())
    return [w for w in (_RE_EDGE_APOS.sub('', x) for x in _RE_TOKEN_SPLIT.split(t)) if w]


def stems(s, keep_stop=False):
    return [x for x in (stem(w) for w in tokens(s) if keep_stop or not _in(STOP, w)) if x]


def keyword_stems(code):
    out = []
    for k in code['keywords']:
        seq = [x for x in (stem(w) for w in tokens(k)) if x]
        if seq:
            out.append({'term': k, 'seq': seq})
    return out


def contains_seq(hay, seq):
    return find_seq(hay, seq, 0) >= 0


def suggestions(p, tid=None):
    """For each participant sentence nobody has coded, the code whose keywords
    it matches most (ties go to the code listed first)."""
    idx, out = sentence_index(p), []
    kws = [{'code': c, 'kws': keyword_stems(c)} for c in p['codebook']['codes']]
    for t in p['transcripts']:
        if tid and t['id'] != tid:
            continue
        for si, s in enumerate(t['sentences']):
            if not is_participant_sentence(t, si) or idx.get(t['id'] + ':' + str(si)):
                continue
            hay = [stem(w) for w in tokens(s['text'])]
            hits = []
            for ci, k in enumerate(kws):
                if p['rejected'].get(t['id'] + ':' + str(si) + ':' + k['code']['id']):
                    continue
                terms = [kw['term'] for kw in k['kws'] if contains_seq(hay, kw['seq'])]
                if terms:
                    hits.append({'tid': t['id'], 's': si, 'code': k['code']['id'], 'terms': terms, 'order': ci})
            hits.sort(key=cmp_key(lambda a, b: chain(len(b['terms']) - len(a['terms']), a['order'] - b['order'])))
            for h in hits[:1]:
                del h['order']
                out.append(h)
    return out


def accept_suggestion(p, tid, s, code):
    add_coding(p, tid, s, s, code, 'suggested')


def reject_suggestion(p, tid, s, code):
    p['rejected'][tid + ':' + str(s) + ':' + code] = True


# ----------------------------------------------------------------------
# Anonymising
# ----------------------------------------------------------------------
COMMON_CAPS = dict.fromkeys((
    'I Im Ive Id AI IT HR UK US EU NHS OK Monday Tuesday Wednesday Thursday Friday Saturday Sunday January February '
    'March April May June July August September October November December '
    'Christmas Easter English British Europe European London England Scotland Wales Britain The A An And But So Yes No '
    'Yeah Well Also Only Then That This There They We You He She It Our My Mr Mrs Ms Dr '
    'Head Director Manager Operations Finance Officer Chief Lead Team Board Group Council Committee Department Service '
    'Services Customer Digital Innovation Transformation Practice Partner Partners '
    'Excel Word Teams Zoom Google Microsoft ChatGPT Copilot Gemini Python SQL CRM API GDPR DPIA COVID Sure Thanks '
    'Thank Okay Right Honestly Actually Basically Absolutely Definitely Obviously '
    'Not Nobody Everyone Everything Some Most Which What Who Why How When Where Mixed Lots Quite Of For In On At To With '
    'From Me Him Her Them Us Exec').split(' '), 1)
# Surnames that are also everyday words ("Price, mostly"): found but left
# unticked, so the text keeps its meaning unless you tick them. First names
# are still hidden, matched with their capital letter.
ORDINARY_NAMES = frozenset((
    'Price Young King Brown Green White Black Wood Woods Hill Hall Bell Rich Long Little Bird Cook Baker Hope Field Ford '
    'Lane Page Banks Hunt Gold Stone Marsh Sharp Swift Strong Wise Gray Grey Best Good Love Day Knight Church Chase Rice '
    'Fish Lamb Bush Moss Reed Rush Brook Glass Steel Cross Story Major Power Ward Porter Turner Small Lord Bond Wall Parks '
    'Street Cotton Hart Burns Hay Bloom Bright Sweet Noble Shepherd Summer Winter Spring Sterling Cash Rock Moon Lake '
    'Brooks Hood Mason Carter Archer Butler Fisher Head Back Case Free Hand Holder').split(' '))
ORG_SUFFIX = jsre(r'^(Ltd|Limited|plc|PLC|LLP|Inc|Group|Mutual|Council|Bank|Housing|Retail|Freight|Logistics|Components|'
                  r'Solicitors|Confectioners|University|College|School|Trust|Partners|Corporation|Associates|Agency|'
                  r'Foundation|Hospital|Society|Insurance|Holdings|Consulting|Systems|Labs|Studio|Studios|Media|Energy|'
                  r'Foods|Pharma|Capital|Partnership|Association|Club|Union|Company|Co)$')
_RE_PR_LABEL = jsre(r'^(p|r)\d+$', 'i')
_RE_SPEAKER_LABEL = jsre(r'^(speaker|participant|respondent|interviewee) \d+$', 'i')
# O'Brien, McDonald, Anne-Marie, Jo: a capital, then at least one lower-case letter somewhere.
_RE_NAME_PART = jsre(r"^[A-Z\u00c0-\u00de][A-Za-z\u00e0-\u024f'\u2019\-]*[a-z\u00e0-\u024f][A-Za-z\u00e0-\u024f'\u2019\-]*$")
_RE_EMAIL = jsre(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}')
_RE_PHONE = jsre(r'(?:\+44\s?\(?0?\)?\s?|\b0)\d{2,4}[\s\-]?\d{3,4}[\s\-]?\d{3,4}\b')
_RE_LINK = jsre(r'\bhttps?:\/\/[^\s)]+|\bwww\.[^\s)]+')
_RE_LINK_END = re.compile(r'[.,]\Z')
_RE_POSTCODE = jsre(r'\b[A-Z]{1,2}\d[A-Z\d]?\s?\d[A-Z]{2}\b')
_RE_ORG_CUE = jsre(r"\b(?:[Aa]t|[Ff]or|[Ww]ith|[Jj]oined|[Ff]rom|[Cc]alled)\s+((?:[A-Z][A-Za-z'\-]+)"
                   r"(?:\s+(?:&|and)\s+[A-Z][A-Za-z'\-]+|\s+[A-Z][A-Za-z'\-]+){0,3})")
_RE_NAME_CUE = jsre(r'\b(?:colleague|manager|boss|partner|partners|director|called|named|CEO|CFO|MD|chair|chairman|'
                    r'supervisor|deputy)\s*,?\s+([A-Z][a-z]{2,})\b')
_RE_AND_JOIN = jsre(r'\s(?:&|and)\s')
_RE_FIRST_WORD = jsre(r'\s')
_RE_FIRST_WORD_COMMA = jsre(r'[\s,]')


def is_generic_label(lab):
    """A speaker label that names nobody: a role word, P3, R12, Speaker 2."""
    return bool(lab == 'Unknown speaker' or _in(ROLE_WORDS, norm_key(lab)) or _RE_PR_LABEL.search(lab)
                or _RE_SPEAKER_LABEL.search(lab))


def find_identifiers(p):
    """Names, organisations and contact details that could identify someone:
    speaker names (and their parts), e-mail addresses, phone numbers, web
    addresses, postcodes, organisations after "at", "for" or "joined", and
    names after "manager". Nothing under two characters is listed."""
    found, order = {}, []

    def add(text, kind, replacement, on, reason):
        key = red_key({'text': text, 'kind': kind})
        if not text or jlen(text) < 2 or key in found:
            return
        found[key] = {'text': text, 'kind': kind, 'replacement': replacement, 'on': on, 'reason': reason, 'count': 0}
        order.append(key)
    for t in p['transcripts']:
        for s in t['speakers']:
            lab = s['label']
            if is_generic_label(lab):
                continue
            rep = speaker_name(p, t, s['id'], True)
            title = _RE_TITLE.sub(lambda m: m.group(1) + m.group(2).upper(), lab)  # "jo fry" is also "Jo Fry"
            for l in [lab] + list(s.get('aliases') or []) + ([title] if title != lab else []):
                add(l, 'speaker', rep, True, 'Speaker name')
            for pi, part in enumerate(_RE_WSPLIT.split(title)):
                if jlen(part) >= 2 and _RE_NAME_PART.search(part) and not _in(COMMON_CAPS, part):
                    if pi > 0 and part in ORDINARY_NAMES:
                        add(part, 'speaker', rep, False, 'Part of a speaker name, but also an everyday word (\u201c'
                            + part.lower() + '\u201d): tick it only if it always means the person')
                    else:
                        add(part, 'speaker', rep, True, 'Part of a speaker name')
    for t in p['transcripts']:
        for turn in t['turns']:
            txt = turn['text']
            for m in _RE_EMAIL.finditer(txt):
                add(m.group(0), 'email', '[email]', True, 'E-mail address')
            for m in _RE_PHONE.finditer(txt):
                add(m.group(0), 'phone', '[phone]', True, 'Phone number')
            for m in _RE_LINK.finditer(txt):
                add(_RE_LINK_END.sub('', m.group(0), count=1), 'link', '[link]', True, 'Web address')
            for m in _RE_POSTCODE.finditer(txt):
                add(m.group(0), 'postcode', '[postcode]', True, 'Postcode')
            for m in _RE_ORG_CUE.finditer(txt):
                org = trim(m.group(1))
                parts = [w for w in _RE_WSPLIT.split(org) if w != '&' and w != 'and']
                last = parts[-1]
                multi = len(parts) >= 2 and not all(_in(COMMON_CAPS, w) for w in parts)
                if (ORG_SUFFIX.search(last) and not _in(COMMON_CAPS, parts[0])) or (multi and _RE_AND_JOIN.search(org)):
                    add(org, 'organisation', '[organisation]', True,
                        'Organisation after \u201c' + _RE_FIRST_WORD.split(m.group(0))[0] + '\u201d')
            for m in _RE_NAME_CUE.finditer(txt):
                if not _in(COMMON_CAPS, m.group(1)):
                    add(m.group(1), 'name', '[colleague]', True,
                        'A name after \u201c' + _RE_FIRST_WORD_COMMA.split(m.group(0))[0] + '\u201d')
    # Count how often each appears.
    alltext = '\n'.join('\n'.join(x['text'] for x in t['turns']) for t in p['transcripts'])
    lst = [found[k] for k in order]
    for e in lst:
        e['count'] = count_occurrences(alltext, e['text'], not case_sensitive(e))
    return [e for e in lst if e['count'] > 0 or e['kind'] == 'speaker']


def case_sensitive(e):
    """Names are matched as written (and in capitals), so "Will" the person is
    hidden but "I will check" is left alone; addresses, numbers and your own
    additions ignore case."""
    return e.get('kind') not in ('email', 'link', 'postcode', 'phone', 'custom')


def count_occurrences(text, needle, ci=False):
    """Whole-word occurrences of a phrase: as written and in capitals, or in
    any case when ci is true (as JavaScript's i flag compares letters)."""
    if ci:
        body = js_ci_pattern(needle)
    else:
        if needle not in text and needle.upper() not in text:
            return 0  # a quick answer for names never mentioned
        body = re.escape(needle)
        if needle.upper() != needle:
            body += '|' + re.escape(needle.upper())
    rx = re.compile('(?<![A-Za-z0-9])(?:' + body + ')(?![A-Za-z0-9])')
    return len(rx.findall(text))


def red_key(e):
    """Names are told apart by how they are written; addresses and phrases are not."""
    return '=' + e['text'] if case_sensitive(e) else '~' + e['text'].lower()


def ci_pattern(t):
    """A pattern for t in any case, letter by letter (a letter whose lower or
    upper case is not one character, and anything outside the Basic
    Multilingual Plane, matches only itself, as in the app)."""
    out = []
    for c in t:
        if ord(c) > 0xFFFF:
            out.append(re.escape(c))
            continue
        lo, up = c.lower(), c.upper()
        out.append('[' + re.escape(lo) + re.escape(up) + ']' if lo != up and len(lo) == 1 and len(up) == 1
                   else re.escape(c))
    return ''.join(out)


def merge_redactions(existing, found):
    by_key = {}
    for e in existing or []:
        by_key[red_key(e)] = e
    out = list(existing or [])
    for f in found:
        key = red_key(f)
        e = by_key.get(key)
        if e:
            e['count'] = f['count']
            if not e.get('custom') and not e.get('edited'):
                e['replacement'] = f['replacement']
            continue
        f['reviewed'] = False
        out.append(f)
        by_key[key] = f
    return out


_REDACT_CACHE = {}
_REDACT_QUICK = {}
_RED_FIELDS = operator.itemgetter('on', 'text', 'replacement', 'kind')


def redactor(p, text):
    """The pattern and replacements for the switched-on identifiers, longest
    first: names as written or in capitals, addresses and phrases in any
    case. None when there is nothing to replace."""
    if not text:
        return None
    reds = p.get('redactions') or []
    try:  # a quick key, taken in C, for the many calls in a row with the same list
        quick = (len(reds), tuple(map(_RED_FIELDS, reds)))
        hit = _REDACT_QUICK.get(quick)
    except (KeyError, TypeError):
        quick = hit = None
    if hit is not None:
        return hit or None
    on = [e for e in reds if e.get('on') and e.get('text')]
    if not on:
        if quick is not None:
            _REDACT_QUICK[quick] = False
        return None
    cache_key = tuple((e.get('kind'), e['text'], e['replacement'] if isinstance(e['replacement'], str)
                       else js_string(e['replacement'])) for e in on)
    hit = _REDACT_CACHE.get(cache_key)
    if hit is None:
        alts, mp = [], {}
        for e in on:
            if case_sensitive(e):
                for v in (e['text'], e['text'].upper()):
                    if '=' + v not in mp:
                        mp['=' + v] = e['replacement']
                        alts.append((jlen(v), v, re.escape(v)))
            elif '~' + e['text'].lower() not in mp:
                mp['~' + e['text'].lower()] = e['replacement']
                alts.append((jlen(e['text']), e['text'].lower(), ci_pattern(e['text'])))
        alts.sort(key=cmp_key(lambda a, b: chain(b[0] - a[0], -1 if str_lt(a[1], b[1]) else 1 if str_lt(b[1], a[1]) else 0)))
        rx = re.compile('(?<![A-Za-z0-9])(?:' + '|'.join(a[2] for a in alts) + ')(?![A-Za-z0-9])')
        if len(_REDACT_CACHE) > 64:
            _REDACT_CACHE.clear()
        hit = _REDACT_CACHE[cache_key] = (rx, mp)
    if quick is not None and all(type(e['replacement']) is str for e in on):
        if len(_REDACT_QUICK) > 64:
            _REDACT_QUICK.clear()
        _REDACT_QUICK[quick] = hit
    return hit


def _redact_with(mp, w):
    if '=' + w in mp:
        return js_string(mp['=' + w])
    if '~' + w.lower() in mp:
        return js_string(mp['~' + w.lower()])
    return w


def redact(p, text):
    """Replace every switched-on identifier as a whole word."""
    hit = redactor(p, text)
    if not hit:
        return text
    rx, mp = hit
    return rx.sub(lambda m: _redact_with(mp, m.group(0)), text)


def redact_spans(p, text, spans):
    """Replace names and move character ranges (search hits, in UTF-16 units)
    with the text, so a hit inside a name becomes the whole replacement
    rather than a fragment."""
    hit = redactor(p, text)
    if not hit:
        return {'text': text, 'spans': [list(x) for x in spans]}
    rx, mp = hit
    astral = astral_positions(text)

    def unit(i):
        return i + bisect.bisect_left(astral, i) if astral else i
    segs, out, out_len, pos, pos_cp = [], [], 0, 0, 0
    for m in rx.finditer(text):
        a, b = unit(m.start()), unit(m.end())
        if a > pos:
            piece = text[pos_cp:m.start()]
            segs.append({'a': pos, 'b': a, 'na': out_len, 'rep': False})
            out.append(piece)
            out_len += jlen(piece)
        r = _redact_with(mp, m.group(0))
        segs.append({'a': a, 'b': b, 'na': out_len, 'nb': out_len + jlen(r), 'rep': True})
        out.append(r)
        out_len += jlen(r)
        pos, pos_cp = b, m.end()
    total = jlen(text)
    if pos < total or not segs:
        piece = text[pos_cp:]
        segs.append({'a': pos, 'b': total, 'na': out_len, 'rep': False})
        out.append(piece)
        out_len += jlen(piece)

    def move(x, end):
        for i, g in enumerate(segs):
            if x < g['a'] or x > g['b'] or (x == g['b'] and not end and i + 1 < len(segs)) or (x == g['a'] and end and i > 0):
                continue
            if g['rep']:
                return g['nb'] if end else g['na']
            return g['na'] + (x - g['a'])
        return out_len
    merged = []
    for sp in spans:
        mv = [move(sp[0], False), move(sp[1], True)]
        if merged and mv[0] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], mv[1])
        else:
            merged.append(mv)
    return {'text': ''.join(out), 'spans': merged}


def add_redaction(p, text, replacement=None):
    t = squash(text)
    if not t:
        return None
    for ex in p.get('redactions') or []:
        if ex['text'].lower() == t.lower():
            ex['on'] = True
            ex['replacement'] = replacement or ex['replacement']
            ex['edited'] = True
            return ex
    alltext = '\n'.join('\n'.join(y['text'] for y in x['turns']) for x in p['transcripts'])
    e = {'text': t, 'kind': 'custom', 'replacement': replacement or '[redacted]', 'on': True, 'reason': 'Added by you',
         'count': count_occurrences(alltext, t, True), 'reviewed': True, 'custom': True}
    p['redactions'].append(e)
    return e


def speaker_name(p, t, sid, anon):
    s = speaker_of(t, sid)
    if not s:
        return ''
    if not anon:
        return s['label']
    if s.get('role') == 'interviewer':
        return 'Interviewer'
    ps = [x for x in t['speakers'] if x.get('role') == 'participant']
    if s.get('role') == 'participant':
        if len(ps) > 1:
            return t['pid'] + '-' + str(next(i for i, x in enumerate(ps) if x is s) + 1)
        return t['pid']
    return 'Other speaker'


# ----------------------------------------------------------------------
# Participant details (attributes)
# ----------------------------------------------------------------------
ATTR_ID_COLS = ['participant', 'participant id', 'name', 'interviewee', 'respondent', 'id', 'pid', 'transcript', 'file',
                'pseudonym', 'case', 'person']
_RE_EXT = jsre(r'\.[a-z0-9]+$', 'i')
_RE_REF_NUM = jsre(r'^(?:p|participant|interview|int|respondent|case|transcript)\s*0*(\d{1,3})$')


def resolve_ref(p, ref):
    """Which transcript a reference means: file name, P number, interview
    number or (failing those) a participant's name."""
    r, k = squash(ref), norm_key(ref)
    if not r:
        return None
    for t in p['transcripts']:
        if (norm_key(t['file']) == k or norm_key(_RE_EXT.sub('', t['file'], count=1)) == k or norm_key(t['pid']) == k
                or t['id'] == r):
            return t['id']
    m = _RE_REF_NUM.search(k)
    if m:
        for t in p['transcripts']:
            if to_num(t['pid'][1:]) == int(m.group(1)):
                return t['id']
    toks = [x for x in k.split(' ') if jlen(x) >= 2]
    best, best_score = None, 0
    for t2 in p['transcripts']:
        for s in t2['speakers']:
            if s.get('role') != 'participant' or s['label'] == 'Unknown speaker':
                continue
            for l in [s['label']] + list(s.get('aliases') or []):
                lt = norm_key(l).split(' ')
                hit = sum(1 for x in toks if x in lt)
                score = hit / max(len(toks), 1)
                if hit and score > best_score:
                    best, best_score = t2['id'], score
    return best if best_score >= 0.5 else None


def parse_attributes(p, text):
    rows, warnings, matched = parse_csv(text), [], 0
    if not rows:
        return {'warnings': [{'line': 0, 'text': '', 'reason': 'The file is empty'}], 'matched': 0}
    head = [squash(h) for h in rows[0]]
    keys = [norm_key(h) for h in head]
    id_col = -1
    for c in ATTR_ID_COLS:
        if id_col < 0:
            id_col = keys.index(c) if c in keys else -1
    if id_col < 0:
        id_col = 0
    names = [h for i, h in enumerate(head) if i != id_col and h]
    for i, r in enumerate(rows[1:]):
        tid = resolve_ref(p, _at(r, id_col) or '')
        if not tid:
            warnings.append({'line': i + 2, 'text': _at(r, id_col) or '(blank)',
                             'reason': 'No transcript matches this participant'})
            continue
        t = transcript_by_id(p, tid)
        for j, h in enumerate(head):
            if j != id_col and h:
                t['attrs'][h] = squash(_at(r, j) or '')
        matched += 1
    for n in names:
        if n not in p['attributes']['names']:
            p['attributes']['names'].append(n)
    return {'warnings': warnings, 'matched': matched}


_RE_DATE_WORD = re.compile('date', re.I | re.A)


def case_order(p):
    """Participants in interview-date order when a date column exists, else by P number."""
    date_attr = next((n for n in p['attributes']['names'] if _RE_DATE_WORD.search(n)), None)

    def cmp(a, b):
        if date_attr:
            da, db = parse_date(a['attrs'].get(date_attr) or ''), parse_date(b['attrs'].get(date_attr) or '')
            if da and db and da != db:
                return -1 if str_lt(da, db) else 1
            if da and not db:
                return -1
            if db and not da:
                return 1
        return -1 if str_lt(a['pid'], b['pid']) else (1 if str_lt(b['pid'], a['pid']) else 0)
    lst = sorted(p['transcripts'], key=cmp_key(cmp))
    return {'order': [t['id'] for t in lst], 'by': 'interview date' if date_attr else 'participant number'}


# ----------------------------------------------------------------------
# Counting: codes, themes, the framework matrix, co-occurrence
# ----------------------------------------------------------------------
def code_stats(p):
    stats = {}
    for c in p['codebook']['codes']:
        stats[c['id']] = {'segments': 0, 'cases': {}, 'sentences': 0, 'words': 0}
    for s in p['segments']:
        st = stats.get(s['code'])
        if not st:
            continue
        st['segments'] += 1
        st['cases'][s['tid']] = True
        st['sentences'] += s['to'] - s['from'] + 1
        st['words'] += word_count(segment_text(p, s, False))
    for k in stats:
        stats[k]['caseCount'] = len(stats[k]['cases'])
    return stats


def theme_stats(p):
    out = {}
    for th in p['codebook']['themes']:
        out[th['id']] = {'segments': 0, 'cases': {}, 'codes': 0}
    for c in p['codebook']['codes']:
        if c.get('theme') in out:
            out[c['theme']]['codes'] += 1
    for s in p['segments']:
        c = code_by_id(p, s['code'])
        if not c or c.get('theme') not in out:
            continue
        out[c['theme']]['segments'] += 1
        out[c['theme']]['cases'][s['tid']] = True
    for k in out:
        out[k]['caseCount'] = len(out[k]['cases'])
    return out


def matrix(p, level='theme'):
    """Participants by themes (or codes): the segment indexes in each cell."""
    cols = [c['id'] for c in p['codebook']['codes']] if level == 'code' else [t['id'] for t in p['codebook']['themes']]
    cells = {}
    for i, s in enumerate(p['segments']):
        c = code_by_id(p, s['code'])
        if not c:
            continue
        col = c['id'] if level == 'code' else c.get('theme', 'undefined')
        cells.setdefault(s['tid'] + '|' + ('null' if col is None else col), []).append(i)
    return {'rows': case_order(p)['order'], 'cols': cols, 'cells': cells}


def turn_codes(p):
    idx, out = sentence_index(p), []
    for t in p['transcripts']:
        for ti, turn in enumerate(t['turns']):
            st = {}
            for k in range(turn['s0'], turn['s0'] + turn['n']):
                for i in idx.get(t['id'] + ':' + str(k), []):
                    st[p['segments'][i]['code']] = True
            codes = js_keys(st)
            if codes:
                out.append({'tid': t['id'], 'turn': ti, 'codes': codes})
    return out


def cooccurrence(p):
    """Pairs of codes used in the same turn, with the Jaccard index of their turns."""
    single, pair = {}, {}
    for x in turn_codes(p):
        for c in x['codes']:
            single[c] = single.get(c, 0) + 1
        cs = x['codes']
        for i in range(len(cs)):
            for j in range(i + 1, len(cs)):
                a, b = cs[i], cs[j]
                k = a + '|' + b if str_lt(a, b) else b + '|' + a
                pair[k] = pair.get(k, 0) + 1
    out = []
    for k in js_keys(pair):
        ab, both = k.split('|'), pair[k]
        out.append({'a': ab[0], 'b': ab[1], 'turns': both,
                    'jaccard': js_round(both / (single[ab[0]] + single[ab[1]] - both), 4)})
    out.sort(key=cmp_key(lambda x, y: chain(y['turns'] - x['turns'], y['jaccard'] - x['jaccard'],
                                            -1 if str_lt(x['a'] + x['b'], y['a'] + y['b']) else 1)))
    return out


def group_compare(p, attr):
    """The share of each group (for example sector) whose interviews used each code."""
    groups, order = {}, []
    for t in p['transcripts']:
        v = squash(t['attrs'].get(attr) or '')
        if not v:
            continue
        if v not in groups:
            groups[v] = []
            order.append(v)
        groups[v].append(t['id'])
    order.sort(key=u16)
    stats = code_stats(p)
    rows = []
    for c in p['codebook']['codes']:
        shares = []
        for g in order:
            n = sum(1 for tid in groups[g] if stats[c['id']]['cases'].get(tid))
            shares.append({'group': g, 'n': n, 'of': len(groups[g]), 'share': n / len(groups[g]) if groups[g] else 0})
        vals = [s['share'] for s in shares]
        diff = js_max(vals) - js_min(vals) if vals else 0
        smallest = js_min([s['of'] for s in shares]) if shares else 0
        rows.append({'code': c['id'], 'shares': shares, 'diff': js_round(diff, 4),
                     'notable': diff >= 0.5 and smallest >= 2 and len(order) >= 2})
    rows.sort(key=cmp_key(lambda a, b: chain(b['diff'] - a['diff'], -1 if str_lt(a['code'], b['code']) else 1)))
    return {'attr': attr, 'groups': [{'name': g, 'cases': len(groups[g])} for g in order], 'rows': rows}


def _whole(v):
    return int(v) if isinstance(v, float) and v.is_integer() else v


def saturation(p, opts=None):
    """Code saturation after Guest, Namey and Chen (2020): with interviews in
    order, take a base (the first few interviews) and look at runs of the next
    ones; saturation is reached when a run adds new codes amounting to no more
    than the threshold share of the codes found in the base."""
    o = opts or {}
    st = p['settings']
    base = _whole(o.get('base') or st.get('base') or 4)
    run = _whole(o.get('run') or st.get('run') or 2)
    thr = o['threshold'] if o.get('threshold') is not None else st.get('threshold')
    co, seen, per, by_case = case_order(p), {}, [], {}
    for s in p['segments']:
        by_case.setdefault(s['tid'], {})[s['code']] = True
    coded = [tid for tid in co['order'] if tid in by_case]
    for tid in coded:
        codes = sorted(by_case[tid].keys(), key=u16)
        fresh = [c for c in codes if not seen.get(c)]
        for c in fresh:
            seen[c] = True
        per.append({'tid': tid, 'codes': len(codes), 'fresh': fresh, 'cumulative': len(seen)})
    res = {'order': coded, 'by': co['by'], 'per': per, 'base': base, 'run': run, 'threshold': thr, 'baseCodes': None,
           'runs': [], 'reachedBy': None, 'enough': len(coded) >= base + run}
    if len(coded) < base + run:
        return res
    base_codes = per[base - 1]['cumulative']
    res['baseCodes'] = base_codes
    start = base
    while start + run <= len(coded):
        before, after = per[start - 1]['cumulative'], per[start + run - 1]['cumulative']
        ratio = (after - before) / base_codes if base_codes else 0
        res['runs'].append({'from': start + 1, 'to': start + run, 'fresh': after - before, 'ratio': js_round(ratio, 4)})
        if res['reachedBy'] is None and ratio <= thr + 1e-12:
            res['reachedBy'] = start
        start += 1
    return res


# ----------------------------------------------------------------------
# Interview checks: how the interview itself was run
# ----------------------------------------------------------------------
LEADING = [
    (jsre(r"^(?:so\s+)?(?:wouldn't|don't|didn't|isn't|aren't|wasn't|won't|can't|couldn't|shouldn't|doesn't)\s+"
          r"(?:you|it|that|they|there)\b", 'i'), 'Starts with a negative question that expects the answer yes'),
    (jsre(r"\b(?:don't you think|wouldn't you say|wouldn't you agree|would you agree that|isn't it true|surely)\b", 'i'),
     'Invites agreement with the interviewer\u2019s view'),
    (jsre(r",\s*(?:right|yeah|isn't it|wasn't it|don't you)\?$", 'i'), 'Ends by asking for agreement'),
    (jsre(r'\b(?:i assume|presumably|i guess you)\b', 'i'), 'Assumes the answer')]
CLOSED_START = jsre(r"^(?:so\s+|and\s+|but\s+)?(?:do|does|did|is|are|was|were|have|has|had|can|could|would|will|should|"
                    r"shall|wouldn't|don't|didn't|isn't|aren't|wasn't)\b", 'i')
OPEN_SOFT = jsre(r'^(?:so\s+|and\s+)?(?:could|can|would|will) you (?:tell|describe|talk|walk|explain|say|give|share|'
                 r'expand)\b', 'i')
DOUBLE = jsre(r',?\s+and\s+(?:(?:how|what|why|where|when|who)\s+)?(?:do|does|did|is|are|was|were|have|has|had|can|'
              r'could|would|will)\s', 'i')
_RE_LEADING_WORD = jsre(r'^\S+')


def _plural(n, word):
    return word + ('s' if n > 1 else '')


def interview_checks(p, t):
    """How the interview was run: the interviewer's share of the words,
    closed, leading and double questions, and long interviewer turns."""
    iw = pw = closed = 0
    qs, leading, doubles, long_turns = [], [], [], []
    for ti, turn in enumerate(t['turns']):
        sp, w = speaker_of(t, turn['speaker']), word_count(turn['text'])
        if sp and sp.get('role') == 'interviewer':
            iw += w
            if w > 60:
                long_turns.append({'turn': ti, 'words': w})
            for k in range(turn['s0'], turn['s0'] + turn['n']):
                s = _RE_QUOTES_LR.sub("'", t['sentences'][k]['text'])
                if not _RE_Q_END.search(s):
                    continue
                qs.append(k)
                for rx, reason in LEADING:
                    if rx.search(s):
                        leading.append({'s': k, 'turn': ti, 'text': s, 'reason': reason})
                        break
                if DOUBLE.search(s) and _RE_LEADING_WORD.search(s) and len(_RE_WSPLIT.split(s)) >= 8:
                    doubles.append({'s': k, 'turn': ti, 'text': s})
                if CLOSED_START.search(s) and not OPEN_SOFT.search(s):
                    closed += 1
        else:
            pw += w
    share = iw / (iw + pw) if iw + pw else 0
    flags = []
    if share > 0.3:
        flags.append('The interviewer speaks ' + num_str(math_round(share * 100)) + '% of the words; aim for well under a third.')
    if leading:
        flags.append(str(len(leading)) + ' leading ' + _plural(len(leading), 'question') + '.')
    if doubles:
        flags.append(str(len(doubles)) + ' double ' + _plural(len(doubles), 'question') + '.')
    if long_turns:
        flags.append(str(len(long_turns)) + ' long interviewer ' + _plural(len(long_turns), 'turn') + ' (over 60 words).')
    inaudible = t['noise']['inaudible']
    if inaudible:
        flags.append(num_str(inaudible) + ' inaudible ' + _plural(inaudible, 'passage') + ' to check against the recording.')
    return {'interviewerWords': iw, 'participantWords': pw, 'interviewerShare': js_round(share, 4), 'questions': len(qs),
            'closed': closed, 'closedShare': js_round(closed / len(qs), 4) if qs else 0, 'leading': leading,
            'doubles': doubles, 'longTurns': long_turns, 'inaudible': inaudible, 'crosstalk': t['noise']['crosstalk'],
            'minutes': js_round(t['lastTime'] / 60, 1) if t.get('lastTime') is not None else None, 'flags': flags}


# ----------------------------------------------------------------------
# Finding quotes in transcripts (coding files, second coders)
# ----------------------------------------------------------------------
_RE_MT_QUOTES = re.compile('[\u2019\u2018`]')
_RE_MT_BRACKETS = re.compile(r'\[[^\]]*\]')
_RE_MT_OTHER = re.compile("[^a-z0-9\u00e0-\u024f']+")
_RE_MT_APOS_OPEN = jsre(r"(^|\s)'+")
_RE_MT_APOS_CLOSE = jsre(r"'+(?=\s|$)")


def match_tokens(s):
    """Lower-case word tokens for finding quotes; [bracketed] notes are dropped."""
    t = (js_string(s) if s else '').lower()
    t = _RE_MT_OTHER.sub(' ', _RE_MT_BRACKETS.sub(' ', _RE_MT_QUOTES.sub("'", t)))
    t = trim(_RE_MT_APOS_CLOSE.sub('', _RE_MT_APOS_OPEN.sub(lambda m: m.group(1), t)))
    return [w for w in _RE_WSPLIT.split(t) if w]


def lcs_len(a, b):
    """Length of the longest common subsequence of two token lists.

    Bit-parallel (Allison and Dix 1986; Hyyroe 2004): one machine word per
    token of b instead of a full table, giving exactly the same length as the
    model's dynamic programme.
    """
    if not a or not b:
        return 0
    masks = {}
    for i, x in enumerate(a):
        masks[x] = masks.get(x, 0) | (1 << i)
    full = (1 << len(a)) - 1
    v = full
    for y in b:
        u = v & masks.get(y, 0)
        v = ((v + u) | (v - u)) & full
    return len(a) - bin(v).count('1')


_TOK_CACHE = {}


def transcript_tokens(t):
    hit = _TOK_CACHE.get(id(t))
    if hit is not None and hit[0] is t:
        return hit[1]
    toks, owner = [], []
    sent = []
    for i, s in enumerate(t['sentences']):
        mt = match_tokens(s['text'])
        sent.append(mt)
        toks.extend(mt)
        owner.extend([i] * len(mt))
    v = {'toks': toks, 'owner': owner, 'sent': sent}
    if len(_TOK_CACHE) > 4096:
        _TOK_CACHE.clear()
    _TOK_CACHE[id(t)] = (t, v)
    return v


def find_seq(hay, seq, frm=0):
    n, m = len(hay), len(seq)
    if m == 0:
        return frm if frm + m <= n else -1
    first = seq[0]
    i = frm
    while i + m <= n:
        try:
            i = hay.index(first, i, n - m + 1)
        except ValueError:
            return -1
        if hay[i:i + m] == seq:
            return i
        i += 1
    return -1


_RE_ELLIPSIS = re.compile('\\.\\.\\.+|\u2026')


def locate_in(t, quote):
    """Where a quote sits in one transcript. Word for word first (an ellipsis
    may stand for left-out words); otherwise the best window of whole
    sentences by token LCS similarity, 2 * LCS / (quote + window)."""
    tk = transcript_tokens(t)
    parts = [x for x in (match_tokens(q) for q in _RE_ELLIPSIS.split(js_string(quote))) if x]
    if not parts:
        return None
    pos, first, last_end, ok = 0, -1, -1, True
    for part in parts:
        at = find_seq(tk['toks'], part, pos)
        if at < 0 or (first >= 0 and at - pos > 60):  # a gap of more than 60 words is not one quote
            ok = False
            break
        if first < 0:
            first = at
        last_end = at + len(part) - 1
        pos = last_end + 1
    if ok:
        return {'score': 1, 'from': tk['owner'][first], 'to': tk['owner'][last_end]}
    q = [w for part in parts for w in part]
    qset = set(q)
    limit, need = len(q) * 1.6 + 4, len(q) * 0.35
    best = None
    sent = tk['sent']
    for a in range(len(sent)):
        win, over = [], 0
        for b in range(a, len(sent)):
            win.extend(sent[b])
            if len(win) > limit:
                break
            over += sum(1 for w in sent[b] if w in qset or w in _PROTO)
            if over < need:
                continue
            score = 2 * lcs_len(q, win) / (len(q) + len(win))
            if best is None or score > best['score'] + 1e-12:
                best = {'score': score, 'from': a, 'to': b}
    return best


_RE_BRACKETED = re.compile(r'\[[^\]]*\]')
_RE_ALL_BRACKETED = re.compile(r'^\[[^\]]*\]\Z')


def placeholder_gaps(p, quote):
    """A quote copied from an anonymised coding pack holds "[redacted]" or
    "P03" where the transcript holds the name: those become gaps, like "..."."""
    q = _RE_BRACKETED.sub(' \u2026 ', js_string(quote) if quote else '')
    reps = {}
    for e in p.get('redactions') or []:
        r = e.get('replacement')
        if e.get('on') and r and not _RE_ALL_BRACKETED.search(js_string(r)):
            reps[js_string(r)] = True
    if reps:
        lst = sorted(reps, key=cmp_key(lambda a, b: chain(jlen(b) - jlen(a), -1 if str_lt(a, b) else 1)))
        q = re.sub('(?<![A-Za-z0-9])(?:' + '|'.join(re.escape(x) for x in lst) + ')(?![A-Za-z0-9])', ' \u2026 ', q)
    return q


def locate_quote(p, quote, tid=None):
    """Find a quote in the named transcript, or in any transcript if it is not
    there. Status: exact (score 1), near (0.85 or more), paraphrase (0.55 or
    more) or missing. Placeholders from an anonymised copy count as gaps."""
    quote = placeholder_gaps(p, quote)
    ref_t = transcript_by_id(p, tid) if tid else None
    res = None
    if ref_t:
        r = locate_in(ref_t, quote)
        if r:
            res = {'tid': ref_t['id'], 'score': r['score'], 'from': r['from'], 'to': r['to']}
    if not res or res['score'] < 0.85:
        for t in list(p['transcripts']):
            if ref_t and t['id'] == ref_t['id']:
                continue
            r2 = locate_in(t, quote)
            if r2 and (not res or r2['score'] > res['score'] + 0.05):
                res = {'tid': t['id'], 'score': r2['score'], 'from': r2['from'], 'to': r2['to']}
    if not res:
        return {'status': 'missing', 'tid': None, 'from': None, 'to': None, 'score': 0, 'elsewhere': False}
    sc = res['score']
    status = 'exact' if sc >= 0.999 else 'near' if sc >= 0.85 else 'paraphrase' if sc >= 0.55 else 'missing'
    miss = status == 'missing'
    return {'status': status, 'tid': None if miss else res['tid'], 'from': None if miss else res['from'],
            'to': None if miss else res['to'], 'score': js_round(sc, 4),
            'elsewhere': bool(ref_t and not miss and res['tid'] != ref_t['id']),
            'closest': {'tid': res['tid'], 'from': res['from'], 'to': res['to']}}


CODING_COLS = [
    ('quote', ['quote', 'quotes', 'excerpt', 'supporting quote', 'extract', 'passage', 'segment', 'evidence',
               'coded text', 'text', 'verbatim', 'example quote']),
    ('code', ['code', 'codes', 'code name', 'sub theme', 'subtheme', 'label', 'node', 'tag', 'category']),
    ('theme', ['theme', 'parent', 'group', 'main theme', 'parent code']),
    ('ref', ['transcript', 'participant', 'file', 'interview', 'source', 'document', 'case', 'respondent', 'speaker',
             'interviewee', 'pid']),
    ('memo', ['memo', 'note', 'notes', 'comment', 'comments', 'rationale', 'reason'])]
_RE_QUOTE_MARKS = re.compile('^["\u201c\u2018\']+|["\u201d\u2019\']+\\Z')
_RE_CODE_CELL_SPLIT = re.compile('[;|\n]')
_RE_COMMA_SPLIT = jsre(r',\s*')


def split_codes(p, cell):
    """The codes in one cell. Semicolons, bars and line breaks always
    separate codes; commas only when every piece is a code in the codebook,
    so "Training, support and coaching" stays one code."""
    whole = squash(cell)
    if not whole:
        return []
    known = {}
    if p:
        for c in p['codebook']['codes']:
            known[norm_key(c['name'])] = True
    if known.get(norm_key(whole)):
        return [whole]
    out = []
    for part in (squash(x) for x in _RE_CODE_CELL_SPLIT.split(js_string(cell))):
        if not part:
            continue
        bits = [b for b in (squash(x) for x in _RE_COMMA_SPLIT.split(part)) if b]
        if not known.get(norm_key(part)) and len(bits) > 1 and all(known.get(norm_key(b)) for b in bits):
            out.extend(bits)
        else:
            out.append(part)
    return out


def parse_coding_file(text, p=None):
    """Rows of quote and code (and optionally transcript, theme and memo);
    several codes in one cell give one item each (see split_codes)."""
    rows, warnings, items = parse_csv(text), [], []
    if not rows:
        return {'items': items, 'warnings': [{'line': 0, 'text': '', 'reason': 'The file is empty'}]}
    cols = guess_columns(rows[0], CODING_COLS)
    if cols['quote'] < 0 or cols['code'] < 0:
        warnings.append({'line': 1, 'text': js_slice(', '.join(rows[0]), 0, 100),
                         'reason': 'Needs a column of quotes and a column of codes (for example Quote and Code).'})
        return {'items': items, 'warnings': warnings}
    for i, r in enumerate(rows[1:]):
        q = _RE_QUOTE_MARKS.sub('', squash(_at(r, cols['quote']) or ''))
        codes = split_codes(p, _at(r, cols['code']) or '')
        if not q:
            warnings.append({'line': i + 2, 'text': js_slice(', '.join(r), 0, 80), 'reason': 'No quote in this row'})
            continue
        if not codes:
            warnings.append({'line': i + 2, 'text': js_slice(q, 0, 80), 'reason': 'No code in this row'})
            continue
        for c in codes:
            items.append({'line': i + 2, 'ref': _col(r, cols, 'ref'), 'code': c, 'theme': _col(r, cols, 'theme'),
                          'quote': q, 'memo': _col(r, cols, 'memo')})
    return {'items': items, 'warnings': warnings}


def map_code_name(p, name, theme=None):
    """Match another coder's code name to the codebook: the same name, or the
    best of 0.6 x Jaccard similarity of stems with the code and theme names
    plus 0.4 x the share of their stems found in names, keywords and
    definition. Words used by more than max(2, half the codes) say little
    about which code is meant, so they are left out. 0.2 or more counts as a
    match, and a match under 0.35 is marked weak."""
    k = norm_key(name)
    for c in p['codebook']['codes']:
        if norm_key(c['name']) == k:
            return {'code': c['id'], 'score': 1, 'weak': False}
    ak = list(dict.fromkeys(stems(js_string(name) + ' ' + (theme or ''))))
    if not ak or not p['codebook']['codes']:
        return {'code': None, 'score': 0, 'weak': False}
    sets = []
    for c in p['codebook']['codes']:
        th = theme_by_id(p, c.get('theme'))
        sets.append((c, set(stems(c['name'] + ' ' + (th['name'] if th else ''))),
                     set(stems(' '.join(c['keywords']) + ' ' + js_string(c.get('definition'))))))
    limit = max(2, len(sets) / 2)
    common = {x for x in ak if sum(1 for _, b, cc in sets if x in b or x in cc) > limit}
    best = None
    for c, b_set, c_set in sets:
        inter = sum(1 for x in ak if x in b_set and x not in common)
        union = len(ak) + len(b_set) - inter
        jac = inter / union if union else 0
        cov = sum(1 for x in ak if (x in c_set or x in b_set) and x not in common) / len(ak)
        score = js_round(0.6 * jac + 0.4 * cov, 4)
        if not best or score > best['score']:
            best = {'code': c['id'], 'score': score}
    if not best or best['score'] < 0.2:
        return {'code': None, 'score': best['score'] if best else 0, 'weak': False}
    best['weak'] = best['score'] < 0.35
    return best


def import_own_coding(p, text):
    """Import a coding table as your own coding; quotes found word for word or
    nearly so are coded, and every quote's status is returned."""
    parsed, results, added = parse_coding_file(text, p), [], 0
    for it in parsed['items']:
        code_k = norm_key(it['code'])
        code = next((c for c in p['codebook']['codes'] if norm_key(c['name']) == code_k), None)
        if not code:
            th = None
            if it['theme']:
                th = next((t for t in p['codebook']['themes'] if norm_key(t['name']) == norm_key(it['theme'])), None) \
                    or add_theme(p, it['theme'])
            code = add_code(p, it['code'], th['id'] if th else None)
        loc = locate_quote(p, it['quote'], resolve_ref(p, it['ref']))
        results.append({'line': it['line'], 'ref': it['ref'], 'code': code['id'], 'quote': it['quote'],
                        'status': loc['status'], 'score': loc['score'], 'tid': loc['tid']})
        if loc['status'] in ('exact', 'near'):
            add_coding(p, loc['tid'], loc['from'], loc['to'], code['id'], 'imported', it['memo'])
            added += 1
    return {'results': results, 'added': added, 'warnings': parsed['warnings']}


def import_second_coder(p, text, name=None):
    """A second coder: a colleague's export or a chat assistant's table. Their
    codes are matched to the codebook by name (a comma list splits only when
    every piece is one of your codes); the comparison before any discussion
    is recorded straight away."""
    parsed = parse_coding_file(text, p)
    items, code_map, names = [], {}, []
    for it in parsed['items']:
        tid = resolve_ref(p, it['ref'])
        loc = locate_quote(p, it['quote'], tid)
        items.append({'line': it['line'], 'ref': it['ref'], 'refTid': tid, 'theirCode': it['code'], 'theme': it['theme'],
                      'quote': it['quote'], 'memo': it['memo'], 'status': loc['status'], 'score': loc['score'],
                      'tid': loc['tid'], 'from': loc['from'], 'to': loc['to'], 'elsewhere': loc['elsewhere'],
                      'closest': loc.get('closest')})
        if it['code'] not in code_map:
            m = map_code_name(p, it['code'], it['theme'])
            code_map[it['code']] = m['code']
            names.append({'name': it['code'], 'theme': it['theme'], 'score': m['score'], 'weak': bool(m.get('weak'))})
    p['second'] = {'name': name or 'Second coder', 'items': items, 'codeMap': code_map, 'codeNames': names,
                   'resolved': {}, 'warnings': parsed['warnings']}
    compare_second(p)
    return p['second']


def compare_second(p):
    """The comparison as it stood before any disagreement was discussed: the
    reliability figure to report. Settling disagreements changes your coding
    but not this record; decisions about disagreements that no longer exist
    are dropped. Run it again after changing which codes match."""
    if not p.get('second'):
        return None
    ag = agreement(p)
    keep = {d['key'] for d in ag['disagreements']}
    resolved = p['second']['resolved']
    for k in [k for k in resolved if k not in keep]:
        del resolved[k]
    p['second']['before'] = {
        'pooled': ag['pooled'], 'pooledAgreement': ag['pooledAgreement'], 'pooledLabel': ag['pooledLabel'],
        'meanKappa': ag['meanKappa'], 'units': ag['units'], 'transcripts': ag['transcripts'], 'codes': ag['codes'],
        'excerpts': ag['excerpts'],
        'disagreements': [{'tid': d['tid'], 'from': d['from'], 'to': d['to'], 'code': d['code'], 'kind': d['kind'],
                           'key': d['key']} for d in ag['disagreements']]}
    return p['second']['before']


def before_of(p):
    """The comparison before any discussion, worked out again if it is missing."""
    if not p.get('second'):
        return None
    bf = p['second'].get('before')
    return bf if bf and bf.get('transcripts') else compare_second(p)


def disagreements(p):
    """The disagreements found before discussion, each with what was decided."""
    if not p.get('second'):
        return []
    if not p['second'].get('before') or not p['second']['before'].get('transcripts'):
        compare_second(p)
    return [{'tid': d['tid'], 'from': d['from'], 'to': d['to'], 'code': d['code'], 'kind': d['kind'], 'key': d['key'],
             'resolved': p['second']['resolved'].get(d['key']) or None} for d in p['second']['before']['disagreements']]


def second_segments(p):
    segs = []
    if not p.get('second'):
        return segs
    for it in p['second']['items']:
        code = p['second']['codeMap'].get(it['theirCode'])
        if not code or it['status'] == 'missing' or it.get('tid') is None:
            continue
        segs.append({'tid': it['tid'], 'from': it['from'], 'to': it['to'], 'code': code})
    return segs


def quote_check(p):
    out = {'exact': 0, 'near': 0, 'paraphrase': 0, 'missing': 0, 'elsewhere': 0, 'total': 0}
    if not p.get('second'):
        return out
    for it in p['second']['items']:
        out[it['status']] += 1
        out['total'] += 1
        if it.get('elsewhere'):
            out['elsewhere'] += 1
    return out


def kappa_from(n11, n10, n01, n00):
    """Cohen's kappa for one code from a two-by-two table of sentences."""
    n = n11 + n10 + n01 + n00
    if not n:
        return {'kappa': None, 'po': None}
    po = (n11 + n00) / n
    pe = ((n11 + n10) * (n11 + n01) + (n01 + n00) * (n10 + n00)) / (n * n)
    return {'kappa': None if pe >= 1 - 1e-12 else js_round((po - pe) / (1 - pe), 4), 'po': js_round(po, 4)}


def kappa_label(k):
    """Landis and Koch (1977) bands for kappa."""
    if k is None:
        return 'not enough to judge'
    if k < 0:
        return 'worse than chance'
    if k <= 0.2:
        return 'slight'
    if k <= 0.4:
        return 'fair'
    if k <= 0.6:
        return 'moderate'
    if k <= 0.8:
        return 'substantial'
    return 'almost perfect'


def agreement(p):
    """Sentence-level agreement with the second coder, code by code, over the
    participant sentences of transcripts you both coded."""
    if not p.get('second'):
        return None
    mine, theirs = p['segments'], second_segments(p)
    cases = {s['tid']: True for s in theirs}
    both = {}
    for s in mine:
        if cases.get(s['tid']):
            both[s['tid']] = True
    tids = [t['id'] for t in p['transcripts'] if both.get(t['id'])]
    A, B = {}, {}
    for segs, target in ((mine, A), (theirs, B)):
        for s in segs:
            if not both.get(s['tid']):
                continue
            for k in range(s['from'], s['to'] + 1):
                target[s['tid'] + ':' + str(k) + ':' + s['code']] = True
    units = []
    for tid in tids:
        t = transcript_by_id(p, tid)
        for i in range(len(t['sentences'])):
            if is_participant_sentence(t, i):
                units.append(tid + ':' + str(i))
    used = {}
    for k in list(A) + list(B):
        used[k.split(':')[2]] = True
    codes = [c['id'] for c in p['codebook']['codes'] if used.get(c['id'])]
    T = [0, 0, 0, 0]
    per, ks = [], []
    for c in codes:
        n11 = n10 = n01 = n00 = 0
        for u in units:
            a, b = (u + ':' + c) in A, (u + ':' + c) in B
            if a and b:
                n11 += 1
            elif a:
                n10 += 1
            elif b:
                n01 += 1
            else:
                n00 += 1
        k = kappa_from(n11, n10, n01, n00)
        per.append({'code': c, 'both': n11, 'onlyMine': n10, 'onlyTheirs': n01, 'neither': n00, 'kappa': k['kappa'],
                    'agreement': k['po'], 'label': kappa_label(k['kappa'])})
        if k['kappa'] is not None:
            ks.append(k['kappa'])
        T = [T[0] + n11, T[1] + n10, T[2] + n01, T[3] + n00]
    pooled = kappa_from(*T)
    # Disagreements: runs of sentences where one of you used a code and the other did not.
    dis = []
    for tid in tids:
        t = transcript_by_id(p, tid)
        n = len(t['sentences'])
        for c in codes:
            run = None
            for i in range(n + 1):
                a = i < n and (tid + ':' + str(i) + ':' + c) in A
                b = i < n and (tid + ':' + str(i) + ':' + c) in B
                kind = None if a == b else ('mine' if a else 'theirs')
                if run and (kind != run['kind'] or i == n):
                    dis.append(run)
                    run = None
                if kind and not run:
                    run = {'tid': tid, 'from': i, 'to': i, 'code': c, 'kind': kind}
                elif kind and run:
                    run['to'] = i
    torder = {t['id']: i for i, t in enumerate(p['transcripts'])}
    dis.sort(key=cmp_key(lambda x, y: chain(torder[x['tid']] - torder[y['tid']], x['from'] - y['from'],
                                            -1 if str_lt(x['code'], y['code']) else 1)))
    for d in dis:
        d['key'] = '%s:%d:%d:%s:%s' % (d['tid'], d['from'], d['to'], d['code'], d['kind'])
        d['resolved'] = p['second']['resolved'].get(d['key']) or None
    # Excerpt-level view of their quotes.
    matched = other_code = unmatched = unmapped = 0
    for it in p['second']['items']:
        if it['status'] == 'missing' or it.get('tid') is None:
            continue
        code = p['second']['codeMap'].get(it['theirCode'])
        if not code:
            unmapped += 1
            continue
        overlap = [s for s in mine if s['tid'] == it['tid'] and s['from'] <= it['to'] and s['to'] >= it['from']]
        if any(s['code'] == code for s in overlap):
            matched += 1
        elif overlap:
            other_code += 1
        else:
            unmatched += 1
    mean = js_round(fsum(ks) / len(ks), 4) if ks else None
    return {'transcripts': tids, 'units': len(units), 'codes': per, 'pooled': pooled['kappa'],
            'pooledAgreement': pooled['po'], 'pooledLabel': kappa_label(pooled['kappa']), 'meanKappa': mean,
            'disagreements': dis, 'open': sum(1 for d in dis if not d['resolved']),
            'excerpts': {'matched': matched, 'otherCode': other_code, 'unmatched': unmatched, 'unmapped': unmapped}}


def resolve_disagreement(p, d, action):
    if not p.get('second'):
        return
    if action == 'add' and d['kind'] == 'theirs':
        add_coding(p, d['tid'], d['from'], d['to'], d['code'], 'second coder')
    if action == 'drop' and d['kind'] == 'mine':
        remove_coding(p, d['tid'], d['from'], d['to'], d['code'])
    p['second']['resolved'][d['key']] = action


# ----------------------------------------------------------------------
# Progress through the job
# ----------------------------------------------------------------------
def progress(p):
    n = len(p['transcripts'])
    to_review = sum(1 for e in (p.get('redactions') or []) if not e.get('reviewed'))
    coded = {s['tid']: True for s in p['segments']}
    done = sum(1 for t in p['transcripts'] if p['done'].get(t['id']))
    part_sent = coded_sent = 0
    idx = sentence_index(p)
    for t in p['transcripts']:
        for i in range(len(t['sentences'])):
            if is_participant_sentence(t, i):
                part_sent += 1
                if idx.get(t['id'] + ':' + str(i)):
                    coded_sent += 1
    st = code_stats(p)
    unused = sum(1 for c in p['codebook']['codes'] if not st[c['id']]['segments'])
    cells = list(matrix(p, 'theme')['cells'])
    summarised = sum(1 for k in cells if squash(p['notes'].get(k) or ''))
    dis = disagreements(p) if p.get('second') else None
    return {'transcripts': n, 'identifiersToReview': to_review, 'codedTranscripts': len(coded), 'doneTranscripts': done,
            'participantSentences': part_sent, 'codedSentences': coded_sent, 'codes': len(p['codebook']['codes']),
            'themes': len(p['codebook']['themes']), 'unusedCodes': unused, 'cells': len(cells),
            'cellsSummarised': summarised, 'secondCoder': bool(p.get('second')),
            'openDisagreements': sum(1 for d in dis if not d['resolved']) if dis is not None else None,
            'segments': len(p['segments'])}


# ----------------------------------------------------------------------
# The thematic map: themes, their codes and the codes that come up together
# ----------------------------------------------------------------------
HEX = {'yellow': '#f6ea4b', 'pink': '#ff82b8', 'blue': '#73cdff', 'green': '#72e3a3', 'violet': '#bca4ff',
       'lime': '#cfee59', 'aqua': '#63e5db', 'rose': '#ffa3a3'}
_RE_WS_RUN = jsre(r'\s+')


def wrap_words(text, width):
    """Words in lines of at most `width` characters (a longer word has a line to itself)."""
    lines, cur = [], ''
    for w in _RE_WS_RUN.split(js_string(text) if text is not None else 'null'):
        if cur and jlen(cur + ' ' + w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = cur + ' ' + w if cur else w
    if cur:
        lines.append(cur)
    return lines


def _xml_esc(s):
    s = '' if s is None else js_string(s)
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('"', '&quot;')


def _hex(colour):
    return HEX.get(colour) or HEX['yellow'] if isinstance(colour, str) else HEX['yellow']


def thematic_map(p, opts=None):
    """A fixed layout, so the same coding always draws the same map. Codes sit
    on the left and right of an outer ellipse, grouped by theme (largest theme
    first, from the top right), so every label has room; each theme sits
    inside at the middle of its codes, and codes that come up together are
    joined across the middle, as in a chord diagram. opts['data'] gives the
    layout; otherwise the map as an SVG string. Links need opts['minTurns']
    (2 if left out) turns with both codes."""
    o = opts or {}
    W, H = 1200, 780
    cx, cy = W / 2, H / 2 + 26
    f, cs, n = findings(p), code_stats(p), len(p['transcripts']) or 1
    groups = [{'id': th['id'], 'name': th['name'], 'colour': th['colour'], 'cases': th['cases'],
               'codes': [c for c in th['codes'] if c['segments']]} for th in f]
    total = sum(len(g['codes']) for g in groups)
    right, left, rc = [], [], 0
    for g in groups:
        if rc < total / 2:
            right.append(g)
            rc += len(g['codes'])
        else:
            left.append(g)

    def lay(lst, frm, to):
        slots = []
        for i, g in enumerate(lst):
            if i:
                slots.append(None)
            for c in g['codes']:
                slots.append({'code': c, 'theme': g})
        return [{'code': sl['code'], 'theme': sl['theme'], 'angle': frm + (to - frm) * (i + 0.5) / len(slots)}
                for i, sl in enumerate(slots) if sl]
    deg = math.pi / 180
    placed = lay(right, -62 * deg, 62 * deg) + lay(left, 118 * deg, 242 * deg)
    nodes, pos = [], {}
    for pl in placed:
        a, c = pl['angle'], pl['code']
        cases = cs[c['id']]['caseCount']
        node = {'id': c['id'], 'name': c['name'], 'theme': pl['theme']['id'], 'colour': pl['theme']['colour'],
                'cases': cases, 'r': js_round(6 + 9 * math.sqrt(cases / n), 1),
                'x': js_round(cx + 350 * math.cos(a), 1), 'y': js_round(cy + 285 * math.sin(a), 1),
                'side': 'start' if math.cos(a) >= 0 else 'end', 'angle': a}
        nodes.append(node)
        pos[c['id']] = node
    themes = []
    for g in groups:
        sx = sy = 0
        for c in g['codes']:
            sx += math.cos(pos[c['id']]['angle'])
            sy += math.sin(pos[c['id']]['angle'])
        a = math.atan2(sy, sx) if g['codes'] else 0
        single = len(groups) == 1
        themes.append({'id': g['id'], 'name': g['name'], 'colour': g['colour'], 'cases': g['cases'], 'codes': g['codes'],
                       'x': js_round(cx if single else cx + 170 * math.cos(a), 1),
                       'y': js_round(cy if single else cy + 165 * math.sin(a), 1)})
    min_turns = o.get('minTurns') or 2
    links = [x for x in cooccurrence(p) if x['turns'] >= min_turns and pos.get(x['a']) and pos.get(x['b'])]
    if o.get('data'):
        return {'width': W, 'height': H, 'themes': themes, 'codes': nodes, 'links': links}

    def num(v):
        return num_str(v)
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" font-family="Inclusive '
           'Sans, Arial, Helvetica, sans-serif">' % (W, H, W, H),
           '<title>' + _xml_esc(p['name']) + ': thematic map</title>',
           '<rect width="%d" height="%d" fill="#1e3a6f"/>' % (W, H),
           '<text x="24" y="36" fill="#eef3fc" font-size="20" font-weight="700">' + _xml_esc(p['name']) + '</text>',
           '<text x="24" y="60" fill="#bdc9e0" font-size="13">Themes with their codes. Circle size: participants who '
           'raised the code. Dashed lines join codes that come up together in ' + num(min_turns) + ' or more answers.'
           '</text>']
    for lk in links:
        a, b = pos[lk['a']], pos[lk['b']]
        mx, my = (a['x'] + b['x']) / 2, (a['y'] + b['y']) / 2
        qx, qy = js_round(mx + (cx - mx) * 0.75, 1), js_round(my + (cy - my) * 0.75, 1)
        out.append('<path d="M' + num(a['x']) + ' ' + num(a['y']) + ' Q' + num(qx) + ' ' + num(qy) + ' ' + num(b['x'])
                   + ' ' + num(b['y']) + '" fill="none" stroke="#eef3fc" stroke-opacity="0.55" stroke-width="'
                   + num(js_round(1 + lk['turns'] * 0.6, 1)) + '" stroke-dasharray="5 5"/>')
    for th in themes:
        for c in th['codes']:
            nd = pos[c['id']]
            out.append('<line x1="' + num(th['x']) + '" y1="' + num(th['y']) + '" x2="' + num(nd['x']) + '" y2="'
                       + num(nd['y']) + '" stroke="' + _hex(th['colour']) + '" stroke-width="2" stroke-opacity="0.7"/>')
    for th in themes:
        lines = wrap_words(th['name'] or 'Untitled theme', 16)
        count = num(th['cases']) + ' of ' + num(n) + ' people'
        longest = js_max([jlen(ln) for ln in lines])
        w = max((longest if longest is not None else -math.inf) * 8.6, jlen(count) * 6.4) + 28
        h = len(lines) * 19 + 32
        x, y = js_round(th['x'] - w / 2, 1), js_round(th['y'] - h / 2, 1)
        out.append('<g><rect x="' + num(js_round(x + 4, 1)) + '" y="' + num(js_round(y + 6, 1)) + '" width="'
                   + num(js_round(w, 1)) + '" height="' + num(h) + '" rx="4" fill="#0b1934" fill-opacity="0.45"/>')
        out.append('<rect x="' + num(x) + '" y="' + num(y) + '" width="' + num(js_round(w, 1)) + '" height="' + num(h)
                   + '" rx="4" fill="' + _hex(th['colour']) + '"/>')
        for i, ln in enumerate(lines):
            out.append('<text x="' + num(th['x']) + '" y="' + num(js_round(y + 22 + i * 19, 1)) + '" text-anchor="middle" '
                       'fill="#0f1d38" font-size="16" font-weight="700">' + _xml_esc(ln) + '</text>')
        out.append('<text x="' + num(th['x']) + '" y="' + num(js_round(y + h - 9, 1)) + '" text-anchor="middle" '
                   'fill="#2c2a12" font-size="12">' + count + '</text></g>')
    for nd in nodes:
        out.append('<circle cx="' + num(js_round(nd['x'] + 2, 1)) + '" cy="' + num(js_round(nd['y'] + 3, 1)) + '" r="'
                   + num(nd['r']) + '" fill="#0b1934" fill-opacity="0.45"/>')
        out.append('<circle cx="' + num(nd['x']) + '" cy="' + num(nd['y']) + '" r="' + num(nd['r']) + '" fill="'
                   + _hex(nd['colour']) + '" stroke="#0f1d38" stroke-width="1.5"/>')
        tx = nd['x'] + math.cos(nd['angle']) * (nd['r'] + 8)
        ty = nd['y'] + math.sin(nd['angle']) * (nd['r'] + 6)
        lines = wrap_words(js_string(nd['name']) + ' (' + num(nd['cases']) + ')', 22)
        for i, ln in enumerate(lines):
            out.append('<text x="' + num(js_round(tx, 1)) + '" y="' + num(js_round(ty + 4 + (i - (len(lines) - 1) / 2) * 15, 1))
                       + '" text-anchor="' + nd['side'] + '" fill="#eef3fc" font-size="13">' + _xml_esc(ln) + '</text>')
    out.append('</svg>')
    return '\n'.join(out)


# ----------------------------------------------------------------------
# A coding pack for a colleague, and their project back as second coder
# ----------------------------------------------------------------------
def _json_copy(x):
    """JSON.parse(JSON.stringify(x))."""
    return json.loads(json.dumps(plain(_clean_copy(x))))


def _js_str(v):
    """String(v) for a value read from JSON."""
    if v is None:
        return 'null'
    if isinstance(v, bool):
        return 'true' if v else 'false'
    if isinstance(v, (int, float)):
        return num_str(v)
    if isinstance(v, list):
        return ','.join('' if x is None else _js_str(x) for x in v)
    if isinstance(v, dict):
        return '[object Object]'
    return v


def anonymised_copy(p):
    """The same study with names already replaced and nothing coded: sentence
    numbers stay the same, so a colleague's coding lines up with yours."""
    c = _json_copy({'codebook': p['codebook'], 'attributes': p['attributes'], 'guide': p.get('guide')})
    out = new_project(p['name'] + ' (coding pack)')
    out['codebook'] = c['codebook']
    out['attributes'] = c['attributes']
    out['guide'] = c['guide'] or []
    for k in ('base', 'run', 'threshold'):
        out['settings'][k] = p['settings'].get(k)
    if 'seq' in p:
        out['seq'] = p['seq']
    out['pack'] = {'from': p['name'], 'transcripts': len(p['transcripts'])}
    trs = []
    for t in p['transcripts']:
        x = _json_copy(t)
        for sp in x['speakers']:
            sp['label'] = speaker_name(p, t, sp['id'], True)
            sp['aliases'] = []
            sp['fixed'] = True
        for u in x['turns']:
            u['text'] = redact(p, u['text'])
        for sn in x['sentences']:
            sn['text'] = redact(p, sn['text'])
        attrs = x.get('attrs')
        if isinstance(attrs, dict):
            for k in list(attrs):
                attrs[k] = redact(p, _js_str(attrs[k]))
        x['file'] = t['pid'] + '.txt'
        x['name'] = t['pid']
        x['pidFixed'] = True
        x['decisions'], x['skipped'], x['warnings'] = [], [], []
        trs.append(x)
    out['transcripts'] = trs
    out['redactions'] = []
    return out


def pack_readme(p):
    return '\r\n'.join([
        p['name'] + ': coding pack', '',
        'Thank you for being the second coder. The transcripts here have names, organisations and contact details '
        'replaced.', '',
        'The easiest way: open In their words, choose "Open a project" and pick starter-project.itw.json.',
        'Code every transcript with the codebook (do not rename codes; add a new code only if nothing fits, and say '
        'why in a memo),',
        'then choose "Save project" and send the saved .itw.json file back.', '',
        'Or, in a spreadsheet: fill in coding-template.csv, one row per quote, copying each quote exactly from the '
        'files in transcripts/,',
        'with the participant (P01, P02 ...) and one code name from codebook.csv. Save it as CSV and send it back.', '',
        'Please do not talk to the first coder about the coding until you have finished: the point is two independent '
        'readings.', ''])


def coding_pack_files(p, now=None):
    """(name, text) for every file in the coding pack, in the app's order."""
    a = anonymised_copy(p)
    files = [('README.txt', '\ufeff' + pack_readme(p)), ('starter-project.itw.json', to_json(a, now)),
             ('codebook.csv', codebook_csv(a)),
             ('coding-template.csv', to_csv([['Participant', 'Code', 'Quote', 'Memo'],
                                             [a['transcripts'][0]['pid'] if a['transcripts'] else 'P01',
                                              a['codebook']['codes'][0]['name'] if a['codebook']['codes'] else 'Code name',
                                              'Copy the words exactly as they appear in the transcript.',
                                              'Optional note']]))]
    for t in a['transcripts']:
        files.append(('transcripts/' + t['pid'] + '.txt', '\ufeff' + transcript_text(a, t, False)))
    return files


def coding_pack(p, now=None):
    """The coding pack as a zip: instructions, a starter project, the codebook,
    a coding template and one anonymised text file per transcript."""
    return make_zip(coding_pack_files(p, now))


def import_second_project(p, text, name=None):
    """A colleague's saved project as the second coder: their excerpts are
    placed by participant number and sentence, so no quote is searched for."""
    q = from_json(text)
    items, warnings, code_map, names, line = [], [], {}, [], 0
    by_pid = {}
    for t in p['transcripts']:
        by_pid[t['pid']] = t
    usable = {}
    for t in q['transcripts']:
        mine = by_pid.get(t['pid'])
        if not mine:
            warnings.append({'line': 0, 'text': t['pid'],
                             'reason': 'No transcript ' + t['pid'] + ' in your study, so their coding of it is left out'})
            continue
        if len(mine['sentences']) != len(t['sentences']):
            warnings.append({'line': 0, 'text': t['pid'],
                             'reason': '%s has %d sentences in their copy and %d in yours, so their coding of it is '
                                       'left out' % (t['pid'], len(t['sentences']), len(mine['sentences']))})
            continue
        usable[t['id']] = mine
    for sg in q['segments']:
        mine = usable.get(sg['tid'])
        c = code_by_id(q, sg['code'])
        th = theme_by_id(q, c.get('theme')) if c else None
        if not mine or not c:
            continue
        line += 1
        quote = [mine['sentences'][k]['text'] for k in range(sg['from'], sg['to'] + 1)]
        items.append({'line': line, 'ref': mine['pid'], 'refTid': mine['id'], 'theirCode': c['name'],
                      'theme': th['name'] if th else '', 'quote': redact(p, ' '.join(quote)), 'memo': sg.get('memo') or '',
                      'status': 'exact', 'score': 1, 'tid': mine['id'], 'from': sg['from'], 'to': sg['to'],
                      'elsewhere': False, 'closest': None, 'source': 'project'})
        if c['name'] not in code_map:
            m = map_code_name(p, c['name'], th['name'] if th else '')
            code_map[c['name']] = m['code']
            names.append({'name': c['name'], 'theme': th['name'] if th else '', 'score': m['score'],
                          'weak': bool(m.get('weak'))})
    p['second'] = {'name': name or 'Second coder', 'items': items, 'codeMap': code_map, 'codeNames': names,
                   'resolved': {}, 'warnings': warnings, 'source': 'project'}
    compare_second(p)
    return p['second']


# ----------------------------------------------------------------------
# Searching every transcript (keyword in context) and coding the hits
# ----------------------------------------------------------------------
_RE_QUERY = jsre(r'"([^"]+)"|(\S+)')
_RE_OR_AND = jsre(r'^(or|and)$', 'i')
_RE_STAR_END = jsre(r'\*$')
_RE_WORD_SPAN = re.compile("[A-Za-z0-9\u00c0-\u024f]+(?:['\u2019][A-Za-z0-9\u00c0-\u024f]+)*")
_RE_KWIC_HEAD = jsre(r'^\S*\s')
_RE_KWIC_TAIL = jsre(r'\s\S*$')


def parse_query(q):
    """Terms separated by spaces are alternatives ("budget funding" finds
    either); "quoted words" must appear together; a trailing * matches any
    ending; OR and AND are ignored."""
    terms = []
    for m in _RE_QUERY.finditer(js_string(q) if q else ''):
        raw = m.group(1) if m.group(1) is not None else m.group(2)
        if _RE_OR_AND.search(raw):
            continue
        words = tokens(raw)
        if not words:
            continue
        prefix = m.group(1) is None and bool(_RE_STAR_END.search(raw)) and len(words) == 1
        terms.append({'text': _RE_STAR_END.sub('', raw, count=1), 'seq': [words[0]] if prefix else [stem(w) for w in words],
                      'prefix': prefix})
    return terms


@functools.lru_cache(maxsize=4096)
def _word_spans(text):
    astral = astral_positions(text)

    def unit(i):
        return i + bisect.bisect_left(astral, i) if astral else i
    out = []
    for m in _RE_WORD_SPAN.finditer(text):
        w = m.group(0).lower().replace('\u2019', "'")
        out.append((unit(m.start()), unit(m.end()), w, stem(w)))
    return tuple(out)


_RE_NOT_ASCII_ALNUM = re.compile('[^a-z0-9]+')


@functools.lru_cache(maxsize=1 << 18)
def _search_forms(text):
    """The sentence in lower case, and with everything but a to z and digits
    taken out: a quick test of whether a term could match at all."""
    low = text.lower()
    return low.replace('\u2019', "'"), _RE_NOT_ASCII_ALNUM.sub('', low)


def _could_match(term, text):
    # A word's stem is the start of its letters and digits (plus a "y" for
    # "-ies" and "-ied"), and a prefix is the start of the word itself.
    first = term['seq'][0]
    low, letters = _search_forms(text)
    if term['prefix']:
        return first in low
    return (first[:-1] if first.endswith('y') else first) in letters


def word_spans(text):
    """Each word with its start and end (in UTF-16 units, as the app counts),
    lower case and stem."""
    return [{'start': a, 'end': b, 'word': w, 'stem': st} for a, b, w, st in _word_spans(js_string(text))]


def search(p, query, opts=None):
    """Every sentence (participants' only, unless opts['interviewer']) that
    has any of the query's terms, with where they are and the codes on it."""
    o = opts or {}
    terms, hits, idx = parse_query(query), [], sentence_index(p)
    if not terms:
        return {'terms': terms, 'hits': hits, 'cases': 0, 'byCase': {}}
    for t in p['transcripts']:
        for si, sn in enumerate(t['sentences']):
            if not o.get('interviewer') and not is_participant_sentence(t, si):
                continue
            text = js_string(sn['text'])
            if not any(_could_match(term, text) for term in terms):
                continue
            ws, spans, found = _word_spans(text), [], []
            for term in terms:
                seq, n = term['seq'], len(term['seq'])
                for i in range(len(ws) - n + 1):
                    ok = True
                    for j in range(n):
                        w = ws[i + j]
                        if (not w[2].startswith(seq[0])) if term['prefix'] else w[3] != seq[j]:
                            ok = False
                            break
                    if ok:
                        spans.append([ws[i][0], ws[i + n - 1][1]])
                        if term['text'] not in found:
                            found.append(term['text'])
            if not spans:
                continue
            spans.sort(key=lambda sp: (sp[0], sp[1]))
            merged = []
            for sp in spans:
                if merged and sp[0] <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], sp[1])
                else:
                    merged.append(list(sp))
            codes = []
            for i in idx.get(t['id'] + ':' + str(si), []):
                if p['segments'][i]['code'] not in codes:
                    codes.append(p['segments'][i]['code'])
            hits.append({'tid': t['id'], 's': si, 'spans': merged, 'terms': found, 'codes': codes})
    by_case = {}
    for h in hits:
        by_case[h['tid']] = by_case.get(h['tid'], 0) + 1
    return {'terms': terms, 'hits': hits, 'cases': len(by_case), 'byCase': by_case}


def kwic(p, hit, anon, width=None):
    """The hit with a few words either side, in parts so the match can be
    marked. Names are replaced in the whole sentence first, and the match
    moves with them (a match inside a name becomes the whole replacement)."""
    t = transcript_by_id(p, hit['tid'])
    text, w, parts, pos, spans = t['sentences'][hit['s']]['text'], width or 60, [], 0, hit['spans']
    if anon:
        rs = redact_spans(p, text, spans)
        text, spans = rs['text'], rs['spans']
    for sp in spans:
        parts.append({'text': js_slice(text, pos, sp[0]), 'hit': False})
        parts.append({'text': js_slice(text, sp[0], sp[1]), 'hit': True})
        pos = sp[1]
    parts.append({'text': js_slice(text, pos), 'hit': False})
    if jlen(parts[0]['text']) > w:
        parts[0]['text'] = '\u2026' + _RE_KWIC_HEAD.sub('', js_slice(parts[0]['text'], -w), count=1)
    last = parts[-1]
    if jlen(last['text']) > w:
        last['text'] = _RE_KWIC_TAIL.sub('', js_slice(last['text'], 0, w), count=1) + '\u2026'
    turn = t['turns'][t['sentences'][hit['s']]['turn']]
    return {'pid': t['pid'], 'time': fmt_time(turn['start']), 'parts': parts}


def code_hits(p, hits, code):
    """Code each hit's sentence (one-sentence excerpts) unless it already has the code."""
    added, idx = 0, sentence_index(p)
    for h in hits:
        if not any(p['segments'][i]['code'] == code for i in idx.get(h['tid'] + ':' + str(h['s']), [])):
            p['segments'].append({'tid': h['tid'], 'from': h['s'], 'to': h['s'], 'code': code, 'memo': '', 'star': False,
                                  'origin': 'search'})
            added += 1
    normalise_segments(p)
    return added


def search_rows(p, query, opts=None):
    """The rows of search_csv, the header first."""
    anon, r = p['settings'].get('anonymise'), search(p, query, opts)
    rows = [['Participant', 'Time', 'Sentence', 'Matched', 'Codes already on it']]
    for h in r['hits']:
        t = transcript_by_id(p, h['tid'])
        turn, text = t['turns'][t['sentences'][h['s']]['turn']], t['sentences'][h['s']]['text']
        names = []
        for c in h['codes']:
            cd = code_by_id(p, c)
            names.append(cd['name'] if cd else c)
        rows.append([t['pid'], fmt_time(turn['start']), redact(p, text) if anon else text, '; '.join(h['terms']),
                     '; '.join(names)])
    return rows


def search_csv(p, query, opts=None):
    return to_csv(search_rows(p, query, opts))


# ----------------------------------------------------------------------
# The interview guide: which questions each interview asked, and the
# answers to each question side by side
# ----------------------------------------------------------------------
GUIDE_COLS = [('text', ['question', 'questions', 'guide question', 'text', 'wording']),
              ('topic', ['topic', 'section', 'area', 'theme'])]
_RE_GUIDE_CSV_HEAD = jsre(r'\b(questions?|wording)\b')
_RE_GUIDE_INDENT = jsre(r'^(\s{2,}|\t)')
_RE_GUIDE_MARK = jsre(r'^\s*(?:[-*\u2022+]|q?\d+[.):]|q\d*[.:])\s*', 'i')
_RE_GUIDE_NUMBERED = jsre(r'^\s*(?:[-*\u2022+]|q?\d+[.):]|q\d*[.:])\s', 'i')
_RE_GUIDE_LABEL = jsre(r'^question\s*\d+\s*[.:)]\s*', 'i')
_RE_GUIDE_PROMPT = jsre(r'^(prompts?|probes?|follow[ -]?ups?)\s*:', 'i')
_RE_GUIDE_QUESTION = jsre(r'\?\s*$')


def parse_guide(text):
    """An interview guide: a table with a Question column, or a list where
    numbered, bulleted or Q-labelled lines (or any line ending in a question
    mark) are questions; prompts, probes and indented follow-ups belong to
    the question above, and other lines are read as headings."""
    t = _RE_TRAILING_WS.sub('', norm_newlines(strip_bom(js_string(text) if text else '')), count=1)
    first = t.split('\n')[0]
    warnings, out = [], []
    if _RE_DELIM.search(first) and _RE_GUIDE_CSV_HEAD.search(norm_key(first)):
        rows = parse_csv(t)
        cols = guess_columns(rows[0], GUIDE_COLS)
        for i, r in enumerate(rows[1:]):
            q = squash(_at(r, cols['text']) or '')
            if q:
                out.append({'text': q, 'topic': squash(_at(r, cols['topic']) or '') if cols['topic'] >= 0 else ''})
            else:
                warnings.append({'line': i + 2, 'text': js_slice(', '.join(r), 0, 80), 'reason': 'No question in this row'})
    else:
        for i, l in enumerate(t.split('\n')):
            if not trim(l):
                continue
            indented = _RE_GUIDE_INDENT.search(l)
            body = squash(_RE_GUIDE_LABEL.sub('', _RE_GUIDE_MARK.sub('', l, count=1), count=1))
            if _RE_GUIDE_PROMPT.search(body) or (indented and out):
                continue  # prompts belong to the question above
            if not _RE_GUIDE_NUMBERED.search(l) and not _RE_GUIDE_QUESTION.search(body):
                warnings.append({'line': i + 1, 'text': js_slice(body, 0, 80), 'reason': 'Read as a heading, not a question'})
                continue
            out.append({'text': body, 'topic': ''})
    return {'guide': [{'id': 'q' + str(i + 1), 'n': i + 1, 'text': q['text'], 'topic': q['topic']} for i, q in enumerate(out)],
            'warnings': warnings}


@functools.lru_cache(maxsize=4096)
def _stem_list(text):
    return tuple(stems(text))


def guide_score(q, turn_text):
    """How far an interviewer's turn asks a guide question: 0.7 x the share of
    the question's stems in the turn plus 0.3 x their Dice overlap."""
    a_set, b_set = set(), set()
    a = both = b = 0
    for x in _stem_list(js_string(q)):
        if x not in a_set:
            a_set.add(x)
            a += 1
    for x in _stem_list(js_string(turn_text)):
        if x not in b_set:
            b_set.add(x)
            b += 1
            if x in a_set:
                both += 1
    if not a or not b:
        return 0
    return js_round(0.7 * both / a + 0.3 * 2 * both / (a + b), 4)


def match_guide(p, t):
    """Each guide question matched to the interviewer turn that asks it, best
    matches first and one turn per question; matches set by hand (an
    interviewer turn's number, or -1 for "not asked") come first, and any
    other hand-set value is matched afresh. The answer runs from that turn
    to the next turn that asks another guide question."""
    g = p.get('guide') or []
    gm = p.get('guideMap')
    fixed = gm.get(t['id']) if isinstance(gm, dict) else None
    fixed = fixed if isinstance(fixed, dict) else {}
    by_q, used_turn, pairs = {}, {}, []
    for q in g:
        f = fixed.get(q['id'])
        if f is None:
            continue
        if isinstance(f, (int, float)) and not isinstance(f, bool):
            spf = speaker_of(t, t['turns'][int(f)]['speaker']) if 0 <= f < len(t['turns']) and f == math.floor(f) else None
            if spf and spf.get('role') == 'interviewer':
                by_q[q['id']] = {'turn': int(f), 'score': 1, 'set': True}
                used_turn[int(f)] = q['id']
            elif f < 0:
                by_q[q['id']] = None  # set by hand as not asked
            # any other value (a participant's turn, a turn that no longer exists) is matched afresh
        elif (1 if f is True else 0 if f is False else to_num(f) if isinstance(f, str) else math.nan) < 0:
            by_q[q['id']] = None  # as the app compares a text "-1" with 0
    for ti, turn in enumerate(t['turns']):
        sp = speaker_of(t, turn['speaker'])
        if not sp or sp.get('role') != 'interviewer':
            continue
        for q in g:
            sc = guide_score(q['text'], turn['text'])
            if sc >= 0.4:
                pairs.append({'q': q['id'], 'turn': ti, 'score': sc})
    pairs.sort(key=cmp_key(lambda x, y: chain(y['score'] - x['score'], x['turn'] - y['turn'],
                                              -1 if str_lt(x['q'], y['q']) else 1 if str_lt(y['q'], x['q']) else 0)))
    for x in pairs:
        if x['q'] not in by_q and not used_turn.get(x['turn']):
            by_q[x['q']] = {'turn': x['turn'], 'score': x['score']}
            used_turn[x['turn']] = x['q']
    by_q = {k: v for k, v in by_q.items() if v is not None}
    starts = sorted(used_turn)
    for m in by_q.values():
        nxt = len(t['turns'])
        for st in starts:
            if m['turn'] < st < nxt:
                nxt = st
        answer, k = [], m['turn'] + 1
        while k < nxt:
            sp = speaker_of(t, t['turns'][k]['speaker'])
            if sp and sp.get('role') == 'participant':
                answer.append(k)
            k += 1
        m['answer'] = answer
        m['from'] = t['turns'][answer[0]]['s0'] if answer else None
        m['to'] = t['turns'][answer[-1]]['s0'] + t['turns'][answer[-1]]['n'] - 1 if answer else None
    return by_q


def guide_coverage(p):
    """For each question, how many interviews asked it and which did not; for
    each interview, the questions asked, missed and asked out of order."""
    g, order = p.get('guide') or [], case_order(p)['order']
    per = {tid: match_guide(p, transcript_by_id(p, tid)) for tid in order}
    questions = [{'id': q['id'], 'n': q['n'], 'text': q['text'], 'asked': sum(1 for tid in order if per[tid].get(q['id'])),
                  'of': len(order), 'missing': [tid for tid in order if not per[tid].get(q['id'])]} for q in g]
    cases = []
    for tid in order:
        m = per[tid]
        seq = [m[q['id']]['turn'] for q in g if m.get(q['id'])]
        out_of_order = sum(1 for i in range(1, len(seq)) if seq[i] < seq[i - 1])
        cases.append({'tid': tid, 'asked': len(seq), 'missing': [q['id'] for q in g if not m.get(q['id'])],
                      'outOfOrder': out_of_order, 'matches': m})
    return {'questions': questions, 'cases': cases, 'order': order}


def answers_to(p, qid, anon, cov=None):
    """Every interview's answer to one question, with the codes in it."""
    cov, idx = cov or guide_coverage(p), sentence_index(p)
    out = []
    for tid in cov['order']:
        t = transcript_by_id(p, tid)
        m = next(c for c in cov['cases'] if c['tid'] == tid)['matches'].get(qid)
        if not m:
            out.append({'tid': tid, 'asked': False, 'question': '', 'answer': '', 'codes': []})
            continue
        codes = []
        if m['from'] is not None:
            for k in range(m['from'], m['to'] + 1):
                for i in idx.get(tid + ':' + str(k), []):
                    c = p['segments'][i]['code']
                    if c not in codes:
                        codes.append(c)
        text = ' '.join(t['turns'][k]['text'] for k in m['answer'])
        asked = t['turns'][m['turn']]['text']
        out.append({'tid': tid, 'asked': True, 'question': redact(p, asked) if anon else asked,
                    'answer': redact(p, text) if anon else text, 'words': word_count(text), 'codes': codes,
                    'score': m['score'], 'from': m['from'], 'to': m['to']})
    return out


def question_codes(p, cov=None):
    """Which codes come up in the answers to which question (segment counts)."""
    cov = cov or guide_coverage(p)
    out = {q['id']: {} for q in (p.get('guide') or [])}
    for c in cov['cases']:
        for qid, m in c['matches'].items():
            if m['from'] is None:
                continue
            for s in p['segments']:
                if s['tid'] != c['tid'] or s['to'] < m['from'] or s['from'] > m['to']:
                    continue
                out[qid][s['code']] = out[qid].get(s['code'], 0) + 1
    return out


def set_guide_match(p, tid, qid, turn):
    """Set by hand which turn asks a question (-1 for not asked); None clears it."""
    gm = p.setdefault('guideMap', {})
    m = gm.setdefault(tid, {})
    if turn is None or turn == '':
        m.pop(qid, None)
    else:
        m[qid] = to_num(turn)


def guide_csv(p, cov=None):
    """One row per question, one column per participant, the answers in the cells."""
    anon, cov = p['settings'].get('anonymise'), cov or guide_coverage(p)
    rows = [['Question'] + [transcript_by_id(p, tid)['pid'] for tid in cov['order']]]
    for q in p.get('guide') or []:
        ans = answers_to(p, q['id'], anon, cov)
        rows.append([num_str(q['n']) + '. ' + q['text']]
                    + [(a['answer'] or '(no answer)') if a['asked'] else '(not asked)' for a in ans])
    return to_csv(rows)


# ----------------------------------------------------------------------
# Writing up
# ----------------------------------------------------------------------
def attribution(p, t):
    mode = p['settings'].get('attribution') or 'pid'
    if mode == 'pid' or not p['attributes']['names']:
        return t['pid']
    v = squash(t['attrs'].get(mode) or '')
    return t['pid'] + ', ' + v if v else t['pid']


def pick_quotes(p, theme_id, limit):
    """Starred excerpts first; otherwise one well-sized excerpt (near 28 words)
    per participant, spread across the theme's codes."""
    segs = [(i, s) for i, s in enumerate(p['segments'])
            if (code_by_id(p, s['code']) or {}).get('theme') == theme_id and code_by_id(p, s['code'])]
    starred = [i for i, s in segs if s.get('star')]
    if starred:
        return starred
    scored = []
    for i, s in segs:
        w = word_count(segment_text(p, s, False))
        scored.append({'i': i, 'tid': s['tid'], 'code': s['code'],
                       'fit': abs(w - 28) + (30 if w < 10 else 0) + (30 if w > 70 else 0)})
    corder = {}
    for i, c in enumerate(p['codebook']['codes']):
        corder[c['id']] = i
    scored.sort(key=cmp_key(lambda a, b: chain(a['fit'] - b['fit'], sub(corder.get(a['code']), corder.get(b['code'])),
                                               a['i'] - b['i'])))
    out, used_case, used_code = [], {}, {}
    for x in scored:
        if len(out) < limit and not used_case.get(x['tid']) and not used_code.get(x['code']):
            out.append(x['i'])
            used_case[x['tid']] = used_code[x['code']] = True
    for x in scored:
        if len(out) < limit and not used_case.get(x['tid']) and x['i'] not in out:
            out.append(x['i'])
            used_case[x['tid']] = True
    return out


def prevalence_text(n, of):
    if not of:
        return ''
    if n == of:
        return 'Raised by all ' + str(of) + ' participants'
    return 'Raised by ' + str(n) + ' of ' + str(of) + ' participants'


def findings(p):
    """Themes with any coding, most widely raised first, with their codes and
    up to three quotes each."""
    ts, cs, n = theme_stats(p), code_stats(p), len(p['transcripts'])
    themes = []
    for th in p['codebook']['themes']:
        codes = [{'id': c['id'], 'name': c['name'], 'definition': c.get('definition'), 'cases': cs[c['id']]['caseCount'],
                  'segments': cs[c['id']]['segments']} for c in p['codebook']['codes'] if c.get('theme') == th['id']]
        quotes = []
        for i in pick_quotes(p, th['id'], 3):
            s = p['segments'][i]
            t = transcript_by_id(p, s['tid'])
            turn = t['turns'][t['sentences'][s['from']]['turn']]
            quotes.append({'seg': i, 'text': segment_text(p, s, p['settings'].get('anonymise')), 'who': attribution(p, t),
                           'time': fmt_time(turn['start']), 'code': s['code']})
        themes.append({'id': th['id'], 'name': th['name'], 'colour': th.get('colour'), 'cases': ts[th['id']]['caseCount'],
                       'segments': ts[th['id']]['segments'], 'of': n,
                       'prevalence': prevalence_text(ts[th['id']]['caseCount'], n), 'codes': codes, 'quotes': quotes})
    themes = [t for t in themes if t['segments'] > 0]
    themes.sort(key=cmp_key(lambda a, b: chain(b['cases'] - a['cases'], b['segments'] - a['segments'])))
    return themes


def _median(a):
    if not a:
        return None
    m = len(a) // 2
    return a[m] if len(a) % 2 else (a[m - 1] + a[m]) / 2


def _pl(k, one, many):
    return num_str(k) + ' ' + (one if k == 1 else many)


def methods_paragraph(p):
    """A draft method paragraph: data, coding, saturation, and agreement with
    a second coder as it stood before any discussion."""
    n = len(p['transcripts'])
    if not n:
        return ''
    mins = sorted((t['lastTime'] / 60 for t in p['transcripts'] if t.get('lastTime') is not None))
    wds = sorted(t['words'] for t in p['transcripts'])
    parts = []
    used = code_stats(p)
    used_codes = sum(1 for c in p['codebook']['codes'] if used[c['id']]['segments'])
    used_themes = len(findings(p))
    mm = max(1, math_round(_median(mins))) if mins else 0
    parts.append(_pl(n, 'interview transcript was', 'interview transcripts were') + ' analysed'
                 + (' (median length ' + _pl(mm, 'minute', 'minutes') + ', ' + locale_int(math_round(_median(wds)))
                    + ' words)' if mins else '') + '.')
    hidden = sum(1 for e in (p.get('redactions') or []) if e.get('on'))
    parts.append(('Transcripts were anonymised, with names, organisations and contact details replaced, and coded'
                  if p['settings'].get('anonymise') and hidden else 'Transcripts were coded')
                 + ' sentence by sentence against a codebook of ' + _pl(used_codes, 'code', 'codes') + ' grouped into '
                 + _pl(used_themes, 'theme', 'themes') + '.')
    sat = saturation(p)
    if sat['enough'] and sat['reachedBy'] is not None:
        parts.append('Following Guest, Namey and Chen (2020), with a base of ' + num_str(sat['base']) + ' interviews and '
                     'runs of ' + num_str(sat['run']) + ', new codes fell to ' + num_str(math_round(sat['threshold'] * 100))
                     + '% or less of the base after interview ' + num_str(sat['reachedBy']) + ', in order of '
                     + sat['by'] + '.')
    elif sat['enough']:
        parts.append('Following Guest, Namey and Chen (2020), with a base of ' + num_str(sat['base']) + ' interviews and '
                     'runs of ' + num_str(sat['run']) + ', no run fell to ' + num_str(math_round(sat['threshold'] * 100))
                     + '% new codes or less, so code saturation was not shown.')
    bf = before_of(p)
    if bf and bf['pooled'] is not None:
        dl = disagreements(p)
        still = sum(1 for d in dl if not d['resolved'])
        settled = len(dl) - still
        parts.append('A second coder (' + p['second']['name'] + ') coded ' + str(len(bf['transcripts'])) + ' of the '
                     + str(n) + ' transcripts; before any discussion, agreement at sentence level gave a pooled '
                     'Cohen\u2019s kappa of ' + to_fixed(bf['pooled'], 2) + ' across codes (' + bf['pooledLabel']
                     + ' on the Landis and Koch scale).')
        if dl:
            if still:
                parts.append('Of ' + _pl(len(dl), 'disagreement', 'disagreements') + ', ' + str(settled) + ' '
                             + ('has' if settled == 1 else 'have') + ' been discussed and settled and ' + str(still) + ' '
                             + ('is' if still == 1 else 'are') + ' still open.')
            else:
                parts.append(('The one disagreement was' if len(dl) == 1 else 'All ' + str(len(dl)) + ' disagreements were')
                             + ' discussed and settled.')
    return ' '.join(parts)


def _excerpts(n):
    return str(n) + ' excerpt' + ('' if n == 1 else 's')


def findings_markdown(p):
    out = ['# ' + p['name'] + ': findings draft', '']
    meth = methods_paragraph(p)
    if meth:
        out += ['## Method', '', meth, '']
    for th in findings(p):
        out += ['## ' + th['name'], '', '_' + th['prevalence'] + ' (' + _excerpts(th['segments']) + ')._', '']
        for c in th['codes']:
            if c['segments']:
                out.append('- **' + c['name'] + '** (' + str(c['cases']) + ' of ' + str(th['of']) + '): '
                           + (c['definition'] or ''))
        out.append('')
        for q in th['quotes']:
            out += ['> \u201c' + q['text'] + '\u201d (' + q['who'] + ')', '']
    return '\n'.join(out)


def segments_csv(p):
    anon = p['settings'].get('anonymise')
    rows = [['Participant', 'Transcript', 'Speaker', 'Time', 'Theme', 'Code', 'Excerpt', 'Memo', 'Starred', 'How coded']]
    for s in p['segments']:
        t, c = transcript_by_id(p, s['tid']), code_by_id(p, s['code'])
        th = c and theme_by_id(p, c.get('theme'))
        turn = t['turns'][t['sentences'][s['from']]['turn']]
        rows.append([t['pid'], t['pid'] if anon else t['file'], speaker_name(p, t, turn['speaker'], anon),
                     fmt_time(turn['start']), th['name'] if th else '', c['name'] if c else s['code'],
                     segment_text(p, s, anon), redact(p, s.get('memo') or '') if anon else s.get('memo') or '',
                     'yes' if s.get('star') else '', s.get('origin')])
    return to_csv(rows)


def codebook_csv(p):
    cs = code_stats(p)
    rows = [['Theme', 'Code', 'Definition', 'Include when', 'Exclude when', 'Keywords', 'Colour', 'Excerpts',
             'Participants']]
    for th in p['codebook']['themes']:
        for c in p['codebook']['codes']:
            if c.get('theme') == th['id']:
                rows.append([th['name'], c['name'], c.get('definition'), c.get('include'), c.get('exclude'),
                             '; '.join(c['keywords']), th.get('colour'), cs[c['id']]['segments'],
                             cs[c['id']]['caseCount']])
    return to_csv(rows)


def matrix_csv(p):
    m, anon = matrix(p, 'theme'), p['settings'].get('anonymise')
    head = ['Participant'] + list(p['attributes']['names'])
    for th in p['codebook']['themes']:
        head += [th['name'] + ' (excerpts)', th['name'] + ' (summary)']
    rows = [head]
    for tid in m['rows']:
        t = transcript_by_id(p, tid)
        r = [t['pid']] + [t['attrs'].get(n) or '' for n in p['attributes']['names']]
        for th in p['codebook']['themes']:
            k = tid + '|' + th['id']
            note = p['notes'].get(k) or ''
            r += [len(m['cells'].get(k, [])), redact(p, note) if anon else note]
        rows.append(r)
    return to_csv(rows)


def _pct(v):
    return '' if v is None else to_fixed(v * 100, 1) + '%'


def agreement_csv(p):
    """Agreement code by code as it stood before any discussion."""
    sec = p.get('second')
    ag = before_of(p)
    rows = [['Code', 'Theme', 'Cohen kappa', 'Agreement', 'Strength', 'Both coded', 'Only you', 'Only second coder',
             'Neither']]
    if not ag:
        return to_csv(rows)
    for r in ag['codes']:
        c = code_by_id(p, r['code'])
        th = c and theme_by_id(p, c.get('theme'))
        rows.append([c['name'] if c else r['code'], th['name'] if th else '',
                     '' if r['kappa'] is None else to_fixed(r['kappa'], 2), _pct(r['agreement']), r['label'], r['both'],
                     r['onlyMine'], r['onlyTheirs'], r['neither']])
    rows.append(['All codes (pooled before discussion)', '', '' if ag['pooled'] is None else to_fixed(ag['pooled'], 2),
                 _pct(ag['pooledAgreement']), ag['pooledLabel'], '', '', '', ''])
    return to_csv(rows)


QUOTE_LABELS = {'exact': 'Word for word', 'near': 'Nearly word for word', 'paraphrase': 'Paraphrased',
                'missing': 'Not in any transcript'}


def quote_check_csv(p):
    rows = [['Line', 'Their reference', 'Their code', 'Your code', 'Quote', 'Found', 'Similarity', 'In transcript',
             'Closest passage']]
    if not p.get('second'):
        return to_csv(rows)
    anon = p['settings'].get('anonymise')
    for it in p['second']['items']:
        code = code_by_id(p, p['second']['codeMap'].get(it['theirCode']))
        t = transcript_by_id(p, it['tid']) if it.get('tid') else None
        cl = it.get('closest')
        cl_text = segment_text(p, {'tid': cl['tid'], 'from': cl['from'], 'to': cl['to']}, bool(anon)) \
            if cl and cl.get('tid') else ''
        rows.append([it['line'], redact(p, it['ref']) if anon else it['ref'], it['theirCode'],
                     code['name'] if code else '(not mapped)', redact(p, it['quote']) if anon else it['quote'],
                     QUOTE_LABELS[it['status']] + (' (in a different transcript)' if it.get('elsewhere') else ''),
                     num_str(math_round(it['score'] * 100)) + '%', t['pid'] if t else '',
                     '' if it['status'] == 'exact' else cl_text])
    return to_csv(rows)


def transcript_text(p, t, anon):
    lines = [(t['pid'] if anon else t['name']) + ' transcript', 'Source file: ' + ('(withheld)' if anon else t['file']), '']
    for turn in t['turns']:
        who = speaker_name(p, t, turn['speaker'], anon)
        time = fmt_time(turn['start'])
        lines += [who + (' [' + time + ']' if time else '') + ': ' + (redact(p, turn['text']) if anon else turn['text']), '']
    return '\r\n'.join(lines)


_RE_LAST_EXT = re.compile(r'\.[^.]+\Z')
_RE_BAD_FILE_CHARS = re.compile(r'[\\/:*?"<>|]+')


def transcript_files(p, anon):
    """(file name, text) for every transcript, named as the app names them in its zip."""
    used = dict.fromkeys(_PROTO, True)  # the model's plain object already "has" these names
    out = []
    for t in p['transcripts']:
        base = t['pid'] if anon else _RE_LAST_EXT.sub('', t['file'], count=1)
        name = unique_id(_RE_BAD_FILE_CHARS.sub('_', base), used) + '.txt'
        out.append((name, '\ufeff' + transcript_text(p, t, anon)))
    return out


def transcripts_zip(p, anon):
    return make_zip(transcript_files(p, anon))


# ----------------------------------------------------------------------
# Saving and opening projects
# ----------------------------------------------------------------------
def _clean_copy(obj):
    if isinstance(obj, dict):
        return {k: _clean_copy(v) for k, v in obj.items() if not callable(v)}
    if isinstance(obj, (list, tuple)):
        return [_clean_copy(v) for v in obj]
    return obj


def to_json(p, now=None):
    """The project as the app saves it (.itw.json), with the time it was saved."""
    copy = plain(_clean_copy(p))
    copy['app'] = APP
    copy['version'] = VERSION
    when = now or datetime.now(timezone.utc)
    copy['saved'] = when.strftime('%Y-%m-%dT%H:%M:%S') + 'Z'
    return json.dumps(copy, indent=1, ensure_ascii=False)


def _js_truthy(v):
    """Whether JavaScript counts a value from JSON as true: objects and lists
    always, numbers other than 0, strings other than empty."""
    return isinstance(v, (dict, list)) or bool(v)


def from_json(text):
    """Open a project saved by the app or the companion."""
    try:
        o = json.loads(strip_bom(text))
    except ValueError:
        raise ValueError('This is not a project file (it is not valid JSON).')
    if not isinstance(o, dict) or o.get('app') != APP:
        raise ValueError('This JSON file was not saved by In their words.')
    if isinstance(o.get('version'), (int, float)) and o['version'] > VERSION:
        raise ValueError('This project was saved by a newer version of In their words.')
    p = new_project(o.get('name'))
    for k in ('transcripts', 'segments', 'redactions', 'notes', 'rejected', 'done', 'log'):
        if o.get(k):
            p[k] = o[k]
    if o.get('codebook'):
        codes = o['codebook'].get('codes') or []
        for c in codes:
            c['keywords'] = c.get('keywords') or []
        p['codebook'] = {'themes': o['codebook'].get('themes') or [], 'codes': codes}
    if o.get('attributes'):
        p['attributes'] = {'names': o['attributes'].get('names') or []}
    if o.get('settings'):
        for k, v in o['settings'].items():
            p['settings'][k] = v
    p['second'] = o.get('second') or None
    if o.get('seq'):
        p['seq'] = o['seq']
    if _js_truthy(o.get('pack')):
        p['pack'] = o['pack']
    if isinstance(o.get('guide'), list):
        p['guide'] = [q for q in o['guide'] if q and isinstance(q, dict) and q.get('text')]
    if _js_truthy(o.get('guideMap')):
        p['guideMap'] = o['guideMap']
    for t in p['transcripts']:
        t['attrs'] = t.get('attrs') or {}
        t['warnings'] = t.get('warnings') or []
        t['skipped'] = t.get('skipped') or []
        t['decisions'] = t.get('decisions') or []
        t['noise'] = t.get('noise') or {'inaudible': 0, 'crosstalk': 0, 'lines': 0}
    ok = {t['id']: t for t in p['transcripts']}
    cok = {c['id']: True for c in p['codebook']['codes']}
    p['segments'] = [s for s in p['segments'] if ok.get(s.get('tid')) and cok.get(s.get('code'))
                     and s['from'] >= 0 and s['to'] < len(ok[s['tid']]['sentences']) and s['from'] <= s['to']]
    normalise_segments(p)
    return p


# ----------------------------------------------------------------------
# Sorting dropped files
# ----------------------------------------------------------------------
_RE_JSON_NAME = re.compile(r'\.json\Z')
_RE_TRANSCRIPT_NAME = re.compile(r'\.(vtt|srt|docx|md|markdown)\Z')
_RE_TABLE_NAME = re.compile(r'\.(csv|tsv)\Z')
_RE_TXT_NAME = re.compile(r'\.txt\Z')
_RE_TABLE_TEXT = re.compile('^[^\n]*[,\t;][^\n]*\n')
_RE_CODE_WORD = re.compile('code', re.I | re.A)


def classify(name, text):
    """What a file is: project, transcript, codebook, participants, coding or unknown."""
    lower = js_string(name).lower() if name else ''
    text = text or ''
    if _RE_JSON_NAME.search(lower):
        return 'project'
    if _RE_GUIDE_NAME.search(_RE_DASHES.sub(' ', lower)) and _RE_GUIDE_EXT.search(lower):
        return 'guide'
    if _RE_TRANSCRIPT_NAME.search(lower):
        return 'transcript'
    if _RE_TABLE_NAME.search(lower) or (_RE_TXT_NAME.search(lower) and _RE_TABLE_TEXT.search(text)
                                        and _RE_CODE_WORD.search(text.split('\n')[0])):
        rows = parse_csv(text)
        head = [norm_key(h) for h in (rows[0] if rows else [])]

        def has(lst):
            return any(h in lst or any((' ' + l + ' ') in (' ' + h + ' ') for l in lst) for h in head)
        has_code = has(['code', 'codes', 'sub theme', 'subtheme', 'node', 'nodes', 'label', 'labels', 'tag', 'tags'])
        if not has_code and has(['name', 'title']) and has([
                'definition', 'what we mean', 'what it means', 'include when', 'exclude when', 'inclusion criteria',
                'exclusion criteria', 'use when', 'use it when', 'do not use when', 'keywords', 'trigger words']):
            has_code = True
        has_quote = has(['quote', 'excerpt', 'supporting quote', 'extract', 'passage', 'coded text', 'evidence',
                         'verbatim'])
        if has_code and has_quote:
            return 'coding'
        # A table of codes against transcripts but with no quotes is someone's
        # coding missing its evidence, not a codebook: it is refused with a warning.
        if (has_code and has(['transcript', 'participant', 'file', 'interview', 'source', 'document', 'respondent'])
                and not has(['definition', 'description', 'theme', 'keywords', 'include', 'exclude'])):
            return 'coding'
        if has_code:
            return 'codebook'
        if has(['speaker']) and has(['text', 'utterance', 'transcript', 'caption']):
            return 'transcript'
        if len(head) >= 2:
            return 'participants'
        return 'unknown'
    if _RE_TXT_NAME.search(lower) or '.' not in lower:
        return 'transcript'
    return 'unknown'


_RANK = {'project': 0, 'transcript': 1, 'codebook': 2, 'participants': 3, 'guide': 3, 'coding': 4, 'second': 5,
         'unknown': 6}
_RE_GUIDE_NAME = jsre(r'(^|[^a-z])(guide|topic guide|questions|interview schedule|protocol)([^a-z]|$)')
_RE_DASHES = re.compile('[_\\-]+')
_RE_GUIDE_EXT = re.compile(r'\.(txt|md|markdown|csv|tsv)\Z')
_RE_DOCX_NAME_I = re.compile(r'\.docx\Z', re.I)


def build_from_files(files, name=None, opts=None):
    """Build a whole project from files, in a fixed order: transcripts,
    codebook, participant details, your coding, then a second coder.

    files: [{'name', 'data' (str, or bytes for Word files), optional 'kind',
    'role' ('second') and 'label'}].
    """
    p, log = new_project(name), []
    srt = []
    for i, f in enumerate(files):
        data = f['data']
        text = data if isinstance(data, str) else ('' if _RE_DOCX_NAME_I.search(f['name']) else decode_bytes(data)['text'])
        srt.append({'f': f, 'i': i, 'kind': f.get('kind') or classify(f['name'], text), 'text': text})
    for x in srt:
        if x['kind'] == 'coding' and x['f'].get('role') == 'second':
            x['kind'] = 'second'
    srt.sort(key=cmp_key(lambda a, b: chain(sub(_RANK.get(a['kind']), _RANK.get(b['kind'])), a['i'] - b['i'])))
    own_seen = 0
    for x in srt:
        f = x['f']
        try:
            if x['kind'] == 'transcript':
                t = add_transcript(p, f['name'], f['data'], {'defer': True})
                log.append({'file': f['name'], 'kind': 'transcript',
                            'note': str(len(t['turns'])) + ' turns, ' + str(t['words']) + ' words'})
            elif x['kind'] == 'codebook':
                if not p['redactions'] and p['transcripts']:
                    refresh_identifiers(p)
                r = parse_codebook(x['text'])
                added = merge_codebook(p, r['codebook'])
                log.append({'file': f['name'], 'kind': 'codebook', 'note': str(added) + ' codes', 'warnings': r['warnings']})
            elif x['kind'] == 'guide':
                gd = parse_guide(x['text'])
                if gd['guide']:
                    p['guide'] = gd['guide']
                    p['guideMap'] = {}
                log.append({'file': f['name'], 'kind': 'guide', 'note': str(len(gd['guide'])) + ' questions',
                            'warnings': gd['warnings']})
            elif x['kind'] == 'participants':
                a = parse_attributes(p, x['text'])
                log.append({'file': f['name'], 'kind': 'participants', 'note': str(a['matched']) + ' participants matched',
                            'warnings': a['warnings']})
            elif x['kind'] == 'coding' and not own_seen and f.get('role') != 'second':
                own_seen += 1
                res = import_own_coding(p, x['text'])
                log.append({'file': f['name'], 'kind': 'coding', 'note': str(res['added']) + ' excerpts placed',
                            'warnings': res['warnings'], 'results': res['results']})
            elif x['kind'] in ('coding', 'second'):
                import_second_coder(p, x['text'], f.get('label') or _RE_LAST_EXT.sub('', f['name'], count=1))
                log.append({'file': f['name'], 'kind': 'second coder', 'note': str(len(p['second']['items'])) + ' quotes'})
            else:
                log.append({'file': f['name'], 'kind': x['kind'],
                            'note': 'Open project files on their own' if x['kind'] == 'project'
                            else 'Not a file this tool reads'})
        except Exception as e:  # the app logs any error against the file and carries on
            log.append({'file': f['name'], 'kind': 'error', 'note': str(e)})
    refresh_identifiers(p)
    p['log'] = log
    return p
