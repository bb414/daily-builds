"""The page model: text with character boxes, covering, ink, earlier
versions, proof and what a PDF carries (as tests/js/model.test.js expects),
and the page text read from a real PDF with pdfium."""

import unittest

from underneath import finders as F
from underneath import page as G
from underneath import pdf as P

from .helpers import make_pdf, read, sample, text_op


def item(s, x, y, size=10, width=None):
    return {'str': s, 'transform': [size, 0, 0, size, x, y], 'width': width if width is not None else len(s) * size * 0.5,
            'height': size, 'fontName': 'f1', 'hasEOL': False}


class PageText(unittest.TestCase):
    def test_lines_spaces_and_boxes(self):
        page = G.build_page_text([item('World', 100, 700), item('Hello', 40, 700), item('Below', 40, 680)])
        self.assertEqual(page['text'], 'Hello   World\nBelow')
        self.assertEqual(len(page['boxes']), len(page['text']))
        self.assertIsNone(page['boxes'][5], 'added spaces have no box')
        b = G.boxes_for_range(page, 0, 5, 0)
        self.assertEqual(len(b), 1)
        self.assertAlmostEqual(b[0][0], 40)
        self.assertAlmostEqual(b[0][2], 65, delta=0.5)
        self.assertEqual(len(G.boxes_for_range(page, 0, len(page['text']), 0)), 2, 'one box per line')

    def test_rotated_and_monospaced_text(self):
        rot = {'str': 'UP', 'transform': [0, 10, -10, 0, 50, 50], 'width': 12, 'height': 10, 'fontName': 'f', 'hasEOL': False}
        page = G.build_page_text([item('Flat', 40, 700), rot])
        bx = page['boxes'][page['text'].index('U')]
        self.assertGreater(bx[2] - bx[0], bx[3] - bx[1], 'a letter on its side is wider than tall')
        emoji = G.build_page_text([item('a\U0001F600b', 0, 0)], units=True)
        self.assertEqual((len(emoji['text']), len(emoji['boxes'])), (4, 4), 'counted in UTF-16 units, as in the app')
        self.assertEqual(len(G.build_page_text([item('a\U0001F600b', 0, 0)])['boxes']), 3)
        mono = G.build_page_text([{'str': 'iiWW', 'transform': [10, 0, 0, 10, 0, 0], 'width': 24, 'height': 10, 'fontName': 'm'}], {'monoFonts': {'m': True}})
        self.assertAlmostEqual(mono['boxes'][0][2] - mono['boxes'][0][0], mono['boxes'][3][2] - mono['boxes'][3][0])

    def test_address_on_a_laid_out_page(self):
        items = [item('Ms Mira Okafor', 40, 760), item('Statement period', 340, 760), item('Flat 3', 40, 746), item('1 March 2026 to 31 March 2026', 340, 748),
                 item('27 Larch Row', 40, 733), item('Sort code: 52-41-08', 340, 728), item('Hove', 40, 720), item('Account number: 31926604', 340, 715),
                 item('BN3 9ZX', 40, 707)]
        page = G.build_page_text(items)
        got = [f['text'] for f in F.find_all(page['text'], {'kinds': {'address': True}, 'page': page})]
        self.assertEqual(got, ['Flat 3', '27 Larch Row', 'Hove', 'BN3 9ZX'])

    def test_statement_columns_from_the_headings(self):
        items = [item('Date', 40, 640), item('Description', 100, 640), item('Paid out', 350, 640, 10, 40), item('Paid in', 435, 640, 10, 35),
                 item('Balance', 520, 640, 10, 35), item('01 Mar', 40, 620), item('Rent', 100, 620), item('895.00', 360, 620, 10, 30),
                 item('525.36', 525, 620, 10, 30), item('15 Mar', 40, 605), item('Refund', 100, 605), item('46.20', 445, 605, 10, 25), item('571.56', 525, 605, 10, 30)]
        page = G.build_page_text(items)
        cf = G.column_finder(page)
        self.assertEqual(len(cf.columns), 3)
        rows = F.find_statement_rows(page['text'], cf)['rows']
        self.assertEqual([r['direction'] for r in rows], ['out', 'in'])
        self.assertEqual([r['balance'] for r in rows], [525.36, 571.56])

    def test_covered_characters_and_the_words_written_back(self):
        page = G.build_page_text([item('Account 31926604 ok', 40, 700, 10, 95)])
        s = page['text'].index('3')
        covered = G.chars_covered(page, G.boxes_for_range(page, s, s + 8))
        self.assertEqual(sum(1 for i, c in enumerate(covered) if c and page['text'][i] != ' '), 8)
        self.assertEqual([(r['text'], r['size']) for r in G.kept_runs(page, covered)], [('Account', 10), ('ok', 10)])
        ink = [False] * 7 + [True] * 40
        self.assertEqual([r['text'] for r in G.kept_runs(page, covered, ink)], ['ok'], 'words nobody could see are not written back')

    def test_words_written_back_one_at_a_time(self):
        # Two columns on the same lines: every word is its own run with its
        # own box, so invisible text cannot drift across the gap.
        page = G.build_page_text([item('Name: Jo Bloggs', 40, 700, 10, 75), item('Branch: High Street', 330, 700, 10, 95),
                                  item('Small print', 40, 680, 8, 44)])
        runs = G.kept_runs(page, [False] * len(page['text']))
        self.assertEqual([r['text'] for r in runs], ['Name:', 'Jo', 'Bloggs', 'Branch:', 'High', 'Street', 'Small', 'print'])
        self.assertEqual([r['size'] for r in runs], [10] * 6 + [8] * 2, 'each word carries the size of its line')
        branch = runs[3]['box']
        self.assertAlmostEqual(branch[0], 330)
        self.assertLess(branch[2], 370)
        # Letters further apart than 0.3 of their height are separate words
        # even with no space between them in the text.
        gap = G.build_page_text([{'str': 'ab', 'transform': [10, 0, 0, 10, 0, 0], 'width': 10, 'height': 10, 'fontName': 'f',
                                  'chars': [('a', [0, -2.4, 5, 9.2]), ('b', [9, -2.4, 14, 9.2])]}])
        self.assertEqual([r['text'] for r in G.kept_runs(gap, [False, False])], ['a', 'b'])

    def test_touching_items_get_a_space_when_a_new_word_starts(self):
        page = G.build_page_text([item('Our member', 40, 700, 10, 50), item('Tomasz', 89, 700, 10, 30)])
        self.assertEqual(page['text'], 'Our member Tomasz')
        page = G.build_page_text([item('total:', 40, 700, 10, 30), item('(12', 70, 700, 10, 15)])
        self.assertEqual(page['text'], 'total: (12')
        page = G.build_page_text([item('Mem', 40, 700, 10, 15), item('bership', 55, 700, 10, 35)])
        self.assertEqual(page['text'], 'Membership', 'a word split in two pieces stays whole')
        page = G.build_page_text([item('far', 40, 700, 10, 15), item('Over', 48, 700, 10, 20)])
        self.assertEqual(page['text'], 'farOver', 'too much overlap is not a word boundary')

    def test_page_lists_and_templates(self):
        self.assertEqual(G.parse_page_list('all', 3), [1, 2, 3])
        self.assertEqual(G.parse_page_list('odd', 5), [1, 3, 5])
        self.assertEqual(G.parse_page_list('2-end', 4), [2, 3, 4])
        self.assertEqual(G.parse_page_list('1, 3-4, 9', 5), [1, 3, 4])
        r = G.template_rect(G.rect_to_template([100, 700, 200, 742], 595, 842), 595, 842)
        for a, b in zip(r, [100, 700, 200, 742]):
            self.assertAlmostEqual(a, b)


class Ink(unittest.TestCase):
    def test_covered_blank_and_visible(self):
        self.assertEqual(G.classify_ink(G.ink_stats([0.02] * 50)), 'covered')
        self.assertEqual(G.classify_ink(G.ink_stats([0.5] * 50)), 'covered', 'a grey box hides too')
        self.assertEqual(G.classify_ink(G.ink_stats([1] * 50)), 'blank')
        self.assertEqual(G.classify_ink(G.ink_stats([0.1 if i % 4 == 0 else 1 for i in range(50)])), 'visible')
        self.assertEqual(G.classify_ink(G.ink_stats([])), 'unknown')

    def test_findings_group_covered_words_and_flag_words_off_the_page(self):
        page = G.build_page_text([item('Sort code 52-41-08', 340, 728), item('Ghost', 700, 728)])
        words = G.page_words(page)
        classes = ['covered' if w['text'] == '52-41-08' else 'visible' for w in words]
        g = G.ink_findings(page, words, classes, [0, 0, 595, 842])
        self.assertEqual([x['cls'] + ':' + x['text'] for x in g], ['covered:52-41-08', 'offpage:Ghost'])
        chars = G.page_chars(page)
        five = page['text'].index('5')
        cc = ['covered' if five <= c['start'] < five + 8 else 'visible' for c in chars]
        self.assertEqual(G.word_classes(page, chars, cc), ['visible', 'visible', 'covered', 'visible'])

    def test_samples_come_from_the_inner_part_of_a_box(self):
        width, height = 20, 10
        rgb = bytearray([255] * width * height * 3)
        for y in range(3, 7):
            for x in range(5, 15):
                rgb[(y * width + x) * 3:(y * width + x) * 3 + 3] = b'\0\0\0'
        lums = G.sample_lums(bytes(rgb), width, height, [4, 2, 16, 8])
        self.assertEqual(G.classify_ink(G.ink_stats(lums)), 'covered')
        self.assertEqual(G.sample_lums(bytes(rgb), width, height, [4, 4, 4, 5]), [], 'a box too thin to sample')


class VersionsAndProof(unittest.TestCase):
    def test_earlier_versions(self):
        self.assertEqual(G.pdf_version_ends(b'%PDF-1.4\n1 0 obj\n%%EOF\n')['versions'], 1)
        self.assertEqual(G.pdf_version_ends(b'%PDF-1.4\nx\n%%EOF\nupdate\n%%EOF\n')['versions'], 2)
        self.assertEqual(G.pdf_version_ends(b'%PDF-1.4\n1 0 obj <</Linearized 1>>\n%%EOF\nrest\n%%EOF\n')['versions'], 1)
        self.assertEqual(G.pdf_version_ends(read(sample('statement-february-blacked-out.pdf')))['versions'], 2)
        self.assertEqual(G.words_dropped('Payday advance Swiftcash Loans 250.00', 'Transfer in 250.00 Student Loans'), ['Payday', 'advance', 'Swiftcash'])
        self.assertEqual(G.words_dropped('Balance 1,233.20', 'Balance 1,233.20'), [])

    def test_rescuing_a_pdf_cut_short(self):
        r = G.rescue_pdf(read(sample('awkward', 'statement-cut-short.pdf')))
        self.assertEqual((r['pages'], r['rebuiltTree']), (1, True), 'the page tree pointed at a page that was lost')
        self.assertRegex(r['bytes'][-300:].decode('latin-1'), r'trailer\n<< /Size \d+ /Root \d+ 0 R >>\nstartxref\n\d+\n%%EOF')
        self.assertIsNone(G.rescue_pdf(b'not a pdf'))
        self.assertIsNone(G.rescue_pdf(b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj'), 'no pages, nothing to rescue')
        whole = G.rescue_pdf(make_pdf([{'content': text_op(40, 700, 'Fine')}]))
        self.assertFalse(whole['rebuiltTree'], 'a sound page tree is kept')
        self.assertEqual(G.rescue_pdf(make_pdf([{'content': b''}]).replace(b'/Kids [5 0 R]', b'/Kids []'))['pages'], 1,
                         'an empty page list is read as nothing missing')

    def test_earlier_versions_are_counted_in_words(self):
        once = G.pdf_inventory_items({'versions': 2})[0]['detail']
        self.assertTrue(once.startswith('This file was edited and saved once on top of itself, and the earlier version is still inside it.'))
        thrice = G.pdf_inventory_items({'versions': 4})[0]['detail']
        self.assertIn('saved 3 times on top of itself, and the earlier versions are still inside it.', thrice)

    def test_proof(self):
        removed = [{'text': '52-41-08', 'kind': 'sortcode'}, {'text': 'Mira Okafor', 'kind': 'word'}, {'text': '31926604', 'kind': 'account'}]
        self.assertEqual(G.prove_gone(removed, 'Sort code: \u2588\u2588 Account')['left'], [])
        self.assertEqual([x['text'] for x in G.prove_gone(removed, 'sort code 524108')['left']], ['52-41-08'])
        self.assertEqual([x['text'] for x in G.prove_gone(removed, 'MIRA  OKAFOR')['left']], ['Mira Okafor'])
        self.assertEqual([x['text'] for x in G.prove_gone(removed, '3192 6604')['left']], ['31926604'])
        self.assertEqual(G.prove_gone(removed, 'balances 12.50 300.00 41.20')['left'], [])
        ending = [{'text': '7899', 'kind': 'cardend'}]
        self.assertEqual(G.prove_gone(ending, '43.37 899.72')['left'], [], 'not found inside two neighbouring amounts')
        self.assertEqual(len(G.prove_gone(ending, 'card ending 7899.')['left']), 1)
        self.assertEqual(G.number_candidates('a 3192 6604, b'), {'3192', '6604', '31926604'})

    def test_inventory(self):
        items = G.pdf_inventory_items({
            'annots': [{'page': 1, 'subtype': 'Redact'}, {'page': 1, 'subtype': 'Text', 'contents': 'note to self', 'author': 'Mira'},
                       {'page': 2, 'subtype': 'Link', 'url': 'https://example.org'}],
            'hiddenText': [{'page': 1, 'text': '31926604', 'cls': 'covered'}, {'page': 1, 'text': 'white words', 'cls': 'blank'}],
            'forms': [{'name': 'Name', 'value': 'Mira'}], 'attachments': ['spending.csv'], 'outline': ['Statement'], 'info': {'Author': 'Mira Okafor'},
            'xmp': True, 'js': 1, 'hiddenLayers': ['Draft'], 'versions': 2, 'droppedWords': ['Payday'], 'encrypted': True})
        self.assertEqual([i['id'] for i in items], ['redactmarks', 'undercover', 'invisible', 'earlier', 'comments', 'forms', 'attachments', 'metadata',
                                                    'bookmarks', 'scripts', 'layers', 'links', 'locked'])
        self.assertEqual(next(i for i in items if i['id'] == 'earlier')['risk'], 'high')
        self.assertEqual(G.pdf_inventory_items({}), [])


class PdfiumText(unittest.TestCase):
    def test_pdfium_characters_become_lines_with_boxes(self):
        data = make_pdf([{'content': text_op(40, 700, 'Hello') + text_op(90, 700, 'World') + text_op(300, 700, 'Far') + text_op(40, 680, 'Below')}])
        doc = P.open_pdf(data)
        page = P.page_text(doc[0])
        self.assertEqual(page['text'], 'Hello World   Far\nBelow')
        self.assertEqual([L['y'] for L in page['lines']], [700, 680])
        h = page['boxes'][0]
        self.assertAlmostEqual(h[0], 40)
        self.assertAlmostEqual(h[1], 700 - 12 * 0.24)
        self.assertAlmostEqual(h[3], 700 + 12 * 0.92)
        self.assertEqual(sum(1 for b in page['boxes'] if b is None), 1 + 3 + 1, 'inserted spaces and the line end have no box')
        doc.close()

    def test_sample_statement_reads_like_the_app(self):
        doc = P.PdfDoc('statement-march.pdf', read(sample('statement-march.pdf')))
        first = doc.pages[0]['text']['text'].split('\n')
        self.assertEqual(first[0], 'Fenmoor Building Society   Current account statement')
        self.assertIn('Sort code: 52-41-08', first)
        self.assertEqual(doc.pages[0]['groups'], [], 'every word on the page can be seen')
        doc.close()


if __name__ == '__main__':
    unittest.main()
