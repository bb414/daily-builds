"""Checks on the repository itself: the app is built from its sources, it makes no
network requests, and the writing rules hold in every file."""

import pathlib
import re
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEXT = {".py", ".js", ".html", ".css", ".md", ".txt", ".json", ".gitignore"}


def text_files():
    for p in ROOT.rglob("*"):
        if ".git" in p.parts or "__pycache__" in p.parts or not p.is_file():
            continue
        if p.suffix in TEXT or p.name in TEXT:
            yield p


class BuildTest(unittest.TestCase):
    def test_app_is_built_from_src(self):
        r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_app.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_app_loads_nothing_from_the_network(self):
        html = (ROOT / "app" / "index.html").read_text(encoding="utf-8")
        for pattern in (r"<link\b", r"<script[^>]+src=", r"url\(\s*['\"]?https?:", r"\bfetch\(", r"XMLHttpRequest", r"navigator\.sendBeacon", r"new WebSocket", r"<img[^>]+src=\"https?:"):
            self.assertIsNone(re.search(pattern, html), pattern)

    def test_model_block_is_marked(self):
        html = (ROOT / "app" / "index.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("/* MODEL START */"), 1)
        self.assertEqual(html.count("/* MODEL END */"), 1)

    def test_writing_rules(self):
        dash = chr(0x2014)
        banned = re.compile(r"\b(" + "cla" + "ude|anth" + "ropic)\b", re.I)
        for p in text_files():
            t = p.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn(dash, t, p)
            self.assertIsNone(banned.search(t), p)


if __name__ == "__main__":
    unittest.main()
