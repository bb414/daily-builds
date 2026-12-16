"""Opening whatever people have: photos the right way up, PDFs page by page with
their true size, scans with several pages, and the pictures inside documents."""

import io
import math
import re
import warnings
import zipfile
import zlib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import numpy as np
import pypdfium2
from PIL import Image, ImageOps, UnidentifiedImageError

from .decode import grey_from_rgba, read_picture
from .draw import coverage, logo_picture, rgb_of

PICTURES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff", ".webp", ".jfif", ".ppm", ".pgm"}
BUNDLES = {".zip", ".docx", ".pptx", ".odt", ".odp"}
OPENABLE = PICTURES | BUNDLES | {".pdf", ".svg"}
# Enough to read a small label from a full page, without choking on a poster.
PRINT_DPI = 300
MOST_PIXELS = 24_000_000
MOST_FRAMES = 200
MOST_BYTES = 300_000_000


class CannotOpen(ValueError):
    """The file cannot be looked at, with the reason in plain words."""


@dataclass
class Picture:
    """where says which page or part of the file it is, in words. mm_per_pixel
    is known only where the file says how big it prints. moving marks the
    frames of an animation, which mostly repeat one another."""
    where: str
    image: Image.Image
    mm_per_pixel: float | None = None
    moving: bool = False

    @cached_property
    def grey(self):
        if self.image.mode.startswith(("I", "F")):
            deep = np.asarray(self.image, float)
            return np.clip(deep * (255 / 65535 if deep.max() > 255 else 1), 0, 255).astype(np.uint8)
        return grey_from_rgba(np.asarray(self.image.convert("RGBA")))

    def read(self):
        return read_picture(self.grey)


def open_pictures(path):
    """Yields every Picture in a file. Raises CannotOpen."""
    path = Path(path)
    if not path.is_file():
        raise CannotOpen("There is no such file.")
    if not path.stat().st_size:
        raise CannotOpen("The file is empty.")
    yield from pictures_in(path.read_bytes(), path.name)


def pictures_in(raw, name):
    """The same for a file already in hand, whatever its name claims it is."""
    if b"%PDF" in raw[:1024]:
        yield from _pdf_pages(raw)
    elif raw.startswith(b"PK"):
        yield from _inside_bundle(raw)
    elif re.match(rb"\s*(<\?xml[^>]*>\s*)?(<!--.*?-->\s*)*<svg\b", raw[:2000], re.S):
        yield _own_svg(raw.decode("utf-8", "replace"))
    else:
        yield from _frames(raw, name)


def _frames(raw, name):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            picture = Image.open(io.BytesIO(raw))
            count = getattr(picture, "n_frames", 1)
            paged = picture.format == "TIFF"
            for i in range(min(count, MOST_FRAMES)):
                picture.seek(i)
                frame = ImageOps.exif_transpose(picture)
                frame.load()
                over = math.sqrt(frame.width * frame.height / MOST_PIXELS)
                if over > 1.3:
                    frame = frame.convert("RGBA").resize((round(frame.width / over), round(frame.height / over)), Image.Resampling.BOX)
                where = "" if count == 1 else f"page {i + 1}" if paged else f"frame {i + 1}"
                yield Picture(where, frame, moving=count > 1 and not paged)
    except Image.DecompressionBombError:
        raise CannotOpen("The picture is far too large to open.") from None
    except UnidentifiedImageError:
        if re.search(r"\.(heic|heif|avif)\Z", name, re.I):
            raise CannotOpen("This kind of phone photo cannot be opened here. Save or share it as a JPEG first.") from None
        raise CannotOpen("This is not a picture or a PDF.") from None
    except (OSError, SyntaxError, ValueError, EOFError):
        raise CannotOpen("The picture is damaged or cut short.") from None


def _pdf_pages(raw):
    try:
        book = pypdfium2.PdfDocument(raw)
    except pypdfium2.PdfiumError as e:
        locked = "password" in str(e).lower()
        raise CannotOpen("The PDF needs a password. Save a copy without one and try that." if locked
                         else "The PDF is damaged or cut short.") from None
    try:
        for i, page in enumerate(book):
            w, h = page.get_size()
            dpi = min(PRINT_DPI, 72 * math.sqrt(MOST_PIXELS / max(1, w * h)))
            picture = page.render(scale=dpi / 72).to_pil()
            yield Picture(f"page {i + 1}" if len(book) > 1 else "", picture, 25.4 / dpi)
    except pypdfium2.PdfiumError:
        raise CannotOpen("Part of the PDF is damaged and could not be drawn.") from None
    finally:
        book.close()


def _inside_bundle(raw):
    try:
        bundle = zipfile.ZipFile(io.BytesIO(raw))
        for part in bundle.infolist():
            name = part.filename.rsplit("/", 1)[-1]
            if Path(name).suffix.lower() not in PICTURES | {".pdf"} or name.startswith("._") or part.file_size > MOST_BYTES:
                continue
            for picture in pictures_in(bundle.read(part), name):
                picture.where = f"{name} {picture.where}".strip()
                yield picture
    except RuntimeError:
        raise CannotOpen("The file is protected with a password.") from None
    except (zipfile.BadZipFile, zlib.error, EOFError):
        raise CannotOpen("The file is damaged or cut short.") from None


def _own_svg(text):
    """Draws the plain SVGs that Quiet zone makes. Others need exporting first."""
    box = re.search(r'viewBox="0 0 ([0-9]+) ([0-9]+)"', text)
    shape = re.findall(r'<path fill="([^"]+)" fill-rule="evenodd" d="([MLCZ0-9. -]+)"/>', text)
    if not box or len(shape) != 1 or "<g" in text:
        raise CannotOpen("Only SVGs made by Quiet zone can be opened here. Export this one as a PDF or a PNG first.")
    span, (ink, path), scale = int(box[1]), shape[0], 12
    cmds = [(c, *map(float, numbers.split())) for c, numbers in re.findall("([MLCZ])([^MLCZ]*)", path)]
    paper = re.search(r'<rect [^>]*fill="([^"]+)"', text)
    image = Image.new("RGB", (span * scale,) * 2, rgb_of(paper[1] if paper else "#ffffff"))
    image.paste(rgb_of(ink), mask=Image.fromarray(np.uint8(np.round(coverage(cmds, span, scale) * 255))))
    logo = re.search('<image x="([0-9.]+)" y="([0-9.]+)" width="([0-9.]+)" height="([0-9.]+)" href="(data:[^"]+)"', text)
    if logo:
        x, y, w, h = (round(float(v) * scale) for v in logo.groups()[:4])
        stuck_on = logo_picture(logo[5]).resize((max(1, w), max(1, h)))
        image.paste(stuck_on, (x, y), stuck_on)
    wide = re.search(r'<svg [^>]*width="([0-9.]+)mm"', text)
    return Picture("", image, float(wide[1]) / (span * scale) if wide else None)
