"""Small pieces every part of the model uses: times, plain text, cue copies.

Times are whole milliseconds. A cue is a dict with the keys start, end, text,
speaker, pos and style, and sometimes ass, vtt and sign. The text keeps line
breaks as "\\n" and a small set of tags: <i>, <b>, <u> and <font color="...">.
"""

import copy

from .compat import floor, js_num, js_regex, js_trim, rnd, truthy

VERSION = '1.0'


def clamp(x, lo, hi):
    return lo if x < lo else (hi if x > hi else x)


def pad(n, w):
    s = js_num(abs(n))
    while len(s) < w:
        s = '0' + s
    return s


def clone_cue(c):
    """A copy that can be changed without touching the original."""
    o = {'start': c['start'], 'end': c['end'], 'text': c['text'], 'speaker': c.get('speaker') or '',
         'pos': c.get('pos') or '', 'style': c.get('style') or ''}
    if c.get('ass') is not None:
        o['ass'] = copy.deepcopy(c['ass'])
    if c.get('vtt') is not None:
        o['vtt'] = copy.deepcopy(c['vtt'])
    if c.get('sign'):
        o['sign'] = True
    return o


def clone_cues(cues):
    return [clone_cue(c) for c in cues]


_TAGS = js_regex(r'<\/?(?:i|b|u|font)(?:\s[^>]*)?>', 'gi')


def plain(text):
    """The words of a cue: tags removed, entities left as typed."""
    return _TAGS.sub('', text if isinstance(text, str) else str(text))


def visible_length(text):
    """Characters a viewer reads, not counting line breaks."""
    return len(plain(text).replace('\n', ''))


def line_lengths(text):
    return [len(line) for line in plain(text).split('\n')]


def rng(seed):
    """mulberry32: a small seeded generator, so the sample is the same every time."""
    state = [seed & 0xFFFFFFFF]

    def imul(a, b):
        return (a * b) & 0xFFFFFFFF

    def next_value():
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        t = state[0]
        t = imul(t ^ (t >> 15), t | 1)
        t = (t ^ ((t + imul(t ^ (t >> 7), t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296

    return next_value


def fmt_time(ms, style=None):
    """A time written the way each format wants it."""
    if ms < 0:
        ms = 0
    ms = rnd(ms)
    h, m, s, f = floor(ms / 3600000), floor(ms / 60000) % 60, floor(ms / 1000) % 60, ms % 1000
    if style == 'srt':
        return pad(h, 2) + ':' + pad(m, 2) + ':' + pad(s, 2) + ',' + pad(f, 3)
    if style == 'vtt':
        return pad(h, 2) + ':' + pad(m, 2) + ':' + pad(s, 2) + '.' + pad(f, 3)
    if style == 'sbv':
        return js_num(h) + ':' + pad(m, 2) + ':' + pad(s, 2) + '.' + pad(f, 3)
    if style in ('ass', 'sub2'):
        cs = rnd(ms / 10)
        h, m, s = floor(cs / 360000), floor(cs / 6000) % 60, floor(cs / 100) % 60
        return (js_num(h) if style == 'ass' else pad(h, 2)) + ':' + pad(m, 2) + ':' + pad(s, 2) + '.' + pad(cs % 100, 2)
    if style == 'lrc':
        cs = rnd(ms / 10)
        m, s = floor(cs / 6000), floor(cs / 100) % 60
        return pad(m, 2) + ':' + pad(s, 2) + '.' + pad(cs % 100, 2)
    lead = js_num(h) + ':' + pad(m, 2) if truthy(h) else js_num(m)
    if style == 'clock':
        return lead + ':' + pad(s, 2)
    return lead + ':' + pad(s, 2) + '.' + pad(f, 3)


def fmt_span(ms):
    """A length of time for sentences: "1.5 s", "2 min 4 s"."""
    a = abs(ms)
    if a < 1000:
        return js_num(rnd(a)) + ' ms'
    if a < 60000:
        s = a / 1000
        return js_num(rnd(s * 100) / 100 if s < 10 else rnd(s * 10) / 10) + ' s'
    mins, secs = floor(a / 60000), rnd((a % 60000) / 1000)
    if secs == 60:
        mins, secs = mins + 1, 0
    return js_num(mins) + ' min' + (' ' + js_num(secs) + ' s' if truthy(secs) else '')


def frac_ms(d):
    """Milliseconds from the digits after the decimal point: "5" is 500."""
    if not d:
        return 0
    if len(d) == 1:
        return int(d) * 100
    if len(d) == 2:
        return int(d) * 10
    return int(d[:3])


_SPACES = js_regex(r'\s+', 'g')
_TC_FRAMES = js_regex(r'^(\d+):(\d{1,2}):(\d{1,2})[:;](\d{1,2})$')
_TC_CLOCK = js_regex(r'^(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?$')
_TC_UNITS = js_regex(r'^(?:(\d+(?:[.,]\d+)?)h)?(?:(\d+(?:[.,]\d+)?)m(?!s))?(?:(\d+(?:[.,]\d+)?)s)?(?:(\d+)ms)?$', 'i')
_TC_SECONDS = js_regex(r'^\d+(?:[.,]\d+)?$')


def parse_time_input(s, fps=None):
    """Read a typed time: "1:02:03,5", "62.5", "1m 2s", "-0.4", "00:01:02:12" (frames)."""
    s = _SPACES.sub('', js_trim(str(s)))
    if not s:
        return None
    sign = 1
    if s[0] in '-\u2212':
        sign, s = -1, s[1:]
    elif s[0] == '+':
        s = s[1:]
    m = _TC_FRAMES.search(s)
    if m:
        return sign * rnd((int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + int(m[4]) * 1000 / (fps if truthy(fps) else 25))
    m = _TC_CLOCK.search(s)
    if m:
        return sign * ((int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3])) * 1000 + frac_ms(m[4]))
    m = _TC_UNITS.search(s)
    if m and (m[1] or m[2] or m[3] or m[4]):
        t = 0
        if m[1]:
            t += float(m[1].replace(',', '.', 1)) * 3600000
        if m[2]:
            t += float(m[2].replace(',', '.', 1)) * 60000
        if m[3]:
            t += float(m[3].replace(',', '.', 1)) * 1000
        if m[4]:
            t += int(m[4])
        return sign * rnd(t)
    if _TC_SECONDS.search(s):
        return sign * rnd(float(s.replace(',', '.', 1)) * 1000)
    return None


def note(warnings, kind, text, count=1):
    """Add to a file's list of oddities, counting repeats of the same kind."""
    count = count or 1
    for w in warnings:
        if w['kind'] == kind:
            w['count'] += count
            return
    warnings.append({'kind': kind, 'text': text, 'count': count})


def first_index(seq, item):
    """Array.prototype.indexOf for identity, as used on lists of dicts."""
    for i, x in enumerate(seq):
        if x is item:
            return i
    return -1
