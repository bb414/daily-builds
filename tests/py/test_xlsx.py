"""Excel workbooks: hidden sheets, rows and columns, column headings, notes
and redaction (as tests/js/xlsx.test.js expects), and the commands on them."""

import os
import shutil
import tempfile
import unittest

from underneath import docx as D
from underneath import finders as F
from underneath import js
from underneath import page as G
from underneath import rules as R
from underneath import xlsx as X

from .helpers import read, run_cli, sample


def book():
    return D.unzip(read(sample('affordability-budget.xlsx')))


def opts(rules):
    return {'kinds': rules['kinds'], 'words': rules['words'], 'keep': rules['keep']}


class Reading(unittest.TestCase):
    def test_sheets_hidden_parts_and_headings(self):
        b = X.xlsx_read(book())
        self.assertEqual([s['name'] + ':' + s['state'] for s in b['sheets']], ['Monthly budget:visible', 'Notes to self:hidden'])
        s = b['sheets'][0]
        self.assertEqual(s['headRow'], 1)
        self.assertEqual(s['hiddenCols'], [[4, 4]])
        self.assertEqual(s['columnKinds'][4]['kind'], 'card')
        self.assertTrue(next(c for c in s['cells'] if c['ref'] == 'D4')['hidden'])

    def test_inventory(self):
        items = X.xlsx_inventory(book())['items']
        self.assertEqual([i['id'] for i in items], ['hiddensheets', 'hiddencells', 'comments', 'abspath', 'metadata'])
        self.assertIn('Card number', items[1]['samples'][0])
        self.assertIn('Dad pays half', items[2]['samples'][0])
        self.assertIn('mira.okafor', items[3]['detail'])

    def test_column_headings(self):
        for header, kind in (('Email address', 'email'), ('Mobile', 'phone'), ('Date of birth', 'dob'), ('Surname', 'name'),
                             ('Membership no', 'ref'), ('Amount', None), ('', None)):
            self.assertEqual(X.column_kind(header), kind, header)

    def test_text_beside_the_cells(self):
        toks = D.xml_tokens('<si><r><t>Harriet </t></r><r><t>Lowe</t></r><rPh><t>ハリエット</t></rPh></si>')
        self.assertEqual(X.si_text(toks, 0, len(toks) - 1), 'Harriet Lowe', 'phonetic guides are not part of the words')
        self.assertTrue(js.number_str(X.parse_int('x')) == 'NaN' and X.parse_int(' 12ab') == 12)

    def test_not_a_workbook(self):
        with self.assertRaisesRegex(X.WorkbookError, 'not an Excel workbook'):
            X.xlsx_read([{'name': 'word/document.xml', 'data': b'<w:document/>'}])
        self.assertEqual(X.xlsx_inventory([]), {'items': []})


class Sealing(unittest.TestCase):
    def test_cells_redacted_hidden_parts_emptied_originals_gone(self):
        rules = R.default_rules()
        found = X.xlsx_find_list(book(), rules, opts(rules))['list']
        self.assertEqual([f['where'] + ':' + f['text'] for f in found],
                         ['Monthly budget!C2:31926604', 'Monthly budget!C2:52-41-08', 'Monthly budget!C3:6604', 'Monthly budget!C9:CL-0417'])
        res = X.xlsx_redact(book(), rules, opts(rules), set())
        back = D.unzip(D.zip_entries(res['entries']))
        text = X.xlsx_all_text_from(back)
        for gone in ('31926604', '52-41-08', '4000 0012 3456 7899', 'Swiftcash', '66120458', 'Dad pays half', 'mira.okafor', 'CL-0417'):
            self.assertNotIn(gone, text)
        self.assertIn('Standing order on the 1st', text, 'everything else stays')
        self.assertEqual(G.prove_gone(res['log'], text)['left'], [])
        self.assertEqual([i for i in X.xlsx_inventory(back)['items'] if i['risk'] == 'high'], [])
        parts = {e['name']: e['data'].decode('utf-8') for e in back}
        self.assertIn('fullCalcOnLoad="1"', parts['xl/workbook.xml'])
        self.assertIn('<c r="C2" t="inlineStr"><is><t xml:space="preserve">Fenmoor current account ' + '\u2588' * 6 + ', sort code ' + '\u2588' * 6
                      + '</t></is></c>', parts['xl/worksheets/sheet1.xml'])
        self.assertEqual(res['counts'], {'cells': 3, 'emptied': 8, 'comments': 1, 'properties': 2})

    def test_an_unticked_cell_and_keeping_hidden_parts(self):
        rules = R.default_rules()
        rules['extras']['hidden'] = False
        found = X.xlsx_find_list(book(), rules, opts(rules))['list']
        self.assertTrue(any(f['where'] == 'Monthly budget!D4' and f['kind'] == 'card' for f in found))
        keep = next(f for f in found if f['text'] == 'CL-0417')
        text = X.xlsx_all_text_from(X.xlsx_redact(book(), rules, opts(rules), {keep['key']})['entries'])
        self.assertIn('CL-0417', text)
        self.assertNotIn('4000 0012 3456 7899', text)
        self.assertIn('Swiftcash advance of 250', text, 'the hidden sheet stays when asked')
        self.assertNotIn('07700 900183', text, 'but its phone number is still taken out')

    def test_charts_and_pivot_data_follow_the_cells(self):
        from .test_agreement import CHART_BOOK, parts_entries
        rules = R.default_rules()
        rules['kinds'] = F.kinds_for_purpose('public')
        harriet = [f['key'] for f in X.xlsx_find_list(parts_entries(CHART_BOOK), rules, opts(rules))['list'] if f['text'] == 'Harriet Lowe']
        res = X.xlsx_redact(parts_entries(CHART_BOOK), rules, opts(rules), set(harriet))
        parts = {e['name']: e['data'].decode('utf-8') for e in res['entries']}
        self.assertNotIn('Ada Okafor', parts['xl/charts/chart1.xml'], 'a whole cell taken out is blocked in the chart too')
        self.assertNotIn('52-41-08', parts['xl/charts/chart1.xml'])
        self.assertIn('Harriet Lowe', parts['xl/pivotCache/pivotCacheRecords1.xml'], 'an unticked find stays everywhere')
        book = X.xlsx_read(parts_entries(CHART_BOOK))
        self.assertEqual(list(book['sheets'][0]['hiddenRows']), [7], 'rows hidden without a usable number are not counted')
        self.assertEqual(next(c for c in book['sheets'][0]['cells'] if c['ref'] == 'A8')['text'], 'Zoe', 'phonetic guides are left out')

    def test_the_input_is_left_as_it_was(self):
        entries = book()
        before = [dict(e) for e in entries]
        X.xlsx_redact(entries, R.default_rules(), opts(R.default_rules()), set())
        self.assertEqual(entries, before)


class Commands(unittest.TestCase):
    def test_redact_check_find_and_watch(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, text = run_cli('redact', sample('affordability-budget.xlsx'), '--out', tmp)
            self.assertEqual(code, 0, text)
            self.assertIn('3 cells redacted, 8 hidden cells emptied, comments removed, properties cleared', text)
            self.assertIn('NOTHING UNDERNEATH', text)
            self.assertTrue(os.path.exists(os.path.join(tmp, 'affordability-budget redacted.xlsx')))
            code, text = run_cli('check', os.path.join(tmp, 'affordability-budget redacted.xlsx'))
            self.assertEqual(code, 0, text)
            inbox, out = os.path.join(tmp, 'to send'), os.path.join(tmp, 'sent')
            os.makedirs(inbox)
            shutil.copy(sample('affordability-budget.xlsx'), inbox)
            code, text = run_cli('watch', inbox, '--out', out, '--once')
            self.assertIn('affordability-budget.xlsx: sealed as affordability-budget redacted.xlsx, 4 things taken out, nothing underneath.', text)
            fake = os.path.join(tmp, 'not a book.xlsx')
            with open(fake, 'wb') as f:
                f.write(D.zip_entries([{'name': 'hello.txt', 'data': 'hi'}]))
            code, text = run_cli('redact', fake, '--out', tmp)
            self.assertEqual(code, 2)
            self.assertIn('This zip is not an Excel workbook (it has no xl/workbook.xml inside).', text)
        code, text = run_cli('check', sample('affordability-budget.xlsx'))
        self.assertEqual(code, 1)
        self.assertIn('No words under boxes, but 3 other things in the file give more away.', text)
        self.assertIn('Hidden sheets: 1 sheet hidden from view', text)
        code, text = run_cli('find', sample('affordability-budget.xlsx'))
        self.assertEqual(code, 0)
        self.assertIn('Monthly budget!C9', text)


if __name__ == '__main__':
    unittest.main()
