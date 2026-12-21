"""Taking rows away: every CSV layout, the Excel workbook (opened with zipfile and
its sheet XML read back), OFX and QIF text, and file names."""

import io
import unittest
import zipfile
import xml.etree.ElementTree as ET

from carried_forward.book import export_rows, make_book
from carried_forward.export import (PRESETS, csv_cell, export_name, from_base64, payment_ids, read_work_file, safe_name,
                                    to_base64, to_csv, to_ofx, to_qif, to_xlsx, work_file)

from .helpers import MAIN, read

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}


def fake_row(**kw):
    r = {'id': 'abc123-1-5', 'date': '2026-09-03', 'type': 'DD', 'desc': 'HEDGEROW INSURANCE',
         'descLines': ['HEDGEROW INSURANCE', 'POLICY 42'], 'value': -4817, 'balance': 327345,
         'accountLabel': '09-01-26 \u20265926', 'fileName': 'sep.pdf', 'page': 1, 'check': {'status': 'ok'},
         'account': 'k', 'statement': 'abc123'}
    r.update(kw)
    return r


class CsvTest(unittest.TestCase):
    def test_cells(self):
        self.assertEqual(csv_cell('plain'), 'plain')
        self.assertEqual(csv_cell('a,b'), '"a,b"')
        self.assertEqual(csv_cell('say "hi"'), '"say ""hi"""')
        self.assertEqual(csv_cell(' padded'), '" padded"')
        self.assertEqual(csv_cell(None), '')
        self.assertEqual(csv_cell(3), '3')

    def test_every_preset(self):
        rows = [fake_row(), fake_row(value=56606, desc='=SUM(A1)', descLines=['=SUM(A1)'], type='', page=2,
                                     check={'status': 'mismatch'}, balance=None)]
        want = {
            'plain': ['Date,Type,Description,Money out,Money in,Balance,Account,Statement,Page,Check',
                      '03/09/2026,DD,HEDGEROW INSURANCE,48.17,,3273.45,09-01-26 \u20265926,sep.pdf,1,agrees with balance',
                      "03/09/2026,,'=SUM(A1),,566.06,,09-01-26 \u20265926,sep.pdf,2,balance differs"],
            'signed': ['Date,Description,Amount,Balance,Account',
                       '03/09/2026,HEDGEROW INSURANCE,-48.17,3273.45,09-01-26 \u20265926',
                       "03/09/2026,'=SUM(A1),566.06,,09-01-26 \u20265926"],
            # the import layouts keep the text as it is, and the Description is
            # only the lines after the payee
            'xero': ['*Date,*Amount,Payee,Description,Reference',
                     '03/09/2026,-48.17,HEDGEROW INSURANCE,POLICY 42,DD',
                     '03/09/2026,566.06,=SUM(A1),,'],
            'quickbooks': ['Date,Description,Amount', '03/09/2026,HEDGEROW INSURANCE,-48.17',
                           '03/09/2026,=SUM(A1),566.06'],
            'freeagent': ['03/09/2026,-48.17,HEDGEROW INSURANCE', '03/09/2026,566.06,=SUM(A1)'],
            'ynab': ['Date,Payee,Memo,Outflow,Inflow', '03/09/2026,HEDGEROW INSURANCE,POLICY 42,48.17,',
                     '03/09/2026,=SUM(A1),,,566.06'],
        }
        self.assertEqual(list(PRESETS), list(want))
        for preset, lines in want.items():
            with self.subTest(preset=preset):
                # a byte order mark only for the spreadsheet layouts
                bom = '\ufeff' if preset in ('plain', 'signed') else ''
                self.assertEqual(to_csv(rows, preset), bom + '\r\n'.join(lines) + '\r\n')
                self.assertFalse(to_csv(rows, preset, bom=False).startswith('\ufeff'))
                self.assertTrue(to_csv(rows, preset, bom=True).startswith('\ufeff'))

    def test_rows_changed_or_added_by_hand(self):
        rows = [fake_row(edited=True), fake_row(added=True, check={'status': 'unchecked'}, page=3),
                fake_row(check={'status': 'ok', 'how': 'totals'}), fake_row(check={'status': 'totals', 'how': 'totals'})]
        lines = to_csv(rows, 'plain', bom=False).splitlines()
        self.assertTrue(lines[1].endswith(',sep.pdf,1,"changed by hand, agrees with balance"'))
        self.assertTrue(lines[2].endswith(',sep.pdf,,"added by hand, not checked"'))
        self.assertTrue(lines[3].endswith(',agrees with statement totals'))
        self.assertTrue(lines[4].endswith(',statement totals differ'))

    def test_iso_dates_and_no_bom(self):
        out = to_csv([fake_row()], 'plain', iso_dates=True, bom=False)
        self.assertTrue(out.startswith('Date,'))
        self.assertIn('\r\n2026-09-03,DD,', out)

    def test_freeagent_takes_commas_out(self):
        out = to_csv([fake_row(desc='A, B,  C')], 'freeagent', bom=False)
        self.assertEqual(out, '03/09/2026,-48.17,A B C\r\n')


class XlsxTest(unittest.TestCase):
    def test_workbook(self):
        book = make_book([read(p) for p in MAIN])
        rows = export_rows(book)
        data = to_xlsx(rows, book)
        z = zipfile.ZipFile(io.BytesIO(data))
        self.assertEqual(z.namelist(), ['[Content_Types].xml', '_rels/.rels', 'xl/workbook.xml',
                                        'xl/_rels/workbook.xml.rels', 'xl/styles.xml', 'xl/worksheets/sheet1.xml',
                                        'xl/worksheets/sheet2.xml'])
        self.assertIsNone(z.testzip())
        sheet = ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
        xml_rows = sheet.findall('s:sheetData/s:row', NS)
        self.assertEqual(len(xml_rows), len(rows) + 1)
        head = [c.find('s:is/s:t', NS).text for c in xml_rows[0]]
        self.assertEqual(head[:6], ['Date', 'Type', 'Description', 'Money out', 'Money in', 'Amount'])
        first = {c.get('r'): c for c in xml_rows[1]}
        self.assertEqual(first['A2'].get('s'), '1')
        self.assertEqual(first['A2'].find('s:v', NS).text, '46266')  # 1 Sep 2026 as an Excel date
        self.assertEqual(first['E2'].find('s:v', NS).text, '566.06')
        self.assertEqual(first['F2'].get('s'), '2')
        self.assertNotIn('D2', first)
        self.assertEqual(sheet.find('s:autoFilter', NS).get('ref'), 'A1:K%d' % (len(rows) + 1))
        checks = ET.fromstring(z.read('xl/worksheets/sheet2.xml'))
        names = [r[0].find('s:is/s:t', NS).text for r in checks.findall('s:sheetData/s:row', NS)[1:]]
        self.assertEqual(sorted(names), sorted(st['fileName'] for st in book['statements']))
        self.assertIn(b'Every balance agrees (24 rows)', z.read('xl/worksheets/sheet2.xml'))


class MoneyAppTest(unittest.TestCase):
    def test_ofx(self):
        acct = {'kind': 'current', 'sortCode': '09-01-26', 'number': '31415926', 'key': '09-01-26 31415926'}
        out = to_ofx([fake_row(), fake_row(id='abc123-1-6', date='2026-09-04', value=100, balance=327445,
                                           descLines=['A & B'], desc='A & B')], acct, '2026-12-21')
        lines = out.split('\r\n')
        self.assertEqual(lines[:3], ['OFXHEADER:100', 'DATA:OFXSGML', 'VERSION:102'])
        self.assertIn('<DTSERVER>20261221120000', out)
        self.assertIn('<BANKID>090126<ACCTID>31415926<ACCTTYPE>CHECKING', out)
        self.assertIn('<BANKTRANLIST><DTSTART>20260903120000<DTEND>20260904120000', lines)
        fitid = payment_ids([fake_row()])[0]
        self.assertRegex(fitid, r'^CF[0-9A-F]{8}20260903$')
        self.assertIn('<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20260903120000<TRNAMT>-48.17<FITID>' + fitid
                      + '<NAME>HEDGEROW INSURANCE<MEMO>POLICY 42</STMTTRN>', lines)
        self.assertIn('<NAME>A &amp; B</STMTTRN>', out)
        self.assertIn('<LEDGERBAL><BALAMT>3274.45<DTASOF>20260904120000</LEDGERBAL>', lines)
        self.assertTrue(out.endswith('</OFX>\r\n'))

    def test_ofx_currency_and_long_names(self):
        name = 'A' * 30 + ' & CO'
        out = to_ofx([fake_row(desc=name, descLines=[name])], {'kind': 'current', 'currency': 'CZK'}, '2026-12-21')
        self.assertIn('<CURDEF>CZK<BANKACCTFROM>', out)
        # cut to length first, then escaped, so no entity is cut in half; the
        # whole payee goes into the memo when it is too long for the name
        self.assertIn('<NAME>' + 'A' * 30 + ' &amp;<MEMO>' + 'A' * 30 + ' &amp; CO</STMTTRN>', out)
        out = to_ofx([fake_row(desc=name + ' REF', descLines=[name, 'REF 9'])], {'kind': 'current'}, '2026-12-21')
        self.assertIn('<MEMO>' + 'A' * 30 + ' &amp; CO REF 9</STMTTRN>', out)

    def test_payment_ids_come_from_the_payment(self):
        rows = [fake_row(), fake_row(id='zzzzzz-9-9', desc='hedgerow   insurance', fileName='again.pdf')]
        first, second = payment_ids(rows)
        # the same payment twice on one day keeps two IDs; from another file, the same
        self.assertNotEqual(first, second)
        self.assertEqual(payment_ids([rows[1]]), [first])
        self.assertEqual(payment_ids([fake_row(date=None)])[0][:2], 'CF')
        self.assertEqual(len(payment_ids([fake_row(date=None)])[0]), 10)

    def test_ofx_for_a_card(self):
        out = to_ofx([fake_row()], {'kind': 'card', 'cardEnding': '7392'}, '2026-12-21')
        self.assertIn('<CCACCTFROM><ACCTID>7392</CCACCTFROM>', out)
        self.assertIn('</CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1>', out)

    def test_qif(self):
        out = to_qif([fake_row()], {'kind': 'current'})
        self.assertEqual(out, '!Type:Bank\r\nD03/09/2026\r\nT-48.17\r\nPHEDGEROW INSURANCE\r\nMPOLICY 42\r\nNDD\r\n^\r\n')
        self.assertTrue(to_qif([], {'kind': 'card'}).startswith('!Type:CCard'))


class NameTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(safe_name('Kestrel & Vale 09-01-26 \u20265926 sep-2026'),
                         'kestrel-and-vale-09-01-26-5926-sep-2026')
        self.assertEqual(safe_name(''), 'statements')
        book = make_book([read(p) for p in MAIN])
        self.assertEqual(export_name(book, None, None, None, 'csv'), '2-accounts-sep-2026-to-nov-2026.csv')
        self.assertEqual(export_name(book, ['LARKSPUR card 7392'], None, None, 'ofx'),
                         'larkspur-card-ending-7392-oct-2026-to-nov-2026.ofx')

    def test_work_file(self):
        txt = work_file([{'name': 'a.pdf', 'key': 'abc', 'bytes': b'\x01\x02\xfa'}], None, None, {'x': 1})
        self.assertEqual(txt, '{"app":"carried-forward","version":1,"files":[{"name":"a.pdf","key":"abc","data":"AQL6"}],'
                              '"edits":{"rows":{},"added":[]},"columns":{},"layouts":{},"settings":{"x":1}}')
        back = read_work_file(txt)
        self.assertEqual(back['files'][0]['bytes'], b'\x01\x02\xfa')
        self.assertIsNone(read_work_file('not json'))
        self.assertEqual(from_base64(to_base64(b'hello')), b'hello')


if __name__ == '__main__':
    unittest.main()
