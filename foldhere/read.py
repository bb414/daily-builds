"""Reading real files: PDFs with pypdf, photos with Pillow, office files through LibreOffice.

This follows the browser app's reader (app/src/ui/02-read.js): the same checks, the same
plain notes, and the same facts measured on each page, so a file reads the same way in both.
pypdfium2 is optional; with it, pages are checked for blank space and ink near the edges,
and a PDF that pypdf cannot read is printed from 200 dpi pictures of its pages.
"""

import io
import logging
import math
import re
import shutil
import subprocess
import tempfile
import warnings
from pathlib import Path

import pypdf
from PIL import Image, ImageChops

from .files import image_page, jpeg_info, pdf_quick_facts, png_info, sniff
from .units import JS_S, js_round, math_round, norm_turn

try:
    import pypdfium2 as pdfium
except ImportError:  # optional: blank-page checks, thumbnails and rescuing damaged files
    pdfium = None

logging.getLogger('pypdf').setLevel(logging.CRITICAL)

IMAGE_TYPES = ['jpeg', 'png', 'gif', 'webp', 'avif']
OFFICE_EXTENSIONS = ('.docx', '.pptx', '.odt', '.odp', '.doc', '.ppt', '.rtf')
PICTURE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.gif', '.webp', '.avif', '.tif', '.tiff', '.bmp', '.heic', '.heif')
RASTER_DPI = 200


class ReadError(Exception):
    """A file that cannot be used, with the reason in plain words."""


class SourceFile:
    """One file as read: its pages in the model's shape, notes for the reader, and whatever
    the writer needs to draw its pages again."""

    def __init__(self, name, size, kind='pdf'):
        self.name = name
        self.size = size
        self.kind = kind            # 'pdf', 'image' or 'raster' (pictures of a PDF's pages)
        self.pages = []
        self.notes = []
        self.rejected = False
        self.needs_password = False
        self.why = ''
        self.page_objects = []      # pypdf pages, for 'pdf'
        self.image_bytes = None     # for 'image'
        self.image_type = 'jpeg'
        self.raster_data = None     # PDF bytes pdfium can open, for 'raster'
        self.password = None
        self._raster_doc = None

    def model(self):
        return {'name': self.name, 'kind': 'pdf' if self.kind == 'pdf' else 'image', 'pages': self.pages}

    def source(self):
        if self.kind == 'pdf':
            return {'kind': 'pdf', 'pages': self.page_objects}
        if self.kind == 'raster':
            return {'kind': 'raster', 'images': _Pictures(self)}
        return {'kind': 'image', 'bytes': self.image_bytes, 'type': self.image_type}

    def picture(self, index):
        """A JPEG of one page at 200 dots per inch (made when needed, as the app does)."""
        if self._raster_doc is None:
            self._raster_doc = pdfium.PdfDocument(self.raster_data, password=self.password or None)
        img = self._raster_doc[index].render(scale=RASTER_DPI / 72).to_pil().convert('RGB')
        buf = io.BytesIO()
        img.save(buf, 'JPEG', quality=88)
        return buf.getvalue()


class _Pictures:
    def __init__(self, rec):
        self.rec = rec

    def __getitem__(self, index):
        return self.rec.picture(index)


def rejected(name, size, why, needs_password=False):
    rec = SourceFile(name, size)
    rec.rejected = True
    rec.needs_password = needs_password
    rec.why = why
    return rec


# ------------------------------------------------------------------ any file

def read_path(path, password=None, measure=True, workdir=None):
    """Read a file from disk. Office files are turned into PDF with LibreOffice first."""
    path = Path(path)
    try:
        if path.suffix.lower() in OFFICE_EXTENSIONS:
            with tempfile.TemporaryDirectory(dir=workdir) as tmp:
                pdf = convert_office(path, tmp)
                rec = read_bytes(path.name, pdf.read_bytes(), password, measure)
            if not rec.rejected:
                rec.notes.insert(0, {'bad': False, 'text': 'Turned into a PDF with LibreOffice first: check the pages look as they should.'})
            return rec
        data = path.read_bytes()
    except ReadError as err:
        return rejected(path.name, 0, str(err))
    except OSError as err:
        return rejected(path.name, 0, 'This file could not be read (' + (err.strerror or str(err)) + ').')
    return read_bytes(path.name, data, password, measure)


def read_bytes(name, data, password=None, measure=True):
    kind = sniff(data, name)
    try:
        if kind['type'] == 'pdf':
            return read_pdf(name, data, password, measure)
        if kind['type'] in IMAGE_TYPES:
            return read_image(name, data, kind['type'])
        if kind['type'] in ('unknown', 'heic'):
            # other pictures (TIFF, BMP, HEIC with a plug-in) open if Pillow knows them
            rec = read_image(name, data, 'other')
            if not rec.rejected:
                return rec
    except Exception as err:  # a file that trips up a library is refused, not a crash
        return rejected(name, len(data), 'Something in this file stopped it being read (' + (str(err) or type(err).__name__) + ').')
    return rejected(name, len(data), kind.get('why') or 'Fold here cannot read this kind of file.')


def convert_office(path, workdir):
    """Turn an office file into a PDF with LibreOffice and return the PDF's path."""
    path = Path(path)
    exe = shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:
        raise ReadError('This is an office file, and LibreOffice is not installed here to turn it into a PDF. '
                        'Save it as PDF first (File, Save as or Export, then PDF) and lay out the PDF.')
    profile = Path(workdir) / 'profile'
    cmd = [exe, '-env:UserInstallation=' + profile.resolve().as_uri(), '--headless', '--convert-to', 'pdf', '--outdir', str(workdir), str(path.resolve())]
    try:
        subprocess.run(cmd, capture_output=True, timeout=240, check=False)
    except (OSError, subprocess.TimeoutExpired):
        pass
    out = Path(workdir) / (path.stem + '.pdf')
    if not out.exists():
        raise ReadError('LibreOffice could not turn this into a PDF. Open it and save it as PDF yourself, then lay out the PDF.')
    return out


# ------------------------------------------------------------------ PDFs

def _open_pypdf(data):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
            return reader, None
    except Exception as err:
        return None, err


def _pypdf_pages(reader):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            return list(reader.pages)
    except Exception:
        return []


_OBJ = re.compile(rb'(?<![0-9])([0-9]+)\s+([0-9]+)\s+obj\b')
_CATALOG = re.compile(rb'(?<![0-9])([0-9]+)\s+([0-9]+)\s+obj\s*<<(?:(?!endobj).){0,600}?/Type\s*/Catalog\b', re.S)


def repair_cut_short(data):
    """Give a file that stops part way the ending it lacks, so its surviving objects can be
    found again: drop the half-written object at the end, then add a trailer naming the
    document's catalog and a cross-reference pointer that makes readers rebuild the index."""
    end = data.rfind(b'endobj')
    numbers = [int(m.group(1)) for m in _OBJ.finditer(data)]
    if end < 0 or not numbers:
        return None
    whole = data[:end + 6]
    catalogs = list(_CATALOG.finditer(whole))
    root = b' /Root %s %s R' % (catalogs[-1].group(1), catalogs[-1].group(2)) if catalogs else b''
    return whole + b'\ntrailer\n<< /Size %d%s >>\nstartxref\n0\n%%%%EOF\n' % (max(numbers) + 1, root)


def _get(obj, key, default=None):
    """A dictionary entry with any indirect reference followed."""
    value = obj.get(key)
    return default if value is None else value.get_object()


def _box(page, key):
    try:
        value = _get(page, key)
        if value is None:
            return None
        value = [float(v) for v in value]
        return value if len(value) == 4 and all(math.isfinite(v) for v in value) else None
    except Exception:
        return None


def _rotation(page):
    try:
        r = int(float(_get(page, '/Rotate', 0) or 0))
    except Exception:
        return 0
    return norm_turn(r) if r % 90 == 0 else 0


def _open_pdfium(data, password):
    if pdfium is None:
        return None, None
    try:
        return pdfium.PdfDocument(data, password=password or None), None
    except Exception as err:
        return None, err


def _password_refused(name, data, password):
    return rejected(name, len(data), 'That password did not open it. Try again, or ask whoever sent it for an unlocked copy.' if password
                    else 'This PDF needs a password to open. Give it with --password to lay it out; it is only used here, on this computer.', True)


PRINTING_OFF = ('Whoever made this PDF turned printing off, so Fold here will not lay it out for printing. '
                'Ask them for a copy that can be printed.')


def _printing_allowed(reader):
    """Bit 3 of /P says whether printing is allowed (the owner's password overrides it)."""
    try:
        return bool(int(reader.trailer['/Encrypt'].get_object().get('/P', -1)) & 4)
    except Exception:  # no readable permissions: printing is not forbidden
        return True


def read_pdf(name, data, password=None, measure=True):
    quick = pdf_quick_facts(data)
    rec = SourceFile(name, len(data), 'pdf')
    rec.password = password
    readable = data
    reader, lib_err = _open_pypdf(data)
    pages = _pypdf_pages(reader) if reader is not None and not reader.is_encrypted else []
    if reader is None or (not reader.is_encrypted and not pages):
        repaired = repair_cut_short(data)
        if repaired:
            again, _ = _open_pypdf(repaired)
            if again is not None and (again.is_encrypted or _pypdf_pages(again)):
                reader, readable = again, repaired
    locked = False
    if reader is not None and reader.is_encrypted:
        try:
            opened = reader.decrypt(password or '')
        except Exception:  # an encryption pypdf cannot undo here: pdfium may manage
            opened = None
        if opened == pypdf.PasswordType.NOT_DECRYPTED:
            return _password_refused(name, data, password)
        if opened == pypdf.PasswordType.USER_PASSWORD and not _printing_allowed(reader):
            return rejected(name, len(data), PRINTING_OFF)
        locked = opened is not None and not password
        if opened is None:
            reader = None
    pages = _pypdf_pages(reader) if reader is not None else []
    jsdoc, js_err = _open_pdfium(readable, password)
    if pages:
        rec.page_objects = pages
        rec.pages = [{'media': _box(p, '/MediaBox'), 'crop': _box(p, '/CropBox'), 'trim': _box(p, '/TrimBox'),
                      'rotate': _rotation(p), 'facts': {}} for p in pages]
        if jsdoc is not None and len(jsdoc) != len(pages):
            rec.notes.append({'bad': False, 'text': "The file's page list and its pages disagree; " + str(len(pages)) + ' pages were found.'})
        if locked:
            rec.notes.append({'bad': False, 'text': 'This PDF is locked against changes (it opens without a password but forbids editing). '
                              'It can still be printed, so Fold here opens it just to lay it out: the text stays sharp and searchable.'})
    elif jsdoc is not None and len(jsdoc) > 0:
        # locked in a way pypdf cannot undo, or damaged: print from detailed pictures of the pages
        rec.kind = 'raster'
        rec.raster_data = readable
        for i in range(len(jsdoc)):
            w, h = jsdoc[i].get_size()
            rec.pages.append({'media': [0, 0, js_round(w, 3), js_round(h, 3)], 'crop': None, 'trim': None, 'rotate': 0, 'facts': {}})
        rec.notes.append({'bad': False, 'text': 'This PDF is locked against changes (it opens without a password but forbids editing). It can still be printed, '
                          'so Fold here prints it from detailed pictures of its pages (200 dots per inch): it will look the same, but the text cannot be searched in the print file.'
                          if quick['encrypted'] else
                          'This PDF is damaged, so Fold here prints it from pictures of its pages (200 dots per inch). Check every page is there.'})
    else:
        if js_err is not None and 'password' in str(js_err).lower():
            return _password_refused(name, data, password)
        if reader is not None and not quick['cutShort'] and (jsdoc is None or len(jsdoc) == 0):
            return rejected(name, len(data), 'This PDF has no pages in it. It may have been saved before anything was added.')
        return rejected(name, len(data), 'This PDF is cut short (it stops part way, probably an interrupted download) and no pages could be rescued. Download it again.'
                        if quick['cutShort'] else 'This PDF is too damaged to open.' + (' It may not have finished downloading.' if lib_err else ''))
    if quick['cutShort']:
        n = len(rec.pages)
        rec.notes.append({'bad': True, 'text': 'This file stops part way (it has no proper ending), probably an interrupted download. ' + str(n) +
                          (' page was' if n == 1 else ' pages were') + ' rescued: check nothing is missing.'})
    if measure:
        for i in range(len(rec.pages)):
            try:
                measure_page(rec, i, jsdoc)
            except Exception:  # a page that cannot be measured simply has no facts
                pass
    if jsdoc is not None:
        jsdoc.close()
    return rec


# ------------------------------------------------------------------ measuring pages

def ink_facts(img):
    """Whether a small picture of a page is blank, and how near its edges anything is."""
    w, h = img.size
    if not w or not h:
        return {}
    channels = [c.point(lambda v: 255 if v < 232 else 0) for c in img.convert('RGB').split()]
    mask = ImageChops.lighter(ImageChops.lighter(channels[0], channels[1]), channels[2])
    count = mask.histogram()[255]
    box = mask.getbbox()
    if count < w * h * 0.0004 or not box:
        return {'blank': True, 'ink': None}
    min_x, min_y, max_x1, max_y1 = box
    return {'blank': False, 'ink': [js_round(min_x / w, 4), js_round(1 - max_y1 / h, 4), js_round(max_x1 / w, 4), js_round(1 - min_y / h, 4)]}


def text_sizes(page):
    """(text, size) for each run of text, size measured like pdf.js does it: the font size
    times the vertical scale of the text matrix combined with the current transform. Running
    headers, footers and page numbers (in the top 4% or bottom 7% of an upright page) are
    left out: they are not what anyone reads the page for."""
    runs = []
    try:
        box = [float(v) for v in page.cropbox]
    except Exception:
        box = None
    upright = (int(page.get('/Rotate', 0) or 0) % 180) == 0

    def visit(txt, cm, tm, font, font_size):
        if not txt:
            return
        c = cm[0] * tm[2] + cm[2] * tm[3]
        d = cm[1] * tm[2] + cm[3] * tm[3]
        y = cm[1] * tm[4] + cm[3] * tm[5] + cm[5]
        if box and upright:
            h = box[3] - box[1]
            if h > 0 and (y < box[1] + 0.07 * h or y > box[3] - 0.04 * h):
                return
        runs.append((txt, abs(font_size or 0) * math.hypot(c, d)))

    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        page.extract_text(visitor_text=visit)
    return runs


def _js_key_order(keys):
    """The order JavaScript lists an object's keys in: whole numbers first, then the rest as added."""
    whole = sorted(k for k in keys if k == int(k) and 0 <= k < 2 ** 32 - 1)
    return whole + [k for k in keys if k not in whole]


def text_facts(runs):
    by_size = {}
    chars = 0
    smallest = None
    for txt, size in runs:
        s = re.sub(JS_S + '+', '', txt)
        if not s:
            continue
        if not size > 1.5:
            continue
        n = len(s.encode('utf-16-le')) // 2
        key = math_round(size * 2) / 2
        by_size[key] = by_size.get(key, 0) + n
        chars += n
        if n >= 4 and (smallest is None or size < smallest):  # page numbers are not reading text
            smallest = size
    facts = {}
    # the main text size only means something on a page with some real text (a slide has enough)
    if chars >= 60:
        body = None
        best = 0
        for k in _js_key_order(list(by_size)):
            if by_size[k] > best:
                best = by_size[k]
                body = k
        facts['body'] = body
    if chars >= 20 and smallest is not None:
        facts['smallest'] = js_round(smallest, 2)
    facts['chars'] = chars
    return facts


def largest_image(page):
    try:
        res = _get(page, '/Resources')
        xo = _get(res, '/XObject') if res is not None else None
        if xo is None:
            return None
        best = None
        for ref in xo.values():
            obj = ref.get_object()
            if _get(obj, '/Subtype') != '/Image':
                continue
            pw = int(_get(obj, '/Width', 0))
            ph = int(_get(obj, '/Height', 0))
            if not best or pw * ph > best[0] * best[1]:
                best = [pw, ph]
        return best if best and best[0] >= 300 else None
    except Exception:
        return None


def measure_page(rec, i, jsdoc=None):
    facts = rec.pages[i]['facts']
    if rec.kind == 'image':
        return
    if jsdoc is not None and i < len(jsdoc):
        page = jsdoc[i]
        w, h = page.get_size()
        thumb = page.render(scale=240 / max(w, h)).to_pil()
        facts.update(ink_facts(thumb))
    if rec.kind != 'pdf':
        return
    facts.update(text_facts(text_sizes(rec.page_objects[i])))
    big = largest_image(rec.page_objects[i])
    if big and facts['chars'] < 40:
        facts['imgPx'] = [big[1], big[0]] if rec.pages[i]['rotate'] % 180 else big
        facts['imgShare'] = 1


# ------------------------------------------------------------------ photos

def read_image(name, data, kind):
    rec = SourceFile(name, len(data), 'image')
    rec.image_bytes = data
    width = height = 0
    orientation = 1
    dpi = None
    if kind == 'jpeg':
        info = jpeg_info(data)
        width, height, orientation, dpi = info['width'], info['height'], info['orientation'], info['dpi']
        if orientation != 1:
            rec.notes.append({'bad': False, 'text': 'The camera saved this photo on its side with a note to turn it; it is turned the right way up.'})
    elif kind == 'png':
        info = png_info(data)
        width, height, dpi = info['width'], info['height'], info['dpi']
        rec.image_type = 'png'
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            im = Image.open(io.BytesIO(data))
            im.load()
    except Exception:
        return rejected(name, len(data), 'This picture could not be opened. It may be damaged, or in a format Fold here cannot read.')
    if kind not in ('jpeg', 'png'):
        # GIF, WebP and others are redrawn as PNG for the print file
        if getattr(im, 'n_frames', 1) > 1:
            im.seek(0)
        keep_alpha = im.mode in ('RGBA', 'LA', 'PA') or (im.mode == 'P' and 'transparency' in im.info)
        buf = io.BytesIO()
        im.convert('RGBA' if keep_alpha else 'RGB').save(buf, 'PNG')
        rec.image_bytes = buf.getvalue()
        rec.image_type = 'png'
        width, height = im.size
    if not width or not height:
        width, height = im.size
    if not width or not height:
        return rejected(name, len(data), 'This picture could not be opened. It may be damaged, or in a format Fold here cannot read.')
    rec.pages = [image_page(width, height, orientation, dpi)]
    if max(width, height) < 900:
        rec.notes.append({'bad': False, 'text': 'This picture is small (' + str(width) + ' x ' + str(height) + ' pixels), so it will look soft printed large.'})
    return rec
