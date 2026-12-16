"""Putting codes on things you can print: label sheets, table cards, wall signs
and business cards. Everything is laid out in millimetres as a list of simple
marks, which the PDF then follows."""

import math
from dataclasses import dataclass, field, replace

from .browser import SPACES, trim
from .draw import Drawing, fit_inside, light_of, logo_picture
from .pdf import PdfWriter
from .words import draw_words

# Sizes as LibreOffice's own label list gives them. x and y are the first
# label's corner; dx and dy the distance from one label to the next.
LABELS = {
    "L7160": {"w": 63.5, "h": 38.1, "cols": 3, "rows": 7, "x": 7.2, "y": 15.15, "dx": 66.04, "dy": 38.1, "name": "21 to a sheet, 63.5 × 38.1 mm"},
    "L7159": {"w": 64, "h": 33.86, "cols": 3, "rows": 8, "x": 6.46, "y": 13.06, "dx": 66.54, "dy": 33.86, "name": "24 to a sheet, 64 × 33.9 mm"},
    "L7161": {"w": 63.5, "h": 46.56, "cols": 3, "rows": 6, "x": 7.21, "y": 8.82, "dx": 66.04, "dy": 46.56, "name": "18 to a sheet, 63.5 × 46.6 mm"},
    "L7163": {"w": 99.06, "h": 38.1, "cols": 2, "rows": 7, "x": 4.67, "y": 15.15, "dx": 101.6, "dy": 38.1, "name": "14 to a sheet, 99.1 × 38.1 mm"},
    "L7162": {"w": 99.06, "h": 33.87, "cols": 2, "rows": 8, "x": 4.67, "y": 13.02, "dx": 101.6, "dy": 33.87, "name": "16 to a sheet, 99.1 × 33.9 mm"},
    "L7164": {"w": 63.5, "h": 71.97, "cols": 3, "rows": 4, "x": 7.21, "y": 4.57, "dx": 66.04, "dy": 71.97, "name": "12 to a sheet, 63.5 × 72 mm"},
    "L7165": {"w": 99.06, "h": 67.73, "cols": 2, "rows": 4, "x": 4.67, "y": 13.04, "dx": 101.6, "dy": 67.73, "name": "8 to a sheet, 99.1 × 67.7 mm"},
    "L7651": {"w": 38.1, "h": 21.17, "cols": 5, "rows": 13, "x": 4.67, "y": 10.9, "dx": 40.64, "dy": 21.17, "name": "65 to a sheet, 38.1 × 21.2 mm"},
}
# Things to cut out of plain A4. Widths and heights of one piece.
PIECES = {
    "stickers": {"name": "Square stickers to cut out", "w": 60, "h": 60, "cut": True},
    "cards": {"name": "Business cards", "w": 85, "h": 55, "cut": True},
    "tags": {"name": "Shelf tags", "w": 90, "h": 38, "cut": True},
    "tent": {"name": "Table cards, folded", "w": 95, "h": 210, "cut": True, "fold": True},
    "a5": {"name": "A5 signs, two to a sheet", "w": 148.5, "h": 210, "landscape": True, "cut": True},
    "sign": {"name": "A4 wall signs", "w": 210, "h": 297, "full": True},
}


@dataclass
class Piece:
    """What goes on one label."""
    drawing: Drawing
    title: str = ""
    line: str = ""
    ink: str = "#0b2e4a"
    paper: str = "#ffffff"
    copies: int = 1


@dataclass
class SheetPage:
    w: float
    h: float
    cells: list = field(repr=False)
    marks: list = field(default_factory=list, repr=False)
    used: list = field(default_factory=list)


@dataclass
class Sheets:
    pages: list
    per_page: int
    code_mm: float
    pieces: int


def _fit_text(font, text, w, h, start, smallest, most):
    """Splits words over lines, then shrinks until they fit. Returns the size
    and the lines."""
    words = [word for word in SPACES.split(text) if word]
    size = start
    while size >= smallest:
        lines, line = [], ""
        for word in words:
            longer = f"{line} {word}" if line else word
            if font.measure(longer, size) <= w:
                line = longer
                continue
            if not line or font.measure(word, size) > w:
                break
            lines.append(line)
            line = word
        else:
            lines.append(line)
            if len(lines) <= most and len(lines) * size * 1.16 <= h:
                return size, lines
        size *= 0.94
    # Nothing fits whole: cut the text short and say so with an ellipsis.
    text = SPACES.sub(" ", text)
    while len(text) > 1 and font.measure(text + "…", smallest) > w:
        text = text[:-1]
    return smallest, [trim(text) + "…"]


def _tall(fit):
    return len(fit[1]) * fit[0] * 1.16 if fit else 0


def _fit_words(item, w, h, fonts, pad, title_cap=math.inf, line_cap=math.inf):
    """Fits one item's words in a box and says how much room that leaves its
    code. The caps are the largest letters the rest of the sheet can manage.
    Returns the padding, whether the words go beside the code, the two fits,
    the side of the code, and how far in and how wide the words are."""
    pad = min(pad, w * 0.07, h * 0.1)
    beside = w / h > 1.3
    w, h = w - pad * 2, h - pad * 2
    title, line = trim(item.title), trim(item.line)
    if beside and (title or line):
        side = min(h, w * 0.56)
        left = side + max(1, side * 0.02)
        a = _fit_text(fonts[700], title, w - left, h * (0.62 if line else 0.94), min(h * 0.3, 12, title_cap), 1.7, 3) if title else None
        b = _fit_text(fonts[500], line, w - left, (h - _tall(a)) * 0.94, min(a[0] * 0.72 if a else 6, 7, line_cap), 1.5, 4) if line else None
        return pad, True, a, b, side, left, w - left
    head, foot = h * (0.2 if line else 0.22), h * (0.11 if title else 0.18)
    a = _fit_text(fonts[700], title, w, head, min(head * 0.8, w * 0.16, title_cap), 1.8, 3) if title else None
    b = _fit_text(fonts[500], line, w, foot, min(foot * 0.6, w * 0.075, line_cap), 1.6, 3) if line else None
    return pad, False, a, b, min(w, h - _tall(a) - _tall(b)), 0, w


def _word_caps(items, w, h, fonts, pad):
    """Labels side by side look wrong in different sizes of type, so a sheet
    uses the size four in five of its names can manage. Longer ones shrink."""
    caps = [math.inf, math.inf]
    for k in (0, 1):
        sizes = sorted(fit[0] for fit in (_fit_words(i, w, h, fonts, pad, *caps)[2 + k] for i in items) if fit)
        if sizes:
            caps[k] = sizes[math.floor((len(sizes) - 1) * 0.2)]
    return caps


def layout_piece(item, box, fonts, pad=3, caps=(math.inf, math.inf), turned=False):
    """One code and its words inside a box (x, y, w, h). Returns marks in mm and
    the width of the code itself."""
    bx, by, bw, bh = box
    pad, beside, a, b, side, left, width = _fit_words(item, bw, bh, fonts, pad, *caps)
    x, y, w, h = bx + pad, by + pad, bw - pad * 2, bh - pad * 2
    marks = []

    def put(mark):
        if turned:
            mark.update(turned=True, x=2 * bx + bw - mark["x"], y=2 * by + bh - mark["y"])
        marks.append(mark)

    def write(fit, weight, top):
        size, lines = fit
        for i, text in enumerate(lines):
            long = fonts[weight].measure(text, size)
            put({"type": "text", "font": weight, "size": size, "text": text, "x": x + left + (0 if beside else (width - long) / 2),
                 "y": top + size * (0.86 + i * 1.16), "fill": item.ink, "width": long})

    # The drawing already carries its blank margin, so it can sit hard against
    # the words or the edge and still scan.
    if beside:
        put({"type": "code", "drawing": item.drawing, "x": x, "y": y + (h - side) / 2, "side": side})
        top = y + (h - _tall(a) - (_tall(b) + b[0] * 0.35 if b else 0)) / 2
        if a:
            write(a, 700, top)
        if b:
            write(b, 500, top + _tall(a) + b[0] * 0.35)
    else:
        top = y + (h - _tall(a) - side - _tall(b)) / 2
        if a:
            write(a, 700, top)
        put({"type": "code", "drawing": item.drawing, "x": x + (w - side) / 2, "y": top + _tall(a), "side": side})
        if b:
            write(b, 500, top + _tall(a) + side)
    return marks, side / item.drawing.span * item.drawing.modules


def layout_sheets(items, sheet, fonts, start=1, custom=None, outlines=False):
    """Lays items out over as many pages as they need. start skips labels
    already used; custom is a label grid of your own, as in LABELS."""
    grid = custom if sheet == "custom" else LABELS.get(sheet)
    piece = {} if grid else PIECES.get(sheet)
    if not grid and not piece:
        raise ValueError(f"There is no sheet called {sheet}. Choose from {', '.join([*LABELS, *PIECES])}.")
    page_w, page_h = (297, 210) if piece.get("landscape") else (210, 297)
    if not grid:
        margin = 0 if piece.get("full") or piece.get("landscape") else 8
        cols = max(1, math.floor((page_w - margin * 2 + 0.01) / piece["w"]))
        rows = max(1, math.floor((page_h - margin * 2 + 0.01) / piece["h"]))
        grid = {"cols": cols, "rows": rows, "x": (page_w - cols * piece["w"]) / 2, "y": (page_h - rows * piece["h"]) / 2,
                "w": piece["w"], "h": piece["h"], "dx": piece["w"], "dy": piece["h"]}
    cells = [(grid["x"] + c * grid["dx"], grid["y"] + r * grid["dy"], grid["w"], grid["h"])
             for r in range(grid["rows"]) for c in range(grid["cols"])]
    pad = 16 if piece.get("full") else 5 if piece.get("fold") else 3
    caps = _word_caps(items, grid["w"], grid["h"] / (2 if piece.get("fold") else 1), fonts, pad)
    queue = [item for item in items for _ in range(item.copies or 1)]
    pages, sizes = [], []
    at = min(len(cells) - 1, max(0, (start or 1) - 1))
    for item in queue:
        if not pages or at >= len(cells):
            at = 0 if pages else at
            pages.append(SheetPage(page_w, page_h, cells))
        page = pages[-1]
        x, y, w, h = cells[at]
        if piece and item.paper and item.paper.lower() not in ("none", "#ffffff"):
            page.marks.append({"type": "rect", "x": x, "y": y, "w": w, "h": h, "fill": item.paper})
        if piece.get("fold"):
            marks, code_mm = layout_piece(item, (x, y + h / 2, w, h / 2), fonts, pad, caps)
            page.marks += marks + layout_piece(item, (x, y, w, h / 2), fonts, pad, caps, turned=True)[0]
            page.marks.append({"type": "line", "x1": x, "y1": y + h / 2, "x2": x + w, "y2": y + h / 2, "dash": True})
        else:
            # A label sheet keeps its own white, so light words would vanish on it.
            light = not piece and item.paper and item.paper != "none" and light_of(item.ink) > light_of(item.paper)
            marks, code_mm = layout_piece(replace(item, ink=item.paper) if light else item, cells[at], fonts, pad, caps)
            page.marks += marks
        sizes.append(code_mm)
        page.used.append(at)
        at += 1
    for page in pages:
        if piece.get("cut"):
            page.marks += _cut_marks(grid, page_w, page_h)
        if outlines and not piece:
            page.marks += [{"type": "box", "x": x, "y": y, "w": w, "h": h} for x, y, w, h in cells]
    return Sheets(pages, len(cells), min(sizes, default=0), len(queue))


def _cut_marks(g, w, h):
    """Short ticks in the margins, so nothing prints across the pieces."""
    out = []

    def tick(x1, y1, x2, y2):
        out.append({"type": "line", "x1": x1, "y1": y1, "x2": x2, "y2": y2})

    right, foot = g["x"] + g["cols"] * g["w"], g["y"] + g["rows"] * g["h"]
    for c in range(g["cols"] + 1):
        x = g["x"] + c * g["w"]
        if 0.5 < x < w - 0.5:
            tick(x, max(2, g["y"] - 6), x, max(g["y"] - 1.5, 5))
            tick(x, min(h - 2, foot + 6), x, min(foot + 1.5, h - 5))
    for r in range(g["rows"] + 1):
        y = g["y"] + r * g["h"]
        if 0.5 < y < h - 0.5:
            tick(max(2, g["x"] - 6), y, max(g["x"] - 1.5, 5), y)
            tick(min(w - 2, right + 6), y, min(right + 1.5, w - 5), y)
    return out


# ---- as a PDF ----

def put_code(page, drawing, x, y, side, turned=False):
    """Draws a code with its margin, `side` mm wide, its first corner at x, y."""
    d = drawing
    k = side / d.span
    s = -1 if turned else 1
    if d.paper != "none":
        page.rect(x - side if turned else x, y - side if turned else y, side, side, d.paper)
    for shape in d.shapes:
        page.path(shape["cmds"], shape["fill"], x, y, k, turned)
    if d.logo:
        lx, ly, lw, lh = (v * k for v in fit_inside(d.logo, d.logo["ratio"]))
        page.image(d.logo["src"], logo_picture(d.logo["src"]), x + lx * s, y + ly * s, lw, lh, turned)


def pages_pdf(pages, fonts, title="QR codes"):
    """Pages of marks as a PDF, in bytes."""
    book = PdfWriter(fonts, title)
    for p in pages:
        page = book.add_page(p.w, p.h)
        for m in p.marks:
            turned = m.get("turned", False)
            if m["type"] == "rect":
                page.rect(m["x"], m["y"], m["w"], m["h"], m["fill"])
            elif m["type"] == "line":
                page.line(m["x1"], m["y1"], m["x2"], m["y2"], "#7d8f96", m.get("dash", False))
            elif m["type"] == "box":
                x1, y1, x2, y2 = m["x"], m["y"], m["x"] + m["w"], m["y"] + m["h"]
                for ends in ((x1, y1, x2, y1), (x2, y1, x2, y2), (x2, y2, x1, y2), (x1, y2, x1, y1)):
                    page.line(*ends, "#8a9aa0")
            elif m["type"] == "code":
                put_code(page, m["drawing"], m["x"], m["y"], m["side"], turned)
            elif fonts[m["font"]].has(m["text"]):
                page.text(m["font"], m["size"], m["text"], m["x"], m["y"], m["fill"], turned)
            else:
                picture, up, size = draw_words(m["text"], m["font"], m["fill"])
                k = min(m["size"] / size, m["width"] / picture.width)
                page.image(("words", m["font"], m["fill"], m["text"]), picture, m["x"], m["y"] - up * k * (-1 if turned else 1),
                           picture.width * k, picture.height * k, turned)
    return book.finish()
