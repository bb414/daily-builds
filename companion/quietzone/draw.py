"""Drawing the code: one list of shapes, measured in modules, that the SVG, the
picture and the PDF all share, so every copy is the same."""

import base64
import io
import math
import re
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .browser import half_up, number_text
from .encode import block_layout, worst_block

PLAIN_STYLE = {"ink": "#0b2e4a", "paper": "#ffffff", "shape": "square", "corner": "square",
               "quiet": 4, "logo": None, "logo_size": 0.22, "logo_ratio": 1}


@dataclass
class Drawing:
    """shapes is a list of {"fill", "cmds"}, in modules, margin included. A
    command is M, L, C or Z followed by its numbers."""
    span: int
    modules: int
    quiet: int
    paper: str
    shapes: list
    logo: dict | None


def trace_cells(on):
    """The outline of a set of cells as closed loops, so there are no hairline
    gaps between squares in print. Cells touching at a corner stay separate."""
    n = len(on)
    at = np.pad(np.asarray(on, bool), 1)
    edges = {}

    def add(x0, y0, x1, y1):
        edges.setdefault(y0 * (n + 1) + x0, []).append((x1, y1, x1 - x0, y1 - y0))

    inner = at[1:-1, 1:-1]
    sides = np.stack([inner & ~at[:-2, 1:-1], inner & ~at[1:-1, 2:], inner & ~at[2:, 1:-1], inner & ~at[1:-1, :-2]], -1)
    for y, x, side in np.argwhere(sides).tolist():
        if side == 0:
            add(x, y, x + 1, y)
        elif side == 1:
            add(x + 1, y, x + 1, y + 1)
        elif side == 2:
            add(x + 1, y + 1, x, y + 1)
        else:
            add(x, y + 1, x, y)
    loops = []
    for key, starts in edges.items():
        while starts:
            sy, sx = divmod(key, n + 1)
            x, y, dx, dy = starts.pop()
            points = [(sx, sy)]
            while (x, y) != (sx, sy):
                choices = edges[y * (n + 1) + x]
                # At a crossing turn right, which keeps diagonal neighbours apart.
                pick = next((i for i, e in enumerate(choices) if dx * e[3] - dy * e[2] > 0), 0)
                e = choices.pop(pick)
                if e[2:] != (dx, dy):
                    points.append((x, y))
                x, y, dx, dy = e
            a, b = points[-1], points[1]
            if len(points) > 2 and (a[0] == sx == b[0] or a[1] == sy == b[1]):
                points.pop(0)
            loops.append(points)
    return loops


def _sign(v):
    return (v > 0) - (v < 0)


def _loop_path(cmds, points, r, shift):
    n = len(points)
    k = r * 0.45
    for i, (x, y) in enumerate(points):
        letter = "L" if i else "M"
        if not r:
            cmds.append((letter, x + shift, y + shift))
            continue
        px, py = points[i - 1]
        nx, ny = points[(i + 1) % n]
        ax, ay, bx, by = _sign(px - x), _sign(py - y), _sign(nx - x), _sign(ny - y)
        cmds.append((letter, x + ax * r + shift, y + ay * r + shift))
        cmds.append(("C", x + ax * k + shift, y + ay * k + shift, x + bx * k + shift, y + by * k + shift,
                     x + bx * r + shift, y + by * r + shift))
    cmds.append(("Z",))


def _round_rect(cmds, x, y, w, h, r):
    k = r * 0.4477
    cmds += [
        ("M", x + r, y), ("L", x + w - r, y), ("C", x + w - k, y, x + w, y + k, x + w, y + r),
        ("L", x + w, y + h - r), ("C", x + w, y + h - k, x + w - k, y + h, x + w - r, y + h),
        ("L", x + r, y + h), ("C", x + k, y + h, x, y + h - k, x, y + h - r),
        ("L", x, y + r), ("C", x, y + k, x + k, y, x + r, y), ("Z",)]


def logo_patch(code, share):
    """The square of modules a logo sits on, as (start, width): an odd number,
    centred, clear of the corner squares."""
    k = half_up(code.size * share)
    k += k % 2 == 0
    k = max(3, min(k, max(code.size - 18, 3)))
    return (code.size - k) // 2, k


def draw_code(code, style=None):
    """The Drawing of a code. style holds any of the keys in PLAIN_STYLE."""
    s = {**PLAIN_STYLE, **(style or {})}
    n, q = code.size, s["quiet"]
    want = code.grid == 1
    logo = None
    if s["logo"]:
        at, k = logo_patch(code, s["logo_size"])
        want[at:at + k, at:at + k] = False
        logo = {"src": s["logo"], "ratio": s["logo_ratio"], "x": at + q + 0.4, "y": at + q + 0.4, "w": k - 0.8, "h": k - 0.8}
    corners = np.zeros((n, n), bool)
    corners[:7, :7] = corners[:7, n - 7:] = corners[n - 7:, :7] = True
    if s["corner"] != "square":
        want &= ~corners
    cmds = []
    if s["shape"] in ("dot", "tile"):
        for y, x in np.argwhere(want & ~corners).tolist():
            _round_rect(cmds, x + q + 0.06, y + q + 0.06, 0.88, 0.88, 0.14 if s["shape"] == "tile" else 0.44)
        for loop in trace_cells(want & corners):
            _loop_path(cmds, loop, 0, q)
    else:
        for loop in trace_cells(want):
            _loop_path(cmds, loop, 0.36 if s["shape"] == "soft" else 0, q)
    if s["corner"] != "square":
        a, b, c = (3.5, 2.5, 1.5) if s["corner"] == "round" else (2, 1.3, 0.8)
        for cx, cy in ((q, q), (n - 7 + q, q), (q, n - 7 + q)):
            _round_rect(cmds, cx, cy, 7, 7, a)
            _round_rect(cmds, cx + 1, cy + 1, 5, 5, b)
            _round_rect(cmds, cx + 2, cy + 2, 3, 3, c)
    return Drawing(n + 2 * q, n, q, s["paper"], [{"fill": s["ink"], "cmds": cmds}], logo)


def fit_inside(box, ratio):
    w = box["w"] if ratio >= box["w"] / box["h"] else box["h"] * ratio
    h = w / ratio
    return box["x"] + (box["w"] - w) / 2, box["y"] + (box["h"] - h) / 2, w, h


# ---- as an SVG ----

def short(v):
    return number_text(half_up(v * 1000) / 1000)


def escape_xml(s):
    for ch, name in (("&", "&amp;"), ("<", "&lt;"), (">", "&gt;"), ('"', "&quot;"), ("'", "&#39;")):
        s = s.replace(ch, name)
    return s


def code_svg(drawing, mm=None, title=None):
    """A stand-alone SVG. mm is the printed width of the code itself, not
    counting its margin."""
    d = drawing
    size = f' width="{short(mm / d.modules * d.span)}mm"' if mm else ""
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {d.span} {d.span}"{size}{size.replace("width", "height")}>']
    if title:
        out.append(f"<title>{escape_xml(title)}</title>")
    if d.paper != "none":
        out.append(f'<rect width="{d.span}" height="{d.span}" fill="{d.paper}"/>')
    for s in d.shapes:
        path = "".join(c[0] + " ".join(map(short, c[1:])) for c in s["cmds"])
        out.append(f'<path fill="{s["fill"]}" fill-rule="evenodd" d="{path}"/>')
    if d.logo:
        x, y, w, h = map(short, fit_inside(d.logo, d.logo["ratio"]))
        out.append(f'<image x="{x}" y="{y}" width="{w}" height="{h}" href="{escape_xml(d.logo["src"])}"/>')
    return "".join(out) + "</svg>"


# ---- as a picture ----

def rgb_of(colour):
    m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", colour or "", re.I)
    if not m:
        return 255, 255, 255
    h = m[1] if len(m[1]) == 6 else "".join(c + c for c in m[1])
    return tuple(bytes.fromhex(h))


def _edges(cmds, k):
    """Every straight piece of a path, with curves cut into eight."""
    at = start = (0, 0)
    for c in cmds:
        if c[0] == "M":
            at = start = c[1] * k, c[2] * k
            continue
        ends = [start] if c[0] == "Z" else [(c[1] * k, c[2] * k)]
        if c[0] == "C":
            ends = []
            for i in range(1, 9):
                t, u = i / 8, 1 - i / 8
                ends.append(tuple(k * (3 * u * u * t * c[a] + 3 * u * t * t * c[a + 2] + t ** 3 * c[a + 4]) + u ** 3 * at[a - 1]
                                  for a in (1, 2)))
        for end in ends:
            yield (*at, *end)
            at = end


def coverage(cmds, span, scale):
    """How much of each pixel a path covers, 0 to 1, by the even-odd rule. Each
    edge flips the pixels to its right; adding the flips up fills the shape."""
    # Plain squares fall exactly on the pixels; anything else needs soft edges.
    fine = 4 if any(v % 1 for c in cmds for v in c[1:]) else 1
    side = span * scale
    flips = np.zeros((side * fine, side * fine + 1), np.uint8)
    for x0, y0, x1, y1 in _edges(cmds, scale * fine):
        if y0 > y1:
            x0, y0, x1, y1 = x1, y1, x0, y0
        rows = np.arange(math.ceil(y0 - 0.5), math.ceil(y1 - 0.5))
        if len(rows):
            xs = x0 + (rows + 0.5 - y0) * (x1 - x0) / (y1 - y0)
            flips[rows, np.ceil(xs - 0.5).astype(int)] ^= 1
    solid = np.bitwise_xor.accumulate(flips, axis=1)[:, :-1]
    return solid.reshape(side, fine, side, fine).sum(axis=(1, 3)) / fine ** 2


def data_uri(picture_bytes, kind):
    return f"data:image/{kind};base64," + base64.b64encode(picture_bytes).decode()


def logo_picture(src):
    """The picture held in a data: address."""
    return Image.open(io.BytesIO(base64.b64decode(src.partition(",")[2]))).convert("RGBA")


def drawing_image(drawing, scale):
    """A Pillow picture with `scale` pixels to a module. A paper of "none"
    leaves the background clear."""
    d = drawing
    shape = d.shapes[0]
    alpha = Image.fromarray(np.uint8(np.round(coverage(shape["cmds"], d.span, scale) * 255)))
    if d.paper == "none":
        out = Image.new("RGBA", alpha.size, (*rgb_of(shape["fill"]), 0))
        out.putalpha(alpha)
    else:
        out = Image.new("RGB", alpha.size, rgb_of(d.paper))
        out.paste(rgb_of(shape["fill"]), mask=alpha)
    if d.logo:
        x, y, w, h = (half_up(v * scale) for v in fit_inside(d.logo, d.logo["ratio"]))
        logo = logo_picture(d.logo["src"]).resize((max(1, w), max(1, h)), Image.Resampling.LANCZOS)
        out.paste(logo, (x, y), logo)
    return out


def code_image(code, scale, quiet=4, ink=PLAIN_STYLE["ink"], paper=PLAIN_STYLE["paper"], style=None):
    """The same straight from a code. style may add shape, corner and logo."""
    return drawing_image(draw_code(code, {**(style or {}), "quiet": quiet, "ink": ink, "paper": paper}), scale)


def plain_print(code, quiet=4, scale=6):
    """Black on white greys from the grid alone, for checking a code reads."""
    return np.kron(np.pad(1 - code.grid, quiet, constant_values=1), np.full((scale, scale), 255, np.uint8))


# ---- how much of the repair allowance a logo uses ----

def damage_share(code, patch):
    """The part of the repair allowance used in the worst block when a patch is
    covered. Covered modules are counted as read light, as bare paper is."""
    at, k = patch
    lost = np.zeros(code.grid.shape, bool)
    lost[at:at + k, at:at + k] = code.grid[at:at + k, at:at + k] == 1
    return worst_block(lost, code.version, code.level) / block_layout(code.version, code.level).repairs


def best_logo_share(code):
    """The largest logo that leaves at least half the repair allowance spare."""
    best = 0
    for k in range(3, code.size - 17, 2):
        if k / code.size > 0.34:
            break
        if damage_share(code, logo_patch(code, k / code.size)) <= 0.5:
            best = k / code.size
    return best


# ---- colours ----

def reflectance(v):
    c = v / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _light_of(colour):
    r, g, b = map(reflectance, rgb_of(colour))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def judge_colours(ink, paper):
    """Contrast as scanners grade it: how much more light comes off the light
    parts than the dark ones. Returns the gap, a grade and what to say."""
    gap = _light_of("#ffffff" if paper == "none" else paper) - _light_of(ink)
    if gap < -0.2:
        return gap, "flipped", "This is a light code on a dark background. Most phones cope, but some scanners and older apps do not. Dark on light is safer."
    if gap < 0.2:
        return gap, "stop", "These two colours are too alike for a camera to tell apart."
    if gap < 0.4:
        return gap, "weak", "This contrast is weak. It may read on screen but fail on paper or in dim light."
    return gap, "strong" if gap >= 0.7 else "fair", ""
