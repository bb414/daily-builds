"""Lifting the ink off a phone photo of a signature.

lift_ink is a port of liftInk in src/model.js with the same arithmetic
(luminance stored as 32-bit floats, a 64-bit summed-area table for the local
paper brightness, JavaScript rounding), so given the same pixels it makes
the same alpha mask, pixel for pixel. load_photo turns the photo upright
from its EXIF tag and scales it to at most 1400 pixels a side, as the app
does before lifting.
"""
import io
from array import array

from PIL import Image, ImageOps, UnidentifiedImageError

from .common import UserError, js_round
from .kit import data_url_from_png, hex_to_rgb

MAX_SIDE = 1400


def lift_ink(rgba, w, h, strength=0.5, speck=None):
    """rgba: bytes-like, 4 per pixel. Returns {found, w, h, alpha, crop, blobs,
    specks, coverage}, with the paper removed, specks dropped and the ink
    cropped tight."""
    strength = 0.5 if strength is None else strength
    n = w * h
    lum = array("f", (0.299 * rgba[i * 4] + 0.587 * rgba[i * 4 + 1] + 0.114 * rgba[i * 4 + 2] for i in range(n)))
    # Local paper brightness from a wide box blur, so shadows and uneven
    # light do not turn into ink.
    r = max(8, int(js_round(min(w, h) / 12)))
    stride = w + 1
    sat = array("d", bytes(8 * stride * (h + 1)))
    for y in range(h):
        row_sum = 0.0
        above, here, base = y * stride, (y + 1) * stride, y * w
        for x in range(w):
            row_sum += lum[base + x]
            sat[here + x + 1] = sat[above + x + 1] + row_sum
    alpha = bytearray(n)
    drop, soft = 0.10 + strength * 0.22, 0.08
    for y in range(h):
        ya, yb = max(0, y - r), min(h, y + r + 1)
        top, bottom = ya * stride, yb * stride
        for x in range(w):
            xa, xb = max(0, x - r), min(w, x + r + 1)
            area = (yb - ya) * (xb - xa)
            mean = (sat[bottom + xb] - sat[top + xb] - sat[bottom + xa] + sat[top + xa]) / area
            depth = 1 - lum[y * w + x] / max(mean, 1)        # 0 = paper, 1 = black
            a = (depth - drop) / soft
            if a > 0:
                alpha[y * w + x] = 255 if a >= 1 else int(js_round(a * 255))
    # Drop specks: small connected blobs of ink.
    min_area = max(6, int(js_round(n * (0.00004 if speck is None else speck))))
    seen = bytearray(n)
    kept = removed = 0
    for i in range(n):
        if not alpha[i] or seen[i]:
            continue
        stack, comp = [i], []
        seen[i] = 1
        while stack:
            p = stack.pop()
            comp.append(p)
            px, py = p % w, p // w
            for qy in (py - 1, py, py + 1):
                if qy < 0 or qy >= h:
                    continue
                for qx in (px - 1, px, px + 1):
                    if qx < 0 or qx >= w:
                        continue
                    q = qy * w + qx
                    if alpha[q] and not seen[q]:
                        seen[q] = 1
                        stack.append(q)
        if len(comp) < min_area:
            for c in comp:
                alpha[c] = 0
            removed += 1
        else:
            kept += 1
    # Crop to the ink with a small margin.
    min_x, min_y, max_x, max_y = w, h, -1, -1
    for y in range(h):
        row = alpha[y * w:(y + 1) * w]
        xs = [x for x, v in enumerate(row) if v > 60]
        if xs:
            min_x, max_x = min(min_x, xs[0]), max(max_x, xs[-1])
            min_y, max_y = min(min_y, y), y
    if max_x < 0:
        return {"found": False, "w": 0, "h": 0, "alpha": bytes(), "blobs": 0, "specks": removed, "coverage": 0}
    m = int(js_round(max(max_x - min_x, max_y - min_y) * 0.03)) + 2
    min_x, min_y = max(0, min_x - m), max(0, min_y - m)
    max_x, max_y = min(w - 1, max_x + m), min(h - 1, max_y + m)
    cw, ch = max_x - min_x + 1, max_y - min_y + 1
    out = bytearray()
    for y in range(min_y, min_y + ch):
        out += alpha[y * w + min_x:y * w + min_x + cw]
    ink_px = sum(1 for v in out if v > 127)
    return {"found": True, "w": cw, "h": ch, "alpha": bytes(out), "crop": [min_x, min_y, cw, ch], "blobs": kept,
            "specks": removed, "coverage": js_round(ink_px / (cw * ch), 4)}


def ink_warnings(res, src_w, src_h):
    """Plain-English checks on a lifted signature, so a bad photo is caught."""
    if not res["found"]:
        return ["No ink was found. Try a photo with the signature filling more of the frame, "
                "or raise the ink strength."]
    out = []
    if res["coverage"] > 0.35:
        out.append("A lot of the picture counted as ink, so shadows or paper texture may have come through. "
                   "Lower the ink strength or crop closer.")
    if res["blobs"] > 60:
        out.append("The ink is in many separate pieces; the photo may be grainy. Try lowering the ink strength.")
    if res["w"] < 120 or res["h"] < 30:
        out.append("The signature is small in this photo (%d by %d pixels), so it may look soft when printed. "
                   "A closer photo will be sharper." % (res["w"], res["h"]))
    crop = res.get("crop")
    if crop and crop[2] > src_w * 0.97 and crop[3] > src_h * 0.97:
        out.append("The ink reaches every edge of the photo, which usually means the edges of the paper "
                   "or a shadow were picked up.")
    return out


def load_photo(path):
    """The photo upright (from its EXIF tag) and at most 1400 pixels a side, as RGBA.
    Returns (image, how it was stored: an EXIF orientation number)."""
    try:
        img = Image.open(path)
        orientation = img.getexif().get(0x0112, 1)
        img = ImageOps.exif_transpose(img)
    except FileNotFoundError:
        raise UserError("The photo %s does not exist." % path)
    except (OSError, UnidentifiedImageError):
        raise UserError("%s is not a photo the companion can read (JPEG, PNG or WebP)." % path)
    k = min(1, MAX_SIDE / max(img.width, img.height))
    size = (int(js_round(img.width * k)), int(js_round(img.height * k)))
    img = img.convert("RGBA")
    if size != img.size:
        img = img.resize(size, Image.LANCZOS)
    return img, orientation


def ink_picture(res, ink):
    """The lifted ink as a PNG data URL in the ink colour."""
    img = Image.new("RGBA", (res["w"], res["h"]), hex_to_rgb(ink) + (255,))
    img.putalpha(Image.frombytes("L", (res["w"], res["h"]), res["alpha"]))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return data_url_from_png(buf.getvalue())


def art_from_photo(path, strength, ink):
    """Lift a photo's ink. Returns (art or None, warnings, notes about the photo)."""
    img, orientation = load_photo(path)
    res = lift_ink(img.tobytes(), img.width, img.height, strength)
    warnings = ink_warnings(res, img.width, img.height)
    notes = ["The photo was stored on its side or upside down (EXIF orientation %d), so it was turned "
             "upright first." % orientation] if orientation not in (1, None) else []
    if not res["found"]:
        return None, warnings, notes
    art = {"type": "image", "png": ink_picture(res, ink), "w": res["w"], "h": res["h"], "source": "photo"}
    return art, warnings, notes
