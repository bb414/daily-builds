"""Judging a code that already exists: is the margin clear, is there enough
contrast, how worn is it, and is it big enough for where it will hang?"""

import math
from dataclasses import dataclass

import numpy as np

from .browser import half_up, number_text, to_fixed
from .decode import decide_grid, project, sample_grey, sample_grid
from .draw import reflectance
from .encode import worst_block

# A phone's live picture is about 1,920 pixels across a 65 degree view, which
# works out at 1,500 pixels for anything as wide as it is far away.
PHONE_PIXELS = 1500
# Five pixels for every module is easy for any phone; below two, few manage.
EASY_PIXELS = 5


def easy_distance(code_mm, modules):
    return PHONE_PIXELS * code_mm / modules / EASY_PIXELS


def size_for_distance(distance_mm, modules):
    return distance_mm * modules * EASY_PIXELS / PHONE_PIXELS


@dataclass
class Measure:
    """dark and light are the average greys; gap how far apart they are as a
    scanner grades it; sides the clear margin on each side, in modules, and
    whether the picture stops there; pixels the size of one module."""
    dark: float
    light: float
    gap: float
    sides: list
    margin: float
    worn: int
    pixels: float
    used: int
    repairs: int


def area_of(points):
    return abs(sum(x * v - u * y for (x, y), (u, v) in zip(points, [*points[1:], points[0]]))) / 2


def measure_code(img, r):
    """Measures a code where it lies in the picture it was read from."""
    n = r.size
    h, w = img.shape

    def read(x, y):
        a, b = project(r.map, x, y)
        seen = (a >= -1.5) & (b >= -1.5) & (a <= w + 0.5) & (b <= h + 0.5)
        return sample_grey(img, a, b), seen

    # A mirrored code was turned over to read it, so turn it back to look at it.
    grid = r.grid.T if r.mirrored else r.grid
    at = np.arange(n) + 0.5
    grey, seen = read(at[None, :], at[:, None])
    dark, light = (float(grey[part].mean()) if part.any() else 0 for part in (seen & (grid == 1), seen & (grid == 0)))
    cut = (dark + light) / 2
    # Walk outwards from each side until something other than paper turns up.
    sides = []
    along = np.arange(2 * n + 1) / 2
    for s in range(4):
        clear, cropped = 0, False
        for ring in range(8):
            out = np.full(len(along), ring / 2 + 0.35)
            x, y = ((along, -out), (n + out, along), (along, n + out), (-out, along))[s]
            grey, seen = read(x, y)
            if seen.sum() < n:
                cropped = True
                break
            hits = (grey < cut if dark < light else grey > cut) & seen
            if hits.sum() / seen.sum() > 0.05:
                break
            clear = (ring + 1) / 2
        sides.append((clear, cropped))
    # What was read the first time may be out by half a module in places. Now
    # that the code is squared up, a second look is fairer to it.
    used, worn = max(r.damage), int((r.grid != r.seen).sum())
    grey = sample_grid(255 - img if r.flipped else img, r.map, n)
    if grey is not None:
        spoilt = (decide_grid(grey, 3) != grid).T if r.mirrored else decide_grid(grey, 3) != grid
        used, worn = min(used, worst_block(spoilt, r.version, r.level)), min(worn, int(spoilt.sum()))
    return Measure(dark, light, abs(reflectance(light) - reflectance(dark)), sides, min(s[0] for s in sides), worn,
                   math.sqrt(area_of(r.outline)) / n, used, r.repairs)


def judge_code(r, m, mm=None, distance=None):
    """Findings in plain words, as a list of {"level", "id", "say"} where level
    is fix or note. mm is the printed width of the code if known, distance how
    far away people will stand, in mm."""
    out = []

    def add(level, name, say):
        out.append({"level": level, "id": name, "say": say})

    tight = [(cropped, name) for (clear, cropped), name in zip(m.sides, ("top", "right", "bottom", "left")) if clear < 3.5]
    if tight:
        where = "all round" if len(tight) == 4 else "at the " + " and ".join(name for _, name in tight)
        if all(cropped for cropped, _ in tight):
            add("note", "margin-cut", f"The picture stops too close to the code to see its margin {where}. Leave at least four squares of blank space there.")
        else:
            wide = f"only about {number_text(m.margin)} {'square' if m.margin == 1 else 'squares'} of blank margin"
            add("fix" if m.margin < 1.5 else "note", "margin",
                f"There is {wide if m.margin else 'no blank margin'} {where}. There should be four squares. Some phones will not see the code at all.")
    if m.gap < 0.4 and max(m.dark, m.light) < 130:
        add("note", "dark", "The photo is dark, so there is no telling how strong the print is. The notice itself may be fine.")
    elif m.gap < 0.2:
        add("fix", "contrast", "The dark and light parts are very alike in this picture. In print, use a darker ink or a lighter background.")
    elif m.gap < 0.4:
        add("note", "contrast", "The contrast is on the weak side, so it may fail in dim light.")
    if r.flipped:
        add("note", "flipped", "It is light on dark. Most phones manage, but some scanners do not.")
    if r.mirrored:
        add("fix", "mirrored", "It is back to front. It may be a photo of the back of a window sticker, or a transfer printed the wrong way round.")
    share = m.used / m.repairs
    if share > 0.6:
        add("fix", "worn", f"It only just reads: {m.used} of the {m.repairs} repairs in its worst part are already in use. One more scratch could finish it.")
    elif share > 0.25:
        add("note", "worn", f"It has already used {m.used} of {m.repairs} repairs, because of a logo, damage or a poor picture.")
    if mm and distance:
        far = easy_distance(mm, r.size)
        if far < distance * 0.98:
            need = math.ceil(size_for_distance(distance, r.size))
            add("fix" if far < distance * 0.5 else "note", "small",
                f"At {say_mm(mm)} wide it reads easily from {say_distance(far)}. For people {say_distance(distance)} away, make it at least {say_mm(need)}.")
    return out


def say_distance(mm):
    """Always rounded down, so a distance is never promised that is not there."""
    if mm < 1000:
        return f"{math.floor(mm / 10 + 1e-6)} cm"
    return to_fixed(math.floor(mm / 100 + 1e-6) / 10, 1).removesuffix(".0") + " m"


def say_mm(mm):
    if mm >= 1000:
        return to_fixed(mm / 1000, 2).removesuffix("0") + " m"
    return number_text(half_up(mm * 10) / 10 if mm < 10 else half_up(mm)) + " mm"
