"""Captions from a script, and automatic captions that roll.

A script (or a transcript without times) is cut into captions for a style,
then matched to the runs of talking found in the sound, sentence by sentence,
the way sentence aligners match two translations. Automatic captions that
repeat the line before (as downloaded from video sites) become whole lines.
The same steps as the browser app, giving the same results.
"""

import math
import unicodedata

from .checks import PRESETS, reflow
from .compat import INF, js_regex, js_trim, rnd
from .core import clamp, plain, visible_length
from .sync import FRAME_MS

_BLOCKS = js_regex(r'\n\s*\n')
_SPACES = js_regex(r'\s+')
_LABEL = js_regex(r'^([^:\n]+):\s+([\s\S]*)$')
_LABEL_MARK = js_regex(r'[ .\'\u2019\u0300-\u036f-]')
_DIGITS = js_regex(r'^[0-9]+$')
_NOT_A_SPEAKER = js_regex(r'^(step|part|chapter|section|page|scene|act|line|item|number|no|question|q|figure|table|track|episode|season|verse|rule|point|option|level|day|week|room|task|exercise|lesson|unit|round|stage|phase|slide|note|tip|example)$', 'i')
_NAME_WORDS = js_regex(r' +')
_SENTENCE = js_regex(r'[^.!?\u2026]+(?:[.!?\u2026]+["\'\u201d\u2019)]*|$)\s*')
_CLAUSE_END = js_regex(r'[,;:\u2013]$')
_JOINER = js_regex(r'^(and|but|or|so|because|which|who|that|when|while|if|then)$', 'i')


def _preset(preset):
    return PRESETS[preset] if isinstance(preset, str) else preset


def split_script(text, preset):
    """Cut a script into captions: paragraphs and sentences first, then long
    sentences at the best clause break, until each piece fits the style's
    lines. "NAME: words" at the start of a paragraph becomes the speaker."""
    p = _preset(preset)
    room = p['maxChars'] * p['maxLines']
    out, group, paras = [], -1, []
    # a blank line, or a new line that starts with a speaker, starts a turn
    for block in _BLOCKS.split(str(text).replace('\r\n', '\n').replace('\r', '\n')):
        cur = []
        for line in block.split('\n'):
            if cur and speaker_label(js_trim(line)):
                paras.append('\n'.join(cur))
                cur = []
            cur.append(line)
        if cur:
            paras.append('\n'.join(cur))
    for para in paras:
        para = js_trim(_SPACES.sub(' ', para))
        if not para:
            continue
        speaker = ''
        sm = speaker_label(para)
        if sm:
            speaker, para = sm['name'], sm['rest']
        sentences = [m[0] for m in _SENTENCE.finditer(para) if m[0]] or [para]
        pending = ''
        for s in sentences:
            s = js_trim(s)
            if not s:
                continue
            if pending and len(pending + ' ' + s) <= min(room, p['maxChars'] + 8) and len(pending) < 14:
                pending += ' ' + s
                continue
            if pending:
                group += 1
                out += [{'text': c, 'speaker': speaker, 'group': group} for c in cut_sentence(pending, room)]
            pending = s
        if pending:
            group += 1
            out += [{'text': c, 'speaker': speaker, 'group': group} for c in cut_sentence(pending, room)]
    return [{'text': reflow(c['text'], p['maxChars'], p['maxLines'])['text'], 'speaker': c['speaker'], 'group': c['group']}
            for c in out]


def speaker_label(line):
    """"Name: words", where the name starts with a capital, is up to four
    words and 25 characters, and has only letters (of any alphabet, so "Zoë"
    and "Jiří" count), spaces, full stops, apostrophes and hyphens, or "Guard 2"."""
    m = _LABEL.match(line)
    if not m:
        return None
    name = unicodedata.normalize('NFC', m[1])
    words = _NAME_WORDS.split(js_trim(name))

    def capital(w):
        return w[0].upper() == w[0] and w[0].lower() != w[0]
    if not js_trim(name) or len(name) > 25 or len(words) > 4 or not capital(words[0]):
        return None
    # "Speaker 2" or "Guard 1", as scripts number unnamed voices (not "Step 2")
    numbered = (len(words) > 1 and _DIGITS.search(words[-1]) and all(capital(w) for w in words[:-1])
                and not (len(words) == 2 and _NOT_A_SPEAKER.search(words[0])))
    letters = ' '.join(words[:-1]) if numbered else name
    if not all(ch.lower() != ch.upper() or _LABEL_MARK.search(ch) for ch in letters):
        return None
    return {'name': name, 'rest': m[2]}


def cut_sentence(s, room):
    """A sentence too long for one caption, cut where a reader would pause."""
    if len(s) <= room:
        return [s]
    words, total = s.split(' '), len(s)
    best, best_cost, left = -1, INF, 0
    for k in range(1, len(words)):
        left += len(words[k - 1]) + (1 if k > 1 else 0)
        cost = abs(left - total / 2)
        if _CLAUSE_END.search(words[k - 1]):
            cost -= total * 0.18
        if _JOINER.search(words[k]):
            cost -= total * 0.08
        if cost < best_cost:
            best_cost, best = cost, k
    return cut_sentence(' '.join(words[:best]), room) + cut_sentence(' '.join(words[best:]), room)


def speech_runs(frames, min_ms=150, energy=None):
    """Runs of speech in the sound, in milliseconds. Given the frame loudness,
    long runs that hardly rise and fall are left out: talking goes up and
    down with every syllable, while music, a hum or traffic holds steady.
    "Hardly" is judged against this recording's own talking, so a flat
    voice on a noisy track is not mistaken for music."""
    runs, i, n = [], 0, len(frames)
    while i < n:
        if not frames[i]:
            i += 1
            continue
        j = i
        while j < n and frames[j]:
            j += 1
        if (j - i) * FRAME_MS >= (min_ms or 150):
            runs.append({'s': i * FRAME_MS, 'e': j * FRAME_MS, 'sd': _spread(energy, i, j) if energy is not None and j - i >= 50 else -1})
        i = j
    sds = sorted(r['sd'] for r in runs if r['sd'] >= 0)
    # the typical rise and fall of this recording's sounds of half a second
    # or more; with only one to go by, only a near-constant sound (a tone or
    # a hum) counts as steady
    typical = sds[len(sds) // 2] if len(sds) >= 3 else (sds[1] if len(sds) == 2 else 0)
    limit = min(4.5, typical * 0.6) if len(sds) >= 2 else 2.5
    return [{'s': r['s'], 'e': r['e']} for r in runs
            if not (energy is not None and r['e'] - r['s'] >= 3000 and r['sd'] < limit)]


def _spread(energy, i, j):
    mean = 0
    for k in range(i, j):
        mean += energy[k]
    mean /= j - i
    sq = 0
    for k in range(i, j):
        sq += (energy[k] - mean) * (energy[k] - mean)
    return math.sqrt(sq / (j - i))


def split_runs(runs, energy, want):
    """When the talking hardly pauses (a quick speaker, or a noisy room) there
    are far fewer runs than sentences, so the longest runs are cut at their
    quietest moment until there are enough to share out."""
    runs = [{'s': r['s'], 'e': r['e']} for r in runs]
    while len(runs) < want:
        at, longest = -1, 0
        for k, r in enumerate(runs):
            if r['e'] - r['s'] > longest:
                longest, at = r['e'] - r['s'], k
        if longest < 1200:
            break
        r = runs[at]
        cut = math.floor((r['s'] + r['e']) / 2 / FRAME_MS)
        if energy is not None:
            low = INF
            f = (r['s'] + 400) / FRAME_MS
            while f < (r['e'] - 400) / FRAME_MS:
                if energy[int(f)] < low:
                    low, cut = energy[int(f)], int(f)
                f += 1
        runs[at:at + 1] = [{'s': r['s'], 'e': cut * FRAME_MS}, {'s': (cut + 1) * FRAME_MS, 'e': r['e']}]
    return runs


ALIGN_SHAPES = [(1, 1), (1, 2), (2, 1), (1, 3), (3, 1), (2, 2), (1, 4), (2, 3), (3, 2), (0, 1)]


def align_runs(weight, lengths, rate, gap_after=None):
    """The best grouping of pieces (by weight) against runs (by length):
    groups of up to three pieces and four runs, scored by how well the
    talking's length fits the words' length; a run may be skipped as noise."""
    P, R = len(weight), len(lengths)
    width = R + 1
    C = [INF] * ((P + 1) * width)
    how = [-1] * ((P + 1) * width)
    cw, cl = [0], [0]
    for w in weight:
        cw.append(cw[-1] + w)
    for length in lengths:
        cl.append(cl[-1] + length)
    C[0] = 0
    for i in range(P + 1):
        for j in range(R + 1):
            here = C[i * width + j]
            if here == INF:
                continue
            for s, (m, n) in enumerate(ALIGN_SHAPES):
                if i + m > P or j + n > R:
                    continue
                if not m:
                    cost = 0.6 + (cl[j + n] - cl[j]) / 1000 * 0.5
                else:
                    E, S = (cw[i + m] - cw[i]) * rate, cl[j + n] - cl[j]
                    r = math.log(S / E)
                    cost = 6 * r * r + 0.35 * (m - 1) + 0.25 * (n - 1)
                    if gap_after is not None:
                        for q in range(j, j + n - 1):
                            cost += max(0, gap_after[q] - 700) / 1000 * 1.5
                k = (i + m) * width + j + n
                if here + cost < C[k]:
                    C[k], how[k] = here + cost, s
    out, ii, jj = [], P, R
    while ii > 0 or jj > 0:
        s = how[ii * width + jj]
        if s < 0:
            break
        m, n = ALIGN_SHAPES[s]
        ii, jj = ii - m, jj - n
        out.append({'i': ii, 'm': m, 'j': jj, 'n': n})
    out.reverse()
    return out


def time_script(pieces, activity, preset, opts=None):
    """Time script pieces against the speech, sentence by sentence; a little
    time to finish reading is added into the silence after each caption."""
    opts = opts or {}
    p = _preset(preset)
    cues = []
    weight = [visible_length(c['text']) + 3 for c in pieces]
    start_ms = opts.get('startMs') or 0
    end_ms = opts.get('endMs') or INF
    runs = []
    if activity:
        runs = [r for r in speech_runs(activity['frames'], 120, activity.get('energy')) if r['e'] > start_ms and r['s'] < end_ms]
    def reading_pace(t):
        laid = []
        for c in pieces:
            d = clamp(rnd(visible_length(c['text']) / (p['maxCps'] * 0.8) * 1000), p['minDur'], p['maxDur'])
            laid.append(_cue(t, t + d, c))
            t += d + 300
        return laid
    if not pieces or not runs:
        return {'cues': reading_pace(start_ms), 'fromSound': False}
    # so little talking for so many words that timing them to it would cram
    # the captions: they are laid out at reading pace from where it starts
    laid = reading_pace(runs[0]['s'])
    if runs[-1]['e'] - runs[0]['s'] < (laid[-1]['end'] - laid[0]['start']) * 0.4:
        return {'cues': laid, 'fromSound': False, 'tooLittle': True}
    # sentences (pieces cut from one sentence travel together) against runs
    units = []
    for i, c in enumerate(pieces):
        if units and 'group' in c and c['group'] is not None and units[-1]['group'] == c['group']:
            units[-1]['pieces'].append(i)
        else:
            units.append({'group': c.get('group'), 'pieces': [i]})
    uw = [sum(weight[i] for i in u['pieces']) for u in units]
    if len(runs) * 2 < len(units):
        runs = split_runs(runs, activity.get('energy'), math.ceil(len(units) * 0.75))
    lengths = [r['e'] - r['s'] for r in runs]
    gaps = [runs[k + 1]['s'] - r['e'] if k + 1 < len(runs) else 0 for k, r in enumerate(runs)]
    rate = sum(lengths) / sum(uw)
    groups = None
    for _ in range(3):
        groups = align_runs(uw, lengths, rate, gaps)
        we = se = 0
        for g in groups:
            if g['m']:
                we += sum(uw[g['i']:g['i'] + g['m']])
                se += sum(lengths[g['j']:g['j'] + g['n']])
        if not we or abs(se / we - rate) < rate * 0.01:
            break
        rate = se / we

    def share_runs(chosen, gr):
        if len(chosen) == len(gr):
            return [{'s': r['s'], 'e': r['e']} for r in gr]
        w = [weight[i] for i in chosen]
        tot = sum(w)
        talk = sum(r['e'] - r['s'] for r in gr)

        def real_at(sp):
            acc = 0
            for r in gr:
                length = r['e'] - r['s']
                if sp <= acc + length + 1e-9:
                    return r['s'] + (sp - acc)
                acc += length
            return gr[-1]['e']
        bounds, acc = [{'e': gr[0]['s'], 's': gr[0]['s']}], 0
        for k in range(len(w) - 1):
            acc += w[k]
            b = real_at(talk * acc / tot)
            reach = 0.35 * min(w[k], w[k + 1]) / tot * talk + 300
            best = None
            # a pause near the boundary is where the caption really changes
            for q in range(len(gr) - 1):
                mid = (gr[q]['e'] + gr[q + 1]['s']) / 2
                if abs(mid - b) < reach and (best is None or abs(mid - b) < abs((best['e'] + best['s']) / 2 - b)):
                    best = {'e': gr[q]['e'], 's': gr[q + 1]['s']}
            bounds.append(best if best is not None and best['e'] > bounds[-1]['s'] else {'e': b, 's': b})
        return [{'s': bounds[k]['s'], 'e': bounds[k + 1]['e'] if k + 1 < len(w) else gr[-1]['e']} for k in range(len(w))]

    for g in groups:
        if not g['m']:
            continue
        chosen = []
        for u in range(g['i'], g['i'] + g['m']):
            chosen += units[u]['pieces']
        for k, span in enumerate(share_runs(chosen, runs[g['j']:g['j'] + g['n']])):
            cues.append(_cue(rnd(span['s']), rnd(span['e']), pieces[chosen[k]]))
    # if the runs could not be matched sentence by sentence, the captions
    # share all the talking by their length instead
    shared = len(cues) < len(pieces)
    if shared:
        rate = sum(lengths) / sum(uw)
        cues = [_cue(rnd(span['s']), rnd(span['e']), pieces[k]) for k, span in enumerate(share_runs(list(range(len(pieces))), runs))]
    # in order, and a little time to finish reading, into the silence after
    for z in range(1, len(cues)):
        if cues[z]['start'] < cues[z - 1]['start'] + 300:
            cues[z]['start'] = cues[z - 1]['start'] + 300
    for z, c in enumerate(cues):
        limit = cues[z + 1]['start'] - p['minGap'] if z + 1 < len(cues) else c['end'] + 600
        want = max(c['end'] + 250, c['start'] + p['minDur'], c['start'] + rnd(visible_length(c['text']) / p['maxCps'] * 1000))
        c['end'] = max(min(c['end'], limit), min(want, limit, c['start'] + p['maxDur']))
        if c['end'] <= c['start']:
            c['end'] = c['start'] + 1
    return {'cues': cues, 'fromSound': True, 'shared': shared, 'rate': rnd(rate * 10) / 10}


def _cue(start, end, piece):
    return {'start': start, 'end': end, 'text': piece['text'], 'speaker': piece.get('speaker') or '', 'pos': '', 'style': ''}


def is_rolling(cues):
    """Automatic captions that roll up a line at a time: each caption starts
    with the line the one before ended on."""
    if len(cues) < 3:
        return False
    hits = 0
    for i in range(1, len(cues)):
        prev_lines = plain(cues[i - 1]['text']).split('\n')
        first = plain(cues[i]['text']).split('\n')[0]
        if first and first == prev_lines[-1]:
            hits += 1
    return hits >= (len(cues) - 1) * 0.3


def unroll(cues, preset):
    """Rolling automatic captions as ordinary ones: each line shows from when
    its words arrive until the next line does."""
    p = _preset(preset)
    lines = []
    for c in cues:
        if c['end'] - c['start'] <= 50:
            continue
        for line in plain(c['text']).split('\n'):
            line = js_trim(line)
            if not line:
                continue
            if lines and lines[-1]['text'] == line:
                lines[-1]['until'] = max(lines[-1]['until'], c['end'])
                continue
            if any(x['text'] == line and c['start'] - x['start'] < 15000 for x in lines):
                continue
            lines.append({'text': line, 'start': c['start'], 'until': c['end'], 'speaker': c.get('speaker') or ''})
    out = []
    for i, line in enumerate(lines):
        end = lines[i + 1]['start'] - p['minGap'] if i + 1 < len(lines) else line['until']
        if end - line['start'] < 300:
            end = line['start'] + 300
        out.append({'start': line['start'], 'end': end, 'text': reflow(line['text'], p['maxChars'], p['maxLines'])['text'],
                    'speaker': line['speaker'], 'pos': '', 'style': ''})
    return out

