"""House rules for the whole branch: the built page is current and
self-contained, the samples are reproducible, and the wording rules hold."""

import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT_EXT = (".py", ".js", ".html", ".css", ".md", ".csv", ".txt", ".json")


def branch_files():
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    extra = [os.path.relpath(os.path.join(d, f), ROOT) for d, _, fs in os.walk(ROOT) if "/.git" not in d and "__pycache__" not in d for f in fs]
    return sorted(set(p for p in out + extra if os.path.exists(os.path.join(ROOT, p)) and not p.startswith(".git/")))


class BuildTest(unittest.TestCase):
    def test_app_is_built_from_the_current_sources(self):
        res = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "build_app.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_app_makes_no_outside_requests(self):
        with open(os.path.join(ROOT, "app", "index.html"), encoding="utf-8") as f:
            page = f.read()
        self.assertIsNone(re.search(r"""(src|href)\s*=\s*["']?(https?:)?//""", page), "external src or href")
        self.assertNotIn("@import", page)
        self.assertIsNone(re.search(r"url\(\s*['\"]?https?:", page))
        self.assertIn("/* MODEL START */", page)
        self.assertIn("/* MODEL END */", page)

    def test_samples_are_reproducible(self):
        tmp = tempfile.mkdtemp()
        script = os.path.join(ROOT, "samples", "make_samples.py")
        code = ("import runpy, sys; sys.argv=['x']; ns = runpy.run_path(%r, run_name='lib');"
                "import os; ns['HERE'] = %r; ns['main'].__globals__['HERE'] = %r; ns['main']()" % (script, tmp, tmp))
        subprocess.run([sys.executable, "-c", code], check=True, capture_output=True)
        for name in ("case-deck-v1.pptx", "case-deck-v2.pptx", "canva-export.pptx", "messy-outline.md", "messy-ghost-deck.csv", "impress-deck.odp", "ghost-deck-template.csv"):
            with open(os.path.join(tmp, name), "rb") as a, open(os.path.join(ROOT, "samples", name), "rb") as b:
                self.assertEqual(a.read(), b.read(), name)

    def test_wording_rules(self):
        dash = chr(0x2014)
        banned = re.compile(r"\b(%s|%s)\b" % ("cla" + "ude", "anthro" + "pic"), re.I)
        for rel in branch_files():
            if not rel.endswith(TEXT_EXT):
                continue
            with open(os.path.join(ROOT, rel), encoding="utf-8", errors="ignore") as f:
                text = f.read()
            self.assertNotIn(dash, text, rel)
            self.assertIsNone(banned.search(text), rel)

    def test_readme_links_and_images_exist(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertTrue(readme.startswith("# Ghost deck\n\n**"), "a heading then a bold one-line hook")
        targets = re.findall(r"\]\(([^)#]+)\)", readme)
        self.assertGreater(len(targets), 10)
        for t in targets:
            if t.startswith(("http://", "https://")):
                continue
            self.assertTrue(os.path.exists(os.path.join(ROOT, t)), t)
        shots = sorted(f for f in os.listdir(os.path.join(ROOT, "docs")) if f.endswith(".png"))
        for shot in shots:
            self.assertIn("docs/" + shot, readme, "every screenshot is shown")
        for alt in re.findall(r"!\[([^\]]*)\]", readme):
            self.assertGreater(len(alt), 40, "descriptive alt text")

    def test_no_leftovers(self):
        for rel in branch_files():
            self.assertNotIn("__pycache__", rel)
            if rel.endswith((".py", ".js")) and "tests/" not in rel:
                with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                    text = f.read()
                self.assertNotRegex(text, r"\b(TODO|FIXME)\b", rel)
                self.assertNotIn("console.log(", text, rel)


if __name__ == "__main__":
    unittest.main()
