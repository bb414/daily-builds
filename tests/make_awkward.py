"""PDFs in the odd shapes the reader has to cope with, made with other people's tools (pypdf, qpdf,
reportlab-free raw bytes) so the app's own writer is never testing itself. Prints nothing; writes
into the folder given."""
import io
import sys
from pathlib import Path

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject

ROOT, OUT = Path(__file__).resolve().parent.parent, Path(sys.argv[1])
CV, LETTER = ROOT / 'samples/Malinova_CV_final_v3.pdf', ROOT / 'samples/Reference - Dr Okafor.pdf'


def save(writer, name):
    with open(OUT / name, 'wb') as f:
        writer.write(f)


for method in ('RC4-40', 'RC4-128', 'AES-128', 'AES-256-R5', 'AES-256'):
    w = PdfWriter()
    w.append(CV)
    w.encrypt('háslo' if method.startswith('AES-256') else 'secret', 'owner', algorithm=method)
    save(w, f'locked {method}.pdf')

w = PdfWriter()                                           # opens freely, but asks not to be edited
w.append(CV)
w.encrypt('', 'owner', permissions_flag=4, algorithm='AES-128')
save(w, 'restricted.pdf')

w = PdfWriter()                                           # turned pages, an offset crop box, UserUnit
w.append(LETTER)
w.append(LETTER)
w.append(LETTER)
w.pages[0].rotate(90)
w.pages[1].cropbox.lower_left, w.pages[1].cropbox.upper_right = (50, 400), (545, 800)
w.pages[2][NameObject('/UserUnit')] = FloatObject(1.5)
save(w, 'shapes.pdf')

w = PdfWriter()                                           # a filled-in form: one answer drawn, one not
page = w.add_blank_page(595, 842)
fields = ArrayObject()
for i, (name, value) in enumerate((('Surname', 'Nováková'), ('Post applied for', 'Shop manager'))):
    a = DictionaryObject({NameObject('/Type'): NameObject('/Annot'), NameObject('/Subtype'): NameObject('/Widget'), NameObject('/FT'): NameObject('/Tx'), NameObject('/T'): TextStringObject(name),
                          NameObject('/V'): TextStringObject(value), NameObject('/Rect'): ArrayObject([FloatObject(v) for v in (72, 700 - i * 60, 300, 720 - i * 60)]), NameObject('/F'): NumberObject(4)})
    ref = w._add_object(a)
    fields.append(ref)
page[NameObject('/Annots')] = fields
w._root_object[NameObject('/AcroForm')] = w._add_object(DictionaryObject({NameObject('/Fields'): fields}))
save(w, 'form.pdf')

w = PdfWriter()                                           # bookmarks, an inside link and an outside one
w.append(CV)
w.append(LETTER)
w.add_outline_item('Curriculum vitae', 0)
w.add_outline_item('Reference', 3)
from pypdf.annotations import Link                        # noqa: E402
from pypdf.generic import Fit                             # noqa: E402
w.add_annotation(0, Link(rect=(64, 600, 200, 620), target_page_index=3, fit=Fit.fit()))
w.add_annotation(0, Link(rect=(64, 560, 200, 580), url='https://example.org/'))
save(w, 'linked.pdf')

data = CV.read_bytes()
(OUT / 'bad index.pdf').write_bytes(data.replace(b'startxref\n', b'startxref\n9'))
(OUT / 'junk first.pdf').write_bytes(b'HTTP/1.1 200 OK\r\n\r\n' + data)
(OUT / 'cut off.pdf').write_bytes(data[:int(len(data) * 0.8)])
(OUT / 'not really.pdf').write_bytes(b'%PDF-1.4\nnothing to see here\n%%EOF')

grey = Image.linear_gradient('L').resize((1240, 1754))
for name, img, kw in (('lzw.tif', grey, {'compression': 'tiff_lzw'}), ('packbits.tif', grey.convert('RGB'), {'compression': 'packbits'}), ('palette.png', grey.convert('P'), {}), ('see-through.png', Image.new('RGBA', (300, 200), (200, 30, 60, 0)), {}),
                      ('deep.png', Image.new('I;16', (200, 100), 40000), {}), ('cmyk.jpg', Image.new('CMYK', (400, 300), (0, 200, 200, 10)), {})):
    b = io.BytesIO()
    img.save(b, {'tif': 'TIFF', 'png': 'PNG', 'jpg': 'JPEG'}[name[-3:]], **kw)
    (OUT / name).write_bytes(b.getvalue())
for k in range(1, 9):                                     # the eight ways up a phone can hold a photo
    img = Image.new('RGB', (400, 300), (240, 240, 240))
    img.paste((200, 0, 0), (0, 0, 120, 90))               # red in the stored top left
    exif = Image.Exif()
    exif[0x0112] = k
    img.save(OUT / f'way up {k}.jpg', quality=90, exif=exif)
assert len(PdfReader(OUT / 'linked.pdf').outline) == 2
