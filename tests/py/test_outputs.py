"""Every file the companion writes opens in the program it is meant for: the
CSV layouts with the csv module (FreeAgent's three columns and no heading),
the workbook with openpyxl, OFX with ofxparse (each skipped when not
installed), QIF with a small reader written here, and the check report as
well-formed HTML with nothing loaded from elsewhere. Also the guards that
keep a spreadsheet from running a cell as a formula, and the closing balance
an OFX file carries when its rows show none."""

import csv
import datetime
import glob
import io
import os
import re
import shutil
import tempfile
import unittest
import warnings
from html.parser import HTMLParser

from carried_forward.book import ledger_for, make_book
from carried_forward.bytesutil import utf8_encode
from carried_forward.export import to_csv, to_ofx, to_xlsx, xml_esc

from .helpers import AWKWARD, MAIN, read, run_cli, sample
from .test_export import fake_row

try:
    import openpyxl
except ImportError:
    openpyxl = None
try:
    import ofxparse
except ImportError:
    ofxparse = None

DOWNLOADS = [os.path.join(AWKWARD, 'kestrel-vale-export-2026-11-16-to-12-18.csv'),
             os.path.join(AWKWARD, 'larkspur-card-recent.ofx')]
LAYOUT_COLUMNS = {'plain': 10, 'signed': 5, 'xero': 5, 'quickbooks': 3, 'freeagent': 3, 'ynab': 5}


def parse_ofx(fh):
    """ofxparse's reading, without the warnings its HTML library gives."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        return ofxparse.OfxParser.parse(fh)


def read_qif(text):
    """A QIF file as (its !Type line, [{field letter: [values]}]); raises if a
    record is not closed with ^."""
    lines = text.split('\r\n')
    records = []
    record = {}
    for line in lines[1:]:
        if not line:
            continue
        if line == '^':
            records.append(record)
            record = {}
        else:
            record.setdefault(line[0], []).append(line[1:])
    if record:
        raise ValueError('a record was not closed with ^')
    return lines[0], records


class ReportParser(HTMLParser):
    """Checks every tag is closed in order and notes anything that would be
    loaded from elsewhere."""
    VOID = {'meta', 'br', 'img', 'link', 'input', 'hr', 'col', 'wbr', 'source', 'area', 'base'}

    def __init__(self):
        super().__init__()
        self.open = []
        self.wrong = []
        self.outside = []

    def handle_starttag(self, tag, attrs):
        for k, v in attrs:
            if k in ('src', 'href') and v and re.match(r'^(https?:)?//', v):
                self.outside.append(v)
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if self.open and self.open[-1] == tag:
            self.open.pop()
        else:
            self.wrong.append(tag)


class OutputsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='cf-out-')
        cls.folder = os.path.join(cls.tmp, 'in')
        os.makedirs(cls.folder)
        for p in MAIN + DOWNLOADS + [sample('banka-lipova'), sample('thistle')]:
            shutil.copy(p, cls.folder)
        # a name that would break HTML if it were not escaped
        shutil.copy(sample('kestrel-vale-2026-09'), os.path.join(cls.folder, 'a<b>&"c.pdf'))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def out(self, *parts):
        return os.path.join(self.tmp, *parts)

    def convert(self, name, *more):
        r = run_cli('convert', self.folder, '-o', self.out(name), '--quiet', *more)
        self.assertEqual(r.code, 0, r.out + r.err)
        return self.out(name)

    def test_csv_layouts(self):
        for layout, width in LAYOUT_COLUMNS.items():
            with self.subTest(layout=layout):
                if layout in ('plain', 'signed'):
                    # a spreadsheet layout: every account in one file, with a byte order mark
                    paths = [self.convert(layout + '.csv', '--format', layout)]
                else:
                    # an import layout: one file for each account, as accounts apps take them
                    folder = self.convert(layout, '--format', layout)
                    paths = sorted(glob.glob(os.path.join(folder, '*.csv')))
                    self.assertEqual(len(paths), 4)
                    self.assertTrue(all(p.endswith('-' + layout + '.csv') for p in paths))
                for path in paths:
                    with open(path, 'rb') as fh:
                        self.assertEqual(fh.read(3) == b'\xef\xbb\xbf', layout in ('plain', 'signed'))
                    with open(path, encoding='utf-8-sig', newline='') as fh:
                        rows = list(csv.reader(fh))
                    self.assertEqual({len(r) for r in rows}, {width})
                    if layout == 'freeagent':
                        self.assertRegex(rows[0][0], r'^\d\d/\d\d/\d{4}$')
                    else:
                        self.assertFalse(re.match(r'^\d', rows[0][0]))
                        self.assertTrue(all(re.match(r'^\d\d/\d\d/\d{4}$', r[0]) for r in rows[1:]))

    @unittest.skipIf(openpyxl is None, 'openpyxl is not installed')
    def test_workbook_opens_in_openpyxl(self):
        path = self.convert('book.xlsx')
        wb = openpyxl.load_workbook(path)
        rows = list(wb['Transactions'].iter_rows(values_only=True))
        self.assertEqual(rows[0][:5], ('Date', 'Type', 'Description', 'Money out', 'Money in'))
        self.assertTrue(all(isinstance(r[0], datetime.datetime) for r in rows[1:]))
        self.assertTrue(all(isinstance(r[3] or r[4], (int, float)) for r in rows[1:]))
        self.assertGreater(len(list(wb['Checks'].iter_rows())), 1)

    @unittest.skipIf(ofxparse is None, 'ofxparse is not installed')
    def test_ofx_opens_in_ofxparse(self):
        folder = self.convert('ofx', '--format', 'ofx')
        seen = {}
        for path in sorted(glob.glob(os.path.join(folder, '*.ofx'))):
            with open(path, 'rb') as fh:
                o = parse_ofx(fh)
            seen[os.path.basename(path)] = o.account
            self.assertTrue(o.account.statement.transactions)
        card = next(a for n, a in seen.items() if n.startswith('larkspur'))
        # the rows of a card show no balance, so the closing balance is given
        self.assertEqual(str(card.statement.balance), '-461.44')
        czech = next(a for n, a in seen.items() if n.startswith('banka'))
        self.assertIn('Mzda z\u00e1\u0159\u00ed', [t.payee for t in czech.statement.transactions])

    @unittest.skipIf(ofxparse is None, 'ofxparse is not installed')
    def test_ofx_to_a_date_before_the_end_has_no_closing_balance(self):
        folder = self.convert('ofx-early', '--format', 'ofx', '--to', '2026-11-30')
        path = glob.glob(os.path.join(folder, 'larkspur*.ofx'))[0]
        with open(path, 'rb') as fh:
            data = fh.read()
        self.assertNotIn(b'<LEDGERBAL>', data)
        self.assertTrue(parse_ofx(io.BytesIO(data)).account.statement.transactions)

    def test_qif_reads_back(self):
        folder = self.convert('qif', '--format', 'qif')
        for path in sorted(glob.glob(os.path.join(folder, '*.qif'))):
            with self.subTest(file=os.path.basename(path)):
                with open(path, encoding='utf-8', newline='') as fh:
                    head, records = read_qif(fh.read())
                self.assertIn(head, ('!Type:Bank', '!Type:CCard'))
                self.assertTrue(records)
                for rec in records:
                    self.assertTrue(set(rec) <= set('DTPMN'))
                    self.assertRegex(rec['D'][0], r'^\d\d/\d\d/\d{4}$')
                    self.assertRegex(rec['T'][0], r'^-?\d+\.\d\d$')
                    self.assertTrue(rec['P'][0])

    def test_report_is_well_formed_and_self_contained(self):
        path = self.out('report.html')
        r = run_cli('report', self.folder, '-o', path, '--quiet')
        self.assertEqual(r.code, 0, r.out + r.err)
        with open(path, encoding='utf-8') as fh:
            page = fh.read()
        p = ReportParser()
        p.feed(page)
        p.close()
        self.assertEqual((p.open, p.wrong, p.outside), ([], [], []))
        self.assertNotIn('url(', page)
        self.assertNotIn('@import', page)
        self.assertNotIn('<script', page)
        self.assertIn('a&lt;b&gt;&amp;', page)


class FormulaGuardTest(unittest.TestCase):
    def test_every_text_field_that_could_start_a_formula(self):
        row = fake_row(type='+X', desc='-1+1', descLines=['-1+1'], accountLabel='=SUM(A1)', fileName='@x.pdf')
        plain = to_csv([row], 'plain', bom=False)
        self.assertIn("'+X,'-1+1", plain)
        self.assertIn("'=SUM(A1),'@x.pdf", plain)
        self.assertIn(",'=SUM(A1)", to_csv([row], 'signed', bom=False))
        # an accounts app is not a spreadsheet: the import layouts keep the text as it is
        row = fake_row(desc='+44 7700 900123', descLines=['+44 7700 900123'], type='-X')
        self.assertIn(',+44 7700 900123,,-X', to_csv([row], 'xero'))
        self.assertIn(',+44 7700 900123,', to_csv([row], 'quickbooks'))


class LedgerBalanceTest(unittest.TestCase):
    def test_ledger_for(self):
        book = make_book([read(p) for p in MAIN])
        card = next(a for a in book['accounts'] if a['kind'] == 'card')
        last = card['statements'][-1]
        self.assertEqual(ledger_for(card), {'balance': last['closing'], 'date': last['period']['end']})
        self.assertEqual(ledger_for(card, last['period']['end']), ledger_for(card))
        self.assertIsNone(ledger_for(card, '2026-11-01'))
        self.assertIsNone(ledger_for({'statements': []}))

    def test_closing_balance_only_when_no_row_shows_one(self):
        card = {'kind': 'card', 'cardEnding': '7392'}
        row = fake_row(balance=None)
        out = to_ofx([row], card, '2026-12-21', {'balance': -41260, 'date': '2026-11-17'})
        self.assertIn('<LEDGERBAL><BALAMT>-412.60<DTASOF>20261117120000</LEDGERBAL>', out)
        out = to_ofx([row], card, '2026-12-21', {'balance': -41260, 'date': None})
        self.assertIn('<DTASOF>20260903120000</LEDGERBAL>', out)
        self.assertNotIn('<LEDGERBAL>', to_ofx([row], card, '2026-12-21'))
        # a row's own balance wins over the one given
        out = to_ofx([fake_row()], card, '2026-12-21', {'balance': 1, 'date': '2026-11-17'})
        self.assertNotIn('<BALAMT>0.01', out)

    def test_ofx_header_follows_the_content(self):
        plain = to_ofx([fake_row()], {'kind': 'current'}, '2026-12-21')
        self.assertIn('\r\nENCODING:USASCII\r\nCHARSET:1252\r\n', plain)
        for odd in ({'desc': 'CAF\u00c9', 'descLines': ['CAF\u00c9']}, {'descLines': ['A', 'MZDA Z\u00c1\u0158\u00cd']},
                    {'desc': 'TAB\tIN DETAILS', 'descLines': None}, {'id': 'abc123-1-\u00e9'}):
            with self.subTest(row=odd):
                out = to_ofx([fake_row(), fake_row(**odd)], {'kind': 'current'}, '2026-12-21')
                self.assertIn('\r\nENCODING:UTF-8\r\nCHARSET:NONE\r\n', out)


class TextSafetyTest(unittest.TestCase):
    def test_lone_surrogates_are_written_as_replacement_characters(self):
        self.assertEqual(utf8_encode('a\ud800b\udc00'), b'a\xef\xbf\xbdb\xef\xbf\xbd')
        self.assertEqual(utf8_encode('\ud83d\ude00'), '\U0001f600'.encode('utf-8'))

    def test_xml_keeps_only_characters_xml_allows(self):
        self.assertEqual(xml_esc('a\x01<\ufffe\uffff&\ud83d\ude00\ud800 \udc00\ud800\ud800\udc00'),
                         'a&lt;&amp;\ud83d\ude00\ufffd \ufffd\ufffd\ud800\udc00')

    @unittest.skipIf(openpyxl is None, 'openpyxl is not installed')
    def test_workbook_with_awkward_characters_opens(self):
        desc = 'A\x01B \ud800 \ufffe <&> =1 \ud83d\ude00'
        row = fake_row(desc=desc, descLines=[desc], accountLabel='\udc00x', kind='current', issuer='I', id='abc-1-1')
        wb = openpyxl.load_workbook(io.BytesIO(to_xlsx([row])))
        cells = [c.value for c in list(wb.worksheets[0].iter_rows())[1]]
        self.assertIn('AB \ufffd  <&> =1 \U0001f600', cells)


if __name__ == '__main__':
    unittest.main()
