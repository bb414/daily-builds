"""The companion must read every sample exactly as the browser app does: the
same rows, dates, pence, balances, checks, verdicts, notes and exports. This
runs the app's own model (node tests/js/dump.js) and compares its JSON with
the companion's, character for character."""

import os
import shutil
import subprocess
import unittest

from carried_forward.dump import dump

from .helpers import MAIN, ODD, ROOT, read

NODE = shutil.which('node')


def js_dump(files, book=False):
    args = [NODE, os.path.join('tests', 'js', 'dump.js')] + (['--book'] if book else []) + files
    done = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=300)
    if done.returncode != 0:
        raise AssertionError('node tests/js/dump.js failed: ' + done.stderr.decode('utf-8', 'replace'))
    return done.stdout.decode('utf-8')


def py_dump(files, book=False):
    return dump([read(f) for f in files], book)


@unittest.skipIf(NODE is None, 'node is not installed, so the browser app model cannot be run to compare against')
class AgreementTest(unittest.TestCase):
    maxDiff = None

    def compare(self, files, book=False):
        want = js_dump(files, book)
        got = py_dump(files, book)
        if got != want:
            import difflib
            diff = '\n'.join(list(difflib.unified_diff(want.splitlines(), got.splitlines(), 'browser app', 'companion',
                                                       lineterm='', n=2))[:80])
            self.fail('The companion reads %s differently from the browser app:\n%s'
                      % (', '.join(os.path.basename(f) for f in files), diff))

    def test_each_sample(self):
        for f in MAIN + ODD:
            with self.subTest(sample=os.path.basename(f)):
                self.compare([f])

    def test_book_of_main_samples(self):
        self.compare(MAIN, book=True)

    def test_samples_were_found(self):
        self.assertEqual(len(MAIN), 4)
        self.assertEqual(len(ODD), 11)


if __name__ == '__main__':
    unittest.main()
