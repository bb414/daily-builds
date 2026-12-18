"""Timing: shifts, frame-rate changes, and finding where people talk.

Every timing change is t' = a * t + b, applied to start and end. find_sync()
works a and b out by comparing where the subtitles are with where speech is
heard in the sound (or with another subtitle file already in time).

numpy is used for the cross-correlation when it is installed; without it a
plain Python FFT does the same job. The correlations are whole numbers, so
the answers are identical either way.
"""

import math
import re
from array import array

from .compat import INF, ceil, floor, rnd
from .checks import hi_remove
from .core import clone_cue, fmt_span, plain

try:
    import numpy
except ImportError:
    numpy = None

USE_NUMPY = numpy is not None
SQRT1_2 = 0.7071067811865476
FRAME_MS, BLOCK = 10, 10


def apply_linear(cues, a, b, start=None, stop=None):
    """Move cues start..stop (all by default) to a * t + b."""
    lo = 0 if start is None else start
    hi = len(cues) - 1 if stop is None else stop
    out = []
    for i, c in enumerate(cues):
        o = clone_cue(c)
        if lo <= i <= hi:
            o['start'], o['end'] = rnd(a * c['start'] + b), rnd(a * c['end'] + b)
        out.append(o)
    return out


def two_point(p1, p2):
    """Two lines you can hear: where the file has them ('was') and where they
    really are ('now'). None when both are the same line."""
    if p1['was'] == p2['was']:
        return None
    a = (p2['now'] - p1['now']) / (p2['was'] - p1['was'])
    return {'a': a, 'b': p1['now'] - a * p1['was']}


FPS_PAIRS = [
    {'from': 25, 'to': 23.976, 'label': 'made for a 25 frames-a-second release (UK and European TV, PAL DVDs), playing on a 23.976 film copy'},
    {'from': 23.976, 'to': 25, 'label': 'made for a 23.976 film copy, playing on a 25 frames-a-second release (UK and European TV, PAL DVDs)'},
    {'from': 25, 'to': 24, 'label': 'made for a 25 frames-a-second release, playing on a 24 frames-a-second copy'},
    {'from': 24, 'to': 25, 'label': 'made for a 24 frames-a-second copy, playing on a 25 frames-a-second release'},
    {'from': 24, 'to': 23.976, 'label': 'made for 24 frames a second, playing on 23.976'},
    {'from': 23.976, 'to': 24, 'label': 'made for 23.976 frames a second, playing on 24'},
    {'from': 30, 'to': 29.97, 'label': 'made for 30 frames a second, playing on 29.97'},
    {'from': 29.97, 'to': 30, 'label': 'made for 29.97 frames a second, playing on 30'},
]


def exact_fps(f):
    return 24000 / 1001 if f == 23.976 else (30000 / 1001 if f == 29.97 else (60000 / 1001 if f == 59.94 else f))


def fps_ratio(src, dst):
    return exact_fps(src) / exact_fps(dst)


def describe_ratio(r):
    """The frame-rate mix-up a speed change matches, if any."""
    if abs(r - 1) < 1e-6:
        return None
    for p in FPS_PAIRS:
        if abs(fps_ratio(p['from'], p['to']) - r) < 2e-4:
            return p
    return None

# ------------------------------------------------------------ finding speech in the sound


def biquad(kind, f0, fs, q):
    """Second-order filter coefficients (the RBJ audio cookbook)."""
    w = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w), math.sin(w)
    al = sw / (2 * q)
    if kind == 'lowpass':
        b0, b1, b2 = (1 - cw) / 2, 1 - cw, (1 - cw) / 2
    elif kind == 'highpass':
        b0, b1, b2 = (1 + cw) / 2, -(1 + cw), (1 + cw) / 2
    else:
        b0, b1, b2 = al, 0, -al
    a0, a1, a2 = 1 + al, -2 * cw, 1 - al
    return [b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0]


class SpeechMeter:
    """Speech activity worked out piece by piece.

    Feed it the sound in chunks of samples, in order, then call result(). The
    numbers are exactly those of speech_activity() on the whole recording,
    but only one number per 10 ms frame is kept, so a two-hour film never
    has to sit in memory.
    """

    def __init__(self, sample_rate):
        self.frame_len = rnd(sample_rate * FRAME_MS / 1000)
        if self.frame_len < 1:
            raise ValueError('The sample rate is too low to find speech in.')
        self.high = biquad('highpass', 250, sample_rate, SQRT1_2)
        self.low = biquad('lowpass', 3000, sample_rate, SQRT1_2) if sample_rate / 2 > 3400 else None
        self.state = (0, 0, 0, 0, 0, 0, 0, 0)
        self.acc, self.count = 0, 0
        self.energy = array('d')

    def feed(self, samples):
        h0, h1, h2, h3, h4 = self.high
        x1, x2, y1, y2, u1, u2, w1, w2 = self.state
        acc, count, fl, energy, log10 = self.acc, self.count, self.frame_len, self.energy, math.log10
        if self.low:
            l0, l1, l2, l3, l4 = self.low
            for x0 in samples:
                y0 = h0 * x0 + h1 * x1 + h2 * x2 - h3 * y1 - h4 * y2
                x2, x1, y2, y1 = x1, x0, y1, y0
                v = l0 * y0 + l1 * u1 + l2 * u2 - l3 * w1 - l4 * w2
                u2, u1, w2, w1 = u1, y0, w1, v
                acc += v * v
                count += 1
                if count == fl:
                    energy.append(10 * log10(acc / fl + 1e-10))
                    acc, count = 0, 0
        else:
            for x0 in samples:
                v = h0 * x0 + h1 * x1 + h2 * x2 - h3 * y1 - h4 * y2
                x2, x1, y2, y1 = x1, x0, y1, v
                acc += v * v
                count += 1
                if count == fl:
                    energy.append(10 * log10(acc / fl + 1e-10))
                    acc, count = 0, 0
        self.state = (x1, x2, y1, y2, u1, u2, w1, w2)
        self.acc, self.count = acc, count

    def result(self):
        energy = self.energy
        nf = len(energy)
        ordered = sorted(energy)
        quiet = ordered[floor(0.1 * (nf - 1))] if nf else -100
        loud = ordered[floor(0.95 * (nf - 1))] if nf else -100
        on = quiet + 0.45 * (loud - quiet)
        off = on - 3
        frames, state = bytearray(nf), 0
        for g, e in enumerate(energy):
            if state:
                if e < off:
                    state = 0
            elif e > on:
                state = 1
            frames[g] = state
        fill_gaps(frames, 20)
        drop_short(frames, 8)
        return {'frames': frames, 'energy': energy, 'floor': quiet, 'level': loud, 'frameMs': FRAME_MS,
                'durationMs': nf * FRAME_MS, 'weak': loud - quiet < 6, 'speechShare': frames.count(1) / nf if nf else 0}


def speech_activity(samples, sample_rate):
    """Where people are talking, in 10 ms frames. Speech band only (250 Hz to
    3 kHz), a threshold set from this recording's own quiet and loud parts,
    and smoothing so breaths between words do not split a sentence."""
    meter = SpeechMeter(sample_rate)
    meter.feed(samples)
    return meter.result()


def fill_gaps(fr, max_gap):
    """Join speech either side of a short silence."""
    n = len(fr)
    for m in re.finditer(b'\x00+', bytes(fr)):
        i, j = m.span()
        if i > 0 and j < n and j - i < max_gap:
            fr[i:j] = b'\x01' * (j - i)


def drop_short(fr, min_run):
    """Forget bursts of sound too short to be speech."""
    for m in re.finditer(b'\x01+', bytes(fr)):
        i, j = m.span()
        if j - i < min_run:
            fr[i:j] = bytes(j - i)


def is_spoken(c):
    """Lines someone says: not positioned signs, and not sound labels such as
    [DOOR SLAMS], which have no voice under them and would pull the match."""
    return not c.get('sign') and plain(hi_remove(c['text'])['text']).strip() != ''


LONGEST_MATCH = 15000


def clip_cue(c):
    """A line left on screen for minutes (a typing slip in the file) counts
    as 15 seconds when matched against speech, so it cannot swamp the match."""
    if c['end'] - c['start'] > LONGEST_MATCH:
        return {'start': c['start'], 'end': c['start'] + LONGEST_MATCH, 'text': c['text'], 'sign': c.get('sign')}
    return c


def spoken_cues(cues):
    found = [c for c in cues if is_spoken(c)]
    return [clip_cue(c) for c in (found if found else [c for c in cues if not c.get('sign')])]


def presence_frames(cues, a, b, n_frames):
    """1 for every 10 ms frame a cue is on screen after moving it to a * t + b."""
    fr = bytearray(n_frames)
    for c in cues:
        if c.get('sign'):
            continue
        s, e = floor((a * c['start'] + b) / FRAME_MS), floor((a * c['end'] + b) / FRAME_MS)
        s = max(s, 0) if s == s else s
        e = min(e, n_frames) if e == e else e
        if s < e:
            fr[s:e] = b'\x01' * (e - s)
    return fr


def blocks(fr):
    """Frames in blocks of ten, each scored from -10 (silent) to 10 (all speech)."""
    return [2 * fr[k:k + BLOCK].count(1) - BLOCK for k in range(0, len(fr) - BLOCK + 1, BLOCK)]


_TO_DIGITS = bytes.maketrans(b'\x00\x01', b'01')


def _bits(fr):
    """Frames as one big integer, frame i in bit i, for fast exact counting."""
    return int(bytes(fr)[::-1].translate(_TO_DIGITS), 2) if len(fr) else 0


def fft(re_, im, inverse=False):
    """Radix-2 FFT of two lists (real and imaginary parts), in place."""
    n = len(re_)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            re_[i], re_[j] = re_[j], re_[i]
            im[i], im[j] = im[j], im[i]
    size = 2
    while size <= n:
        half = size >> 1
        step = (2 if inverse else -2) * math.pi / size
        cos_t = [math.cos(step * k) for k in range(half)]
        sin_t = [math.sin(step * k) for k in range(half)]
        for i in range(0, n, size):
            for k in range(half):
                a, b = i + k, i + k + half
                c, s = cos_t[k], sin_t[k]
                xr = re_[b] * c - im[b] * s
                xi = re_[b] * s + im[b] * c
                re_[b], im[b] = re_[a] - xr, im[a] - xi
                re_[a] += xr
                im[a] += xi
        size <<= 1
    if inverse:
        for i in range(n):
            re_[i] /= n
            im[i] /= n


def next_pow2(n):
    p = 1
    while p < n:
        p <<= 1
    return p


def cross_correlate(x, y, max_lag, cache=None):
    """corr[L] = sum over k of x[k + L] * y[k], for L in -max_lag..max_lag,
    rounded to whole numbers. cache keeps x's transform between calls."""
    m = next_pow2(len(x) + len(y) + 1)
    lim = min(max_lag, m - 1)
    if USE_NUMPY:
        key = ('numpy', m)
        xf = cache.get(key) if cache is not None else None
        if xf is None:
            xf = numpy.fft.rfft(numpy.asarray(x, dtype=float), m)
            if cache is not None:
                cache[key] = xf
        c = numpy.floor(numpy.fft.irfft(xf * numpy.conj(numpy.fft.rfft(numpy.asarray(y, dtype=float), m)), m) + 0.5)
        return {L: int(c[L if L >= 0 else m + L]) for L in range(-lim, lim + 1)}
    key = ('python', m)
    if cache is not None and key in cache:
        ar, ai = cache[key]
    else:
        ar, ai = [float(v) for v in x] + [0.0] * (m - len(x)), [0.0] * m
        fft(ar, ai)
        if cache is not None:
            cache[key] = (ar, ai)
    br, bi = [float(v) for v in y] + [0.0] * (m - len(y)), [0.0] * m
    fft(br, bi)
    cr = [ar[i] * br[i] + ai[i] * bi[i] for i in range(m)]
    ci = [ai[i] * br[i] - ar[i] * bi[i] for i in range(m)]
    fft(cr, ci, True)
    return {L: rnd(cr[L if L >= 0 else m + L]) for L in range(-lim, lim + 1)}


def _agreement(frame_bits, n, cues, a, b):
    pres = presence_frames(cues, a, b, n)
    first = max(0, floor((a * cues[0]['start'] + b) / FRAME_MS) - 300)
    last = min(n, floor((a * cues[-1]['end'] + b) / FRAME_MS) + 300)
    if last <= first:
        return 0
    differ = ((_bits(pres) ^ frame_bits) & ((1 << last) - (1 << first))).bit_count()
    return (last - first - differ) / (last - first)


def agreement(frames, cues, a, b):
    """Share of frames, around the cues, where 'on screen' matches 'speech heard'."""
    return _agreement(_bits(frames), len(frames), cues, a, b)


def find_sync(cues, ref, opts=None):
    """Find how the subtitles line up with a reference: speech found in the
    sound, or the cues of a subtitle file already in time. Tries a straight
    shift and each common frame-rate mix-up, then fine-tunes to 10 ms."""
    opts = opts or {}
    frames = ref['frames']
    n_frames = len(frames)
    spoken = spoken_cues(cues)
    if not spoken or n_frames < 50:
        return {'ok': False, 'why': 'There is not enough sound or too few subtitles to compare.'}
    max_shift = opts.get('maxShiftMs') or 600000
    xs, cache = blocks(frames), {}
    ratios = [1.0]
    # drift can only be measured over a long enough stretch: at least a minute
    if opts.get('ratios') is not False and spoken[-1]['end'] - spoken[0]['start'] >= 60000:
        ratios += [fps_ratio(p['from'], p['to']) for p in FPS_PAIRS]
    last_end_ms = 0
    for c in spoken:
        last_end_ms = max(last_end_ms, c['end'])
    results = []
    for r in ratios:
        ks = ceil(last_end_ms * r / (FRAME_MS * BLOCK)) + 1
        xp = blocks(presence_frames(spoken, r, 0, ks * BLOCK))
        max_lag = min(ceil(max_shift / (FRAME_MS * BLOCK)), len(xs) + ks)
        corr = cross_correlate(xs, xp, max_lag, cache)
        best, best_lag = -INF, 0
        for lag in range(-max_lag, max_lag + 1):
            v = corr.get(lag)
            if v is not None and (v > best or (v == best and abs(lag) < abs(best_lag))):
                best, best_lag = v, lag
        second = -INF
        for lag in range(-max_lag, max_lag + 1):
            v = corr.get(lag)
            if v is not None and abs(lag - best_lag) > 20 and v > second:
                second = v
        results.append({'ratio': r, 'lag': best_lag, 'score': best, 'second': second})

    frame_bits = _bits(frames)

    def fine(res):
        # fine-tune at 10 ms around the coarse answer
        r, centre = res['ratio'], res['lag'] * BLOCK
        best_score, best_off = -INF, centre
        pres = presence_frames(spoken, r, 0, ceil(last_end_ms * r / FRAME_MS) + 1)
        pres_bits, n_pres = _bits(pres), len(pres)
        for d in range(-30, 31):
            lag = centre + d
            lo, hi = max(0, -lag), min(n_pres, n_frames - lag)
            score = 0
            if hi > lo:
                shifted = frame_bits >> lag if lag >= 0 else frame_bits << -lag
                score = hi - lo - 2 * ((shifted ^ pres_bits) & ((1 << hi) - (1 << lo))).bit_count()
            if score > best_score or (score == best_score and abs(d) < abs(best_off - centre)):
                best_score, best_off = score, lag
        order = next(i for i, x in enumerate(results) if x is res)
        return {'ratio': r, 'off': best_off, 'fineScore': best_score, 'coarse': res, 'order': order,
                'agree': _agreement(frame_bits, n_frames, spoken, r, best_off * FRAME_MS)}

    # ratio 1 and the three best frame-rate mix-ups
    others = sorted(range(1, len(results)), key=lambda i: (-results[i]['score'], i))[:3]
    plain_fine = fine(results[0])
    cands = [plain_fine] + [fine(results[i]) for i in others]
    top = plain_fine
    for c in cands[1:]:
        if c['agree'] > plain_fine['agree'] + 0.01 and c['agree'] > top['agree']:
            top = c
    # two mix-ups that fit almost equally well (25 to 23.976 and 25 to 24
    # differ by 0.1%): take the one that happens far more often
    for c in cands:
        if c is not top and c['ratio'] != 1 and top['ratio'] != 1 and abs(c['agree'] - top['agree']) < 0.003 and c['order'] < top['order']:
            top = c
    chosen, r = top['coarse'], top['ratio']
    b = top['off'] * FRAME_MS
    agree_after, agree_before = top['agree'], _agreement(frame_bits, n_frames, spoken, 1, 0)
    # a big jump that hardly improves the fit is a coincidence of a few
    # lines, not a sync: a file that already fits is left where it is
    if r == 1 and abs(b) > 5000 and agree_after - agree_before < 0.04:
        b, agree_after = 0, agree_before
    margin = (chosen['score'] - chosen['second']) / chosen['score'] if chosen['score'] > 0 and chosen['second'] != -INF else 0
    confidence = 'high' if margin > 0.12 and agree_after > 0.68 else ('medium' if margin > 0.04 and agree_after > 0.6 else 'low')
    # a handful of lines cannot make a clear match
    if confidence == 'high' and len(spoken) < 8:
        confidence = 'medium'
    if ref.get('weak'):
        confidence = 'low'
    return {'ok': True, 'a': r, 'b': b, 'ratio': r, 'offsetMs': b, 'fps': describe_ratio(r), 'confidence': confidence,
            'margin': rnd(margin * 1000) / 1000, 'agreementBefore': rnd(agree_before * 1000) / 1000,
            'agreementAfter': rnd(agree_after * 1000) / 1000,
            'tried': [{'ratio': x['ratio'], 'offsetMs': x['lag'] * BLOCK * FRAME_MS, 'score': x['score']} for x in results]}


# ------------------------------------------------------------ part-by-part sync

PART_PENALTY, PART_MIN_LINES = 600, 3


def find_sync_parts(cues, ref, opts=None):
    """Subtitles made for a different cut of the film (an extra scene, an
    advert break, a longer opening) are right in some stretches and wrong in
    others. Every line gets its own offset on a 100 ms grid; keeping the
    offset of the line before is free, changing it costs a fixed penalty, and
    lines stay in order. Dynamic programming finds the best whole answer, and
    runs of one offset become the parts."""
    opts = opts or {}
    base = opts.get('base') or find_sync(cues, ref, opts)
    if not base.get('ok'):
        return base
    idx = [i for i, c in enumerate(cues) if is_spoken(c)] or [i for i, c in enumerate(cues) if not c.get('sign')]
    n, frames = len(idx), ref['frames']
    n_frames = len(frames)
    k_blocks, r = floor(n_frames / BLOCK), base['a']
    if n < 2 * PART_MIN_LINES:
        return {'ok': True, 'a': r, 'parts': [{'from': 0, 'to': len(cues) - 1, 'b': base['b']}], 'better': False, 'gain': 0, 'single': base}
    pre = [0] * (k_blocks + 1)
    for k in range(k_blocks):
        pre[k + 1] = pre[k] + sum(frames[k * BLOCK:(k + 1) * BLOCK])
    unit = FRAME_MS * BLOCK
    S = [floor(r * cues[i]['start'] / unit) for i in idx]
    E = [max(S[j] + 1, floor(r * clip_cue(cues[i])['end'] / unit)) for j, i in enumerate(idx)]
    centre = rnd(base['b'] / unit)
    R = min(opts.get('rangeBlocks') or 3000, max(50, ceil(k_blocks / 2)))
    step = 1
    while n * ceil((2 * R + 1) / step) > 6e6:
        step += 1
    KO, lo = floor(2 * R / step) + 1, centre - R

    def score(i, o):
        a, b = S[i] + o, E[i] + o
        aa = 0 if a < 0 else (k_blocks if a > k_blocks else a)
        bb = 0 if b < 0 else (k_blocks if b > k_blocks else b)
        return 2 * (pre[bb] - pre[aa]) - BLOCK * (E[i] - S[i])

    offsets = [lo + q * step for q in range(KO)]
    prev = [score(0, o) for o in offsets]
    back = [None] * n
    for i in range(1, n):
        pmax, parg, best, arg = [0] * KO, [0] * KO, -INF, 0
        for q in range(KO):
            if prev[q] > best:
                best, arg = prev[q], q
            pmax[q], parg[q] = best, arg
        room = S[i] - E[i - 1] + 2
        cur, row = [0] * KO, [0] * KO
        for q in range(KO):
            o2, stay = offsets[q], prev[q]
            lim = min(floor((o2 + room - lo) / step), KO - 1)
            sw = pmax[lim] - PART_PENALTY if lim >= 0 else -INF
            if sw > stay:
                row[q], value = parg[lim], sw
            else:
                row[q], value = q, stay
            cur[q] = value + score(i, o2)
        back[i], prev = row, cur
    end_q = 0
    for q in range(1, KO):
        if prev[q] > prev[end_q]:
            end_q = q
    path = [0] * n
    path[n - 1] = end_q
    for i in range(n - 1, 0, -1):
        path[i - 1] = back[i][path[i]]
    runs = []
    for i in range(n):
        if runs and runs[-1]['q'] == path[i]:
            runs[-1]['to'] = i
        else:
            runs.append({'from': i, 'to': i, 'q': path[i]})
    merged = True
    while merged and len(runs) > 1:
        merged = False
        for k in range(len(runs)):
            if runs[k]['to'] - runs[k]['from'] + 1 >= PART_MIN_LINES:
                continue
            left = runs[k - 1] if k > 0 else None
            right = runs[k + 1] if k + 1 < len(runs) else None

            def sc(rr, k=k):
                return sum(score(x, offsets[rr['q']]) for x in range(runs[k]['from'], runs[k]['to'] + 1))
            into = right if left is None else (left if right is None else (left if sc(left) >= sc(right) else right))
            if into is left:
                left['to'] = runs[k]['to']
            else:
                right['from'] = runs[k]['from']
            runs.pop(k)
            merged = True
            break
        for k in range(1, len(runs)):
            if runs[k]['q'] == runs[k - 1]['q']:
                runs[k - 1]['to'] = runs[k]['to']
                runs.pop(k)
                merged = True
                break

    def tune(run):
        chosen = [clip_cue(cues[idx[x]]) for x in range(run['from'], run['to'] + 1)]
        centre_f, best_sc = offsets[run['q']] * BLOCK, -INF
        best_off = centre_f
        first = floor(r * chosen[0]['start'] / FRAME_MS)
        last = ceil(r * chosen[-1]['end'] / FRAME_MS)
        pres = presence_frames(chosen, r, 0, last + 1)
        for d in range(-15, 16):
            lag, sc_f = centre_f + d, 0
            for y in range(first, len(pres)):
                a2 = y + lag
                if 0 <= a2 < n_frames:
                    sc_f += (1 if frames[a2] else -1) * (1 if pres[y] else -1)
            if sc_f > best_sc or (sc_f == best_sc and abs(d) < abs(best_off - centre_f)):
                best_sc, best_off = sc_f, lag
        return {'from': idx[run['from']], 'to': idx[run['to']], 'b': best_off * FRAME_MS, 'lines': run['to'] - run['from'] + 1}
    parts = [tune(run) for run in runs]
    # lines not matched against speech between two parts go with whichever
    # spoken neighbour is nearer in time
    for k in range(1, len(parts)):
        last, nxt = parts[k - 1]['to'], parts[k]['from']
        cut = last
        for g in range(last + 1, nxt):
            if cues[g]['start'] - cues[last]['end'] <= cues[nxt]['start'] - cues[g]['end']:
                cut = g
        parts[k - 1]['to'], parts[k]['from'] = cut, cut + 1
    parts[0]['from'], parts[-1]['to'] = 0, len(cues) - 1
    sq = floor((centre - lo) / step)
    single = sum(score(i, offsets[sq]) for i in range(n))
    possible = sum(BLOCK * (E[i] - S[i]) for i in range(n))
    split = 0
    for p in parts:
        o = rnd(p['b'] / unit)
        split += sum(score(x, o) for x in range(n) if p['from'] <= idx[x] <= p['to'])
    gain = (split - single) / possible if possible else 0
    return {'ok': True, 'a': r, 'parts': parts, 'gain': rnd(gain * 1000) / 1000, 'better': len(parts) > 1 and gain >= 0.03, 'single': base}


def apply_parts(cues, res):
    """Each line moved by its own part's shift."""
    out = []
    for i, c in enumerate(cues):
        p = next((q for q in res['parts'] if q['from'] <= i <= q['to']), res['parts'][-1])
        o = clone_cue(c)
        o['start'], o['end'] = rnd(res['a'] * c['start'] + p['b']), rnd(res['a'] * c['end'] + p['b'])
        out.append(o)
    return out


def describe_parts(res, cues):
    """One plain sentence per part: which lines, and how late or early they were."""
    out = []
    for p in res['parts']:
        c = cues[p['from']]
        d = (res['a'] * c['start'] + p['b']) - c['start']
        words = 'on time' if abs(d) < 60 else fmt_span(d) + (' late' if d < 0 else ' early')
        out.append({'from': p['from'], 'to': p['to'], 'at': c['start'], 'text': 'Lines ' + str(p['from'] + 1) + ' to ' + str(p['to'] + 1) + ': ' + words})
    return out


def reference_activity(ref_cues, extra_ms=None):
    """A subtitle file already in time, as if it were heard speech."""
    ref_cues = [clip_cue(c) for c in ref_cues]
    end = 0
    for c in ref_cues:
        end = max(end, c['end'])
    nf = ceil((end + (extra_ms or 30000)) / FRAME_MS)
    return {'frames': presence_frames(ref_cues, 1, 0, nf), 'durationMs': nf * FRAME_MS, 'weak': False, 'fromSubtitles': True}


def describe_sync(res, cues):
    """Where each line was late or early, at the start and at the end."""
    if not res or not res.get('ok'):
        return ''
    first, last = cues[0]['start'], cues[-1]['start']
    d_first, d_last = (res['a'] * first + res['b']) - first, (res['a'] * last + res['b']) - last

    def words(d):
        return 'already on time' if abs(d) < 60 else fmt_span(d) + (' late' if d < 0 else ' early')

    if abs(res['a'] - 1) < 1e-9:
        return 'The subtitles were already on cue.' if abs(res['b']) < 60 else 'Every line was ' + words(d_first) + '.'
    return ('The first line was ' + words(d_first) + ' and the last ' + words(d_last) + ': '
            + ('the file was ' + res['fps']['label'] + '.' if res.get('fps') else 'it drifts.'))
