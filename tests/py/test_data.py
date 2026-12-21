"""Bank downloads (CSV, TSV, OFX, QFX and QIF): read on their own, joined on
to the PDF statements of the same account, and given to the command line
beside PDFs, so older statements and a recent download make one ledger."""

import csv
import json
import os
import shutil
import tempfile
import unittest
import zipfile

from carried_forward.book import export_rows, make_book
from carried_forward.data import cell_amount, data_role, decode_text, parse_delimited, read_data
from carried_forward.export import to_csv
from carried_forward.jscompat import units

from .datafiles import FILES, write_all
from .helpers import AWKWARD, MAIN, read, run_cli, sample

CSV_SAMPLE = os.path.join(AWKWARD, 'kestrel-vale-export-2026-11-16-to-12-18.csv')
OFX_SAMPLE = os.path.join(AWKWARD, 'larkspur-card-recent.ofx')
KESTREL = '09-01-26 31415926'
LARKSPUR = 'LARKSPUR card 7392'


def read_download(path):
    """A download read afresh (putting a book together may change it)."""
    with open(path, 'rb') as fh:
        return read_data(fh.read(), units(os.path.basename(path)))


def made_up(name):
    return read_data(FILES[name], units(name))


class PiecesTest(unittest.TestCase):
    def test_decoding(self):
        self.assertEqual(decode_text(b'\xef\xbb\xbfabc'), 'abc')
        self.assertEqual(decode_text(b'\xfe\xff\x00a\x00b'), 'ab')
        self.assertEqual(decode_text(b'\xff\xfea\x00b\x00'), 'ab')
        self.assertEqual(decode_text('caf\u00e9'.encode('utf-8')), 'caf\u00e9')
        self.assertEqual(decode_text(b'caf\xe9 \xa3 \x80'), 'caf\u00e9 \u00a3 \u20ac')

    def test_splitting_cells(self):
        self.assertEqual(parse_delimited('a;b;"c;d"\r\n1;2;3\n'), ([['a', 'b', 'c;d'], ['1', '2', '3']], ';'))
        rows, delim = parse_delimited('Date\tAmount\n01/02/2026\t"1,000.00"\n')
        self.assertEqual((rows[1], delim), (['01/02/2026', '1,000.00'], '\t'))
        rows, delim = parse_delimited('a,"say ""hi""",c\n')
        self.assertEqual((rows[0], delim), (['a', 'say "hi"', 'c'], ','))

    def test_headings(self):
        self.assertEqual([data_role(t) for t in ('Transaction Date', 'Paid out', 'Money in', 'Amount', 'Balance',
                                                 'Description', 'Foo')],
                         ['date', 'out', 'in', 'amount', 'balance', 'desc', None])

    def test_amounts(self):
        self.assertEqual(cell_amount('12.50'), {'pence': 1250, 'neg': False, 'mark': ''})
        self.assertEqual(cell_amount('(12.50)')['neg'], True)
        self.assertEqual(cell_amount('12.50-')['neg'], True)
        self.assertEqual(cell_amount('12.50 DR')['mark'], 'DR')
        self.assertEqual(cell_amount('-\u00a31,234.56'), {'pence': 123456, 'neg': True, 'mark': ''})
        self.assertEqual(cell_amount('1.234,56', 'eu')['pence'], 123456)
        self.assertEqual(cell_amount('1.234,56')['pence'], 123456)
        self.assertEqual(cell_amount('12.5')['pence'], 1250)
        self.assertEqual(cell_amount('1,234')['pence'], 123400)
        self.assertIsNone(cell_amount(''))
        self.assertIsNone(cell_amount('abc'))
        # space-grouped thousands with a decimal comma read rightly whatever
        # style the file is taken to be
        self.assertEqual(cell_amount('\u00a31 234,56')['pence'], 123456)


class SampleDownloadsTest(unittest.TestCase):
    def test_csv_download(self):
        st = read_download(CSV_SAMPLE)
        self.assertEqual((st['source'], st['problem'], st['verdict']), ('csv', None, 'agrees'))
        self.assertEqual(len(st['rows']), 39)
        self.assertEqual(st['account']['key'], KESTREL)
        self.assertEqual(st['period'], {'start': '2026-11-16', 'end': '2026-12-18', 'how': 'rows'})
        self.assertIn('The download lists the newest payment first, so it was turned round to run oldest first.',
                      st['notes'])
        self.assertEqual([r['id'] for r in st['rows'][:2]], [st['id'] + '-r1', st['id'] + '-r2'])
        self.assertEqual([r['date'] for r in st['rows']], sorted(r['date'] for r in st['rows']))
        self.assertEqual((st['opening'], st['closing']), (-36307, 103324))
        self.assertEqual(st['checks']['ok'], 39)

    def test_ofx_download(self):
        st = read_download(OFX_SAMPLE)
        self.assertEqual((st['source'], st['problem'], st['verdict']), ('ofx', None, 'unchecked'))
        self.assertEqual(len(st['rows']), 12)
        self.assertEqual((st['account']['kind'], st['account']['cardEnding']), ('card', '7392'))
        self.assertIsNone(st['account'].get('key'))
        self.assertEqual(st['period'], {'start': '2026-11-18', 'end': '2026-12-17', 'how': 'download'})
        self.assertEqual(st['endBalance'], -46144)
        # no running balance: the opening is worked back from the balance at the end
        self.assertEqual(st['opening'], st['endBalance'] - sum(r['value'] for r in st['rows']))
        self.assertTrue(all(r['balance'] is None and r['fitid'] for r in st['rows']))

    def test_book_of_statements_and_downloads(self):
        book = make_book([read(p) for p in MAIN] + [read_download(CSV_SAMPLE), read_download(OFX_SAMPLE)])
        self.assertEqual(book['counts'], {'statements': 6, 'rows': 136, 'ok': 124, 'bad': 0, 'fixed': 0,
                                          'unchecked': 12, 'dups': 16, 'statementsToLook': 0})
        self.assertEqual(book['gaps'], [])
        kestrel, larkspur = book['accounts']
        self.assertEqual((kestrel['key'], kestrel['issuer'], kestrel['kind']), (KESTREL, 'Kestrel & Vale', 'current'))
        self.assertEqual([s['fileName'] for s in kestrel['statements']][-1], os.path.basename(CSV_SAMPLE))
        self.assertTrue(all(link['ok'] for link in kestrel['chain']))
        last = kestrel['chain'][-1]
        self.assertEqual((last['overlapDays'], last['atEndOfEarlier'], last['diff']), (15, True, 0))
        self.assertEqual(kestrel['dups'], 16)
        self.assertEqual(kestrel['end'], '2026-12-18')
        # the OFX has no account number, so it joins the card with the same ending
        self.assertEqual((larkspur['key'], larkspur['issuer']), (LARKSPUR, 'LARKSPUR'))
        ofx = larkspur['statements'][-1]
        self.assertEqual(ofx['source'], 'ofx')
        self.assertIn('Joined to LARKSPUR card ending 7392: the same card ending, 7392.', ofx['notes'])
        self.assertEqual([link['ok'] for link in larkspur['chain']], [True])
        self.assertEqual(len(export_rows(book, [KESTREL])), 82 + 39 - 16)
        self.assertEqual(len(export_rows(book)), 136)
        self.assertEqual(len(export_rows(book, [KESTREL], keep_duplicates=True)), 82 + 39)
        lines = to_csv(export_rows(book)).splitlines()
        self.assertEqual(len(lines), 137)

    def test_download_joins_by_its_payments(self):
        download = read_download(CSV_SAMPLE)
        download['account'] = {'kind': 'current', 'currency': 'GBP'}
        book = make_book([read(p) for p in MAIN] + [download])
        kestrel = next(a for a in book['accounts'] if a['key'] == KESTREL)
        self.assertEqual(len(kestrel['statements']), 4)
        self.assertEqual(kestrel['statements'][-1]['notes'][-1], 'Joined to Kestrel & Vale 09-01-26 \u20265926: 16 of '
                         'its payments are also on kestrel-vale-2026-11.pdf.')
        self.assertEqual(kestrel['dups'], 16)

    def test_download_on_its_own(self):
        st = made_up('month-first.qif')
        book = make_book([st])
        a = book['accounts'][0]
        self.assertEqual((a['key'], a['issuer']), ('download month-first.qif', 'Bank download'))


class MadeUpDownloadsTest(unittest.TestCase):
    def test_qif_with_month_first_dates(self):
        st = made_up('month-first.qif')
        self.assertEqual((st['source'], st['verdict']), ('qif', 'unchecked'))
        self.assertEqual([(r['date'], r['value']) for r in st['rows']],
                         [('2026-12-25', -1250), ('2027-01-03', 110000), ('2027-01-14', -320)])
        self.assertEqual(st['rows'][1]['desc'], 'WAGES REF 1')
        self.assertEqual(st['notes'][0], 'A QIF download, with dates written month first.')

    def test_semicolons_quotes_decimal_commas_and_a_total_line(self):
        st = made_up('semicolon.csv')
        self.assertEqual((st['source'], st['verdict']), ('csv', 'agrees'))
        self.assertEqual([r['value'] for r in st['rows']], [2850000, -1450000, -123456])
        self.assertEqual([r['desc'] for r in st['rows']][:2], ['Mzda; z\u00e1\u0159\u00ed', 'N\u00e1jem "byt"'])
        self.assertIn('1 line was left out because it has no date or amount (totals, notes or pending payments).',
                      st['notes'])

    def test_windows_1252_pound_sign(self):
        st = made_up('windows.csv')
        self.assertEqual([r['desc'] for r in st['rows']], ['Caf\u00e9 \u00a3 latte', 'Refund \u20ac travel'])
        self.assertEqual([r['value'] for r in st['rows']], [-350, 1200])

    def test_utf16_tsv_with_a_byte_order_mark(self):
        st = made_up('utf16.tsv')
        self.assertEqual((st['source'], st['verdict']), ('csv', 'agrees'))
        self.assertEqual([(r['value'], r['balance']) for r in st['rows']], [(-50000, 150000), (200000, 350000)])

    def test_no_date_or_amount_heading(self):
        st = made_up('no-headings.csv')
        self.assertEqual(st['problem'], 'no-table')
        self.assertIn('no heading row naming a date and an amount', st['message'])

    def test_bank_ofx(self):
        st = made_up('bank.ofx')
        self.assertEqual(st['account']['key'], KESTREL)
        self.assertEqual(st['account']['kind'], 'savings')
        self.assertEqual(st['period'], {'start': '2026-11-01', 'end': '2026-11-30', 'how': 'download'})
        self.assertEqual([(r['date'], r['value'], r['desc']) for r in st['rows']],
                         [('2026-11-03', -200, 'C'), ('2026-11-05', 1250, 'A & B x')])
        self.assertEqual(st['endBalance'], 11050)

    def test_damaged(self):
        st = read_data(b'\x00\x01\x02', units('broken.ofx'))
        self.assertIn(st['problem'], ('damaged', 'no-table'))


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-data-')
        self.folder = os.path.join(self.tmp, 'statements')
        os.makedirs(self.folder)
        for p in MAIN + [CSV_SAMPLE]:
            shutil.copy(p, self.folder)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def test_convert_folder_of_pdfs_and_a_download(self):
        out = self.path('rows.csv')
        r = run_cli('convert', self.folder, '-o', out)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('kestrel-vale-export-2026-11-16-to-12-18.csv: Account 09-01-26 \u20265926 (current account), '
                      '16 Nov 2026 to 18 Dec 2026. Every balance agrees (39 rows).', r.out)
        self.assertIn('Wrote %d rows to' % (101 + 39 - 16), r.out)
        with open(out, encoding='utf-8-sig', newline='') as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(len(rows), 1 + 101 + 39 - 16)
        # the output written into the folder is passed over next time
        shutil.copy(out, self.folder)
        r = run_cli('convert', self.folder, '-o', self.path('again.csv'))
        self.assertIn('rows.csv: skipped, a file this tool wrote.', r.out)
        self.assertIn('Wrote %d rows to' % (101 + 39 - 16), r.out)

    def test_check_counts_a_download_that_joins_up(self):
        shutil.copy(OFX_SAMPLE, self.folder)
        r = run_cli('check', self.folder)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('This download has no running balance, so its payments could not be checked one by one; its '
                      'balances join up with the account\u2019s statements, so it counts as agreeing.', r.out)
        self.assertIn('All 6 statements agree (1 download has no running balance of its own, but joins up with the '
                      'statements around it).', r.out)

    def test_check_a_download_on_its_own(self):
        p = self.path('month-first.qif')
        with open(p, 'wb') as fh:
            fh.write(FILES['month-first.qif'])
        r = run_cli('check', p)
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertIn('This download has no running balance, so its payments could not be checked one by one.', r.out)
        self.assertNotIn('counts as agreeing', r.out)

    def test_made_up_downloads(self):
        folder = self.path('made-up')
        os.makedirs(folder)
        write_all(folder)
        r = run_cli('check', folder)
        self.assertEqual(r.code, 1)
        self.assertIn('no-headings.csv\n  Not read: This spreadsheet has no heading row naming a date and an amount',
                      r.out)
        self.assertIn('semicolon.csv\n  Bank download (current account), 1 Sep 2026 to 5 Sep 2026\n  Every balance '
                      'agrees (3 rows)', r.out)
        self.assertNotIn('Traceback', r.out + r.err)

    def test_ledger_twice_and_december_after_november(self):
        ledger = self.path('ledger.csv')
        r = run_cli('ledger', self.folder, '--into', ledger)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('added %d rows, skipped 0.' % (101 + 39 - 16), r.out)
        r = run_cli('ledger', self.folder, '--into', ledger)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('added 0 rows', r.out)
        rows = self.ledger_rows(ledger)
        self.assertEqual(len(rows), 101 + 39 - 16)
        self.assert_runs_on(rows)

    def test_ledger_from_pdfs_then_a_download(self):
        ledger = self.path('ledger.csv')
        os.remove(os.path.join(self.folder, os.path.basename(CSV_SAMPLE)))
        r = run_cli('ledger', self.folder, '--into', ledger)
        self.assertIn('added 101 rows', r.out)
        shutil.copy(CSV_SAMPLE, self.folder)
        r = run_cli('ledger', self.folder, '--into', ledger)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('added 23 rows', r.out)
        r = run_cli('ledger', self.folder, '--into', ledger)
        self.assertIn('added 0 rows', r.out)
        rows = self.ledger_rows(ledger)
        self.assertEqual(len(rows), 101 + 39 - 16)
        self.assert_runs_on(rows)

    def ledger_rows(self, path):
        with open(path, encoding='utf-8-sig', newline='') as fh:
            return list(csv.DictReader(fh))

    def assert_runs_on(self, rows):
        """The Kestrel rows run in date order, December's after November's."""
        def iso(d):
            return d[6:] + d[3:5] + d[:2]
        kestrel = [iso(r['Date']) for r in rows if r['Account'].startswith('09-01-26')]
        self.assertEqual(kestrel, sorted(kestrel))
        self.assertEqual(kestrel[-1], '20261218')
        last_november = max(i for i, d in enumerate(kestrel) if d.startswith('202611'))
        first_december = min(i for i, d in enumerate(kestrel) if d.startswith('202612'))
        self.assertLess(last_november, first_december)

    def test_watch_picks_up_a_download(self):
        ledger = os.path.join(self.folder, 'ledger.csv')
        os.remove(os.path.join(self.folder, os.path.basename(CSV_SAMPLE)))
        r = run_cli('watch', self.folder, '--into', ledger, '--once')
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertEqual(len(self.ledger_rows(ledger)), 101)
        # the download arrives later and is read on its own: the payments it
        # shares with November's statement are recognised and left out
        shutil.copy(CSV_SAMPLE, self.folder)
        r = run_cli('watch', self.folder, '--into', ledger, '--once')
        self.assertEqual(r.code, 0, r.out + r.err)
        rows = self.ledger_rows(ledger)
        self.assertEqual(len(rows), 101 + 39 - 16)
        self.assert_runs_on(rows)
        r = run_cli('watch', self.folder, '--into', ledger, '--once')
        self.assertEqual(len(self.ledger_rows(ledger)), 101 + 39 - 16)

    def test_spreadsheets_are_asked_for_as_csv(self):
        book = self.path('transactions.xlsx')
        with zipfile.ZipFile(book, 'w') as z:
            z.writestr('xl/workbook.xml', '<workbook/>')
        r = run_cli('check', book)
        self.assertEqual(r.code, 1)
        self.assertIn('This is a spreadsheet workbook. If it is a download of transactions, save it as CSV', r.out)
        empty = self.path('empty')
        os.makedirs(empty)
        shutil.copy(book, empty)
        r = run_cli('check', empty)
        self.assertEqual(r.code, 2)
        self.assertIn('Spreadsheet workbooks are not read (transactions.xlsx): save them as CSV first.', r.err)

    def test_downloads_inside_a_zip(self):
        z = self.path('downloads.zip')
        with zipfile.ZipFile(z, 'w') as zf:
            zf.write(CSV_SAMPLE, 'exports/' + os.path.basename(CSV_SAMPLE))
            zf.write(OFX_SAMPLE, os.path.basename(OFX_SAMPLE))
        r = run_cli('check', z, sample('larkspur-card-2026-11'))
        self.assertIn('kestrel-vale-export-2026-11-16-to-12-18.csv\n  Account 09-01-26', r.out)
        self.assertIn('larkspur-card-recent.ofx\n  LARKSPUR card ending 7392', r.out)
        self.assertEqual(r.code, 0, r.out)
        self.assertIn('the same card ending, 7392.', r.out)

    def test_own_ofx_is_passed_over_in_a_folder(self):
        r = run_cli('convert', self.folder, '-o', os.path.join(self.folder, 'money'), '--format', 'ofx')
        self.assertEqual(r.code, 0, r.out + r.err)
        r = run_cli('check', self.folder)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertEqual(r.out.count('skipped, a file this tool wrote.'), 2)
        self.assertIn('All 5 statements agree.', r.out)

    def test_a_quiet_gap_is_not_counted(self):
        folder = self.path('quiet')
        os.makedirs(folder)
        shutil.copy(MAIN[0], folder)
        with open(os.path.join(folder, 'oct.csv'), 'w', encoding='utf-8') as fh:
            fh.write('Date,Description,Amount,Balance\n01/10/2026,PITCH RENT,-85.00,3435.64\n'
                     '31/10/2026,FEE,-6.50,3429.14\n')
        with open(os.path.join(folder, 'nov.csv'), 'w', encoding='utf-8') as fh:
            fh.write('Date;Description;Amount;Balance\n02.11.2026;CAFE;-3,20;3425,94\n')
        r = run_cli('check', folder, '--quiet')
        self.assertEqual(r.code, 0, r.out)
        self.assertIn('Note: Kestrel & Vale 09-01-26 \u20265926: no statement for 1 Nov 2026, but the balance carries '
                      'straight across, so nothing moved then (between oct.csv and nov.csv).', r.out)
        self.assertNotIn('Gap:', r.out)
        self.assertIn('All 3 statements agree.', r.out)
        page = self.path('quiet.html')
        run_cli('report', folder, '-o', page, '--quiet')
        with open(page, encoding='utf-8') as fh:
            html = fh.read()
        self.assertIn('but the balance carries straight across, so nothing moved then.', html)
        self.assertNotIn('Missing months', html)

    def test_card_download_with_no_totals_is_not_said_to_differ(self):
        page = self.path('card.html')
        run_cli('report', OFX_SAMPLE, '-o', page, '--quiet')
        with open(page, encoding='utf-8') as fh:
            html = fh.read()
        self.assertNotIn('statement totals differ', html)
        self.assertIn('not checked', html)

    def test_dump_and_report(self):
        r = run_cli('dump', CSV_SAMPLE)
        self.assertEqual(r.code, 0, r.err)
        st = json.loads(r.out)['statements'][0]
        self.assertEqual((st['verdict'], len(st['rows'])), ('agrees', 39))
        out = self.path('report.html')
        r = run_cli('report', self.folder, '-o', out)
        self.assertEqual(r.code, 0, r.out + r.err)
        with open(out, encoding='utf-8') as fh:
            self.assertIn('kestrel-vale-export-2026-11-16-to-12-18.csv', fh.read())


if __name__ == '__main__':
    unittest.main()
