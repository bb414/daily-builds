"""Checks on the repository itself: the built app is current, and the wording rules hold."""
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXT = ('.py', '.js', '.html', '.css', '.svg', '.md', '.txt', '.csv', '.json')


def branch_files():
    out = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True)
    files = [ROOT / f for f in out.stdout.split('\n') if f] if out.returncode == 0 else []
    return files or [p for p in ROOT.rglob('*') if p.is_file() and '.git' not in p.parts]


class RepoTest(unittest.TestCase):
    def test_app_is_built_from_current_sources(self):
        res = subprocess.run([sys.executable, str(ROOT / 'tools' / 'build_app.py'), '--check'], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_no_em_dashes_anywhere(self):
        for f in branch_files():
            if f.suffix in TEXT and f.exists():
                text = f.read_bytes().decode('utf-8', 'replace')
                self.assertNotIn('\u2014', text, str(f.relative_to(ROOT)))

    def test_model_block_is_marked(self):
        html = (ROOT / 'app' / 'index.html').read_text(encoding='utf-8')
        self.assertEqual(html.count('/* MODEL START */'), 1)
        self.assertEqual(html.count('/* MODEL END */'), 1)

    def test_app_makes_no_outside_requests(self):
        html = (ROOT / 'app' / 'index.html').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'(src|href)\s*=\s*["\']https?://', html))
        self.assertNotIn('fetch(', html)
        self.assertNotIn('XMLHttpRequest', html)
        self.assertNotIn('@import', html)

    def test_readme_links_exist(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        for link in re.findall(r'\]\(([^)#]+)\)', readme):
            if link.startswith('http'):
                continue
            self.assertTrue((ROOT / link).exists(), link)


if __name__ == '__main__':
    unittest.main()
