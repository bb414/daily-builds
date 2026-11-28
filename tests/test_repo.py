"""Checks on the repository itself: the built app is current, the samples are reproducible, and no file has an em dash
(U+2014) or mentions the tools used to make it."""

import os
import subprocess
import sys
import tempfile
import unittest

import helpers as h

FORBIDDEN = ['\u2014', 'Cl' + 'aude', 'Anth' + 'ropic']
SKIP = ('.png', '.woff2')


def tracked_files():
    try:
        out = subprocess.run(['git', 'ls-files'], cwd=h.ROOT, capture_output=True, encoding='utf-8', check=True).stdout.split('\n')
        files = [f for f in out if f]
        if files:
            return files
    except (OSError, subprocess.CalledProcessError):
        pass
    found = []
    for d, dirs, names in os.walk(h.ROOT):
        dirs[:] = [x for x in dirs if x not in ('.git', '__pycache__')]
        for n in names:
            found.append(os.path.relpath(os.path.join(d, n), h.ROOT))
    return found


class RepoTest(unittest.TestCase):
    def test_no_em_dashes_or_tool_names(self):
        for rel in tracked_files():
            if rel.endswith(SKIP):
                continue
            path = os.path.join(h.ROOT, rel)
            if not os.path.isfile(path):
                continue
            with open(path, encoding='utf-8', errors='replace') as fh:
                text = fh.read()
            for word in FORBIDDEN:
                self.assertNotIn(word, text, '%s contains %r' % (rel, word))

    def test_sources_are_ascii(self):
        for rel in tracked_files():
            if rel.endswith(('.js', '.py')) and not rel.startswith('app/'):
                with open(os.path.join(h.ROOT, rel), encoding='utf-8') as fh:
                    text = fh.read()
                odd = sorted(set(c for c in text if ord(c) > 127))
                self.assertEqual(odd, [], '%s has non-ASCII characters: %r' % (rel, odd))

    def test_built_app_is_current(self):
        proc = subprocess.run([sys.executable, os.path.join(h.ROOT, 'tools', 'build_app.py'), '--check'], capture_output=True, encoding='utf-8')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_app_has_no_external_references(self):
        with open(os.path.join(h.ROOT, 'app', 'index.html'), encoding='utf-8') as fh:
            page = fh.read()
        for bad in ('<script src', '<link rel="stylesheet"', 'https://fonts', '@import url(', 'cdn.'):
            self.assertNotIn(bad, page)
        self.assertEqual(page.count('/* MODEL START */'), 1)
        self.assertEqual(page.count('/* MODEL END */'), 1)

    def test_samples_are_reproducible(self):
        before = {}
        for d, dirs, names in os.walk(h.DATA):
            for n in names:
                p = os.path.join(d, n)
                with open(p, 'rb') as fh:
                    before[p] = fh.read()
        proc = subprocess.run([sys.executable, os.path.join(h.ROOT, 'tools', 'make_samples.py')], capture_output=True, encoding='utf-8')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for p, data in before.items():
            with open(p, 'rb') as fh:
                self.assertEqual(fh.read(), data, '%s changed when the samples were made again' % p)


if __name__ == '__main__':
    unittest.main()
