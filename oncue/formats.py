"""Readers: what kind of file is this, and what does it say?

One entry point, read_subtitle_bytes(), takes a file's bytes and name and
returns either the cues with a plain account of everything odd about the
file, or a plain reason why it cannot be read.
"""

import math
import unicodedata

from .compat import (count_matches, div, floor, js_keys, js_len, js_number, js_regex, js_slice, js_trim, rnd,
                     truthy)
from .core import clamp, frac_ms, note, plain, visible_length
from .encodings import CODEPAGES, LANG_NAMES, detect_encoding, fix_mojibake

# ------------------------------------------------------------ what is this file?


def sniff_binary(data, name=None):
    """Recognise files that are not text: archives, pictures, films, sound."""
    b, n = data, len(data)
    lower = str(name or '').lower()

    def at(i):
        return b[i] if i < n else None

    def ascii_at(s, start=0):
        return all(at(start + i) == ord(c) for i, c in enumerate(s))

    if not n:
        return {'kind': 'empty', 'why': 'The file is empty.'}
    if ascii_at('PK\x03\x04'):
        return {'kind': 'zip'}
    if ascii_at('\x00\x00\x01\xba'):
        return {'kind': 'refuse', 'why': 'This is a VobSub picture file (DVD subtitles stored as images). The words are pictures, so they need reading by eye or by OCR software before any tool can retime them as text.'}
    if ascii_at('PG') and n > 13 and b[10] in (0x14, 0x15, 0x16, 0x17, 0x80):
        return {'kind': 'refuse', 'why': 'This is a Blu-ray PGS file (.sup): the subtitles are pictures, not text. They need OCR software to become text first.'}
    if n > 11 and any(ascii_at(tag, 3) for tag in ('STL25.01', 'STL30.01', 'STL24.01', 'STL23.01', 'STL50.01')):
        return {'kind': 'stl'}
    if ascii_at('\x1a\x45\xdf\xa3'):
        return {'kind': 'media', 'why': 'This is a video (Matroska or WebM). Drop it as the film to sync to; subtitles inside it are not read here.'}
    if ascii_at('ftyp', 4):
        return {'kind': 'media', 'why': 'This is a video or audio file (MP4 family). Drop it as the film to sync to.'}
    if ascii_at('RIFF') and ascii_at('WAVE', 8):
        return {'kind': 'media', 'why': 'This is a WAV sound file. Drop it as the sound to sync to.'}
    if ascii_at('ID3') or (b[0] == 0xFF and n > 1 and (b[1] & 0xE0) == 0xE0 and lower.endswith('.mp3')):
        return {'kind': 'media', 'why': 'This is an MP3 sound file. Drop it as the sound to sync to.'}
    if ascii_at('OggS'):
        return {'kind': 'media', 'why': 'This is an Ogg sound or video file. Drop it as the sound to sync to.'}
    if ascii_at('%PDF'):
        return {'kind': 'refuse', 'why': 'This is a PDF document, not a subtitle file. If it holds a transcript, copy the text out and paste it in.'}
    if ascii_at('Rar!'):
        return {'kind': 'refuse', 'why': 'This is a RAR archive. Unpack it first (it is not something a browser can open), then drop the subtitle files inside.'}
    if ascii_at('\x37\x7a\xbc\xaf'):
        return {'kind': 'refuse', 'why': 'This is a 7-Zip archive. Unpack it first, then drop the subtitle files inside.'}
    if ascii_at('\x1f\x8b'):
        return {'kind': 'refuse', 'why': 'This is a gzip-compressed file. Unpack it first, then drop the subtitle file inside.'}
    if ascii_at('\x89PNG') or ascii_at('\xff\xd8'):
        return {'kind': 'refuse', 'why': 'This is a picture, not a subtitle file.'}
    return None


_F_VTT = js_regex(r'^\uFEFF?\s*WEBVTT')
_F_IDX = js_regex(r'^\s*#\s*VobSub index file', 'm')
_F_ASS = [js_regex(r'\[Script Info\]', 'i'), js_regex(r'^\s*\[V4\+? Styles\]', 'mi'),
          js_regex(r'^Dialogue:\s*(?:Marked=)?\d+\s*,', 'm')]
_F_ASS_PLUS = [js_regex(r'ScriptType:\s*v4\.00\+', 'i'), js_regex(r'\[V4\+ Styles\]', 'i')]
_F_SSA = [js_regex(r'ScriptType:\s*v4\.00\s*$', 'im'), js_regex(r'\[V4 Styles\]', 'i')]
_F_SAMI = [js_regex(r'<SAMI>', 'i'), js_regex(r'<SYNC\s+Start\s*=', 'i')]
_F_TT, _F_TT_P = js_regex(r'<(?:\w+:)?tt[\s>]'), js_regex(r'<(?:\w+:)?p[\s>]')
_F_HTML = js_regex(r'^\s*<(?:!doctype\s+html|html[\s>])', 'i')
_F_HEAD, _F_BODY = js_regex(r'<head[\s>]', 'i'), js_regex(r'<body[\s>]', 'i')
_F_MDVD = js_regex(r'^\s*\{\d+\}\{\d*\}', 'm')
_F_SUBVIEWER = [js_regex(r'^\s*\[INFORMATION\]', 'mi'),
                js_regex(r'^\s*\d{2}:\d{2}:\d{2}\.\d{2},\d{2}:\d{2}:\d{2}\.\d{2}\s*$', 'm')]
_F_SBV = js_regex(r'^\s*\d{1,2}:\d{2}:\d{2}\.\d{3},\d{1,2}:\d{2}:\d{2}\.\d{3}\s*$', 'm')
_F_SRT = js_regex(r'^\s*-?\d{1,3}:\d{1,2}:\d{1,2}(?:[,.:]\d{1,3})?\s*-{1,2}>\s*-?\d{1,3}:\d{1,2}:\d{1,2}', 'm')
_F_SRT_SHORT = js_regex(r'^\s*\d{1,2}:\d{2}[,.]\d{1,3}\s*-{1,2}>\s*\d{1,2}:\d{2}[,.]\d{1,3}', 'm')
_F_LRC = js_regex(r'^\s*\[\d{1,3}:\d{2}(?:[.:]\d{1,3})?\]', 'gm')
_F_SUB_NAME = js_regex(r'\.(srt|vtt|ass|ssa|sub|sbv|ttml|dfxp|smi|lrc)$')


def detect_format(text, name=None):
    """Which layout of times and words the text uses."""
    head, lower = js_slice(text, 0, 20000), str(name or '').lower()
    if _F_VTT.search(head):
        return 'vtt'
    if _F_IDX.search(head):
        return 'vobsub-idx'
    if any(rx.search(head) for rx in _F_ASS):
        if any(rx.search(head) for rx in _F_ASS_PLUS):
            return 'ass'
        return 'ssa' if any(rx.search(head) for rx in _F_SSA) else 'ass'
    if any(rx.search(head) for rx in _F_SAMI):
        return 'sami'
    if _F_TT.search(head) and _F_TT_P.search(text):
        return 'ttml'
    if _F_HTML.search(head) or (_F_HEAD.search(head) and _F_BODY.search(head)):
        return 'html'
    if _F_MDVD.search(head):
        return 'microdvd'
    if any(rx.search(head) for rx in _F_SUBVIEWER):
        return 'subviewer'
    if _F_SBV.search(head):
        return 'sbv'
    if _F_SRT.search(head) or _F_SRT_SHORT.search(head):
        return 'srt'
    if count_matches(_F_LRC, head) >= 2:
        return 'lrc'
    if looks_like_table(head):
        return 'csv'
    if count_transcript_stamps(head) >= 2:
        return 'transcript'
    if _F_SUB_NAME.search(lower):
        return 'unknown-sub'
    return 'unknown'


FORMAT_NAMES = {
    'srt': 'SubRip (.srt)', 'vtt': 'WebVTT (.vtt)', 'ass': 'Advanced SubStation Alpha (.ass)',
    'ssa': 'SubStation Alpha (.ssa)', 'sbv': 'YouTube SubViewer (.sbv)', 'microdvd': 'MicroDVD (.sub, frame-based)',
    'subviewer': 'SubViewer 2 (.sub)', 'ttml': 'Timed Text (TTML, DFXP or XML)', 'sami': 'SAMI (.smi)',
    'lrc': 'Lyrics (.lrc)', 'csv': 'Table (CSV or TSV)', 'transcript': 'Timed transcript (text)',
    'stl': 'EBU STL (broadcast)',
}

# ------------------------------------------------------------ tags shared by readers

ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': '\u00a0', 'lrm': '\u200e',
            'rlm': '\u200f', 'hellip': '\u2026', 'ndash': '\u2013', 'rsquo': '\u2019', 'lsquo': '\u2018',
            'ldquo': '\u201c', 'rdquo': '\u201d'}
# The browser looks entity names up on a plain object, so "&constructor;"
# finds the object's own constructor and writes out its source text. Kept
# so both versions give the same text.
_INHERITED = {'constructor': 'function Object() { [native code] }'}
_ENTITY = js_regex(r'&(#x[0-9a-f]+|#\d+|[a-z]+);', 'gi')


def decode_entities(s):
    def one(m):
        e = m[1]
        if e[0] == '#':
            n = int(e[2:], 16) if e[1] in 'xX' else int(e[1:], 10)
            return chr(n) if 0 < n < 0x110000 else m[0]
        key = e.lower()
        v = ENTITIES.get(key, _INHERITED.get(key))
        return m[0] if v is None else v
    return _ENTITY.sub(one, s)


def escape_xml(s):
    return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


_STRAY_TAG = js_regex(r'<(?!\/?(?:i|b|u|font)\b)[^>\n]{0,200}>', 'gi')
_KEEP_TAG = js_regex(r'<(\/?)(i|b|u|font)(\s[^>]*)?>', 'gi')
_FONT_COLOUR = js_regex(r'color\s*=\s*["\']?([#\w]+)', 'i')
_EMPTY_PAIR = js_regex(r'<(i|b|u)><\/\1>', 'g')


def tidy_tags(text):
    """Keep <i>, <b>, <u> and <font color>, drop every other tag, and close
    anything left open so a stray <i> cannot italicise the rest of a film."""
    text = _STRAY_TAG.sub('', text)
    out, last, opened = [], 0, []
    for m in _KEEP_TAG.finditer(text):
        out.append(text[last:m.start()])
        last = m.end()
        tag, closing = m[2].lower(), m[1] == '/'
        if not closing:
            if tag == 'font':
                col = _FONT_COLOUR.search(m[3] or '')
                if not col:
                    continue
                out.append('<font color="' + col[1] + '">')
            else:
                out.append('<' + tag + '>')
            opened.append(tag)
        elif tag in opened:
            idx = len(opened) - 1 - opened[::-1].index(tag)
            out.append('</' + tag + '>')
            del opened[idx]
    out.append(text[last:])
    while opened:
        out.append('</' + opened.pop() + '>')
    return _EMPTY_PAIR.sub('', ''.join(out))


def clean_lines(text):
    """Trim each line and drop the blank ones."""
    lines = (line.rstrip(' \t\u00a0').lstrip(' \t') for line in text.split('\n'))
    return '\n'.join(line for line in lines if line != '')


_ASS_BLOCK = js_regex(r'\{([^}]*)\}', 'g')
_ASS_ALIGN = js_regex(r'\\(an|a)(\d+)', 'g')
_ASS_MOVE = js_regex(r'\\(pos|move)\s*\(')
_ASS_DRAW = js_regex(r'\\p[1-9]')
_ASS_STYLE = js_regex(r'\\(i|b|u)(\d*)(?![a-z])', 'g')


def ass_to_text(raw):
    """ASS override blocks ({\\i1}, {\\an8}, {\\pos(..)}) to tags and placement."""
    state = {'pos': '', 'sign': False, 'drawing': False}

    def block(m):
        inner = m[1]
        if '\\' not in inner:
            return ''
        for a in _ASS_ALIGN.finditer(inner):
            v = int(a[2])
            if (a[1] == 'an' and v >= 7) or (a[1] == 'a' and 5 <= v <= 7):
                state['pos'] = 'top'
        if _ASS_MOVE.search(inner):
            state['sign'] = True
        if _ASS_DRAW.search(inner):
            state['drawing'] = True
        out = []
        for t in _ASS_STYLE.finditer(inner):
            on = None if t[2] == '' else (int(t[2]) > 0 if t[1] == 'b' else t[2] == '1')
            out.append('<' + t[1] + '>' if on is True else '</' + t[1] + '>')
        return ''.join(out)

    txt = _ASS_BLOCK.sub(block, raw)
    txt = txt.replace('\\N', '\n').replace('\\n', '\n').replace('\\h', '\u00a0')
    return {'text': clean_lines(tidy_tags(txt)), 'pos': state['pos'], 'sign': state['sign'], 'drawing': state['drawing']}


def _cue(start, end, text, speaker='', pos=''):
    return {'start': start, 'end': end, 'text': text, 'speaker': speaker, 'pos': pos, 'style': ''}

# ------------------------------------------------------------ SubRip


_RX_SRT = js_regex(r'^\s*(-?\d{1,3}):(\d{1,2}):(\d{1,2})(?:[,.:](\d{1,3}))?\s*-{1,2}>\s*(-?\d{1,3}):(\d{1,2}):(\d{1,2})(?:[,.:](\d{1,3}))?(.*)$')
_RX_SRT_SHORT = js_regex(r'^\s*(\d{1,2}):(\d{2})[,.](\d{1,3})\s*-{1,2}>\s*(\d{1,2}):(\d{2})[,.](\d{1,3})(.*)$')
_SRT_DOT = [js_regex(r'\d[.]\d+\s*-'), js_regex(r':\d{1,2}\.\d+\s*$')]
_SRT_TOP_TEST = js_regex(r'\{\\an?[5-9]\}')
_SRT_TOP = js_regex(r'\{\\(an|a)(\d)\}')
_SRT_OVERRIDE = js_regex(r'\{\\[^}]*\}', 'g')
_SRT_ENTITY = js_regex(r'&(amp|lt|gt|nbsp|quot);')
_SRT_NUMBER = js_regex(r'^\s*\d+\s*$')
_SRT_NUMBER_BOM = js_regex(r'^\s*\uFEFF?\d+\s*$')
_SRT_BROKEN = js_regex(r'^\s*-?\d{1,3}:\d{1,2}:\d{1,2}(?:[,.:]\d{0,3})?\s*-{1,2}>?[\d:,. ]*$')
_SRT_COORDS = js_regex(r'X1:\d+', 'i')
_LEAD_DASH = js_regex(r'^\s*-')
_NOT_DIGIT = js_regex(r'\D', 'g')


def srt_timing(line):
    m = _RX_SRT.search(line)
    if m:
        sg1 = -1 if m[1][0] == '-' else 1
        sg2 = -1 if m[5][0] == '-' else 1
        after = line.split('>')
        return {'start': sg1 * ((abs(int(m[1])) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + frac_ms(m[4])),
                'end': sg2 * ((abs(int(m[5])) * 3600 + int(m[6]) * 60 + int(m[7])) * 1000 + frac_ms(m[8])),
                'rest': m[9] or '',
                'dot': bool(_SRT_DOT[0].search(line) or _SRT_DOT[1].search(after[1] if len(after) > 1 else ''))}
    m = _RX_SRT_SHORT.search(line)
    if m:
        return {'start': (int(m[1]) * 60 + int(m[2])) * 1000 + frac_ms(m[3]),
                'end': (int(m[4]) * 60 + int(m[5])) * 1000 + frac_ms(m[6]), 'rest': m[7] or '', 'short': True}
    return None


def _last_filled(lines):
    k = len(lines) - 1
    while k >= 0 and js_trim(lines[k]) == '':
        k -= 1
    return k


def parse_srt(text):
    lines = text.split('\n')
    cues, warnings = [], []
    cur = None
    stray = idx_missing = idx_odd = 0
    last_idx = None
    skipping = False

    def finish():
        nonlocal cur
        if not cur:
            return
        ls = cur['lines']
        while ls and js_trim(ls[-1]) == '':
            ls.pop()
        inner, body = 0, []
        for line in ls:
            if js_trim(line) == '':
                inner += 1
            else:
                body.append(line)
        if inner and body:
            note(warnings, 'blank-inside', 'subtitles had a blank line inside them; the lines were kept together', 1)
        raw, pos = '\n'.join(body), ''
        if _SRT_TOP_TEST.search(raw):
            an = _SRT_TOP.search(raw)
            if an and ((an[1] == 'an' and int(an[2]) >= 7) or (an[1] == 'a' and 5 <= int(an[2]) <= 7)):
                pos = 'top'
        raw = _SRT_OVERRIDE.sub('', raw)
        if _SRT_ENTITY.search(raw):
            raw = decode_entities(raw)
            note(warnings, 'entities', 'subtitles had web-page codes such as &amp;amp; written out; they now read as the characters they stand for', 1)
        cues.append(_cue(cur['start'], cur['end'], clean_lines(tidy_tags(raw)), pos=pos))
        cur = None

    for i, line in enumerate(lines):
        if line.startswith('\ufeff'):
            line = line[1:]
        t = srt_timing(line)
        if t:
            idx = None
            if cur:
                ls = cur['lines']
                k = _last_filled(ls)
                if k >= 0 and _SRT_NUMBER.search(ls[k]) and (k == 0 or js_trim(ls[k - 1]) == ''):
                    idx = js_number(ls[k])
                    del ls[k:]
                finish()
            else:
                j = _last_filled(lines[:i])
                if j >= 0 and _SRT_NUMBER_BOM.search(lines[j]):
                    idx = js_number(_NOT_DIGIT.sub('', lines[j]))
                    stray -= 1
            if idx is None:
                idx_missing += 1
            else:
                if last_idx is not None and idx != last_idx + 1:
                    idx_odd += 1
                last_idx = idx
            if t.get('dot'):
                note(warnings, 'dot', 'times were written with a full stop instead of a comma (read anyway)', 1)
            if t.get('short'):
                note(warnings, 'short-time', 'times were written without hours (read anyway)', 1)
            if _SRT_COORDS.search(t['rest']):
                note(warnings, 'coords', 'screen coordinates after the times were ignored', 1)
            cur = {'start': t['start'], 'end': t['end'], 'lines': []}
            skipping = False
        elif _SRT_BROKEN.search(line) and '-' in _LEAD_DASH.sub('', line, count=1):
            # a time line cut off part way ("00:01:02,500 --> 00:0"): the file
            # ends here or was damaged; that subtitle is left out
            if cur:
                ls = cur['lines']
                k = _last_filled(ls)
                if k >= 0 and _SRT_NUMBER.search(ls[k]):
                    del ls[k:]
                finish()
            skipping = True
            note(warnings, 'broken-time', 'subtitles had a time line that was cut off or garbled (often a file that stops part way) and were left out', 1)
        elif skipping:
            if js_trim(line) == '':
                skipping = False
        elif cur:
            cur['lines'].append(line)
        elif js_trim(line) != '':
            stray += 1
    finish()
    if stray > 0:
        note(warnings, 'stray', 'lines before the first subtitle were not subtitles and were skipped', stray)
    if idx_missing and cues:
        note(warnings, 'numbers', 'subtitles had no number line (numbered again on saving)', idx_missing)
    if idx_odd:
        note(warnings, 'numbering', 'subtitle numbers were out of step (numbered again on saving)', idx_odd)
    return {'cues': cues, 'warnings': warnings, 'meta': {}}

# ------------------------------------------------------------ WebVTT


_RX_VTT_TIME = js_regex(r'^\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})(.*)$')
_VTT_TIME = js_regex(r'^(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})$')
_VTT_VOICE = js_regex(r'<v(?:\.[\w.-]+)?\s+([^>]+)>')
_VTT_KARAOKE = js_regex(r'<\d{1,2}:\d{2}[:.]\d{2}')
_VTT_STAMP = js_regex(r'<\d{1,2}:\d{2}(?::\d{2})?[.]\d{3}>', 'g')
_VTT_RUBY_TEXT = js_regex(r'<rt>[\s\S]*?<\/rt>', 'g')
_VTT_SPANS = js_regex(r'<\/?(?:v|c|ruby|lang|rt)(?:[.\s][^>]*)?>', 'g')
_VTT_HEADER = js_regex(r'^\s*WEBVTT')
_VTT_BLOCKS = js_regex(r'\n[ \t]*\n')
_VTT_NOTE = js_regex(r'^NOTE(\s|$)')
_VTT_STYLE = js_regex(r'^STYLE\s*$')
_VTT_REGION = js_regex(r'^REGION\s*$')
_VTT_LINE = js_regex(r'(?:^|\s)line:(-?\d+(?:\.\d+)?)(%?)')


def vtt_time(s):
    m = _VTT_TIME.search(js_trim(s))
    return (int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + frac_ms(m[4]) if m else None


def vtt_payload(raw):
    v = _VTT_VOICE.search(raw)
    speaker = js_trim(v[1]) if v else ''
    karaoke = bool(_VTT_KARAOKE.search(raw))
    t = _VTT_SPANS.sub('', _VTT_RUBY_TEXT.sub('', _VTT_STAMP.sub('', raw)))
    t = decode_entities(tidy_tags(t))
    return {'text': clean_lines(t), 'speaker': speaker, 'karaoke': karaoke}


def parse_vtt(text):
    warnings, cues = [], []
    meta = {'styles': [], 'regions': [], 'header': ''}
    body = text[1:] if text.startswith('\ufeff') else text
    if not _VTT_HEADER.search(body):
        note(warnings, 'no-header', 'the file did not start with WEBVTT (read anyway)', 1)
    karaoke = 0
    for bi, block in enumerate(_VTT_BLOCKS.split(body)):
        ls = [line for k, line in enumerate(block.split('\n')) if not (k == 0 and js_trim(line) == '')]
        while ls and js_trim(ls[0]) == '':
            ls.pop(0)
        if not ls:
            continue
        if bi == 0 and _VTT_HEADER.search(ls[0]):
            meta['header'] = '\n'.join(ls)
            if 'X-TIMESTAMP-MAP' in meta['header']:
                note(warnings, 'tsmap', 'the file has a streaming time map (X-TIMESTAMP-MAP) in its header, kept as it was', 1)
            rest = next((r for r in range(1, len(ls)) if '-->' in ls[r]), -1)
            if rest < 0:
                continue
            ls = ls[rest:]
        if _VTT_NOTE.search(ls[0]):
            continue
        if _VTT_STYLE.search(ls[0]):
            meta['styles'].append('\n'.join(ls[1:]))
            continue
        if _VTT_REGION.search(ls[0]):
            meta['regions'].append('\n'.join(ls[1:]))
            continue
        cue_id, ti = '', 0
        if '-->' not in ls[0]:
            if len(ls) > 1 and '-->' in ls[1]:
                cue_id, ti = js_trim(ls[0]), 1
            else:
                note(warnings, 'stray', 'blocks that were not subtitles were skipped', 1)
                continue
        m = _RX_VTT_TIME.search(ls[ti])
        start = vtt_time(m[1]) if m else None
        end = vtt_time(m[2]) if m else None
        if start is None or end is None:
            note(warnings, 'bad-time', 'subtitles had times that could not be read and were skipped', 1)
            continue
        settings = js_trim(m[3] or '')
        raw_text = '\n'.join(ls[ti + 1:])
        p = vtt_payload(raw_text)
        if p['karaoke']:
            karaoke += 1
        pos = ''
        lm = _VTT_LINE.search(settings)
        if lm:
            val = float(lm[1])
            if (lm[2] == '%' and val < 40) or (lm[2] == '' and 0 <= val <= 3):
                pos = 'top'
        cue = _cue(start, end, p['text'], p['speaker'], pos)
        cue['vtt'] = {'id': cue_id, 'settings': settings, 'raw': raw_text, 'plain': p['text']}
        cues.append(cue)
    if karaoke:
        note(warnings, 'karaoke', 'subtitles carried word-by-word timing (as automatic captions do); the words were kept and the word timings dropped', karaoke)
    return {'cues': cues, 'warnings': warnings, 'meta': meta}

# ------------------------------------------------------------ SubStation Alpha


_ASS_TIME = js_regex(r'^\s*(\d+):(\d{1,2}):(\d{1,2})(?:[.:](\d{1,3}))?\s*$')
_ASS_SECTION = js_regex(r'^\s*\[([^\]]+)\]\s*$')
_ASS_SEMI = js_regex(r'^\s*;')
_ASS_STYLES = js_regex(r'styles')
_ASS_FORMAT = js_regex(r'^\s*Format\s*:', 'i')
_ASS_STYLE_LINE = js_regex(r'^\s*Style\s*:', 'i')
_ASS_EVENT_FORMAT = js_regex(r'^\s*Format\s*:\s*(.*)$', 'i')
_ASS_COMMENT = js_regex(r'^\s*Comment\s*:', 'i')
_ASS_DIALOGUE = js_regex(r'^\s*Dialogue\s*:\s*(.*)$', 'i')
_ASS_DEFAULT_FMT = ['Layer', 'Start', 'End', 'Style', 'Name', 'MarginL', 'MarginR', 'MarginV', 'Effect', 'Text']
_SSA_FMT = ['Marked', 'Start', 'End', 'Style', 'Name', 'MarginL', 'MarginR', 'MarginV', 'Effect', 'Text']


def ass_time(s):
    m = _ASS_TIME.search(s)
    if not m:
        return None
    f = m[4] or '0'
    ms = int(f) * 100 if len(f) == 1 else (int(f) * 10 if len(f) == 2 else int(f[:3]))
    return (int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + ms


def parse_ass(text, kind=None):
    warnings, cues = [], []
    meta = {'kind': kind or 'ass', 'scriptInfo': [], 'styleFormat': '', 'styles': [], 'sections': [], 'eventFormat': []}
    section, fmt_line = '', None
    comments = drawings = signs = 0
    for line in (text[1:] if text.startswith('\ufeff') else text).split('\n'):
        sec = _ASS_SECTION.search(line)
        if sec:
            section = js_trim(sec[1]).lower()
            if section not in ('script info', 'events') and not _ASS_STYLES.search(section):
                meta['sections'].append({'name': js_trim(sec[1]), 'lines': []})
            continue
        if section == 'script info':
            if js_trim(line) != '' and not _ASS_SEMI.search(line):
                meta['scriptInfo'].append(js_trim(line))
            continue
        if _ASS_STYLES.search(section):
            if _ASS_FORMAT.search(line):
                meta['styleFormat'] = js_trim(line)
            elif _ASS_STYLE_LINE.search(line):
                meta['styles'].append(js_trim(line))
            continue
        if section == 'events':
            f = _ASS_EVENT_FORMAT.search(line)
            if f:
                fmt_line = [js_trim(x) for x in f[1].split(',')]
                meta['eventFormat'] = fmt_line
                continue
            if _ASS_COMMENT.search(line):
                comments += 1
                continue
            d = _ASS_DIALOGUE.search(line)
            if not d:
                continue
            fmt = fmt_line or (_SSA_FMT if kind == 'ssa' else _ASS_DEFAULT_FMT)
            parts, fields = d[1].split(','), {}
            if len(parts) < len(fmt):
                note(warnings, 'short-line', 'dialogue lines had too few fields and were skipped', 1)
                continue
            for i in range(len(fmt) - 1):
                fields[fmt[i]] = js_trim(parts[i])
            fields[fmt[-1]] = ','.join(parts[len(fmt) - 1:])
            start, end = ass_time(fields.get('Start') or ''), ass_time(fields.get('End') or '')
            if start is None or end is None:
                note(warnings, 'bad-time', 'dialogue lines had times that could not be read and were skipped', 1)
                continue
            raw = fields.get('Text') or ''
            conv = ass_to_text(raw)
            if conv['drawing']:
                drawings += 1
                continue
            if conv['sign']:
                signs += 1
            cue = {'start': start, 'end': end, 'text': conv['text'], 'speaker': fields.get('Name') or '',
                   'pos': conv['pos'], 'style': fields.get('Style') or '',
                   'ass': {'fields': fields, 'raw': raw, 'plain': conv['text']}}
            if conv['sign']:
                cue['sign'] = True
            cues.append(cue)
            continue
        if meta['sections'] and js_trim(line) != '':
            meta['sections'][-1]['lines'].append(line)
    if comments:
        note(warnings, 'comments', 'commented-out lines were left out', comments)
    if drawings:
        note(warnings, 'drawings', 'vector drawings were left out (they are shapes, not words)', drawings)
    if signs:
        note(warnings, 'signs', 'positioned signs were kept but are not counted in reading checks', signs)
    cues.sort(key=lambda c: c['start'])
    return {'cues': cues, 'warnings': warnings, 'meta': meta}

# ------------------------------------------------------------ SBV, MicroDVD, SubViewer


_SBV_TIME = js_regex(r'^\s*(\d+:\d{2}:\d{2}\.\d{1,3}),(\d+:\d{2}:\d{2}\.\d{1,3})\s*$')
_BR = js_regex(r'\[br\]', 'gi')


def parse_sbv(text):
    cues, cur = [], None

    def flush():
        nonlocal cur
        if cur:
            cues.append(_cue(cur['s'], cur['e'], clean_lines(tidy_tags('\n'.join(cur['l'])))))
            cur = None

    for line in text.split('\n'):
        m = _SBV_TIME.search(line)
        if m:
            flush()
            cur = {'s': ass_time(m[1]), 'e': ass_time(m[2]), 'l': []}
        elif cur:
            if js_trim(line) == '':
                flush()
            else:
                cur['l'].append(_BR.sub('\n', line))
    flush()
    return {'cues': cues, 'warnings': [], 'meta': {}}


_MDVD_FIRST = js_regex(r'^\s*\{(\d+)\}\{(\d+)\}\s*(\d+(?:[.,]\d+)?)\s*$')
_MDVD_LINE = js_regex(r'^\s*\{(\d+)\}\{(\d*)\}(.*)$')
_MDVD_ALL_ITALIC, _MDVD_ALL_BOLD = js_regex(r'\{Y:i\}'), js_regex(r'\{Y:b\}')
_MDVD_CONTROL = js_regex(r'\{[YyCcFfSsPpHh]:[^}]*\}', 'g')
_MDVD_LINE_ITALIC, _MDVD_LINE_BOLD = js_regex(r'^\{y:i\}$', 'i'), js_regex(r'^\{y:b\}$')
_MDVD_SLASH = js_regex(r'^\s*\/')
_MDVD_MARKS = js_regex(r'[\u0001\u0002]', 'g')


def parse_microdvd(text, opts=None):
    warnings, cues = [], []
    fps = 0
    if opts and truthy(opts.get('fps')):
        fps = opts['fps'] if isinstance(opts['fps'], (int, float)) else js_number(opts['fps'])
    from_file = False
    lines = [line for line in text.split('\n') if js_trim(line) != '']
    first = _MDVD_FIRST.search(lines[0] if lines else '')
    if first:
        rate = float(first[3].replace(',', '.', 1))
        if int(first[1]) <= 1 and 5 < rate < 121:
            if not fps:
                fps = rate
            from_file = True
            lines.pop(0)
    if not fps:
        fps = 23.976
        note(warnings, 'fps-assumed', 'this frame-based file does not say its frame rate; 23.976 was assumed (change it under Sync if lines drift)', 1)

    def control(m):
        tag = m[0]
        if _MDVD_LINE_ITALIC.search(tag) and tag[1] == 'y':
            return '\u0001'
        return '\u0002' if _MDVD_LINE_BOLD.search(tag) else ''

    for line in lines:
        m = _MDVD_LINE.search(line)
        if not m:
            note(warnings, 'stray', 'lines were not subtitles and were skipped', 1)
            continue
        a, b, body = int(m[1]), (None if m[2] == '' else int(m[2])), m[3]
        all_italic, all_bold = bool(_MDVD_ALL_ITALIC.search(body)), bool(_MDVD_ALL_BOLD.search(body))
        out = []
        for p in _MDVD_CONTROL.sub(control, body).split('|'):
            it = all_italic or '\u0001' in p or bool(_MDVD_SLASH.search(p))
            bd = all_bold or '\u0002' in p
            p = js_trim(_MDVD_SLASH.sub('', _MDVD_MARKS.sub('', p), count=1))
            if it:
                p = '<i>' + p + '</i>'
            if bd:
                p = '<b>' + p + '</b>'
            out.append(p)
        cues.append(_cue(rnd(a * 1000 / fps), None if b is None else rnd(b * 1000 / fps), clean_lines(tidy_tags('\n'.join(out)))))
    for i, c in enumerate(cues):
        if c['end'] is None:
            c['end'] = cues[i + 1]['start'] if i + 1 < len(cues) else c['start'] + 3000
            note(warnings, 'no-end', 'subtitles had no end frame; they end where the next begins', 1)
    return {'cues': cues, 'warnings': warnings, 'meta': {'fps': fps, 'fpsFromFile': from_file}}


_SV_TIME = js_regex(r'^\s*(\d{1,2}:\d{2}:\d{2}\.\d{1,3}),(\d{1,2}:\d{2}:\d{2}\.\d{1,3})\s*$')
_SV_INFO, _SV_INFO_END = js_regex(r'^\s*\[INFORMATION\]', 'i'), js_regex(r'^\s*\[END INFORMATION\]', 'i')
_SV_HEADER = js_regex(r'^\s*\[(SUBTITLE|COLF|STYLE|SIZE|FONT|DELAY|CD TRACK|COMMENT)\]', 'i')


def parse_subviewer(text):
    cues, lines, i, in_header = [], text.split('\n'), 0, False
    while i < len(lines):
        line = lines[i]
        if _SV_INFO.search(line):
            in_header = True
        elif _SV_INFO_END.search(line):
            in_header = False
        elif not in_header and not _SV_HEADER.search(line):
            m = _SV_TIME.search(line)
            if m:
                body = []
                while i + 1 < len(lines) and js_trim(lines[i + 1]) != '' and not _SV_TIME.search(lines[i + 1]):
                    i += 1
                    body.append(lines[i])
                cues.append(_cue(ass_time(m[1]), ass_time(m[2]), clean_lines(tidy_tags(_BR.sub('\n', '\n'.join(body))))))
        i += 1
    return {'cues': cues, 'warnings': [], 'meta': {}}

# ------------------------------------------------------------ Timed Text
# A small XML reader: enough for Timed Text (TTML, DFXP, IMSC, SMPTE-TT),
# written by hand so the model needs nothing beyond the standard library.


_XML_SELF = js_regex(r'\/\s*$')
_XML_NAME = js_regex(r'^([^\s]+)')
_XML_ATTR = js_regex(r'([^\s=]+)\s*=\s*("([^"]*)"|\'([^\']*)\')', 'g')


def xml_tokens(xml):
    toks, i, n = [], 0, len(xml)
    while i < n:
        lt = xml.find('<', i)
        if lt < 0:
            toks.append({'t': 'text', 'v': xml[i:]})
            break
        if lt > i:
            toks.append({'t': 'text', 'v': xml[i:lt]})
        if xml.startswith('<!--', lt):
            ce = xml.find('-->', lt + 4)
            i = n if ce < 0 else ce + 3
            continue
        if xml.startswith('<![CDATA[', lt):
            cd = xml.find(']]>', lt + 9)
            toks.append({'t': 'cdata', 'v': xml[lt + 9:n if cd < 0 else cd]})
            i = n if cd < 0 else cd + 3
            continue
        if xml[lt + 1:lt + 2] in ('?', '!'):
            pe = xml.find('>', lt)
            i = n if pe < 0 else pe + 1
            continue
        end, q = lt + 1, None
        while end < n:
            ch = xml[end]
            if q:
                if ch == q:
                    q = None
            elif ch in ('"', "'"):
                q = ch
            elif ch == '>':
                break
            end += 1
        inner = xml[lt + 1:end]
        i = end + 1
        if inner[:1] == '/':
            toks.append({'t': 'close', 'name': local_name(js_trim(inner[1:]))})
            continue
        self_closing = bool(_XML_SELF.search(inner))
        if self_closing:
            inner = _XML_SELF.sub('', inner, count=1)
        nm = _XML_NAME.search(inner)
        attrs = {}
        for a in _XML_ATTR.finditer(inner):
            attrs[a[1]] = decode_entities(a[3] if a[3] is not None else a[4])
        toks.append({'t': 'open', 'name': local_name(nm[1] if nm else ''), 'attrs': attrs, 'self': self_closing})
    return toks


def local_name(n):
    k = n.find(':')
    return n[k + 1:] if k >= 0 else n


def attr(attrs, local):
    for k in js_keys(attrs):
        if local_name(k) == local:
            return attrs[k]
    return None


_TT_CLOCK = js_regex(r'^(\d+):(\d{2}):(\d{2})(?:\.(\d+))?$')
_TT_FRAMES = js_regex(r'^(\d+):(\d{2}):(\d{2}):(\d+)(?:\.(\d+))?$')
_TT_UNIT = js_regex(r'^(\d+(?:\.\d+)?)(h|ms|m|s|f|t)$')
_TT_COMMA = js_regex(r'^(\d+):(\d{2}):(\d{2})[,](\d+)$')


def ttml_time(s, tp):
    if s is None:
        return None
    s = js_trim(str(s))
    m = _TT_CLOCK.search(s)
    if m:
        return (int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + (rnd(float('0.' + m[4]) * 1000) if m[4] else 0)
    m = _TT_FRAMES.search(s)
    if m:
        frames = int(m[4]) + (float('0.' + m[5]) if m[5] else 0)
        return rnd((int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + div(frames * 1000, tp['fps']))
    m = _TT_UNIT.search(s)
    if m:
        v, unit = float(m[1]), m[2]
        return rnd({'h': v * 3600000, 'm': v * 60000, 's': v * 1000, 'ms': v}.get(unit)
                   if unit in ('h', 'm', 's', 'ms') else div(v * 1000, tp['fps'] if unit == 'f' else tp['tickRate']))
    m = _TT_COMMA.search(s)
    if m:
        return (int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + frac_ms(m[4])
    return None


_TT_SPACES = js_regex(r'\s+')
_TT_ORIGIN = js_regex(r'(\d+(?:\.\d+)?)%\s+(\d+(?:\.\d+)?)%')
_TT_UNDERLINE = js_regex(r'underline')
_TT_LINE_BREAK = js_regex(r'[ \t]*\n[ \t]*', 'g')
_TT_SPACE_RUN = js_regex(r'[ \t\r]+', 'g')
_TT_TEXT_BREAKS = js_regex(r'[\r\n\t]+', 'g')


def _or0(x):
    return x if truthy(x) else 0


def parse_ttml(text):
    warnings, cues, toks = [], [], xml_tokens(text)
    tp, styles, regions, root_attrs = {'fps': 30, 'tickRate': 1}, {}, {}, None
    for tk in toks:
        if tk['t'] == 'open' and tk['name'] == 'tt':
            root_attrs = tk['attrs']
            fr, mul, tr = attr(tk['attrs'], 'frameRate'), attr(tk['attrs'], 'frameRateMultiplier'), attr(tk['attrs'], 'tickRate')
            if fr:
                tp['fps'] = js_number(fr)
                if mul:
                    mm = _TT_SPACES.split(js_trim(mul))
                    if len(mm) == 2 and truthy(js_number(mm[1])):
                        tp['fps'] = js_number(fr) * js_number(mm[0]) / js_number(mm[1])
            tp['tickRate'] = js_number(tr) if tr else (tp['fps'] if fr else 1)
            break
    for tk in toks:
        if tk['t'] != 'open':
            continue
        tid = tk['attrs'].get('xml:id') or attr(tk['attrs'], 'id')
        if tk['name'] == 'style' and tid:
            styles[tid] = {'italic': attr(tk['attrs'], 'fontStyle') == 'italic',
                           'bold': attr(tk['attrs'], 'fontWeight') == 'bold',
                           'underline': bool(_TT_UNDERLINE.search(attr(tk['attrs'], 'textDecoration') or ''))}
        if tk['name'] == 'region' and tid:
            org, da, top = attr(tk['attrs'], 'origin') or '', attr(tk['attrs'], 'displayAlign') or '', False
            om = _TT_ORIGIN.search(org)
            if om and float(om[2]) < 40 and da != 'after':
                top = True
            if da == 'before' and (not om or float(om[2]) < 50):
                top = True
            regions[tid] = {'top': top}

    def style_of(attrs):
        st = {'italic': False, 'bold': False, 'underline': False}
        for s in _TT_SPACES.split(attr(attrs, 'style') or ''):
            if s in styles:
                for key in st:
                    st[key] = st[key] or styles[s][key]
        if attr(attrs, 'fontStyle') == 'italic':
            st['italic'] = True
        if attr(attrs, 'fontWeight') == 'bold':
            st['bold'] = True
        return st

    stack, in_body, cur = [], False, None
    for t in toks:
        if t['t'] == 'open':
            if t['name'] == 'body':
                in_body = True
            if not in_body:
                if not t['self']:
                    stack.append({'name': t['name'], 'offset': 0})
                continue
            parent_off = stack[-1]['offset'] if stack else 0
            b = ttml_time(attr(t['attrs'], 'begin'), tp)
            if t['name'] == 'p':
                e, dur = ttml_time(attr(t['attrs'], 'end'), tp), ttml_time(attr(t['attrs'], 'dur'), tp)
                st = style_of(t['attrs'])
                reg = regions.get(attr(t['attrs'], 'region') or '')
                end = parent_off + e if e is not None else (parent_off + _or0(b) + dur if dur is not None else None)
                cur = {'start': parent_off + _or0(b), 'end': end, 'parts': [], 'base': st,
                       'pos': 'top' if reg and reg['top'] else '', 'speaker': attr(t['attrs'], 'agent') or ''}
                if st['italic']:
                    cur['parts'].append('<i>')
                if st['bold']:
                    cur['parts'].append('<b>')
                if t['self']:
                    cur = None
                else:
                    stack.append({'name': 'p', 'offset': parent_off})
                continue
            if cur and t['name'] == 'br':
                cur['parts'].append('\n')
                continue
            if cur and t['name'] == 'span':
                ss, tags = style_of(t['attrs']), []
                if ss['italic'] and not cur['base']['italic']:
                    tags.append('i')
                if ss['bold'] and not cur['base']['bold']:
                    tags.append('b')
                if ss['underline']:
                    tags.append('u')
                cur['parts'].extend('<' + g + '>' for g in tags)
                if not t['self']:
                    stack.append({'name': 'span', 'offset': parent_off, 'tags': tags})
                continue
            if not t['self']:
                stack.append({'name': t['name'], 'offset': parent_off + _or0(b)})
        elif t['t'] == 'close':
            top = stack.pop() if stack else None
            if not top:
                continue
            if top['name'] == 'span' and cur:
                cur['parts'].extend('</' + g + '>' for g in reversed(top['tags']))
            if top['name'] == 'p' and cur:
                if cur['base']['bold']:
                    cur['parts'].append('</b>')
                if cur['base']['italic']:
                    cur['parts'].append('</i>')
                txt = _TT_SPACE_RUN.sub(' ', _TT_LINE_BREAK.sub('\n', ''.join(cur['parts'])))
                if cur['end'] is None:
                    note(warnings, 'no-end', 'paragraphs had no end time; they end where the next begins', 1)
                cues.append(_cue(cur['start'], cur['end'], clean_lines(tidy_tags(txt)), cur['speaker'], cur['pos']))
                cur = None
            if top['name'] == 'body':
                in_body = False
        elif cur and t['t'] in ('text', 'cdata'):
            # Text is kept as written: entities such as &amp; are not decoded
            # here (only attribute values are), as in the browser version.
            cur['parts'].append(_TT_TEXT_BREAKS.sub(' ', t['v']) if t['t'] == 'text' else t['v'])
    for i, c in enumerate(cues):
        if c['end'] is None:
            c['end'] = cues[i + 1]['start'] if i + 1 < len(cues) else c['start'] + 3000
    if root_attrs is None:
        note(warnings, 'no-root', 'there was no <tt> element; the paragraphs were read anyway', 1)
    cues = [c for c in cues if js_trim(plain(c['text'])) != '']
    return {'cues': cues, 'warnings': warnings, 'meta': {'fps': tp['fps'], 'tickRate': tp['tickRate']}}

# ------------------------------------------------------------ SAMI and lyrics


_SAMI_SYNC = js_regex(r'<SYNC\s+Start\s*=\s*"?(\d+)"?[^>]*>([\s\S]*?)(?=<SYNC\s|<\/BODY|$)', 'gi')
_SAMI_CLASS = js_regex(r'<P[^>]*Class\s*=\s*"?([\w-]+)', 'i')
_SAMI_P_OPEN, _SAMI_P_CLOSE = js_regex(r'<P[^>]*>', 'gi'), js_regex(r'<\/P>', 'gi')
_SAMI_BR = js_regex(r'<br\s*\/?>', 'gi')
_SAMI_BLANKS = js_regex(r'\n{2,}', 'g')


def parse_sami(text):
    warnings, cues, syncs, classes = [], [], [], {}
    for m in _SAMI_SYNC.finditer(text):
        content = m[2]
        cls = _SAMI_CLASS.search(content)
        if cls:
            classes[cls[1].upper()] = True
        syncs.append({'t': int(m[1]), 'content': content, 'cls': cls[1].upper() if cls else ''})
    cls_list = js_keys(classes)
    pick = cls_list[0] if cls_list else ''
    if len(cls_list) > 1:
        note(warnings, 'languages', 'the file holds more than one language (' + ', '.join(cls_list) + '); the first, ' + pick + ', was read', 1)
    rows = [s for s in syncs if not pick or not s['cls'] or s['cls'] == pick]
    for i, row in enumerate(rows):
        body = _SAMI_BR.sub('\n', _SAMI_P_CLOSE.sub('', _SAMI_P_OPEN.sub('', row['content'])))
        lines = [js_trim(line) for line in body.split('\n')]
        txt = decode_entities(_SAMI_BLANKS.sub('\n', '\n'.join(lines))).replace('\u00a0', ' ')
        txt = clean_lines(tidy_tags(txt))
        if js_trim(plain(txt)) == '':
            continue
        nxt = rows[i + 1]['t'] if i + 1 < len(rows) else row['t'] + 3000
        cues.append(_cue(row['t'], nxt, txt))
    return {'cues': cues, 'warnings': warnings, 'meta': {}}


_LRC_OFFSET = js_regex(r'^\s*\[offset:\s*([+-]?\d+)\s*\]', 'i')
_LRC_STAMP = js_regex(r'\[(\d{1,3}):(\d{2})(?:[.:](\d{1,3}))?\]', 'g')
_LRC_WORD_STAMP = js_regex(r'<\d{1,3}:\d{2}(?:[.:]\d{1,3})?>', 'g')


def parse_lrc(text):
    warnings, items, offset = [], [], 0
    for line in text.split('\n'):
        off = _LRC_OFFSET.search(line)
        if off:
            offset = int(off[1])
            continue
        stamps, last_end = [], 0
        while True:
            m = _LRC_STAMP.match(line, last_end)
            if not m:
                break
            stamps.append((int(m[1]) * 60 + int(m[2])) * 1000 + frac_ms(m[3]))
            last_end = m.end()
        if not stamps:
            continue
        words = js_trim(_LRC_WORD_STAMP.sub('', line[last_end:]))
        items.extend({'s': s, 'text': words} for s in stamps)
    if offset:
        note(warnings, 'offset', 'the file asked for its lines to move by ' + str(offset) + ' ms; that was applied', 1)
    items.sort(key=lambda it: it['s'])
    cues = []
    for i, it in enumerate(items):
        if not it['text']:
            continue
        s = it['s'] - offset
        nx = items[i + 1]['s'] - offset if i + 1 < len(items) else s + 4000
        cues.append(_cue(max(0, s), max(max(0, s) + 1, min(nx, s + 7000)), it['text']))
    return {'cues': cues, 'warnings': warnings, 'meta': {}}

# ------------------------------------------------------------ tables
# Comma, semicolon or tab separated, quoted fields allowed.


def split_rows(text, delim):
    rows, row, field, q, i, n = [], [], [], False, 0, len(text)
    while i < n:
        ch = text[i]
        if q:
            if ch == '"':
                if text[i + 1:i + 2] == '"':
                    field.append('"')
                    i += 1
                else:
                    q = False
            else:
                field.append(ch)
        elif ch == '"' and not field:
            q = True
        elif ch == delim:
            row.append(''.join(field))
            field = []
        elif ch == '\n':
            row.append(''.join(field))
            rows.append(row)
            row, field = [], []
        else:
            field.append(ch)
        i += 1
    if field or row:
        row.append(''.join(field))
        rows.append(row)
    return [r for r in rows if any(js_trim(c) != '' for c in r)]


def guess_delimiter(text):
    sample = text.split('\n')[:20]
    best, best_score = ',', -1
    for d in (',', ';', '\t'):
        counts = [line.count(d) for line in sample if js_trim(line)]
        if not counts:
            continue
        lo = min(counts)
        score = lo * 10 - (max(counts) - lo) if lo > 0 else -1
        if score > best_score:
            best_score, best = score, d
    return best if best_score > 0 else None


RX_CELL_TIME = js_regex(r'^\s*(?:\d+[:;])?\d{1,2}[:;]\d{2}(?:[.,:;]\d{1,3})?\s*$|^\s*\d+(?:[.,]\d+)?\s*$')
_CELL_LOOKS_TIMED = js_regex(r'^\s*(?:\d+[:;])?\d{1,2}[:;]\d{2}')


def looks_like_table(text):
    d = guess_delimiter(text)
    if not d:
        return False
    rows = split_rows('\n'.join(text.split('\n')[:30]), d)
    if len(rows) < 2:
        return False
    hits = sum(1 for r in rows[1:] if any(_CELL_LOOKS_TIMED.search(c) for c in r))
    return hits >= max(1, (len(rows) - 1) * 0.6)


_CELL_FRAMES = js_regex(r'^(\d+)[:;](\d{1,2})[:;](\d{1,2})[:;](\d{1,2})$')
_CELL_CLOCK = js_regex(r'^(?:(\d+):)?(\d{1,2}):(\d{2})(?:[.,](\d{1,3}))?$')
_CELL_NUMBER = js_regex(r'^\d+(?:[.,]\d+)?$')


def cell_time(s, fps=None, unit=None):
    s = js_trim(str(s))
    m = _CELL_FRAMES.search(s)
    if m:
        return rnd((int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + int(m[4]) * 1000 / (fps if truthy(fps) else 25))
    m = _CELL_CLOCK.search(s)
    if m:
        return (int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + frac_ms(m[4])
    if _CELL_NUMBER.search(s):
        v = float(s.replace(',', '.', 1))
        return rnd(v) if unit == 'ms' else rnd(v * 1000)
    return None


_TABLE_HEADER = js_regex(r'^(start|begin|in|from|start time|end|stop|out|to|end time|text|subtitle|caption|dialogue|line|speaker|name|duration|source in|record in)')
_COL_START = js_regex(r'^(start|begin|in\b|from|start ?time|time ?in|record in|source in|timecode in|timestamp|time)$')
_COL_END = js_regex(r'^(end|stop|out\b|to|end ?time|time ?out|record out|source out|timecode out)$')
_COL_DUR = js_regex(r'^(dur|duration|length)')
_COL_TEXT = js_regex(r'^(text|subtitle|caption|dialogue|line|transcript|words|content)')
_COL_SPEAKER = js_regex(r'^(speaker|name|character|voice|speaker name)')
_WHOLE_NUMBER = js_regex(r'^\s*\d+\s*$')
_LITERAL_NEWLINE = js_regex(r'\\n', 'g')


def _cell(r, c):
    return r[c] if 0 <= c < len(r) else None


def parse_table(text, opts=None):
    warnings, cues = [], []
    d = guess_delimiter(text) or ','
    rows = split_rows(text, d)
    if not rows:
        return {'cues': [], 'warnings': warnings, 'meta': {}}
    head = [js_trim(h).lower() for h in rows[0]]
    col = {'start': -1, 'end': -1, 'dur': -1, 'text': -1, 'speaker': -1}
    if any(_TABLE_HEADER.search(h) for h in head):
        for i, h in enumerate(head):
            if col['start'] < 0 and _COL_START.search(h):
                col['start'] = i
            elif col['end'] < 0 and _COL_END.search(h):
                col['end'] = i
            elif col['dur'] < 0 and _COL_DUR.search(h):
                col['dur'] = i
            elif col['text'] < 0 and _COL_TEXT.search(h):
                col['text'] = i
            elif col['speaker'] < 0 and _COL_SPEAKER.search(h):
                col['speaker'] = i
        rows = rows[1:]
    width = max((len(r) for r in rows), default=0)

    def timed_column(c):
        return sum(1 for r in rows if _cell(r, c) is not None and RX_CELL_TIME.search(r[c])) >= len(rows) * 0.8

    if col['start'] < 0:
        col['start'] = next((c for c in range(width) if timed_column(c)), -1)
    if col['end'] < 0 and col['dur'] < 0:
        col['end'] = next((c for c in range(col['start'] + 1, width) if timed_column(c)), -1)
    if col['text'] < 0:
        best_len = -1
        for c in range(width):
            if c in (col['start'], col['end'], col['dur'], col['speaker']):
                continue
            length = sum(js_len(_cell(r, c) or '') for r in rows)
            if length > best_len:
                best_len, col['text'] = length, c
    if col['start'] < 0 or col['text'] < 0:
        note(warnings, 'no-columns', 'no column of start times was found', 1)
        return {'cues': [], 'warnings': warnings, 'meta': {'columns': col}}
    numeric = (all(_WHOLE_NUMBER.search(_cell(r, col['start']) or '') for r in rows)
               and any(js_number(_cell(r, col['start']) or '') > 36000 for r in rows))
    unit = 'ms' if numeric else 's'
    fps = opts['fps'] if opts and truthy(opts.get('fps')) else 25
    skipped = 0
    for r in rows:
        s = cell_time(_cell(r, col['start']) or '', fps, unit)
        if col['end'] >= 0:
            e = cell_time(_cell(r, col['end']) or '', fps, unit)
        elif col['dur'] >= 0:
            dd = cell_time(_cell(r, col['dur']) or '', fps, unit)
            e = None if dd is None or s is None else s + dd
        else:
            e = None
        txt = _LITERAL_NEWLINE.sub('\n', _cell(r, col['text']) or '').replace('\r', '')
        if s is None or not js_trim(txt):
            skipped += 1
            continue
        speaker = js_trim(_cell(r, col['speaker']) or '') if col['speaker'] >= 0 else ''
        cues.append(_cue(s, e, clean_lines(tidy_tags(txt)), speaker))
    guessed = 0
    for i, c in enumerate(cues):
        if c['end'] is None or c['end'] <= c['start']:
            guessed += 1
            c['end'] = guess_end(c, cues[i + 1] if i + 1 < len(cues) else None)
    if guessed:
        note(warnings, 'end-guessed', 'rows had no end time; each ends when the next starts or when it has been on screen long enough to read', guessed)
    if skipped:
        note(warnings, 'rows-skipped', 'rows had no readable time or no words and were skipped', skipped)
    return {'cues': cues, 'warnings': warnings, 'meta': {'columns': col, 'delimiter': d}}


def guess_end(c, nxt):
    """When a line only has a start: long enough to read, never past the next."""
    end = c['start'] + clamp(rnd(visible_length(c['text']) / 15 * 1000), 1200, 7000)
    if nxt and c['start'] < nxt['start'] < end:
        end = nxt['start']
    return end

# ------------------------------------------------------------ transcripts
# "[00:01:02] words", "0:04 words", YouTube's copied transcript (time on one
# line, words on the next) and Otter-style "Name  0:03" headings.


RX_STAMP = js_regex(r'^\s*[\[(]?((?:\d{1,2}:)?\d{1,2}:\d{2}(?:[.,]\d{1,3})?)[\])]?\s*(?:[-\u2013:]\s+)?(.*)$')
RX_SPEAKER_STAMP = js_regex(r'^\s*([A-Z][\w .\'-]{0,40}?)\s{1,}((?:\d{1,2}:)?\d{1,2}:\d{2})\s*$')
_SPEAKER_PREFIX = js_regex(r'^([A-Z][\w .\'-]{0,30}):\s+(.*)$')


def count_transcript_stamps(text):
    return sum(1 for line in text.split('\n')[:200] if RX_STAMP.search(line) or RX_SPEAKER_STAMP.search(line))


def parse_transcript(text):
    warnings, items, cur = [], [], None
    for line in text.split('\n'):
        sp = RX_SPEAKER_STAMP.search(line)
        if sp:
            cur = {'s': cell_time(sp[2]), 'speaker': js_trim(sp[1]), 'words': []}
            items.append(cur)
            continue
        m = RX_STAMP.search(line)
        if m and cell_time(m[1]) is not None:
            cur = {'s': cell_time(m[1]), 'speaker': '', 'words': [m[2]] if m[2] else []}
            items.append(cur)
            continue
        if cur and js_trim(line):
            cur['words'].append(js_trim(line))
    cues = []
    for it in items:
        if not it['words']:
            continue
        w, speaker = ' '.join(it['words']), it['speaker']
        sm = _SPEAKER_PREFIX.search(w)
        if not speaker and sm:
            speaker, w = sm[1], sm[2]
        cues.append(_cue(it['s'], None, w, speaker))
    for i, c in enumerate(cues):
        c['end'] = guess_end(c, cues[i + 1] if i + 1 < len(cues) else None)
    if cues:
        note(warnings, 'end-guessed', 'a transcript gives start times only; each line ends when the next starts or when it has been on screen long enough to read', len(cues))
    return {'cues': cues, 'warnings': warnings, 'meta': {}}

# ------------------------------------------------------------ EBU STL
# The broadcast exchange format. A 1024-byte header, then 128-byte text
# blocks with timecodes in frames. Text is ISO 6937-ish; the common accents
# written before a letter are folded into the letter.


STL_ACCENTS = {0xC1: '\u0300', 0xC2: '\u0301', 0xC3: '\u0302', 0xC4: '\u0303', 0xC5: '\u0304', 0xC6: '\u0306',
               0xC7: '\u0307', 0xC8: '\u0308', 0xCA: '\u030a', 0xCB: '\u0327', 0xCD: '\u030b', 0xCE: '\u0328',
               0xCF: '\u030c'}
STL_SPECIAL = {0xA1: '\u00a1', 0xA2: '\u00a2', 0xA3: '\u00a3', 0xA9: '\u2018', 0xAA: '\u201c', 0xAB: '\u00ab',
               0xB4: '\u00d7', 0xB8: '\u00f7', 0xB9: '\u2019', 0xBA: '\u201d', 0xBB: '\u00bb', 0xBF: '\u00bf',
               0xD0: '\u2015', 0xE1: '\u00c6', 0xE8: '\u0141', 0xE9: '\u00d8', 0xEA: '\u0152', 0xF1: '\u00e6',
               0xF5: '\u0131', 0xF8: '\u0142', 0xF9: '\u00f8', 0xFA: '\u0153', 0xFB: '\u00df'}
_SPACE_RUN = js_regex(r' +', 'g')


def parse_stl(data):
    warnings, cues, n_bytes = [], [], len(data)

    def g(a, b):
        return ''.join(chr(data[i] if i < n_bytes else 0) for i in range(a, b))

    dfc = g(3, 11)
    fps = 30 if 'STL30' in dfc else (24 if 'STL24' in dfc or 'STL23' in dfc else 25)
    cct = g(12, 14)
    upper_half = CODEPAGES['iso-8859-15']

    def tc(p):
        return rnd((data[p] * 3600 + data[p + 1] * 60 + data[p + 2]) * 1000 + data[p + 3] * 1000 / fps)

    for k in range(floor((n_bytes - 1024) / 128)):
        o = 1024 + k * 128
        ebn, comment = data[o + 3], data[o + 15]
        if comment == 1 or ebn == 0xFE:
            continue
        start, end = tc(o + 5), tc(o + 9)
        txt, italic, pending = [], False, ''
        for i in range(o + 16, o + 128):
            b = data[i]
            if b == 0x8F:
                break
            if b == 0x8A:
                if italic:
                    txt.append('</i>')
                    italic = False
                txt.append('\n')
                continue
            if b == 0x80:
                if not italic:
                    txt.append('<i>')
                    italic = True
                continue
            if b == 0x81:
                if italic:
                    txt.append('</i>')
                    italic = False
                continue
            if b < 0x20 or 0x82 <= b <= 0x9F:
                continue
            if cct in ('00', ''):
                if b in STL_ACCENTS:
                    pending = STL_ACCENTS[b]
                    continue
                ch = chr(b) if b < 0x80 else STL_SPECIAL.get(b, '')
                if pending:
                    ch, pending = unicodedata.normalize('NFC', ch + pending), ''
                txt.append(ch)
            else:
                txt.append(chr(b) if b < 0x80 else upper_half[b - 128])
        if italic:
            txt.append('</i>')
        text = clean_lines(tidy_tags(_SPACE_RUN.sub(' ', ''.join(txt))))
        if not text:
            continue
        if ebn != 0xFF and cues and cues[-1]['start'] == start:
            cues[-1]['text'] += text
            continue
        cues.append(_cue(start, end, text, pos='top' if data[o + 13] and data[o + 13] < 8 else ''))
    if cues and cues[0]['start'] >= 36000000:
        for c in cues:
            c['start'] -= 36000000
            c['end'] -= 36000000
        note(warnings, 'tc-10h', 'times started at 10:00:00, the broadcast habit; they were moved to start from zero', 1)
    return {'cues': cues, 'warnings': warnings, 'meta': {'fps': fps}}

# ------------------------------------------------------------ one entry point


_LINE_ENDS = js_regex(r'\r\n?', 'g')
_UNKNOWN_SUB = 'The name says subtitles, but no times in any known layout were found inside. It may be cut short, or a different kind of file renamed.'
_UNKNOWN = ('No subtitle times were found. On cue reads SRT, WebVTT, ASS and SSA, YouTube SBV, MicroDVD and SubViewer '
            '.sub, TTML and DFXP, SAMI, LRC, EBU STL, tables with time columns and timed transcripts.')
_PARSERS = {'srt': parse_srt, 'vtt': parse_vtt, 'sbv': parse_sbv, 'subviewer': parse_subviewer, 'ttml': parse_ttml,
            'sami': parse_sami, 'lrc': parse_lrc, 'transcript': parse_transcript}


def read_subtitle_bytes(data, name=None, opts=None):
    """Bytes and a file name in, a readable account out.

    The result has ok set to True with the cues, format, encoding, language
    and oddities found, or ok set to False with a plain reason (why).
    """
    opts = opts or {}
    data = bytes(data)
    binary = sniff_binary(data, name)
    if binary and binary['kind'] == 'empty':
        return {'ok': False, 'name': name, 'why': binary['why']}
    if binary and binary['kind'] == 'zip':
        return {'ok': False, 'zip': True, 'name': name, 'why': 'This is a zip archive; its subtitle files are read one by one.'}
    if binary and binary['kind'] in ('refuse', 'media'):
        return {'ok': False, 'media': binary['kind'] == 'media', 'name': name, 'why': binary['why']}
    if binary and binary['kind'] == 'stl':
        enc = {'encoding': 'stl', 'label': 'EBU STL text', 'confidence': 'certain',
               'reason': 'the broadcast format sets its own characters', 'alternatives': []}
        return finish_doc({'name': name, 'format': 'stl', 'encoding': enc}, parse_stl(data), opts)
    enc = detect_encoding(data, opts.get('encoding'))
    text = _LINE_ENDS.sub('\n', enc['text']).replace('\u0000', '')
    moj = fix_mojibake(text)
    if moj['lines']:
        text = moj['text']
    fmt = opts['format'] if opts.get('format') and opts['format'] != 'auto' else detect_format(text, name)
    if fmt == 'html':
        return {'ok': False, 'name': name, 'why': 'This is a web page saved under a subtitle name (often a download page or an error page), not subtitles.'}
    if fmt == 'vobsub-idx':
        return {'ok': False, 'name': name, 'why': 'This is the index half of a VobSub pair (.idx and .sub). The subtitles themselves are pictures, which need OCR before they can be retimed as text.'}
    if fmt in ('unknown', 'unknown-sub'):
        return {'ok': False, 'name': name, 'why': _UNKNOWN_SUB if fmt == 'unknown-sub' else _UNKNOWN}
    if fmt in ('ass', 'ssa'):
        doc = parse_ass(text, fmt)
    elif fmt == 'microdvd':
        doc = parse_microdvd(text, opts)
    elif fmt == 'csv':
        doc = parse_table(text, opts)
    elif fmt in _PARSERS:
        doc = _PARSERS[fmt](text)
    else:
        return {'ok': False, 'name': name, 'why': 'Unknown format.'}
    if moj['lines']:
        note(doc['warnings'], 'mojibake', 'lines had letters garbled by an earlier wrong conversion (such as \u201c\u00c5\u2122\u201d for \u201c\u0159\u201d); they were turned back', moj['lines'])
    return finish_doc({'name': name, 'format': fmt, 'encoding': enc}, doc, opts)


def _usable(v):
    return v is not None and not (isinstance(v, float) and math.isnan(v))


def finish_doc(base, doc, opts=None):
    """Drop untimed cues, note what is odd, put cues in order, guess the language."""
    cues = [c for c in doc['cues'] if c and _usable(c['start']) and _usable(c['end'])]
    neg = sum(1 for c in cues if c['start'] < 0 or c['end'] < 0)
    zero = sum(1 for c in cues if c['end'] <= c['start'])
    if neg:
        note(doc['warnings'], 'negative', 'subtitles had times before zero', neg)
    if zero:
        note(doc['warnings'], 'backwards', 'subtitles ended before they began (shown in Check)', zero)
    unsorted = sum(1 for i in range(1, len(cues)) if cues[i]['start'] < cues[i - 1]['start'])
    if unsorted:
        cues = sorted(cues, key=lambda c: c['start'])
        note(doc['warnings'], 'order', 'subtitles were out of time order and were put in order', unsorted)
    fmt = base['format']
    if not cues:
        return {'ok': False, 'name': base['name'], 'format': fmt,
                'why': 'The file reads as ' + (FORMAT_NAMES.get(fmt) or fmt) + ', but no subtitles with times were found in it.',
                'warnings': doc['warnings']}
    lang = guess_language(cues, base['encoding'].get('lang'))
    span_end = 0
    for c in cues:
        span_end = max(span_end, c['end'])
    return {'ok': True, 'name': base['name'], 'format': fmt, 'formatName': FORMAT_NAMES.get(fmt) or fmt,
            'encoding': base['encoding'], 'cues': cues, 'warnings': doc['warnings'], 'meta': doc.get('meta') or {},
            'lang': lang, 'span': {'start': cues[0]['start'], 'end': span_end}}

# ------------------------------------------------------------ language
# A modest guess, used for file names such as film.cs.srt.


STOPWORDS = {
    'en': ['the', 'and', 'you', 'that', 'what', 'this', 'is', 'it', 'to', 'of', 'i', 'we', 'have', 'not', 'are', 'was', 'for', 'just'],
    'cs': ['je', 'to', 'se', 'na', 'že', 'ne', 'jsem', 'co', 'tak', 'jak', 'si', 'už', 'mi', 'by', 'ale', 'jsi', 'tady', 'není'],
    'sk': ['je', 'to', 'sa', 'na', 'že', 'nie', 'som', 'čo', 'tak', 'ako', 'si', 'už', 'mi', 'by', 'ale', 'tu', 'aj', 'ste'],
    'pl': ['nie', 'to', 'się', 'jest', 'że', 'na', 'co', 'jak', 'tak', 'mnie', 'już', 'ale', 'tu', 'czy', 'jestem'],
    'de': ['ich', 'die', 'der', 'und', 'nicht', 'das', 'du', 'ist', 'es', 'sie', 'wir', 'was', 'ein', 'mit'],
    'fr': ['je', 'de', 'est', 'pas', 'le', 'vous', 'la', 'tu', 'que', 'un', 'et', 'il', 'les', 'ça', 'ce'],
    'es': ['que', 'de', 'no', 'a', 'la', 'el', 'es', 'y', 'en', 'lo', 'un', 'por', 'me', 'qué', 'una'],
    'it': ['che', 'non', 'di', 'è', 'e', 'la', 'il', 'un', 'a', 'per', 'mi', 'sono', 'ti', 'ma', 'cosa'],
    'pt': ['que', 'não', 'de', 'o', 'a', 'é', 'e', 'um', 'eu', 'para', 'você', 'se', 'com', 'uma'],
    'nl': ['de', 'het', 'een', 'ik', 'je', 'is', 'niet', 'dat', 'en', 'van', 'wat', 'we', 'zijn'],
}
_CYRILLIC = js_regex(r'[а-яё]')
_GREEK = js_regex(r'[α-ω]')


def _words(text):
    """Runs of letters and apostrophes, as text.split(/[^\\p{L}']+/u) finds them."""
    out, cur = [], []
    for ch in text:
        if ch == "'" or ch.isalpha():
            cur.append(ch)
        elif cur:
            out.append(''.join(cur))
            cur = []
    if cur:
        out.append(''.join(cur))
    return out


def guess_language(cues, enc_lang=None):
    words, total = {}, 0
    for c in cues[:400]:
        for w in _words(plain(c['text']).lower()):
            words[w] = words.get(w, 0) + 1
            total += 1
    best, best_score = '', 0
    for lang, stops in STOPWORDS.items():
        hit = sum(words.get(w, 0) for w in stops)
        score = hit / total if total else 0
        if lang == enc_lang:
            score *= 1.3
        if score > best_score + 1e-12:
            best_score, best = score, lang
    if best_score < 0.05:
        everything = ' '.join(plain(c['text']).lower() for c in cues[:400])
        if _CYRILLIC.search(everything):
            return {'code': 'ru', 'name': 'Russian or another Cyrillic language', 'sure': False}
        if _GREEK.search(everything):
            return {'code': 'el', 'name': 'Greek', 'sure': False}
        if enc_lang:
            return {'code': enc_lang, 'name': LANG_NAMES.get(enc_lang), 'sure': False}
        return {'code': '', 'name': '', 'sure': False}
    return {'code': best, 'name': LANG_NAMES.get(best) or best, 'sure': best_score > 0.12}


_ZIP_SKIP = js_regex(r'\.(nfo|txt\.url|url|jpg|jpeg|png|gif|exe|html?)$', 'i')


def zip_wanted(name):
    """Zip members worth reading: not readme files, links, pictures or programs."""
    return not _ZIP_SKIP.search(name)
