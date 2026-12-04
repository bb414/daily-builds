"""Excel workbooks: the reader on the broker download and on zips that are not
workbooks, and how a folder holding them is loaded."""

import os
import shutil
import tempfile
import unittest

import support
from support import M
import workbooks
from section104.loader import load_path


def broker_download():
    with open(os.path.join(support.MESSY, 'broker-download.xlsx'), 'rb') as fh:
        return fh.read()


class WorkbookReader(unittest.TestCase):

    def test_broker_download(self):
        sheets = M.xlsx_to_csv(broker_download())
        # The hidden Lookup sheet is left out.
        self.assertEqual([s.sheet for s in sheets], ['Transactions', 'Holdings'])
        rows = M.parse_csv(sheets[0].csv).rows
        self.assertEqual(rows[2].cells, ['Trade date', 'Settlement date', 'Type', 'Investment', 'Quantity', 'Price (p)', 'Consideration (£)', 'Charges (£)'])
        # Dates stored as Excel serial numbers, in a built-in and a custom date format.
        self.assertEqual(rows[3].cells[:2], ['2024-07-02', '2024-07-04'])
        self.assertEqual(sheets[1].csv, 'Investment,Quantity,Value (£)\r\nHARBOUR RAIL PLC ORD 10P,180,952.97\r\n')

    def test_broker_download_as_a_project(self):
        sheets = M.xlsx_to_csv(broker_download())
        names = [M.sheet_file_name('broker-download.xlsx', s.sheet, len(sheets)) for s in sheets]
        self.assertEqual(names, ['broker-download (Transactions).csv', 'broker-download (Holdings).csv'])
        r = M.run({'files': [{'name': n, 'text': s.csv} for n, s in zip(names, sheets)]}, support.AS_OF)
        # Price (p) is in pence and Charges (£) are fees: 200 at 646.84p is £1,293.68 plus £16.42.
        first = r.ledger.trades[0]
        self.assertEqual((first.kind, first.sub, first.gbpGross, first.gbpFees), ('buy', '', 1293.68, 16.42))
        # The pool holds 300 for £1,989.49; 120 of them cost £795.80, plus £9.95 to sell, against £745.02.
        d = r.match.disposals[0]
        self.assertEqual((d.qty, d.proceeds, d.allowable, d.gain), (120, 745.02, 805.75, -60.73))
        self.assertTrue(r.reconcile[0].ok)

    def test_rows_by_number_characters_above_ffff_and_very_hidden_sheets(self):
        sheets = M.xlsx_to_csv(workbooks.odd_workbook())
        self.assertEqual([s.sheet for s in sheets], ['Trades & more', 'Last'])      # hidden and very hidden sheets are left out
        lines = sheets[0].csv.split('\r\n')
        self.assertEqual(lines[2], ',,,,,,,')                                     # the empty row 3 keeps its place
        self.assertTrue(lines[3].startswith('2024-06-01,Sell all,ABC,'))         # so row 4 is line 4
        self.assertIn('bar \U0001F600', sheets[0].csv)                            # &#x1F600; is the emoji itself
        self.assertEqual(sheets[1].csv, ',7\r\nonly,\r\n')

    def test_zips_that_are_not_workbooks(self):
        cases = [(workbooks.damaged(broker_download()), 'not a complete zip file'),
                 (workbooks.word_document(), 'this is a Word document, not a spreadsheet'),
                 (workbooks.plain_zip(), 'this zip is not an Excel workbook'),
                 (b'PK\x03\x04\x00', 'not a complete zip file')]
        for data, message in cases:
            with self.subTest(message=message):
                self.assertTrue(M.is_zip(data))
                with self.assertRaises(M.XlsxError) as cm:
                    M.xlsx_to_csv(data)
                self.assertEqual(str(cm.exception), message)
        # A directory entry whose signature is broken.
        data = bytearray(broker_download())
        at = bytes(data).rfind(b'PK\x01\x02')
        data[at:at + 4] = b'XX\x01\x02'
        with self.assertRaises(M.XlsxError) as cm:
            M.xlsx_to_csv(bytes(data))
        self.assertEqual(str(cm.exception), 'damaged zip directory')
        self.assertFalse(M.is_zip(b'Date,Type\r\n'))

    def test_sheet_file_names(self):
        self.assertEqual(M.sheet_file_name('book.xlsx', 'Sheet1', 1), 'book.csv')
        self.assertEqual(M.sheet_file_name('Book.XLSX', 'Trades', 2), 'Book (Trades).csv')
        self.assertEqual(M.sheet_file_name('old.xls', 'A', 3), 'old (A).csv')


class LoadingWorkbooks(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='s104-')
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def put(self, name, data):
        with open(os.path.join(self.tmp, name), 'wb') as fh:
            fh.write(data)

    def test_a_folder_of_good_and_bad_workbooks(self):
        self.put('broker-download.xlsx', broker_download())
        self.put('broken.xlsx', workbooks.damaged(broker_download()))
        self.put('letter.xlsx', workbooks.word_document())
        self.put('renamed.csv', workbooks.odd_workbook())   # a workbook saved with the wrong name is still read
        self.put('~$broker-download.xlsx', b'\x00lock')       # Excel's lock file is skipped
        loaded = load_path(self.tmp)
        self.assertEqual([f.name for f in loaded.project.files],
                         ['broker-download (Transactions).csv', 'broker-download (Holdings).csv', 'renamed.csv (Trades & more).csv',
                          'renamed.csv (Last).csv'])
        self.assertEqual(loaded.unreadable, [('broken.xlsx', 'could not be read (not a complete zip file). Save it as CSV and try again'),
                                             ('letter.xlsx', 'could not be read (this is a Word document, not a spreadsheet). Save it as CSV and try again')])

    def test_a_workbook_given_directly(self):
        self.put('one-sheet.xlsx', workbooks.build({'xl/workbook.xml': '<workbook><sheets><sheet name="Only" r:id="rId1"/></sheets></workbook>',
                                                    'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="rId1" Target="worksheets/s.xml"/></Relationships>',
                                                    'xl/worksheets/s.xml': '<sheetData><row><c t="inlineStr"><is><t>x</t></is></c></row></sheetData>'}))
        loaded = load_path(os.path.join(self.tmp, 'one-sheet.xlsx'))
        self.assertEqual([(f.name, f.text) for f in loaded.project.files], [('one-sheet.csv', 'x\r\n')])


if __name__ == '__main__':
    unittest.main()
