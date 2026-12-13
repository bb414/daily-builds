"""Marks: what goes where, and how drawn ink and typed text are sized.

A mark is {id, kind, page, x, y, w, h} in display space, plus `spot` (the
place it fills), `text` for a typed value, or `auto` for initials added to
every page. These are ports of the matching functions in src/model.js;
mark ids are random there and here, so only they may differ.
"""
import itertools
import math
import random

from .common import clamp, js_round, unique
from .spots import overlap

_SEQ = itertools.count(1)
_ID_CHARS = "0123456789abcdefghijklmnopqrstuvwxyz"

# Windows-1252 characters in the 0x80 to 0x9F range, which the standard PDF
# fonts can draw (given as code points to keep this file ASCII).
CP1252_EXTRA = {0x20ac, 0x201a, 0x192, 0x201e, 0x2026, 0x2020, 0x2021, 0x2c6, 0x2030, 0x160,
                0x2039, 0x152, 0x17d, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x2dc, 0x2122,
                0x161, 0x203a, 0x153, 0x17e, 0x178}

# Helvetica advance widths (per 1000 units) for printable ASCII.
HELV = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556,
        556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611,
        778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
        278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556,
        556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
DATE_FORMATS = {
    "dd/mm/yyyy": "13/12/2026",
    "d mmmm yyyy": "13 December 2026",
    "yyyy-mm-dd": "2026-12-13",
    "dd.mm.yyyy": "13.12.2026",
    "mm/dd/yyyy": "12/13/2026",
}


def utf16_units(text):
    """The UTF-16 code units of text, as JavaScript's charCodeAt sees them."""
    data = text.encode("utf-16-le", "surrogatepass")
    return [data[i] | data[i + 1] << 8 for i in range(0, len(data), 2)]


def win_ansi_ok(text):
    """Can Helvetica, with its standard encoding, show every character?"""
    for c in utf16_units(text):
        if 32 <= c <= 126 or 0xA0 <= c <= 0xFF or c in CP1252_EXTRA:
            continue
        return False
    return True


def helvetica_width(text, size):
    w = 0
    for c in utf16_units(text):
        w += HELV[c - 32] if 32 <= c <= 126 else 556 if c == 0xA3 else 560
    return w * size / 1000


def fit_text_size(text, box):
    """The font size that fits text into a box: as large as the box allows."""
    by_height = box["h"] * 0.78
    w1 = helvetica_width(text or " ", 1)
    return js_round(clamp(min(by_height, (box["w"] - 1) / max(w1, 0.01)), 5, 40), 2)


def format_date(d, fmt):
    dd, mm, y = "%02d" % d.day, "%02d" % d.month, str(d.year)
    if fmt == "d mmmm yyyy":
        return "%d %s %s" % (d.day, MONTHS[d.month - 1], y)
    if fmt == "yyyy-mm-dd":
        return "%s-%s-%s" % (y, mm, dd)
    if fmt == "dd.mm.yyyy":
        return "%s.%s.%s" % (dd, mm, y)
    if fmt == "mm/dd/yyyy":
        return "%s/%s/%s" % (mm, dd, y)
    return "%s/%s/%s" % (dd, mm, y)


def local_iso(d):
    """An ISO 8601 time with the local offset, e.g. 2026-12-13T10:04:00+00:00."""
    d = d.astimezone()
    off = round(d.utcoffset().total_seconds() / 60)
    sign = "+" if off >= 0 else "-"
    off = abs(off)
    return "%04d-%02d-%02dT%02d:%02d:%02d%s%02d:%02d" % (d.year, d.month, d.day, d.hour, d.minute, d.second,
                                                         sign, off // 60, off % 60)


def new_mark(kind, page, box, extra=None):
    mid = "m%d-%s" % (next(_SEQ), "".join(random.choice(_ID_CHARS) for _ in range(4)))
    m = {"id": mid, "kind": kind, "page": page, "x": js_round(box["x"], 2), "y": js_round(box["y"], 2),
         "w": js_round(box["w"], 2), "h": js_round(box["h"], 2)}
    m.update(extra or {})
    return m


def person_of(kit, who):
    """The person a mark belongs to: you (the kit) when who is empty, else someone in kit["others"]."""
    if not who or not kit:
        return kit or {}
    for o in kit.get("others") or []:
        if o["id"] == who:
            return o
    return kit


def mark_text(mark, kit, when):
    """The words a date, name or text mark shows."""
    if mark["kind"] == "date":
        return mark.get("text") or format_date(when, kit.get("dateFormat"))
    if mark["kind"] == "name":
        return mark.get("text") or person_of(kit, mark.get("who")).get("name") or ""
    if mark["kind"] == "text":
        return mark.get("text") or ""
    return ""


def marks_for_spots(spots, role, kit, who=None, strict=False):
    """Marks for every spot that belongs to the chosen role (or to no role). who gives them to
    another person in the kit; strict leaves out places that name no role (those are yours)."""
    marks, person = [], person_of(kit, who)
    for s in spots:
        if s.get("role") and role and s["role"] != role:
            continue
        if strict and s.get("role") != role:
            continue
        if s["kind"] in ("unknown", "tick") or s.get("prefilled") or s.get("skip"):
            continue
        if s["kind"] == "text" and not person.get("position"):
            continue
        extra = {"spot": s["id"]}
        if s.get("parts"):
            extra["parts"] = s["parts"]
        if s["kind"] == "text":
            extra["text"] = person["position"]
        if who:
            extra["who"] = who
        marks.append(new_mark(s["kind"], s["page"], s, extra))
    return marks


def marks_for_people(spots, role, kit, assignments):
    """Marks for you and for everyone given a role: assignments maps a role to a person's id."""
    marks = marks_for_spots(spots, role, kit)
    for r, who in (assignments or {}).items():
        if not who or r == role or person_of(kit, who) is kit:
            continue
        marks += marks_for_spots(spots, r, kit, who=who, strict=True)
    return marks


def initials_every_page(pages, marks, corner, margin=None):
    """Initials in the same corner of every page that has none yet."""
    margin = 28 if margin is None else margin
    out = []
    for i, pg in enumerate(pages):
        if any(m["page"] == i and m["kind"] == "initials" for m in marks):
            continue
        w, h = 46, 19
        x = margin if corner == "bottom-left" else pg["W"] - margin - w
        out.append(new_mark("initials", i, {"x": x, "y": pg["H"] - margin - h, "w": w, "h": h}, {"auto": True}))
    return out


def progress(spots, marks, role):
    """How far through a document the signer is: their spots, and how many are filled."""
    roles = role if isinstance(role, list) else [role]
    mine = [s for s in spots if (not s.get("role") or not roles[0] or s["role"] in roles) and s["kind"] not in ("unknown", "tick")
            and not s.get("prefilled") and not s.get("skip")]
    done = [s for s in mine if any(m["page"] == s["page"] and overlap(m, s) > 0.4 for m in marks)]
    done_ids = {id(s) for s in done}
    return {"needed": len(mine), "done": len(done), "left": len(mine) - len(done),
            "pagesLeft": unique([s["page"] for s in mine if id(s) not in done_ids])}


def date_pieces(mark, kit, when):
    """A date blank split by slashes: day, month and year, each centred between its slashes."""
    dd, mm, yy = "%02d" % when.day, "%02d" % when.month, str(when.year)
    order = [mm, dd, yy] if (kit or {}).get("dateFormat") == "mm/dd/yyyy" else [dd, mm, yy]
    parts = mark["parts"][:3]
    if len(parts) == 2:
        order = [order[0] + "/" + order[1], yy]
    out = []
    for i, q in enumerate(parts):
        x1, x2 = mark["x"] + q[0] * mark["w"], mark["x"] + q[1] * mark["w"]
        t = order[i] if i < len(order) else ""
        if i == len(parts) - 1 and helvetica_width(t, 9) > x2 - x1 + 4:
            t = t[-2:]
        size = js_round(clamp(min(mark["h"] * 0.78, (x2 - x1) / max(helvetica_width(t, 1), 0.01)), 5, 12), 2)
        tw = helvetica_width(t, size)
        out.append({"text": t, "x": x1 + (x2 - x1 - tw) / 2, "size": size,
                    "base": mark["y"] + mark["h"] - max(1.5, (mark["h"] - size * 0.72) / 2) - size * 0.05})
    return out


def _at(p, i):
    return p[i] if i < len(p) else None


def stroke_segments(stroke, base_width=None):
    """Smooth pen points [x, y, t, pressure?] into segments with a width each,
    thinner where the pen moved fast, like a fountain pen."""
    base_width = base_width or 5
    if not stroke:
        return []
    if len(stroke) == 1:
        p = stroke[0]
        return [{"x1": p[0], "y1": p[1], "x2": p[0] + 0.01, "y2": p[1], "w": base_width}]
    pts, n = [], len(stroke)
    for i in range(n - 1):
        p0, p1, p2, p3 = stroke[max(0, i - 1)], stroke[i], stroke[i + 1], stroke[min(n - 1, i + 2)]
        for j in range(4):
            t = j / 4
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            t1, tn = _at(p1, 2) or 0, _at(p2, 2) or 0
            tt = t1 + (tn - t1) * t
            pr1, pr2 = _at(p1, 3), _at(p2, 3)
            pr = pr1 + (pr2 - pr1) * t if pr1 is not None and pr2 is not None else None
            pts.append([x, y, tt, pr])
    last = stroke[-1]
    pts.append([last[0], last[1], _at(last, 2) or 0, _at(last, 3)])
    segs, w_prev = [], base_width
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        dt = max(1, b[2] - a[2])
        if b[3] is not None and b[3] > 0 and b[3] != 0.5:
            target = base_width * (0.45 + b[3] * 0.9)
        else:
            target = base_width * clamp(1.25 - (dist / dt) * 0.18, 0.45, 1.25)
        w_now = w_prev * 0.7 + target * 0.3
        segs.append({"x1": js_round(a[0], 2), "y1": js_round(a[1], 2), "x2": js_round(b[0], 2),
                     "y2": js_round(b[1], 2), "w": js_round(w_now, 3)})
        w_prev = w_now
    return segs


def strokes_bounds(strokes):
    """The box the ink covers: [minX, minY, maxX, maxY]."""
    b = [math.inf, math.inf, -math.inf, -math.inf]
    for s in strokes:
        for p in s:
            b = [min(b[0], p[0]), min(b[1], p[1]), max(b[2], p[0]), max(b[3], p[1])]
    return b if math.isfinite(b[0]) else [0, 0, 1, 1]


def fit_strokes(strokes, box, base_width=None):
    """Segments for drawn ink fitted into a display box, centred, keeping its
    proportions; the pen width scales with the drawing. The bounds come from
    the smoothed curve, which can swing a little past the raw points."""
    segs = [g for s in strokes for g in stroke_segments(s, base_width)]
    if not segs:
        return []
    bb = [min(min(g["x1"], g["x2"]) for g in segs), min(min(g["y1"], g["y2"]) for g in segs),
          max(max(g["x1"], g["x2"]) for g in segs), max(max(g["y1"], g["y2"]) for g in segs)]
    pad0 = (base_width or 5) * 0.8
    sw = bb[2] - bb[0] + 2 * pad0
    sh = bb[3] - bb[1] + 2 * pad0
    k = min(box["w"] / sw, box["h"] / sh)
    ox = box["x"] + (box["w"] - sw * k) / 2 - (bb[0] - pad0) * k
    oy = box["y"] + (box["h"] - sh * k) / 2 - (bb[1] - pad0) * k
    return [{"x1": ox + g["x1"] * k, "y1": oy + g["y1"] * k, "x2": ox + g["x2"] * k,
             "y2": oy + g["y2"] * k, "w": max(0.35, g["w"] * k)} for g in segs]


def fit_box(aspect, box, align=None):
    """The largest box of a given aspect ratio inside box, centred (or left-aligned)."""
    w = box["w"]
    h = w / aspect
    if h > box["h"]:
        h = box["h"]
        w = h * aspect
    x = box["x"] if align == "left" else box["x"] + (box["w"] - w) / 2
    return {"x": x, "y": box["y"] + (box["h"] - h) / 2, "w": w, "h": h}
