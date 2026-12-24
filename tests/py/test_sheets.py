"""pencilled.sheets: CSV, Excel, OpenDocument, web pages and pasted text."""

import unittest

from pencilled import core, sheets, zipfiles
from tests.py.support import sample_bytes


class CSVTest(unittest.TestCase):
    def test_quotes_and_line_ends(self):
        self.assertEqual(sheets.split_csv('a,"b,c",d\r\n"say ""hi""",\n', ','), [['a', 'b,c', 'd'], ['say "hi"', '']])
        self.assertEqual(sheets.split_csv('x,  "q"', ','), [['x', 'q']])
        self.assertEqual(sheets.split_csv('', ','), [])

    def test_delimiter_sniffing(self):
        self.assertEqual(sheets.sniff_delimiter('a;b;c\n1;2;3\n'), ';')
        self.assertEqual(sheets.sniff_delimiter('a\tb\tc\n1\t2\t3\n'), '\t')
        self.assertEqual(sheets.sniff_delimiter('just words'), ',')

    def test_parse_csv_table_reads_the_term_card(self):
        t = sheets.parse_csv_table(core.decode_text(sample_bytes('consulting-society-term-card.csv'))['text'])
        self.assertEqual(t['delimiter'], ',')
        self.assertEqual(t['rows'][0][0], {'text': 'Date', 'kind': 'text'})
        self.assertEqual(t['rows'][1][5]['text'], 'The Old Boat House, Marine Parade')


class SpreadsheetTest(unittest.TestCase):
    def test_xlsx_dates_times_and_merges(self):
        sheets_ = sheets.read_xlsx(zipfiles.read_zip(sample_bytes('rota-w-c-4-jan-2027.xlsx')))
        self.assertEqual(len(sheets_), 1)
        rows = sheets_[0]['rows']
        kinds = {c['kind'] for r in rows for c in r}
        self.assertIn('date', kinds)
        dates = [c for r in rows for c in r if c['kind'] == 'date']
        self.assertEqual(core.iso_date(dates[0]['day']), '2027-01-04')

    def test_ods_reads_repeats_and_spans(self):
        t = sheets.read_ods(zipfiles.read_zip(sample_bytes('awkward/timetable-grid.ods')))[0]
        self.assertTrue(any(c.get('span') for r in t['rows'] for c in r))
        self.assertTrue(any(c.get('merged') for r in t['rows'] for c in r))

    def test_format_codes(self):
        self.assertEqual(sheets.classify_format('dd/mm/yyyy'), 'date')
        self.assertEqual(sheets.classify_format('hh:mm'), 'time')
        self.assertEqual(sheets.classify_format('dd/mm/yyyy hh:mm'), 'datetime')
        self.assertEqual(sheets.classify_format('[$-809]mmm'), 'date')
        self.assertIsNone(sheets.classify_format('0.00'))
        self.assertIsNone(sheets.classify_format('General'))

    def test_serial_numbers(self):
        c = sheets.serial_to_cell(46391.5, 'datetime', False)
        self.assertEqual((core.iso_date(c['day']), c['min']), ('2027-01-04', 720))
        self.assertEqual(sheets.serial_to_cell(0.3125, 'time', False)['text'], '07:30')
        # Excel's fictional 29 February 1900 (serial 60) lands on 1 March, with the days either side correct
        self.assertEqual([sheets.serial_to_cell(n, 'date', False)['text'] for n in (59, 60, 61)],
                         ['1900-02-28', '1900-03-01', '1900-03-01'])

    def test_xml_reader(self):
        root = sheets.parse_xml('<?xml version="1.0"?><a x="1 &amp; 2"><b/><c>t<![CDATA[<raw>]]></c><!-- no --></a>')
        a = root['children'][0]
        self.assertEqual(a['attrs'], {'x': '1 & 2'})
        self.assertEqual(sheets.text_of(a), 't<raw>')
        self.assertEqual([k['name'] for k in sheets.kids(a, 'b')], ['b'])
        self.assertEqual(sheets.decode_entities('&eacute;&#233;&#xE9;&bogus;'), '\u00e9\u00e9\u00e9&bogus;')


class WordTest(unittest.TestCase):
    def doc(self, body):
        return zipfiles.read_zip(zipfiles.write_zip([{'name': 'word/document.xml', 'data': '<w:document><w:body>' + body + '</w:body></w:document>'}]))

    def test_tables_with_merged_cells(self):
        tc = lambda t, pr='': '<w:tc>' + ('<w:tcPr>' + pr + '</w:tcPr>' if pr else '') + '<w:p><w:r><w:t>' + t + '</w:t></w:r></w:p></w:tc>'
        body = ('<w:tbl><w:tr>' + tc('Name') + tc('Mon') + tc('Tue') + tc('Wed') + '</w:tr>'
                '<w:tr>' + tc('Ann') + tc('Holiday', '<w:gridSpan w:val="2"/>') + tc('E') + '</w:tr>'
                '<w:tr>' + tc('Bo') + tc('Training', '<w:vMerge w:val="restart"/>') + tc('E') + tc('L') + '</w:tr>'
                '<w:tr>' + tc('Cy') + tc('', '<w:vMerge/>') + tc('L') + tc('E') + '</w:tr></w:tbl>')
        d = sheets.read_docx(self.doc(body))
        rows = d['tables'][0]['rows']
        self.assertEqual(d['tables'][0]['name'], 'Table 1')
        self.assertEqual([[c['text'] for c in r] for r in rows],
                         [['Name', 'Mon', 'Tue', 'Wed'], ['Ann', 'Holiday', 'Holiday', 'E'], ['Bo', 'Training', 'E', 'L'], ['Cy', 'Training', 'L', 'E']])
        self.assertEqual(rows[1][1]['span'], {'rows': 1, 'cols': 2})
        self.assertTrue(rows[1][2]['merged'])
        self.assertEqual(rows[2][1]['span'], {'rows': 2, 'cols': 1})
        self.assertTrue(rows[3][1]['merged'])
        self.assertEqual(d['lines'], [])

    def test_paragraphs_become_lines(self):
        body = ('<w:p><w:r><w:t>Sat 16 Jan</w:t></w:r><w:r><w:tab/><w:t>v Riverside</w:t><w:br/><w:t>2pm</w:t></w:r></w:p>'
                '<w:p><w:del><w:r><w:delText>Sat 23 Jan</w:delText></w:r></w:del><w:ins><w:r><w:t>Sun 24 Jan</w:t></w:r></w:ins></w:p>'
                '<w:p><w:r><w:instrText> PAGE </w:instrText></w:r><w:r><w:t>Teas</w:t></w:r></w:p>'
                '<w:sdt><w:sdtContent><w:p><w:r><w:t>In a box</w:t></w:r></w:p></w:sdtContent></w:sdt>')
        self.assertEqual(sheets.read_docx(self.doc(body))['lines'], ['Sat 16 Jan v Riverside 2pm', 'Sun 24 Jan', 'Teas', 'In a box'])

    def test_not_a_word_document(self):
        from pencilled.jscompat import JSError
        with self.assertRaises(JSError):
            sheets.read_docx(zipfiles.read_zip(zipfiles.write_zip([{'name': 'other.xml', 'data': '<x/>'}])))


class WebAndPastedTest(unittest.TestCase):
    def test_html_tables_with_spans(self):
        tables = sheets.read_html_tables(sample_bytes('awkward/fixtures-saved-web-page.html').decode('utf-8'))
        self.assertEqual(len(tables), 1)
        t = tables[0]
        self.assertEqual(t['name'], 'Fenwick Vale Colts: spring fixtures')
        self.assertEqual(t['rows'][2][1]['text'], 'Colts League')
        self.assertTrue(t['rows'][2][1].get('merged'))
        self.assertEqual(len(t['rows'][5]), 5)

    def test_pasted_text_kinds(self):
        self.assertEqual(sheets.read_pasted_text('a\tb\nc\td\n')['how'], 'tab-separated')
        self.assertEqual(sheets.read_pasted_text('a,b,c\n1,2,3\n')['how'], 'comma-separated')
        self.assertEqual(sheets.read_pasted_text('a;b;c\n1;2;3\n')['how'], 'separated by ";"')
        spaced = sheets.read_pasted_text('Mon   E    L\nTue   L    E\nWed   E    E\n')
        self.assertEqual(spaced['how'], 'columns lined up with spaces')
        self.assertEqual(sheets.read_pasted_text('Sat 9 Jan v Hawks\nSat 16 Jan v Vikings')['kind'], 'lines')
        self.assertEqual(sheets.read_pasted_text('\n \n')['kind'], 'empty')


if __name__ == '__main__':
    unittest.main()
