import io
import unittest
import zipfile
from unittest import mock

from helpers import SAMPLES, Case, photo, saved, scanned, typed, writing
from PIL import Image
from pypdf import PdfWriter

from onepdf import files
from onepdf.build import Stream

AWKWARD = SAMPLES / 'awkward'


def locked(password, algorithm='AES-256'):
    w = PdfWriter()
    w.append(io.BytesIO(typed(['Behind a password'])))
    w.encrypt(password, 'owner', algorithm=algorithm)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


class Kinds(Case):
    def test_judged_by_what_is_inside(self):
        im = photo(60, 80)
        for data, kind in ((typed(['a']), 'pdf'), (saved(im, 'JPEG'), 'jpeg'), (saved(im, 'PNG'), 'png'), (saved(im, 'WEBP'), 'image'), (saved(im, 'GIF'), 'image'), (saved(im, 'TIFF'), 'tiff'), (b'', 'empty'),
                           ('Straße'.encode('cp1252'), 'text'), ('text'.encode('utf-16'), 'text'), (b'{\\rtf1 hi}', 'office'), (b'<!DOCTYPE html><p>', 'office'), (b'\0\0\0\x18ftypheic', 'heic'), (b'\0\0\0\x18ftypisom', 'no'), (bytes(range(256)), 'no')):
            self.assertEqual(files.kind_of(data, 'whatever.pdf')['kind'], kind)

    def test_every_problem_says_what_to_do(self):
        heic = b'\0\0\0\x18ftypheic' + bytes(40)
        for data, words in ((b'', '0 bytes'), (b'%PDF-1.4 and nothing more', 'sent again'), (heic, 'Mail'), (b'\xff\xd8\xff\xe0 oops', 'too damaged'), (b'II*\0 oops', 'damaged'), (b'PK\x03\x04 oops', 'damaged'), (b'\xd0\xcf\x11\xe0' + 'EncryptedPackage'.encode('utf-16-le'), 'password')):
            rec, doc = files.open_file('f1', 'a.pdf', data)
            self.assertIsNone(doc)
            self.assertIn(words, rec['problem'])
            self.assertEqual(rec['pages'], [])


class Pictures(Case):
    def test_a_phone_photo_is_turned_and_loses_its_location(self):
        data = (SAMPLES / 'IMG_5521.JPG').read_bytes()
        self.assertIn(b'Invented Phones', data)
        rec, _ = self.opened('IMG_5521.JPG', data)
        self.assertEqual((rec['pages'][0]['w'], rec['pages'][0]['h']), (793.71, 595.28))
        self.assertNotIn(b'Invented Phones', files.jpeg_pdf(data))

    def test_lossless_pictures_come_back_pixel_for_pixel(self):
        im = photo(120, 90)
        for one, kind in ((im, 'PNG'), (im.convert('L'), 'PNG'), (im.convert('1'), 'TIFF'), (im.convert('P'), 'PNG')):
            rec, doc = self.opened('a', saved(one, kind))
            made = doc.picture(doc.looks[0]['images'][0]).open()
            self.assertEqual(made.convert('RGB').tobytes(), one.convert('RGB').tobytes())

    def test_see_through_parts_are_white_paper(self):
        _, doc = self.opened('a.png', saved(Image.new('RGBA', (40, 40), (255, 0, 0, 0)), 'PNG'))
        self.assertEqual(doc.picture(doc.looks[0]['images'][0]).open().getpixel((5, 5)), 255)

    def test_office_scanner_tiff(self):
        rec, _ = self.opened('claim.tif', (AWKWARD / 'Office scanner claim.tif').read_bytes())
        self.assertEqual([(p['blank'], p['turn'], p['dpi']) for p in rec['pages']], [(False, 0, 209)] * 2)

    def test_a_photo_cut_short_says_so(self):
        rec, _ = self.opened('a.jpg', saved(photo(), 'JPEG')[:60000])
        self.assertIn('cut off', rec['notes'][0])


class Scans(Case):
    def test_sideways_scans_are_turned_back(self):
        page = writing()
        for turned, back in ((0, 0), (90, 90), (270, 270)):                  # turned is anticlockwise, back is clockwise
            rec, _ = self.opened('scan.pdf', scanned(page.rotate(turned, expand=True)))
            self.assertEqual((rec['pages'][0]['turn'], rec['pages'][0]['blank']), (back, False))

    def test_two_book_pages_side_by_side(self):
        sheet = Image.new('L', (2480, 1754), 250)
        for x in (0, 1240):
            sheet.paste(writing(), (x, 0))
        rec, _ = self.opened('book.pdf', scanned(sheet))
        self.assertTrue(rec['pages'][0]['spread'])
        self.assertNotIn('spread', self.opened('scan.pdf', scanned(writing()))[0]['pages'][0])

    def test_a_page_cut_into_strips_is_judged_whole(self):
        def strips(out, pages):
            page, show, shown = writing().rotate(90, expand=True), '', {}
            for k in range(8):
                part = page.crop((0, page.height * k // 8, page.width, page.height * (k + 1) // 8))
                shown[f'/S{k}'] = out.add(Stream({**files.image_dict(part.width, part.height, 1), '/Filter': '/DCTDecode'}, saved(part, 'JPEG')))
                show += f'q 842 0 0 {595 / 8} 0 {595 * (7 - k) / 8} cm /S{k} Do Q\n'
            pages[0].update({'/MediaBox': [0, 0, 842, 595], '/Resources': {'/XObject': shown}, '/Contents': out.add(Stream({}, show.encode()))})
        rec, _ = self.opened('strips.pdf', typed([], extra=strips))
        self.assertEqual((rec['pages'][0]['scan'], rec['pages'][0]['turn'], rec['pages'][0]['blank']), (True, 90, False))

    def test_where_the_ink_is(self):
        x0, y0, x1, y1 = self.opened('scan.pdf', scanned(writing()))[0]['pages'][0]['ink']
        self.assertTrue(0.05 < x0 < 0.1 and 0.03 < y0 < 0.1 and 0.6 < x1 < 1 and 0.8 < y1 < 0.95)

    def test_blank_sheets(self):
        grain = Image.effect_noise((1240, 1754), 6).point(lambda v: min(255, v + 110))
        rec, _ = self.opened('scan.pdf', scanned(writing(), grain))
        self.assertEqual([p['blank'] for p in rec['pages']], [False, True])

    def test_typed_pages(self):
        rec, _ = self.opened('a.pdf', typed(['Hello'], []))
        self.assertEqual([(p['blank'], p['scan'], p['chars'], p['words']) for p in rec['pages']], [(False, False, 5, 'Hello'), (True, False, 0, '')])
        self.assertEqual(rec['pages'][0]['clear'], [90, 523, 752, 72])


class Locks(Case):
    def test_passwords(self):
        for how in ('RC4-128', 'AES-128', 'AES-256'):
            data = locked('sesame', how)
            self.assertEqual(files.open_file('f1', 'a.pdf', data)[0]['code'], 'password')
            self.assertEqual(files.open_file('f1', 'a.pdf', data, 'wrong')[0]['code'], 'wrong-password')
            rec, _ = self.opened('a.pdf', data, password='sesame')
            self.assertEqual(rec['text'], 'Behind a password')

    def test_a_file_anyone_can_open_needs_no_password(self):
        rec, doc = self.opened('a.pdf', locked(''), password='not needed')
        self.assertFalse(doc.locked)

    def test_the_locked_sample(self):
        name = 'Locked reference (password is sample).pdf'
        rec, _ = self.opened(name, (AWKWARD / name).read_bytes(), password='sample')
        self.assertIn('Reference for Tereza Malinová', rec['text'])


class Damage(Case):
    def test_the_download_that_stopped_early(self):
        rec, _ = self.opened('cut.pdf', (AWKWARD / 'Receipts download cut short.pdf').read_bytes())
        self.assertEqual([p['words'].split('\n')[0] for p in rec['pages']], [f'Travel receipts, sheet {n} of 3' for n in (1, 2, 3)])
        self.assertIn('damaged', rec['notes'][0])

    def test_pages_packed_inside_streams_survive_too(self):
        data = typed(['First page'], ['Second page'])
        rec, _ = self.opened('cut.pdf', data[:data.rindex(b'/XRef') - 20])
        self.assertEqual([p['words'] for p in rec['pages']], ['First page', 'Second page'])

    def test_a_wrong_index_is_rebuilt(self):
        data = typed(['Still here']).replace(b'startxref\n', b'startxref\n9')
        rec, _ = self.opened('a.pdf', data)
        self.assertEqual((rec['text'], len(rec['notes'])), ('Still here', 1))

    def test_a_wild_object_number_costs_nothing(self):
        data = (AWKWARD / 'Receipts download cut short.pdf').read_bytes()
        rec, _ = self.opened('cut.pdf', data + b'\n99999999 0 obj\n<<>>\nendobj\n')
        self.assertEqual(len(rec['pages']), 3)

    def test_nothing_crashes_on_shortened_files(self):
        for data in (typed(['One'], ['Two']), saved(writing(300, 400), 'PNG'), (AWKWARD / 'Office scanner claim.tif').read_bytes()):
            for part in range(0, len(data), max(1, len(data) // 25)):
                rec, doc = files.open_file('f1', 'a.pdf', data[:part])
                self.assertTrue(rec.get('problem') or (doc and rec['pages']))


class Documents(Case):
    def test_plain_text_keeps_its_lines_and_wraps_long_ones(self):
        rec, doc = self.opened('notes.txt', ('Řeřicha\n\n    Indented\n' + 'long words ' * 30 + '\n' + 'x\n' * 60).encode())
        self.assertEqual(len(rec['pages']), 2)
        self.assertEqual([s.strip() for s in rec['pages'][0]['words'].split('\n') if s.strip()][:2], ['Řeřicha', 'Indented'])
        self.assertGreaterEqual(rec['pages'][0]['clear'][1], 60)

    def test_office_files_need_libreoffice(self):
        data = (SAMPLES / 'Reference - J Lindqvist.docx').read_bytes()
        with mock.patch.object(files, 'find_soffice', return_value=None):
            rec, _ = files.open_file('f1', 'a.docx', data)
        self.assertIn('LibreOffice', rec['problem'])
        self.assertIn('Save As, PDF', rec['problem'])

    @unittest.skipUnless(files.find_soffice(), 'LibreOffice is not installed')
    def test_word_and_rich_text_through_libreoffice(self):
        for name, data in (('wrong name.pdf', (SAMPLES / 'Reference - J Lindqvist.docx').read_bytes()), ('a.rtf', b'{\\rtf1\\ansi Pebble Lane Bakery}')):
            rec, _ = self.opened(name, data)
            self.assertIn('Pebble Lane Bakery', rec['text'])

    def test_office_kinds(self):
        for folder, label in (('word/document.xml', 'a Word document'), ('xl/workbook.xml', 'an Excel workbook'), ('ppt/presentation.xml', 'a PowerPoint deck'), ('Index/Document.iwa', 'a Pages, Numbers or Keynote file')):
            b = io.BytesIO()
            with zipfile.ZipFile(b, 'w') as z:
                z.writestr(folder, 'x')
            self.assertEqual(files.kind_of(b.getvalue())['label'], label)

    def test_made_pages_are_sound(self):
        for data in (files.text_pdf('Hello'), files.jpeg_pdf(saved(photo(), 'JPEG')), files.picture_pdf(saved(photo(), 'PNG'))):
            self.assertEqual(len(self.sound(data).pages), 1)


if __name__ == '__main__':
    unittest.main()
