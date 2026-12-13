"""Reading pages with pypdf into the shape the spot finder expects.

For each page: its geometry (the visible box and /Rotate, as pdf.js works
them out), its text as items {str, x, base, size, w} in display space, and
its form fields from the /Annots widgets. Text items are built glyph by
glyph the way pdf.js builds them: glyphs closer than a tenth of the font
size join up, a gap up to 0.6 of the font size becomes one space, anything
wider starts a new item, and spaces at either end are dropped. That way the
companion's items, and so its places to sign, match the browser app's.

The same content reader also reports the boxes that drawing operators
paint, which `verify` uses to check where an update drew.
"""
import math
import re

from pypdf._codecs import adobe_glyphs, charset_encoding
from pypdf.generic import ContentStream

from .common import JS_SPACE_CHARS
from .geometry import page_geom, page_view, user_rect_to_display, user_to_display
from .marks import HELV

try:
    from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS
except ImportError:          # older pypdf: the standard fonts fall back to Helvetica's widths
    CORE_FONT_METRICS = {}

IDENTITY = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0]
BFRANGE = re.compile(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(?:<([0-9A-Fa-f]+)>|\[([^\]]*)\])")
PAINT_OPS = {b"S", b"s", b"f", b"F", b"f*", b"B", b"B*", b"b", b"b*"}
MAX_FORM_DEPTH = 12


def mul(a, b):
    """The PDF matrix product a x b (apply a, then b)."""
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3],
            a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def apply(m, x, y):
    return m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]


def resolve(obj):
    return obj.get_object() if hasattr(obj, "get_object") else obj


def inherited(node, key, limit=64):
    """A page or field attribute, looked up through its /Parent chain."""
    node = resolve(node)
    while node is not None and limit:
        if key in node:
            return resolve(node[key])
        node = resolve(node.get("/Parent"))
        limit -= 1
    return None


def page_geometry(page):
    rotate = inherited(page, "/Rotate")
    try:
        rotate = int(rotate or 0)
    except (TypeError, ValueError):
        rotate = 0
    if rotate % 90:
        rotate = 0
    return page_geom(page_view(inherited(page, "/MediaBox"), inherited(page, "/CropBox")), rotate % 360)


# ---------------------------------------------------------------------------
# Fonts: from codes in a string to characters and widths
# ---------------------------------------------------------------------------

def parse_to_unicode(stream):
    """{code: text} from a ToUnicode CMap (bfchar and bfrange sections)."""
    try:
        data = resolve(stream).get_data().decode("latin-1")
    except (AttributeError, ValueError, TypeError):
        return {}
    out = {}

    def text(hexstr):
        raw = bytes.fromhex(hexstr[: len(hexstr) // 2 * 2])
        return raw.decode("utf-16-be", "ignore") if len(raw) >= 2 else raw.decode("latin-1")
    for block in re.findall(r"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", block):
            out[int(src, 16)] = text(dst)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, dst, arr in BFRANGE.findall(block):
            lo, hi = int(lo, 16), int(hi, 16)
            if hi - lo > 65535:
                continue
            if arr:
                for k, item in enumerate(re.findall(r"<([0-9A-Fa-f]*)>", arr)):
                    out[lo + k] = text(item)
            else:
                base, nbytes = int(dst, 16), max(2, len(dst) // 2)
                for k in range(hi - lo + 1):
                    out[lo + k] = text(format(base + k, "0%dx" % (nbytes * 2)))
    return out


class Font:
    """Enough of a PDF font to read text: codes to characters, and widths."""

    def __init__(self, font):
        font = resolve(font) or {}
        self.two_byte = font.get("/Subtype") == "/Type0"
        self.to_unicode = parse_to_unicode(font["/ToUnicode"]) if "/ToUnicode" in font else {}
        self.scale = 0.001
        if font.get("/Subtype") == "/Type3" and "/FontMatrix" in font:
            self.scale = float(resolve(font["/FontMatrix"])[0])
        self.widths, self.default, self.has_widths = {}, 0.0, False
        self.core, self.monospace = None, False
        if self.two_byte:
            desc = resolve((resolve(font.get("/DescendantFonts")) or [{}])[0]) or {}
            self.default = float(desc.get("/DW", 1000))
            self._cid_widths(resolve(desc.get("/W")) or [])
            self.encoding = None
            return
        self.encoding = self._encoding(font)
        widths = resolve(font.get("/Widths"))
        self.has_widths = bool(widths)
        if widths:
            first = int(font.get("/FirstChar", 0))
            self.widths = {first + i: float(resolve(w)) for i, w in enumerate(widths)}
            self.default = float((resolve(font.get("/FontDescriptor")) or {}).get("/MissingWidth", 0))
        else:
            # One of the standard 14 fonts, which need not list their widths.
            name = str(font.get("/BaseFont", "/Helvetica"))[1:].split("+")[-1]
            self.core = CORE_FONT_METRICS.get(name)
            self.monospace = name.startswith("Courier")

    @staticmethod
    def _encoding(font):
        enc = resolve(font.get("/Encoding"))
        base_name, diffs = "/StandardEncoding", None
        if isinstance(enc, str):
            base_name = enc
        elif enc is not None and hasattr(enc, "get"):
            base_name = str(enc.get("/BaseEncoding", base_name))
            diffs = resolve(enc.get("/Differences"))
        table = list(charset_encoding.get(base_name) or [chr(i) for i in range(256)])
        code = 0
        for item in diffs or []:
            item = resolve(item)
            if isinstance(item, (int, float)) and not isinstance(item, bool):
                code = int(item)
                continue
            if 0 <= code < 256:
                table[code] = glyph_text(str(item))
            code += 1
        return table

    def _cid_widths(self, w):
        i = 0
        while i + 1 < len(w):
            first, nxt = int(resolve(w[i])), resolve(w[i + 1])
            if isinstance(nxt, (list, tuple)):
                for k, v in enumerate(nxt):
                    self.widths[first + k] = float(resolve(v))
                i += 2
            elif i + 2 < len(w):
                last, value = int(nxt), float(resolve(w[i + 2]))
                for cid in range(first, min(last, first + 65535) + 1):
                    self.widths[cid] = value
                i += 3
            else:
                break

    def decode(self, data):
        """[(text, width in glyph units, is a single-byte space)] for each code."""
        out = []
        if self.two_byte:
            for i in range(0, len(data) - 1, 2):
                code = data[i] << 8 | data[i + 1]
                out.append((self.to_unicode.get(code, ""), self.widths.get(code, self.default), False))
            return out
        for code in data:
            text = self.to_unicode.get(code, self.encoding[code])
            out.append((text, self._width(code, text), code == 32))
        return out

    def _width(self, code, text):
        if self.has_widths:
            return self.widths.get(code, self.default)
        if self.core is not None:
            cw = self.core.character_widths
            return cw.get(text, cw.get("default", 0))
        if self.monospace:
            return 600
        c = ord(text) if len(text) == 1 else 0
        return HELV[c - 32] if 32 <= c <= 126 else 556


def glyph_text(name):
    """A glyph name from a /Differences array ('/eacute') as text."""
    if name in adobe_glyphs:
        return adobe_glyphs[name]
    m = re.fullmatch(r"/(?:uni([0-9A-Fa-f]{4})|u([0-9A-Fa-f]{4,6}))", name)
    if m:
        value = int(m.group(1) or m.group(2), 16)
        if value < 0x110000 and not 0xD800 <= value < 0xE000:
            return chr(value)
    return ""


def raw_string(operand):
    """The bytes of a string operand, as they are in the file."""
    raw = getattr(operand, "original_bytes", None)
    if raw is not None:
        return bytes(raw)
    if isinstance(operand, bytes):
        return bytes(operand)
    return str(operand).encode("latin-1", "replace")


# ---------------------------------------------------------------------------
# The content reader
# ---------------------------------------------------------------------------

class _State:
    __slots__ = ("ctm", "font", "font_key", "size", "tc", "tw", "th", "tl", "ts", "line_width")

    def __init__(self):
        self.ctm, self.font, self.font_key, self.size = list(IDENTITY), None, None, 0.0
        self.tc = self.tw = self.tl = self.ts = 0.0
        self.th, self.line_width = 1.0, 1.0

    def copy(self):
        c = _State()
        for k in self.__slots__:
            setattr(c, k, getattr(self, k))
        c.ctm = list(self.ctm)
        return c


class ContentReader:
    """Walks content streams, collecting text items (in user space) and the
    user-space boxes of everything painted."""

    def __init__(self):
        self.items, self.painted, self.drawn = [], [], []
        self.st, self.stack = _State(), []
        self.tm = self.tlm = list(IDENTITY)
        self.cur, self.path, self.path_rect = None, [], False
        self.fonts = {}

    def run(self, contents, resources, depth=0):
        try:
            ops = ContentStream(contents, None).operations
        except Exception:      # a broken stream: read what came before it
            return
        for operands, op in ops:
            try:
                self._op(op, operands, resources, depth)
            except (TypeError, ValueError, IndexError, KeyError, AttributeError, ZeroDivisionError):
                continue

    def finish(self):
        self._flush()
        return self

    def _op(self, op, a, resources, depth):
        st = self.st
        if op == b"q":
            self.stack.append(st.copy())
        elif op == b"Q":
            if self.stack:
                self.st = self.stack.pop()
        elif op == b"cm":
            st.ctm = mul([float(v) for v in a[:6]], st.ctm)
        elif op == b"w":
            st.line_width = float(a[0])
        elif op == b"BT":
            self.tm = self.tlm = list(IDENTITY)
        elif op == b"Tf":
            key = (str(a[0]), float(a[1]))
            if key != st.font_key:
                self._flush()
            st.font_key, st.size = key, float(a[1])
            st.font = self._font(resources, str(a[0]))
        elif op in (b"Td", b"TD"):
            if op == b"TD":
                st.tl = -float(a[1])
            self._move(float(a[0]), float(a[1]))
        elif op == b"Tm":
            self.tm = self.tlm = [float(v) for v in a[:6]]
        elif op == b"T*":
            self._move(0, -st.tl)
        elif op == b"Tc":
            st.tc = float(a[0])
        elif op == b"Tw":
            st.tw = float(a[0])
        elif op == b"Tz":
            st.th = float(a[0]) / 100
        elif op == b"TL":
            st.tl = float(a[0])
        elif op == b"Ts":
            st.ts = float(a[0])
        elif op == b"Tj":
            self._show(raw_string(a[0]))
        elif op == b"'":
            self._move(0, -st.tl)
            self._show(raw_string(a[0]))
        elif op == b'"':
            st.tw, st.tc = float(a[0]), float(a[1])
            self._move(0, -st.tl)
            self._show(raw_string(a[2]))
        elif op == b"TJ":
            for part in a[0]:
                if isinstance(part, (int, float)):
                    self.tm = mul([1, 0, 0, 1, -float(part) / 1000 * st.size * st.th, 0], self.tm)
                else:
                    self._show(raw_string(part))
        elif op in (b"m", b"l"):
            self.path.append(apply(st.ctm, float(a[0]), float(a[1])))
            self.path_rect = False
        elif op in (b"c", b"v", b"y"):
            self.path_rect = False
            vals = [float(v) for v in a]
            self.path += [apply(st.ctm, vals[i], vals[i + 1]) for i in range(0, len(vals) - 1, 2)]
        elif op == b"re":
            if not self.path:
                self.path_rect = True
            x, y, w, h = (float(v) for v in a[:4])
            self.path += [apply(st.ctm, px, py) for px, py in ((x, y), (x + w, y), (x, y + h), (x + w, y + h))]
        elif op in PAINT_OPS:
            self._paint(op in (b"S", b"s", b"B", b"B*", b"b", b"b*"))
        elif op == b"n":
            self.path, self.path_rect = [], False
        elif op == b"Do":
            self._do(resources, str(a[0]), depth)
        elif op == b"INLINE IMAGE":
            self._unit_square()

    def _move(self, tx, ty):
        self.tlm = mul([1, 0, 0, 1, tx, ty], self.tlm)
        self.tm = list(self.tlm)

    def _font(self, resources, name):
        fonts = resolve((resolve(resources) or {}).get("/Font")) or {}
        ref = fonts.get(name)
        if ref is None:
            return None
        key = getattr(ref, "idnum", None) or id(resolve(ref))
        if key not in self.fonts:
            self.fonts[key] = Font(ref)
        return self.fonts[key]

    def _show(self, data):
        st = self.st
        if st.font is None:
            return
        fs = st.size
        for text, width, single_space in st.font.decode(data):
            glyph = width * st.font.scale * fs
            advance = (glyph + st.tc + (st.tw if single_space else 0)) * st.th
            if text and not all(ch in JS_SPACE_CHARS for ch in text):
                self._glyph(text, glyph * st.th)
            self.tm = mul([1, 0, 0, 1, advance, 0], self.tm)

    def _glyph(self, text, glyph_width):
        st = self.st
        m = mul(self.tm, st.ctm)
        trm = mul([st.size * st.th, 0, 0, st.size, 0, st.ts], m)
        scale = math.hypot(m[0], m[1]) or 1.0
        ux, uy = m[0] / scale, m[1] / scale
        pos = (trm[4], trm[5])
        cur, joiner = self.cur, None
        if cur is not None:
            dx, dy = pos[0] - cur["end"][0], pos[1] - cur["end"][1]
            along = (dx * ux + dy * uy) / scale
            across = (dy * ux - dx * uy) / scale
            if along >= -0.2 * st.size and abs(across) <= st.size:
                if along <= 0.102 * st.size:
                    joiner = ""
                elif along <= 0.6 * st.size:
                    joiner = " "
        if joiner is None:
            self._flush()
            cur = self.cur = {"str": "", "start": pos, "size": math.hypot(trm[2], trm[3]), "dir": (ux, uy)}
        cur["str"] += joiner or ""
        cur["str"] += text
        cur["end"] = (pos[0] + ux * glyph_width * scale, pos[1] + uy * glyph_width * scale)

    def _flush(self):
        cur, self.cur = self.cur, None
        if cur is None:
            return
        (x0, y0), (x1, y1), (ux, uy) = cur["start"], cur["end"], cur["dir"]
        item = {"str": cur["str"], "ux": x0, "uy": y0, "size": cur["size"], "w": (x1 - x0) * ux + (y1 - y0) * uy}
        self.items.append(item)
        self._add_box([(x0, y0), (x1, y1), (x0 - uy * item["size"], y0 + ux * item["size"])])

    def _paint(self, stroked):
        if self.path:
            grow = self.st.line_width * math.hypot(self.st.ctm[0], self.st.ctm[1]) / 2 if stroked else 0
            self._add_box(self.path, grow)
            self.drawn.append((self.painted[-1], "rect" if self.path_rect else "path"))
        self.path, self.path_rect = [], False

    def _unit_square(self):
        self._add_box([apply(self.st.ctm, x, y) for x, y in ((0, 0), (1, 0), (0, 1), (1, 1))])
        self.drawn.append((self.painted[-1], "image"))

    def _add_box(self, points, grow=0):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        self.painted.append([min(xs) - grow, min(ys) - grow, max(xs) + grow, max(ys) + grow])

    def _do(self, resources, name, depth):
        xobjects = resolve((resolve(resources) or {}).get("/XObject")) or {}
        xo = resolve(xobjects.get(name))
        if xo is None:
            return
        if xo.get("/Subtype") == "/Image":
            self._unit_square()
            return
        if xo.get("/Subtype") != "/Form" or depth >= MAX_FORM_DEPTH:
            return
        self._flush()
        self.stack.append(self.st.copy())
        matrix = resolve(xo.get("/Matrix")) or IDENTITY
        self.st.ctm = mul([float(v) for v in matrix], self.st.ctm)
        self.run(xo, xo.get("/Resources") or resources, depth + 1)
        self._flush()
        self.st = self.stack.pop()


def read_content(contents, resources):
    """Run the content reader over one stream (or a list of them)."""
    reader = ContentReader()
    if contents is not None:
        reader.run(contents, resources)
    return reader.finish()


def display_items(items, g):
    """Text items in display space, as the app keeps them (size 0 becomes 10)."""
    out = []
    for it in items:
        if not it["str"].strip(JS_SPACE_CHARS):
            continue
        x, base = user_to_display(it["ux"], it["uy"], g)
        out.append({"str": it["str"], "x": x, "base": base, "size": it["size"] or 10, "w": it["w"]})
    return out


# ---------------------------------------------------------------------------
# Form fields
# ---------------------------------------------------------------------------

def field_name(widget):
    """The fully qualified field name, as pdf.js builds it."""
    names, node, seen = [], resolve(widget), set()
    while node is not None and id(node) not in seen:
        seen.add(id(node))
        if "/T" in node:
            names.insert(0, str(resolve(node["/T"])))
        node = resolve(node.get("/Parent"))
    return ".".join(names)


def terminal_field(widget):
    """The dictionary that holds the field's value: the widget itself, or its parent."""
    widget = resolve(widget)
    return widget if "/T" in widget or "/Parent" not in widget else resolve(widget["/Parent"])


def read_fields(page, g, signed_names):
    fields = []
    for index, ref in enumerate(resolve(page.get("/Annots")) or []):
        widget = resolve(ref)
        if not hasattr(widget, "get") or widget.get("/Subtype") != "/Widget":
            continue
        ft = inherited(widget, "/FT")
        rect = resolve(widget.get("/Rect"))
        if ft is None or not rect or len(rect) != 4:
            continue
        name = field_name(widget)
        signed = ft == "/Sig" and (name in signed_names or inherited(widget, "/V") is not None)
        flags = int(resolve(inherited(widget, "/Ff")) or 0)
        check_box = ft == "/Btn" and not flags & (1 << 15 | 1 << 16)   # not a radio button or a push button
        value = resolve(inherited(widget, "/V"))
        filled = ft == "/Tx" and isinstance(value, str) and bool(value.strip(JS_SPACE_CHARS))
        fields.append({"type": str(ft)[1:], "name": name, "signed": signed, "annot": index, "checkBox": check_box,
                       "box": user_rect_to_display([float(v) for v in rect], g), "filled": filled})
    return fields


def read_page(page, signed_names=()):
    """{g, W, H, items, fields, lines, hasText} for one pypdf page."""
    g = page_geometry(page)
    resources = inherited(page, "/Resources")
    reader = read_content(page.get_contents(), resources)
    items = display_items(reader.items, g)
    fields = read_fields(page, g, signed_names)
    return {"g": g, "W": g["W"], "H": g["H"], "items": items, "fields": fields, "lines": [],
            "hasText": len(items) > 3,
            "drawn": [dict(user_rect_to_display(b, g), kind=kind) for b, kind in reader.drawn]}


def painted_boxes(contents, resources, g):
    """Display-space boxes of everything one content stream paints."""
    reader = read_content(contents, resources)
    return [user_rect_to_display(box, g) for box in reader.painted]
