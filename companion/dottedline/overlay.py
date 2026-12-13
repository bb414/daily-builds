"""A small PDF writer for the marks: one overlay page per signed page.

Each overlay page has the same boxes and /Rotate as the page it will be laid
over, and its content is drawn in that page's user space, converted from
display space with display_to_user. So the overlay can be read back with
pypdf and its content stream attached to the real page unchanged. Drawn
ink becomes stroked paths with round caps in the kit's ink; photo and typed
pictures become image XObjects with an SMask for their alpha; dates, names
and other words are Helvetica text in WinAnsi, or a picture of the text
(drawn with Pillow) when Helvetica cannot show it.

The overlay can also hold appearance streams for form fields, so a mark
on a text field becomes that field's own appearance rather than being
hidden under the field's background.
"""
import math
import zlib

from PIL import Image, ImageDraw, ImageFont

from .common import js_round
from .geometry import QUARTER, display_to_user, image_placement, page_geom, text_placement
from .kit import hex_to_rgb, initials_of, tinted_picture
from .marks import date_pieces, fit_box, fit_strokes, fit_text_size, helvetica_width, mark_text, person_of, win_ansi_ok

# Fonts Pillow looks for when drawing text Helvetica cannot show.
TEXT_FONTS = ["DejaVuSans.ttf", "LiberationSans-Regular.ttf", "Arial Unicode.ttf", "arial.ttf",
              "NotoSans-Regular.ttf", "Helvetica.ttc"]
RECORD_GREY = "#1a1a1f"


def num(v):
    """A number as PDF content wants it: no exponent, no trailing zeros."""
    s = ("%.4f" % v).rstrip("0").rstrip(".")
    return "0" if s in ("-0", "", "-") else s


def pdf_text(text):
    """A literal string in WinAnsi (cp1252), escaped for a content stream."""
    out = []
    for b in text.encode("cp1252"):
        if b in b"()\\":
            out.append("\\" + chr(b))
        elif 32 <= b <= 126:
            out.append(chr(b))
        else:
            out.append("\\%03o" % b)
    return "(" + "".join(out) + ")"


def rgb01(hex_colour):
    return tuple(c / 255 for c in hex_to_rgb(hex_colour))


class Drawing:
    """Content for one overlay page (or one field appearance), in display space."""

    def __init__(self, doc, g, shift=(0.0, 0.0), taken=()):
        self.doc, self.g, self.shift = doc, g, shift
        self.taken = set(taken)
        self.ops, self.fonts, self.xobjects = [], {}, {}

    def _user(self, dx, dy):
        p = display_to_user(dx, dy, self.g)
        return p[0] - self.shift[0], p[1] - self.shift[1]

    def _name(self, prefix, table, num_ref):
        for name, ref in table.items():
            if ref == num_ref:
                return name
        k = 1
        while "/%s%d" % (prefix, k) in self.taken or "/%s%d" % (prefix, k) in table:
            k += 1
        name = "/%s%d" % (prefix, k)
        table[name] = num_ref
        return name

    def segments(self, segs, ink):
        """Pen segments as stroked paths; neighbouring segments of the same
        width join into one path, as the app draws them."""
        r, g, b = rgb01(ink)
        ops = ["q", "%s %s %s RG" % (num(r), num(g), num(b)), "1 J", "1 j"]
        cur = None
        for sg in segs:
            w = max(0.1, js_round(sg["w"], 1))
            a, z = self._user(sg["x1"], sg["y1"]), self._user(sg["x2"], sg["y2"])
            joined = cur and cur[0] == w and abs(cur[1] - a[0]) < 0.02 and abs(cur[2] - a[1]) < 0.02
            if not joined:
                if cur:
                    ops.append("S")
                ops += ["%s w" % num(w), "%s %s m" % (num(js_round(a[0], 2)), num(js_round(a[1], 2)))]
            ops.append("%s %s l" % (num(js_round(z[0], 2)), num(js_round(z[1], 2))))
            cur = (w, z[0], z[1])
        if cur:
            ops.append("S")
        self.ops += ops + ["Q"]

    def picture(self, image_ref, box):
        """Draw an image object filling a display box, upright on the page."""
        p = image_placement(box, self.g)
        cos, sin = QUARTER[p["rotate"]]
        x, y = p["x"] - self.shift[0], p["y"] - self.shift[1]
        w, h = p["width"], p["height"]
        name = self._name("DLImg", self.xobjects, image_ref)
        matrix = " ".join(num(v) for v in (w * cos, w * sin, -h * sin, h * cos, x, y))
        self.ops.append("q %s cm %s Do Q" % (matrix, name))

    def text(self, text, dx, baseline, size, colour, font="Helvetica"):
        """Helvetica (or Helvetica-Bold, Courier) text starting at a display point."""
        t = text_placement(dx, baseline, self.g)
        cos, sin = QUARTER[t["rotate"]]
        name = self._name("DLFont", self.fonts, self.doc.font(font))
        r, g, b = rgb01(colour)
        self.ops.append("BT %s %s Tf %s %s %s rg %s %s %s %s %s %s Tm %s Tj ET" % (
            name, num(size), num(r), num(g), num(b), num(cos), num(sin), num(-sin), num(cos),
            num(t["x"] - self.shift[0]), num(t["y"] - self.shift[1]), pdf_text(text)))

    def fill(self, box, rgb):
        """A filled rectangle (a field's background) over a display box."""
        a, z = self._user(box["x"], box["y"]), self._user(box["x"] + box["w"], box["y"] + box["h"])
        values = (rgb[0], rgb[1], rgb[2], min(a[0], z[0]), min(a[1], z[1]), abs(z[0] - a[0]), abs(z[1] - a[1]))
        self.ops.append("q %s %s %s rg %s %s %s %s re f Q" % tuple(num(v) for v in values))

    def content(self):
        return "\n".join(self.ops).encode("latin-1")

    def resources(self):
        parts = []
        if self.fonts:
            parts.append("/Font << %s >>" % " ".join("%s %d 0 R" % kv for kv in self.fonts.items()))
        if self.xobjects:
            parts.append("/XObject << %s >>" % " ".join("%s %d 0 R" % kv for kv in self.xobjects.items()))
        return "<< %s >>" % " ".join(parts)


class OverlayDocument:
    """The overlay PDF: pages to lay over the original, and field appearances."""

    def __init__(self):
        self.objects, self.font_refs, self.image_refs = [], {}, {}
        self.pages, self.appearances = [], []
        self.wrap = (self.stream("", b"q"), self.stream("", b"Q"))

    def add(self, body):
        self.objects.append(body if isinstance(body, bytes) else body.encode("latin-1"))
        return len(self.objects)

    def stream(self, entries, data):
        """A Flate-compressed stream object with the given dictionary entries."""
        data = zlib.compress(data, 9)
        entries += " /Filter /FlateDecode"
        return self.add(("<< %s /Length %d >>\nstream\n" % (entries.strip(), len(data))).encode("latin-1")
                        + data + b"\nendstream")

    def font(self, base):
        if base not in self.font_refs:
            self.font_refs[base] = self.add("<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
                                            % base)
        return self.font_refs[base]

    def image(self, key, img):
        """An RGBA Pillow image as an image XObject with its alpha as an SMask (once per key)."""
        if key not in self.image_refs:
            w, h = img.size
            mask = self.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray "
                               "/BitsPerComponent 8" % (w, h), img.getchannel("A").tobytes())
            self.image_refs[key] = self.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace "
                                               "/DeviceRGB /BitsPerComponent 8 /SMask %d 0 R" % (w, h, mask),
                                               img.convert("RGB").tobytes())
        return self.image_refs[key]

    def new_page(self, g, media_box, taken=()):
        """A drawing for an overlay page laid over a page with geometry g."""
        d = Drawing(self, g, taken=taken)
        self.pages.append((d, [float(v) for v in media_box]))
        return d

    def new_appearance(self, g, rect):
        """A drawing for a field's appearance: page user space, shifted to the
        field's rectangle [x1, y1, x2, y2]."""
        d = Drawing(self, g, shift=(min(rect[0], rect[2]), min(rect[1], rect[3])))
        self.appearances.append((d, abs(rect[2] - rect[0]), abs(rect[3] - rect[1])))
        return d

    def to_bytes(self):
        """The whole overlay as a PDF file."""
        pages_num = self.add(b"")
        kids = []
        for d, media in self.pages:
            content = self.stream("", d.content())
            g = d.g
            kids.append(self.add("<< /Type /Page /Parent %d 0 R /MediaBox [%s] /CropBox [%s] /Rotate %d "
                                 "/Contents %d 0 R /Resources %s >>"
                                 % (pages_num, " ".join(num(v) for v in media),
                                    " ".join(num(g[k]) for k in ("x0", "y0", "x1", "y1")), g["rotate"],
                                    content, d.resources())))
        forms = [self.stream("/Type /XObject /Subtype /Form /BBox [0 0 %s %s] /Resources %s"
                             % (num(w), num(h), d.resources()), d.content()) for d, w, h in self.appearances]
        self.objects[pages_num - 1] = ("<< /Type /Pages /Kids [%s] /Count %d >>"
                                       % (" ".join("%d 0 R" % k for k in kids), len(kids))).encode("latin-1")
        fields = " ".join("%d 0 R" % f for f in forms)
        root = self.add("<< /Type /Catalog /Pages %d 0 R /DottedLineWrap [%d 0 R %d 0 R] /DottedLineFields [%s] >>"
                        % (pages_num, self.wrap[0], self.wrap[1], fields))
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objects, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(self.objects) + 1)
        out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
        out += b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(self.objects) + 1, root, xref)
        return bytes(out)


# ---------------------------------------------------------------------------
# What each mark looks like
# ---------------------------------------------------------------------------

def text_font(px):
    for name in TEXT_FONTS:
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


def text_picture(text, size, colour):
    """A picture of text, for words Helvetica cannot show (as the app's textPicture)."""
    px = max(24, int(js_round(size * 5)))
    font = text_font(px)
    w = max(1, math.ceil(font.getlength(text) + 4))
    img = Image.new("RGBA", (w, math.ceil(px * 1.3)), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((2, js_round(px * 1.02)), text, font=font, fill=colour, anchor="ls")
    return img


def art_for(kind, person):
    """The artwork for a signature or initials mark of one person (the kit, or someone in it), or None."""
    if kind == "signature":
        return person.get("signature")
    if person.get("initialsMark"):
        return person["initialsMark"]
    if person.get("initials") or person.get("name"):
        return {"type": "typed", "text": person.get("initials") or initials_of(person.get("name")), "font": "hand"}
    return None


def draw_mark(drawing, mark, kit, when):
    """Draw one mark. Returns notes for the person signing (without the page,
    which the caller adds when it gathers them)."""
    doc, ink, notes = drawing.doc, kit["ink"], []
    if mark["kind"] in ("signature", "initials"):
        person = person_of(kit, mark.get("who"))
        art = art_for(mark["kind"], person)
        if not art:
            return ["There is no %s%s in the kit, so that place was left empty"
                    % (mark["kind"], " for " + person["name"] if mark.get("who") else "")]
        if art["type"] == "drawn":
            drawing.segments(fit_strokes(art["strokes"], mark, art.get("width") or 5), ink)
            return notes
        if art.get("png"):
            img = tinted_picture(art["png"], ink)
            ref = doc.image((mark.get("who") or "", mark["kind"], art["png"][-64:], len(art["png"]), ink), img)
            drawing.picture(ref, fit_box(img.width / img.height, mark))
            return notes
        # Typed initials without a picture: plain lettering in the ink.
        letters = art.get("text") or ""
        if letters:
            _draw_words(drawing, letters, mark, ink)
            notes.append("Your kit has no picture of your initials, so they were typed in plain letters")
        return notes
    if mark["kind"] == "date" and mark.get("parts") and not mark.get("text"):
        for pc in date_pieces(mark, kit, when):
            drawing.text(pc["text"], pc["x"], pc["base"], pc["size"], ink)
        return notes
    text = mark_text(mark, kit, when)
    if text and not _draw_words(drawing, text, mark, ink):
        notes.append('"%s" has letters the standard PDF font lacks, so it was drawn as a picture' % text)
    return notes


def _draw_words(drawing, text, mark, ink):
    """Text fitted into a mark's box. Returns False if it had to be a picture."""
    size = mark.get("size") or fit_text_size(text, mark)
    if win_ansi_ok(text):
        base = mark["y"] + mark["h"] - max(1.5, (mark["h"] - size * 0.72) / 2) - size * 0.05
        drawing.text(text, mark["x"], base, size, ink)
        return True
    img = text_picture(text, size, ink)
    ref = drawing.doc.image(("text", text, size, ink), img)
    drawing.picture(ref, fit_box(img.width / img.height, mark, "left"))
    return False


def draw_record_page(doc, lines):
    """The signing record as an A4 page (lines from record.record_page_lines)."""
    g = page_geom([0, 0, 595.28, 841.89], 0)
    d = doc.new_page(g, [0, 0, 595.28, 841.89])
    y, x = 780.0, 64.0
    for ln in lines:
        if "gap" in ln:
            y -= ln["gap"]
            continue
        font = "Helvetica-Bold" if ln.get("bold") else "Courier" if ln.get("mono") else "Helvetica"
        size = ln["size"]
        for part in _wrap(ln["text"], size, font):
            if win_ansi_ok(part):
                d.text(part, x, g["H"] - y, size, RECORD_GREY, font)
            else:
                img = text_picture(part, size, RECORD_GREY)
                hh = size * 1.3
                ref = doc.image(("record", part, size), img)
                d.picture(ref, {"x": x, "y": g["H"] - (y - size * 0.3) - hh, "w": hh * img.width / img.height, "h": hh})
            y -= size * 1.45
    return d


def _wrap(text, size, font, width=470):
    """Split a line at spaces so it fits the record page's width."""
    if font == "Courier" or helvetica_width(text, size) <= width:
        return [text]
    lines, line = [], ""
    for word in text.split(" "):
        trial = (line + " " + word).strip()
        if line and helvetica_width(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]
