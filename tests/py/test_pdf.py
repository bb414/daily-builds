"""Sealing and checking PDFs: the sealed copy opens, the details are gone,
pages without anything to take out are copied as they are, turned pages
line up, forms are written onto the page and locked files need their
password."""

import io
import unittest

import pypdfium2 as pdfium
from pypdf import PdfReader

from underneath import pdf as P
from underneath import rules as R
from underneath.page import prove_gone

from .helpers import make_pdf, read, sample, text_op


def seal(data, rules=None, password=None, name='test.pdf'):
    rules = rules or R.default_rules()
    doc = P.PdfDoc(name, data, password)
    try:
        finds, boxes = P.compute_finds(doc, rules)
        return P.seal_pdf(doc, rules, finds, boxes), finds, boxes
    finally:
        doc.close()


def all_text(data):
    reader = PdfReader(io.BytesIO(data))
    return '\n'.join(p.extract_text() for p in reader.pages), P.read_back(data)


class SealStatement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res, cls.finds, _ = seal(read(sample('statement-march.pdf')), name='statement-march.pdf')

    def test_opens_and_the_bank_details_are_gone(self):
        out = self.res['bytes']
        self.assertEqual(len(PdfReader(io.BytesIO(out)).pages), 2)
        self.assertEqual(len(pdfium.PdfDocument(out)), 2)
        for text in all_text(out):
            squashed = text.replace(' ', '').replace('-', '')
            self.assertNotIn('31926604', squashed)
            self.assertNotIn('524108', squashed)
            self.assertIn('Statement period', text, 'words still visible are written back, so the page can be searched')

    def test_every_page_had_something_to_take_out(self):
        self.assertEqual(self.res['rebuilt'], 2)
        self.assertEqual(self.res['pages'] - self.res['rebuilt'], 0)

    def test_nothing_hidden_is_carried_over(self):
        reader = PdfReader(io.BytesIO(self.res['bytes']))
        self.assertIsNone(reader.metadata)
        self.assertNotIn('/Info', reader.trailer)
        root = reader.trailer['/Root']
        for key in ('/Outlines', '/Names', '/Metadata', '/AcroForm', '/OpenAction'):
            self.assertNotIn(key, root)
        self.assertTrue(all('/Annots' not in p for p in reader.pages), 'the comment is gone')
        self.assertEqual(self.res['bytes'].count(b'%%EOF'), 1, 'a single revision')
        self.assertNotIn(b'Ask Dad', self.res['bytes'])

    def test_proof_finds_nothing(self):
        proof = prove_gone(self.res['removed'], P.read_back(self.res['bytes']))
        self.assertEqual(proof['left'], [])
        self.assertGreater(proof['checked'], 10)

    def test_the_same_input_gives_the_same_bytes(self):
        again, _, _ = seal(read(sample('statement-march.pdf')), name='statement-march.pdf')
        self.assertEqual(again['bytes'], self.res['bytes'])


class PagesKeptAsTheyAre(unittest.TestCase):
    def test_only_pages_with_something_to_take_out_are_rebuilt(self):
        content = text_op(40, 700, 'Nothing to see on this page')
        data = make_pdf([{'content': text_op(40, 700, 'Sort code: 52-41-08')}, {'content': content}],
                        info=b'<< /Author (Mira Okafor) /Producer (Printer) >>')
        res, _, _ = seal(data)
        self.assertEqual((res['rebuilt'], res['pages']), (1, 2))
        reader = PdfReader(io.BytesIO(res['bytes']))
        kept = reader.pages[1]
        self.assertEqual(kept.get_contents().get_data().strip(), content.strip(), 'copied exactly')
        self.assertEqual(sorted(k for k in kept.keys()), sorted(k for k in kept.keys() if k in P.KEEP_PAGE_KEYS))
        self.assertIsNone(reader.metadata)
        self.assertNotIn(b'Mira Okafor', res['bytes'])

    def test_links_stay_unless_they_hold_something_taken_out(self):
        link = b'<< /Type /Annot /Subtype /Link /Rect [40 690 200 712] /A << /S /URI /URI (https://example.org/help) >> >>'
        bad = b'<< /Type /Annot /Subtype /Link /Rect [40 650 200 672] /A << /S /URI /URI (https://example.org/?ref=Ada%20Okafor) >> >>'
        jump = b'<< /Type /Annot /Subtype /Link /Rect [40 600 200 622] /Dest [%PAGE% /Fit] /P %PAGE% >>'
        two = make_pdf([{'content': text_op(40, 700, 'Paid to Ada Okafor')}, {'content': text_op(40, 700, 'Help pages'), 'annots': [link, bad, jump]}])
        rules = R.default_rules()
        rules['words'] = ['Ada Okafor']
        res, _, _ = seal(two, rules)
        self.assertEqual(res['rebuilt'], 1, 'a rebuilt page has no links at all')
        annots = [a.get_object() for a in PdfReader(io.BytesIO(res['bytes'])).pages[1]['/Annots']]
        self.assertEqual([a['/A']['/URI'] for a in annots if '/A' in a], ['https://example.org/help'], 'the link holding a removed name went')
        self.assertTrue(all('/P' not in a and '/Dest' not in a for a in annots), 'kept links are cut loose from other pages')
        rules['extras']['links'] = True
        res, _, _ = seal(two, rules)
        self.assertNotIn('/Annots', PdfReader(io.BytesIO(res['bytes'])).pages[1], 'taking links out takes them all')

    def test_invisible_words_are_the_size_of_their_line(self):
        data = make_pdf([{'content': text_op(40, 700, 'Sort code 52-41-08 ') + b'BT /F1 7 Tf 200 700 Td (small print) Tj ET\n'}])
        res, _, _ = seal(data)
        page = P.page_text(pdfium.PdfDocument(res['bytes'])[0])
        k = page['text'].index('small')
        self.assertAlmostEqual(page['boxes'][k][3] - page['boxes'][k][1], 12 * 1.16, delta=0.01, msg='written at the size of the line it is on')

    def test_forms_are_written_onto_the_page(self):
        ap = (b'<< /Type /XObject /Subtype /Form /BBox [0 0 200 20] /Resources << /Font << /F1 3 0 R >> >> /Length 43 >>\n'
              b'stream\nBT /F1 12 Tf 2 5 Td (Okafor Lettings) Tj ET\nendstream')
        field = b'<< /Type /Annot /Subtype /Widget /FT /Tx /T (Landlord) /V (Okafor Lettings) /Rect [120 750 320 770] /P %PAGE% /AP << /N %OBJ0% >> >>'
        data = make_pdf([{'content': text_op(40, 760, 'Landlord:'), 'annots': [field]}], objects=[ap])
        doc = P.PdfDoc('form.pdf', data)
        self.assertEqual(doc.facts['forms'], [{'name': 'Landlord', 'value': 'Okafor Lettings'}])
        self.assertEqual(doc.pages[0]['groups'], [], 'the field is drawn when ink is checked')
        doc.close()
        res, _, _ = seal(data)
        self.assertEqual(res['rebuilt'], 0, 'nothing to take out, so the page is copied with the answer drawn on')
        reader = PdfReader(io.BytesIO(res['bytes']))
        self.assertNotIn('/AcroForm', reader.trailer['/Root'])
        self.assertNotIn('/Annots', reader.pages[0])
        self.assertIn('Okafor Lettings', P.read_back(res['bytes']))
        bare = field.replace(b' /AP << /N %OBJ0% >>', b'')
        res, _, _ = seal(make_pdf([{'content': text_op(40, 760, 'Landlord:'), 'annots': [bare]}]))
        self.assertEqual(res['rebuilt'], 1, 'a filled-in field with nothing to show is drawn by rebuilding its page')


class WhatPeopleTriedToHide(unittest.TestCase):
    def test_areas_marked_for_redaction_are_redacted_for_real(self):
        mark = b'<< /Type /Annot /Subtype /Redact /Rect [35 690 260 715] >>'
        data = make_pdf([{'content': text_op(40, 700, 'Secret plan for Tuesday') + text_op(40, 600, 'Visible line'), 'annots': [mark]}])
        doc = P.PdfDoc('marked.pdf', data)
        self.assertEqual(doc.inventory[0]['id'], 'redactmarks')
        doc.close()
        res, finds, boxes = seal(data)
        self.assertEqual([b['source'] for b in boxes], ['marked'])
        self.assertEqual(res['rebuilt'], 1)
        back = P.read_back(res['bytes'])
        self.assertNotIn('Secret', back)
        self.assertIn('Visible line', back)
        self.assertIn('Marked for redaction in another program', [x['why'] for x in res['log']])

    def test_white_text_is_not_written_back(self):
        data = make_pdf([{'content': text_op(40, 700, 'Dear landlord') + b'1 g\n' + text_op(40, 650, 'secret words here') + b'0 g\n'}])
        doc = P.PdfDoc('white.pdf', data)
        self.assertEqual([(g['cls'], g['text']) for g in doc.pages[0]['groups']], [('blank', 'secret words here')])
        doc.close()
        res, _, _ = seal(data)
        self.assertEqual(res['rebuilt'], 1, 'words nobody can see rebuild the page')
        back = P.read_back(res['bytes'])
        self.assertIn('Dear landlord', back)
        self.assertNotIn('secret', back)

    def test_hidden_layers_stay_hidden(self):
        layer = b'<< /Type /OCG /Name (Draft) >>'
        content = b'/OC /MC0 BDC 0 0 1 rg 100 100 80 80 re f EMC\n' + text_op(40, 700, 'Plain page')
        data = make_pdf([{'content': content, 'resources': b' /Properties << /MC0 4 0 R >>'}],
                        catalog_extra=b' /OCProperties << /OCGs [4 0 R] /D << /OFF [4 0 R] >> >>', objects=[layer])
        doc = P.PdfDoc('layers.pdf', data)
        self.assertEqual(doc.facts['hiddenLayers'], ['Draft'])
        doc.close()
        res, _, _ = seal(data)
        self.assertEqual(res['rebuilt'], 1, 'a copied page would show the hidden layer, so it is rebuilt')
        out = pdfium.PdfDocument(res['bytes'])
        img = P.render(out[0], 1)
        self.assertEqual(img.getpixel((140, 842 - 140)), (255, 255, 255))
        out.close()


class TurnedPages(unittest.TestCase):
    def test_boxes_and_words_line_up_on_turned_pages(self):
        for rot in (90, 180, 270):
            with self.subTest(rotate=rot):
                data = make_pdf([{'content': text_op(60, 650, 'Sort code: 52-41-08') + text_op(60, 620, 'Keep this line'), 'rotate': rot}])
                res, finds, _ = seal(data)
                out = pdfium.PdfDocument(res['bytes'])
                page = out[0]
                self.assertEqual(page.get_rotation(), rot)
                img = P.render(page, 2)
                view = P.page_view(page, img.width, img.height)
                box = finds[0]['rects'][0]
                self.assertEqual(img.getpixel(tuple(int(v) for v in view.to_px((box[0] + box[2]) / 2, (box[1] + box[3]) / 2))), (0, 0, 0))
                kx, ky = view.to_px(65, 624)
                self.assertNotEqual(img.getpixel((int(kx), int(ky))), (0, 0, 0), 'the line kept is not painted over')
                back = P.page_text(page)
                self.assertNotIn('52-41-08', back['text'])
                original = P.page_text(pdfium.PdfDocument(data)[0])
                k1, k2 = back['text'].index('Keep'), original['text'].index('Keep')
                for a, b in zip(back['boxes'][k1], original['boxes'][k2]):
                    self.assertAlmostEqual(a, b, delta=0.5)
                out.close()

    def test_view_mapping_matches_pdfium(self):
        for rot in (0, 90, 180, 270):
            data = make_pdf([{'content': b'', 'rotate': rot, 'size': (400, 600)}])
            doc = pdfium.PdfDocument(data)
            page = doc[0]
            bm = page.render(scale=1.5)
            conv = bm.get_posconv(page)
            view = P.page_view(page, bm.width, bm.height)
            for x, y in ((10, 20), (390, 580), (200, 300)):
                px, py = view.to_px(x, y)
                bx, by = conv.to_bitmap(x, y)
                self.assertAlmostEqual(px, bx, delta=1.01)
                self.assertAlmostEqual(py, by, delta=1.01)
                back = view.to_pdf(px, py)
                self.assertAlmostEqual(back[0], x)
                self.assertAlmostEqual(back[1], y)
            doc.close()


class Locked(unittest.TestCase):
    def test_locked_payslip(self):
        data = read(sample('awkward', 'payslip-february-locked.pdf'))
        with self.assertRaises(P.PdfProblem) as e:
            P.PdfDoc('payslip.pdf', data)
        self.assertTrue(e.exception.locked)
        self.assertIn('locked with a password', str(e.exception))
        with self.assertRaisesRegex(P.PdfProblem, 'did not open it'):
            P.PdfDoc('payslip.pdf', data, 'wrong')
        res, finds, _ = seal(data, password='sample')
        self.assertEqual(res['rebuilt'], 1, 'every page of a locked file is rebuilt')
        reader = PdfReader(io.BytesIO(res['bytes']))
        self.assertFalse(reader.is_encrypted, 'the sealed copy is not locked')
        text = P.read_back(res['bytes'])
        self.assertIn('Payslip', text)
        self.assertNotIn('52-41-08', text)
        self.assertIn('ni', [f['kind'] for f in finds])

    def test_damaged_files(self):
        with self.assertRaisesRegex(P.PdfProblem, 'damaged or it is cut short. Nothing in it could be rescued.'):
            P.PdfDoc('not-really-a.pdf', read(sample('awkward', 'not-really-a.pdf')))
        doc = P.PdfDoc('cut.pdf', read(sample('awkward', 'statement-cut-short.pdf')))
        self.assertEqual((len(doc.pages), doc.rescued['pages'], doc.rescued['rebuiltTree']), (1, 1, True))
        self.assertIn('Sort code: 52-41-08', doc.pages[0]['text']['text'])
        doc.close()


class CheckSomeoneElses(unittest.TestCase):
    def test_words_under_the_four_boxes_and_the_earlier_version(self):
        doc = P.PdfDoc('feb.pdf', read(sample('statement-february-blacked-out.pdf')))
        groups = P.check_groups(doc)
        self.assertEqual([g['text'] for g in groups], ['Ms Mira Okafor\nFlat 3\n27 Larch Row\nHove\nBN3 9ZX', '52-41-08', '31926604', 'GB11 FENM 5241 0831 9266 04'])
        self.assertTrue(all(g['cls'] == 'covered' for g in groups))
        self.assertEqual(doc.facts['versions'], 2)
        self.assertEqual(doc.facts['droppedWords'], ['Payday', 'advance', 'Swiftcash'])
        earlier = next(i for i in doc.inventory if i['id'] == 'earlier')
        self.assertEqual(earlier['risk'], 'high')
        doc.close()


if __name__ == '__main__':
    unittest.main()
