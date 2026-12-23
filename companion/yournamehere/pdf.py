"""PDF templates: text in boxes, form fields, and one file for everyone.

pypdf reads the template and writes the result; the text itself is drawn here,
so it lands exactly where the browser app puts it.
"""
import io
import re
from dataclasses import dataclass, field

from .jslike import test, trim, units
from .layout import FontMetrics, box_text, layout_text, place_lines, text_width
from .run import PersonValue, form_values
from .templates import Template
from .textio import CP1252_HIGH, UserError

try:
    from pypdf import PageObject, PdfReader, PdfWriter
    from pypdf.errors import PyPdfError
    from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, FloatObject, NameObject,
                               NullObject, NumberObject, StreamObject, TextStringObject)
except ImportError:
    raise UserError('PDF templates need the pypdf package. Install it with: python3 -m pip install pypdf') from None


def _num(x):
    return f'{x:.4f}'.rstrip('0').rstrip('.')


def _name(s):
    return NameObject('/' + s)


def _dict(**entries):
    """A PDF dictionary; str values become names and numbers become numbers."""
    def convert(v):
        if type(v) is str:
            return _name(v)
        if type(v) in (list, tuple):
            return ArrayObject(map(convert, v))
        return NumberObject(v) if type(v) is int else FloatObject(v) if type(v) is float else v
    return DictionaryObject({_name(k): convert(v) for k, v in entries.items()})


def _at(d, key, default=None):
    """An entry of a PDF dictionary. pypdf's own get() stops at a reference; this follows it."""
    value = d[key] if key in d else None
    return default if value is None or isinstance(value, NullObject) else value


def _stream(writer, data, **entries):
    s = DecodedStreamObject()
    s.set_data(data)
    s = s.flate_encode()
    s.update(_dict(**entries))
    return writer._add_object(s)


# ---------------------------------------------------------------- fonts

class HelveticaFont:
    """The built-in font: nothing to embed, Western European letters only."""

    def __init__(self, writer, metrics):
        self.metrics = metrics
        self.ref = writer._add_object(_dict(Type='Font', Subtype='Type1', Encoding='WinAnsiEncoding',
                                            BaseFont='Helvetica-Bold' if metrics.bold else 'Helvetica'))

    def encode(self, text):
        out = bytearray()
        for ch in text:
            cp = ord(ch)
            if cp in CP1252_HIGH and cp != 0xFFFD:
                out.append(0x80 + CP1252_HIGH.index(cp))
            elif 32 <= cp < 127 or 160 <= cp <= 255:
                out.append(cp)
            elif test(r'\s', ch):
                out.append(32)
        return out.hex()

    def finish(self):
        pass


class EmbeddedFont:
    """A TrueType or OpenType font, embedded once and addressed by glyph number.

    The ToUnicode map lets readers search and copy the text, accents included.
    """

    def __init__(self, writer, metrics, name):
        self.writer, self.metrics = writer, metrics
        self.used = {}      # glyph: the character it stands for
        self.name = re.sub('[^A-Za-z0-9-]', '', name) or 'Font'
        self.descendant = DictionaryObject()
        self.font = _dict(Type='Font', Subtype='Type0', BaseFont=self.name, Encoding='Identity-H',
                          DescendantFonts=[writer._add_object(self.descendant)])
        self.ref = writer._add_object(self.font)

    def encode(self, text):
        out = ''
        for ch in text:
            glyph = self.metrics.glyphs.get(ord(ch)) or self.metrics.glyphs.get(32, 0)
            self.used.setdefault(glyph, ch)
            out += f'{glyph:04x}'
        return out

    def finish(self):
        """Write the font itself, now that the letters used are known."""
        m = self.metrics
        head = m.tables['head']
        box = [int.from_bytes(m.data[head + o:head + o + 2], 'big', signed=True) * 1000 // m.units_per_em for o in (36, 38, 40, 42)]
        descriptor = _dict(Type='FontDescriptor', FontName=self.name, Flags=32, FontBBox=box, ItalicAngle=0,
                           Ascent=round(m.ascent * 1000), Descent=round(m.descent * 1000), CapHeight=round(m.ascent * 1000), StemV=80)
        if m.outlines == 'truetype':
            descriptor[_name('FontFile2')] = _stream(self.writer, m.data, Length1=len(m.data))
        else:
            descriptor[_name('FontFile3')] = _stream(self.writer, m.data, Subtype='OpenType')
        widths = ArrayObject()
        for glyph in sorted(self.used):
            widths += [NumberObject(glyph), ArrayObject([FloatObject(round(m.advance(glyph) * 1000, 3))])]
        system = DictionaryObject({_name('Registry'): TextStringObject('Adobe'), _name('Ordering'): TextStringObject('Identity'),
                                   _name('Supplement'): NumberObject(0)})
        self.descendant.update(_dict(Type='Font', Subtype='CIDFontType2' if m.outlines == 'truetype' else 'CIDFontType0',
                                     BaseFont=self.name, CIDSystemInfo=system, W=widths,
                                     FontDescriptor=self.writer._add_object(descriptor)))
        if m.outlines == 'truetype':
            self.descendant[_name('CIDToGIDMap')] = _name('Identity')
        self.font[_name('ToUnicode')] = _stream(self.writer, self._unicode_map())

    def _unicode_map(self):
        rows = [f'<{g:04x}> <{ch.encode("utf-16-be", "replace").hex()}>' for g, ch in sorted(self.used.items())]
        blocks = [rows[i:i + 100] for i in range(0, len(rows), 100)]
        body = '\n'.join(f'{len(b)} beginbfchar\n' + '\n'.join(b) + '\nendbfchar' for b in blocks)
        return ('/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n'
                '/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def\n'
                '/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n'
                f'{body}\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend').encode('ascii')


# ---------------------------------------------------------------- reading a template

@dataclass(eq=False)
class FormField:
    """One field of the PDF's own form, and where its boxes are: (page, position in the page's annotations)."""
    name: str
    type: str
    value: str
    flags: int = 0
    align: int = 0
    max_length: int = 0
    appearance: str = ''        # colour and size, as a default appearance string
    options: list = field(default_factory=list)
    widgets: list = field(default_factory=list)


class PdfTemplate:
    def __init__(self, reader):
        self.reader = reader
        self.pages = list(reader.pages)
        self.fields = []
        places = {}
        for i, page in enumerate(self.pages):
            for k, ref in enumerate(_at(page, '/Annots') or []):
                places[getattr(ref, 'idnum', None)] = (i, k)
        form = _at(reader.root_object, '/AcroForm')
        if form:
            for ref in _at(form, '/Fields') or []:
                self._read_field(ref, {'/DA': _at(form, '/DA')}, '', places)

    def _read_field(self, ref, inherited, prefix, places):
        obj = ref.get_object()
        known = {**inherited, **{k: obj[k] for k in ('/FT', '/Ff', '/DA', '/Q', '/V', '/MaxLen', '/Opt') if k in obj}}
        name = '.'.join(filter(None, [prefix, str(_at(obj, '/T') or '')]))
        kids = [k for k in _at(obj, '/Kids') or [] if k.get_object() is not None]
        if any('/T' in k.get_object() for k in kids):
            for k in kids:
                self._read_field(k, known, name, places)
            return
        flags = int(known.get('/Ff') or 0)
        kind = {'/Tx': 'text', '/Btn': 'button' if flags & 0x10000 else 'radio' if flags & 0x8000 else 'checkbox',
                '/Ch': 'dropdown' if flags & 0x20000 else 'optionlist'}.get(known.get('/FT'), 'other')
        f = FormField(name, kind, str(known.get('/V') or ''), flags, int(known.get('/Q') or 0), int(known.get('/MaxLen') or 0),
                      str(known.get('/DA') or ''))
        for option in known.get('/Opt') or []:
            option = option.get_object()
            f.options.append(str(option[-1] if isinstance(option, list) else option))
        f.widgets = [places[k.idnum] for k in kids or [ref] if getattr(k, 'idnum', None) in places]
        self.fields.append(f)


def read_pdf_template(name, data, boxes=None, flatten=True):
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UserError(f'{name} is locked with a password or against changes, so names cannot be written onto it. Open it, print or save it as a new PDF without the lock, and use that copy.')
        source = PdfTemplate(reader)
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise UserError(f'{name} could not be read as a PDF ({e or "it may be damaged"}).') from None
    if not source.pages:
        raise UserError(f'{name} has no pages in it.')
    tpl = Template('pdf', name, data=data, boxes=list(boxes or []), form=source.fields, flatten=flatten, pdf=source)
    if any((p.rotation or 0) % 360 for p in source.pages):
        tpl.notes.append(f'{name} has a turned page; boxes are placed as the page is shown and the text is turned to match.')
    if not tpl.form and not tpl.boxes:
        w, h = float(source.pages[0].cropbox.width), float(source.pages[0].cropbox.height)
        tpl.boxes.append({'id': 'b1', 'page': 0, 'x': w * 0.2, 'y': h * 0.5, 'w': w * 0.6, 'h': 40, 'text': '{{Name}}',
                          'font': 'archivo-bold', 'size': 28, 'minSize': 12, 'align': 'centre', 'colour': '#14253d'})
        tpl.notes.append('This PDF has no form fields, so one text box was put in the middle of the first page for the name. Use a box file to put it in place, or to add more.')
    return tpl


# ---------------------------------------------------------------- drawing on a page

def _rgb(colour):
    m = re.fullmatch('#?([0-9a-fA-F]{6})', colour or '')
    n = int(m[1], 16) if m else 0x14253D
    return ' '.join(_num(c / 255) for c in (n >> 16 & 255, n >> 8 & 255, n & 255)) + ' rg'


TURNS = {0: '1 0 0 1', 90: '0 1 -1 0', 180: '-1 0 0 -1', 270: '0 -1 1 0'}


class _Sheet:
    """What is being added to one page: drawing instructions, and the fonts and pictures they use."""

    def __init__(self, page):
        self.page = page
        self.ops = []
        self.fonts = {}
        self.pictures = {}

    def picture(self, ref):
        name = f'/YnhX{len(self.pictures)}'
        self.pictures[name] = ref
        return name

    def finish(self, writer, before):
        """Put the additions after the page's own content, which is fenced off by q and Q."""
        page = self.page
        if not self.ops:
            return
        own = page.raw_get('/Contents') if '/Contents' in page else None
        items = own.get_object() if own is not None else None
        items = list(items) if isinstance(items, ArrayObject) else [own] if items is not None else []
        page[_name('Contents')] = ArrayObject([before, *items, _stream(writer, ('Q\n' + '\n'.join(self.ops)).encode('ascii'))])
        resources = DictionaryObject(page['/Resources'].get_object() if '/Resources' in page else {})
        for kind, extra in (('/Font', self.fonts), ('/XObject', self.pictures)):
            if extra:
                resources[NameObject(kind)] = DictionaryObject({**(resources[kind].get_object() if kind in resources else {}),
                                                                **{NameObject(k): ref for k, ref in extra.items()}})
        page[_name('Resources')] = resources


class PdfMaker:
    """Writes filled copies of one template: a file for one person, or one file for everyone."""

    def __init__(self, run, plan, tpl, fonts):
        self.run, self.plan, self.tpl, self.shelf = run, plan, tpl, fonts
        self.problems = []
        self.writer = None
        self.fonts = {}

    def for_person(self, entry):
        writer = self._start(PdfWriter(clone_from=self.tpl.pdf.reader))
        self._fill(list(writer.pages), entry, self.tpl.flatten)
        if self.tpl.form:
            root = writer.root_object
            if self.tpl.flatten:
                root.pop('/AcroForm', None)
            else:
                root['/AcroForm'].get_object().pop('/XFA', None)
        return self._save()

    def for_everyone(self, entries, title):
        """All the pages in one file. The template's own pictures and fonts are shared, not repeated."""
        writer = self._start(PdfWriter())
        originals = [writer.add_page(p) for p in self.tpl.pdf.pages]
        tree = writer.root_object['/Pages'].get_object()
        kids = ArrayObject()
        for e in entries:
            pages = []
            for original in originals:
                page = PageObject(writer)
                page.update(original)
                kids.append(writer._add_object(page))
                notes = ArrayObject()
                for a in _at(original, '/Annots') or []:
                    copy = DictionaryObject(a.get_object())
                    copy[_name('P')] = kids[-1]
                    # form widgets are drawn onto the page and dropped, so they need no place in the file
                    notes.append(copy if _at(copy, '/Subtype') == '/Widget' else writer._add_object(copy))
                if notes:
                    page[_name('Annots')] = notes
                pages.append(page)
            self._fill(pages, e, True)
        tree[_name('Kids')] = kids
        tree[_name('Count')] = NumberObject(len(kids))
        writer.add_metadata({'/Title': title})
        return self._save()

    def _start(self, writer):
        self.writer, self.fonts = writer, {}
        self.before = _stream(writer, b'q')
        return writer

    def _save(self):
        for f in self.fonts.values():
            f.finish()
        out = io.BytesIO()
        self.writer.write(out)
        return out.getvalue()

    def font(self, name):
        metrics = self.shelf.metrics(name)
        if id(metrics) not in self.fonts:
            if isinstance(metrics, FontMetrics):
                own = next((n.rpartition('.')[0] for n, m in self.shelf.custom.items() if m is metrics), None)
                f = EmbeddedFont(self.writer, metrics, own or ('Archivo-Bold' if name == 'archivo-bold' else 'Archivo-Regular'))
            else:
                f = HelveticaFont(self.writer, metrics)
            f.key = f'/YnhF{len(self.fonts)}'
            self.fonts[id(metrics)] = f
        return self.fonts[id(metrics)]

    def _fill(self, pages, entry, flatten):
        sheets = [_Sheet(p) for p in pages]
        self._draw_boxes(sheets, entry)
        values = form_values(self.run, self.plan, self.tpl, entry)
        for f in self.tpl.form:
            self._fill_field(f, values.get(f.name), sheets, entry, flatten)
        if flatten and self.tpl.form:
            for page in pages:
                kept = [a for a in _at(page, '/Annots') or [] if _at(a.get_object(), '/Subtype') != '/Widget']
                page.pop('/Annots', None)
                if kept:
                    page[_name('Annots')] = ArrayObject(kept)
        for s in sheets:
            s.finish(self.writer, self.before)

    def _draw_boxes(self, sheets, entry):
        value_of = PersonValue(self.run, self.plan, entry.person, entry.number)
        for b in self.tpl.boxes:
            at = b.get('page') or 0
            text = box_text(b, value_of, self.run.columns)
            if at >= len(sheets) or not trim(text):
                continue
            sheet, font = sheets[at], self.font(b.get('font'))
            sheet.fonts[font.key] = font.ref
            rot = (_at(sheet.page, '/Rotate') or 0) % 360
            W, H = float(sheet.page.mediabox.width), float(sheet.page.mediabox.height)
            for line in place_lines(layout_text(text, b, font.metrics), b, font.metrics):
                # letters the font does not have are left out rather than breaking the file
                safe = ''.join(ch for ch in line.text if test(r'\s', ch) or font.metrics.has(ch))
                x, y = {90: (W - line.y, line.x), 180: (W - line.x, H - line.y), 270: (line.y, H - line.x)}.get(rot, (line.x, line.y))
                sheet.ops.append(f"q BT {_rgb(b.get('colour'))} {font.key} {_num(line.size)} Tf "
                                 f'{TURNS.get(rot, TURNS[0])} {_num(x)} {_num(y)} Tm <{font.encode(safe)}> Tj ET Q')

    # ------------------------------------------------------------ the PDF's own form

    def _fill_field(self, f, value, sheets, entry, flatten):
        text = f.value
        if value is not None and f.type == 'text':
            if f.max_length and units(value) > f.max_length:
                self.problems.append(f"{entry.person.label}: “{value}” is longer than the {f.max_length} letters the {f.name} field takes, so the field was left as it was.")
                value = None
            else:
                text = value
        elif f.type == 'dropdown' and value in f.options:
            text = value
        for page_at, k in f.widgets:
            sheet = sheets[page_at]
            widget = sheet.page['/Annots'][k].get_object()
            states = _look(widget)
            if f.type in ('checkbox', 'radio'):
                self._set_tick(f, value, widget, states, f.widgets.index((page_at, k)))
            elif f.type in ('text', 'dropdown') and (states is None or value is not None):
                shown = _TextField(self, f, text, widget)
                widget[_name('AP')] = _dict(N=shown.ref)
                if shown.cut_off:
                    self.problems.append(f'{entry.person.label}: “{text}” is too long for the {f.name} field at the size the form sets.')
                if value is not None:
                    _owner(widget)[_name('V')] = TextStringObject(text)
            if flatten:
                self._stamp(sheet, widget)

    def _set_tick(self, f, value, widget, states, index):
        """Tick or clear a checkbox, or the button of a radio group that carries the value."""
        if value is None or f.type == 'radio' and not value:
            return
        if states is None:
            widget[_name('AP')] = _dict(N=_dict(Yes=self._tick_mark(widget)))
            states = widget['/AP']['/N']
        on = next((s for s in states if s != '/Off'), '/Yes')
        if f.type == 'radio':
            if value not in (f.options or [s[1:] for s in states]) and value != on[1:]:
                return
            value = f.options[index] == value if index < len(f.options) else on[1:] == value
        widget[_name('AS')] = NameObject(on if value else '/Off')
        if value or f.type == 'checkbox':
            _owner(widget)[_name('V')] = NameObject(on if value else '/Off')

    def _tick_mark(self, widget):
        w, h = _size(widget)
        ops = f'q {_num(min(w, h) / 8)} w {_num(w * .2)} {_num(h * .5)} m {_num(w * .42)} {_num(h * .25)} l {_num(w * .8)} {_num(h * .78)} l S Q'
        return _stream(self.writer, ops.encode('ascii'), Type='XObject', Subtype='Form', BBox=[0.0, 0.0, w, h])

    def _stamp(self, sheet, widget):
        """Draw a field's appearance onto the page itself, fitted to its rectangle as a PDF reader would."""
        look = _look(widget)
        if look is None or int(_at(widget, '/F') or 0) & 2:
            return
        ref = widget['/AP'].get_object().raw_get('/N')
        if not isinstance(look, StreamObject):
            state = _at(widget, '/AS')
            if state not in look:
                return
            ref, look = look.raw_get(state), look[state]
        a, b, c, d, e, f = (float(n) for n in _at(look, '/Matrix') or (1, 0, 0, 1, 0, 0))
        x0, y0, x1, y1 = (float(n) for n in look['/BBox'])
        corners = [(a * x + c * y + e, b * x + d * y + f) for x in (x0, x1) for y in (y0, y1)]
        left, bottom = (min(p[i] for p in corners) for i in (0, 1))
        wide, high = (max(p[i] for p in corners) - low for i, low in ((0, left), (1, bottom)))
        w, h = _size(widget)
        sx, sy = w / wide if wide else 1, h / high if high else 1
        rx0, ry0 = _corner(widget)
        sheet.ops.append(f'q {_num(sx)} 0 0 {_num(sy)} {_num(rx0 - left * sx)} {_num(ry0 - bottom * sy)} cm {sheet.picture(ref)} Do Q')


def _owner(widget):
    """The field a widget belongs to: itself, or its parent when a field has several widgets."""
    return widget if '/T' in widget or '/Parent' not in widget else widget['/Parent'].get_object()


def _look(widget):
    """A widget's normal appearance: a drawing, or one for each state of a tick box."""
    return _at(_at(widget, '/AP', {}), '/N')


def _corner(widget):
    x0, y0, x1, y1 = (float(n) for n in widget['/Rect'])
    return min(x0, x1), min(y0, y1)


def _size(widget):
    x0, y0, x1, y1 = (float(n) for n in widget['/Rect'])
    return abs(x1 - x0), abs(y1 - y0)


MULTILINE, COMB = 1 << 12, 1 << 24


class _TextField:
    """The look of a filled text field: its border and background, and the text at the size and side the form asks for."""

    def __init__(self, maker, f, text, widget):
        font = maker.font('archivo')
        self.metrics = font.metrics
        appearance = str(_at(widget, '/DA') or f.appearance)
        size = re.search(r'([\d.]+)\s+Tf', appearance)
        colour = re.search(r'(?:[\d.]+\s+){1,4}(?:g|rg|k)\b', appearance)
        look = _at(widget, '/MK', {})
        turn = int(_at(look, '/R') or 0) % 360
        w, h = _size(widget)
        matrix = {90: [0, 1, -1, 0, w, 0], 180: [-1, 0, 0, -1, w, h], 270: [0, -1, 1, 0, 0, h]}.get(turn, [1, 0, 0, 1, 0, 0])
        if turn in (90, 270):
            w, h = h, w
        style = _at(widget, '/BS')
        border = float(_at(style, '/W', 1)) if style else 0
        pad = border + (0 if f.flags & COMB else 1)
        self.w, self.h, self.pad = w - pad * 2, h - pad * 2, pad
        self.size = float(size[1]) if size else 0
        self.align = int(_at(widget, '/Q', f.align))
        text = ''.join(ch if self.metrics.has(ch) or ch == '\n' else ' ' if test(r'\s', ch) else '' for ch in re.sub('\r\n|\r', '\n', text))
        if f.flags & MULTILINE:
            lines = self._multiline(text)
        elif f.flags & COMB and f.max_length:
            lines = self._comb(text, f.max_length)
        else:
            lines = self._single(text.replace('\n', ' '))
        self.cut_off = any(self._width(t) > self.w + 0.5 for t, _, _ in lines)
        ops = []
        for key, paint in (('/BG', 'f'), ('/BC', 'S')):
            shade = [_num(float(c)) for c in _at(look, key) or []]
            if shade and (paint == 'f' or border):
                sign = {1: 'g', 3: 'rg', 4: 'k'}[len(shade)]
                ops.append(f"q {' '.join(shade)} {sign if paint == 'f' else sign.upper()} {_num(border)} w "
                           f'{_num(border / 2)} {_num(border / 2)} {_num(w - border)} {_num(h - border)} re {paint} Q')
        ops += ['/Tx BMC', f'q BT {colour[0] if colour else "0 g"} {font.key} {_num(self.size)} Tf']
        ops += [f'1 0 0 1 {_num(x)} {_num(y)} Tm <{font.encode(t)}> Tj' for t, x, y in lines]
        ops += ['ET Q', 'EMC']
        self.ref = _stream(maker.writer, '\n'.join(ops).encode('ascii'), Type='XObject', Subtype='Form', FormType=1,
                           BBox=[0.0, 0.0, w, h], Matrix=[float(n) for n in matrix],
                           Resources=_dict(Font=DictionaryObject({NameObject(font.key): font.ref})))

    def _width(self, text):
        return text_width(self.metrics, text, self.size)

    def _place(self, text):
        spare = self.w - self._width(text)
        return self.pad + {1: spare / 2, 2: spare}.get(self.align, 0)

    def _fit(self, fits):
        """Size 0 means as large as fits, in whole points."""
        if not self.size:
            self.size = 4
            while self.size < 500 and fits() and self.size * 1.2 * (self.metrics.ascent - self.metrics.descent) <= self.h:
                self.size += 1
            self.size -= 1

    def _middle(self):
        return self.pad + self.h / 2 - self.metrics.ascent * self.size / 2

    def _single(self, text):
        self._fit(lambda: self._width(text) < self.w)
        return [(text, self._place(text), self._middle())]

    def _comb(self, text, cells):
        cell = self.w / cells
        self._fit(lambda: all(self._width(ch) < cell for ch in text))
        return [(ch, self.pad + cell * i + (cell - self._width(ch)) / 2, self._middle()) for i, ch in enumerate(text)]

    def _wrap(self, text):
        lines = []
        for para in text.split('\n'):
            line = ''
            for word in para.split(' '):
                trial = f'{line} {word}' if line else word
                if line and self._width(trial) > self.w:
                    lines.append(line)
                    trial = word
                line = trial
            lines.append(line)
        return lines

    def _multiline(self, text):
        step = 1.2 * (self.metrics.ascent - self.metrics.descent)
        self._fit(lambda: len(self._wrap(text)) * step * self.size <= self.h)
        return [(line, self._place(line), self.pad + self.h - (i + 1) * step * self.size) for i, line in enumerate(self._wrap(text))]
