"""Putting a code on a poster that already exists, at a corner or an exact spot,
without covering anything up, and proving it reads before keeping the file."""

import io
from dataclasses import dataclass

import numpy as np
import pypdfium2
from PIL import Image, ImageOps, UnidentifiedImageError
from pypdf import PdfReader, PdfWriter as PdfEditor, Transformation
from pypdf.errors import PyPdfError

from .browser import half_up
from .decode import grey_from_rgba, read_picture
from .draw import drawing_image
from .files import CannotOpen
from .pdf import MM, PdfWriter
from .sheets import put_code

CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right", "centre")
# Nearer to the edge than this and a printer may not reach, or a trim may cut.
SAFE_EDGE = 4
CHECK_DPI = 200


class CannotStamp(ValueError):
    """The code cannot go there, with the reason in plain words."""


@dataclass
class Spot:
    """The square the code and its white margin take up, in mm from the top
    left of the page."""
    x: float
    y: float
    side: float


def place(page_w, page_h, side, margin, at=None, x=None, y=None, edge=5):
    """Works out the Spot. x and y are where the code itself starts, as anyone
    would measure it; a corner keeps the white margin `edge` mm in."""
    if x is None:
        free_x, free_y = page_w - side, page_h - side
        spot = Spot({"left": edge, "right": free_x - edge}.get(at.split("-")[-1], free_x / 2),
                    {"top": edge, "bottom": free_y - edge}.get(at.split("-")[0], free_y / 2), side)
    else:
        spot = Spot(x - margin, y - margin, side)
    if min(spot.x, spot.y) < -0.01 or spot.x + side > page_w + 0.01 or spot.y + side > page_h + 0.01:
        raise CannotStamp(f"The code and its white margin need {side:.0f} mm, which does not fit there on a page {page_w:.0f} by {page_h:.0f} mm.")
    return spot


def _cut_out(grey, spot, per_mm, spare=0.0):
    """The part of a picture a Spot covers, with some room round it."""
    edges = (spot.y - spare, spot.y + spot.side + spare, spot.x - spare, spot.x + spot.side + spare)
    top, bottom, left, right = (max(0, half_up(v * per_mm)) for v in edges)
    return grey[top:bottom, left:right]


def _warnings(grey, spot, per_mm, page_w, page_h):
    """What to say about what was there before."""
    out = []
    under = _cut_out(grey, spot, per_mm)
    usual = np.bincount(under.ravel(), minlength=256).argmax()
    if (abs(under.astype(int) - int(usual)) > 32).mean() > 0.002:
        out.append("It covers something already printed there.")
    if min(spot.x, spot.y, page_w - spot.x - spot.side, page_h - spot.y - spot.side) < SAFE_EDGE:
        out.append("It is very near the edge, where a printer may not reach.")
    return out


def _reads(grey, spot, per_mm, text):
    codes = read_picture(_cut_out(grey, spot, per_mm, 3), quick=True).codes
    return any(c.text == text for c in codes)


def _grey_page(book, number):
    return grey_from_rgba(np.asarray(book[number].render(scale=CHECK_DPI / 72).to_pil().convert("RGBA")))


def stamp_pdf(raw, drawing, text, mm, pages=None, **where):
    """Returns the new PDF, the warnings and the pages it does not read on.
    pages counts from 0; None means every page."""
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise CannotOpen("The PDF needs a password. Save a copy without one and try that.")
        editor = PdfEditor(clone_from=reader)
        before = pypdfium2.PdfDocument(raw)
    except (PyPdfError, pypdfium2.PdfiumError, ValueError, KeyError) as e:
        raise e if isinstance(e, CannotOpen) else CannotOpen("The PDF is damaged or cut short.") from None
    chosen = range(len(editor.pages)) if pages is None else pages
    if chosen and max(chosen) >= len(editor.pages):
        raise CannotStamp(f"There is no page {max(chosen) + 1}. The PDF has {len(editor.pages)}.")
    warnings, spots = [], {}
    per_mm = CHECK_DPI / 25.4
    for number in chosen:
        page = editor.pages[number]
        if page.rotation:
            page.transfer_rotation_to_content()
        box = page.cropbox
        w, h = float(box.width) / MM, float(box.height) / MM
        side = mm / drawing.modules * drawing.span
        spot = spots[number] = place(w, h, side, (side - mm) / 2, **where)
        label = f"Page {number + 1}: " if len(editor.pages) > 1 else ""
        warnings += [label + say for say in _warnings(_grey_page(before, number), spot, per_mm, w, h)]
        sheet = PdfWriter({}, "")
        put_code(sheet.add_page(w, h), drawing, spot.x, spot.y, side)
        page.merge_transformed_page(PdfReader(io.BytesIO(sheet.finish())).pages[0], Transformation().translate(float(box.left), float(box.bottom)))
    before.close()
    held = io.BytesIO()
    editor.write(held)
    after = pypdfium2.PdfDocument(held.getvalue())
    unread = [n for n, spot in spots.items() if not _reads(_grey_page(after, n), spot, per_mm, text)]
    after.close()
    return held.getvalue(), warnings, unread


def stamp_picture(raw, drawing, text, mm, ending, dpi=None, **where):
    """Returns the new picture, the warnings, whether it cannot be read, and the
    dots per inch that were taken as its size. ending is the kind of file, such
    as .png."""
    kind = Image.registered_extensions().get(ending.lower())
    if not kind or kind not in Image.SAVE:
        raise CannotStamp("The copy needs a name ending in .png, .jpg or .tif.")
    try:
        source = Image.open(io.BytesIO(raw))
        if getattr(source, "n_frames", 1) > 1:
            raise CannotOpen("This picture has several pages or frames. Save it as a PDF first.")
        said = source.info.get("dpi", (0, 0))[0]
        picture = ImageOps.exif_transpose(source)
        picture.load()
    except UnidentifiedImageError:
        raise CannotOpen("This is not a picture or a PDF.") from None
    except (OSError, SyntaxError):
        raise CannotOpen("The picture is damaged or cut short.") from None
    # Cameras and phones write 72 whatever the picture is, so that says nothing.
    dpi = dpi or (float(said) if said >= 100 else 300)
    per_mm = dpi / 25.4
    picture = picture.convert("RGBA" if picture.has_transparency_data else "RGB")
    w, h = picture.width / per_mm, picture.height / per_mm
    side = mm / drawing.modules * drawing.span
    spot = place(w, h, side, (side - mm) / 2, **where)
    pixels = half_up(side * per_mm)
    if pixels / drawing.span < 2.5:
        raise CannotStamp("The picture has too few dots for a code this small. Make the code bigger or use a sharper picture.")
    warnings = _warnings(grey_from_rgba(np.asarray(picture.convert("RGBA"))), spot, per_mm, w, h)
    stuck_on = drawing_image(drawing, max(4, -(-pixels // drawing.span))).convert("RGB").resize((pixels, pixels), Image.Resampling.LANCZOS)
    picture.paste(stuck_on, (half_up(spot.x * per_mm), half_up(spot.y * per_mm)))
    if kind == "JPEG":
        picture = picture.convert("RGB")
    held = io.BytesIO()
    picture.save(held, kind, dpi=(dpi, dpi), **({"quality": 95} if kind in ("JPEG", "WEBP") else {}))
    after = Image.open(io.BytesIO(held.getvalue())).convert("RGBA")
    return held.getvalue(), warnings, not _reads(grey_from_rgba(np.asarray(after)), spot, per_mm, text), dpi
