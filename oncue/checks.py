"""Checks against a house style, and the fixes that mend what they find."""

import math

from .compat import INF, js_len, js_num, js_regex, js_slice, js_trim, rnd
from .core import clone_cue, clone_cues, fmt_span, fmt_time, line_lengths, plain, visible_length
from .formats import tidy_tags

PRESETS = {
    'streaming': {'label': 'Streaming service', 'hint': 'close to the big streaming services\u2019 English style: 42 characters a line, 20 a second',
                  'maxChars': 42, 'maxLines': 2, 'maxCps': 20, 'minDur': 833, 'maxDur': 7000, 'minGap': 83},
    'tv': {'label': 'UK television', 'hint': 'shorter lines and a gentler pace, as broadcasters ask: 37 characters a line, 17 a second',
           'maxChars': 37, 'maxLines': 2, 'maxCps': 17, 'minDur': 1000, 'maxDur': 7000, 'minGap': 80},
    'social': {'label': 'Phone video', 'hint': 'short lines for a portrait phone screen: 32 characters a line, 17 a second',
               'maxChars': 32, 'maxLines': 2, 'maxCps': 17, 'minDur': 700, 'maxDur': 5000, 'minGap': 40},
    'children': {'label': 'Children', 'hint': 'slower, for young readers: 37 characters a line, 13 a second',
                 'maxChars': 37, 'maxLines': 2, 'maxCps': 13, 'minDur': 1500, 'maxDur': 7000, 'minGap': 83},
    'relaxed': {'label': 'Just watching', 'hint': 'only what really gets in the way at home: 47 characters a line, 25 a second',
                'maxChars': 47, 'maxLines': 3, 'maxCps': 25, 'minDur': 500, 'maxDur': 10000, 'minGap': 0},
}

PROBLEM_KINDS = {
    'order': {'label': 'Ends before it starts', 'sev': 3},
    'overlap': {'label': 'Overlaps the next', 'sev': 3},
    'fast': {'label': 'Too fast to read', 'sev': 2},
    'lines': {'label': 'Too many lines', 'sev': 2},
    'long_line': {'label': 'Line too long', 'sev': 2},
    'short': {'label': 'Flashes by', 'sev': 2},
    'gap': {'label': 'Flicker gap', 'sev': 1},
    'long': {'label': 'Stays too long', 'sev': 1},
    'empty': {'label': 'Empty', 'sev': 1},
    'dup': {'label': 'Repeated', 'sev': 1},
    'ad': {'label': 'Advert or credit', 'sev': 2},
    'ocr': {'label': 'Scanning slips', 'sev': 1},
    'hi': {'label': 'Sound labels', 'sev': 0},
    'late': {'label': 'After the sound ends', 'sev': 2},
}

RX_AD = js_regex(r'(https?:\/\/|www\.|\.(com|org|net|info|tv|cz|sk|pl|ru)\b|subtitles?\s+(by|from|downloaded|ripped|synced|created|edited|provided)|sync(ed)?\s*(by|&|and)\s*correct|synced\s+and|ripped\s+by|encoded\s+by|captioning\s+(sponsored|made\s+possible|by)|opensubtitles|addic7ed|subscene|podnapisi|support\s+us\s+and\s+become|advertise\s+your|p\u0159elo\u017eil|p\u0159eklad\s*:|\u010dasov\u00e1n\u00ed\s*:|titulky\s+(stahujte|z\s|na\s|vytvo\u0159il|p\u0159elo\u017eil))', 'i')
RX_HI_BRACKET = js_regex(r"\[[^\]\n]{1,60}\]|\([A-Z0-9][A-Z0-9 ,.'!?-]{1,50}\)|\(\s*(?:laughs?|sighs?|groans?|gasps?|chuckles?|coughs?|sobs?|screams?|music|applause|whispers?|grunts?|sniffs?|panting|cheering|crying|indistinct[^)]*|in [a-z]+|on (?:radio|phone|tv)|door [a-z]+s?|phone (?:rings|buzzes))\s*\)", 'g')
RX_HI_SPEAKER = js_regex(r"^(\s*-?\s*)([A-Z][A-Z0-9 .'-]{1,24}):\s*", 'gm')
OCR_RULES = [
    (js_regex(r"\bl(['\u2019])(m|ll|ve|d)\b", 'g'), 'I$1$2'),
    (js_regex(r"\bI(['\u2019])II\b", 'g'), 'I$1ll'),
    (js_regex(r'\b(?:l|\|)(t|f|s|n)\b', 'g'), 'I$1'),
    (js_regex(r"(^|[\s\"'(\u201c-])l(?=\s+(?:am|have|had|was|will|would|can|could|think|know|mean|want|don't|didn't|just|need|guess|said|told|love)\b)", 'g'), '$1I'),
    (js_regex(r'\b([a-z]+)II\b', 'g'), '$1ll'),
    (js_regex(r'\bAII\b', 'g'), 'All'),
    (js_regex(r'(^|\s)\|(?=\s)', 'g'), '$1I'),
    (js_regex(r'\b(?:Wel|wel)l?I\b', 'g'), 'Well'),
]
_DOLLAR = js_regex(r'\$(\d)', 'g')


def cps(c):
    """Reading speed in characters a second (infinite for a cue with no time)."""
    d = (c['end'] - c['start']) / 1000
    return visible_length(c['text']) / d if d > 0 else INF


def _preset(preset):
    return PRESETS[preset] if isinstance(preset, str) else preset


def check_cues(cues, preset, opts=None):
    """Every problem with every cue, judged against a preset."""
    p, opts = _preset(preset), opts or {}
    problems, counts = [], {}

    def add(i, kind, msg, value, limit):
        problems.append({'i': i, 'kind': kind, 'msg': msg, 'value': value, 'limit': limit})
        counts[kind] = counts.get(kind, 0) + 1

    for i, c in enumerate(cues):
        nxt = cues[i + 1] if i + 1 < len(cues) else None
        txt, dur = plain(c['text']), c['end'] - c['start']
        if not js_trim(txt):
            add(i, 'empty', 'has no words', 0, 0)
            continue
        if dur <= 0:
            add(i, 'order', 'ends ' + fmt_span(-dur) + ' before it starts', dur, 0)
        if not c.get('sign'):
            speed = cps(c)
            if dur > 0 and speed > p['maxCps'] + 0.05:
                shown = rnd(speed * 10) / 10
                add(i, 'fast', js_num(shown) + ' characters a second (aim for ' + js_num(p['maxCps']) + ')', shown, p['maxCps'])
            lens = line_lengths(c['text'])
            longest = max(lens)
            if longest > p['maxChars']:
                add(i, 'long_line', 'a line of ' + js_num(longest) + ' characters (aim for ' + js_num(p['maxChars']) + ')', longest, p['maxChars'])
            if len(lens) > p['maxLines']:
                add(i, 'lines', js_num(len(lens)) + ' lines (aim for ' + js_num(p['maxLines']) + ')', len(lens), p['maxLines'])
            if 0 < dur < p['minDur']:
                add(i, 'short', 'on screen for ' + fmt_span(dur) + ' (aim for at least ' + fmt_span(p['minDur']) + ')', dur, p['minDur'])
            if dur > p['maxDur']:
                add(i, 'long', 'on screen for ' + fmt_span(dur) + ' (aim for at most ' + fmt_span(p['maxDur']) + ')', dur, p['maxDur'])
        if nxt and not c.get('sign') and not nxt.get('sign'):
            gap = nxt['start'] - c['end']
            if gap < 0 and nxt.get('pos') == c.get('pos'):
                add(i, 'overlap', 'overlaps the next by ' + fmt_span(-gap), gap, 0)
            elif 0 < gap < p['minGap']:
                add(i, 'gap', 'gap of ' + fmt_span(gap) + ' to the next makes the screen flicker', gap, p['minGap'])
            if js_trim(plain(nxt['text'])) == js_trim(txt) and nxt['start'] - c['end'] < 1000:
                add(i, 'dup', 'the same words appear again straight after', 0, 0)
        if RX_AD.search(txt):
            shown = txt.replace('\n', ' ')
            add(i, 'ad', 'looks like an advert or credit: \u201c' + (js_slice(shown, 0, 59) + '\u2026' if js_len(shown) > 60 else shown) + '\u201d', 0, 0)
        o = ocr_fix(c['text'], opts.get('lang'))
        if o['count']:
            add(i, 'ocr', js_num(o['count']) + ' likely scanning slip' + ('s' if o['count'] > 1 else '') + ' (such as \u201cl\u201d for \u201cI\u201d)', o['count'], 0)
        if hi_remove(c['text'])['text'] != c['text']:
            add(i, 'hi', 'has sound labels or speaker names for deaf viewers', 0, 0)
        if opts.get('mediaEnd') and c['start'] > opts['mediaEnd']:
            add(i, 'late', 'starts after the sound ends at ' + fmt_time(opts['mediaEnd'], 'clock'), c['start'], opts['mediaEnd'])
    return {'problems': problems, 'counts': counts, 'preset': p}


def ocr_fix(text, lang=None):
    """Mend the usual slips of picture-to-text software (English only)."""
    if lang and lang != 'en':
        return {'text': text, 'count': 0}
    count = 0

    def apply(template):
        def one(m):
            nonlocal count
            count += 1
            return _DOLLAR.sub(lambda d: (m.group(int(d[1])) or '') if int(d[1]) <= m.re.groups else '', template)
        return one

    for rx, template in OCR_RULES:
        text = rx.sub(apply(template), text)
    return {'text': text, 'count': count}


_SPACE_PAIRS = js_regex(r'\s{2,}', 'g')
_EDGE_SPACE = js_regex(r'^\s+|\s+$', 'g')
_NOT_WORDS = js_regex(r'[-\u2013\u266a#\s.,]', 'g')
_LONE_DASH = js_regex(r'^(<[ibu]>)?\s*-\s*')


def hi_remove(text):
    """Take out sound labels and speaker names meant for deaf viewers."""
    t = RX_HI_SPEAKER.sub(r'\1', RX_HI_BRACKET.sub('', text))
    lines = (_EDGE_SPACE.sub('', _SPACE_PAIRS.sub(' ', line)) for line in t.split('\n'))
    t = '\n'.join(line for line in lines if _NOT_WORDS.sub('', plain(line)) != '')
    if len(t.split('\n')) == 1:
        t = _LONE_DASH.sub(r'\1', t, count=1)
    return {'text': tidy_tags(t)}


_DIALOGUE_START = js_regex(r'^\s*(<[ibu]>)*\s*[-\u2013]')
_SPACES = js_regex(r' +')
_ENDS_FULL = js_regex(r'[.!?\u2026]$')
_ENDS_COMMA = js_regex(r'[,;:]$')
# words a line should not end on (they belong with what follows), and words
# a new line starts well on (a clause or a phrase begins there)
_WEAK_WORD = js_regex(r'^(a|an|the|to|of|and|or|but|in|on|at|for|with|from|by|into|as|this|that|these|those|my|your|his|her|its|our|their|I)$', 'i')
_GOOD_START = js_regex(r'^(and|but|or|so|because|which|who|that|when|while|if|then|to|in|on|at|for|with|from|by|into|as|the|a|an)$', 'i')


def reflow(text, max_chars, max_lines):
    """Re-break a cue's words into balanced lines no longer than max_chars,
    keeping dialogue (lines that start with a dash) one speaker per line."""
    lines = text.split('\n')
    # two speakers stay on their own lines: a turn wrapped onto a second line
    # goes back to its speaker, and nothing else is moved
    if len(lines) > 1 and _DIALOGUE_START.search(lines[0]) and sum(1 for line in lines if _DIALOGUE_START.search(line)) >= 2:
        turns = []
        for line in lines:
            if _DIALOGUE_START.search(line):
                turns.append(js_trim(line))
            elif js_trim(plain(line)):
                turns[-1] += ' ' + js_trim(line)
        fit = len(turns) <= max_lines and all(len(plain(t)) <= max_chars for t in turns)
        return {'text': '\n'.join(turns) if fit and len(turns) < len(lines) else text, 'fits': fit}
    words = [w for w in _SPACES.split(text.replace('\n', ' ')) if w]

    def length(ws):
        return len(plain(' '.join(ws)))

    if length(words) <= max_chars:
        return {'text': ' '.join(words), 'fits': True}
    # a wall of words can never fit a caption: fill lines in turn rather than
    # trying every way of cutting it (which grows with the cube of its length)
    if len(words) > 60:
        filled, cur = [], ''
        for w in words:
            cand = cur + ' ' + w if cur else w
            if cur and len(plain(cand)) > max_chars:
                filled.append(cur)
                cur = w
            else:
                cur = cand
        if cur:
            filled.append(cur)
        return {'text': '\n'.join(filled), 'fits': len(filled) <= max_lines and all(len(plain(line)) <= max_chars for line in filled)}
    best = None
    for n in range(2, max(2, max_lines) + 1):
        cand = best_break(words, n, max_chars, length)
        if cand and (not best or cand['cost'] < best['cost']):
            best = cand
        if cand and cand['fits']:
            break
    if not best:
        return {'text': text, 'fits': False}
    return {'text': '\n'.join(' '.join(ws) for ws in best['lines']), 'fits': best['fits'] and len(best['lines']) <= max_lines}


def best_break(words, n, max_chars, length):
    """Try every way of cutting the words into n lines (two, or else three):
    cost is the longest line, nudged towards breaking after punctuation and
    towards a bottom line at least as long as the top (the "pyramid")."""
    best, count = None, len(words)

    def consider(cuts):
        nonlocal best
        lines, prev = [], 0
        for c in cuts + [count]:
            lines.append(words[prev:c])
            prev = c
        if any(not line for line in lines):
            return
        lens = [length(line) for line in lines]
        longest = max(lens)
        cost = longest * 10
        for c in cuts:
            before = plain(words[c - 1])
            if _ENDS_FULL.search(before):
                cost -= 80
            elif _ENDS_COMMA.search(before):
                cost -= 40
            if _WEAK_WORD.search(before):
                cost += 100
            if _GOOD_START.search(plain(words[c])):
                cost -= 35
        if len(lens) == 2 and lens[0] > lens[1]:
            cost += 4
        fits = longest <= max_chars
        if not fits:
            cost += 1000 + (longest - max_chars) * 50
        if not best or cost < best['cost']:
            best = {'lines': lines, 'cost': cost, 'fits': fits}

    if n == 2:
        for a in range(1, count):
            consider([a])
    else:
        for x in range(1, count - 1):
            for y in range(x + 1, count):
                consider([x, y])
    return best


_ENDS_SENTENCE = js_regex(r'[.!?\u2026]$')
_ENDS_PAUSE = js_regex(r'[,;:]$')


def split_cue(c, min_gap=0):
    """Split one cue whose words will not fit into two, at the best sentence or
    clause break, sharing the time by the number of characters."""
    words = [w for w in _SPACES.split(c['text'].replace('\n', ' ')) if w] if plain(c['text']) == c['text'] else None
    if not words or len(words) < 4:
        return None
    total, best, best_cost, left = js_len(' '.join(words)), -1, INF, 0
    for k in range(1, len(words)):
        left += js_len(words[k - 1]) + (1 if k > 1 else 0)
        cost = abs(left - total / 2)
        if _ENDS_SENTENCE.search(words[k - 1]):
            cost -= total * 0.25
        elif _ENDS_PAUSE.search(words[k - 1]):
            cost -= total * 0.12
        if cost < best_cost:
            best_cost, best = cost, k
    a, b = ' '.join(words[:best]), ' '.join(words[best:])
    la, lb = js_len(a), js_len(b)
    cut = c['start'] + rnd((c['end'] - c['start']) * la / (la + lb))
    gap = min_gap or 0
    first, second = clone_cue(c), clone_cue(c)
    first['text'], first['end'] = a, max(first['start'] + 1, cut - math.floor(gap / 2))
    second['text'], second['start'] = b, min(c['end'] - 1, cut + math.ceil(gap / 2))
    for part in (first, second):
        part.pop('ass', None)
        part.pop('vtt', None)
    return [first, second]


FIX_DEFAULTS = {'removeAds': True, 'ocr': True, 'removeHI': False, 'reflow': True, 'split': False, 'overlaps': True,
                'gaps': True, 'extend': True, 'dedupe': True, 'removeEmpty': True}


def fix_cues(cues, preset, options=None, lang=None):
    """Mend what the checks find. Returns the new cues and a log of every change."""
    p = _preset(preset)
    o = {k: (options[k] if options and k in options else v) for k, v in FIX_DEFAULTS.items()}
    items, log = clone_cues(cues), []

    def rec(kind, i, before, after):
        log.append({'kind': kind, 'i': i, 'before': before, 'after': after})

    if o['removeAds']:
        kept = []
        for i, c in enumerate(items):
            if RX_AD.search(plain(c['text'])):
                rec('ad', i, c['text'], '')
            else:
                kept.append(c)
        items = kept
    if o['removeHI']:
        for i, c in enumerate(items):
            r = hi_remove(c['text'])['text']
            if r != c['text']:
                rec('hi', i, c['text'], r)
                c['text'] = r
    if o['ocr']:
        for i, c in enumerate(items):
            r = ocr_fix(c['text'], lang)
            if r['count']:
                rec('ocr', i, c['text'], r['text'])
                c['text'] = r['text']
    if o['removeEmpty']:
        kept = []
        for i, c in enumerate(items):
            if not js_trim(plain(c['text'])) and not c.get('sign'):
                rec('empty', i, c['text'], '')
            else:
                kept.append(c)
        items = kept
    if o['dedupe']:
        kept = []
        for i, c in enumerate(items):
            prev = kept[-1] if kept else None
            if prev and js_trim(plain(prev['text'])) == js_trim(plain(c['text'])) and c['start'] - prev['end'] < 1000:
                was = fmt_time(prev['end'], 'srt')
                prev['end'] = max(prev['end'], c['end'])
                rec('dup', i, c['text'], 'joined to the one before (now ends ' + fmt_time(prev['end'], 'srt') + ', was ' + was + ')')
            else:
                kept.append(c)
        items = kept
    if o['reflow']:
        for i, c in enumerate(items):
            if c.get('sign'):
                continue
            lens = line_lengths(c['text'])
            if max(lens) > p['maxChars'] or len(lens) > p['maxLines']:
                r = reflow(c['text'], p['maxChars'], p['maxLines'])
                if r['text'] != c['text']:
                    rec('reflow', i, c['text'], r['text'])
                    c['text'] = r['text']
    if o['split']:
        out = []
        for i, c in enumerate(items):
            lens = line_lengths(c['text'])
            if not c.get('sign') and (len(lens) > p['maxLines'] or max(lens) > p['maxChars']):
                parts = split_cue(c, p['minGap'])
                if parts:
                    for q in parts:
                        q['text'] = reflow(q['text'], p['maxChars'], p['maxLines'])['text']
                    rec('split', i, c['text'], parts[0]['text'] + ' | ' + parts[1]['text'])
                    out.extend(parts)
                    continue
            out.append(c)
        items = out
    for i in range(len(items) - 1):
        c, n = items[i], items[i + 1]
        if c.get('sign') or n.get('sign'):
            continue
        gap = n['start'] - c['end']
        if o['overlaps'] and gap < 0 and c['pos'] == n['pos']:
            ne = n['start'] - p['minGap']
            if ne - c['start'] >= 300:
                rec('overlap', i, fmt_time(c['end'], 'srt'), fmt_time(ne, 'srt'))
                c['end'] = ne
        elif o['gaps'] and 0 < gap < p['minGap']:
            ne = n['start'] - p['minGap']
            if ne - c['start'] >= 300:
                rec('gap', i, fmt_time(c['end'], 'srt'), fmt_time(ne, 'srt'))
                c['end'] = ne
    if o['extend']:
        for i, c in enumerate(items):
            if c.get('sign'):
                continue
            need = max(p['minDur'], rnd(visible_length(c['text']) / p['maxCps'] * 1000))
            if c['end'] - c['start'] >= need:
                continue
            limit = items[i + 1]['start'] - p['minGap'] if i + 1 < len(items) else INF
            target = min(c['start'] + min(need, p['maxDur']), limit)
            if target > c['end']:
                rec('extend', i, fmt_time(c['end'], 'srt'), fmt_time(target, 'srt'))
                c['end'] = target
    return {'cues': items, 'log': log}
