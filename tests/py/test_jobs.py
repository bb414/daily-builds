"""Big files and many files: the page callback, reading in several processes
with the same output as one, falling back to one process, and progress that
goes to standard error only (and not at all with --quiet)."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from carried_forward import sources
from carried_forward.check import read_statement
from carried_forward.progress import Progress
from carried_forward.sources import gather, processes_for, read_sources
from carried_forward.text import read_pdf

from .helpers import MAIN, ROOT, SAMPLES, YEAR, run_cli, sample

YEAR_NAME = os.path.basename(YEAR)
SOME = MAIN + [YEAR]  # more than three files, one of them more than ten pages


def year_bytes():
    with open(YEAR, 'rb') as fh:
        return fh.read()


class PageCallbackTest(unittest.TestCase):
    def test_called_once_per_page_in_order(self):
        calls = []
        st = read_statement(year_bytes(), YEAR_NAME, on_page=lambda n, of: calls.append((n, of)))
        self.assertEqual(calls, [(n, 12) for n in range(1, 13)])
        self.assertEqual(len(st['pages']), 12)
        calls = []
        read_pdf(year_bytes(), '', lambda n, of: calls.append((n, of)))
        self.assertEqual(calls, [(n, 12) for n in range(1, 13)])

    def test_short_statement_and_no_callback(self):
        calls = []
        with open(sample('kestrel-vale-2026-09'), 'rb') as fh:
            data = fh.read()
        read_statement(data, 'kestrel-vale-2026-09.pdf', on_page=lambda n, of: calls.append((n, of)))
        self.assertEqual([n for n, _ in calls], list(range(1, calls[0][1] + 1)))
        self.assertEqual(read_statement(data, 'kestrel-vale-2026-09.pdf')['verdict'], 'agrees')

    def test_year_long_statement(self):
        st = read_statement(year_bytes(), YEAR_NAME)
        self.assertEqual((st['problem'], st['verdict'], len(st['rows'])), (None, 'agrees', 332))
        self.assertEqual((st['period']['start'], st['period']['end']), ('2025-01-01', '2025-12-31'))


class ProcessesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-jobs-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def convert(self, name, *more):
        out = self.path(name)
        r = run_cli('convert', SAMPLES, '-o', out, '--quiet', *more)
        with open(out, 'rb') as fh:
            return r, fh.read()

    def test_convert_the_same_in_two_processes(self):
        one, csv_one = self.convert('one.csv', '--jobs', '1')
        two, csv_two = self.convert('two.csv', '--jobs', '2')
        self.assertEqual(csv_one, csv_two)
        self.assertEqual(one.code, two.code)
        self.assertEqual(one.out.replace('one.csv', 'X'), two.out.replace('two.csv', 'X'))
        self.assertIn('kestrel-vale-2025 (a whole year, 12 pages).pdf', one.out)
        every, csv_every = self.convert('every.csv', '--jobs', '0')
        self.assertEqual(csv_one, csv_every)

    def test_dump_the_same_in_two_processes(self):
        one = run_cli('dump', SAMPLES, '--book', '--quiet', '--jobs', '1')
        two = run_cli('dump', SAMPLES, '--book', '--quiet', '--jobs', '2')
        self.assertEqual(one.code, 0, one.err)
        self.assertEqual(one.out, two.out)
        files = [st['file'] for st in json.loads(one.out)['statements']]
        self.assertIn(YEAR_NAME, files)
        self.assertIn('kestrel-vale-export-2026-11-16-to-12-18.csv', files)

    def test_falls_back_to_one_process(self):
        g = gather(SOME)
        want = [st['id'] + st['verdict'] for st in read_sources(g.sources)]

        def cannot_start(*a, **k):
            raise OSError('no processes here')

        with mock.patch.object(sources, 'ProcessPoolExecutor', cannot_start):
            progress = Progress(quiet=True)
            got = read_sources(g.sources, jobs=2, progress=progress)
        self.assertEqual([st['id'] + st['verdict'] for st in got], want)
        self.assertEqual(progress.processes, 1)

        class StopsPartway:
            def __init__(self, max_workers):
                self.n = 0

            def submit(self, fn, job):
                self.n += 1
                f = mock.Mock()
                if self.n < 3:
                    f.result.return_value = fn(job)
                else:
                    f.result.side_effect = RuntimeError('a worker stopped')
                return f

            def shutdown(self, wait=True, cancel_futures=False):
                pass

        with mock.patch.object(sources, 'ProcessPoolExecutor', StopsPartway):
            got = read_sources(g.sources, jobs=2)
        self.assertEqual([st['id'] + st['verdict'] for st in got], want)

    def test_how_many_processes(self):
        g = gather(MAIN)
        self.assertEqual(processes_for(1, g.sources), 1)
        self.assertEqual(processes_for(8, g.sources), 4)
        self.assertEqual(processes_for(0, g.sources), min(os.cpu_count() or 1, 4))
        r = run_cli('check', *MAIN, '--jobs', '-1')
        self.assertEqual(r.code, 2)
        self.assertIn('--jobs', r.err)

    def test_command_line_in_processes(self):
        def run(*args):
            return subprocess.run([sys.executable, '-m', 'carried_forward', 'check', SAMPLES] + list(args), cwd=ROOT,
                                  capture_output=True, timeout=300)
        one = run('--jobs', '1')
        two = run('--jobs', '2')
        self.assertEqual(one.returncode, two.returncode)
        self.assertEqual(one.stdout, two.stdout)
        self.assertNotIn(b'Traceback', two.stderr)
        self.assertIn(b'reading 1 of ', two.stderr)
        self.assertIn(b' using 2 processes.', two.stderr)


class ProgressTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='cf-progress-')

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_many_files_on_stderr_only(self):
        out = os.path.join(self.tmp, 'rows.csv')
        r = run_cli('convert', SAMPLES, '-o', out)
        self.assertEqual(r.code, 0, r.err)
        lines = r.err.splitlines()
        self.assertTrue(lines[0].startswith('reading 1 of '), r.err)
        self.assertIn('reading 2 of ', r.err)
        self.assertRegex(lines[-1], r'^Read \d+ files in \d+\.\d seconds\.$')
        self.assertNotIn('reading ', r.out)
        self.assertNotIn('seconds', r.out)
        r = run_cli('dump', *SOME)
        self.assertIn('reading 1 of 5: ', r.err)
        self.assertIn('  page 12 of 12', r.err)
        json.loads(r.out)

    def test_one_big_file_page_by_page(self):
        r = run_cli('check', YEAR)
        self.assertEqual(r.code, 0, r.out + r.err)
        lines = r.err.splitlines()
        self.assertEqual(lines[0], 'reading 1 of 1: ' + YEAR_NAME)
        self.assertEqual(lines[1:13], ['  page %d of 12' % n for n in range(1, 13)])
        self.assertRegex(lines[13], r'^Read 1 file in \d+\.\d seconds\.$')
        self.assertEqual(len(lines), 14)
        self.assertNotIn('page 1 of 12', r.out)
        self.assertIn('Every balance agrees (332 rows)', r.out)

    def test_few_small_files_say_only_how_long(self):
        r = run_cli('check', *MAIN[:3])
        self.assertRegex(r.err, r'^Read 3 files in \d+\.\d seconds\.\n$')
        r = run_cli('ledger', *MAIN[:3], '--into', os.path.join(self.tmp, 'ledger.csv'))
        self.assertEqual(r.err, '')

    def test_quiet(self):
        for args in (['check'] + SOME, ['check', YEAR], ['dump'] + SOME,
                     ['convert'] + SOME + ['-o', os.path.join(self.tmp, 'q.csv')],
                     ['report'] + SOME + ['-o', os.path.join(self.tmp, 'q.html')],
                     ['split'] + SOME + ['--by', 'month', '-o', os.path.join(self.tmp, 'months')],
                     ['ledger'] + SOME + ['--into', os.path.join(self.tmp, 'ledger.csv')]):
            with self.subTest(command=args[0]):
                r = run_cli(*(args + ['--quiet']))
                self.assertEqual(r.err, '')
                self.assertTrue(r.out)

    def test_page_count_in_place_on_a_terminal(self):
        class Terminal(io.StringIO):
            def isatty(self):
                return True

        screen = Terminal()
        p = Progress(stream=screen)
        p.start(1)
        p.file(1, 1, 'big.pdf')
        for n in range(1, 13):
            p.page(n, 12)
        p.finish()
        self.assertEqual(screen.getvalue(), 'reading 1 of 1: big.pdf\n'
                         + ''.join('\r  page %d of 12' % n for n in range(1, 13)) + '\n')
        p = Progress(stream=screen, quiet=True)
        p.file(1, 9, 'a.pdf')
        p.page(1, 50)
        p.took()
        self.assertEqual(screen.getvalue().count('a.pdf'), 0)


if __name__ == '__main__':
    unittest.main()
