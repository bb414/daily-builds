"""Files that are not statements, or are broken: each must come back with a
plain message saying what is wrong, and never a traceback."""

import datetime
import io
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile

from carried_forward.bytesutil import utf8_decode, zip_files
from carried_forward.check import read_statement
from carried_forward.data import parse_delimited, read_data

from .helpers import ROOT, run_cli, sample

GARBAGE = bytes(random.Random(7).randrange(256) for _ in range(5000))


class MalformedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-bad-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, name, data):
        p = os.path.join(self.tmp, name)
        with open(p, 'wb') as fh:
            fh.write(data)
        return p

    def check_message(self, path, words):
        r = run_cli('check', path)
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertIn(words, r.out)
        self.assertNotIn('Traceback', r.out + r.err)
        return r

    def test_empty_file(self):
        self.check_message(self.write('empty.pdf', b''), 'The file is empty (0 bytes), so there is nothing to read.')
        st = read_statement(b'', 'empty.pdf')
        self.assertEqual((st['problem'], st['message']), ('not-pdf', 'This is not a PDF file.'))

    def test_random_bytes(self):
        self.check_message(self.write('noise.pdf', GARBAGE),
                           'This is not a PDF, so it cannot be read as a statement.')
        self.check_message(self.write('photo.jpg', GARBAGE), 'This is a photo or picture, not a PDF.')

    def test_pdf_header_then_garbage(self):
        data = b'%PDF-1.7\n' + GARBAGE.replace(b'obj', b'xxx').replace(b'trailer', b'xxxxxxx')
        self.check_message(self.write('header.pdf', data),
                           'The file is too damaged to read: no part of it could be found.')
        st = read_statement(data, 'header.pdf')
        self.assertEqual(st['problem'], 'damaged')

    def test_pdf_with_objects_but_no_pages(self):
        data = b'%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n'
        self.check_message(self.write('nopages.pdf', data),
                           'No pages could be found in this file: it is too damaged to read.')

    def test_zip_with_no_pdfs(self):
        data = zip_files([{'name': 'readme.txt', 'data': 'hello'}, {'name': 'notes/list.doc', 'data': 'a,b'}])
        self.check_message(self.write('download.zip', data),
                           'There are no statements (PDFs or bank downloads) in this zip.')
        data = zip_files([{'name': 'readme.txt', 'data': 'hello'}, {'name': 'notes/list.csv', 'data': 'a,b'}])
        self.check_message(self.write('table.zip', data),
                           'Not read: This spreadsheet has no heading row naming a date and an amount')
        self.check_message(self.write('nothing.zip', zip_files([])),
                           'This zip has no files in it that could be unpacked.')

    def test_zip_holding_a_broken_pdf_and_a_good_one(self):
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            good = fh.read()
        p = os.path.join(self.tmp, 'mixed.zip')
        with zipfile.ZipFile(p, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('good.pdf', good)
            z.writestr('bad.pdf', b'%PDF-1.4\nnothing here')
        r = self.check_message(p, 'good.pdf')
        self.assertIn('bad.pdf', r.out)
        self.assertIn('Every balance agrees (24 rows)', r.out)

    def test_cut_short_zip(self):
        with open(os.path.join(ROOT, 'samples', 'awkward', 'statements-download.zip'), 'rb') as fh:
            data = fh.read()
        p = self.write('cut.zip', data[:len(data) // 3])
        r = run_cli('check', p)
        self.assertIn(r.code, (0, 1))
        self.assertNotIn('Traceback', r.out + r.err)
        self.assertIn('kestrel-vale-2026-09.pdf', r.out)

    def test_damaged_copies_of_every_sample_never_raise(self):
        rnd = random.Random(2026)
        paths = [sample(n) for n in ('kestrel-vale-2026-09', 'larkspur', 'pennyroyal', 'kestrel-vale-2026-08',
                                     'council-letter')]
        for p in paths:
            with open(p, 'rb') as fh:
                data = fh.read()
            for k in range(8):
                d = bytearray(data)
                if k % 2:
                    d = d[:rnd.randint(1, len(d))]
                else:
                    for _ in range(rnd.randint(1, 30)):
                        d[rnd.randrange(len(d))] = rnd.randrange(256)
                with self.subTest(sample=os.path.basename(p), copy=k):
                    st = read_statement(bytes(d), 'copy.pdf')
                    self.assertIn(st['verdict'], ('agrees', 'fixed', 'mismatch', 'incomplete', 'unchecked', 'problem'))
                    if st['problem']:
                        self.assertTrue(st['message'])

    def test_no_traceback_from_the_command_line(self):
        bad = self.write('noise.pdf', GARBAGE)
        done = subprocess.run([sys.executable, '-m', 'carried_forward', 'check', bad, self.write('empty.pdf', b'')],
                              cwd=ROOT, capture_output=True, timeout=120)
        self.assertEqual(done.returncode, 1)
        self.assertNotIn(b'Traceback', done.stdout + done.stderr)
        self.assertIn(b'This is not a PDF', done.stdout)



def big_csv(n):
    """A download of n rows whose balances all agree."""
    lines = ['Date,Description,Amount,Balance']
    bal = 0
    for i in range(n):
        v = 25000 if i % 7 == 0 else -((i * 37) % 4000) - 1
        bal += v
        day = datetime.date(2024, 1, 1) + datetime.timedelta(days=i // 7)
        lines.append('%s,PAYMENT %d,%.2f,%.2f' % (day.isoformat(), i, v / 100, bal / 100))
    return '\n'.join(lines).encode('ascii')


class CommandsTest(unittest.TestCase):
    """Every command given empty, missing, mislabelled, very large and
    unwritable things: a plain message, a sensible exit code, no traceback."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-cmd-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, data):
        p = self.path(name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(data)
        return p

    def run_each(self, paths, want_code, *words):
        """Runs every command that reads statements on paths; each must give
        want_code (a number, or a dict by command) and say all of words (dump
        excepted, as it hands files named directly to the reader as they are,
        as tests/js/dump.js does)."""
        commands = {
            'check': [], 'dump': [], 'convert': ['-o', self.path('out', 'rows.csv')],
            'split': ['--by', 'month', '-o', self.path('out', 'split')], 'report': ['-o', self.path('out', 'r.html')],
            'ledger': ['--into', self.path('out', 'ledger.csv')],
        }
        for cmd, more in commands.items():
            with self.subTest(command=cmd):
                r = run_cli(cmd, *paths, *more, '--quiet')
                code = want_code.get(cmd) if isinstance(want_code, dict) else want_code
                self.assertEqual(r.code, code, r.out + r.err)
                self.assertNotIn('Traceback', r.out + r.err)
                for w in words if cmd != 'dump' or r.code == 2 else ():
                    self.assertIn(w, r.out + r.err)

    def test_empty_folder_and_missing_path(self):
        os.makedirs(self.path('empty'))
        self.run_each([self.path('empty')], 2, 'No statements (PDFs or bank downloads) or zips were found in')
        self.run_each([self.path('nowhere')], 2, 'No such file or folder: ')
        r = run_cli('watch', self.path('nowhere'), '--into', self.path('ledger.csv'), '--once')
        self.assertEqual((r.code, r.err.strip().endswith('is not a folder.')), (2, True), r.err)
        r = run_cli('layouts', self.path('nowhere.json'))
        self.assertEqual(r.code, 2)
        self.assertIn('could not be opened: no such file or directory.', r.err)
        r = run_cli('convert', '--work', self.path('nowhere.json'), '-o', self.path('rows.csv'))
        self.assertEqual(r.code, 2)
        self.assertNotIn('Traceback', r.out + r.err)

    def test_folder_of_things_that_are_not_statements(self):
        self.write('junk/notes.txt', b'hello')
        self.write('junk/photo.jpg', b'\xff\xd8\xff')
        self.write('junk/book.xlsx', b'PK\x03\x04')
        self.run_each([self.path('junk')], 2, 'Other files there were passed over (notes.txt, photo.jpg).',
                      'Spreadsheet workbooks are not read (book.xlsx): save them as CSV first.')
        self.write('own/rows.csv', b'\xef\xbb\xbfDate,Description,Amount\r\n01/09/2026,A,1.00\r\n')
        r = run_cli('check', self.path('own'))
        self.assertEqual(r.code, 2)
        self.assertIn('Left out: rows.csv (a file this tool wrote).', r.err)

    def test_zero_byte_csv(self):
        p = self.write('zero.csv', b'')
        self.run_each([p], {'check': 1, 'dump': 0, 'convert': 1, 'split': 1, 'report': 0, 'ledger': 1},
                      'The file is empty (0 bytes)')

    def test_pdf_named_csv_and_csv_named_pdf(self):
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            p = self.write('really-a-pdf.csv', fh.read())
        r = run_cli('check', p, '--quiet')
        self.assertEqual(r.code, 0, r.out)
        self.assertIn('Every balance agrees (24 rows)', r.out)
        p = self.write('really-a-csv.pdf', b'Date,Amount\n01/01/2026,1.00\n')
        r = run_cli('check', p, '--quiet')
        self.assertEqual(r.code, 1)
        self.assertIn('This is not a PDF, so it cannot be read as a statement.', r.out)

    def test_downloads_with_no_payments(self):
        for name, data in (('header-only.csv', b'Date,Amount\n'), ('empty.qif', b'!Type:Bank\n'),
                           ('empty.ofx', b'OFXHEADER:100\n<OFX><BANKTRANLIST></BANKTRANLIST></OFX>\n'),
                           ('bom-only.csv', b'\xef\xbb\xbf'), ('nonsense.csv', b'Date,Amount\nnot a date,abc\n')):
            with self.subTest(file=name):
                r = run_cli('check', self.write(name, data), '--quiet')
                self.assertEqual(r.code, 1)
                self.assertIn('Not read: ', r.out)
                self.assertNotIn('Traceback', r.out + r.err)

    def test_five_thousand_row_download(self):
        p = self.write('big.csv', big_csv(5000))
        started = time.monotonic()
        r = run_cli('convert', p, '-o', self.path('big-rows.csv'), '--quiet')
        self.assertEqual(r.code, 0, r.out + r.err)
        self.assertIn('Every balance agrees (5000 rows).', r.out)
        self.assertIn('Wrote 5000 rows to', r.out)
        self.assertLess(time.monotonic() - started, 20)

    def test_huge_one_line_download_is_read_quickly(self):
        started = time.monotonic()
        st = read_data(b'0' * (20 * 1024 * 1024), 'huge.csv')
        self.assertEqual(st['problem'], 'no-table')
        self.assertLess(time.monotonic() - started, 20)

    def test_zips_with_thousands_of_entries(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for i in range(5000):
                z.writestr('f%05d.txt' % i, 'x')
        r = run_cli('check', self.write('many.zip', buf.getvalue()), '--quiet')
        self.assertEqual(r.code, 1)
        self.assertIn('There are no statements (PDFs or bank downloads) in this zip.', r.out)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            for i in range(1000):
                z.writestr('p%04d.pdf' % i, '%PDF-1.4\n' + 'x' * i)
                z.writestr('d%04d.csv' % i, 'Date,Amount\n01/01/2026,%d.00\n' % i)
        started = time.monotonic()
        r = run_cli('check', self.write('tiny.zip', buf.getvalue()), '--quiet')
        self.assertEqual(r.code, 1)
        self.assertIn('2000 of 2000 statements need a look', r.out)
        self.assertNotIn('Traceback', r.out + r.err)
        self.assertLess(time.monotonic() - started, 60)

    def test_zip_inside_too_many_zips(self):
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            inner = fh.read()
        for depth in range(5):
            inner = zip_files([{'name': 'level%d.%s' % (depth, 'pdf' if depth == 0 else 'zip'), 'data': inner}])
        r = run_cli('check', self.write('deep.zip', inner), '--quiet')
        self.assertEqual(r.code, 1)
        self.assertIn('This zip is inside three other zips', r.out)

    def test_outputs_that_cannot_be_written(self):
        blocker = self.write('a-file', b'x')
        one = sample('kestrel-vale-2026-09')
        for cmd, more in (('convert', ['-o', os.path.join(blocker, 'rows.csv')]),
                          ('convert', ['-o', os.path.join(blocker, 'ofx'), '--format', 'ofx']),
                          ('report', ['-o', os.path.join(blocker, 'r.html')]),
                          ('ledger', ['--into', os.path.join(blocker, 'ledger.csv')])):
            with self.subTest(command=cmd, more=more):
                r = run_cli(cmd, one, *more, '--quiet')
                self.assertEqual(r.code, 1, r.out + r.err)
                self.assertIn('Could not write %s' % os.path.join(blocker, ''), r.err)
                self.assertIn('%s is a file, not a folder.' % blocker, r.err)
        r = run_cli('split', one, '--by', 'month', '-o', blocker, '--quiet')
        self.assertEqual(r.code, 2)
        self.assertIn('is a file, but split writes several files', r.err)
        os.makedirs(self.path('watched'))
        shutil.copy(one, self.path('watched'))
        r = run_cli('watch', self.path('watched'), '--into', os.path.join(blocker, 'ledger.csv'), '--once')
        self.assertEqual(r.code, 1, r.out + r.err)
        self.assertIn('is a file, not a folder.', r.err)

    def test_ledger_that_is_a_folder_or_not_a_csv(self):
        os.makedirs(self.path('folder'))
        r = run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', self.path('folder'), '--quiet')
        self.assertEqual(r.code, 2)
        self.assertIn('is a folder; give the ledger a file name, such as', r.err)
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            p = self.write('ledger.csv', fh.read())
        r = run_cli('ledger', sample('kestrel-vale-2026-09'), '--into', p, '--quiet')
        self.assertEqual(r.code, 2)
        self.assertIn('is not a ledger made by this tool: it is not a CSV file.', r.err)
        r = run_cli('layouts', self.path('folder'))
        self.assertEqual(r.code, 2)
        self.assertIn('is a folder; give the work file itself', r.err)

    def test_one_statement_is_spoken_of_as_one(self):
        r = run_cli('check', sample('kestrel-vale-2026-09'), '--quiet')
        self.assertEqual(r.out.splitlines()[-1], 'The statement agrees.')

    def test_page_map_advice_points_at_the_browser_app(self):
        r = run_cli('check', sample('council-letter'), '--quiet')
        self.assertIn('give the work file here with --work.', r.out)


class TextTest(unittest.TestCase):
    def test_well_formed_and_broken_utf8_read_as_the_app_reads_them(self):
        self.assertEqual(utf8_decode('caf\u00e9 \U0001f600'.encode('utf-8')), 'caf\u00e9 \ud83d\ude00')
        # the app's decoder lets an encoded surrogate and an overlong zero through
        self.assertEqual(utf8_decode(b'\xed\xa0\x80'), '\ud800')
        self.assertEqual(utf8_decode(b'\xc0\x80'), '\x00')
        self.assertEqual(utf8_decode(b'a\xffb\xe2\x82'), 'a\ufffdb\ufffd')

    def test_quotes_inside_and_around_cells(self):
        self.assertEqual(parse_delimited('a"b,"c""d", "e,f"\r\n\r\nx,"unclosed\n'),
                         ([['a"b', 'c"d', 'e,f'], ['x', 'unclosed\n']], ','))


if __name__ == '__main__':
    unittest.main()
