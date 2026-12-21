"""The PDF reader: the lexer and parser, filters, inflate that keeps what it can,
zips, and every sample, each of which is awkward in its own way (see
tools/make_samples.py)."""

import os
import struct
import unittest
import zlib

from carried_forward.bytesutil import inflate, unzip, utf8_decode, zip_files
from carried_forward.fonts import glyph_to_unicode, parse_cmap, true_type_maps
from carried_forward.pdf import Lexer, Parser, PdfDoc, PdfError, PRef, PStr, decode_filters
from carried_forward.text import read_pdf

from .helpers import read, sample


def tokens(src):
    lx = Lexer(src)
    out = []
    while True:
        t = lx.next()
        if t is None:
            return out
        out.append(t)


class LexerTest(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(tokens(b'1 -2 +3 .5 -.25 4. 1.2.3 - .'), [1, -2, 3, 0.5, -0.25, 4, 1.2, 0, 0])

    def test_names_strings_and_operators(self):
        t = tokens(b'/Type /A#42C (a\\(b\\)c\\101) <48 49 5> [ ] << >> BT % comment\nET')
        self.assertEqual(t[0].name, 'Type')
        self.assertEqual(t[1].name, 'ABC')
        self.assertEqual(t[2].bytes, b'a(b)cA')
        self.assertEqual(t[3].bytes, b'HIP')
        self.assertEqual(t[4:8], ['[', ']', '<<', '>>'])
        self.assertEqual([x.op for x in t[8:]], ['BT', 'ET'])

    def test_parser_objects(self):
        p = Parser(Lexer(b'<< /Kids [1 0 R 2 0 R] /Count 2 /Flag true /None null /Sub << /A (x) >> >>'))
        d = p.obj()
        self.assertIsInstance(d['Kids'][0], PRef)
        self.assertEqual((d['Kids'][1].num, d['Kids'][1].gen), (2, 0))
        self.assertEqual(d['Count'], 2)
        self.assertIs(d['Flag'], True)
        self.assertIsNone(d['None'])
        self.assertIsInstance(d['Sub']['A'], PStr)


class FilterTest(unittest.TestCase):
    def test_flate_with_png_predictor(self):
        rows = [bytes([1, 2, 3]), bytes([4, 6, 8])]
        raw = b'\x02' + rows[0] + b'\x02' + bytes(b - a for a, b in zip(rows[0], rows[1]))
        res = decode_filters(zlib.compress(raw), ['FlateDecode'], [{'Predictor': 12, 'Columns': 3}])
        self.assertTrue(res.complete)
        self.assertEqual(res.data, rows[0] + rows[1])

    def test_ascii_filters_and_run_length(self):
        self.assertEqual(decode_filters(b'87cURD]i,"Ebo80~>', ['ASCII85Decode'], []).data, b'Hello World!')
        self.assertEqual(decode_filters(b'87cURD]i,"Ebo8~>', ['A85'], []).data, b'Hello World')
        self.assertEqual(decode_filters(b'48656c6c6f>', ['AHx'], []).data, b'Hello')
        self.assertEqual(decode_filters(bytes([2]) + b'abc' + bytes([254]) + b'z' + bytes([128]), ['RL'], []).data,
                         b'abczzz')

    def test_lzw(self):
        # the example from the PDF reference: 45 45 45 45 45 65 45 45 45 66
        data = bytes.fromhex('800B6050220C0C8501')
        self.assertEqual(decode_filters(data, ['LZWDecode'], []).data, bytes.fromhex('2D2D2D2D2D412D2D2D42'))

    def test_image_and_unknown_filters(self):
        self.assertEqual(decode_filters(b'xx', ['DCTDecode'], []).image, 'DCTDecode')
        res = decode_filters(b'xx', ['Mystery'], [])
        self.assertEqual((res.data, res.complete, res.unknown), (b'', False, 'Mystery'))


class InflateTest(unittest.TestCase):
    TEXT = b''.join(b'line %d of a statement\n' % i for i in range(2000))

    def test_whole_stream(self):
        data, complete = inflate(zlib.compress(self.TEXT))
        self.assertTrue(complete)
        self.assertEqual(data, self.TEXT)

    def test_raw_deflate_without_header(self):
        c = zlib.compressobj(9, zlib.DEFLATED, -15)
        raw = c.compress(self.TEXT) + c.flush()
        self.assertEqual(inflate(raw), (self.TEXT, True))

    def test_cut_short_keeps_what_came_out(self):
        packed = zlib.compress(self.TEXT)
        data, complete = inflate(packed[:len(packed) // 2])
        self.assertFalse(complete)
        self.assertTrue(len(data) > 1000)
        self.assertTrue(self.TEXT.startswith(data))

    def test_damaged_stream_keeps_the_start(self):
        packed = bytearray(zlib.compress(self.TEXT, 0))
        packed[2] = 0x07  # an impossible block type after the zlib header
        data, complete = inflate(bytes(packed))
        self.assertFalse(complete)
        self.assertEqual(data, b'')
        self.assertEqual(inflate(b''), (b'', False))


class ZipTest(unittest.TestCase):
    def test_round_trip_and_cut_short(self):
        made = zip_files([{'name': 'a.txt', 'data': 'h\u00e9llo'}, {'name': 'dir/b.bin', 'data': b'\x00\x01'}])
        entries = unzip(made)
        self.assertEqual([(e['name'], e['data'], e['problem']) for e in entries],
                         [('a.txt', 'h\u00e9llo'.encode('utf-8'), None), ('dir/b.bin', b'\x00\x01', None)])
        cut = unzip(made[:40])
        self.assertEqual(cut[0]['name'], 'a.txt')
        self.assertEqual(cut[0]['problem'], 'cut short')

    def test_utf8_decoding_like_the_app(self):
        self.assertEqual(utf8_decode('\u00a3 \U0001f600'.encode('utf-8')), '\u00a3 \ud83d\ude00')
        self.assertEqual(utf8_decode(b'a\xffbcd'), 'a\ufffdbcd')
        # as in the browser app, a bad lead byte near the end stops the name there
        self.assertEqual(utf8_decode(b'a\xffb'), 'a\ufffd')
        # four bytes that would make a code point beyond Unicode
        self.assertEqual(utf8_decode(b'\xf7\xbf\xbf\xbfx'), '\ufffd\ufffd\ufffd\ufffdx')


class FontTest(unittest.TestCase):
    def test_glyph_names(self):
        self.assertEqual(glyph_to_unicode('sterling'), '\u00a3')
        self.assertEqual(glyph_to_unicode('uni00410042'), 'AB')
        self.assertEqual(glyph_to_unicode('u1F600'), '\ud83d\ude00')
        self.assertEqual(glyph_to_unicode('f_i'), 'fi')
        self.assertEqual(glyph_to_unicode('eacute'), '\u00e9')
        self.assertEqual(glyph_to_unicode('A.sc'), 'A')
        self.assertIsNone(glyph_to_unicode('g123'))
        self.assertIsNone(glyph_to_unicode('uFFFFFF'))
        self.assertIsNone(glyph_to_unicode('constructor'))

    def test_cmap(self):
        cm = parse_cmap(b'1 begincodespacerange <0000> <FFFF> endcodespacerange 2 beginbfchar <0003> <0020> '
                        b'<0024> /sterling endbfchar 1 beginbfrange <0010> <0012> <0041> endbfrange')
        key = 2 * 4294967296
        self.assertEqual(cm.ranges, [(2, 0, 0xffff)])
        self.assertEqual(cm.uni[key + 3], ' ')
        self.assertEqual(cm.uni[key + 0x24], '\u00a3')
        self.assertEqual([cm.uni[key + c] for c in (0x10, 0x11, 0x12)], ['A', 'B', 'C'])
        long_codes = parse_cmap(b'1 beginbfrange <00000000000000> <000000000000FF> <0041> endbfrange')
        self.assertEqual(long_codes.uni, {})

    def test_letters_from_the_font_file(self):
        # a minimal font: one cmap table holding a Windows Unicode map (format
        # 12: A to C are glyphs 5 to 7) and a Macintosh code map (format 0)
        uni = struct.pack('>HHIII', 12, 0, 28, 0, 1) + struct.pack('>III', 0x41, 0x43, 5)
        mac = struct.pack('>HHH', 0, 262, 0) + bytes([0] * 0x41 + [5, 6, 7] + [0] * (256 - 0x44))
        head = struct.pack('>HH', 0, 2) + struct.pack('>HHI', 3, 10, 20) + struct.pack('>HHI', 1, 0, 20 + len(uni))
        cmap = head + uni + mac
        font = struct.pack('>IHHHH', 0x00010000, 1, 16, 0, 0) + b'cmap' + struct.pack('>III', 0, 28, len(cmap)) + cmap
        maps = true_type_maps(font)
        self.assertEqual(maps['uni'], {5: 'A', 6: 'B', 7: 'C'})
        self.assertEqual(maps['code'], {0x41: 5, 0x42: 6, 0x43: 7})
        self.assertIsNone(true_type_maps(b'not a font at all'))


class SampleTest(unittest.TestCase):
    def test_main_samples_agree(self):
        for name in ('kestrel-vale-2026-09', 'kestrel-vale-2026-10', 'kestrel-vale-2026-11', 'larkspur-card'):
            with self.subTest(name=name):
                st = read(sample(name))
                self.assertEqual(st['verdict'], 'agrees')
                self.assertTrue(all(r['check']['status'] == 'ok' for r in st['rows']))

    def test_current_account_rows(self):
        st = read(sample('kestrel-vale-2026-09'))
        self.assertEqual(st['account']['key'], '09-01-26 31415926')
        self.assertEqual(st['period'], {'start': '2026-09-01', 'end': '2026-09-30', 'how': 'range', 'span': 29})
        first = st['rows'][0]
        self.assertEqual((first['date'], first['type'], first['desc'], first['value']),
                         ('2026-09-01', 'FPI', 'TILLPOINT PAYOUT BATCH 10693', 56606))
        self.assertEqual(st['checks']['opening'], 261473)
        self.assertEqual(st['checks']['closing'], 352064)
        self.assertEqual([p['how'] for p in st['layout']], ['headings', 'headings'])

    def test_card_locked_against_changes_only(self):
        st = read(sample('larkspur-card'))
        self.assertEqual(st['locked'], {'R': 3, 'method': 'rc4', 'needed': False})
        self.assertEqual(st['account']['kind'], 'card')
        self.assertIn('opens without a password', ' '.join(st['notes']))
        refund = [r for r in st['rows'] if 'REFUND' in r['desc']]
        self.assertEqual(refund[0]['value'], 2499)

    def test_locked_without_and_with_password(self):
        path = sample('northgate-saver-2026')
        st = read(path, password='')
        self.assertEqual((st['problem'], st['message']), ('password', 'This statement is locked with a password.'))
        st = read(path, password='wrong')
        self.assertEqual((st['problem'], st['message']),
                         ('wrong-password', 'That password does not open this file.'))
        st = read(path, password='fudge')
        self.assertEqual(st['verdict'], 'agrees')
        self.assertIn('Opened with the password you gave.', st['notes'])

    def test_landscape_page_turned_90(self):
        st = read(sample('northgate-saver-2026'))
        page = st['pages'][0]
        self.assertEqual(page['rotate'], 90)
        self.assertGreater(page['width'], page['height'])
        self.assertEqual(st['account']['kind'], 'savings')
        self.assertEqual(len(st['rows']), 16)

    def test_cut_short_download(self):
        st = read(sample('kestrel-vale-2026-08'))
        self.assertEqual(st['verdict'], 'incomplete')
        self.assertTrue(st['cutShort'])
        self.assertEqual(st['missingPages'], 1)
        self.assertEqual(st['checks']['missing'], {'in': 51572, 'out': 27660})
        self.assertIn('The statement says it has 2 pages but only 1 is in the file.', st['notes'])

    def test_scan_with_no_words(self):
        st = read(sample('kestrel-vale-2026-06'))
        self.assertEqual(st['problem'], 'picture')
        self.assertEqual(st['message'], 'Every page is a picture of a statement with no words in it, so there is '
                                        'nothing to read.')

    def test_scan_with_text_layer(self):
        st = read(sample('kestrel-vale-2026-07'))
        self.assertEqual(st['verdict'], 'agrees')
        self.assertTrue(any(n.startswith('This is a scan with a text layer') for n in st['notes']))
        self.assertTrue(all(p['kind'] == 'scan-text' for p in st['pages']))

    def test_identity_h_font_in_object_streams(self):
        path = sample('pennyroyal')
        with open(path, 'rb') as fh:
            doc = read_pdf(fh.read())
        text = '\n'.join(l.text for p in doc['pages'] for l in p['lines'])
        self.assertIn('Pennyroyal Credit Union', text)
        self.assertIn('SALARY WEXCOMBE LEISURE', text)
        st = read(path)
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual(st['checks']['closing'], -14166)

    def test_font_without_a_letter_map(self):
        st = read(sample('pennyroyal-2026-02'))
        self.assertEqual(st['verdict'], 'agrees')
        self.assertIn('The file does not say which letter each shape in its font is (copying text out of it gives '
                      'nonsense), so the letters were read from the font itself.', st['notes'])
        first = st['rows'][0]
        self.assertEqual((first['date'], first['desc'], first['value'], first['balance']),
                         ('2026-02-01', 'SALARY WEXCOMBE LEISURE', 42000, 27834))
        # it carries on from the December to January statement
        self.assertEqual(st['checks']['opening'], read(sample('pennyroyal-2025-12'))['checks']['closing'])
        self.assertTrue(all('\ufffd' not in r['desc'] for r in st['rows']))

    def test_czech_statement(self):
        st = read(sample('banka-lipova'))
        self.assertEqual((st['currency'], st['account']['currency'], st['style']), ('CZK', 'CZK', 'eu'))
        self.assertEqual(st['verdict'], 'agrees')
        self.assertEqual(st['account']['other'], '2400417730/7999')
        mzda = [r for r in st['rows'] if r['desc'].startswith('Mzda')]
        self.assertEqual((mzda[0]['date'], mzda[0]['value']), ('2026-09-05', 2850000))
        self.assertEqual((st['checks']['opening'], st['checks']['closing']), (1843050, 2577597))
        self.assertEqual([t['key'] for t in st['checks']['totals']], ['in', 'out', 'closing'])

    def test_amounts_on_the_last_line_and_cr_dr_balances(self):
        st = read(sample('thistle-mutual'))
        self.assertEqual(st['verdict'], 'agrees')
        tax = [r for r in st['rows'] if 'COUNCIL TAX' in r['desc']][0]
        self.assertEqual((tax['date'], tax['desc'], tax['value']),
                         ('2026-10-24', 'DIRECT DEBIT WEXCOMBE COUNCIL TAX REF 88412207', -38200))
        self.assertEqual(tax['descLines'], ['DIRECT DEBIT', 'WEXCOMBE COUNCIL TAX', 'REF 88412207'])
        self.assertEqual(tax['balance'], -36539)
        self.assertEqual(st['checks']['opening'], 21544)
        self.assertEqual(st['checks']['closing'], -40399)
        self.assertTrue(all(r['check']['status'] == 'ok' for r in st['rows']))

    def test_not_a_statement(self):
        st = read(sample('council-letter'))
        self.assertEqual(st['problem'], 'no-table')
        self.assertTrue(st['message'].startswith('No table of payments was found'))

    def test_errors(self):
        with self.assertRaises(PdfError) as e:
            PdfDoc(b'hello')
        self.assertEqual(e.exception.code, 'not-pdf')
        with self.assertRaises(PdfError) as e:
            PdfDoc(b'%PDF-1.7\n' + os.urandom(200).replace(b'obj', b'xxx'))
        self.assertEqual(e.exception.code, 'damaged')


if __name__ == '__main__':
    unittest.main()
