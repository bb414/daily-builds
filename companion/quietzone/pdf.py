"""A small PDF writer: exact millimetres, shapes as real outlines, and the
typeface embedded so labels print the same everywhere."""

import struct
import zlib
from functools import cache
from pathlib import Path
from unicodedata import east_asian_width

import numpy as np

from .browser import half_up, number_text
from .draw import rgb_of

FONT_FOLDER = Path(__file__).resolve().parents[2] / "vendor" / "fonts"
MM = 72 / 25.4


class Font:
    """Just enough of a TrueType font to measure and place its letters."""

    def __init__(self, raw):
        self.raw = raw

        def u16(at, n=1):
            return struct.unpack_from(f">{n}H", raw, at)

        tables = {raw[12 + i * 16:16 + i * 16]: struct.unpack_from(">I", raw, 20 + i * 16)[0] for i in range(u16(4)[0])}
        head, hhea, hmtx, cmap = (tables[name] for name in (b"head", b"hhea", b"hmtx", b"cmap"))
        self.em, = u16(head + 18)
        self.box = struct.unpack_from(">4h", raw, head + 36)
        self.ascent, self.descent = struct.unpack_from(">2h", raw, hhea + 4)
        measured, = u16(hhea + 34)
        glyphs, = u16(tables[b"maxp"] + 4)
        self.widths = [u16(hmtx + min(g, measured - 1) * 4)[0] for g in range(glyphs)]
        self.map = {}
        for i in range(u16(cmap + 2)[0]):
            sub = cmap + struct.unpack_from(">I", raw, cmap + 8 + i * 8)[0]
            if u16(sub)[0] != 4:
                continue
            n = u16(sub + 6)[0] // 2
            ends, starts, deltas, offsets = (u16(sub + 14 + pad + n * 2 * k, n) for k, pad in ((0, 0), (1, 2), (2, 2), (3, 2)))
            for s in range(n):
                at = sub + 16 + n * 6 + s * 2 + offsets[s]
                for c in range(starts[s], min(ends[s] + 1, 0xFFFF)):
                    g = u16(at + (c - starts[s]) * 2)[0] if offsets[s] else c
                    if g or not offsets[s]:
                        self.map[c] = g + deltas[s] & 0xFFFF

    def has(self, text):
        return all(ord(ch) in self.map for ch in text)

    def measure(self, text, size):
        """Width in the units of size. Letters the font lacks are drawn another
        way, so are given the room they usually take."""
        total = 0
        for ch in text:
            g = self.map.get(ord(ch))
            total += self.widths[g] if g is not None else self.em * (1 if east_asian_width(ch) in "WF" else 0.6)
        return total / self.em * size


@cache
def load_fonts():
    """The two weights used in print, as {500: Font, 700: Font}."""
    out = {}
    for weight in (500, 700):
        path = FONT_FOLDER / f"Jost-{weight}.ttf"
        if not path.is_file():
            raise FileNotFoundError(f"The typeface for printing is missing. Put it back at {path}, or copy the whole project again.")
        out[weight] = Font(path.read_bytes())
    return out


def _numbers(*values):
    return " ".join(number_text(half_up(v * 10000) / 10000) for v in values)


def _colour(colour):
    return _numbers(*(v / 255 for v in rgb_of(colour)))


def _hex(text):
    return "<feff" + text.encode("utf-16-be").hex() + ">"


class Page:
    """One page, measured in millimetres from the top left."""

    def __init__(self, book, w, h):
        self.book, self.w, self.h = book, w, h
        self.ops = [f"q {_numbers(MM, 0, 0, -MM, 0, h * MM)} cm"]
        self.images = {}

    def rect(self, x, y, w, h, fill):
        self.ops.append(f"{_colour(fill)} rg {_numbers(x, y, w, h)} re f")

    def line(self, x1, y1, x2, y2, colour, dash=False):
        pattern = "[1.5 1.5] 0 d " if dash else ""
        self.ops.append(f"q {_colour(colour)} RG 0.15 w {pattern}{_numbers(x1, y1)} m {_numbers(x2, y2)} l S Q")

    def path(self, cmds, fill, x, y, scale, turned=False):
        k = -scale if turned else scale
        self.ops.append(f"q {_numbers(k, 0, 0, k, x, y)} cm {_colour(fill)} rg")
        self.ops += [f"{_numbers(*c[1:])} {dict(M='m', L='l', C='c', Z='h')[c[0]]}" for c in cmds]
        self.ops.append("f* Q")

    def text(self, weight, size, text, x, y, fill, turned=False):
        glyphs = [(self.book.fonts[weight].map.get(ord(ch), 0), ch) for ch in text]
        self.book.used.setdefault(weight, {}).update(glyphs)
        s = -1 if turned else 1
        letters = "".join(f"{g:04x}" for g, _ in glyphs)
        self.ops.append(f"BT {_colour(fill)} rg /F{weight} {_numbers(size)} Tf {_numbers(s, 0, 0, -s, x, y)} Tm <{letters}> Tj ET")

    def image(self, key, picture, x, y, w, h, turned=False):
        """picture is a Pillow image; the same key is stored only once."""
        name = self.book.image_name(key, picture)
        self.images[name] = key
        s = -1 if turned else 1
        self.ops.append(f"q {_numbers(w * s, 0, 0, -h * s, x, y + h * s)} cm /{name} Do Q")


class PdfWriter:
    """Collects pages, then writes them and everything they use in one go."""

    def __init__(self, fonts, title="QR code"):
        self.fonts, self.title = fonts, title
        self.used = {}
        self.pages = []
        self._images = {}
        self._objects = []

    def add_page(self, w, h):
        self.pages.append(Page(self, w, h))
        return self.pages[-1]

    def image_name(self, key, picture):
        return self._images.setdefault(key, (f"I{len(self._images)}", picture))[0]

    def _object(self, body):
        self._objects.append(body if isinstance(body, bytes) else body.encode("latin-1"))
        return len(self._objects)

    def _stream(self, about, raw):
        packed = zlib.compress(raw, 9)
        return self._object(f"<<{about}/Filter/FlateDecode/Length {len(packed)}>>stream\n".encode() + packed + b"\nendstream")

    def _font(self, weight):
        f = self.fonts[weight]
        k = 1000 / f.em
        name = "/QZ" + ("BOLD" if weight == 700 else "BODY") + "+Jost"
        file = self._stream(f"/Length1 {len(f.raw)}", f.raw)
        box = " ".join(str(half_up(v * k)) for v in f.box)
        about = self._object(
            f"<</Type/FontDescriptor/FontName{name}/Flags 32/FontBBox[{box}]/ItalicAngle 0/Ascent {half_up(f.ascent * k)}"
            f"/Descent {half_up(f.descent * k)}/CapHeight 700/StemV 90/FontFile2 {file} 0 R>>")
        glyphs = sorted(self.used[weight].items())
        widths = "".join(f"{g}[{half_up(f.widths[g] * k)}]" for g, _ in glyphs)
        letters = self._object(
            f"<</Type/Font/Subtype/CIDFontType2/BaseFont{name}/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
            f"/FontDescriptor {about} 0 R/CIDToGIDMap/Identity/W[{widths}]>>")
        chunks = []
        for i in range(0, len(glyphs), 100):
            part = glyphs[i:i + 100]
            lines = "\n".join(f"<{g:04x}><{ch.encode('utf-16-be').hex()}>" for g, ch in part)
            chunks.append(f"{len(part)} beginbfchar\n{lines}\nendbfchar")
        # So that the words on the page can still be searched and copied.
        back = self._stream("", (
            "/CIDInit/ProcSet findresource begin 12 dict begin begincmap/CMapType 2 def/CMapName/QZ def 1 begincodespacerange"
            "<0000><ffff>endcodespacerange\n" + "\n".join(chunks) + "\nendcmap end end").encode())
        return self._object(f"<</Type/Font/Subtype/Type0/BaseFont{name}/Encoding/Identity-H/DescendantFonts[{letters} 0 R]/ToUnicode {back} 0 R>>")

    def _picture(self, picture):
        rgba = np.asarray(picture.convert("RGBA"))
        size = f"/Type/XObject/Subtype/Image/Width {picture.width}/Height {picture.height}/BitsPerComponent 8"
        mask = self._stream(size + "/ColorSpace/DeviceGray", rgba[..., 3].tobytes())
        return self._stream(f"{size}/ColorSpace/DeviceRGB/SMask {mask} 0 R", rgba[..., :3].tobytes())

    def finish(self):
        """The whole file as bytes."""
        fonts = "".join(f"/F{weight} {self._font(weight)} 0 R" for weight in self.used)
        pictures = {name: self._picture(picture) for name, picture in self._images.values()}
        tree = len(self._objects) + len(self.pages) * 2 + 1
        kids = []
        for p in self.pages:
            body = self._stream("", "\n".join([*p.ops, "Q"]).encode())
            images = "".join(f"/{name} {pictures[name]} 0 R" for name in p.images)
            kids.append(self._object(
                f"<</Type/Page/Parent {tree} 0 R/MediaBox[0 0 {_numbers(p.w * MM, p.h * MM)}]/Contents {body} 0 R"
                f"/Resources<</Font<<{fonts}>>/XObject<<{images}>>>>>>"))
        self._object(f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(f'{k} 0 R' for k in kids)}]>>")
        # Printing at actual size matters for labels, so say so in the file.
        root = self._object(f"<</Type/Catalog/Pages {tree} 0 R/ViewerPreferences<</PrintScaling/None>>>>")
        info = self._object(f"<</Title {_hex(self.title)}/Producer {_hex('Quiet zone')}>>")
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        starts = []
        for i, body in enumerate(self._objects, 1):
            starts.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (i, body)
        size = len(starts) + 1
        end = len(out)
        out += f"xref\n0 {size}\n0000000000 65535 f \n".encode() + b"".join(b"%010d 00000 n \n" % s for s in starts)
        out += f"trailer<</Size {size}/Root {root} 0 R/Info {info} 0 R>>\nstartxref\n{end}\n%%EOF\n".encode()
        return bytes(out)
