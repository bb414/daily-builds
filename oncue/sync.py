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
from .core import clone_cue, fmt_span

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


def run_filter(x, k):
    """Filter a list of samples in place."""
    x1 = x2 = y1 = y2 = 0
    k0, k1, k2, k3, k4 = k
    for i, x0 in enumerate(x):
        y0 = k0 * x0 + k1 * x1 + k2 * x2 - k3 * y1 - k4 * y2
        x2, x1, y2, y1 = x1, x0, y1, y0
        x[i] = y0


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
    spoken = [c for c in cues if not c.get('sign')]
    if not spoken or n_frames < 50:
        return {'ok': False, 'why': 'There is not enough sound or too few subtitles to compare.'}
    max_shift = opts.get('maxShiftMs') or 600000
    xs, cache = blocks(frames), {}
    ratios = [1.0]
    if opts.get('ratios') is not False:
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
    margin = (chosen['score'] - chosen['second']) / chosen['score'] if chosen['score'] > 0 and chosen['second'] != -INF else 0
    confidence = 'high' if margin > 0.12 and agree_after > 0.68 else ('medium' if margin > 0.04 and agree_after > 0.6 else 'low')
    if ref.get('weak'):
        confidence = 'low'
    return {'ok': True, 'a': r, 'b': b, 'ratio': r, 'offsetMs': b, 'fps': describe_ratio(r), 'confidence': confidence,
            'margin': rnd(margin * 1000) / 1000, 'agreementBefore': rnd(agree_before * 1000) / 1000,
            'agreementAfter': rnd(agree_after * 1000) / 1000,
            'tried': [{'ratio': x['ratio'], 'offsetMs': x['lag'] * BLOCK * FRAME_MS, 'score': x['score']} for x in results]}


def reference_activity(ref_cues, extra_ms=None):
    """A subtitle file already in time, as if it were heard speech."""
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
