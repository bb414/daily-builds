"""Writing a QR code (ISO/IEC 18004): text in, a grid of dark and light modules
out. Versions 1 to 40, all four repair levels, mixed number, capital and byte
segments chosen to give the smallest code."""

from dataclasses import dataclass, field
from functools import cache
from typing import NamedTuple

import numpy as np

from .browser import utf8

LEVELS = "LMQH"
LEVEL_BITS = {"L": 1, "M": 0, "Q": 3, "H": 2}
ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"

# Repair codewords in each block, then the number of blocks, by version.
ECC_PER_BLOCK = {
    "L": [0, 7, 10, 15, 20, 26, 18, 20, 24, 30, 18, 20, 24, 26, 30, 22, 24, 28, 30, 28, 28, 28, 28, 30, 30, 26, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
    "M": [0, 10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28],
    "Q": [0, 13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
    "H": [0, 17, 28, 22, 16, 22, 28, 26, 26, 24, 28, 24, 28, 22, 24, 24, 30, 28, 28, 26, 28, 30, 24, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
}
ECC_BLOCKS = {
    "L": [0, 1, 1, 1, 1, 1, 2, 2, 2, 2, 4, 4, 4, 4, 4, 6, 6, 6, 6, 7, 8, 8, 9, 9, 10, 12, 12, 12, 13, 14, 15, 16, 17, 18, 19, 19, 20, 21, 22, 24, 25],
    "M": [0, 1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49],
    "Q": [0, 1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68],
    "H": [0, 1, 1, 2, 4, 4, 4, 5, 6, 8, 8, 11, 11, 16, 16, 18, 16, 19, 21, 25, 25, 25, 34, 30, 32, 35, 37, 40, 42, 45, 48, 51, 54, 57, 60, 63, 66, 70, 74, 77, 81],
}


class TooLong(ValueError):
    """The text does not fit in one code."""


class Segment(NamedTuple):
    mode: str
    text: str


@dataclass
class Code:
    text: str
    version: int
    level: str
    mask: int
    size: int
    grid: np.ndarray = field(repr=False)
    segments: list = field(repr=False)
    bits_used: int = 0


@dataclass(frozen=True)
class Layout:
    """How codewords are dealt out over blocks, so damage can be traced.
    block[i] and place[i] say where the i-th codeword laid down belongs."""
    blocks: int
    ecc: int
    sizes: tuple
    block: np.ndarray
    place: np.ndarray
    repairs: int


# ---- arithmetic in GF(256), shared by the writer and the reader ----

def _tables():
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i] = exp[i + 255] = x
        log[x] = i
        x <<= 1
        if x & 0x100:
            x ^= 0x11D
    exp[510], exp[511] = exp[0], exp[1]
    times = np.zeros((256, 256), np.uint8)
    logs = np.array(log[1:])
    times[1:, 1:] = np.array(exp, np.uint8)[logs[:, None] + logs[None, :]]
    return exp, log, times


GF_EXP, GF_LOG, GF_TIMES = _tables()


def gf_mul(a, b):
    return GF_EXP[GF_LOG[a] + GF_LOG[b]] if a and b else 0


@cache
def _generator(degree):
    g = [1]
    for i in range(degree):
        longer = g + [0]
        for j, value in enumerate(g):
            longer[j + 1] ^= gf_mul(value, GF_EXP[i])
        g = longer
    return np.array(g[1:], np.uint8)


def _remainders(blocks, degree):
    """Repair codewords for every row at once."""
    g = _generator(degree)
    out = np.zeros((len(blocks), degree + 1), np.uint8)
    for column in blocks.T:
        f = column ^ out[:, 0]
        out[:, :-1] = out[:, 1:] ^ GF_TIMES[f[:, None], g]
    return out[:, :-1]


# ---- the shape of each version ----

def total_codewords(v):
    n = (16 * v + 128) * v + 64
    if v >= 2:
        a = v // 7 + 2
        n -= (25 * a - 10) * a - 55
        if v >= 7:
            n -= 36
    return n >> 3


def data_codewords(v, level):
    return total_codewords(v) - ECC_PER_BLOCK[level][v] * ECC_BLOCKS[level][v]


def alignment_centres(v):
    if v == 1:
        return []
    n = v // 7 + 2
    step = 26 if v == 32 else -(-(v * 4 + 4) // (n * 2 - 2)) * 2
    return [6] + [v * 4 + 10 - step * i for i in range(n - 1)][::-1]


def alignment_marks(v):
    """The centre of every small alignment square, row by row."""
    c = alignment_centres(v)
    end = len(c) - 1
    return [(x, y) for j, y in enumerate(c) for i, x in enumerate(c)
            if (i, j) not in ((0, 0), (0, end), (end, 0))]


# ---- splitting the text into number, capital and byte runs ----

def count_bits(mode, v):
    group = 0 if v <= 9 else 1 if v <= 26 else 2
    return {"N": (10, 12, 14), "A": (9, 11, 13), "B": (8, 16, 16), "K": (8, 10, 12)}[mode][group]


def segment_text(text, v):
    """Finds the cheapest split with a small table, working in sixths of a bit
    so that three digits in ten bits and two capitals in eleven come out exact."""
    if not text:
        return []
    never = 1 << 60
    head = [(4 + count_bits(m, v)) * 6 for m in "BAN"]
    cost, steps = head, []
    for ch in text:
        at = [cost[0] + len(utf8(ch)) * 48,
              cost[1] + 33 if ch in ALNUM else never,
              cost[2] + 20 if "0" <= ch <= "9" else never]
        # Change mode after this character where that is cheaper.
        cost, was = at[:], [0, 1, 2]
        for k in range(3):
            if at[k] >= never:
                continue
            whole = -(-at[k] // 6) * 6
            for j in range(3):
                if whole + head[j] < cost[j]:
                    cost[j], was[j] = whole + head[j], 10 + k
        steps.append(was)
    mode = cost.index(min(cost))
    tags = []
    for was in reversed(steps):
        if was[mode] >= 10:
            mode = was[mode] - 10
        tags.append("BAN"[mode])
    out = []
    for ch, tag in zip(text, reversed(tags)):
        if out and out[-1][0] == tag:
            out[-1][1].append(ch)
        else:
            out.append((tag, [ch]))
    return [Segment(tag, "".join(chars)) for tag, chars in out]


def _segment_length(seg):
    return len(utf8(seg.text)) if seg.mode == "B" else len(seg.text)


def _segment_bits(seg, v):
    n = _segment_length(seg)
    if seg.mode == "N":
        body = n // 3 * 10 + (0, 4, 7)[n % 3]
    elif seg.mode == "A":
        body = n // 2 * 11 + n % 2 * 6
    else:
        body = n * 8
    return 4 + count_bits(seg.mode, v) + body


def _write_segments(segments, v):
    """The message as a string of 0s and 1s."""
    out = []
    for seg in segments:
        out.append(format({"N": 1, "A": 2, "B": 4}[seg.mode], "04b"))
        out.append(format(_segment_length(seg), f"0{count_bits(seg.mode, v)}b"))
        if seg.mode == "N":
            for i in range(0, len(seg.text), 3):
                part = seg.text[i:i + 3]
                out.append(format(int(part), f"0{(0, 4, 7, 10)[len(part)]}b"))
        elif seg.mode == "A":
            for i in range(0, len(seg.text), 2):
                part = [ALNUM.index(ch) for ch in seg.text[i:i + 2]]
                out.append(format(part[0] * 45 + part[1], "011b") if len(part) == 2 else format(part[0], "06b"))
        else:
            out.extend(format(b, "08b") for b in utf8(seg.text))
    return "".join(out)


# ---- the grid ----

@cache
def function_modules(v):
    """Which modules are fixed furniture: corner squares, timing, format."""
    n = v * 4 + 17
    f = np.zeros((n, n), bool)
    f[:9, :9] = f[:9, n - 8:] = f[n - 8:, :9] = True
    f[6, :] = f[:, 6] = True
    for x, y in alignment_marks(v):
        f[y - 2:y + 3, x - 2:x + 3] = True
    if v >= 7:
        f[:6, n - 11:n - 8] = f[n - 11:n - 8, :6] = True
    return f


@cache
def data_path(v):
    """The order codeword bits are laid down, as y * size + x: two columns at a
    time, up then down."""
    n = v * 4 + 17
    fixed = function_modules(v)
    parts = []
    for right in [*range(n - 1, 6, -2), 5, 3, 1]:
        ys = np.arange(n)
        if ((right + 1) & 2) == 0:
            ys = ys[::-1]
        y = np.repeat(ys, 2)
        x = np.tile([right, right - 1], n)
        free = ~fixed[y, x]
        parts.append(y[free] * n + x[free])
    return np.concatenate(parts)


@cache
def mask_bits(mask, v):
    """One mask, read along the data path."""
    n = v * 4 + 17
    y, x = np.divmod(data_path(v), n)
    rules = ((x + y) % 2, y % 2, x % 3, (x + y) % 3, (x // 3 + y // 2) % 2, x * y % 2 + x * y % 3,
             (x * y % 2 + x * y % 3) % 2, ((x + y) % 2 + x * y % 3) % 2)
    return (rules[mask] == 0).astype(np.uint8)


def format_word(level, mask):
    data = LEVEL_BITS[level] << 3 | mask
    rem = data
    for _ in range(10):
        rem = rem << 1 ^ (rem >> 9) * 0x537
    return (data << 10 | rem) ^ 0x5412


def format_places(n):
    """Where the fifteen format bits sit, as [x, y], in each of two copies."""
    a = [(8, i) for i in range(6)] + [(8, 7), (8, 8), (7, 8)] + [(14 - i, 8) for i in range(9, 15)]
    b = [(n - 1 - i, 8) for i in range(8)] + [(8, n - 15 + i) for i in range(8, 15)]
    return a, b


@cache
def _furniture(v):
    n = v * 4 + 17
    g = np.zeros((n, n), np.uint8)
    stripes = (np.arange(n) + 1) % 2
    g[6, :] = stripes
    g[:, 6] = stripes
    away = np.abs(np.arange(-4, 5))
    ring = np.maximum(away[:, None], away[None, :])
    corner = np.uint8((ring != 2) & (ring != 4))
    g[:8, :8] = corner[1:, 1:]
    g[:8, n - 8:] = corner[1:, :-1]
    g[n - 8:, :8] = corner[:-1, 1:]
    small = np.uint8(ring[2:7, 2:7] != 1)
    for x, y in alignment_marks(v):
        g[y - 2:y + 3, x - 2:x + 3] = small
    if v >= 7:
        rem = v
        for _ in range(12):
            rem = rem << 1 ^ (rem >> 11) * 0x1F25
        word = v << 12 | rem
        for i in range(18):
            g[i // 3, n - 11 + i % 3] = g[n - 11 + i % 3, i // 3] = word >> i & 1
    return g


def penalty(g):
    """The four penalty rules from the standard: long runs, 2x2 blocks, shapes
    that look like a corner square, and too much of one colour."""
    n = len(g)
    lines = np.concatenate([g, g.T])
    starts = np.ones(lines.shape, bool)
    starts[:, 1:] = lines[:, 1:] != lines[:, :-1]
    runs = np.diff(np.flatnonzero(starts), append=lines.size)
    score = int((runs[runs >= 5] - 2).sum())
    padded = np.zeros((2 * n, n + 8), np.int32)
    padded[:, 4:-4] = lines
    word = np.zeros((2 * n, n - 6), np.int32)
    for k in range(15):
        word = word << 1 | padded[:, k:k + n - 6]
    word = word[(word >> 4 & 127) == 0b1011101]
    score += 40 * int(((word >> 11) == 0).sum() + ((word & 15) == 0).sum())
    total = g[:-1, :-1] + g[:-1, 1:] + g[1:, :-1] + g[1:, 1:]
    score += 3 * int(((total == 0) | (total == 4)).sum())
    return score + abs(int(g.sum()) * 20 - n * n * 10) // (n * n) * 10


# ---- blocks, and putting it together ----

@cache
def block_layout(v, level):
    blocks, ecc, total = ECC_BLOCKS[level][v], ECC_PER_BLOCK[level][v], total_codewords(v)
    short_len = total // blocks - ecc
    short = blocks - total % blocks
    sizes = np.where(np.arange(blocks) < short, short_len, short_len + 1)
    place, block = np.mgrid[:short_len + 1, :blocks]
    real = place < sizes
    tail, tail_block = np.mgrid[:ecc, :blocks]
    return Layout(blocks, ecc, tuple(sizes.tolist()),
                  np.concatenate([block[real], tail_block.ravel()]),
                  np.concatenate([place[real], (tail + sizes).ravel()]), ecc // 2)


def worst_block(spoilt, v, level):
    """Codewords touched in the worst block, given an [y][x] array of which
    modules are spoilt."""
    lay = block_layout(v, level)
    touched = spoilt.ravel()[data_path(v)[:len(lay.block) * 8]].reshape(-1, 8).any(axis=1)
    return int(np.bincount(lay.block[touched], minlength=lay.blocks).max())


def _interleave(data, v, level):
    lay = block_layout(v, level)
    longest = max(lay.sizes)
    every = np.zeros((lay.blocks, longest + lay.ecc), np.uint8)
    lined_up = np.zeros((lay.blocks, longest), np.uint8)
    at = 0
    for b, size in enumerate(lay.sizes):
        every[b, :size] = lined_up[b, longest - size:] = data[at:at + size]
        at += size
    repair = _remainders(lined_up, lay.ecc)
    for b, size in enumerate(lay.sizes):
        every[b, size:size + lay.ecc] = repair[b]
    return every[lay.block, lay.place]


def grid_from_data(data, v, level, forced_mask=-1):
    """Returns the finished grid and the mask used."""
    n = v * 4 + 17
    path = data_path(v)
    bits = np.zeros(len(path), np.uint8)
    body = np.unpackbits(_interleave(data, v, level))
    bits[:len(body)] = body
    best = None
    for mask in [forced_mask] if forced_mask >= 0 else range(8):
        g = _furniture(v).copy()
        g.ravel()[path] = bits ^ mask_bits(mask, v)
        word = format_word(level, mask)
        for places in format_places(n):
            for i, (x, y) in enumerate(places):
                g[y, x] = word >> i & 1
        g[n - 8, 8] = 1
        score = penalty(g) if forced_mask < 0 else 0
        if best is None or score < best[2]:
            best = g, mask, score
    return best[:2]


def make_code(text, level="M", min_version=1, boost=True, mask=-1):
    """Make a code. level is the least repair wanted; boost raises it when that
    costs no extra size; mask forces one of the eight patterns."""
    if not text:
        raise ValueError("There is nothing to put in the code yet.")
    segments = None
    for version in range(max(1, min_version), 41):
        if segments is None or version in (10, 27):
            segments = segment_text(text, version)
        used = sum(_segment_bits(s, version) for s in segments)
        fits = all(_segment_length(s) < 1 << count_bits(s.mode, version) for s in segments)
        if fits and used <= data_codewords(version, level) * 8:
            break
    else:
        raise TooLong(f"That is too much for one QR code: {len(utf8(text)):,} characters, when the limit "
                      f"at this repair level is about {data_codewords(40, level) - 3:,}.")
    if boost:
        for up in LEVELS[LEVELS.index(level) + 1:]:
            if used <= data_codewords(version, up) * 8:
                level = up
    room = data_codewords(version, level)
    bits = _write_segments(segments, version)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = int(bits, 2).to_bytes(len(bits) // 8, "big")
    data += (b"\xec\x11" * room)[:room - len(data)]
    grid, mask = grid_from_data(np.frombuffer(data, np.uint8), version, level, mask)
    return Code(text, version, level, mask, version * 4 + 17, grid, segments, used)
