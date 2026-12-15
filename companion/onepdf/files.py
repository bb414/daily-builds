"""Bringing files in: work out what each one really is (whatever its name says), turn photos, scans,
text and office files into PDF pages, learn what is on every page, and explain plainly what cannot be
used and what to do instead. Follows src/model/03-pdf-look.js, 09-bring-in.js and 12-engine.js.
"""
import contextlib
import hashlib
import logging
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from io import BytesIO
from pathlib import Path

import pypdf.filters
from PIL import Image, ImageFile, ImageSequence
from pypdf import PasswordType, PdfReader
from pypdf.errors import DependencyError
from pypdf.generic import ArrayObject, ByteStringObject, ContentStream, DictionaryObject, FloatObject, IndirectObject, NameObject, NumberObject, StreamObject, TextStringObject

from .build import PRODUCER, SAME, Builder, Stream, boxed, mul, number, numbers_in
from .core import Problem, get, half_up, js, list_of, pages_named, plural, rounded, solid, trim, units
from .shrink import Picture, fax, image_dict, is_grey, small_grey
from .typeface import faces

logging.getLogger('pypdf').setLevel(logging.CRITICAL)       # its warnings are turned into plain notes below
NameObject.CHARSETS = ('latin1',)                           # keep odd font names byte for byte, so the page still finds them
pypdf.filters.ZLIB_MAX_OUTPUT_LENGTH = pypdf.filters.FLATE_MAX_BUFFER_SIZE = pypdf.filters.MAX_DECLARED_STREAM_LENGTH = 400_000_000      # A3 scans are big
ImageFile.LOAD_TRUNCATED_IMAGES = True                      # show the part of a photo that did arrive

SENT_AGAIN = 'This file is too damaged to read: no pages survive in it. Ask for it to be sent again.'
NUMERIC = (int, float, NumberObject, FloatObject)


# ---- what is it, really? -------------------------------------------------------------------------

def kind_of(b, name=''):
    """{kind, ...}: what a file holds, judged by its first bytes rather than by its name."""
    def office(label, how, ext=''):                         # ext: what LibreOffice needs to see, '' when it cannot help
        return {'kind': 'office', 'label': label, 'how': how, 'ext': ext}
    ext = Path(name).suffix.lower()
    if not b:
        return {'kind': 'empty'}
    if b'%PDF-' in b[:4096] and not b.startswith(b'PK\x03\x04'):       # a zip can have a PDF right at its start
        return {'kind': 'pdf'}
    if b.startswith(b'\xff\xd8\xff'):
        return {'kind': 'jpeg'}
    if b.startswith(b'\x89PNG'):
        return {'kind': 'png'}
    if b.startswith((b'GIF8', b'BM')) or (b.startswith(b'RIFF') and b[8:12] == b'WEBP'):
        return {'kind': 'image'}
    if b.startswith((b'II*\0', b'MM\0*')):
        return {'kind': 'tiff'}
    if b[4:8] == b'ftyp':
        if b[8:12] in (b'heic', b'heix', b'hevc', b'heim', b'heis', b'mif1', b'msf1'):
            return {'kind': 'heic'}
        return {'kind': 'image'} if b[8:12] in (b'avif', b'avis') else {'kind': 'no', 'why': 'This is a video or sound file, which cannot go into a PDF.'}
    if b.startswith(b'PK\x03\x04'):
        try:
            with zipfile.ZipFile(BytesIO(b)) as z:
                names = z.namelist()
                mime = z.read('mimetype').decode('latin-1') if 'mimetype' in names else ''
        except (zipfile.BadZipFile, OSError, RuntimeError):
            return {'kind': 'no', 'why': 'This zip or Office file is damaged, probably cut short while it was being copied. Ask for it to be sent again.'}
        for folder, label, app, new in (('word/', 'a Word document', 'Word', '.docx'), ('xl/', 'an Excel workbook', 'Excel', '.xlsx'), ('ppt/', 'a PowerPoint deck', 'PowerPoint', '.pptx')):
            if any(n.startswith(folder) for n in names):
                return office(label, f'In {app} choose File, Save As, PDF, then put that PDF in the folder instead.', new)
        if mime and 'content.xml' in names:
            part = mime.rsplit('.', 1)[-1].split('-')[0]
            return office('a LibreOffice document', 'In LibreOffice choose File, Export As, Export as PDF, then put that PDF in the folder instead.', {'spreadsheet': '.ods', 'presentation': '.odp', 'graphics': '.odg'}.get(part, '.odt'))
        if any(n.startswith('Index/') for n in names):
            return office('a Pages, Numbers or Keynote file', 'In the app it was made in choose File, Export To, PDF, then put that PDF in the folder instead.')
        return {'kind': 'zip'}
    if b.startswith(b'\xd0\xcf\x11\xe0'):
        if 'EncryptedPackage'.encode('utf-16-le') in b:
            return {'kind': 'no', 'why': 'This Office file has a password. Open it, take the password off, save it and try again.'}
        if ext == '.msg':
            return office('an Outlook message', 'Open it in Outlook and print it to PDF, then put that PDF in the folder instead.')
        inside = next((e for mark, e in (('WordDocument', '.doc'), ('Workbook', '.xls'), ('PowerPoint Document', '.ppt')) if mark.encode('utf-16-le') in b), ext)
        return office('an older Office file', 'Open it in Word, Excel or LibreOffice and save it as a PDF, then put that PDF in the folder instead.', inside)
    if b.startswith(b'{\\rtf'):
        return office('a rich text file', 'Open it in Word or TextEdit and save it as a PDF, then put that PDF in the folder instead.', '.rtf')
    if b[:200].lstrip().lower().startswith((b'<!doctype html', b'<html')):
        return office('a saved web page', 'Open it in your browser and choose Print, Save as PDF, then put that PDF in the folder instead.')
    text = as_text(b)
    return {'kind': 'no', 'why': 'This is not a kind of file it recognises, so it has been left out.'} if text is None else {'kind': 'text', 'text': text}


def as_text(b):
    """The words in a plain text file, or None if this is not one."""
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        t = b[2:].decode('utf-16-le' if b[0] == 0xff else 'utf-16-be', 'replace')
    else:
        try:
            t = b.decode('utf-8')
        except UnicodeDecodeError:
            t = b.decode('cp1252', 'replace')
    odd = sum(1 for c in t[:4000] if c == '\ufffd' or (c < ' ' and c not in '\t\n\r\f'))
    return None if odd > min(len(t), 4000) * 0.01 else re.sub('\r\n?', '\n', t.removeprefix('\ufeff'))


# ---- making pages out of what is not a PDF -------------------------------------------------------

def sheet(out, ref, w, h, orientation=1, dpi=0, tall=1):
    """One page showing one picture, A4 at most. tall: faxes have flat dots, so their rows are stretched."""
    h *= tall
    mirror, turn = {2: (1, 0), 3: (0, 180), 4: (1, 180), 5: (1, 270), 6: (0, 90), 7: (1, 90), 8: (0, 270)}.get(orientation, (0, 0))
    k = min(841.89 / max(w, h), 595.28 / min(w, h))
    if dpi >= 100:                                          # a scanner that says how big the paper was
        k = min(k, 72 / dpi)
    W, H = rounded(w * k, 2), rounded(h * k, 2)
    draw = f'q {f"-1 0 0 1 {W} 0 cm " if mirror else ""}{W} 0 0 {number(h * k)} 0 {number(H - h * k)} cm /P Do Q'
    return {'/Type': '/Page', '/MediaBox': [0, 0, W, H], '/Resources': {'/XObject': {'/P': ref}}, '/Contents': out.add(Stream({}, draw.encode())), **({'/Rotate': turn} if turn else {})}


def bound(out, pages):
    tree = out.add(None, True)
    out.put(tree, {'/Type': '/Pages', '/Kids': [out.add({**p, '/Parent': tree}, True) for p in pages], '/Count': len(pages)})
    return out.finish(out.add({'/Type': '/Catalog', '/Pages': tree}, True))


def plain_jpeg(b):
    """Keep only what is needed to draw a JPEG: no location, camera details or hidden previews."""
    keep, p = [b[:2]], 2
    while p + 4 < len(b) and b[p] == 0xff:
        m = b[p + 1]
        if m == 0xff:
            p += 1
        elif m == 0xda:
            return b''.join([*keep, b[p:]])
        elif 0xd0 <= m <= 0xd9:
            p += 2
        else:
            end = p + 2 + int.from_bytes(b[p + 2:p + 4], 'big')
            if not (m == 0xfe or (0xe1 <= m <= 0xef and m != 0xee and not (m == 0xe2 and b[p + 4:p + 15] == b'ICC_PROFILE'))):
                keep.append(b[p:end])
            p = end
    return b


def jpeg_pdf(b):
    try:
        im = Image.open(BytesIO(b))
        (w, h), n, orientation = im.size, len(im.getbands()), im.getexif().get(274, 1)
    except Exception:
        raise Problem('damaged', 'This photo is too damaged to read. Ask for it to be sent again, or export it again from the phone.') from None
    out, d = Builder(), {**image_dict(w, h, n), '/Filter': '/DCTDecode'}
    if n == 4 and 'adobe' in im.info:
        d['/Decode'] = [1, 0] * 4
    return bound(out, [sheet(out, out.add(Stream(d, plain_jpeg(b))), w, h, orientation)])


def lossless(out, im):
    """Put a picture into a PDF without losing anything: fax coding for black and white, PNG for the rest."""
    if 'A' in im.getbands() or 'transparency' in im.info:   # see-through parts become white paper
        im = im.convert('RGBA')
        im = Image.alpha_composite(Image.new('RGBA', im.size, 'white'), im)
    elif im.mode == '1':
        raw, d = fax(im)
        return out.add(Stream(d, raw))
    im = im if im.mode == 'L' else im.point(lambda v: v / 257).convert('L') if im.mode.startswith('I') else im.convert('RGB')
    im = im.convert('L') if is_grey(im) else im
    n, png = len(im.getbands()), BytesIO()
    im.save(png, 'PNG')
    data, p, raw = png.getvalue(), 8, b''
    while p < len(data):                                    # a PNG's own data is exactly what a PDF wants
        size, tag = struct.unpack_from('>I4s', data, p)
        raw += data[p + 8:p + 8 + size] if tag == b'IDAT' else b''
        p += size + 12
    return out.add(Stream({**image_dict(im.width, im.height, n), '/Filter': '/FlateDecode', '/DecodeParms': {'/Predictor': 15, '/Colors': n, '/Columns': im.width}}, raw))


def picture_pdf(b):
    with Image.open(BytesIO(b)) as im:
        im.load()
        out = Builder()
        return bound(out, [sheet(out, lossless(out, im), im.width, im.height)])


def tiff_pdf(b):
    """TIFF, the usual output of office scanners and fax servers: one page for each picture in it."""
    out, pages, skipped = Builder(), [], []
    with Image.open(BytesIO(b)) as tiff:
        for i, im in enumerate(ImageSequence.Iterator(tiff), 1):
            try:
                tags = im.tag_v2
                across, down = (v if v > 0 else 0 for v in (float(tags.get(t, 0)) for t in (282, 283)))
                dpi, tall = half_up(across * (2.54 if tags.get(296, 2) == 3 else 1)), max(0.25, min(4, across / down)) if across and down else 1
                at, size, tables = tags.get(273, ()), tags.get(279, ()), tags.get(347, b'')
                if im.info.get('compression') == 'jpeg' and tags.get(262) in (1, 6) and tags.get(274, 1) == 1 and len(at) == 1:
                    data = b[at[0]:at[0] + size[0]]         # photo data goes in untouched
                    ref = out.add(Stream({**image_dict(*im.size, len(im.getbands())), '/Filter': '/DCTDecode'}, tables[:-2] + data[2:] if tables else data))
                else:
                    im.load()
                    ref = lossless(out, im)
                pages.append(sheet(out, ref, *im.size, 1, dpi, tall))
            except Exception:
                skipped.append(i)
    if not pages:
        raise Problem('format', 'This TIFF is stored in a way it cannot read. Open it in Preview or Photos and save it as a PDF or JPEG.')
    return bound(out, pages), skipped


def text_pdf(text, notes):
    """Plain text keeps its own line breaks and its indents."""
    if len(text) > 1_000_000:
        raise Problem('format', 'This text file would run to hundreds of pages, so it has been left out. Cut it down to the part they need.')
    W, H, left, top, size, lead = 595.28, 841.89, 64, 62, 10.5, 10.5 * 1.34
    out, face, sheets, y = Builder(), faces()['text'], [''], H - top
    face.clean(text)
    some = ' '.join(list(face.lost)[:4])
    if face.lost_count * 3 > len(js(r'\s+').sub('', units(text))) * 0.4:      # the app counts a letter each time it is measured or drawn
        raise Problem('letters', f'This is written in letters the tool has no typeface for (such as {some}), so it would come out as question marks. Save it as a PDF from the program it was written in, and add that.')
    if some:
        notes.append(f'It uses some letters the tool has no typeface for (such as {some}), which show as question marks. If they matter, save it as a PDF from the program it was written in and use that.')
    for line in text.replace('\t', '    ').replace('\f', '').split('\n'):
        indent, rows, row, wide = min(160, (len(line) - len(line.lstrip())) * 4), [], '', 0
        room = W - 2 * left - indent
        for word in (part for w in re.findall(r'\S+\s?|\s', trim(line)) for part in (face.chop(w, size, room) if len(w) > 24 else [w])):
            if row and wide + face.width(word.rstrip(), size) > room:
                rows.append(row)
                row, wide = '', 0
            row, wide = row + word, wide + face.width(word, size)
        for part in [*rows, row]:
            if y - lead < top:
                sheets.append('')
                y = H - top
            y -= lead
            if part.strip():
                sheets[-1] += f'BT /T {number(size)} Tf {left + indent} {number(y)} Td {face.hex(part)} Tj ET\n'
    font = face.embed(out)
    return bound(out, [{'/Type': '/Page', '/MediaBox': [0, 0, W, H], '/Resources': {'/Font': {'/T': font}}, '/Contents': out.add(out.packed(s.encode()))} for s in sheets])


def find_soffice():
    usual = ('/Applications/LibreOffice.app/Contents/MacOS/soffice', r'C:\Program Files\LibreOffice\program\soffice.exe')
    return shutil.which('soffice') or shutil.which('libreoffice') or next((p for p in usual if os.path.exists(p)), None)


def office_pdf(b, what, timeout=180):
    """Let LibreOffice lay the document out, which keeps its real line and page breaks."""
    program = find_soffice() if what['ext'] else None
    if not program:
        raise Problem('office', f'This is {what["label"]}, which needs {"LibreOffice to turn it into pages, and that is not installed here" if what["ext"] else "the program that made it"}. {what["how"]}')
    with tempfile.TemporaryDirectory(prefix='onepdf-', ignore_cleanup_errors=True) as tmp:
        here = Path(tmp)
        source = here / f'document{what["ext"]}'
        source.write_bytes(b)
        try:                                                # its own profile, so an open LibreOffice does not get in the way
            subprocess.run([program, '--headless', '--norestore', f'-env:UserInstallation={(here / "profile").as_uri()}', '--convert-to', 'pdf', '--outdir', tmp, str(source)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            raise Problem('office', f'LibreOffice gave up on this file after {timeout} seconds. {what["how"]}') from None
        made = here / 'document.pdf'
        if not made.exists():
            raise Problem('damaged', f'This is {what["label"]}, but LibreOffice could not open it. It may be damaged or have a password. {what["how"]}')
        return made.read_bytes()


# ---- opening a PDF -------------------------------------------------------------------------------

class Doc:
    """An opened PDF: its pages, what is on them, and the way its links and bookmarks point."""

    def __init__(self, data, password=''):
        self.locked = self.restricted = self.repaired = False
        self.looks, self.ladders, self.pictures, self.bookmarks, self.names = [], {}, {}, None, None
        try:
            self.load(data, password)
        except Problem:
            raise
        except DependencyError:
            raise Problem('password', 'This file is locked with AES, and opening those needs one more part: pip install cryptography') from None
        except NotImplementedError:
            raise Problem('locked', 'This file is locked with a certificate or a rights-management service, so only the program it was made for can open it.') from None
        except Exception:
            try:
                self.load(mend(data), password)
            except Problem:
                raise
            except Exception:
                raise Problem('damaged', SENT_AGAIN) from None
            self.repaired = True
        else:
            self.repaired = not index_is_sound(data)

    def load(self, data, password):
        self.reader = PdfReader(BytesIO(data))
        if self.reader.is_encrypted:
            opened = self.reader.decrypt(password) if password else PasswordType.NOT_DECRYPTED
            self.locked = opened != PasswordType.NOT_DECRYPTED
            opened = opened or self.reader.decrypt('')
            if not opened:
                raise Problem('wrong-password' if password else 'password', 'That password does not open this file.' if password else 'This file needs a password to open.')
            self.restricted = opened != PasswordType.OWNER_PASSWORD and int(get(self.reader.trailer['/Encrypt'], '/P', -1)) & 0x0c != 0x0c
        self.root = self.reader.trailer['/Root']
        self.pages = [self.page(p) for p in self.reader.pages]
        if not self.pages:
            raise Problem('empty', 'This PDF opens but has no pages in it.')
        self.at = {p['num']: i for i, p in enumerate(self.pages)}

    @staticmethod
    def page(p):
        media = numbers_in(get(p, '/MediaBox'), 4)[:4]
        media = boxed(SAME, media) if media else [0, 0, 595.28, 841.89]
        crop = numbers_in(get(p, '/CropBox'), 4)[:4]
        box = boxed(SAME, crop) if crop else media
        box = [max(box[0], media[0]), max(box[1], media[1]), min(box[2], media[2]), min(box[3], media[3])]
        for better in (media, [0, 0, 595.28, 841.89]):
            box = box if box[2] - box[0] >= 1 and box[3] - box[1] >= 1 else better
        rot, unit = get(p, '/Rotate'), get(p, '/UserUnit')
        resources = get(p, '/Resources')
        return {'obj': p, 'num': p.indirect_reference.idnum if p.indirect_reference else -1, 'resources': resources if isinstance(resources, DictionaryObject) and not isinstance(resources, StreamObject) else DictionaryObject(), 'box': box,
                'rotate': half_up(float(rot) / 90) * 90 % 360 if isinstance(rot, NUMERIC) else 0, 'unit': float(unit) if isinstance(unit, NUMERIC) and unit > 0 else 1}

    def content_streams(self, pg):
        c, seen = dict.get(pg['obj'], '/Contents'), get(pg['obj'], '/Contents')
        return [s for s in (seen if isinstance(seen, ArrayObject) else [c]) if isinstance(solid(s), StreamObject)]

    def annotations(self, pg):
        found = get(pg['obj'], '/Annots')
        return [a for a in map(solid, found) if isinstance(a, DictionaryObject)] if isinstance(found, ArrayObject) else []

    def picture(self, im):
        if im['num'] not in self.pictures:
            self.pictures[im['num']] = Picture(im['stream'])
        return self.pictures[im['num']]

    def dest_index(self, d):
        """The page a link or bookmark points at, counted from 0, or -1."""
        d = solid(d)
        if isinstance(d, (NameObject, TextStringObject, ByteStringObject)):
            if self.names is None:
                try:
                    self.names = self.reader.named_destinations
                except Exception:                           # a damaged list of names only costs the links that use it
                    self.names = {}
            to = self.names[str(d)].get('/Page') if str(d) in self.names else None
        else:
            d = get(d, '/D') if isinstance(d, DictionaryObject) else d
            to = d[0] if isinstance(d, ArrayObject) and d else None
        return self.at.get(to.idnum, -1) if isinstance(to, IndirectObject) else int(to) if isinstance(to, NUMERIC) else -1

    def outline(self):
        """Bookmarks already in the file: [{title, page, kids}]."""
        seen = set()

        def read(o, depth):
            items = []
            while isinstance(o, DictionaryObject) and id(o) not in seen and len(items) < 400:
                seen.add(id(o))
                page, title = self.dest_index(get(o, '/Dest') or get(get(o, '/A'), '/D')), trim(str(get(o, '/Title', '')))
                kids = read(get(o, '/First'), depth + 1) if depth < 2 else []
                page = kids[0]['page'] if page < 0 and kids else page
                if title and page >= 0:
                    items.append({'title': title, 'page': page, 'kids': kids})
                o = get(o, '/Next')
            return items
        if self.bookmarks is None:
            self.bookmarks = read(get(get(self.root, '/Outlines'), '/First'), 0)
        return self.bookmarks


def index_is_sound(data):
    """Does the file's own index point where it says? If not, pypdf has rebuilt it from the parts."""
    at = re.findall(rb'startxref\s+(\d+)', data[-4096:])
    shift = max(0, data[:4096].find(b'%PDF-'))
    return bool(at) and any(re.match(rb'\s*(?:xref|\d+\s+\d+\s+obj)', data[p:p + 40]) for p in (int(at[-1]), int(at[-1]) + shift))


def mend(data):
    """Give a file whose end was lost a new index and page list, from the parts that survived."""
    if b'/Encrypt' in data:
        raise Problem('damaged', SENT_AGAIN)
    found, extra = {}, []
    for m in re.finditer(rb'(?<!\d)(\d{1,9})\s+(\d{1,5})\s+obj\b', data):
        found[int(m[1])] = m.start()
    for num, at in list(found.items()):                     # objects that were packed together inside a stream
        head, stream, _ = data[at:at + 600].partition(b'stream')
        first = re.search(rb'/First\s+(\d+)', head)
        if not stream or not first or b'/ObjStm' not in head:
            continue
        try:
            text = zlib.decompressobj().decompress(data[at + len(head) + 6:].lstrip(b'\r\n'))
        except zlib.error:
            continue
        places = list(map(int, text[:int(first[1])].split()))
        for k in range(0, len(places) - 1, 2):
            if places[k] not in found:
                start, end = places[k + 1], places[k + 3] if k + 3 < len(places) else len(text)
                extra.append((places[k], text[int(first[1]) + start:int(first[1]) + end]))
    out = bytearray(data + b'\nendstream\nendobj\n')
    for num, text in extra:
        found[num] = len(out)
        out += b'%d 0 obj\n%b\nendobj\n' % (num, text)

    def holds(num, pattern):
        end = out.find(b'endobj', found[num])
        return re.search(pattern, out[found[num]:min(end, found[num] + 4000)])
    order = sorted(found, key=found.get)
    root = next((n for n in order if holds(n, rb'/Type\s*/Catalog\b')), None)
    tree = holds(root, rb'/Pages\s+(\d+)') if root else None
    if not tree or int(tree[1]) not in found:
        kids = [n for n in order if holds(n, rb'/Type\s*/Page\b')]
        if not kids:
            raise Problem('damaged', SENT_AGAIN)
        root, pages = max(found) + 1, max(found) + 2
        for num, text in ((root, f'<</Type/Catalog/Pages {pages} 0 R>>'), (pages, f'<</Type/Pages/Count {len(kids)}/Kids[{" ".join(f"{k} 0 R" for k in kids)}]>>')):
            found[num] = len(out)
            out += f'{num} 0 obj\n{text}\nendobj\n'.encode()
    start = len(out)                                        # one run for each object, however far apart their numbers are
    out += b'xref\n0 1\n0000000000 65535 f \n' + b''.join(b'%d 1\n%010d 00000 n \n' % (n, found[n]) for n in sorted(found))
    return bytes(out + b'trailer\n<</Size %d/Root %d 0 R>>\nstartxref\n%d\n%%%%EOF\n' % (max(found) + 1, root, start))


# ---- what is on a page ---------------------------------------------------------------------------

def look_at(doc, pg):
    """Which pictures a page shows and how large, how much writing, which way it runs, and the box
    everything falls inside, without drawing anything."""
    out = {'images': [], 'text': 0, 'hidden': 0, 'paints': 0, 'angles': {}, 'extent': None, 'colour': False, 'line': 'grey', 'unclosed': 0}
    try:
        streams = [solid(s).get_data() for s in doc.content_streams(pg)]
        if sum(map(len, streams)) > 24e6:
            return {**out, 'paints': 1, 'huge': True}
        page = StreamObject()
        page._data = b'\n'.join(streams)
        out['unclosed'] = walk(doc, page, pg['resources'], SAME, out, 0)
    except Exception:
        out['paints'] += 1
    for im in out['images']:
        box = pg['box']
        im['dpi'] = max(doc.picture(im).w / max(im['w'], 0.1), doc.picture(im).h / max(im['h'], 0.1)) * 72 / pg['unit']
        im['cover'] = im['w'] * im['h'] / ((box[2] - box[0]) * (box[3] - box[1]))
    return out


PLAIN = {'/DeviceGray': 'grey', '/G': 'grey', '/CalGray': 'grey', '/DeviceRGB': 'rgb', '/RGB': 'rgb', '/CalRGB': 'rgb', '/DeviceCMYK': 'cmyk', '/CMYK': 'cmyk'}
COLOURS = {b'g': 'grey', b'rg': 'rgb', b'k': 'cmyk', b'sc': '', b'scn': ''}


def inks(v, spaces, depth=0):
    """What `sc` and `scn` are choosing from: plain colours, inks by name, or something else."""
    v = solid(v)
    if isinstance(v, NameObject):
        return PLAIN.get(v) or (inks(dict.get(spaces, v), spaces, depth + 1) if v in spaces and depth < 3 else 'other')
    kind = solid(v[0]) if isinstance(v, ArrayObject) and v else None
    if kind == '/ICCBased':
        return {1: 'grey', 3: 'rgb', 4: 'cmyk'}.get(get(solid(v[1]), '/N'), 'other')
    if kind == '/Separation':
        return 'black-ink' if solid(v[1]) in ('/Black', '/All', '/None') else 'ink'
    return 'ink' if kind == '/DeviceN' else PLAIN.get(kind, 'other') if isinstance(kind, NameObject) else 'other'


def tinted(kind, n):
    if kind in ('rgb', 'cmyk'):
        return len(n) >= (3 if kind == 'rgb' else 4) and max(n[:3]) - min(n[:3]) > 0.03
    return any(v > 0 for v in n) if kind == 'ink' else kind == 'other'


def grown(box, b):
    return [min(box[0], b[0]), min(box[1], b[1]), max(box[2], b[2]), max(box[3], b[3])] if box else b


def walk(doc, stream, resources, ctm, out, depth):
    """Read one stream of drawing orders. Returns how many times it saves its state without putting it back."""
    stack, white, space, path, tm, tlm, hidden, size, spaces = [], False, 'grey', None, SAME, SAME, False, 0, get(resources, '/ColorSpace', {})

    def reach(b):
        out['extent'] = grown(out['extent'], b)

    def painted():
        out['paints'] += 1
        if path:
            reach(path)

    def length(s):
        return len(s.original_bytes.strip(b'\t\n\x0b\x0c\r \xa0')) if isinstance(s, (TextStringObject, ByteStringObject)) else 0
    for args, op in ContentStream(stream, doc.reader).operations:
        nums = [float(a) for a in args if isinstance(a, NUMERIC)] if isinstance(args, list) else []
        if op == b'q':
            stack.append((ctm, white, space))
        elif op == b'Q':
            ctm, white, space = stack.pop() if stack else (ctm, white, space)
        elif op in (b'm', b'l', b'c', b'v', b'y'):
            for x, y in zip(nums[::2], nums[1::2]):
                path = grown(path, boxed(ctm, [x, y, x, y]))
        elif op == b're' and len(nums) >= 4:
            x, y, w, h = nums[-4:]
            path = grown(path, boxed(ctm, [x, y, x + w, y + h]))
        elif op == b'Tf':
            size = nums[-1] if nums else size
        elif op == b'cm' and len(nums) >= 6:
            ctm = mul(nums[-6:], ctm)
        elif op == b'BT':
            tm = tlm = SAME
        elif op == b'Tm' and len(nums) >= 6:
            tm = tlm = nums[-6:]
        elif op == b'Tr':
            hidden = nums[-1:] == [3]
        elif op in (b'Td', b'TD') and len(nums) >= 2:
            tm = tlm = mul([1, 0, 0, 1, *nums[-2:]], tlm)
        elif op in (b'Tj', b'TJ', b"'", b'"') and args:
            n = sum(map(length, args[-1])) if isinstance(args[-1], ArrayObject) else length(args[-1])
            if n:
                m = mul(tm, ctm)
                turn = half_up(math.atan2(m[1], m[0]) / (math.pi / 2)) * 90 % 360
                out['angles'][turn] = out['angles'].get(turn, 0) + n
                out['hidden' if hidden else 'text'] += n
                if not hidden:
                    reach(boxed(m, [0, 0, 0, size * 0.75]))
        elif op == b'cs':
            space, white = inks(args[-1] if args else None, spaces), False
        elif op == b'CS':
            out['line'] = inks(args[-1] if args else None, spaces)
        elif op in COLOURS:
            space = COLOURS[op] or space
            white = bool(nums) and (min(nums) >= 0.99 if space in ('grey', 'rgb') else space != 'other' and not any(nums))
            out['colour'] |= tinted(space, nums)
        elif op.lower() in COLOURS:                         # the same in capitals is for lines
            out['colour'] |= tinted(COLOURS[op.lower()] or out['line'], nums)
        elif op in (b'f', b'F', b'f*', b'S', b's', b'B', b'B*', b'b', b'b*'):
            if op.lower()[:1] != b'f' or not white:
                painted()
            path = None
        elif op == b'n':
            path = None
        elif op in (b'sh', b'INLINE IMAGE'):
            out['paints'] += 1
            out['colour'] = True
            if op != b'sh':
                reach(boxed(ctm, [0, 0, 1, 1]))
        elif op == b'Do' and args and isinstance(args[-1], NameObject):
            ref = dict.get(get(resources, '/XObject', {}), args[-1])
            x = solid(ref)
            if not isinstance(x, StreamObject):
                continue
            if get(x, '/Subtype') == '/Image':
                out['images'].append({'num': ref.idnum if isinstance(ref, IndirectObject) else -1, 'stream': x, 'w': math.hypot(ctm[0], ctm[1]), 'h': math.hypot(ctm[2], ctm[3]), 'ctm': ctm})
                reach(boxed(ctm, [0, 0, 1, 1]))
            elif get(x, '/Subtype') == '/Form' and depth < 10:
                inner = get(x, '/Resources')
                walk(doc, x, inner if isinstance(inner, DictionaryObject) else resources, mul(numbers_in(get(x, '/Matrix'), 6) or SAME, ctm), out, depth + 1)
    return len(stack)


def clear_space(look, pg):
    """Clear space between the paper's edge and whatever is printed: top, right, bottom, left as read."""
    b, e, k = pg['box'], look['extent'], pg['rotate'] // 90
    if not e:
        return [0, 0, 0, 0] if look['paints'] else [half_up(v / 2) for v in (b[3] - b[1], b[2] - b[0]) * 2]
    gap = [max(0, half_up(v)) for v in (b[3] - e[3], b[2] - e[2], e[1] - b[1], e[0] - b[0])]
    return [half_up(gap[(i - k + 4) % 4] * pg['unit']) for i in range(4)]


def text_turn(look, rotate):
    """How far the writing must be turned (clockwise, as the reader sees it) to stand upright."""
    total = sum(look['angles'].values())
    best = max(sorted(look['angles']), key=look['angles'].get, default=0)
    return (best - rotate) % 360 if total >= 40 and look['angles'][best] / total >= 0.8 else 0


# ---- scans: plain arithmetic on a small greyscale copy -------------------------------------------

def ink(grey):
    """Pixels clearly darker than the paper around them. The outer edge is ignored, because scanner
    lids and punched holes leave shadows there."""
    (w, h), data, cell = grey.size, grey.tobytes(), 24
    mx, my, rows = half_up(w * 0.05), half_up(h * 0.05), [bytes(w)] * h
    for top in range(0, h, cell):
        band = [data[y * w:(y + 1) * w] for y in range(top, min(h, top + cell))]
        limit = []
        for x in range(0, w, cell):
            found = sorted(b''.join(r[x:x + cell] for r in band), reverse=True)
            limit += [found[math.ceil(len(found) * 0.35) - 1] - 28] * cell
        for y, r in enumerate(band, top):
            if my <= y < h - my:
                rows[y] = bytes(v < p and mx <= x < w - mx for x, (v, p) in enumerate(zip(r, limit)))
    columns = [bytes(c) for c in zip(*rows)]
    across, down = [sum(r) for r in rows], [sum(c) for c in columns]
    total = sum(across)

    def edge(sums):                                         # how far in the first real ink is
        seen = 0
        for i, n in enumerate(sums):
            seen += n
            if seen > total * 0.002:
                return i
        return len(sums) - 1
    # The box nearly all the ink falls in, as fractions, with a little room to breathe.
    box = [edge(down) / w - 0.03, edge(across) / h - 0.03, 1 - edge(down[::-1]) / w + 0.03, 1 - edge(across[::-1]) / h + 0.03] if total > 40 else None
    return {'rows': rows, 'columns': columns, 'across': across, 'down': down, 'total': total, 'share': total / max(1, (w - 2 * mx) * (h - 2 * my)), 'mx': mx, 'my': my,
            'box': box and [rounded(max(0, min(1, v)), 3) for v in box]}


def is_spread(found):
    """Two book pages scanned side by side: a landscape sheet with writing left and right and, between
    them, a gutter that is either clean paper or one solid shadow from top to bottom."""
    w, h, down = len(found['columns']), len(found['rows']), found['down']
    if not h * 1.2 <= w <= h * 1.75 or found['share'] < 0.01:
        return False
    run = best = middle = dark = 0
    for x in range(half_up(w * 0.4), half_up(w * 0.6)):
        solid = down[x] > h * 0.6
        dark += down[x] if solid else 0
        run = run + 1 if solid or down[x] < h * 0.012 else 0
        if run > best:
            best, middle = run, x - run / 2
    if best < w * 0.02:
        return False
    writing = [n if n <= h * 0.6 else 0 for n in down]
    left = sum(n for x, n in enumerate(writing) if x < middle)
    return min(left, sum(writing) - left) > (found['total'] - dark) * 0.3


def scan_turn(found):
    """Lines of writing make the row totals jump up and down; turned pages do the same by column. The
    straight left edge of writing then says which way is up. Returns (turn, sure)."""
    columns, mx, my = found['columns'], found['mx'], found['my']
    w, h = len(columns), len(found['rows'])
    if not 0.004 <= found['share'] <= 0.45:
        return 0, False

    def jump(totals, span):
        steps = sum(((b - a) / span) ** 2 for a, b in zip(totals, totals[1:]))
        return steps * span / sum(totals[1:]) if any(totals[1:]) else 0
    across, down = jump(found['across'][my:h - my], w), jump(found['down'][mx:w - mx], h)
    if down < across * 1.8:
        return 0, across > down * 1.3
    # Sideways. Read the columns as lines: how ragged is each end?
    lines = [c for c, n in zip(columns, found['down']) if n >= max(1, h * 0.02)]

    def ragged(ends):
        low = sorted(ends)[int(len(ends) * 0.1)] if ends else 0
        return sum(min(60, abs(v - low)) for v in ends) / max(1, len(ends))
    top, bottom = ragged([c.find(1) for c in lines]), ragged([h - 1 - c.rfind(1) for c in lines])
    # Straight edge at the top: lines run downwards, so the page needs turning anticlockwise (270).
    return 270 if top < bottom else 90, abs(top - bottom) > 3


def judge(facts, grey, hidden, full, alone):
    """Is this scan blank, two pages side by side, or lying on its side? full: the picture is the whole
    page; alone: there is nothing else on it."""
    found = ink(grey)
    facts.update({'ink': found['box']} if found['box'] and full else {})
    if found['share'] < 0.0006:                             # blank paper still has a little grain
        facts['blank'] = alone and hidden <= 20
        return
    turn, sure = scan_turn(found) if hidden <= 40 and not facts['turn'] else (0, False)     # the hidden text of a searchable scan already says
    if turn:
        facts.update(turn=turn, sure=sure)
    elif not facts['turn'] and is_spread(found):
        facts['spread'] = True


def grey_of(doc, look, pg):
    """A small grey copy of a scan, turned the way the page shows it, or None if it cannot be read."""
    big = max(look['images'], key=lambda im: im['cover'])
    if big['cover'] <= 0.5:
        return from_strips(doc, look, pg)
    whole = doc.picture(big).open(quick=True)
    ccw = half_up(math.atan2(big['ctm'][1], big['ctm'][0]) / (math.pi / 2)) * 90
    return whole and upright(small_grey(whole), (pg['rotate'] - ccw) % 360)


def upright(grey, turn):
    return grey.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}[turn]) if turn else grey


def from_strips(doc, look, pg):
    """Some scanners cut a page into strips. Put them back together on one small sheet."""
    box = pg['box']
    k = 480 / max(box[2] - box[0], box[3] - box[1])
    sheet_ = Image.new('L', (half_up((box[2] - box[0]) * k), half_up((box[3] - box[1]) * k)), 255)
    for im in look['images']:
        strip = doc.picture(im).open(quick=True)
        if not strip or im['ctm'][0] <= 0 or im['ctm'][3] <= 0 or im['ctm'][1]:
            return None
        x0, y0, x1, y1 = (half_up(v * k) for v in (im['ctm'][4] - box[0], box[3] - im['ctm'][5] - im['h'], im['ctm'][4] - box[0] + im['w'], box[3] - im['ctm'][5]))
        sheet_.paste(strip.convert('L').resize((min(960, max(1, x1 - x0)), min(960, max(1, y1 - y0))), Image.BOX), (x0, y0))
    return upright(sheet_, pg['rotate'])


# ---- opening any file ----------------------------------------------------------------------------

def to_pdf(data, what, notes):
    """The bytes of a PDF for whatever this is, adding anything worth saying to notes."""
    kind = what['kind']
    if kind == 'empty':
        raise Problem('empty', 'This file is empty: 0 bytes. It may not have finished downloading or syncing.')
    if kind in ('no', 'zip'):
        raise Problem('format', what.get('why') or 'This zip could not be opened up. Unzip it and put what is inside in the folder instead.')
    if kind == 'office':
        pdf = office_pdf(data, what)
        notes.append('Turned into a PDF by LibreOffice, with its own line and page breaks.')
        return pdf
    if kind == 'text':
        notes.append('Plain text, laid out on A4 pages.')
        return text_pdf(what['text'], notes)
    if kind == 'tiff':
        try:
            pdf, skipped = tiff_pdf(data)
        except OSError:
            raise Problem('damaged', 'This TIFF is too damaged to read. Ask for it to be sent or scanned again.') from None
        if skipped:
            notes.append(f'{plural(len(skipped), "page")} in this TIFF could not be read (number {list_of(map(str, skipped))}). Check nothing you need is missing.')
        return pdf
    if (kind == 'jpeg' and b'\xff\xd9' not in data) or (kind == 'png' and b'IEND' not in data[-64:]):
        notes.append('This photo was cut off before it finished copying, so the bottom may be missing. Copy it across again if you can.')
    try:
        return data if kind == 'pdf' else jpeg_pdf(data) if kind == 'jpeg' else picture_pdf(data)
    except Problem:
        raise
    except Exception:
        raise Problem('format', 'This is an iPhone HEIC photo, which it cannot open. On the phone, share it to yourself by Mail (it arrives as a JPEG) and use that copy.' if kind == 'heic'
                      else 'This picture could not be opened. It may be damaged; try saving it again as a JPEG or PNG.') from None


@contextlib.contextmanager
def hush():
    """The TIFF library grumbles about every damaged line straight to the terminal. Its complaints are
    already covered by the plain notes, so they are sent nowhere."""
    sys.stderr.flush()
    kept, nowhere = os.dup(2), os.open(os.devnull, os.O_WRONLY)
    os.dup2(nowhere, 2)
    try:
        yield
    finally:
        sys.stderr.flush()
        os.dup2(kept, 2)
        os.close(kept)
        os.close(nowhere)


@hush()
def open_file(file_id, name, data, password=''):
    """(record, doc). The record is {id, name, kind, size, hash, pages, notes, text}, or one with
    `problem` and `code`, and doc None, when the file cannot be used."""
    rec = {'id': file_id, 'name': name, 'size': len(data), 'hash': hashlib.sha1(data, usedforsecurity=False).hexdigest(), 'notes': [], 'pages': [], 'text': ''}
    what = kind_of(data, name)
    rec['kind'] = what['kind']
    try:
        doc = Doc(to_pdf(data, what, rec['notes']), password)
        rec['picture'] = what['kind'] in ('jpeg', 'png', 'image', 'heic')
        rec['outline'] = [{'title': o['title'], 'page': o['page']} for o in doc.outline()]
        about_file(doc, rec)
        for pg in doc.pages:
            rec['pages'].append(about_page(doc, pg, rec['picture']))
    except Problem as e:
        return {**rec, 'problem': str(e), 'code': e.code, 'pages': []}, None
    except Exception:
        return {**rec, 'problem': 'This file could not be read. It may be damaged; try opening it yourself and saving it again.', 'code': 'damaged', 'pages': []}, None
    rec['text'] = '\n'.join(p['words'] for p in rec['pages'][:2])
    comments = sum(p['comments'] for p in rec['pages'])
    if comments:
        rec['notes'].append(f'{plural(comments, "comment or mark-up", "comments or mark-ups")} {"is" if comments == 1 else "are"} in this file and will show. Use --no-comments to leave them out.')
    unseen = sum(p.pop('unseen') for p in rec['pages'])
    if unseen:
        rec['notes'].append(f'{plural(unseen, "comment or mark-up", "comments or mark-ups")} in this file {"was" if unseen == 1 else "were"} saved without a picture of {"itself" if unseen == 1 else "themselves"}, so {"it" if unseen == 1 else "they"} will not show in the pack.')
    unseen = [i for i, p in enumerate(rec['pages'], 1) if p.get('ask')]
    if unseen:
        rec['notes'].append(f'The scan on {pages_named(unseen)} could not be looked at closely, so check it is not blank or sideways.')
    return rec, doc


def about_file(doc, rec):
    if get(get(doc.reader.trailer, '/Info'), '/Producer') == PRODUCER.decode():
        rec['ours'] = True
    if doc.repaired:
        rec['notes'].append('This file was damaged. It has been rebuilt from the parts that survived, so check its pages are all there.')
    if doc.locked:
        rec['notes'].append('Unlocked with the password you gave. The copy in your pack has no password.')
    elif doc.restricted:
        rec['notes'].append('This file opens freely but asks not to be edited or copied from. Check you are allowed to reuse it.')
    form = get(doc.root, '/AcroForm')
    if not isinstance(form, DictionaryObject):
        return
    rec['form'] = True
    if '/XFA' in form:
        rec['notes'].append('This is an older fill-in form that only Adobe can show properly. If its pages look wrong here, open it in Adobe Reader and print it to PDF first.')
    signed, waiting = False, [(f, 0) for f in get(form, '/Fields', [])]
    for ref, depth in waiting:                                 # grows while it is read: fields sit inside fields
        f = solid(ref)
        if not isinstance(f, DictionaryObject) or depth > 8:
            continue
        signed = signed or (get(f, '/FT') == '/Sig' and get(f, '/V') is not None)
        waiting += [(k, depth + 1) for k in get(f, '/Kids', [])]
    if signed:
        rec['notes'].append('This file carries a certificate-based digital signature. The pages will look the same in the pack, but the certificate cannot survive being combined, so keep the original and send it too if they need to verify it.')


def about_page(doc, pg, picture):
    look, box, unit = look_at(doc, pg), pg['box'], pg['unit']
    doc.looks.append(look)
    w, h = rounded((box[2] - box[0]) * unit, 2), rounded((box[3] - box[1]) * unit, 2)
    w, h = (h, w) if pg['rotate'] % 180 else (w, h)
    big = max(look['images'], key=lambda im: im['cover'], default=None)
    scan = bool(big and sum(im['cover'] for im in look['images']) > 0.5 and look['text'] < 40)
    annots = [(a, str(get(a, '/Subtype', ''))) for a in doc.annotations(pg)]
    kinds, marks = [k for _, k in annots], [bool(get(a, '/AP')) for a, k in annots if k and k not in ('/Link', '/Widget', '/Popup')]
    facts = {'w': w, 'h': h, 'clear': clear_space(look, pg), 'picture': picture, 'blank': False, 'turn': text_turn(look, pg['rotate']), 'scan': scan,
             'comments': sum(marks), 'unseen': len(marks) - sum(marks), 'chars': look['text'], 'words': ''}
    answers = [v for v in (get(a, '/V') or get(get(a, '/Parent'), '/V') for a, k in annots if k == '/Widget') if v and isinstance(v, TextStringObject)]
    facts.update({'answers': '\n'.join(answers)} if answers else {})
    if not (look['text'] or look['hidden'] or look['paints'] or look['images'] or kinds):
        facts['blank'] = True
    if (look['text'] or look['hidden']) and 'huge' not in look:
        try:
            facts['words'] = pg['obj'].extract_text()
        except Exception:                                   # the page still goes in; it just cannot be matched by its words
            facts['words'] = ''
    if scan:
        facts['dpi'] = half_up(big['dpi'])
        grey = grey_of(doc, look, pg)
        if grey:
            strips, (a, b, c, d, *_) = big['cover'] <= 0.5, big['ctm']
            judge(facts, grey, look['hidden'], strips or (big['cover'] > 0.9 and abs(a * b) + abs(c * d) < 1),
                  not (look['text'] or look['paints'] or sum(marks) or answers) and (strips or len(look['images']) == 1))
        else:
            facts['ask'] = True                             # it cannot be judged here, so the notes say so
    return facts
