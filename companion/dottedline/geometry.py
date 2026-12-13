"""Page geometry: the visible box, /Rotate, and the two coordinate spaces.

Marks and places to sign live in "display space": points from the top-left
corner of the page as a reader sees it, after /Rotate, with y going down.
PDF drawing happens in "user space", whose origin is wherever the page's
boxes put it. These functions convert between the two exactly as the
browser app does (pageGeom, displayToUser and friends in src/model.js).
"""
import math

from .common import js_round

# cos and sin of each quarter turn, kept exact so no 6e-17 creeps into the PDF.
QUARTER = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}

LETTER = [0.0, 0.0, 612.0, 792.0]


def norm_rotate(r):
    if r is None or r != r:
        r = 0
    r = math.fmod(js_round(r / 90) * 90, 360)
    return int(r + 360 if r < 0 else r)


def page_geom(view, rotate):
    """view = [x0, y0, x1, y1] in user space -> {x0, y0, x1, y1, rotate, W, H}."""
    x0, x1 = min(view[0], view[2]), max(view[0], view[2])
    y0, y1 = min(view[1], view[3]), max(view[1], view[3])
    r = norm_rotate(rotate)
    cw, ch = x1 - x0, y1 - y0
    return {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "rotate": r,
            "W": ch if r % 180 else cw, "H": cw if r % 180 else ch}


def display_to_user(dx, dy, g):
    r = g["rotate"]
    if r == 90:
        return [g["x0"] + dy, g["y0"] + dx]
    if r == 180:
        return [g["x1"] - dx, g["y0"] + dy]
    if r == 270:
        return [g["x1"] - dy, g["y1"] - dx]
    return [g["x0"] + dx, g["y1"] - dy]


def user_to_display(ux, uy, g):
    r = g["rotate"]
    if r == 90:
        return [uy - g["y0"], ux - g["x0"]]
    if r == 180:
        return [g["x1"] - ux, uy - g["y0"]]
    if r == 270:
        return [g["y1"] - uy, g["x1"] - ux]
    return [ux - g["x0"], g["y1"] - uy]


def user_rect_to_display(rect, g):
    """A user-space rectangle [x1, y1, x2, y2] (as in annotations) to a display box."""
    a = user_to_display(rect[0], rect[1], g)
    b = user_to_display(rect[2], rect[3], g)
    return {"x": min(a[0], b[0]), "y": min(a[1], b[1]), "w": abs(a[0] - b[0]), "h": abs(a[1] - b[1])}


def image_placement(box, g):
    """Where to draw a picture so it fills the display box upright: its own
    bottom-left corner in user space, its size, and the turn about that corner."""
    p = display_to_user(box["x"], box["y"] + box["h"], g)
    return {"x": p[0], "y": p[1], "width": box["w"], "height": box["h"], "rotate": g["rotate"]}


def text_placement(dx, baseline_y, g):
    p = display_to_user(dx, baseline_y, g)
    return {"x": p[0], "y": p[1], "rotate": g["rotate"]}


def page_view(media_box, crop_box):
    """The visible box as pdf.js works it out: the CropBox clipped to the
    MediaBox, or the MediaBox when the two do not overlap."""
    media = normal_box(media_box) or LETTER
    crop = normal_box(crop_box)
    if crop and crop != media:
        box = [max(crop[0], media[0]), max(crop[1], media[1]), min(crop[2], media[2]), min(crop[3], media[3])]
        if box[2] - box[0] > 0 and box[3] - box[1] > 0:
            return box
    return media


def normal_box(box):
    """[x0, y0, x1, y1] with the smaller corner first, or None if unusable."""
    try:
        v = [float(n) for n in box]
    except (TypeError, ValueError):
        return None
    if len(v) != 4 or v[0] == v[2] or v[1] == v[3]:
        return None
    return [min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3])]
