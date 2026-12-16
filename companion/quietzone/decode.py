"""Reading a QR code out of a picture: find the three corner squares, work out
the tilt, sample every module, repair the damage and turn the bits back into
text. Works on photos, screenshots and scans.

A picture here is a numpy array of grey bytes, [y][x]. The decisions are the
browser app's own; where floating point sums could tip a close call they are
added up in the same order."""

import math
import re
from dataclasses import dataclass, field
from functools import cache
from itertools import combinations

import numpy as np

from .browser import half_up
from .encode import (ALNUM, GF_EXP, GF_LOG, GF_TIMES, LEVELS, alignment_marks, block_layout, count_bits, data_path,
                     format_places, format_word, gf_mul, grid_from_data, mask_bits, total_codewords)


@dataclass(eq=False)
class Corner:
    x: float
    y: float
    unit: float
    shape: float
    hits: int = 1


@dataclass
class Found:
    """One code that was read. outline is its four corners in pixels; damage
    is the repairs used in each block, out of `repairs`."""
    text: str
    version: int
    level: str
    mask: int
    grid: np.ndarray = field(repr=False)
    seen: np.ndarray = field(repr=False)
    damage: list
    repairs: int
    eci: str | None = None
    series: dict | None = None
    gs1: bool = False
    mirrored: bool = False
    flipped: bool = False
    map: tuple = field(default=(), repr=False)
    outline: list = field(default_factory=list, repr=False)
    grown: list = field(default_factory=list, repr=False)

    @property
    def size(self):
        return self.version * 4 + 17


@dataclass
class Nearly:
    """A code that was seen but could not be read."""
    timing: float
    version: int
    corners: list
    mid: tuple = ()


@dataclass
class Reading:
    codes: list
    nearly: list


# ---- pictures ----

def grey_from_rgba(data):
    """Greys from an [y][x][4] array, with see-through parts on white paper."""
    r, g, b = (data[..., k].astype(np.uint16) for k in range(3))
    grey = (r * 77 + g * 151 + b * 28) >> 8
    alpha = data[..., 3].astype(np.uint32)
    if alpha.min(initial=255) == 255:
        return grey.astype(np.uint8)
    return ((grey * alpha + 255 * (255 - alpha)) // 255).astype(np.uint8)


def shrink(img, scale):
    """Shrinks by averaging, so fine modules blur rather than alias."""
    total = img
    area = 1
    for axis, length in enumerate(img.shape):
        small = max(1, half_up(length * scale))
        step = length / small
        edges = np.arange(small + 1) * step
        start = np.floor(edges[:-1]).astype(np.intp)
        stop = np.maximum(start + 1, np.minimum(length, np.floor(edges[1:]).astype(np.intp)))
        kept = total[:stop[-1]] if axis == 0 else total[:, :stop[-1]]
        total = np.add.reduceat(kept, start, axis=axis, dtype=np.uint32)
        wide = (stop - start).astype(np.uint32)
        area = area * (wide[:, None] if axis == 0 else wide[None, :])
    return (total // area).astype(np.uint8)


def enlarge(img, k):
    """Grows with smooth in-between values, which helps very small codes."""
    h, w = img.shape
    x = (np.arange(half_up(w * k)) + 0.5) / k - 0.5
    y = (np.arange(half_up(h * k)) + 0.5) / k - 0.5
    return sample_grey(img, x[None, :], y[:, None]).astype(np.uint8)


def sample_grey(img, x, y):
    h, w = img.shape
    x = np.fmin(np.fmax(x, 0), w - 1)
    y = np.fmin(np.fmax(y, 0), h - 1)
    x0 = x.astype(np.intp)
    y0 = y.astype(np.intp)
    x1 = np.minimum(x0 + 1, w - 1)
    top = y0 * w
    low = np.minimum(y0 + 1, h - 1) * w
    fx = x - x0
    fy = y - y0
    px = img.ravel()
    a = px[top + x0] * (1 - fx) + px[top + x1] * fx
    b = px[low + x0] * (1 - fx) + px[low + x1] * fx
    return a * (1 - fy) + b * fy


def _in_order(values):
    """Adds up along the first axis strictly in order, as a plain loop would."""
    return np.cumsum(values, axis=0)[-1]


# ---- dark or light: two ways of deciding. 1 means dark ----

def local_threshold(img, window, bias):
    """Each pixel against the average of its neighbourhood: copes with shadows."""
    h, w = img.shape
    r = max(2, window >> 1)
    down = np.zeros((h + 1, w), np.uint32)
    np.cumsum(img, axis=0, out=down[1:], dtype=np.uint32)
    y0, y1 = np.maximum(0, np.arange(h) - r), np.minimum(h, np.arange(h) + r + 1)
    x0, x1 = np.maximum(0, np.arange(w) - r), np.minimum(w, np.arange(w) + r + 1)
    out = np.empty((h, w), np.uint8)
    along = np.zeros((128, w + 1), np.uint32)
    for top in range(0, h, 128):
        rows = slice(top, min(h, top + 128))
        part = along[:rows.stop - top]
        # Sums may run past 32 bits, but their differences come out right.
        np.cumsum(down[y1[rows]] - down[y0[rows]], axis=1, out=part[:, 1:], dtype=np.uint32)
        near = part[:, x1] - part[:, x0]
        area = ((y1 - y0)[rows, None] * (x1 - x0)).astype(np.uint32)
        out[rows] = img[rows] * area < near * bias
    return out


def global_threshold(img):
    """One level for the whole picture, at the best gap in its histogram."""
    hist = np.bincount(img.ravel(), minlength=256).tolist()
    total = img.size
    whole = sum(i * n for i, n in enumerate(hist))
    below = sum_below = 0
    best, level = -1, 128
    for i, n in enumerate(hist):
        below += n
        if not below or below == total:
            continue
        sum_below += i * n
        gap = sum_below / below - (whole - sum_below) / (total - below)
        spread = below * (total - below) * gap * gap
        if spread > best:
            best, level = spread, i
    return (img <= level).astype(np.uint8)


def _thresholds(img):
    """The three ways a picture is looked at, best for most photos first."""
    span = max(img.shape)
    yield local_threshold(img, max(16, span >> 4), 0.93)
    yield global_threshold(img)
    yield local_threshold(img, max(16, span >> 6), 0.97)


# ---- corner squares: dark 1, light 1, dark 3, light 1, dark 1 ----

def _ratio_ok(c, loose):
    """For five numbers, or for five arrays of them."""
    total = c[0] + c[1] + c[2] + c[3] + c[4]
    m = total / 7
    t = m * loose
    return ((total >= 7) & (c[0] > 0) & (c[1] > 0) & (c[2] > 0) & (c[3] > 0) & (c[4] > 0) &
            (abs(c[0] - m) < t) & (abs(c[1] - m) < t) & (abs(c[2] - 3 * m) < 3 * t) & (abs(c[3] - m) < t) & (abs(c[4] - m) < t))


class _Dark:
    """A thresholded picture, with its bytes to hand for walking along."""

    def __init__(self, px):
        self.px = px
        self.h, self.w = px.shape
        self.raw = px.tobytes()

    def cross_runs(self, cx, cy, dx, dy, limit):
        """The five runs through a point along one direction, how far the
        middle of the centre run is from the point, and the total length."""
        here = cy * self.w + cx
        if not (0 <= cx < self.w and 0 <= cy < self.h) or not self.raw[here]:
            return None
        jump = dy * self.w + dx
        back = min(cx if dx else self.h, cy if dy else self.w) + 1
        ahead = min(self.w - 1 - cx if dx else self.h, self.h - 1 - cy if dy else self.w)
        longest = 3 * limit + 2
        stop = here - min(back, longest) * jump
        a = _three_runs(self.raw[here:stop if stop >= 0 else None:-jump], limit)
        if not a:
            return None
        b = _three_runs(self.raw[here + jump:here + jump * (min(ahead, longest) + 1):jump], limit)
        if not b:
            return None
        c = a[2], a[1], a[0] + b[0], b[1], b[2]
        return c, c[2] / 2 - a[0] + 0.5, sum(c)


def _three_runs(line, limit):
    end = len(line)
    a = line.find(0)
    a = end if a < 0 else a
    b = line.find(1, a)
    b = end if b < 0 else b
    c = line.find(0, b)
    c = end if c < 0 else c
    if a > limit or not 0 < b - a <= limit or not 0 < c - b <= limit:
        return None
    return a, b - a, c - b


def _find_corners(dark):
    """Every spot where a row crosses the five runs of a corner square, gathered
    into corners. Most spots are noise, so the rows are scanned all at once and
    only the promising ones are followed up, in reading order."""
    step = 2 if dark.h > 900 else 1
    rows = np.zeros(((dark.h + step - 1) // step, dark.w + 2), np.uint8)
    rows[:, 1:-1] = dark.px[::step]
    turns = np.flatnonzero(rows[:, 1:] != rows[:, :-1])
    start, end = turns[::2], turns[1::2]
    line = start // (dark.w + 1)
    runs = (end[:-2] - start[:-2], start[1:-1] - end[:-2], end[1:-1] - start[1:-1], start[2:] - end[1:-1], end[2:] - start[2:])
    hit = np.flatnonzero((line[2:] == line[:-2]) & _ratio_ok(runs, 0.62))
    runs = [r[hit] for r in runs]
    ys = line[2:][hit] * step
    totals = sum(runs)
    xs = np.floor(end[2:][hit] % (dark.w + 1) - runs[4] - runs[3] - runs[2] / 2).astype(np.intp)
    found = []
    done = 0

    def count_hits(upto):
        # Spots that fall on a corner already known only add to its tally.
        if found and upto > done:
            x, y, total = xs[done:upto, None], ys[done:upto, None], totals[done:upto, None]
            fx, fy, unit = np.array([(f.x, f.y, f.unit) for f in found]).T
            near = (abs(fx - x) <= unit) & (abs(fy - y) <= unit) & (abs(unit - total / 7) < unit * 0.6)
            first = near.argmax(axis=1)[near.any(axis=1)]
            for f, n in zip(found, np.bincount(first, minlength=len(found)).tolist()):
                f.hits += n

    for at, (x, y, total) in enumerate(zip(xs.tolist(), ys.tolist(), totals.tolist())):
        down = dark.cross_runs(x, y, 0, 1, total)
        if not down or not _ratio_ok(down[0], 0.7) or not total / 2.2 <= down[2] <= total * 2.2:
            continue
        if any(abs(f.x - x) <= f.unit and abs(f.y - y) <= f.unit and abs(f.unit - total / 7) < f.unit * 0.6 for f in found):
            continue
        new = _look_closer(dark, x, y, total, down)
        if not new:
            continue
        count_hits(at)
        done = at + 1
        for f in found:
            if abs(f.x - new.x) <= f.unit * 1.5 and abs(f.y - new.y) <= f.unit * 1.5:
                f.x = (f.x * f.hits + new.x) / (f.hits + 1)
                f.y = (f.y * f.hits + new.y) / (f.hits + 1)
                f.unit = (f.unit * f.hits + new.unit) / (f.hits + 1)
                f.hits += 1
                break
        else:
            found.append(new)
    count_hits(len(xs))
    good = [f for f in found if f.hits >= 2 or f.unit < 2.2]
    return sorted(good, key=lambda f: -(f.shape + min(1, f.hits * step / f.unit / 3)))


def _look_closer(dark, x, y, total, v):
    """Checks a spot that passed up and down, v, along and slantwise as well.
    None if it is no corner."""
    cy = half_up(y + v[1] - 0.5)
    h = dark.cross_runs(x, cy, 1, 0, total)
    if not h or not _ratio_ok(h[0], 0.7):
        return None
    cx = x + h[1] - 0.5
    d = dark.cross_runs(half_up(cx), cy, 1, 1, total * 2)
    if not d or not _ratio_ok(d[0], 0.85):
        return None
    # A square turned by 45 degrees is 1.4 times as wide along the rows, so the
    # shorter of the straight and slanted measurements is the true one.
    turn = min(1, d[2] * math.sqrt(2) / ((h[2] + v[2]) / 2))
    unit = (h[2] + v[2]) / 14 * turn
    fy = y + v[1] - 0.5
    shape = _corner_shape(dark, cx, fy, h[2] / 7 * turn, v[2] / 7 * turn)
    return Corner(cx, fy, unit, shape) if shape >= (0.66 if unit < 2 else 0.78) else None


_ROUND = [(math.cos(k * math.pi / 8), math.sin(k * math.pi / 8)) for k in range(16)]


def _corner_shape(dark, cx, cy, ux, uy):
    """A real corner square has an unbroken light ring round a solid dark
    middle, whichever way it is turned. Patches of data do not."""
    ok = 0
    for r, want in ((1, 1), (2.3, 0)):
        for cos, sin in _ROUND:
            x, y = half_up(cx + cos * r * ux), half_up(cy + sin * r * uy)
            ok += 0 <= x < dark.w and 0 <= y < dark.h and dark.raw[y * dark.w + x] == want
    return ok / 32


# ---- which three corners belong together ----

@cache
def _threes(n):
    return np.array(list(combinations(range(n), 3)), np.intp).reshape(-1, 3).T


def _length(dx, dy):
    """The long side of a right-angled triangle, rounded as a browser does it."""
    most = np.maximum(abs(dx), abs(dy))
    return np.sqrt((dx / most) * (dx / most) + (dy / most) * (dy / most)) * most


def _pick_triples(corners):
    """The likeliest sets of top left, top right and bottom left, best first."""
    return _square_ones(corners[:36], _threes(min(len(corners), 36)), 2.1, 0.5, 0.62, 60)


def _pick_neighbours(corners):
    """For a crowded sheet of labels, where the best 36 corners may not hold one
    whole code: each corner with pairs of its near neighbours, judged strictly."""
    some = corners[:600]
    x, y = np.array([(c.x, c.y) for c in some]).T
    near = np.argsort(_length(x[:, None] - x + 1e-9, y[:, None] - y), axis=1, kind="stable")[:, 1:13]
    pairs = _threes(13)[1:, :66] - 1
    trio = np.stack([np.repeat(np.arange(len(some)), 66), near[:, pairs[0]].ravel(), near[:, pairs[1]].ravel()])
    trio = np.unique(np.sort(trio, axis=0), axis=1)
    return _square_ones(some, trio, 1.25, 0.2, 0.25, len(some) * 8)


def _square_ones(corners, trio, most_big, most_skew, most_lean, most):
    """Keeps the sets of three that could be the corners of one square, at most
    so uneven in size, in the two sides and in the angle between them."""
    if not trio.size:
        return []
    x, y, unit, shape = np.array([(c.x, c.y, c.unit, c.shape) for c in corners]).T
    units = unit[trio]
    big, small = units.max(axis=0), units.min(axis=0)
    trio, units, big, small = (a[..., big <= small * most_big] for a in (trio, units, big, small))
    opposite = np.stack([_length(x[trio[a]] - x[trio[b]], y[trio[a]] - y[trio[b]]) for a, b in ((1, 2), (0, 2), (0, 1))])
    order = np.argsort(-opposite, axis=0, kind="stable")
    longest, leg_b, leg_a = np.take_along_axis(opposite, order, axis=0)
    tl, tr, bl = np.take_along_axis(trio, order, axis=0)
    mean = (units[0] + units[1] + units[2]) / 3
    skew = abs(leg_a - leg_b) / np.maximum(leg_a, leg_b)
    lean = abs(longest * longest - leg_a * leg_a - leg_b * leg_b) / (2 * leg_a * leg_b)
    ok = (np.minimum(leg_a, leg_b) >= mean * 9) & (skew <= most_skew) & (lean <= most_lean)
    back = (x[tr] - x[tl]) * (y[bl] - y[tl]) - (y[tr] - y[tl]) * (x[bl] - x[tl]) < 0
    tr, bl = np.where(back, bl, tr), np.where(back, tr, bl)
    score = skew + lean + (big / small - 1) * 0.6 - (shape[trio[0]] + shape[trio[1]] + shape[trio[2]]) * 0.4
    kept = np.flatnonzero(ok)
    kept = kept[np.argsort(score[kept], kind="stable")][:most]
    return [(corners[a], corners[b], corners[c]) for a, b, c in zip(tl[kept], tr[kept], bl[kept])]


# ---- tilt: a perspective map from module positions to pixels ----

def _solve(m, v):
    """Straight elimination for a stack of 8 by 8 systems. Returns the answers
    and which of them could be found."""
    a = np.concatenate([m, v[..., None]], axis=2)
    each = np.arange(len(a))
    ok = np.ones(len(a), bool)
    for c in range(8):
        pivot = c + np.abs(a[:, c:, c]).argmax(axis=1)
        row = a[each, pivot]
        a[each, pivot] = a[:, c]
        a[:, c] = row
        ok &= np.abs(row[:, c]) >= 1e-12
        share = a[:, :, c] / row[:, c, None]
        share[:, c] = 0
        a[:, :, c:] -= share[:, :, None] * row[:, None, c:]
    k = np.arange(8)
    return a[:, k, 8] / a[:, k, k], ok


def _equations(pairs):
    """Two rows for every pair (x, y, to x, to y), along the last two axes."""
    x, y, to_x, to_y = np.moveaxis(pairs, -1, 0)
    one, nil = np.ones_like(x), np.zeros_like(x)
    rows = np.stack([np.stack([x, y, one, nil, nil, nil, -to_x * x, -to_x * y], -1),
                     np.stack([nil, nil, nil, x, y, one, -to_y * x, -to_y * y], -1)], -2)
    return rows.reshape(*pairs.shape[:-2], -1, 8), np.stack([to_x, to_y], -1).reshape(*pairs.shape[:-2], -1)


def _fit_perspective(pairs):
    """Best perspective map through four or more pairs, or None."""
    rows, values = _equations(np.array(pairs, float))
    if len(pairs) > 4:
        rows, values = _in_order(rows[:, :, None] * rows[:, None, :]), _in_order(rows * values[:, None])
    h, ok = _solve(rows[None], values[None])
    return h[0] if ok[0] else None


def project(h, x, y):
    w = h[6] * x + h[7] * y + 1
    return (h[0] * x + h[1] * y + h[2]) / w, (h[3] * x + h[4] * y + h[5]) / w


def _invert(m):
    a, b, c, d, e, f, g, i = m
    last = a * e - b * d
    if abs(last) < 1e-12:
        return None
    return tuple(v / last for v in (e - f * i, c * i - b, b * f - c * e, f * g - d, a - c * g, c * d - a * f, d * i - e * g, b * g - a * i))


def _unit_along(dark, a, b):
    """Module size along the line from one corner to another: the dark, light,
    dark run out of the centre is three and a half modules each way."""
    length = float(_length(b.x - a.x, b.y - a.y))
    ux, uy = (b.x - a.x) / length, (b.y - a.y) / length
    reach = []
    for way in (1, -1):
        state, t, got = 0, 0.0, 0
        while t < length:
            x, y = half_up(a.x + way * ux * t), half_up(a.y + way * uy * t)
            if not (0 <= x < dark.w and 0 <= y < dark.h):
                got = t if state == 2 else 0
                break
            if dark.raw[y * dark.w + x] == state % 2:
                state += 1
                if state == 3:
                    got = t
                    break
            t += 0.25
        reach.append(got)
    one, two = reach
    if one and two and abs(one - two) < (one + two) * 0.3:
        return (one + two) / 7
    return max(one, two) / 3.5


_RING = np.array([(dx, dy, 1 / 8 if max(abs(dx), abs(dy)) == 1 else -1 / 17) for dy in range(-2, 3) for dx in range(-2, 3)]).T[..., None]


def _find_alignment(img, h, mx, my, reach):
    """Looks for a small alignment square near where it should be: dark dot,
    light ring, dark ring, matched against the greys. Returns x, y, strength."""
    dx, dy, weight = _RING

    def score(ox, oy):
        return _in_order(weight * sample_grey(img, *project(h, mx + ox + dx, my + oy + dy)))

    steps = np.arange(-reach, reach + 0.5, 0.5)
    ox, oy = np.tile(steps, len(steps)), np.repeat(steps, len(steps))
    s = score(ox, oy) - (abs(ox) + abs(oy)) * 0.8
    at = s.argmax()
    best = s[at], ox[at], oy[at]
    for step in (0.25, 0.12):
        ox, oy = best[1] + np.tile([-1, 0, 1], 3) * step, best[2] + np.repeat([-1, 0, 1], 3) * step
        s = score(ox, oy)
        at = s.argmax()
        if s[at] > best[0]:
            best = s[at], ox[at], oy[at]
    return (*project(h, mx + best[1], my + best[2]), best[0])


# ---- sampling ----

_TAPS = np.array([(0, 0, 0.4), (-0.22, 0, 0.15), (0.22, 0, 0.15), (0, -0.22, 0.15), (0, 0.22, 0.15)]).T[..., None, None]


def sample_grid(img, h, n, warp=None):
    """A grey for every module, or None if the grid runs off the picture."""
    mx, my = np.meshgrid(np.arange(n) + 0.5, np.arange(n) + 0.5)
    if warp:
        sx, sy = warp(mx, my)
        mx, my = mx + sx, my + sy
    dx, dy, weight = _TAPS
    x, y = project(h, mx + dx, my + dy)
    if ((x < -2) | (y < -2) | (x > img.shape[1] + 1) | (y > img.shape[0] + 1)).any():
        return None
    return _in_order(weight * sample_grey(img, x, y))


def decide_grid(g, r):
    """Decides each module against the greys around it, so shadows and low
    contrast do not tip the balance."""
    n = len(g)
    lo, hi = g, g
    for axis in (0, 1):
        edge = [(r, r) if a == axis else (0, 0) for a in (0, 1)]
        view = np.lib.stride_tricks.sliding_window_view
        lo = view(np.pad(lo, edge, constant_values=255), 2 * r + 1, axis=axis).min(axis=-1)
        hi = view(np.pad(hi, edge, constant_values=0), 2 * r + 1, axis=axis).max(axis=-1)
    start, stop = np.maximum(0, np.arange(n) - r), np.minimum(n, np.arange(n) + r + 1)
    table = np.pad(g, ((1, 0), (1, 0))).cumsum(axis=0).cumsum(axis=1)
    total = table[stop][:, stop] - table[start][:, stop] - table[stop][:, start] + table[start][:, start]
    count = (stop - start)[:, None] * (stop - start)
    edge = (lo + hi) / 4
    level = edge + total / count / 2
    # Where everything nearby is one flat grey, the answer hangs on the last
    # digit, so add those up the long way.
    for y, x in np.argwhere(abs(g - level) < 1e-6):
        near = g[start[y]:stop[y], start[x]:stop[x]].ravel()
        level[y, x] = edge[y, x] + _in_order(near) / len(near) / 2
    return (g < level).astype(np.uint8)


# ---- repair ----

@cache
def _powers(n, ecc):
    return np.array(GF_EXP, np.uint8)[np.arange(ecc)[:, None] * np.arange(n - 1, -1, -1) % 255]


def _syndromes(block, ecc):
    return np.bitwise_xor.reduce(GF_TIMES[block, _powers(len(block), ecc)], axis=1)


def _repair(block, ecc):
    """Reed-Solomon: the corrected block and how many bytes were wrong, or None."""
    syn = _syndromes(block, ecc).tolist()
    if not any(syn):
        return block, 0
    # Berlekamp-Massey.
    c, b, size, gap, last = [1], [1], 0, 1, 1
    for i in range(ecc):
        d = syn[i]
        for j in range(1, min(size, len(c) - 1) + 1):
            d ^= gf_mul(c[j], syn[i - j])
        if not d:
            gap += 1
            continue
        before = c
        f = gf_mul(d, GF_EXP[255 - GF_LOG[last]])
        c = c + [0] * (len(b) + gap - len(c))
        for j, value in enumerate(b):
            c[j + gap] ^= gf_mul(f, value)
        if 2 * size <= i:
            size, b, last, gap = i + 1 - size, before, d, 1
        else:
            gap += 1
    if size > ecc / 2:
        return None
    n = len(block)
    inverse = np.array([GF_EXP[(255 - i) % 255] for i in range(n)])
    value = np.zeros(n, np.uint8)
    for factor in reversed(c):
        value = GF_TIMES[value, inverse] ^ np.uint8(factor)
    where = np.flatnonzero(value == 0).tolist()
    if len(where) != size:
        return None
    # Solve for the size of each error from the first few syndromes.
    sizes = _gf_solve([[GF_EXP[p * i % 255] for p in where] + [syn[i]] for i in range(size)])
    if not sizes:
        return None
    out = block.copy()
    for p, value in zip(where, sizes):
        out[n - 1 - p] ^= value
    return None if _syndromes(out, ecc).any() else (out, size)


def _gf_solve(a):
    n = len(a)
    for c in range(n):
        p = next((r for r in range(c, n) if a[r][c]), None)
        if p is None:
            return None
        a[c], a[p] = a[p], a[c]
        inverse = GF_EXP[255 - GF_LOG[a[c][c]]]
        a[c] = [gf_mul(v, inverse) for v in a[c]]
        for r in range(n):
            f = a[r][c]
            if r != c and f:
                a[r] = [v ^ gf_mul(f, w) for v, w in zip(a[r], a[c])]
    return [row[n] for row in a]


def _read_format(g):
    best = 99, "", 0
    for places in format_places(len(g)):
        word = sum(int(g[y, x]) << i for i, (x, y) in enumerate(places))
        for level in LEVELS:
            for mask in range(8):
                wrong = (format_word(level, mask) ^ word).bit_count()
                if wrong < best[0]:
                    best = wrong, level, mask
    return best[1:] if best[0] <= 3 else None


def _timing_agrees(g):
    """The timing lines alternate in a real code; noise rarely does."""
    i = np.arange(8, len(g) - 8)
    want = (i + 1) % 2
    return int((g[6, i] == want).sum() + (g[i, 6] == want).sum()) / (2 * len(i))


# ---- bits back into text ----

# The character sets a code can name, as browsers understand those names.
_CHARSETS = {3: "cp1252", 4: "iso8859-2", 5: "iso8859-3", 6: "iso8859-4", 7: "iso8859-5", 8: "iso8859-6", 9: "iso8859-7",
             10: "iso8859-8", 11: "cp1254", 13: "cp874", 15: "iso8859-13", 16: "iso8859-14", 17: "iso8859-15", 20: "cp932",
             21: "cp1250", 22: "cp1251", 23: "cp1252", 24: "cp1256", 26: "utf-8-sig", 28: "big5hkscs", 29: "gb18030", 30: "cp949"}


def _single_byte(raw, charset):
    """One byte, one character; bytes the set leaves out stay as controls."""
    return "".join(bytes([b]).decode(charset, "ignore") or chr(b) for b in raw)


def decode_bytes(raw, charset=None):
    if charset:
        if charset.startswith("cp125"):
            return _single_byte(raw, charset)
        return raw.decode(charset, "replace")
    tries = ["utf-8-sig"]
    if any((0x81 <= b <= 0x9F or 0xE0 <= b <= 0xEF) and after >= 0x40 for b, after in zip(raw, raw[1:])):
        tries.append("cp932")
    for name in tries:
        try:
            return raw.decode(name)
        except UnicodeDecodeError:
            continue
    return _single_byte(raw, "cp1252")


class Unreadable(ValueError):
    """The bits do not make a message."""


class _Bits:
    def __init__(self, data):
        self.whole = int.from_bytes(data, "big")
        self.left = len(data) * 8

    def take(self, n):
        if n > self.left:
            raise Unreadable("The code ends before its message does.")
        self.left -= n
        return self.whole >> self.left & (1 << n) - 1

    def capitals(self, value, n):
        if value >= 45 ** n:
            raise Unreadable("Bad letter.")
        return ALNUM[value // 45] + ALNUM[value % 45] if n == 2 else ALNUM[value]


def read_message(data, v):
    """The text in the corrected bytes, and what was said about it on the way."""
    bits = _Bits(data)
    out, pending = [], bytearray()
    said = {"eci": None, "series": None, "gs1": False}

    def flush():
        if pending:
            out.append(decode_bytes(bytes(pending), said["eci"]))
            pending.clear()

    while bits.left >= 4:
        mode = bits.take(4)
        if mode == 0:
            break
        if mode == 7:
            flush()
            number = bits.take(8)
            if number & 0xC0 == 0x80:
                number = (number & 0x3F) << 8 | bits.take(8)
            elif number & 0x80:
                number = (number & 0x1F) << 16 | bits.take(16)
            said["eci"] = _CHARSETS.get(number)
            continue
        if mode == 3:
            said["series"] = {"part": bits.take(4) + 1, "of": bits.take(4) + 1, "check": bits.take(8)}
            continue
        if mode in (5, 9):
            if mode == 9:
                bits.take(8)
            said["gs1"] = True
            continue
        kind = {1: "N", 2: "A", 4: "B", 8: "K"}.get(mode)
        if not kind:
            raise Unreadable("The code uses a kind of data this reader does not know.")
        n = bits.take(count_bits(kind, v))
        if kind == "B":
            pending.extend(bits.take(8) for _ in range(n))
            continue
        flush()
        if kind == "N":
            for _ in range(n // 3):
                digits = bits.take(10)
                if digits > 999:
                    raise Unreadable("Bad number.")
                out.append(f"{digits:03d}")
            if n % 3:
                out.append(f"{bits.take((0, 4, 7)[n % 3]):0{n % 3}d}")
        elif kind == "A":
            s = "".join(bits.capitals(bits.take(11), 2) for _ in range(n // 2))
            if n % 2:
                s += bits.capitals(bits.take(6), 1)
            out.append(re.sub("%%|%", lambda m: "%" if m[0] == "%%" else "\x1d", s) if said["gs1"] else s)
        else:
            raw = bytearray()
            for _ in range(n):
                c = bits.take(13)
                c = (c // 0xC0 << 8) + c % 0xC0
                raw += (c + (0x8140 if c < 0x1F00 else 0xC140) & 0xFFFF).to_bytes(2, "big")
            out.append(decode_bytes(bytes(raw), "cp932"))
    flush()
    return "".join(out), said


def decode_grid(g):
    """Takes a sampled grid and returns what it says, or None."""
    v, odd = divmod(len(g) - 17, 4)
    if odd or not 1 <= v <= 40:
        return None
    form = _read_format(g)
    if not form:
        return None
    level, mask = form
    total = total_codewords(v)
    words = np.packbits(g.ravel()[data_path(v)[:total * 8]] ^ mask_bits(mask, v)[:total * 8])
    lay = block_layout(v, level)
    blocks = np.zeros((lay.blocks, max(lay.sizes) + lay.ecc), np.uint8)
    blocks[lay.block, lay.place] = words
    data, damage = [], []
    for block, size in zip(blocks, lay.sizes):
        fixed = _repair(block[:size + lay.ecc], lay.ecc)
        if not fixed:
            return None
        data.append(fixed[0][:size])
        damage.append(fixed[1])
    data = np.concatenate(data)
    try:
        text, said = read_message(data.tobytes(), v)
    except Unreadable:
        return None
    perfect, _ = grid_from_data(data, v, level, mask)
    return Found(text, v, level, mask, perfect, g, damage, lay.repairs, **said)


# ---- putting it together ----

def _timing_scores(img, maps, sizes):
    """How well the dotted timing lines alternate under each map: a quick test
    of both the tilt and the size before doing any slower work."""
    along = np.arange(7, sizes.max() - 7)
    h = maps.T[..., None, None]
    flat = np.stack([along + 0.5, np.full(len(along), 6.5)])
    grey = sample_grey(img, *project(h, flat, flat[::-1]))
    # A middle module should be darker than its neighbours when even.
    good = ((along[1:-1] % 2) == 0) == (grey[..., 1:-1] < (grey[..., :-2] + grey[..., 2:]) / 2)
    inside_code = along[2:] <= sizes[:, None] - 8
    return (good & inside_code[:, None]).sum(axis=(1, 2)) / (2 * (sizes - 16))


def _try_triple(img, dark, triple):
    """Returns a Found, or (timing, version) of the nearest miss, or None."""
    tl, tr, bl = triple
    fall = (tl.unit + tr.unit + bl.unit) / 3
    ua, ub, uc, ud = (_unit_along(dark, a, b) or fall for a, b in ((tl, tr), (tl, bl), (tr, tl), (bl, tl)))
    across = float(_length(tr.x - tl.x, tr.y - tl.y)) / ((ua + uc) / 2)
    down = float(_length(bl.x - tl.x, bl.y - tl.y)) / ((ub + ud) / 2)
    near = half_up(((across + down) / 2 - 10) / 4)
    spread = 2 + -(-max(near, 1) // 7)
    # The far corner, first as if square on, then from how much the corner
    # squares shrink with distance.
    fourth = [(tr.x + bl.x - tl.x, tr.y + bl.y - tl.y)]
    wr, wb = math.sqrt(ua / uc), math.sqrt(ub / ud)
    wf = wr + wb - 1
    if wf > 0.3:
        fourth.append(((wr * tr.x + wb * bl.x - tl.x) / wf, (wr * tr.y + wb * bl.y - tl.y) / wf))
    options = [(v, [(3.5, 3.5, tl.x, tl.y), (v * 4 + 13.5, 3.5, tr.x, tr.y), (3.5, v * 4 + 13.5, bl.x, bl.y),
                    (v * 4 + 13.5, v * 4 + 13.5, *far)])
               for v in range(max(1, near - spread), min(40, near + spread) + 1) for far in fourth]
    if not options:
        return None
    maps, ok = _solve(*_equations(np.array([pairs for _, pairs in options])))
    versions = np.array([v for v, _ in options])
    timing = _timing_scores(img, maps, versions * 4 + 17) - abs(versions - near) * 0.01
    best = None
    for i in [i for i in np.argsort(-timing, kind="stable") if ok[i]][:4]:
        if not timing[i] >= 0.64:
            break
        r = _try_version(img, int(versions[i]), maps[i], options[i][1][:3])
        if isinstance(r, Found):
            return r
        if best is None or r[0] > best[0]:
            best = r
    return best


def _try_version(img, v, flat, base):
    n = v * 4 + 17
    maps = []
    if v >= 2:
        a = n - 6.5
        for reach in (3, 7) if v > 8 else (3.5, 8):
            x, y, strength = _find_alignment(img, flat, a, a, reach)
            h = _fit_perspective([*base, (a, a, x, y)])
            if h is not None:
                maps.append(h)
            if strength > 60:
                break
    timing = 0
    for h in [*maps, flat]:
        warp = None
        if v >= 7:
            h, warp = _refine(img, h, v, base)
        grey = sample_grid(img, h, n, warp)
        if grey is None:
            continue
        for r in (3, max(5, n >> 2)):
            g = decide_grid(grey, r)
            agree = _timing_agrees(g)
            timing = max(timing, agree)
            if agree < 0.62:
                continue
            out = decode_grid(g)
            if not out:
                out = decode_grid(g.T)
                if out:
                    out.mirrored = True
            if out:
                out.map = h
                return out
    return timing, v


def _refine(img, h, v, base):
    """Bigger codes carry many alignment squares. Find them all, refit, then
    bend the grid to the leftovers, which straightens creased or curved paper."""
    pairs = list(base)
    for cx, cy in alignment_marks(v):
        x, y, strength = _find_alignment(img, h, cx + 0.5, cy + 0.5, 2)
        if strength > 12:
            pairs.append((cx + 0.5, cy + 0.5, x, y))
    if len(pairs) < 5:
        return h, None
    fit = _fit_perspective(pairs)
    if fit is None:
        fit = h
    back = _invert(fit)
    if not back:
        return fit, None
    mx, my, x, y = np.array(pairs).T
    x, y = project(back, x, y)
    pull = list(zip(mx, my, x - mx, y - my))
    if max(math.hypot(dx, dy) for _, _, dx, dy in pull) < 0.12:
        return fit, None

    def warp(x, y):
        sx = sy = sw = 0
        for mx, my, dx, dy in pull:
            w = 1 / (((x - mx) ** 2 + (y - my) ** 2) ** 1.5 + 4)
            sx, sy, sw = sx + dx * w, sy + dy * w, sw + w
        return sx / sw, sy / sw

    return fit, warp


def _settle(img, h, grid):
    """Squares the map up with the code once its modules are known. The search
    for the small squares is content anywhere within half a module, which is
    plenty for reading but would put the edges, and so the margin, out of place.
    Each corner is nudged until the sides of the modules near it line up."""
    n = len(grid)
    spots = np.array([(x, y) for x in (3.5, n - 3.5) for y in (3.5, n - 3.5)])
    to = np.stack(project(h, *spots.T), -1)
    nudges = np.array([(x, y) for y in (-1, 0, 1) for x in (-1, 0, 1)])
    for step in (0.5, 0.5, 0.25, 0.12, 0.06):
        for i, (sx, sy) in enumerate(spots):
            left, top = (0 if at < 4 else n - 9 for at in (sx, sy))
            near = grid[top:top + 9, left:left + 9]
            weight = np.where(near, -1 / near.sum(), 1 / (81 - near.sum()))
            y, x = np.mgrid[top:top + 9, left:left + 9] + 0.5
            x, y = np.stack([x - 0.4, x + 0.4, x, x]), np.stack([y, y, y - 0.4, y + 0.4])
            tries = np.repeat(to[None], 9, axis=0)
            tries[:, i] = np.stack(project(h, *(spots[i] + nudges * step).T), -1)
            maps, ok = _solve(*_equations(np.concatenate([np.repeat(spots[None], 9, axis=0), tries], axis=2)))
            score = (sample_grey(img, *project(maps.T[..., None, None, None], x, y)) * weight).sum(axis=(1, 2, 3))
            best = np.where(ok, score, -np.inf).argmax()
            if score[best] > score[4]:
                h, to = maps[best], tries[best]
    return h


def inside(poly, x, y):
    hit = False
    for (xi, yi), (xj, yj) in zip(poly, [poly[-1], *poly[:-1]]):
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            hit = not hit
    return hit


def _scan_once(img, px, known, spare, quick):
    """One look at one thresholded picture. `known` are the outlines of codes
    already read, whose corners are left alone."""
    dark = _Dark(px)
    corners = [c for c in _find_corners(dark) if not any(inside(poly, c.x, c.y) for poly in known)]
    used = set()
    found = []
    likely = _pick_triples(corners)
    crowd = _pick_neighbours(corners) if len(corners) > 36 else []
    for i, triple in enumerate(likely + crowd):
        if used.intersection(triple):
            continue
        r = _try_triple(img, dark, triple)
        if not isinstance(r, Found):
            if r and r[0] > 0.72 and i < len(likely):
                spare.append(Nearly(*r, [(c.x, c.y) for c in triple]))
            continue
        used.update(triple)
        n = r.size
        if not quick:
            r.map = _settle(img, r.map, r.grid.T if r.mirrored else r.grid)
        r.outline = [tuple(map(float, project(r.map, x, y))) for x, y in ((0, 0), (n, 0), (n, n), (0, n))]
        mx, my = map(float, project(r.map, n / 2, n / 2))
        r.grown = [(mx + (x - mx) * 1.04, my + (y - my) * 1.04) for x, y in r.outline]
        found.append(r)
    return found


def _scaled(points, k):
    return [(x * k, y * k) for x, y in points]


def in_reading_order(found):
    """Top to bottom in rows, left to right in each. Codes share a row when
    their middles are less than half a code apart in height."""
    marks = []
    for f in found:
        x, y = (sum(p[k] for p in f.outline) / 4 for k in (0, 1))
        marks.append((x, y, math.dist(f.outline[3], f.outline[0]), f))
    marks.sort(key=lambda m: m[1])
    rows, last = [], None
    for m in marks:
        if last is None or m[1] - last[1] > last[2] / 2:
            rows.append([])
            last = m
        rows[-1].append(m)
    return [m[3] for row in rows for m in sorted(row, key=lambda m: m[0])]


def read_picture(img, quick=False, small=True, invert=True):
    """Read every code in a picture. quick stops at the first one and is less
    exact about where it lies; small looks again at tiny pictures enlarged;
    invert tries light on dark when nothing else was found. Returns the codes,
    and those seen but not read."""
    longest = max(img.shape)
    scales = [size / longest for size, over in ((1100, 1500), (2200, 2600)) if longest > over]
    if longest <= 2600 or not quick:
        scales.append(1)
    if longest < 700 and small:
        scales += [2, 3]
    # Codes made of dots or separate tiles only join up when seen smaller.
    joining = [0.5, 0.3] if longest > 400 else []
    found, spare = [], []

    def look(source):
        for step, scale in enumerate(scales + joining):
            if step >= len(scales) and found:
                return
            im = shrink(source, scale) if scale < 1 else enlarge(source, scale) if scale > 1 else source
            before = len(found)
            known = [_scaled(f.grown, scale) for f in found]
            near = []
            for px in _thresholds(im):
                new = _scan_once(im, px, known, near, quick)
                known += [r.grown for r in new]
                for r in new:
                    r.flipped = source is not img
                    r.outline = [(x / scale, y / scale) for x, y in r.outline]
                    r.grown = [(x / scale, y / scale) for x, y in r.grown]
                    r.map = tuple(float(m) / scale if i < 6 else float(m) for i, m in enumerate(r.map))
                found.extend(new)
                if quick and new:
                    break
            for s in near:
                s.corners = [(x / scale, y / scale) for x, y in s.corners]
                spare.append(s)
            # A second look at another size is only worth it when nothing turned up.
            if found and (quick or len(found) == before and scale >= 1):
                return

    with np.errstate(all="ignore"):
        look(img)
        if invert and not found:
            look(255 - img)
    nearly = []
    for s in sorted(spare, key=lambda s: -s.timing):
        _, (bx, by), (cx, cy) = s.corners
        s.mid = (bx + cx) / 2, (by + cy) / 2
        size = math.hypot(bx - cx, by - cy)
        if not any(inside(f.grown, *s.mid) for f in found) and all(math.dist(q.mid, s.mid) >= size / 2 for q in nearly):
            nearly.append(s)

    return Reading(in_reading_order(found), nearly[:6])
