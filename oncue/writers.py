"""Writers: cues out in every format, and file names players pick up."""

from .compat import js_num, js_regex, js_trim, rnd, to_fixed, truthy
from .core import clone_cue, fmt_time, plain, visible_length
from .formats import escape_xml

OUTPUTS = {
    'srt': {'ext': 'srt', 'label': 'SubRip .srt', 'note': 'Plays almost everywhere: VLC, televisions, Plex, YouTube, LinkedIn, Facebook.'},
    'vtt': {'ext': 'vtt', 'label': 'WebVTT .vtt', 'note': 'For web players, Vimeo, Teams and Zoom recordings, and HTML video.'},
    'ass': {'ext': 'ass', 'label': 'Advanced SubStation .ass', 'note': 'Keeps styles and placement; for mpv, VLC and anime fansub tools.'},
    'sbv': {'ext': 'sbv', 'label': 'YouTube .sbv', 'note': 'YouTube\u2019s own simple upload format.'},
    'ttml': {'ext': 'ttml', 'label': 'Timed Text .ttml', 'note': 'For broadcasters, streaming portals and Premiere Pro.'},
    'sub': {'ext': 'sub', 'label': 'MicroDVD .sub', 'note': 'Counts frames, not time: only for old players that ask for it.'},
    'subviewer': {'ext': 'sub', 'label': 'SubViewer 2 .sub', 'note': 'For older DVD players and some editing tools.'},
    'smi': {'ext': 'smi', 'label': 'SAMI .smi', 'note': 'For older Windows Media players.'},
    'lrc': {'ext': 'lrc', 'label': 'Lyrics .lrc', 'note': 'Start times only; for music players showing lyrics.'},
    'txt': {'ext': 'txt', 'label': 'Plain transcript .txt', 'note': 'The words as paragraphs, for reading or quoting.'},
    'csv': {'ext': 'csv', 'label': 'Spreadsheet .csv', 'note': 'One row per subtitle with times and reading speed.'},
}


def _srt_text(c, opts):
    t = c['text']
    if opts.get('speakers') and c['speaker']:
        t = c['speaker'] + ': ' + t
    if c['pos'] == 'top':
        t = '{\\an8}' + t
    return t


def write_srt(cues, opts):
    return '\n\n'.join(str(i + 1) + '\n' + fmt_time(c['start'], 'srt') + ' --> ' + fmt_time(c['end'], 'srt') + '\n'
                       + _srt_text(c, opts) for i, c in enumerate(cues)) + '\n'


_FONT = js_regex(r'<font[^>]*>|<\/font>', 'g')
_LT_NOT_TAG = js_regex(r'<(?!\/?(?:i|b|u)>)', 'g')
_GT_NOT_TAG = js_regex(r'(^|[^ibu])>', 'g')


def _vtt_escape(t):
    return _GT_NOT_TAG.sub(lambda m: m[1] + '&gt;', _LT_NOT_TAG.sub('&lt;', t.replace('&', '&amp;')))


def write_vtt(cues, opts, meta):
    out = [meta['header'] if meta and meta.get('header') else 'WEBVTT']
    if meta and meta.get('styles') is not None:
        out.extend('STYLE\n' + s for s in meta['styles'])
    for c in cues:
        vtt = c.get('vtt')
        settings = ''
        if vtt and vtt['settings'] and not opts.get('cleanSettings'):
            settings = ' ' + vtt['settings']
        elif c['pos'] == 'top':
            settings = ' line:0'
        if vtt and vtt['plain'] == c['text'] and not opts.get('dropSpeakerTags'):
            body = vtt['raw']
        else:
            body = _vtt_escape(_FONT.sub('', c['text']))
            if c['speaker']:
                body = (escape_xml(c['speaker']) + ': ' + body if opts.get('speakers')
                        else '<v ' + c['speaker'].replace('>', '') + '>' + body)
        out.append((vtt['id'] + '\n' if vtt and vtt['id'] else '') + fmt_time(c['start'], 'vtt') + ' --> '
                   + fmt_time(c['end'], 'vtt') + settings + '\n' + body)
    return '\n\n'.join(out) + '\n'


_ASS_COLOUR = js_regex(r'<font color="#?([0-9a-f]{6})">', 'gi')
_ANY_TAG = js_regex(r'<[^>]+>', 'g')
_SCRIPT_TYPE = js_regex(r'^ScriptType', 'i')
_ASS_STYLE_FORMAT = ('Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, '
                     'Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, '
                     'Shadow, Alignment, MarginL, MarginR, MarginV, Encoding')
_ASS_DEFAULT_STYLE = 'Style: Default,Arial,64,&H00FFFFFF,&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,3,1,2,80,80,60,1'


def _ass_escape(text, pos):
    t = (text.replace('<i>', '{\\i1}').replace('</i>', '{\\i0}').replace('<b>', '{\\b1}').replace('</b>', '{\\b0}')
         .replace('<u>', '{\\u1}').replace('</u>', '{\\u0}'))
    t = _ASS_COLOUR.sub(lambda m: '{\\c&H' + m[1][4:6] + m[1][2:4] + m[1][0:2] + '&}', t)
    t = _ANY_TAG.sub('', t.replace('</font>', '{\\c}')).replace('\n', '\\N')
    return ('{\\an8}' if pos == 'top' else '') + t


def write_ass(cues, opts, meta):
    meta = meta or {}
    if meta.get('scriptInfo'):
        info = list(meta['scriptInfo'])
    else:
        info = ['Title: ' + (opts.get('title') or 'Subtitles'), 'ScriptType: v4.00+', 'WrapStyle: 0',
                'ScaledBorderAndShadow: yes', 'PlayResX: 1920', 'PlayResY: 1080']
    if not any(_SCRIPT_TYPE.search(line) for line in info):
        info.append('ScriptType: v4.00+')
    info = ['ScriptType: v4.00+' if _SCRIPT_TYPE.search(line) else line for line in info]
    own_styles = meta.get('kind') == 'ass' and bool(meta.get('styleFormat'))
    styles = meta['styles'] if own_styles and meta.get('styles') else [_ASS_DEFAULT_STYLE]
    style_fmt = meta['styleFormat'] if own_styles and meta.get('styles') is not None else _ASS_STYLE_FORMAT
    events = []
    for c in cues:
        f = c['ass']['fields'] if c.get('ass') else {}
        text = c['ass']['raw'] if c.get('ass') and c['ass']['plain'] == c['text'] else _ass_escape(c['text'], c['pos'])
        style = (c['style'] or 'Default') if own_styles else 'Default'
        cells = [f.get('Layer') or '0', fmt_time(c['start'], 'ass'), fmt_time(c['end'], 'ass'), style,
                 (c['speaker'] or '').replace(',', ' '), f.get('MarginL') or '0', f.get('MarginR') or '0',
                 f.get('MarginV') or '0', f.get('Effect') or '']
        events.append('Dialogue: ' + ','.join(cells) + ',' + text)
    extra = ['[' + s['name'] + ']\n' + '\n'.join(s['lines']) for s in meta.get('sections') or []]
    return ('[Script Info]\n' + '\n'.join(info) + '\n\n[V4+ Styles]\n' + style_fmt + '\n' + '\n'.join(styles) + '\n\n'
            + ('\n\n'.join(extra) + '\n\n' if extra else '') + '[Events]\n'
            + 'Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n' + '\n'.join(events) + '\n')


def write_sbv(cues, opts):
    return '\n\n'.join(fmt_time(c['start'], 'sbv') + ',' + fmt_time(c['end'], 'sbv') + '\n'
                       + (c['speaker'] + ': ' if opts.get('speakers') and c['speaker'] else '') + plain(c['text'])
                       for c in cues) + '\n'


_TT_SPLIT = js_regex(r'(<\/?(?:i|b|u|font)[^>]*>)')
_TT_CLOSE = js_regex(r'^<\/(i|b|u)>$')
_TT_FONT = js_regex(r'^<\/?font')


def _ttml_segment(seg):
    if seg == '<i>':
        return '<span tts:fontStyle="italic">'
    if seg == '<b>':
        return '<span tts:fontWeight="bold">'
    if seg == '<u>':
        return '<span tts:textDecoration="underline">'
    if _TT_CLOSE.search(seg):
        return '</span>'
    if _TT_FONT.search(seg):
        return ''
    return escape_xml(seg).replace('\n', '<br/>')


def write_ttml(cues, opts):
    lang = opts.get('lang') or 'en'
    body = []
    for c in cues:
        parts = ((escape_xml(c['speaker']) + ': ' if opts.get('speakers') and c['speaker'] else '')
                 + ''.join(_ttml_segment(seg) for seg in _TT_SPLIT.split(c['text'])))
        body.append('      <p begin="' + fmt_time(c['start'], 'vtt') + '" end="' + fmt_time(c['end'], 'vtt') + '" region="'
                    + ('top' if c['pos'] == 'top' else 'bottom') + '">' + parts + '</p>')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<tt xmlns="http://www.w3.org/ns/ttml" xmlns:tts="http://www.w3.org/ns/ttml#styling" '
            'xmlns:ttp="http://www.w3.org/ns/ttml#parameter" ttp:timeBase="media" xml:lang="' + escape_xml(lang) + '">\n'
            '  <head>\n    <styling>\n      <style xml:id="base" tts:color="white" tts:textAlign="center" tts:fontSize="100%"/>\n    </styling>\n'
            '    <layout>\n      <region xml:id="bottom" tts:origin="10% 10%" tts:extent="80% 80%" tts:displayAlign="after"/>\n'
            '      <region xml:id="top" tts:origin="10% 10%" tts:extent="80% 80%" tts:displayAlign="before"/>\n    </layout>\n  </head>\n'
            '  <body style="base">\n    <div>\n' + '\n'.join(body) + '\n    </div>\n  </body>\n</tt>\n')


_ITALIC_LINE = js_regex(r'^<i>.*<\/i>$')
_ITALIC_OPEN = js_regex(r'<i>', 'g')


def write_microdvd(cues, opts):
    fps = opts['fps'] if truthy(opts.get('fps')) else 23.976
    lines = ['{1}{1}' + js_num(fps)]
    for c in cues:
        parts = []
        for line in c['text'].split('\n'):
            it = bool(_ITALIC_LINE.search(line)) and sum(1 for _ in _ITALIC_OPEN.finditer(line)) == 1
            parts.append(('{y:i}' if it else '') + plain(line))
        lines.append('{' + js_num(rnd(c['start'] * fps / 1000)) + '}{' + js_num(rnd(c['end'] * fps / 1000)) + '}' + '|'.join(parts))
    return '\n'.join(lines) + '\n'


def write_subviewer(cues, opts):
    head = ('[INFORMATION]\n[TITLE]' + (opts.get('title') or '') + '\n[AUTHOR]\n[SOURCE]\n[PRG]\n[FILEPATH]\n[DELAY]0\n'
            '[CD TRACK]0\n[COMMENT]\n[END INFORMATION]\n[SUBTITLE]\n[COLF]&HFFFFFF,[STYLE]bd,[SIZE]18,[FONT]Arial\n')
    return head + '\n\n'.join(fmt_time(c['start'], 'sub2') + ',' + fmt_time(c['end'], 'sub2') + '\n'
                              + plain(c['text']).replace('\n', '[br]') for c in cues) + '\n'


def write_sami(cues, opts):
    lang = (opts.get('lang') or 'en').upper()
    cls = lang + 'CC'
    rows = []
    for i, c in enumerate(cues):
        lines = [_LT_NOT_TAG.sub('&lt;', line.replace('&', '&amp;')) for line in _FONT.sub('', c['text']).split('\n')]
        rows.append('<SYNC Start=' + js_num(rnd(c['start'])) + '><P Class=' + cls + '>' + '<br>'.join(lines))
        nxt = cues[i + 1] if i + 1 < len(cues) else None
        if not nxt or nxt['start'] > c['end']:
            rows.append('<SYNC Start=' + js_num(rnd(c['end'])) + '><P Class=' + cls + '>&nbsp;')
    return ('<SAMI>\n<HEAD>\n<TITLE>' + escape_xml(opts.get('title') or '') + '</TITLE>\n<STYLE TYPE="text/css">\n<!--\n'
            'P { font-family: Arial; text-align: center; }\n.' + cls + ' { Name: ' + lang + '; lang: ' + (opts.get('lang') or 'en')
            + '; }\n-->\n</STYLE>\n</HEAD>\n<BODY>\n' + '\n'.join(rows) + '\n</BODY>\n</SAMI>\n')


def write_lrc(cues, opts):
    head = '[ti:' + opts['title'] + ']\n' if opts.get('title') else ''
    return head + '\n'.join('[' + fmt_time(c['start'], 'lrc') + ']' + plain(c['text']).replace('\n', ' / ') for c in cues) + '\n'


_DASH_START = js_regex(r'^\s*-\s*')
_SPACE_RUNS = js_regex(r'\s+', 'g')


def write_txt(cues, opts):
    """A transcript: lines joined into paragraphs, with a new paragraph at a
    long pause or a change of speaker."""
    paras, cur, last_end = [], None, -1e9
    for c in cues:
        words = ' '.join(w for w in (js_trim(_DASH_START.sub('', line, count=1)) for line in plain(c['text']).split('\n')) if w)
        if not words:
            continue
        if not cur or c['start'] - last_end > 2500 or (c['speaker'] and c['speaker'] != cur['speaker']):
            cur = {'start': c['start'], 'speaker': c['speaker'], 'words': []}
            paras.append(cur)
        cur['words'].append(words)
        last_end = c['end']
    out = []
    for p in paras:
        head = ('[' + fmt_time(p['start'], 'clock') + '] ' if opts.get('stamps') else '') + (p['speaker'] + ': ' if p['speaker'] else '')
        out.append(head + _SPACE_RUNS.sub(' ', ' '.join(p['words'])))
    return '\n\n'.join(out) + '\n'


_CSV_QUOTE = js_regex(r'[",\n;]')


def _csv_cell(s):
    s = s if isinstance(s, str) else js_num(s)
    return '"' + s.replace('"', '""') + '"' if _CSV_QUOTE.search(s) else s


def write_csv(cues, opts):
    rows = [['number', 'start', 'end', 'start_seconds', 'end_seconds', 'duration_seconds', 'characters_per_second', 'speaker', 'text']]
    for i, c in enumerate(cues):
        d = (c['end'] - c['start']) / 1000
        rows.append([i + 1, fmt_time(c['start'], 'vtt'), fmt_time(c['end'], 'vtt'), to_fixed(c['start'] / 1000, 3),
                     to_fixed(c['end'] / 1000, 3), to_fixed(d, 3), to_fixed(visible_length(c['text']) / d, 1) if d > 0 else '',
                     c['speaker'] or '', plain(c['text'])])
    return '\n'.join(','.join(_csv_cell(x) for x in r) for r in rows) + '\n'


def write_subtitles(cues, fmt, opts=None, meta=None):
    """Cues to text in one of the OUTPUTS formats.

    opts may hold lang, title, fps, speakers, stamps, crlf, cleanSettings and
    dropSpeakerTags; meta is the source file's meta, used to keep VTT headers
    and ASS styles.
    """
    opts = opts or {}
    cues_out = []
    for c in cues:
        if js_trim(plain(c['text'])) != '' or c.get('sign'):
            o = clone_cue(c)
            o['start'] = max(0, rnd(o['start']))
            o['end'] = max(o['start'], rnd(o['end']))
            cues_out.append(o)
    if fmt == 'srt':
        text = write_srt(cues_out, opts)
    elif fmt == 'vtt':
        text = write_vtt(cues_out, opts, meta if meta and meta.get('header') else None)
    elif fmt == 'ass':
        text = write_ass(cues_out, opts, meta)
    elif fmt == 'sbv':
        text = write_sbv(cues_out, opts)
    elif fmt == 'ttml':
        text = write_ttml(cues_out, opts)
    elif fmt == 'sub':
        text = write_microdvd(cues_out, opts)
    elif fmt == 'subviewer':
        text = write_subviewer(cues_out, opts)
    elif fmt == 'smi':
        text = write_sami(cues_out, opts)
    elif fmt == 'lrc':
        text = write_lrc(cues_out, opts)
    elif fmt == 'txt':
        text = write_txt(cues_out, opts)
    elif fmt == 'csv':
        text = write_csv(cues_out, opts)
    else:
        raise ValueError('Unknown output format ' + str(fmt))
    if opts.get('crlf'):
        text = text.replace('\n', '\r\n')
    return text


_EXTENSION = js_regex(r'\.[^.\/\\]{1,5}$')
_NAME_SUFFIX = js_regex(r'\.([A-Za-z][A-Za-z0-9]{1,8})(?:[-_]([A-Za-z]{2,4}))?$')
NAME_TAGS = ['synced', 'fixed', 'retimed', 'shifted', 'unrolled', 'converted', 'captions', 'utf8', 'forced', 'sdh', 'hi', 'cc']
# Language codes players understand at the end of a subtitle file's name
# (ISO 639-1 and the common ISO 639-2 forms), so "Mad.Max.srt" keeps "Max".
LANG_CODES = ('en cs sk pl de fr es it pt ru uk hu ro hr sl sr bg el tr nl da no nb nn sv fi et lv lt zh ja ko ar he hi th vi id ms ca eu gl is ga cy mk sq bs fa '
              'eng cze ces slo slk pol ger deu fre fra spa ita por rus ukr hun rum ron hrv slv srp bul gre ell tur dut nld dan nor swe fin est lav lit chi zho jpn kor ara heb hin tha vie ind may msa cat').split(' ')


def output_name(source_name, fmt, opts=None):
    """Names players pick up on their own: "Film.Name.cs.srt" next to
    "Film.Name.mp4" is found by VLC, Plex, Jellyfin, Kodi and Infuse."""
    opts = opts or {}
    base = _EXTENSION.sub('', str(opts.get('videoName') or source_name or 'subtitles'), count=1)
    # language codes and earlier steps' tags come off the end ("film.en.synced.en"
    # is "film"), so a name does not pile up as the file goes through several
    if not opts.get('videoName'):
        was = None
        while was != base:
            was = base
            base = _NAME_SUFFIX.sub(lambda m: '' if (not m[2] and m[1].lower() in NAME_TAGS) or m[1].lower() in LANG_CODES else m[0], base, count=1)
    lang = '.' + opts['lang'] if opts.get('lang') else ''
    tag = '.' + opts['tag'] if opts.get('tag') else ''
    ext = OUTPUTS[fmt]['ext'] if fmt in OUTPUTS else fmt
    return (base or 'subtitles') + lang + tag + '.' + ext
