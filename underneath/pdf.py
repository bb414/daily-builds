"""PDFs: reading words and ink, sealing redacted copies, checking redactions.

This is the Python side of the app's app/src/ui-pdf.js, ui-seal.js and
ui-check.js. pdfium (through pypdfium2) reads each character with its box
and draws the pages; pypdf reads the rest of the file's structure (comments,
forms, attachments, bookmarks and so on) and writes the sealed copy.

Coordinates are PDF points with the origin at the bottom left, as in the
app. A page turned with /Rotate is drawn turned, boxes are mapped through
the turn, and a rebuilt page keeps the original page box and turn so its
picture and its invisible words line up in any reader.
"""

import ctypes
import io
import math

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import ImageDraw, ImageFont
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, StreamObject)

from . import js
from .docx import decode_uri_component_safe
from .finders import char_width, find_all, find_statement_rows
from .page import (MARKUP, box_overlap, boxes_for_range, build_page_text, chars_covered, classify_ink, column_finder,
                   ink_findings, ink_stats, kept_runs, kind_short, page_chars, page_words, parse_page_list,
                   pdf_inventory_items, pdf_version_ends, rescue_pdf, sample_lums, template_rect, union_box, word_classes,
                   words_dropped)

KEEP_PAGE_KEYS = ('/Type', '/Parent', '/MediaBox', '/CropBox', '/BleedBox', '/TrimBox', '/ArtBox', '/Rotate', '/Resources',
                  '/Contents', '/UserUnit', '/Group', '/Annots')
LOCKED = 'This PDF is locked with a password. Give it with --password to open it; it stays on this computer.'
WRONG_PASSWORD = 'That password did not open it. Check it and try again.'
DAMAGED = 'This PDF could not be read: its structure is damaged or it is cut short.'


class PdfProblem(Exception):
    """A PDF that cannot be read, with the reason in plain English."""

    def __init__(self, message, locked=False):
        super().__init__(message)
        self.locked = locked


def open_pdf(data, password=None):
    """pdfium's view of a PDF, set up to draw form fields; PdfProblem with
    the app's wording when it cannot be opened."""
    try:
        doc = pdfium.PdfDocument(data, password=password or None)
    except pdfium.PdfiumError as e:
        if getattr(e, 'err_code', None) == pdfium_c.FPDF_ERR_PASSWORD:
            raise PdfProblem(WRONG_PASSWORD if password else LOCKED, locked=True) from None
        raise PdfProblem(DAMAGED) from None
    try:
        doc.init_forms()
    except Exception:  # no form support for this file: fields simply are not drawn
        pass
    return doc


# ------------------------------------------------------------ geometry

class View:
    """Maps PDF points on a page to pixels of the page as shown: turned by
    its /Rotate, top-left origin, ``px_w`` by ``px_h`` pixels."""

    def __init__(self, box, rotation, px_w=None, px_h=None):
        self.x0, self.y0, self.x1, self.y1 = box
        self.rot = rotation % 360
        w, h = self.x1 - self.x0, self.y1 - self.y0
        self.width, self.height = (h, w) if self.rot in (90, 270) else (w, h)
        self.px_w = px_w or self.width
        self.px_h = px_h or self.height
        self.sx, self.sy = self.px_w / self.width, self.px_h / self.height

    def to_px(self, x, y):
        if self.rot == 0:
            u, v = x - self.x0, self.y1 - y
        elif self.rot == 90:
            u, v = y - self.y0, x - self.x0
        elif self.rot == 180:
            u, v = self.x1 - x, y - self.y0
        else:
            u, v = self.y1 - y, self.x1 - x
        return u * self.sx, v * self.sy

    def to_pdf(self, px, py):
        u, v = px / self.sx, py / self.sy
        if self.rot == 0:
            return self.x0 + u, self.y1 - v
        if self.rot == 90:
            return self.x0 + v, self.y0 + u
        if self.rot == 180:
            return self.x1 - u, self.y0 + v
        return self.x1 - v, self.y1 - u

    def rect(self, r):
        """A box in points as [x0, y0, x1, y1] in pixels (toViewRect)."""
        a, b = self.to_px(r[0], r[1]), self.to_px(r[2], r[3])
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]

    def pdf_rect(self, r):
        a, b = self.to_pdf(r[0], r[1]), self.to_pdf(r[2], r[3])
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]

    def image_matrix(self):
        """The cm matrix that puts a picture of the page as shown back over
        the page box in user space (undoing the turn)."""
        w, h = self.x1 - self.x0, self.y1 - self.y0
        return {0: [w, 0, 0, h, self.x0, self.y0], 90: [0, h, -w, 0, self.x0 + w, self.y0],
                180: [-w, 0, 0, -h, self.x1, self.y1], 270: [0, -h, w, 0, self.x0, self.y1]}[self.rot]


def page_view(page, px_w=None, px_h=None):
    box = page.get_cropbox()
    return View(box, page.get_rotation(), px_w, px_h)


# ------------------------------------------------------------ words with their places

def page_items(textpage):
    """pdfium's characters, joined into runs shaped like pdf.js text items
    but carrying each character's own box: consecutive characters on one
    baseline with no gap wider than 0.12 of the font size. Characters pdfium
    made up (spaces and line ends between pieces of text) are left out:
    build_page_text puts its own in."""
    tp = textpage.raw
    n = pdfium_c.FPDFText_CountChars(tp)
    items, cur = [], None
    x, y = ctypes.c_double(), ctypes.c_double()
    loose, mat = pdfium_c.FS_RECTF(), pdfium_c.FS_MATRIX()
    i = 0
    while i < n:
        u = pdfium_c.FPDFText_GetUnicode(tp, i)
        if pdfium_c.FPDFText_IsGenerated(tp, i) == 1 or u in (0, 0xfffe, 0xffff) or u < 0x20:
            cur = None
            i += 1
            continue
        ch = chr(u)
        nxt = i + 1
        if 0xd800 <= u < 0xdc00 and nxt < n and 0xdc00 <= pdfium_c.FPDFText_GetUnicode(tp, nxt) < 0xe000:
            ch = js.from_units(ch + chr(pdfium_c.FPDFText_GetUnicode(tp, nxt)))
            nxt += 1
        pdfium_c.FPDFText_GetCharOrigin(tp, i, x, y)
        pdfium_c.FPDFText_GetLooseCharBox(tp, i, loose)
        pdfium_c.FPDFText_GetMatrix(tp, i, mat)
        fs = pdfium_c.FPDFText_GetFontSize(tp, i)
        scale = math.hypot(mat.c, mat.d) or math.hypot(mat.a, mat.b)
        size = fs * scale or (loose.top - loose.bottom) / 1.16 or 10
        ln = math.hypot(mat.a, mat.b) or 1
        ux, uy = mat.a / ln, mat.b / ln
        ox, oy = x.value, y.value
        if abs(uy) > 0.2:
            box = [loose.left, loose.bottom, loose.right, loose.top]
        elif ux >= 0:
            box = [loose.left, oy - size * 0.24, loose.right, oy + size * 0.92]
        else:
            box = [loose.left, oy - size * 0.92, loose.right, oy + size * 0.24]
        rotated = abs(uy) > 0.2
        if cur and cur['rotated'] == rotated and abs(cur['size'] - size) <= size * 0.01:
            if rotated:
                same = abs(cur['ux'] - ux) < 0.01 and abs(cur['uy'] - uy) < 0.01 and math.hypot(ox - cur['lx'], oy - cur['ly']) < size * 1.5
            else:
                gap = box[0] - cur['right']
                same = abs(oy - cur['y']) <= size * 0.01 and -size * 0.3 <= gap <= size * 0.12
            if not same:
                cur = None
        else:
            cur = None
        if cur is None:
            cur = {'x': ox, 'y': oy, 'size': size, 'ux': ux, 'uy': uy, 'rotated': rotated, 'chars': [], 'right': box[2], 'lx': ox, 'ly': oy}
            items.append(cur)
        cur['chars'].append((ch, box))
        cur['right'], cur['lx'], cur['ly'] = box[2], ox, oy
        i = nxt
    out = []
    for it in items:
        s, ux, uy = it['size'], it['ux'], it['uy']
        width = (it['right'] - it['x']) if not it['rotated'] else math.hypot(it['lx'] - it['x'], it['ly'] - it['y']) + s * 0.5
        out.append({'str': ''.join(c for c, _ in it['chars']), 'transform': [s * ux, s * uy, -s * uy, s * ux, it['x'], it['y']],
                    'width': width, 'height': s, 'chars': it['chars']})
    return out


def page_text(page):
    tp = page.get_textpage()
    try:
        return build_page_text(page_items(tp))
    finally:
        tp.close()


def render(page, scale, forms=True):
    """The page drawn as people see it: white paper, annotations and form
    fields drawn, turned by its /Rotate."""
    bm = page.render(scale=scale, fill_color=(255, 255, 255, 255), draw_annots=True, may_draw_forms=forms)
    img = bm.to_pil().convert('RGB')
    bm.close()
    return img


def _lum(rgb, w, x, y):
    i = (y * w + x) * 3
    return (0.2126 * rgb[i] + 0.7152 * rgb[i + 1] + 0.0722 * rgb[i + 2]) / 255


def read_page(doc, index, with_ink=True, detail=1):
    """One page: its words with their places, and what a reader actually
    sees where each word sits (to catch words under boxes and words nobody
    can see)."""
    page = doc[index]
    try:
        v1 = page_view(page)
        text = page_text(page)
        p = {'index': index, 'w': v1.width, 'h': v1.height, 'rotate': v1.rot, 'view': v1, 'text': text, 'words': [], 'classes': [],
             'groups': [], 'annots': [], 'pageBox': [v1.x0, v1.y0, v1.x1, v1.y1], 'failed': False}
        if with_ink and js.trim(text['text']):
            scale = max(1, min(2, 1100 / max(v1.width, v1.height))) * detail
            img = render(page, scale)
            W, H = img.size
            rgb = img.tobytes()
            view = page_view(page, W, H)
            p['words'] = page_words(text)
            chars = page_chars(text)
            classes = [classify_ink(ink_stats(sample_lums(rgb, W, H, view.rect(c['box'])))) for c in chars]
            p['classes'] = word_classes(text, chars, classes)
            p['groups'] = ink_findings(text, p['words'], p['classes'], p['pageBox'])
            # Find the edges of the dark box each covered group sits under, so
            # words under one box are counted as one box.
            for g in p['groups']:
                if g['cls'] != 'covered':
                    continue
                r = view.rect(g['box'])
                cx, cy = js.js_round((r[0] + r[2]) / 2), js.js_round((r[1] + r[3]) / 2)

                def dark(px, py):
                    return 0 <= px < W and 0 <= py < H and _lum(rgb, W, px, py) < 0.5
                if not dark(cx, cy):
                    continue
                x0 = x1 = cx
                y0 = y1 = cy
                while dark(x0 - 1, cy):
                    x0 -= 1
                while dark(x1 + 1, cy):
                    x1 += 1
                while dark(cx, y0 - 1):
                    y0 -= 1
                while dark(cx, y1 + 1):
                    y1 += 1
                g['darkBox'] = view.pdf_rect([x0, y0, x1 + 1, y1 + 1])
        return p
    finally:
        page.close()


def ink_ok_chars(p):
    """False for each character nobody can see (covered, blank, off the page
    or too small): those are never written back as words."""
    if not p['words']:
        return None
    ok = [True] * len(p['text']['text'])
    for w, cls in zip(p['words'], p['classes']):
        if cls in ('covered', 'blank'):
            ok[w['start']:w['end']] = [False] * (w['end'] - w['start'])
    for g in p['groups']:
        if g['cls'] in ('offpage', 'tiny'):
            ok[g['start']:g['end']] = [False] * (g['end'] - g['start'])
    return ok


# ------------------------------------------------------------ what the file carries

def _get(d, key):
    """d[key] with any indirect reference followed, or None."""
    v = d.get(key) if isinstance(d, dict) else None
    return v.get_object() if v is not None and hasattr(v, 'get_object') else v


def _text(v):
    if v is None:
        return ''
    v = v.get_object() if hasattr(v, 'get_object') else v
    return str(v)


def _name(v):
    return str(v)[1:] if v is not None and str(v).startswith('/') else _text(v)


def _rect(a):
    try:
        r = [float(x) for x in _get(a, '/Rect')]
        return [min(r[0], r[2]), min(r[1], r[3]), max(r[0], r[2]), max(r[1], r[3])]
    except (TypeError, ValueError, IndexError):
        return None


def _annot_url(a):
    act = _get(a, '/A')
    if isinstance(act, dict) and _get(act, '/S') == '/URI':
        return _text(act.get('/URI'))
    return ''


def page_annots(page, number):
    out = []
    for ref in _get(page, '/Annots') or []:
        a = ref.get_object()
        if not isinstance(a, dict):
            continue
        out.append({'page': number, 'subtype': _name(a.get('/Subtype')), 'contents': _text(a.get('/Contents')),
                    'author': _text(a.get('/T')), 'url': _annot_url(a), 'rect': _rect(a)})
    return out


def _name_tree(node, out, depth=0):
    node = node.get_object() if node is not None else None
    if not isinstance(node, dict) or depth > 30:
        return out
    names = _get(node, '/Names') or []
    out += [_text(names[k]) for k in range(0, len(names) - 1, 2)]
    for kid in _get(node, '/Kids') or []:
        _name_tree(kid, out, depth + 1)
    return out


def _outline_titles(items, out):
    for it in items:
        if isinstance(it, list):
            _outline_titles(it, out)
        elif getattr(it, 'title', None):
            out.append(str(it.title))
    return out


def _form_fields(reader):
    out = []
    try:
        fields = reader.get_fields() or {}
    except Exception:  # a damaged form: nothing to list
        return out
    for name, f in fields.items():
        kids = _get(f, '/Kids') or []
        if any('/T' in k.get_object() for k in kids):
            continue
        v = _get(f, '/V')
        value = [_name(x) for x in v] if isinstance(v, list) else ('' if v is None else _name(v))
        out.append({'name': name, 'value': value})
    return out


def _hidden_layers(root):
    ocp = _get(root, '/OCProperties')
    if not isinstance(ocp, dict):
        return []
    d = _get(ocp, '/D') or {}
    base_off = _get(d, '/BaseState') == '/OFF'
    on = {k.idnum for k in _get(d, '/ON') or [] if hasattr(k, 'idnum')}
    off = {k.idnum for k in _get(d, '/OFF') or [] if hasattr(k, 'idnum')}
    out = []
    for ref in _get(ocp, '/OCGs') or []:
        idnum = getattr(ref, 'idnum', None)
        visible = not base_off
        if idnum in on:
            visible = True
        if idnum in off:
            visible = False
        if not visible:
            out.append(_text(ref.get_object().get('/Name')) or 'unnamed layer')
    return out


def _js_count(root):
    n = len(_name_tree(_get(_get(root, '/Names'), '/JavaScript'), []))
    act = _get(root, '/OpenAction')
    if isinstance(act, dict) and _get(act, '/S') == '/JavaScript':
        n += 1
    aa = _get(root, '/AA')
    if isinstance(aa, dict):
        n += sum(1 for k in aa if _get(_get(aa, k), '/S') == '/JavaScript')
    return n


def pdf_facts(doc, reader, latest_text):
    """What a PDF carries besides its visible words, in the shape the app's
    pdfInventoryItems takes (gathered by pdf.js there, by pypdf here)."""
    facts = {'annots': [], 'hiddenText': [], 'forms': [], 'attachments': [], 'outline': [], 'hiddenLayers': [], 'info': {},
             'xmp': False, 'js': 0, 'versions': 1, 'droppedWords': []}
    for p in doc.pages:
        facts['annots'] += p['annots']
        facts['hiddenText'] += [{'page': p['index'] + 1, 'text': g['text'], 'cls': g['cls']} for g in p['groups']]
    if reader is not None:
        root = reader.trailer['/Root'].get_object()
        for step in ('info', 'forms', 'attachments', 'outline', 'js', 'layers'):
            try:
                if step == 'info':
                    facts['info'] = {k[1:]: _text(v) for k, v in (reader.metadata or {}).items()}
                    facts['xmp'] = '/Metadata' in root
                elif step == 'forms':
                    facts['forms'] = _form_fields(reader)
                elif step == 'attachments':
                    facts['attachments'] = list(reader.attachments)
                elif step == 'outline':
                    facts['outline'] = [t for t in _outline_titles(reader.outline, []) if t]
                elif step == 'js':
                    facts['js'] = _js_count(root)
                else:
                    facts['hiddenLayers'] = _hidden_layers(root)
            except Exception:  # one damaged part should not stop the rest being listed
                pass
    v = pdf_version_ends(doc.data)
    facts['versions'] = max(1, v['versions'])
    if v['versions'] > 1:
        dropped = []
        for version in earlier_versions(doc.data, doc.password, limit=3):
            dropped += [w for w in words_dropped(version['text'], latest_text) if w not in dropped]
        facts['droppedWords'] = dropped
    facts['encrypted'] = bool(doc.password) or bool(js.jsre(r'\/Encrypt\b').search(doc.data[-4096:].decode('latin-1')))
    return facts


def document_text(pdoc, max_pages=None):
    out = ''
    for i in range(min(len(pdoc), max_pages or len(pdoc))):
        page = pdoc[i]
        try:
            out += page_text(page)['text'] + '\n'
        finally:
            page.close()
    return out


def earlier_versions(data, password=None, limit=None):
    """Each earlier version saved inside the file: its bytes and its words.
    The app opens the last three; ``limit=None`` opens them all."""
    ends = pdf_version_ends(data)['ends'][:-1]
    if limit:
        ends = ends[-limit:]
    out = []
    for k, end in enumerate(ends):
        try:
            old = pdfium.PdfDocument(data[:end], password=password or None)
        except pdfium.PdfiumError:
            continue  # an earlier version that cannot be opened on its own
        try:
            out.append({'number': k + 1, 'end': end, 'data': data[:end], 'text': document_text(old, 60), 'pages': len(old)})
        finally:
            old.close()
    return out


# ------------------------------------------------------------ a document

class PdfDoc:
    """A PDF read for redacting or checking: its pages, finds, extras."""

    def __init__(self, name, data, password=None, with_ink=True):
        self.name, self.data, self.rescued, self.notes = name, data, None, []
        try:
            self.pdoc = open_pdf(data, password)
            self.reader = _pypdf_reader(data, password)
            if self.reader is None and not _encrypted(self.pdoc):
                self._rescue(data, password, keep_open=True)
        except PdfProblem as e:
            if e.locked:
                raise
            self._rescue(data, password)
        self.encrypted = _encrypted(self.pdoc)
        self.password = password if self.encrypted else None
        self.pages = []
        detail = 0.75 if len(self.pdoc) > 60 else 1  # long files are checked a little less finely, as in the app
        for i in range(len(self.pdoc)):
            try:
                p = read_page(self.pdoc, i, with_ink, detail)
            except Exception:
                p = {'index': i, 'w': 595, 'h': 842, 'rotate': 0, 'view': None, 'pageBox': [0, 0, 595, 842], 'failed': True,
                     'text': {'text': '', 'boxes': [], 'lines': []}, 'words': [], 'classes': [], 'groups': [], 'annots': []}
            if self.reader is not None:
                try:
                    p['annots'] = page_annots(self.reader.pages[i], i + 1)
                except Exception:
                    p['annots'] = []
            self.pages.append(p)
        latest = '\n'.join(p['text']['text'] for p in self.pages)
        self.facts = pdf_facts(self, self.reader, latest)
        self.inventory = pdf_inventory_items(self.facts)
        scans = sum(1 for p in self.pages if not p['failed'] and not js.trim(p['text']['text']))
        failed = sum(1 for p in self.pages if p['failed'])
        if scans:
            self.notes.append('This is a scan: its pages are pictures, so there are no words to find. Draw boxes over anything to take out in the app.'
                              if scans == len(self.pages) else '%s with no words to find.' % _plural(scans, 'page is a picture', 'pages are pictures'))
        if failed:
            self.notes.append('%s could not be read; %s rebuilt as a picture if it can be drawn, or left out.' % (_plural(failed, 'page'), 'it will be' if failed == 1 else 'they will be'))

    def _rescue(self, data, password, keep_open=False):
        """Rebuild a damaged or cut-short PDF's table of contents from its
        complete objects (the app's rescuePdf) and read that instead. With
        keep_open, pdfium could already read the file and only pypdf could
        not: the rescue is used only if both can read it."""
        r = rescue_pdf(data)
        try:
            pdoc = open_pdf(r['bytes'], password) if r else None
        except PdfProblem:
            pdoc = None
        reader = _pypdf_reader(r['bytes'], password) if pdoc else None
        if keep_open:
            if pdoc is None or reader is None:
                if pdoc is not None:
                    pdoc.close()
                return
            self.pdoc.close()
        elif pdoc is None:
            raise PdfProblem(DAMAGED + ' Nothing in it could be rescued.')
        self.pdoc, self.reader, self.data, self.rescued = pdoc, reader, r['bytes'], r
        self.notes.append('This PDF was cut short or damaged. Its table of contents was rebuilt and %s rescued; anything after the damage is lost, '
                          'so check it against the original.' % _plural(r['pages'], 'page was', 'pages were'))

    @property
    def scan(self):
        return all(not js.trim(p['text']['text']) for p in self.pages)

    def close(self):
        self.pdoc.close()


def _encrypted(pdoc):
    return pdfium_c.FPDF_GetSecurityHandlerRevision(pdoc.raw) != -1


def _pypdf_reader(data, password):
    """pypdf's view of the file, or None when it cannot follow it."""
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(password or ''):
            return None
        len(reader.pages)
        return reader
    except Exception:  # pypdf could not follow the file: words and pictures still come from pdfium
        return None


def _plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def _pad_box(b, pad):
    return [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]


def find_opts(rules, page=None):
    return {'kinds': rules['kinds'], 'words': rules['words'], 'keep': rules['keep'], 'page': page}


def compute_finds(doc, rules):
    """Everything to take out of a PDF, the way the app's computeFinds sees
    it: the finders' results, words already under a box, payment lines by
    the statement rule, boxes drawn on every page from the rules file, and
    areas someone marked for redaction but never applied."""
    finds, boxes, prev_cols = [], [], None
    for pi, p in enumerate(doc.pages):
        for a in p['annots']:
            if a['subtype'] == 'Redact' and a['rect']:
                boxes.append({'page': pi, 'rect': list(a['rect']), 'source': 'marked'})
        text = p['text']
        if not text['text']:
            continue
        for f in find_all(text['text'], find_opts(rules, text)):
            finds.append(dict(f, page=pi, rects=boxes_for_range(text, f['start'], f['end'])))
        for g in p['groups']:
            if g['cls'] == 'covered':
                finds.append({'kind': 'covered', 'why': 'Already under a box, but the words were still in the file', 'text': g['text'],
                              'page': pi, 'start': g['start'], 'end': g['end'], 'rects': [_pad_box(g['box'], 1)]})
        cf = column_finder(text, prev_cols)
        if cf.columns:
            prev_cols = cf.columns
        for r in find_statement_rows(text['text'], cf)['rows']:
            kept = any(k.lower() in r['description'].lower() for k in rules.get('statementKeep') or [])
            if kept or not (rules['statement'] == 'all' or (rules['statement'] == 'spending' and r['direction'] != 'in')):
                continue
            rects = boxes_for_range(text, r['start'], r['end'])
            for x in r['extra']:
                rects += boxes_for_range(text, x['start'], x['end'])
            why = {'in': 'Money in', 'out': 'Money out: what it was spent on'}.get(r['direction'], 'A payment')
            finds.append({'kind': 'txn', 'why': why, 'text': r['description'] + (' ' + ' '.join(x['text'] for x in r['extra']) if r['extra'] else ''),
                          'page': pi, 'start': r['start'], 'end': r['end'], 'rects': rects, 'row': True})
    for t in rules.get('templates') or []:
        if t.get('file') and t['file'] != doc.name:
            continue
        for pn in parse_page_list(t.get('pages'), len(doc.pages)):
            p = doc.pages[pn - 1]
            if not p.get('view'):
                continue
            vr = template_rect(t, p['w'], p['h'])
            boxes.append({'page': pn - 1, 'rect': p['view'].pdf_rect([vr[0], p['h'] - vr[1], vr[2], p['h'] - vr[3]]), 'source': 'template'})
    return finds, boxes


def page_plan(doc, finds, boxes):
    plan = [{'rects': [], 'finds': []} for _ in doc.pages]
    for f in finds:
        plan[f['page']]['rects'] += f['rects']
        plan[f['page']]['finds'].append(f)
    for b in boxes:
        plan[b['page']]['rects'].append(b['rect'])
    return plan


def removal_log(finds, boxes):
    log = [{'where': 'page %d' % (f['page'] + 1), 'kind': f['kind'], 'why': f['why'], 'text': f['text']} for f in finds]
    for b in boxes:
        marked = b['source'] == 'marked'
        log.append({'where': 'page %d' % (b['page'] + 1), 'kind': 'covered' if marked else 'box',
                    'why': 'Marked for redaction in another program' if marked else ('A box on every page' if b['source'] == 'template' else 'A box drawn by hand'),
                    'text': ''})
    return log


# ------------------------------------------------------------ sealing

def _num(v):
    s = ('%.4f' % v).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def _flatten_widget(a):
    """The appearance a form field shows, as (stream, matrix) to draw it onto
    the page, or None when it has nothing to show."""
    flags = int(_get(a, '/F') or 0)
    if flags & 2 or flags & 32:
        return None
    n = _get(_get(a, '/AP'), '/N')
    if isinstance(n, dict) and not hasattr(n, 'get_data'):
        state = _get(a, '/AS')
        n = _get(n, state) if state is not None else None
    if n is None or not hasattr(n, 'get_data'):
        return None
    rect = _rect(a)
    bbox = [float(x) for x in _get(n, '/BBox') or [0, 0, 0, 0]]
    m = [float(x) for x in _get(n, '/Matrix') or [1, 0, 0, 1, 0, 0]]
    corners = [(bbox[i] * m[0] + bbox[j] * m[2] + m[4], bbox[i] * m[1] + bbox[j] * m[3] + m[5]) for i in (0, 2) for j in (1, 3)]
    tx0, ty0 = min(c[0] for c in corners), min(c[1] for c in corners)
    tw, th = max(c[0] for c in corners) - tx0, max(c[1] for c in corners) - ty0
    if not rect or tw <= 0 or th <= 0:
        return None
    sx, sy = (rect[2] - rect[0]) / tw, (rect[3] - rect[1]) / th
    return n, [sx, 0, 0, sy, rect[0] - tx0 * sx, rect[1] - ty0 * sy]


def _field_value(a):
    v = _get(a, '/V')
    if v is None and _get(a, '/Parent') is not None:
        v = _get(_get(a, '/Parent'), '/V')
    return v


def clean_source(data, extras):
    """The original prepared for copying: forms written onto the page,
    comments and markup taken off, so what is copied is only what you can
    see. Returns (bytes, pages whose form could not be written on), or None
    when the file cannot be prepared (every page is then rebuilt)."""
    try:
        return _clean_source(data, extras)
    except Exception:  # pypdf could not rewrite it: every page is rebuilt from pdfium's drawing instead
        return None


def _clean_source(data, extras):
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data), strict=False))
    trouble = set()
    for i, page in enumerate(writer.pages):
        annots = page.get('/Annots')
        annots = annots.get_object() if annots is not None else None
        if not isinstance(annots, list):
            continue
        keep, draws = [], []
        for ref in annots:
            a = ref.get_object()
            sub = _name(a.get('/Subtype')) if isinstance(a, dict) else ''
            if sub == 'Link':
                # Only web links survive; jumps to other pages would drag those
                # pages (and the words being taken out of them) along.
                if not extras['links'] and _annot_url(a):
                    keep.append(ref)
            elif sub == 'Widget':
                if extras['forms'] == 'keep':
                    keep.append(ref)
                elif extras['forms'] == 'flatten':
                    try:
                        shown = _flatten_widget(a)
                    except Exception:  # an appearance pypdf cannot follow: the page is rebuilt instead
                        shown = None
                        trouble.add(i)
                    if shown:
                        draws.append(shown)
                    elif _text(_field_value(a)).strip() not in ('', 'Off', '/Off'):
                        trouble.add(i)
            elif sub in MARKUP and not extras['comments']:
                keep.append(ref)
        if keep:
            page[NameObject('/Annots')] = ArrayObject(keep)
        else:
            del page['/Annots']
        if draws:
            try:
                _draw_onto(writer, page, draws)
            except Exception:
                trouble.add(i)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue(), trouble


def _draw_onto(writer, page, draws):
    res = DictionaryObject(page['/Resources'].get_object()) if '/Resources' in page else DictionaryObject()
    xobj = DictionaryObject(res['/XObject'].get_object()) if '/XObject' in res else DictionaryObject()
    ops = []
    for k, (stream, m) in enumerate(draws):
        name = '/NUField%d' % k
        xobj[NameObject(name)] = stream.indirect_reference or writer._add_object(stream)
        ops.append('q %s cm %s Do Q' % (' '.join(_num(v) for v in m), name))
    res[NameObject('/XObject')] = xobj
    page[NameObject('/Resources')] = res
    contents = page.get_contents()
    body = b'q\n' + (contents.get_data() if contents is not None else b'') + b'\nQ\n' + '\n'.join(ops).encode() + b'\n'
    page[NameObject('/Contents')] = writer._add_object(_stream(body))


def _stream(data, **entries):
    s = StreamObject()
    s.set_data(data)
    s = s.flate_encode()
    for k, v in entries.items():
        s[NameObject('/' + k)] = v
    return s


def _strip_hidden_data(obj, seen, depth=0):
    """Drop /Metadata and /PieceInfo from pictures and drawings a kept page uses."""
    obj = obj.get_object() if obj is not None else None
    if not isinstance(obj, dict) or depth > 8 or id(obj) in seen:
        return
    seen.add(id(obj))
    for k in ('/Metadata', '/PieceInfo'):
        if k in obj:
            del obj[k]
    xobjs = _get(obj, '/XObject') or _get(_get(obj, '/Resources'), '/XObject')
    if isinstance(xobjs, dict):
        for k in xobjs:
            _strip_hidden_data(_get(xobjs, k), seen, depth + 1)


def link_holds_removed(url, removed):
    u = js.from_units(decode_uri_component_safe(js.to_units(str(url or '')))).lower()
    return any(r.get('text') and len(r['text']) > 3 and r['text'].lower() in u for r in removed)


def _showable(ch):
    """Helvetica's WinAnsi characters stay; other spaces become a plain
    space and anything else is dropped (the app does this with pdf-lib's
    character set for the font)."""
    try:
        ch.encode('cp1252')
        if ord(ch) >= 0x20 and ch != '\x7f':
            return ch
    except UnicodeEncodeError:
        pass
    return ' ' if js.is_space(ch) else ''


def _winansi(text):
    return js.trim(js.jsre(r'\s+').sub(' ', ''.join(_showable(ch) for ch in text)))


def _text_layer(p, rects):
    """Content operators that write back the words still visible, invisibly
    (render mode 3), each run sized and stretched to its place, so the page
    can still be searched and copied from."""
    text = p['text']
    if not text['text']:
        return b''
    chars = text['text']
    covered = chars_covered(text, rects)
    runs = kept_runs(text, covered, ink_ok_chars(p))
    ops = []
    for n, r in enumerate(runs):
        txt = _winansi(r['text'])
        if not txt:
            continue
        # The page keeps its own coordinates and turn, so each word is written
        # where it was, at the size of the line it starts on.
        b = r['box']
        wid = b[2] - b[0]
        size = r.get('size') or max(1, (b[3] - b[1]) / 1.16)
        natural = sum(char_width(c) for c in txt) * size / 1000 or 1
        squeeze = max(10, min(400, 100 * wid / natural))
        # Words are written one at a time, so a reader has to guess the spaces
        # from the gaps, and simpler readers guess wrong ("Statementperiod").
        # A word followed on the same line by another kept word, with only an
        # ordinary space between them (nothing taken out, no column gap), gets
        # a real space after it; the word itself still lands exactly on its box.
        nxt = runs[n + 1] if n + 1 < len(runs) else None
        between = range(r['last'] + 1, nxt['first']) if nxt else range(0)
        spaced = (len(between) > 0 and nxt['box'][0] - b[2] < size
                  and all(chars[k] != '\n' and js.is_space(chars[k]) and not covered[k] for k in between))
        ops.append('BT /F1 %s Tf 3 Tr %s Tz 1 0 0 1 %s %s Tm <%s> Tj ET' % (_num(size), _num(squeeze), _num(b[0]), _num(b[1] + size * 0.24),
                                                                             (txt + (' ' if spaced else '')).encode('cp1252').hex()))
    return ('\n'.join(ops) + '\n').encode('ascii') if ops else b''


def _label_font(px):
    try:
        return ImageFont.load_default(size=max(6, px))
    except TypeError:  # an old Pillow without sizes: the small bitmap font
        return ImageFont.load_default()


def _paint(img, view, rects, finds, style):
    draw = ImageDraw.Draw(img)
    fill = (255, 255, 255) if style['fill'] == 'white' else (0, 0, 0)
    for r in rects:
        v = view.rect(r)
        x, y = math.floor(v[0]), math.floor(v[1])
        draw.rectangle([x, y, x + math.ceil(v[2] - v[0]), y + math.ceil(v[3] - v[1])], fill=fill)
    if style.get('label'):
        ink = (0, 0, 0) if style['fill'] == 'white' else (255, 255, 255)
        for f in finds:
            if not f['rects']:
                continue
            v = view.rect(f['rects'][0])
            box = [max(0, math.floor(v[0])), max(0, math.floor(v[1])), min(img.width, math.ceil(v[2])), min(img.height, math.ceil(v[3]))]
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            piece = img.crop(box)
            hgt = v[3] - v[1]
            ImageDraw.Draw(piece).text((v[0] + 2 - box[0], v[3] - hgt * 0.25 - box[1]), '[' + kind_short(f['kind']) + ']', fill=ink,
                                       font=_label_font(hgt * 0.62), anchor='ls')
            img.paste(piece, box)


def _picture_page(writer, p, img, rects, quality, font_ref):
    """A page rebuilt as the picture plus invisible words, keeping the
    original page box and turn."""
    view = p['view']
    buf = io.BytesIO()
    if quality['format'] == 'png':
        image = _stream(img.tobytes(), Type=NameObject('/XObject'), Subtype=NameObject('/Image'), Width=NumberObject(img.width),
                        Height=NumberObject(img.height), ColorSpace=NameObject('/DeviceRGB'), BitsPerComponent=NumberObject(8))
    else:
        img.save(buf, 'JPEG', quality=int(round(quality['jpegQuality'] * 100)))
        image = StreamObject()
        image._data = buf.getvalue()
        image.update({NameObject('/Type'): NameObject('/XObject'), NameObject('/Subtype'): NameObject('/Image'),
                      NameObject('/Width'): NumberObject(img.width), NameObject('/Height'): NumberObject(img.height),
                      NameObject('/ColorSpace'): NameObject('/DeviceRGB'), NameObject('/BitsPerComponent'): NumberObject(8),
                      NameObject('/Filter'): NameObject('/DCTDecode')})
    page = writer.add_blank_page(view.x1 - view.x0, view.y1 - view.y0)
    page[NameObject('/MediaBox')] = ArrayObject([FloatObject(v) for v in (view.x0, view.y0, view.x1, view.y1)])
    if view.rot:
        page[NameObject('/Rotate')] = NumberObject(view.rot)
    page[NameObject('/Resources')] = DictionaryObject({
        NameObject('/XObject'): DictionaryObject({NameObject('/Im0'): writer._add_object(image)}),
        NameObject('/Font'): DictionaryObject({NameObject('/F1'): font_ref})})
    body = ('q %s cm /Im0 Do Q\n' % ' '.join(_num(v) for v in view.image_matrix())).encode() + _text_layer(p, rects)
    page[NameObject('/Contents')] = writer._add_object(_stream(body))
    return page


def seal_pdf(doc, rules, finds, boxes, on_page=None):
    """Make the sealed copy. Pages with anything to take out (or words nobody
    can see, or every page when asked or when the file was locked) are
    rebuilt as a picture with the boxes painted in and an invisible layer of
    the words still visible; the rest are copied as they are, without
    comments, page extras or anything the file carries besides its pages.
    Returns {'bytes', 'rebuilt', 'pages', 'log', 'removed'}.

    When the file has layers switched off, every page is rebuilt, because a
    page copied into a file without the layer settings would show them."""
    ex, quality, style = rules['extras'], rules['quality'], rules['style']
    plan = page_plan(doc, finds, boxes)
    removed = [{'text': f['text'], 'kind': f['kind']} for f in finds]
    src = None if doc.encrypted else clean_source(doc.data, ex)
    reader, trouble, draw_doc = None, set(), doc.pdoc
    if src:
        try:
            reader, trouble = PdfReader(io.BytesIO(src[0]), strict=False), src[1]
            draw_doc = open_pdf(src[0])
        except Exception:
            reader, draw_doc = None, doc.pdoc
    writer = PdfWriter()
    writer.metadata = None
    font_ref = writer._add_object(DictionaryObject({NameObject('/Type'): NameObject('/Font'), NameObject('/Subtype'): NameObject('/Type1'),
                                                    NameObject('/BaseFont'): NameObject('/Helvetica'), NameObject('/Encoding'): NameObject('/WinAnsiEncoding')}))
    log, rebuilt = [], 0
    for i, p in enumerate(doc.pages):
        if on_page:
            on_page(i, len(doc.pages))
        pl = plan[i]
        hidden_words = any(g['cls'] != 'covered' for g in p['groups'])
        raster = (reader is None or i >= len(reader.pages) or pl['rects'] or ex['flattenAll'] or (ex['rebuildHidden'] and hidden_words)
                  or p['failed'] or i in trouble or (ex['layers'] and doc.facts['hiddenLayers']))
        if not raster:
            _copy_page(writer, reader.pages[i], ex, removed)
            continue
        try:
            page = draw_doc[i]
            view1 = page_view(page)
            img = render(page, min(quality['dpi'] / 72, 7000 / max(view1.width, view1.height)))
            view_px = page_view(page, img.width, img.height)
            page.close()
        except Exception:
            log.append({'where': 'page %d' % (i + 1), 'kind': 'page', 'why': 'Left out: the page could not be drawn', 'text': ''})
            continue
        if p['failed']:
            p = dict(p, view=view1, w=view1.width, h=view1.height)
        _paint(img, view_px, pl['rects'], pl['finds'], style)
        _picture_page(writer, p, img, pl['rects'], quality, font_ref)
        rebuilt += 1
    if draw_doc is not doc.pdoc:
        draw_doc.close()
    writer.compress_identical_objects(remove_duplicates=False, remove_unreferenced=True)
    buf = io.BytesIO()
    writer.write(buf)
    return {'bytes': buf.getvalue(), 'rebuilt': rebuilt, 'pages': len(doc.pages), 'log': log + removal_log(finds, boxes), 'removed': removed}


def _copy_page(writer, page, ex, removed):
    """Copy a page as it is, keeping only what draws it and the annotations
    the cleaning kept (links, unless they hold something being taken out)."""
    keep = []
    for ref in _get(page, '/Annots') or []:
        a = ref.get_object()
        if not isinstance(a, dict):
            continue
        url = _annot_url(a)
        if not ex['links'] and url and link_holds_removed(url, removed):
            continue
        _detach(a)
        keep.append(ref)
    for k in list(page.keys()):
        if k not in KEEP_PAGE_KEYS:
            del page[k]
    _strip_hidden_data(page, set())
    if keep:
        page[NameObject('/Annots')] = ArrayObject(keep)
    writer.add_page(page)


def _detach(a):
    """Cut an annotation's ties to the rest of the file (its page, its form
    field, its pop-up and replies, other pages it jumps to), as the app does,
    so copying it cannot bring along a page that is being rebuilt. Web links
    keep working; other actions are dropped."""
    for k in ('/P', '/Parent', '/Popup', '/IRT', '/Dest', '/StructParent'):
        if k in a:
            del a[k]
    act = _get(a, '/A')
    if act is not None and not (isinstance(act, dict) and _get(act, '/S') == '/URI'):
        del a['/A']
    if '/AA' in a:
        del a['/AA']


# ------------------------------------------------------------ proof

def read_back(data):
    """The text anyone who receives the file could get out of it: the words
    of every page, link addresses and document properties."""
    pdoc = pdfium.PdfDocument(data)
    try:
        text = document_text(pdoc)
    finally:
        pdoc.close()
    try:
        reader = PdfReader(io.BytesIO(data))
        for page in reader.pages:
            for a in page_annots(page, 0):
                if a['url']:
                    text += '\n' + a['url']
        text += '\n' + '\n'.join(_text(v) for v in (reader.metadata or {}).values())
    except Exception:
        pass
    return text


# ------------------------------------------------------------ checking someone else's redaction

def _same_dark_box(a, b):
    if not a.get('darkBox') or not b.get('darkBox'):
        return False
    da, db = a['darkBox'], b['darkBox']
    return box_overlap(da, db) > 0.7 * min((da[2] - da[0]) * (da[3] - da[1]), (db[2] - db[0]) * (db[3] - db[1]))


def merge_groups(groups):
    """Join word groups under the same box (an address block is several
    lines under one box) so each box is counted once."""
    out = []
    for g in groups:
        def near(o):
            if g['cls'] == 'covered' and o.get('darkBox') and g.get('darkBox'):
                return _same_dark_box(o, g)
            return g['box'][0] < o['box'][2] + 6 and g['box'][2] > o['box'][0] - 6 and g['box'][1] < o['box'][3] + 4 and g['box'][3] > o['box'][1] - 4
        hit = next((o for o in out if o['cls'] == g['cls'] and o['page'] == g['page'] and near(o)), None)
        if hit:
            hit['box'] = union_box(hit['box'], g['box'])
            hit['text'] += '\n' + g['text']
        else:
            out.append(dict(g, box=list(g['box'])))
    return out


def check_groups(doc):
    return merge_groups([dict(g, page=p['index']) for p in doc.pages for g in p['groups']])


def worst_page_picture(doc, groups, width=640):
    """The page with the most leaks, drawn with red outlines round them, as PNG bytes."""
    counts = {}
    for g in groups:
        counts[g['page']] = counts.get(g['page'], 0) + 1
    pi = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if counts else 0
    page = doc.pdoc[pi]
    try:
        v1 = page_view(page)
        img = render(page, width / v1.width)
        view = page_view(page, img.width, img.height)
    finally:
        page.close()
    draw = ImageDraw.Draw(img)
    for g in groups:
        if g['page'] != pi:
            continue
        r = view.rect(g.get('darkBox') or g['box'])
        draw.rectangle([r[0] - 6, r[1] - 6, r[2] + 6, r[3] + 6], outline=(0xd4, 0x17, 0x3c), width=4)
    buf = io.BytesIO()
    img.save(buf, 'PNG', optimize=True)
    return pi, buf.getvalue()
