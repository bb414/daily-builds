"""Writing the print file (the companion's version of app/src/model/09-write.js).

Each source page becomes a form XObject clipped to its chosen box and placed with the
plan's matrix. Nothing is redrawn or turned into pictures, so text stays sharp and
searchable. Photos go in as they are (JPEG) or as lossless pictures (PNG, flattened onto
white). Marks are drawn with the two built-in Helvetica fonts.
"""

import datetime
import io
import math
import zlib

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (ArrayObject, DecodedStreamObject, DictionaryObject, EncodedStreamObject, FloatObject,
                           NameObject, NumberObject, TextStringObject)

from .files import safe_text
from .units import half_turn_matrix, multiply, truthy

INK = {'k': [0, 0, 0], 'g': [0.42, 0.44, 0.47], 'm': [0.894, 0, 0.486], 'c': [0, 0.624, 0.89], 'w': [1, 1, 1]}

# Advance widths (thousandths of the font size) of ASCII 32 to 126, from the Adobe AFM files.
HELVETICA = [
    278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500, 556, 556, 278, 556,
    556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
]
HELVETICA_BOLD = [
    278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556, 556, 556,
    556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722, 778,
    667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556, 611, 556, 333, 611,
    611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556, 556, 500, 389, 280, 389, 584,
]


class WriteError(Exception):
    """The print file could not be made, explained in plain words."""


def text_width(s, size, bold=False):
    """Width of text already passed through safe_text, in points."""
    table = HELVETICA_BOLD if bold else HELVETICA
    return sum(table[ord(ch) - 32] for ch in s) * size / 1000


def fmt(v):
    """A number as PDF content wants it: short, no exponent, no -0."""
    v = float(v)
    if v == int(v) and abs(v) < 1e15:
        return str(int(v))
    s = ('%.5f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def pdf_string(s):
    return '(' + s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'


def _stream(writer, data, entries, compress=True):
    stream = DecodedStreamObject()
    stream.set_data(data)
    stream.update({NameObject(k): v for k, v in entries.items()})
    return writer._add_object(stream.flate_encode() if compress else stream)


def page_content(page):
    """The page's content streams, decoded and joined."""
    contents = page.get('/Contents')
    if contents is None:
        return b''
    contents = contents.get_object()
    parts = contents if isinstance(contents, ArrayObject) else [contents]
    return b'\n'.join(part.get_object().get_data() for part in parts)


def embed_page(writer, page, box):
    """A source page as a form XObject showing just its box, or None when it has nothing
    that can be drawn (it then prints blank, as in the browser)."""
    try:
        content = page_content(page)
        if not content.strip():
            return None
        res = page.get('/Resources')
        resources = res.clone(writer) if res is not None else DictionaryObject()
        x0, y0, x1, y1 = box
        return _stream(writer, content, {
            '/Type': NameObject('/XObject'), '/Subtype': NameObject('/Form'),
            '/BBox': ArrayObject([FloatObject(v) for v in (x0, y0, x1, y1)]),
            '/Matrix': ArrayObject([NumberObject(1), NumberObject(0), NumberObject(0), NumberObject(1), FloatObject(-x0), FloatObject(-y0)]),
            '/Resources': resources,
        })
    except Exception:
        return None


def embed_image(writer, data, kind):
    """A photo as an image XObject: JPEG passed straight through, anything else decoded."""
    im = Image.open(io.BytesIO(data))
    w, h = im.size
    entries = {'/Type': NameObject('/XObject'), '/Subtype': NameObject('/Image'), '/Width': NumberObject(w),
               '/Height': NumberObject(h), '/BitsPerComponent': NumberObject(8)}
    if kind == 'jpeg':
        space = {'L': '/DeviceGray', 'CMYK': '/DeviceCMYK'}.get(im.mode, '/DeviceRGB')
        entries.update({'/ColorSpace': NameObject(space), '/Filter': NameObject('/DCTDecode')})
        if space == '/DeviceCMYK':
            entries['/Decode'] = ArrayObject([NumberObject(v) for v in (1, 0, 1, 0, 1, 0, 1, 0)])
        stream = EncodedStreamObject()
        stream._data = bytes(data)
        stream.update({NameObject(k): v for k, v in entries.items()})
        return writer._add_object(stream)
    if im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info):
        rgba = im.convert('RGBA')
        flat = Image.new('RGB', im.size, (255, 255, 255))
        flat.paste(rgba, mask=rgba.split()[3])
    else:
        flat = im.convert('RGB')
    entries.update({'/ColorSpace': NameObject('/DeviceRGB'), '/Filter': NameObject('/FlateDecode')})
    stream = EncodedStreamObject()
    stream._data = zlib.compress(flat.tobytes(), 6)
    stream.update({NameObject(k): v for k, v in entries.items()})
    return writer._add_object(stream)


def _font(writer, base):
    font = DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                             NameObject('/BaseFont'): NameObject(base), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')})
    return writer._add_object(font)


def _colour(c, op):
    r, g, b = INK.get(c) or INK['k']
    return '%s %s %s %s' % (fmt(r), fmt(g), fmt(b), op)


def mark_ops(mk, W, H, turned):
    """Content operators for one mark (a line, a rectangle or a line of text)."""
    def P(x, y):
        return (W - x, H - y) if turned else (x, y)

    if mk['t'] == 'line':
        x1, y1 = P(mk['x1'], mk['y1'])
        x2, y2 = P(mk['x2'], mk['y2'])
        dash = ' '.join(fmt(v) for v in (mk.get('dash') or []))
        return ['q', _colour(mk['c'], 'RG'), fmt(mk['w']) + ' w', '[' + dash + '] 0 d',
                '%s %s m %s %s l S' % (fmt(x1), fmt(y1), fmt(x2), fmt(y2)), 'Q']
    if mk['t'] == 'rect':
        x, y = mk['x'], mk['y']
        if turned:
            x, y = W - mk['x'] - mk['w'], H - mk['y'] - mk['h']
        ops = ['q', _colour(mk['c'], 'RG'), fmt(mk['lw']) + ' w']
        if mk.get('fill'):
            ops.append(_colour(mk['fill'], 'rg'))
        ops.append('%s %s %s %s re %s' % (fmt(x), fmt(y), fmt(mk['w']), fmt(mk['h']), 'B' if mk.get('fill') else 'S'))
        return ops + ['Q']
    if mk['t'] == 'text':
        s = safe_text(mk['text'])
        width = text_width(s, mk['s'], mk.get('b'))
        r = ((mk['r'] + (180 if turned else 0)) % 360 + 360) % 360
        shift = width / 2 if mk['a'] == 'center' else (width if mk['a'] == 'right' else 0)
        rad = (r * math.pi) / 180
        ax, ay = P(mk['x'], mk['y'])
        x = ax - shift * math.cos(rad)
        y = ay - shift * math.sin(rad)
        cos, sin = math.cos(rad), math.sin(rad)
        return ['q', 'BT', _colour(mk['c'], 'rg'), ('/F2 ' if mk.get('b') else '/F1 ') + fmt(mk['s']) + ' Tf',
                ' '.join(fmt(v) for v in (cos, sin, -sin, cos, x, y)) + ' Tm', pdf_string(s) + ' Tj', 'ET', 'Q']
    return []


def write_plan(plan, pages, sources, sides=None, turn_sides=False, title='', date=None):
    """Make the print PDF for a plan and return its bytes.

    pages are the plan's pages (from page_list and apply_order); sources has one entry per
    file, from SourceFile.source(): {'kind': 'pdf', 'pages': [pypdf pages]},
    {'kind': 'image', 'bytes': ..., 'type': 'jpeg' | 'png'} or {'kind': 'raster', 'images':
    page index -> JPEG bytes}. sides lists the plan's sides to print, in order (-1 for an
    empty side); turn_sides gives every side a half turn (for backs fed in the other way).
    """
    writer = PdfWriter()
    W = plan['sheet']['w']
    H = plan['sheet']['h']
    order = list(range(len(plan['sides']))) if sides is None else list(sides)
    side_list = [plan['sides'][i] if i >= 0 else None for i in order]

    # embed each page once, file by file
    needed = sorted({it['page'] for side in side_list if side for it in side['items'] if it['page'] >= 0})
    by_file = {}
    for pi in needed:
        by_file.setdefault(pages[pi]['file'], []).append(pi)
    embeds = {}
    for f in sorted(by_file):
        group = by_file[f]
        src = sources[f] if 0 <= f < len(sources) else None
        if not src:
            raise WriteError('The file for page ' + str(group[0] + 1) + ' is not open any more.')
        shared = embed_image(writer, src['bytes'], src['type']) if src['kind'] == 'image' else None
        for pi in group:
            if shared is not None:
                embeds[pi] = (shared, True)
            elif src['kind'] == 'raster':
                embeds[pi] = (embed_image(writer, src['images'][pages[pi]['index']], 'jpeg'), True)
            else:
                ref = embed_page(writer, src['pages'][pages[pi]['index']], pages[pi]['box'])
                embeds[pi] = (ref, False) if ref is not None else None

    fonts = DictionaryObject({NameObject('/F1'): _font(writer, '/Helvetica'), NameObject('/F2'): _font(writer, '/Helvetica-Bold')})
    turn = half_turn_matrix(W, H) if turn_sides else None
    for side in side_list:
        page = writer.add_blank_page(W, H)
        if not side:
            continue
        ops = []
        names = {}
        for it in side['items']:
            em = embeds.get(it['page']) if it['page'] >= 0 else None
            if not em:
                continue
            ref, image = em
            key = ref.idnum
            if key not in names:
                names[key] = ('/Im' if image else '/Fm') + str(len(names) + 1)
            ops.append('q')
            if truthy(it.get('clip')):
                x, y, w, h = it['clip']
                if turn:
                    x, y = W - x - w, H - y - h
                ops.append('%s %s %s %s re W n' % (fmt(x), fmt(y), fmt(w), fmt(h)))
            m = multiply(turn, it['m']) if turn else it['m']
            ops.append(' '.join(fmt(v) for v in m) + ' cm')
            if image:
                p = pages[it['page']]
                ops.append('%s 0 0 %s 0 0 cm' % (fmt(p['w']), fmt(p['h'])))
            ops.append(names[key] + ' Do')
            ops.append('Q')
        for mk in side['marks']:
            ops.extend(mark_ops(mk, W, H, turn is not None))
        xobjects = DictionaryObject()
        for em in embeds.values():
            if em and em[0].idnum in names:
                xobjects[NameObject(names[em[0].idnum])] = em[0]
        page[NameObject('/Resources')] = DictionaryObject({NameObject('/Font'): fonts, NameObject('/XObject'): xobjects})
        page[NameObject('/Contents')] = _stream(writer, '\n'.join(ops).encode('latin-1'), {})

    when = (date or datetime.datetime.now(datetime.timezone.utc)).strftime("D:%Y%m%d%H%M%S+00'00'")
    writer.add_metadata({'/Title': TextStringObject(safe_text(title or 'Print file')), '/Creator': 'Fold here',
                         '/Producer': 'Fold here with pypdf', '/CreationDate': when, '/ModDate': when})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
