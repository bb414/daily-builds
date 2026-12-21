"""Files that are not statements, or are broken: each must come back with a
plain message saying what is wrong, and never a traceback."""

import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from carried_forward.bytesutil import zip_files
from carried_forward.check import read_statement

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


if __name__ == '__main__':
    unittest.main()
