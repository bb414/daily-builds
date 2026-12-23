"""Tests for the site builder. Run from the repository root:

    python -m unittest discover -s site -p "test_*.py"

The full-build test needs the build branches fetched and is skipped otherwise.
"""

import html
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_site as B  # noqa: E402

CONFIG = B.load_config()


class Table(unittest.TestCase):
    def test_reads_rows_below_the_separator(self):
        readme = "\n".join([
            "intro",
            "| Date | Project | What it does | Theme | Stack | Branch |",
            "|------|---------|--------------|-------|-------|--------|",
            "| 2026-12-01 | One | Does one thing | Markets and trading | Offline HTML/JavaScript app | [build/2026-12-01-one](https://x) |",
            "| 2026-11-30 | Two | Does two things | Innovation management | Offline HTML/JavaScript app | [build/2026-11-30-two](https://x) |",
            "",
            "after the table",
        ])
        rows = B.parse_table(readme)
        self.assertEqual([r["branch"] for r in rows], ["build/2026-12-01-one", "build/2026-11-30-two"])
        self.assertEqual(rows[0]["theme"], "Markets and trading")

    def test_the_real_index_parses(self):
        with open(os.path.join(B.ROOT, "README.md"), encoding="utf-8") as f:
            rows = B.parse_table(f.read())
        self.assertGreater(len(rows), 10)
        self.assertTrue(all(r["branch"].startswith("build/") for r in rows))
        self.assertTrue(all(re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"]) for r in rows))


TWO_TABLES = "\n".join([
    "# Index",
    "",
    "## Projects",
    "",
    "| Date | Project | What it does | Theme | Stack | Branch |",
    "|------|---------|--------------|-------|-------|--------|",
    "| 2026-12-01 | One | Does one thing | Markets and trading | Offline HTML/JavaScript app | [build/2026-12-01-one](https://x) |",
    "",
    "## Larger projects and hackathons",
    "",
    "| Date | Project | What it does | Event | Stack | Branch |",
    "|------|---------|--------------|-------|-------|--------|",
    "| 2026-03-14 | Test Rig | Checks | things | Example hackathon (winner) | HTML, Python | [project/test-rig](https://x) |",
    "| 2026-02-01 | Plain | Does a plain thing | Example meetup | Python | [project/plain](https://x) |",
    "",
])


class ProjectsTable(unittest.TestCase):
    def test_reads_the_larger_projects_table_on_its_own(self):
        rows = B.parse_projects_table(TWO_TABLES)
        self.assertEqual([r["branch"] for r in rows], ["project/test-rig", "project/plain"])
        self.assertEqual(rows[0]["event"], "Example hackathon (winner)")
        self.assertEqual(rows[0]["stack"], "HTML, Python")
        self.assertEqual(rows[0]["what"], "Checks | things")  # a stray | stays in the description
        self.assertEqual(rows[1]["date"], "2026-02-01")

    def test_daily_builds_ignore_the_larger_projects_table(self):
        rows = B.parse_table(TWO_TABLES)
        self.assertEqual([r["branch"] for r in rows], ["build/2026-12-01-one"])

    def test_an_empty_table_has_no_rows(self):
        readme = TWO_TABLES.split("| 2026-03-14")[0]
        self.assertEqual(B.parse_projects_table(readme), [])
        self.assertEqual(len(B.parse_table(readme)), 1)

    def test_the_real_index_has_the_larger_projects_table(self):
        with open(os.path.join(B.ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.assertIn("## Larger projects and hackathons\n", readme)
        tables = [t for t in B.read_tables(readme) if t["heading"] == "Larger projects and hackathons"]
        self.assertEqual(len(tables), 1)
        self.assertEqual(tables[0]["columns"], ["date", "project", "what it does", "event", "stack", "branch"])
        rows = B.parse_projects_table(readme)
        self.assertTrue(all(r["branch"].startswith("project/") and B.valid_date(r["date"]) for r in rows))
        self.assertGreater(len(B.parse_table(readme)), 10)

    def test_empty_projects_page_says_what_will_appear(self):
        with tempfile.TemporaryDirectory() as tmp:
            B.write_projects(tmp, [], CONFIG)
            with open(os.path.join(tmp, "projects.html"), encoding="utf-8") as f:
                text = f.read()
        self.assertIn("Larger projects and hackathon work will appear here.", text)
        self.assertIn('<a href="projects.html" aria-current="page">Projects</a>', text)


def png(width, height, rgb=(184, 50, 26)):
    """A small solid-colour PNG, so the fixture needs no image library."""
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# A throwaway repository for the tests below: one daily build and two larger
# projects (one with an app, one without), invented for the test only.
FIXTURE_BRANCHES = {
    "build/2026-01-02-fake-build": {
        "README.md": b"# Fake build\n\n**What does a fake build do?**\n\nIt stands in for a daily build.\n\n![First screen](docs/a.png)\n",
        "app/index.html": b"<!DOCTYPE html><title>Fake build</title><p>App</p>",
        "docs/a.png": png(40, 25),
    },
    "project/test-rig": {
        "README.md": (b"# Test Rig\n\n**What does a test rig check?**\n\nIt stands in for a larger project. "
                      b"See [the findings](FINDINGS.md).\n\n![The first screen](docs/1-first.png)\n\n![The second screen](docs/2-second.png)\n"),
        "FINDINGS.md": b"# Findings\n\nThe fixture builds.\n",
        "app/index.html": b"<!DOCTYPE html><title>Test Rig</title><p>App</p>",
        "docs/1-first.png": png(40, 25),
        "docs/2-second.png": png(40, 25, (20, 20, 20)),
        "src/rig.py": b"print('source code is linked, not copied')\n",
    },
    "project/paper-only": {
        "README.md": b"# Paper only\n\nA larger project with screenshots but no app to run.\n\n![Overview](docs/overview.png)\n",
        "docs/overview.png": png(25, 60),
    },
}
FIXTURE_README = "\n".join([
    "# Fixture",
    "",
    "| Date | Project | What it does | Theme | Stack | Branch |",
    "|------|---------|--------------|-------|-------|--------|",
    "| 2026-01-02 | Fake build | Stands in for a daily build | Markets and trading | Offline HTML/JavaScript app | [build/2026-01-02-fake-build](https://x) |",
    "",
    "## Larger projects and hackathons",
    "",
    "| Date | Project | What it does | Event | Stack | Branch |",
    "|------|---------|--------------|-------|-------|--------|",
    "| 2026-01-20 | Test Rig | Stands in for a larger project | Example hackathon (winner) | HTML, Python | [project/test-rig](https://x) |",
    "| 2026-01-10 | Paper only | Stands in for a project without an app | Example meetup | Python | [project/paper-only](https://x) |",
    "",
])


def make_fixture_repo(root):
    def git(*args):
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "-c", "commit.gpgsign=false", *args],
                       cwd=root, check=True, capture_output=True)

    def write(files):
        for path, data in files.items():
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "wb") as f:
                f.write(data)

    git("init", "-q")
    git("checkout", "-q", "-b", "main")
    write({"README.md": FIXTURE_README.encode("utf-8")})
    git("add", "-A")
    git("commit", "-q", "-m", "Index")
    for branch, files in FIXTURE_BRANCHES.items():
        git("checkout", "-q", "-b", branch, "main")
        write(files)
        git("add", "-A")
        git("commit", "-q", "-m", branch)
    git("checkout", "-q", "main")


class LargerProjects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        repo = os.path.join(cls.tmp.name, "repo")
        os.makedirs(repo)
        make_fixture_repo(repo)
        cls.out = os.path.join(cls.tmp.name, "site")
        saved = B.ROOT
        B.ROOT = repo
        try:
            cls.projects, cls.skipped, cls.larger = B.build(cls.out, CONFIG)
        finally:
            B.ROOT = saved

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def read(self, *path):
        with open(os.path.join(self.out, *path), encoding="utf-8") as f:
            return f.read()

    def test_larger_projects_are_read_from_their_branches(self):
        self.assertEqual(self.skipped, [])
        self.assertEqual([p["name"] for p in self.larger], ["Test Rig", "Paper only"])
        rig, paper = self.larger
        self.assertEqual(rig["url"], "project/test-rig/index.html")
        self.assertEqual(rig["app"], "app/index.html")
        self.assertTrue(rig["findings"])
        self.assertTrue(rig["winner"])
        self.assertEqual(rig["event"], "Example hackathon (winner)")
        self.assertEqual([s[0] for s in rig["shots"]], ["docs/1-first.png", "docs/2-second.png"])
        self.assertIsNone(paper["app"])
        self.assertFalse(paper["winner"])
        self.assertFalse(os.path.exists(os.path.join(self.out, "project", "test-rig", "src", "rig.py")))

    def test_project_page_has_the_build_layout_labelled_as_a_project(self):
        text = self.read("project", "test-rig", "index.html")
        for tab in ("try", "how", "findings", "tour"):
            self.assertIn('id="tab-%s"' % tab, text)
        self.assertRegex(text, r'<iframe src="app/index\.html" title="Test Rig: the interactive app"')
        self.assertIn('<span class="p-kind">Project</span>', text)
        self.assertIn('<span class="event p-event"><span>Example hackathon</span><span class="badge">Winner</span></span>', text)
        self.assertIn('<a href="../../projects.html" aria-current="page">Projects</a>', text)
        self.assertNotIn('<span class="p-kind">Daily build</span>', text)
        self.assertNotIn("<dt>Daily build</dt>", text)
        self.assertNotIn("No. ", text)
        self.assertIn("https://github.com/bb414/daily-builds/tree/project/test-rig", text)
        self.assertTrue(os.path.exists(os.path.join(self.out, "project", "test-rig", "findings.html")))

    def test_project_without_an_app_gets_the_tour(self):
        text = self.read("project", "paper-only", "index.html")
        self.assertNotIn('id="tab-try"', text)
        self.assertIn('id="tab-tour"', text)
        self.assertIn(">Tour</button>", text)
        self.assertNotIn('class="badge"', text)

    def test_projects_page_lists_them_newest_first_with_events(self):
        text = self.read("projects.html")
        self.assertLess(text.index("Test Rig"), text.index("Paper only"))
        self.assertEqual(text.count('<span class="badge">Winner</span>'), 1)
        self.assertIn("Example meetup", text)
        self.assertNotIn("will appear here", text)

    def test_daily_count_numbering_and_calendar_leave_projects_out(self):
        self.assertEqual([(p["name"], p["number"]) for p in self.projects], [("Fake build", 1)])
        home = self.read("index.html")
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', home, re.S).group(1))
        self.assertEqual([d["name"] for d in data], ["Fake build"])
        self.assertIn('<dt>Daily builds</dt><dd>1</dd>', home)
        self.assertIn(": 1 build on 1 day so far.", home)
        self.assertNotIn("Test Rig", self.read("archive.html"))
        with open(os.path.join(self.out, "projects.json"), encoding="utf-8") as f:
            listed = json.load(f)
        self.assertEqual(len(listed["projects"]), 1)
        self.assertEqual([p["slug"] for p in listed["larger"]], ["test-rig", "paper-only"])
        self.assertTrue(all("number" not in p for p in listed["larger"]))

    def test_every_internal_link_and_image_resolves(self):
        check_links(self, self.out)


class Categories(unittest.TestCase):
    def test_every_brief_theme_has_a_category(self):
        cases = {
            "AI adoption and scaling beyond the pilot": "ai-adoption",
            "Human-AI interaction and over-reliance on AI": "human-ai",
            "AI in consumer fintech and digital financial literacy": "fintech",
            "Innovation management": "innovation",
            "AI governance and regulation (EU AI Act, UK approach)": "governance",
            "Consulting toolkits (market sizing)": "consulting",
            "Markets and trading: options basics": "markets",
            "Retail operations and forecasting": "retail",
            "Sustainability and carbon: green forecasting": "sustainability",
            "Explainable AI and decision-making tools": "explainable-ai",
            "Sales operations and CRM analytics": "sales",
            "Team and sports leadership": "sport",
            "Language learning (Czech)": "languages",
            "Study and careers: CV tailoring": "careers",
            "Societies and events: event run sheets": "societies",
            "Minecraft tools": "fun",
            "Something new entirely": "other",
        }
        for theme, want in cases.items():
            self.assertEqual(B.categorise(theme, "build/x", CONFIG), want, theme)

    def test_overrides_win(self):
        cfg = dict(CONFIG, categoryOverrides={"build/x": "markets"})
        self.assertEqual(B.categorise("Innovation management", "build/x", cfg), "markets")


class WriteUps(unittest.TestCase):
    def test_markdown_inside_a_centred_block_is_rendered(self):
        text = "<div align=\"center\">\n\n# Title\n\n**Bold** claim. [![Badge](https://img.example/x.svg)](package.json)\n\n</div>\n\n## How it was built\n\nSee [above](#how-it-was-built).\n"
        out = B.render_markdown(text, set(), {}, anchors=True)
        self.assertIn("<strong>Bold</strong> claim.", out)
        self.assertNotIn("**", out)
        self.assertNotIn("<h1", out)
        self.assertNotIn("img.example", out)
        self.assertNotIn("<span class=\"was-link\"></span>", out)
        self.assertIn('<h2 id="how-it-was-built">', out)
        self.assertIn('href="#how-it-was-built"', out)

    def test_words_and_pictures_in_the_settings_belong_to_real_projects(self):
        with open(os.path.join(B.ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        known = {r["branch"] for r in B.parse_table(readme) + B.parse_projects_table(readme)}
        for key in ("taglines", "searchWords", "goesOnline", "pictures", "paints"):
            self.assertEqual(set(CONFIG.get(key, {})) - known, set(), key)
        for items in CONFIG["pictures"].values():
            for item in items:
                self.assertTrue(os.path.exists(os.path.join(B.HERE, item["file"])), item["file"])
                self.assertTrue(item["caption"])

    def test_a_tool_that_can_go_online_says_so(self):
        p = {"kind": "build", "slug": "x", "branch": "build/x", "date": "2026-01-02", "name": "X", "what": "Does x", "stack": "HTML", "tagline": "Does x",
             "url": "projects/x/index.html", "app": "app/index.html", "paint": "#0f7f78", "ink": "#ffffff", "findings": False, "shots": [], "code": None,
             "number": 1, "category": "other", "_readme": "", "_findings": ""}
        cats = {"other": {"name": "Other"}}
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "projects", "x"))
            pages = []
            for online in ("", "It goes online only if you ask."):
                B.write_entry(tmp, dict(p, online=online), None, None, cats, CONFIG)
                with open(os.path.join(tmp, "projects", "x", "index.html"), encoding="utf-8") as f:
                    pages.append(f.read())
        self.assertIn("Nothing you put into it is sent anywhere.", pages[0])
        self.assertIn("It goes online only if you ask.", pages[1])
        self.assertNotIn("Nothing you put into it is sent anywhere.", pages[1])


class Paint(unittest.TestCase):
    def test_lettering_reads_on_every_paint(self):
        for rgb in [(r, g, b) for r in range(0, 256, 51) for g in range(0, 256, 51) for b in range(0, 256, 51)]:
            paint, ink = B.legible(rgb)
            self.assertGreaterEqual(B.contrast(B.rgb_of(paint), B.rgb_of(ink)), 4.5, rgb)

    def test_a_project_without_a_picture_still_gets_a_paint(self):
        paint, ink = B.paint_for("no-such-file.jpg", "some-project")
        self.assertRegex(paint, r"^#[0-9a-f]{6}$")
        self.assertIn(ink, (B.INK, B.WHITE))

    @unittest.skipIf(B.Image is None, "needs Pillow")
    def test_the_paint_comes_from_the_picture(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.png")
            with open(path, "wb") as f:
                f.write(png(96, 60, (184, 50, 26)))
            r, g, b = B.rgb_of(B.paint_for(path, "x")[0])
        self.assertTrue(r > 2 * g and r > 2 * b)


class Needs(unittest.TestCase):
    def test_builds_are_found_by_what_they_are_for(self):
        self.assertIn("file", B.needs_of({"theme": "Everyday tools: PDFs, signing"}, CONFIG))
        self.assertIn("money", B.needs_of({"theme": "AI in consumer fintech and digital financial literacy"}, CONFIG))
        self.assertEqual(B.needs_of({"theme": "Something new entirely"}, CONFIG), [])

    def test_every_build_so_far_answers_a_need(self):
        with open(os.path.join(B.ROOT, "README.md"), encoding="utf-8") as f:
            rows = B.parse_table(f.read())
        # A theme nobody has met before is allowed; most builds should still be reachable by need.
        reached = sum(1 for r in rows if B.needs_of(r, CONFIG))
        self.assertGreater(reached, len(rows) * 0.8)


class Taglines(unittest.TestCase):
    def test_bold_question(self):
        self.assertEqual(B.tagline("# T\n\n**Why does it stall?**\n\nMore.", "what"), "Why does it stall?")

    def test_disclaimer_is_skipped(self):
        text = "# T\n\n**Simplified and illustrative. Not legal advice.** Some caveat.\n\n**How much is enough?**\n"
        self.assertEqual(B.tagline(text, "what"), "How much is enough?")
        text = "# T\n\n**Not legal advice.** Caveat text here.\n\nWhere does a system sit under the Act, and what follows? More.\n"
        self.assertEqual(B.tagline(text, "what"), "Where does a system sit under the Act, and what follows?")

    def test_lead_bold_sentence_and_fallbacks(self):
        self.assertEqual(B.tagline("# T\n\n**Counterfactual explanations for a model.** Then more.", "w"), "Counterfactual explanations for a model.")
        self.assertEqual(B.tagline("", "A plain summary of the project"), "A plain summary of the project")
        self.assertEqual(B.tagline("# T\n\n**Q?**", "w", override="Mine"), "Mine")
        self.assertTrue(B.tagline("", "word " * 80).endswith("…"))


class Markdown(unittest.TestCase):
    def test_public_repository_links_go_to_github(self):
        text = "See [the code](pkg/), [a module](pkg/model.py), [the app](app/index.html) and [a missing file](nowhere.txt)."
        source = {"url": "https://github.com/bb414/daily-builds", "branch": "build/x", "files": {"pkg/model.py", "pkg/__init__.py", "app/index.html"}}
        out = B.render_markdown(text, {"app/index.html"}, {"README.md": "index.html"}, None, source)
        self.assertIn('href="https://github.com/bb414/daily-builds/tree/build/x/pkg"', out)
        self.assertIn('href="https://github.com/bb414/daily-builds/blob/build/x/pkg/model.py"', out)
        self.assertIn('href="app/index.html"', out)
        self.assertIn('<span class="was-link">a missing file</span>', out)

    def test_links_that_would_break_become_text(self):
        text = ("# Title\n\n**Hook?**\n\nSee [the app](app/index.html), [a report](examples/r.html), [the code](pkg/), "
                "[the brief](https://github.com/bb414/daily-builds/blob/main/BRIEF.md), [findings](FINDINGS.md#results) "
                "and [docs](https://docs.example.org).\n\n![shot](docs/a.png) ![gone](docs/missing.png)\n")
        out = B.render_markdown(text, {"app/index.html", "docs/a.png"}, {"README.md": "index.html", "FINDINGS.md": "findings.html"}, "Hook?")
        self.assertNotIn("<h1>", out)
        self.assertNotIn("Hook?", out)
        self.assertIn('href="app/index.html"', out)
        self.assertIn('href="findings.html#results"', out)
        self.assertIn('href="https://docs.example.org" target="_blank" rel="noopener"', out)
        self.assertNotIn("github.com/bb414", out)
        self.assertNotIn('href="pkg/"', out)
        self.assertIn('<span class="was-link">a report</span>', out)
        self.assertIn('src="docs/a.png"', out)
        self.assertNotIn("missing.png", out)


def site_pages(out):
    """Every page the site itself writes (not the apps or example outputs it publishes)."""
    for folder, _dirs, files in os.walk(out):
        for name in files:
            path = os.path.join(folder, name).replace(os.sep, "/")
            if name.endswith(".html") and "/app/" not in path and "/examples/" not in path:
                yield os.path.join(folder, name)


def check_links(test, out):
    for page in site_pages(out):
        with open(page, encoding="utf-8") as f:
            text = f.read()
        for attr, target in re.findall(r'(href|src)="([^"]+)"', text):
            target = html.unescape(target)
            if target.startswith(("#", "mailto:")) or re.match(r"https?://", target):
                continue
            path = target.split("#", 1)[0].split("?", 1)[0]
            full = os.path.normpath(os.path.join(os.path.dirname(page), path))
            test.assertTrue(os.path.exists(full), "%s: %s %s" % (os.path.relpath(page, out), attr, target))
        test.assertNotIn("\u2014", text, os.path.relpath(page, out))


def have_build_branches():
    try:
        out = subprocess.run(["git", "branch", "-r", "--list", "origin/build/*"], cwd=B.ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return False
    return bool(out.strip())


@unittest.skipUnless(have_build_branches(), "fetch the build branches to run the full build")
class FullBuild(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, "site")
        cls.projects, cls.skipped, cls.larger = B.build(cls.out, CONFIG)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_project_in_the_index_has_a_page_and_an_app(self):
        self.assertEqual(self.skipped, [])
        for p in self.projects:
            self.assertTrue(os.path.exists(os.path.join(self.out, p["url"])), p["slug"])
            self.assertTrue(p["app"], p["slug"])

    def test_every_project_page_embeds_its_app_and_has_tabs(self):
        for p in self.projects:
            with open(os.path.join(self.out, p["url"]), encoding="utf-8") as f:
                text = f.read()
            self.assertRegex(text, r'<iframe src="app/index\.html" title="[^"]+: the interactive app"', p["slug"])
            self.assertIn('id="tab-try"', text)
            self.assertIn('id="tab-how"', text)
            self.assertIn("static/project.js", text)

    def test_every_internal_link_and_image_resolves(self):
        check_links(self, self.out)

    def test_pages_make_no_outside_requests(self):
        for page in site_pages(self.out):
            with open(page, encoding="utf-8") as f:
                text = f.read()
            self.assertIsNone(re.search(r'<(?:script|link|img|iframe)\b[^>]*\b(?:src|href)="(?:https?:)?//', text), os.path.relpath(page, self.out))
        with open(os.path.join(self.out, "static", "style.css"), encoding="utf-8") as f:
            self.assertIsNone(re.search(r"url\(\s*[\"']?(?:https?:)?//", f.read()))

    def test_projects_page_is_separate_from_the_daily_builds(self):
        with open(os.path.join(self.out, "projects.html"), encoding="utf-8") as f:
            text = f.read()
        if not self.larger:
            self.assertIn("Larger projects and hackathon work will appear here.", text)
        for p in self.larger:
            self.assertIn(p["url"], text)
            self.assertNotIn("number", p)

    def test_source_code_is_linked_not_copied(self):
        for folder, _dirs, files in os.walk(self.out):
            for name in files:
                self.assertFalse(name.endswith((".py", ".R", ".ipynb")), os.path.join(folder, name))
        public = CONFIG.get("repo", {}).get("public")
        for p in self.projects:
            with open(os.path.join(self.out, p["url"]), encoding="utf-8") as f:
                text = f.read()
            link = 'href="https://github.com/bb414/daily-builds/tree/%s"' % p["branch"]
            if public:
                self.assertIn(link, text, p["slug"])
            else:
                self.assertIsNone(re.search(r'href="https?://github\.com/bb414/daily-builds', text), p["slug"])

    def test_index_data_matches_the_pages(self):
        with open(os.path.join(self.out, "projects.json"), encoding="utf-8") as f:
            data = json.load(f)
        self.assertEqual(len(data["projects"]), len(self.projects))
        dates = [p["date"] for p in data["projects"]]
        self.assertEqual(dates, sorted(dates, reverse=True))


if __name__ == "__main__":
    unittest.main()
