"""The signing kit: a person's signature, initials and details, saved as JSON.

validate_kit and initials_of are ports of the app's functions. load_kit reads
a kit file for signing and keeps one thing validate_kit drops: the picture
(`png`) a typed signature may carry, which is how the companion can use a
typed signature without the app's handwriting fonts.
"""
import base64
import io
import json
import math
import re

from PIL import Image

from .common import JS_SPACE_CHARS, UserError, clamp, js_number, js_slice, js_string, js_trim
from .marks import DATE_FORMATS
from .templates import valid_templates

HEX_COLOUR = re.compile(r"#[0-9a-fA-F]{6}")
PNG_URL = re.compile(r"data:image/png;base64,")
DEFAULT_INK = "#1f2f9e"
_MISSING = object()


def _truthy(v):
    """JavaScript truthiness for JSON values."""
    if isinstance(v, float) and v != v:
        return False
    return isinstance(v, (list, dict)) or v not in (None, False, 0, "")


def _number(d, key):
    """Number(d[key]), where a missing key is undefined and so NaN."""
    return js_number(d[key]) if key in d else math.nan


def valid_art(a, label, problems):
    if not _truthy(a):
        return None
    a = a if isinstance(a, dict) else {}
    kind = a.get("type", _MISSING)
    if kind == "drawn":
        raw = a.get("strokes")
        if not isinstance(raw, list) or not raw:
            problems.append(label + " has no strokes.")
            return None
        strokes = []
        for s in raw:
            if not isinstance(s, list):
                continue
            pts = [[js_number(v) for v in p[:4]] for p in s
                   if isinstance(p, list) and len(p) >= 2 and math.isfinite(js_number(p[0]))
                   and math.isfinite(js_number(p[1]))]
            if pts:
                strokes.append(pts)
        if not strokes:
            problems.append(label + " has no usable points.")
            return None
        width = _number(a, "width")
        return {"type": "drawn", "strokes": strokes, "width": clamp(width, 1, 20) if math.isfinite(width) else 5}
    if kind == "typed":
        if not _truthy(a.get("text")):
            problems.append(label + " is typed but has no text.")
            return None
        font = a.get("font")
        typed = {"type": "typed", "text": js_slice(js_string(a["text"]), 80),
                 "font": font if _truthy(font) else "flowing"}
        png = a.get("png")
        if PNG_URL.match(js_string(png) if _truthy(png) else ""):
            w, h = _number(a, "w"), _number(a, "h")
            typed.update({"png": png, "w": w if _truthy(w) else 0, "h": h if _truthy(h) else 0})
        return typed
    if kind == "image":
        png = a.get("png")
        if not PNG_URL.match(js_string(png) if _truthy(png) else ""):
            problems.append(label + " should be a PNG picture.")
            return None
        w, h = _number(a, "w"), _number(a, "h")
        source = a.get("source")
        return {"type": "image", "png": png, "w": w if _truthy(w) else 0, "h": h if _truthy(h) else 0,
                "source": source if _truthy(source) else "photo"}
    problems.append("%s is of an unknown type (%s)." % (label, "undefined" if kind is _MISSING else js_string(kind)))
    return None


def validate_kit(obj):
    """Check a kit read from JSON: {kit, problems}. kit is None if it is not a kit at all."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return {"kit": None, "problems": ["This is not a signing kit file."]}
    problems = []
    src = obj if isinstance(obj, dict) else {}
    if src.get("format") != "dotted-line-kit":
        problems.append("The file does not say it is a Dotted line signing kit; reading it anyway.")

    def text(key, n):
        v = src.get(key)
        return js_slice(js_string(v), n) if _truthy(v) else ""
    date_format = src.get("dateFormat")
    ink = src.get("ink")
    kit = {
        "format": "dotted-line-kit", "version": 1,
        "name": text("name", 120),
        "initials": text("initials", 8),
        "position": text("position", 120),
        "dateFormat": date_format if isinstance(date_format, str) and date_format in DATE_FORMATS else "dd/mm/yyyy",
        "ink": ink if isinstance(ink, str) and HEX_COLOUR.fullmatch(ink) else DEFAULT_INK,
        "signature": valid_art(src.get("signature"), "The signature", problems),
        "initialsMark": valid_art(src.get("initialsMark"), "The initials", problems),
        "templates": valid_templates(src.get("templates"), problems),
        "others": valid_others(src.get("others"), problems),
    }
    if not kit["signature"]:
        problems.append("There is no signature in this kit yet.")
    if not kit["initials"] and kit["name"]:
        kit["initials"] = initials_of(kit["name"])
    return {"kit": kit, "problems": problems}


def valid_others(items, problems):
    """Other people who sign on the same device, each with a name and their own marks."""
    out, ids = [], set()
    for i, o in enumerate((items if isinstance(items, list) else [])[:12]):
        if not isinstance(o, dict) or not js_trim(js_string(o.get("name") or "")):
            problems.append("Someone in the kit has no name and was left out.")
            continue
        pid = js_slice(js_string(o.get("id") or "p%d" % (i + 1)), 40)
        while pid in ids:
            pid += "+"
        ids.add(pid)
        name = js_slice(js_trim(js_string(o["name"])), 120)
        out.append({"id": pid, "name": name, "initials": js_slice(js_string(o.get("initials") or initials_of(name)), 8),
                    "position": js_slice(js_string(o.get("position") or ""), 120),
                    "signature": valid_art(o.get("signature"), name + "\u2019s signature", problems),
                    "initialsMark": valid_art(o.get("initialsMark"), name + "\u2019s initials", problems)})
    return out


def initials_of(name):
    parts = [p for p in re.split("[" + JS_SPACE_CHARS + "-]+", js_string(name) if _truthy(name) else "") if p]
    return js_slice("".join(p[:1].upper() for p in parts), 4)


def hex_to_rgb(hex_colour):
    """'#1f2f9e' -> (31, 47, 158)."""
    n = int(str(hex_colour or DEFAULT_INK)[1:], 16)
    return (n >> 16 & 255, n >> 8 & 255, n & 255)


def load_kit(path):
    """Read and check a kit file for signing. Returns (kit, problems)."""
    try:
        with open(path, "rb") as f:
            obj = json.loads(f.read().decode("utf-8-sig"))
    except FileNotFoundError:
        raise UserError("The kit file %s does not exist." % path)
    except (OSError, UnicodeDecodeError, ValueError):
        raise UserError("%s is not a signing kit: it could not be read as JSON." % path)
    res = validate_kit(obj)
    kit = res["kit"]
    if kit is None:
        raise UserError(res["problems"][0])
    sig = kit["signature"]
    if not sig:
        raise UserError("This kit has no signature yet. Make one in the browser app (draw it, type it or "
                        "use a photo) and save the kit again.")
    if sig["type"] == "typed" and "png" not in sig:
        raise UserError("This kit's signature is typed, and the companion cannot draw the app's handwriting "
                        "fonts. Save the kit again from the browser app (it then includes a picture of the "
                        "typed signature), or use a drawn signature or one made from a photo "
                        "(see kit-from-photo).")
    return kit, res["problems"]


def png_from_data_url(url):
    data = re.sub(r"[^A-Za-z0-9+/]", "", re.sub(r"^data:[^,]*,", "", url))
    data += "=" * (-len(data) % 4)
    return base64.b64decode(data)


def data_url_from_png(png_bytes):
    return "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")


def tinted_picture(png_url, ink):
    """The picture in the ink colour, keeping only its shape (its alpha),
    as the app does before drawing a photo or typed signature."""
    try:
        img = Image.open(io.BytesIO(png_from_data_url(png_url)))
        img.load()
    except (OSError, ValueError):
        raise UserError("A picture in the kit could not be read. Save the kit again from the browser app.")
    alpha = img.convert("RGBA").getchannel("A")
    out = Image.new("RGBA", img.size, hex_to_rgb(ink) + (255,))
    out.putalpha(alpha)
    return out
