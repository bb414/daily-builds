"""Every command of the command line, run on the samples in temporary folders."""

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from .helpers import AWKWARD, MAIN, ROOT, SAMPLES, run_cli, sample


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-test-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    # -- convert

    def test_convert_plain_csv(self):
        out = self.path('rows.csv')
        r = run_cli('convert', *MAIN, '-o', out)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('Wrote 101 rows to', r.out)
        self.assertIn('kestrel-vale-2026-09.pdf: Kestrel & Vale 09-01-26 \u20265926 (current account), 1 Sep 2026 to '
                      '30 Sep 2026. Every balance agrees (24 rows).', r.out)
        with open(out, encoding='utf-8-sig', newline='') as fh:
            rows = list(csv.reader(fh))
        self.assertEqual(rows[0][:3], ['Date', 'Type', 'Description'])
        self.assertEqual(len(rows), 102)

    def test_convert_dates_and_layouts(self):
        out = self.path('xero')
        r = run_cli('convert', SAMPLES, '-o', out, '--format', 'xero', '--from', '2026-10-01', '--to', '2026-10-31')
        self.assertEqual(r.code, 0, r.err)
        # one file for each account, as Xero imports one bank account at a time
        names = sorted(os.listdir(out))
        self.assertGreater(len(names), 1)
        self.assertTrue(all(n.endswith('-oct-2026-xero.csv') for n in names), names)
        for n in names:
            with open(os.path.join(out, n), encoding='utf-8') as fh:
                lines = fh.read().splitlines()
            self.assertEqual(lines[0], '*Date,*Amount,Payee,Description,Reference')
            self.assertTrue(all(l.split(',')[0].endswith('/10/2026') for l in lines[1:]))
        r = run_cli('convert', SAMPLES, '-o', self.path('xero.csv'), '--format', 'xero', '--quiet')
        self.assertEqual(r.code, 2)
        self.assertIn('looks like a file name, but there are', r.err)
        self.assertFalse(os.path.exists(self.path('xero.csv')))
        # with one account, one file as before
        r = run_cli('convert', sample('kestrel-vale-2026-09'), '-o', self.path('one.csv'), '--format', 'quickbooks')
        self.assertEqual(r.code, 0, r.err)
        with open(self.path('one.csv'), encoding='utf-8') as fh:
            self.assertEqual(fh.readline().rstrip('\n'), 'Date,Description,Amount')
        r = run_cli('convert', *MAIN, '-o', self.path('iso.csv'), '--iso-dates', '--tax-year', '2026')
        self.assertEqual(r.code, 0, r.err)
        with open(self.path('iso.csv'), encoding='utf-8-sig') as fh:
            self.assertTrue(fh.read().splitlines()[1].startswith('2026-09-01,'))

    def test_convert_xlsx_from_extension(self):
        out = self.path('book.xlsx')
        r = run_cli('convert', *MAIN, '-o', out)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('xl/worksheets/sheet1.xml', zipfile.ZipFile(out).namelist())

    def test_convert_ofx_and_qif_one_file_per_account(self):
        r = run_cli('convert', *MAIN, '-o', self.path('ofx'), '--format', 'ofx')
        self.assertEqual(r.code, 0, r.err)
        self.assertEqual(sorted(os.listdir(self.path('ofx'))),
                         ['kestrel-and-vale-09-01-26-5926-sep-2026-to-nov-2026.ofx',
                          'larkspur-card-ending-7392-oct-2026-to-nov-2026.ofx'])
        r = run_cli('convert', sample('larkspur'), '-o', self.path('card.qif'), '--format', 'qif')
        self.assertEqual(r.code, 0, r.err)
        with open(self.path('card.qif'), encoding='utf-8', newline='') as fh:
            self.assertTrue(fh.read().startswith('!Type:CCard\r\n'))
        with open(self.path('a-file'), 'w') as fh:
            fh.write('x')
        r = run_cli('convert', *MAIN, '-o', self.path('a-file'), '--format', 'qif')
        self.assertEqual(r.code, 2)
        self.assertIn('need a folder', r.err)

    def test_convert_usage_errors(self):
        self.assertEqual(run_cli('convert', *MAIN, '-o', self.path('x.csv'), '--from', '2026-13-01').code, 2)
        self.assertEqual(run_cli('convert', *MAIN, '-o', self.path('x.csv'), '--tax-year', '2026',
                                 '--from', '2026-01-01').code, 2)
        r = run_cli('convert', self.path('nowhere.pdf'), '-o', self.path('x.csv'))
        self.assertEqual(r.code, 2)
        self.assertIn('No such file or folder', r.err)
        self.assertEqual(run_cli('convert', *MAIN).code, 2)
        self.assertEqual(run_cli().code, 2)

    def test_convert_password(self):
        locked = self.path('saver.pdf')
        shutil.copy(sample('northgate'), locked)
        r = run_cli('convert', locked, '-o', self.path('x.csv'))
        self.assertEqual(r.code, 1)
        self.assertIn('This statement is locked with a password.', r.out)
        r = run_cli('convert', locked, '-o', self.path('x.csv'), '--password', 'fudge')
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('Wrote 16 rows', r.out)

    # -- check

    def test_check_exit_codes(self):
        r = run_cli('check', *MAIN)
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('All 4 statements agree.', r.out)
        r = run_cli('check', AWKWARD)
        self.assertEqual(r.code, 1)
        self.assertIn('Part of the statement is missing; what is here agrees', r.out)
        self.assertIn('Not read: Every page is a picture of a statement', r.out)
        r = run_cli('check', sample('kestrel-vale-2026-09'), sample('kestrel-vale-2026-11'))
        self.assertEqual(r.code, 1)
        self.assertIn('Gap: Kestrel & Vale 09-01-26 \u20265926: no statement for 1 Oct 2026 to 31 Oct 2026', r.out)
        self.assertIn('Does not carry over:', r.out)
        self.assertEqual(run_cli('check', self.path('missing')).code, 2)

    def test_check_json_is_the_dump(self):
        r = run_cli('check', '--json', sample('kestrel-vale-2026-10'))
        self.assertEqual(r.code, 0)
        data = json.loads(r.out)
        self.assertEqual(data['statements'][0]['verdict'], 'agrees')

    # -- ledger and watch

    def read_ledger(self, path):
        with open(path, encoding='utf-8-sig', newline='') as fh:
            return list(csv.reader(fh))

    def test_ledger_twice_adds_nothing_the_second_time(self):
        led = self.path('ledger.csv')
        r = run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', led)
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('added 24 rows, skipped 0.', r.out)
        r = run_cli('ledger', *MAIN, '--into', led)
        self.assertIn('added 77 rows, skipped 24 (24 already there).', r.out)
        r = run_cli('ledger', *MAIN, '--into', led)
        self.assertIn('added 0 rows, skipped 101 (101 already there).', r.out)
        rows = self.read_ledger(led)
        self.assertEqual(rows[0][-1], 'Row ID')
        self.assertEqual(len(rows), 102)
        self.assertEqual(len({r[-1] for r in rows[1:]}), 101)

    def test_ledger_skips_a_payment_from_an_overlapping_copy(self):
        led = self.path('ledger.csv')
        run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', led)
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            data = fh.read()
        copy = self.path('again.pdf')
        with open(copy, 'wb') as fh:
            fh.write(data + b'\n% downloaded again\n')
        r = run_cli('ledger', copy, '--into', led)
        self.assertIn('added 0 rows, skipped 24 (24 also on an overlapping statement already in it).', r.out)

    def test_ledger_refuses_a_file_it_did_not_make(self):
        other = self.path('other.csv')
        with open(other, 'w') as fh:
            fh.write('Date,Amount\n01/01/2026,1.00\n')
        r = run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', other)
        self.assertEqual(r.code, 2)
        self.assertIn('no Row ID column', r.err)

    def test_watch_once(self):
        inbox = self.path('inbox')
        os.makedirs(os.path.join(inbox, 'deeper'))
        shutil.copy(sample('kestrel-vale-2026-09'), inbox)
        led = self.path('ledger.csv')
        r = run_cli('watch', inbox, '--into', led, '--once')
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('read 1 statement: added 24 rows', r.out)
        r = run_cli('watch', inbox, '--into', led, '--once')
        self.assertIn('Nothing new in', r.out)
        shutil.copy(sample('kestrel-vale-2026-10'), os.path.join(inbox, 'deeper'))
        r = run_cli('watch', inbox, '--into', led, '--once')
        self.assertIn('read 1 statement: added 28 rows', r.out)
        self.assertEqual(len(self.read_ledger(led)), 53)
        with open(led + '.watch.json', encoding='utf-8') as fh:
            seen = json.load(fh)['files']
        self.assertEqual(sorted(seen), ['deeper' + os.sep + 'kestrel-vale-2026-10.pdf', 'kestrel-vale-2026-09.pdf'])
        self.assertEqual(run_cli('watch', self.path('none'), '--into', led, '--once').code, 2)

    # -- split, report, dump

    def test_split_by_tax_year(self):
        out = self.path('years')
        r = run_cli('split', SAMPLES, '--by', 'tax-year', '-o', out)
        self.assertEqual(r.code, 0, r.err)
        names = sorted(os.listdir(out), key=lambda n: n[-11:])
        # the year-long 2025 statement starts in the tax year 2024-25
        self.assertEqual(len(names), 3)
        self.assertRegex(names[0], r'^kestrel-and-vale-09-01-26-5926-tax-year-2024-25\.csv$')
        self.assertRegex(names[1], r'^\d+-accounts-tax-year-2025-26\.csv$')
        self.assertRegex(names[2], r'^\d+-accounts-tax-year-2026-27\.csv$')
        with open(os.path.join(out, names[1]), encoding='utf-8-sig') as fh:
            dates = [l.split(',')[0] for l in fh.read().splitlines()[1:]]
        self.assertTrue(all('20250406' <= d[6:] + d[3:5] + d[:2] <= '20260405' for d in dates))

    def test_split_by_month_as_qif(self):
        out = self.path('months')
        r = run_cli('split', *MAIN, '--by', 'month', '-o', out, '--format', 'qif')
        self.assertEqual(r.code, 0, r.err)
        self.assertIn('kestrel-and-vale-09-01-26-5926-2026-09.qif', os.listdir(out))
        self.assertIn('larkspur-card-ending-7392-2026-10.qif', os.listdir(out))

    def test_split_to_an_import_layout_gives_one_file_per_account(self):
        out = self.path('ynab')
        r = run_cli('split', *MAIN, '--by', 'month', '-o', out, '--format', 'ynab', '--quiet')
        self.assertEqual(r.code, 0, r.err)
        names = sorted(os.listdir(out))
        self.assertIn('kestrel-and-vale-09-01-26-5926-2026-11-ynab.csv', names)
        self.assertIn('larkspur-card-ending-7392-2026-11-ynab.csv', names)
        self.assertFalse([n for n in names if 'accounts' in n])

    def test_password_from_the_file_name_is_called_that(self):
        locked = sample('northgate')
        r = run_cli('check', locked, '--quiet')
        self.assertIn('Note: Opened with the password in its file name.', r.out)
        self.assertNotIn('password you gave', r.out)
        r = run_cli('check', locked, '--password', 'fudge', '--quiet')
        self.assertIn('Note: Opened with the password you gave.', r.out)
        # the dump keeps the model's own note, as tests/js/dump.js prints it
        r = run_cli('dump', locked, '--quiet')
        self.assertIn('"Opened with the password you gave."', r.out)

    def test_report(self):
        out = self.path('report.html')
        r = run_cli('report', SAMPLES, '-o', out)
        self.assertEqual(r.code, 0, r.err)
        with open(out, encoding='utf-8') as fh:
            page = fh.read()
        self.assertTrue(page.startswith('<!doctype html>'))
        for p in MAIN + [os.path.join(AWKWARD, n) for n in os.listdir(AWKWARD) if n.endswith('.pdf')]:
            name = os.path.basename(p).replace('&', '&amp;')
            self.assertIn(name, page)
        self.assertIn('Statement check report', page)
        self.assertNotIn('http://', page.replace('http://www.w3.org', ''))
        self.assertNotIn('<script', page)
        self.assertNotIn(chr(0x2014), page)

    def test_dump(self):
        r = run_cli('dump', '--book', *MAIN)
        self.assertEqual(r.code, 0, r.err)
        data = json.loads(r.out)
        self.assertEqual(len(data['statements']), 4)
        self.assertEqual(data['exports']['name'], '2-accounts-sep-2026-to-nov-2026.csv')
        self.assertTrue(r.out.endswith('}\n'))


class ModuleTest(unittest.TestCase):
    def test_runs_as_a_module(self):
        done = subprocess.run([sys.executable, '-m', 'carried_forward', 'check', sample('kestrel-vale-2026-11')],
                              cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn('The statement agrees.', done.stdout.decode('utf-8'))
        done = subprocess.run([sys.executable, '-m', 'carried_forward', '--help'], cwd=ROOT, capture_output=True,
                              timeout=60)
        self.assertEqual(done.returncode, 0)
        self.assertIn(b'password', subprocess.run([sys.executable, '-m', 'carried_forward', 'convert', '--help'],
                                                  cwd=ROOT, capture_output=True, timeout=60).stdout)


if __name__ == '__main__':
    unittest.main()
