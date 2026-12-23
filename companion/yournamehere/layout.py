"""Measuring fonts and fitting text into a box on a page."""
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from .jslike import code_units, round_half_up, rx, sub, test
from .mail import each_lines, fill_text
from .textio import CP1252_HIGH, UserError


def _be16(b, p):
    return int.from_bytes(b[p:p + 2], 'big')


def _be32(b, p):
    return int.from_bytes(b[p:p + 4], 'big')


def _signed(n):
    return n - 0x10000 if n & 0x8000 else n


class FontMetrics:
    """The measurements of a TrueType or OpenType font: which characters it has and how wide each one is."""

    def __init__(self, data):
        if len(data) < 12:
            raise UserError('That font file is empty or cut short.')
        tag = data[:4]
        if tag in (b'wOFF', b'wOF2'):
            raise UserError('That is a web font (.woff). Use the .ttf or .otf version of the font.')
        if tag not in (b'\x00\x01\x00\x00', b'OTTO', b'true'):
            raise UserError('That file is not a TrueType or OpenType font (.ttf or .otf).')
        self.data = data
        self.outlines = 'cff' if tag == b'OTTO' else 'truetype'
        self.tables = {data[p:p + 4].decode('latin-1'): _be32(data, p + 8) for p in range(12, 12 + _be16(data, 4) * 16, 16)}
        for t in ('head', 'hhea', 'hmtx', 'cmap'):
            if t not in self.tables:
                raise UserError(f'That font has no {t} table, so its letters cannot be measured.')
        self.variable = 'fvar' in self.tables       # prints at its lightest or default setting in a PDF
        self.units_per_em = _be16(data, self.tables['head'] + 18)
        hhea = self.tables['hhea']
        self.ascent = _signed(_be16(data, hhea + 4)) / self.units_per_em
        self.descent = _signed(_be16(data, hhea + 6)) / self.units_per_em
        self.advances = [_be16(data, self.tables['hmtx'] + i * 4) for i in range(_be16(data, hhea + 34))]
        self.glyphs = self._read_cmap()

    def _read_cmap(self):
        b, at = self.data, self.tables['cmap']
        best, best_rank = None, -1
        for p in range(at + 4, at + 4 + _be16(b, at + 2) * 8, 8):
            plat, enc, table = _be16(b, p), _be16(b, p + 2), at + _be32(b, p + 4)
            fmt = _be16(b, table)
            rank = {(12, 3, 10): 4, (4, 3, 1): 3}.get((fmt, plat, enc), {12: 2, 4: 1}.get(fmt, -1) if plat == 0 else -1)
            if rank > best_rank:
                best, best_rank = (table, fmt), rank
        if not best:
            raise UserError('That font has no Unicode character map, so it cannot be used for names.')
        table, fmt = best
        return self._segment_map(table) if fmt == 4 else self._group_map(table)

    def _segment_map(self, table):
        b, out = self.data, {}
        seg_x2 = _be16(b, table + 6)
        ends = table + 14
        starts = ends + seg_x2 + 2
        deltas, ranges = starts + seg_x2, starts + seg_x2 * 2
        for s in range(0, seg_x2, 2):
            start, end, delta, offset = (_be16(b, t + s) for t in (starts, ends, deltas, ranges))
            for c in range(start, min(end, 0xFFFE) + 1):
                g = c if offset == 0 else _be16(b, ranges + s + offset + (c - start) * 2)
                g = (g + delta) & 0xFFFF if g or offset == 0 else 0
                if g:
                    out[c] = g
        return out

    def _group_map(self, table):
        b, out = self.data, {}
        for p in range(table + 16, table + 16 + _be32(b, table + 12) * 12, 12):
            start, end, glyph = _be32(b, p), _be32(b, p + 4), _be32(b, p + 8)
            for i in range(min(end - start + 1, 65536)):
                out[start + i] = glyph + i
        return out

    def has(self, ch):
        return ord(ch) in self.glyphs

    def advance(self, glyph):
        return self.advances[min(glyph, len(self.advances) - 1)] / self.units_per_em

    def width(self, ch):
        return self.advance(self.glyphs.get(ord(ch), 0))


# Helvetica, the font every PDF reader has, only covers Western European
# letters (Windows-1252); its widths come from Adobe's published metrics.
HELV_REG = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556,
    556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584]
HELV_BOLD = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611,
    611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584]
HELV_EXTRA = {
    'ß': (611, 611), 'æ': (889, 889), 'Æ': (1000, 1000), 'ø': (611, 611), 'Ø': (778, 778), 'œ': (944, 944), 'Œ': (1000, 1000),
    '€': (556, 556), '‘': (222, 278), '’': (222, 278), '“': (333, 500), '”': (333, 500), '–': (556, 556), '\u2014': (1000, 1000),
    '•': (350, 350), '…': (1000, 1000), '£': (556, 556), '©': (737, 737), '®': (737, 737), '°': (400, 400), '·': (278, 278),
    '«': (556, 556), '»': (556, 556), 'ð': (556, 611), 'Ð': (722, 722), 'þ': (556, 611), 'Þ': (667, 667)}


class HelveticaMetrics:
    ascent, descent = 0.718, -0.207

    def __init__(self, bold):
        self.bold = bold

    def has(self, ch):
        cp = ord(ch)
        return 32 <= cp < 127 or 160 <= cp <= 255 or cp != 0xFFFD and cp in CP1252_HIGH

    def width(self, ch):
        if ch in HELV_EXTRA:
            return HELV_EXTRA[ch][self.bold] / 1000
        base = code_units(unicodedata.normalize('NFD', ch))[0]
        return (HELV_BOLD if self.bold else HELV_REG)[base - 32] / 1000 if 32 <= base < 127 else 0.556


def text_width(metrics, text, size):
    w = 0
    for ch in text:
        w += metrics.width(ch)
    return w * size


def missing_chars(metrics, text):
    return list(dict.fromkeys(ch for ch in text if not test(r'\s', ch) and not metrics.has(ch)))


def _wrap_lines(metrics, text, size, width):
    lines = []
    for para in text.split('\n'):
        line = ''
        for w in filter(None, rx(r'\s+').split(para)):
            trial = f'{line} {w}' if line else w
            if line and text_width(metrics, trial, size) > width:
                lines.append(line)
                line = w
            else:
                line = trial
        lines.append(line)
    return lines


@dataclass
class Layout:
    size: float
    lines: list         # (text, width)
    fits: bool
    shrunk: bool = False
    missing: list = None


def layout_text(text, box, metrics):
    """Fit text into a box: keep the chosen size if it fits, otherwise shrink it in half-point steps to the smallest allowed."""
    start = box.get('size') or 12
    smallest = min(start, box.get('minSize') or max(6, round_half_up(start * 0.5 * 2) / 2))
    line_height = box.get('lineHeight') or 1.2
    wrap = box.get('wrap')
    clean = text if wrap else sub(r'\s*\n\s*', '\n' if box.get('multiline') else ' ', text)
    size = start
    while True:
        lines = _wrap_lines(metrics, clean, size, box['w']) if wrap else clean.split('\n')
        widths = [text_width(metrics, l, size) for l in lines]
        fits = max(widths) <= box['w'] + 0.01 and (len(lines) == 1 or len(lines) * size * line_height <= box['h'] + 0.01)
        smaller = round_half_up((size - 0.5) * 2) / 2
        if fits or smaller < smallest - 1e-9:
            return Layout(size, list(zip(lines, widths)), fits, size < start, missing_chars(metrics, clean))
        size = smaller


@dataclass
class PlacedLine:
    text: str
    x: float
    y: float
    size: float
    width: float


def _hundredths(n):
    return round_half_up(n * 100) / 100


def place_lines(lay, box, metrics):
    """Where each line goes on the page, in PDF points from the bottom left.

    Lines are centred in the box from top to bottom, and aligned as chosen.
    """
    step = lay.size * (box.get('lineHeight') or 1.2)
    top = box['y'] + box['h'] / 2 + (len(lay.lines) * step) / 2
    glyph_height = (metrics.ascent - metrics.descent) * lay.size
    out = []
    for i, (text, width) in enumerate(lay.lines):
        baseline = top - i * step - (step - glyph_height) / 2 - metrics.ascent * lay.size
        x = {'centre': box['x'] + (box['w'] - width) / 2, 'right': box['x'] + box['w'] - width}.get(box.get('align'), box['x'])
        out.append(PlacedLine(text, _hundredths(x), _hundredths(baseline), lay.size, _hundredths(width)))
    return out


def box_text(box, value, columns):
    return fill_text(each_lines(box.get('text') or '', value), value, None, columns)


class FontShelf:
    """The fonts a run can use: Archivo from the fonts folder, Helvetica, and any font files of the user's own."""
    folder = Path(__file__).resolve().parents[2] / 'fonts'

    def __init__(self, custom=()):
        self.custom = {name: FontMetrics(data) for name, data in custom}
        self._ready = {'helvetica': HelveticaMetrics(False), 'helvetica-bold': HelveticaMetrics(True)}

    def metrics(self, font):
        if font and font.startswith('custom:') and font[7:] in self.custom:
            return self.custom[font[7:]]
        if font in ('helvetica', 'helvetica-bold'):
            return self._ready[font]
        file = 'Archivo-Bold.ttf' if font == 'archivo-bold' else 'Archivo-Regular.ttf'
        if file not in self._ready:
            path = self.folder / file
            if not path.is_file():
                raise UserError(f'{path} is missing. Keep the companion folder next to the fonts folder it came with.')
            self._ready[file] = FontMetrics(path.read_bytes())
        return self._ready[file]


FONT_LABELS = {'archivo': 'Archivo', 'archivo-bold': 'Archivo Bold', 'helvetica': 'Helvetica', 'helvetica-bold': 'Helvetica Bold'}


def font_label(font, custom):
    """custom maps the names of the user's own font files to their metrics."""
    if font in FONT_LABELS:
        return FONT_LABELS[font]
    name = (font or '').removeprefix('custom:')
    return re.sub(r'(?i)\.(ttf|otf)\Z', '', name) if name in custom else 'chosen'
