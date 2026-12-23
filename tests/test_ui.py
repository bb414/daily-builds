"""Drive the browser app in headless Chromium: every view, uploads, exports,
saving and reopening a review, an iframe, and a phone-sized screen.

Needs Playwright for Python with Chromium; skipped when it is missing.
"""

import http.server
import json
import os
import shutil
import socketserver
import sys
import tempfile
import threading
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
SAMPLES = os.path.join(ROOT, "samples")
sys.path.insert(0, os.path.join(ROOT, "companion"))

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

from ghostdeck import model  # noqa: E402

VIEWS = ["deck", "story", "slides", "numbers", "rehearse", "fixes"]


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, motion=False):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True,
                                       reduced_motion="no-preference" if motion else "reduce")
        page = ctx.new_page()
        self.errors, self.requests = [], []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto("file://" + APP)
        page.wait_for_selector("#view-deck .verdict")
        self.addCleanup(ctx.close)
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [], "console errors")
        self.assertEqual(self.requests, [], "network requests")

    def download(self, page, selector):
        with page.expect_download() as info:
            page.click(selector)
        path = info.value.path()
        with open(path, "rb") as f:
            return info.value.suggested_filename, f.read()

    def test_opens_on_the_worked_sample_with_every_view_filled(self):
        page = self.open(motion=True)
        self.assertIn("5 of its 10", page.inner_text("#heroDetail"))
        self.assertIn("£450m on slide 13", page.inner_text("#heroDetail"))
        for v in VIEWS:
            page.click('[data-view="%s"]' % v)
            page.wait_for_timeout(120)
            self.assertTrue(page.is_visible("#view-%s .verdict" % v), v)
            self.assertEqual(page.get_attribute("#tab-%s" % ("story" if v == "story" else v), "aria-selected"), "true")
        self.assertIn("1 min 20 s over", page.inner_text("#view-rehearse .verdict"))
        self.assertIn("5 to fix first", page.inner_text("#view-fixes .verdict"))

    def test_tabs_work_from_the_keyboard(self):
        page = self.open()
        page.focus("#tab-deck")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.id"), "tab-story")
        self.assertFalse(page.is_hidden("#view-story"))
        page.keyboard.press("End")
        self.assertEqual(page.evaluate("document.activeElement.id"), "tab-fixes")

    def test_upload_a_deck_and_a_bad_file(self):
        page = self.open()
        page.set_input_files("#fileInput", os.path.join(SAMPLES, "case-deck-v2.pptx"))
        page.wait_for_function("document.querySelector('#deckChip').textContent.indexOf('case-deck-v2.pptx') === 0")
        self.assertNotIn("(sample)", page.inner_text("#deckChip"))
        page.click('[data-view="story"]')
        self.assertIn("All 9", page.inner_text("#view-story .verdict"))
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        bad = os.path.join(tmp, "slides.pdf")
        with open(bad, "wb") as f:
            f.write(b"%PDF-1.7 not a deck")
        page.set_input_files("#fileInput", bad)
        page.wait_for_selector(".drop-error")
        self.assertIn("export the deck as .pptx", page.inner_text(".drop-error"))

    def test_paste_an_outline_and_load_each_sample(self):
        page = self.open()
        page.click("#pasteFold summary")
        page.fill("#pasteBox", "# Plan\n## Costs rose 18% in 2026\n- Room hire up\n## Income\n- Membership")
        page.click('[data-action="read-paste"]')
        page.wait_for_function("document.querySelector('#deckChip').textContent.indexOf('pasted outline') === 0")
        self.assertIn("2 slides read", page.inner_text("#view-deck .verdict"))
        for key in ["v2", "outline", "csv", "v1"]:
            page.click('[data-sample="%s"]' % key)
            self.assertEqual(page.get_attribute('[data-sample="%s"]' % key, "aria-pressed"), "true")

    def test_rewrite_a_title_and_download_the_deck_with_it(self):
        page = self.open()
        page.click('[data-view="story"]')
        page.click('[data-rewrite="4"]')
        page.fill("#titleEdit", "The UK market will be worth £420m by 2027")
        self.assertIn("Makes a point", page.inner_text("#liveVerdict"))
        page.click('[data-save-title="4"]')
        self.assertIn("The UK market will be worth", page.inner_text("#trow-4"))
        self.assertIn("4 of 10", page.inner_text("#view-story .verdict"))
        page.click('[data-view="fixes"]')
        name, data = self.download(page, '[data-export="pptx"]')
        self.assertEqual(name, "case-deck-v1-new-titles.pptx")
        deck = model.read_pptx(data, name)
        self.assertEqual(deck["slides"][3]["title"], "The UK market will be worth £420m by 2027")
        self.assertEqual(deck["slides"][4]["title"], "The market grew 25% a year since 2023")
        self.assertIn("Saved case-deck-v1-new-titles.pptx", page.inner_text("#toast"))

    def test_download_the_deck_with_the_review_as_comments(self):
        page = self.open()
        page.click('[data-view="fixes"]')
        page.click('.issue [data-s="fine"]')
        name, data = self.download(page, '[data-export="annotated"]')
        self.assertEqual(name, "case-deck-v1-reviewed.pptx")
        comments = model.read_comments(data)
        deck = model.read_pptx(open(os.path.join(SAMPLES, "case-deck-v1.pptx"), "rb").read(), "v1")
        a = model.analyse(deck, {"brief": open(os.path.join(SAMPLES, "case-brief.txt"), encoding="utf-8").read()})
        plan = model.comment_plan(deck, a, {a["issues"][0]["id"]: {"status": "fine"}})
        self.assertEqual(len(comments), sum(len(p["texts"]) for p in plan))
        self.assertIn("comments from", page.inner_text("#toast"))

    def test_mark_issues_export_and_reopen_the_review(self):
        page = self.open()
        page.click('[data-view="fixes"]')
        first = page.get_attribute(".issue", "data-issue")
        page.click('.issue [data-s="fixed"]')
        page.fill(".issue .note-in input", "Ava, Friday")
        self.assertIn("1 of 32 dealt with", page.inner_text("#view-fixes .progress"))
        name, csv_bytes = self.download(page, '[data-export="csv"]')
        self.assertEqual(name, "case-deck-v1-fix-list.csv")
        text = csv_bytes.decode("utf-8-sig")
        self.assertTrue(text.startswith("Slide,Priority,Area,Check,Issue,Suggested fix,Status,Note\r\n"))
        self.assertEqual(text.count("\r\n"), 33)
        name, review = self.download(page, '[data-export="review"]')
        saved = json.loads(review)
        self.assertEqual(saved["marks"][first]["status"], "fixed")
        # Reopen the saved review in a fresh page
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        path = os.path.join(tmp, "case-deck-v1-review.json")
        with open(path, "wb") as f:
            f.write(review)
        page2 = self.open()
        page2.set_input_files("#reviewInput", path)
        page2.wait_for_function("document.querySelector('#view-fixes') && !document.querySelector('#view-fixes').hidden")
        self.assertIn("1 of 32 dealt with", page2.inner_text("#view-fixes .progress"))
        page2.click('[data-filter="status"][data-val="done"]')
        self.assertEqual(page2.input_value(".issue .note-in input"), "Ava, Friday")

    def test_typed_text_survives_a_redraw(self):
        page = self.open()
        page.click('[data-view="story"]')
        page.click('[data-rewrite="4"]')
        page.fill("#titleEdit", "Half a thought about the market")
        page.click("summary:has-text('Edit the brief')")
        page.fill("#briefBox", "1. Who pays for the bikes?")
        page.click('[data-rewrite="8"]')  # another title, before the first is saved
        self.assertEqual(page.input_value("#briefBox"), "1. Who pays for the bikes?")
        page.click('[data-rewrite="4"]')
        self.assertEqual(page.input_value("#titleEdit"), "Half a thought about the market")
        page.click("[data-cancel-title]")
        page.click('[data-rewrite="4"]')
        self.assertEqual(page.input_value("#titleEdit"), "Market overview")
        # an outline that cannot be read stays in its box to be put right
        page.click('[data-view="deck"]')
        page.click("#pasteFold summary")
        page.fill("#pasteBox", "  \n \n")
        page.click('[data-action="read-paste"]')
        self.assertTrue(page.is_visible(".drop-error"))
        page.fill("#pasteBox", "Only one idea so far")
        page.click('[data-step="minutes"][data-by="1"]')
        self.assertEqual(page.input_value("#pasteBox"), "Only one idea so far")

    def test_a_suggested_line_is_judged_and_saving_keeps_your_place(self):
        page = self.open(width=1280, height=620)
        page.click('[data-view="story"]')
        page.click('[data-rewrite="4"]')
        self.assertIn("Still reads as a label", page.inner_text("#liveVerdict"))
        page.click("[data-pick]")
        self.assertIn("Makes a point", page.inner_text("#liveVerdict"))
        page.click('[data-save-title="4"]')
        box = page.locator("#trow-4").bounding_box()
        bars = page.evaluate("document.querySelector('#sorter').getBoundingClientRect().bottom")
        self.assertGreaterEqual(box["y"], bars - 1)
        self.assertLessEqual(box["y"] + box["height"], 620)

    def test_headlines_follow_what_is_dealt_with(self):
        page = self.open()
        self.assertIn("£450m", page.inner_text("#heroDetail"))
        page.click('[data-view="numbers"]')
        self.assertIn("£450m", page.inner_text("#view-numbers .verdict"))
        page.click('[data-view="fixes"]')
        page.click('.issue[data-issue*="figure-mismatch"] [data-s="fine"]')
        while page.locator('.issue[data-issue*="figure-mismatch"] [data-s="fine"][aria-pressed="false"]').count():
            page.click('.issue[data-issue*="figure-mismatch"] [data-s="fine"][aria-pressed="false"]')
        self.assertNotIn("£450m", page.inner_text("#heroDetail"))
        page.click('[data-view="numbers"]')
        self.assertIn("dealt with", page.inner_text("#view-numbers .verdict"))
        self.assertEqual(page.locator("#view-numbers tr.clash").count(), 0)

    def test_a_replaced_review_is_a_click_away(self):
        page = self.open()
        page.set_input_files("#fileInput", os.path.join(SAMPLES, "case-deck-v1.pptx"))
        page.wait_for_selector("#toast.show")
        page.click('[data-tile="story"]:visible')
        page.click('[data-rewrite="4"]')
        page.fill("#titleEdit", "The UK market will be worth £420m by 2027")
        page.click('[data-save-title="4"]')
        page.click('[data-view="deck"]')
        page.set_input_files("#fileInput", os.path.join(SAMPLES, "case-deck-v2.pptx"))
        page.wait_for_selector('[data-action="prior"]')
        page.click('[data-action="prior"]')
        page.wait_for_function("document.querySelector('#deckChip').textContent === 'case-deck-v1.pptx'")
        page.click('[data-view="story"]')
        self.assertIn("The UK market will be worth", page.inner_text("#trow-4"))

    def test_rehearse_speakers_and_run_sheet(self):
        page = self.open()
        page.click('[data-view="rehearse"]')
        self.assertIn('move slides 4 and 11 to the appendix ("Market overview" and "Competition")', page.inner_text("#view-rehearse .cutbox"))
        page.fill("#speakers2", "Ava, Ben, Cara")
        page.dispatch_event("#speakers2", "change")
        page.wait_for_selector("#view-rehearse .checks li")
        self.assertEqual(page.locator("#view-rehearse .checks li").count(), 3)
        name, data = self.download(page, '[data-export="runsheet"]')
        lines = data.decode("utf-8-sig").split("\r\n")
        self.assertEqual(lines[0], "Start,Slide,Title,Speaker,Seconds,Ends at,Timed from")
        self.assertIn(",Ava,", lines[1])

    def test_a_timed_rehearsal_run_is_kept_with_the_review(self):
        page = self.open()
        page.click('[data-view="rehearse"]')
        page.click('[data-clock="start"]')
        self.assertIn("Slide 1", page.inner_text("#clock"))
        page.wait_for_timeout(1200)
        page.keyboard.press("Space")
        self.assertIn("Slide 2", page.inner_text("#clock"))
        page.keyboard.press("ArrowLeft")
        self.assertIn("Slide 1", page.inner_text("#clock"))
        page.keyboard.press("PageDown")
        page.keyboard.press("p")
        self.assertIn("Resume", page.inner_text("#clock"))
        page.keyboard.press("p")
        page.wait_for_timeout(600)
        page.keyboard.press("Escape")
        page.wait_for_selector("#rehearsals")
        self.assertIn("Run 1", page.inner_text("#rehearsals"))
        self.assertIn("still use the estimate", page.inner_text("#rehearsals"))
        name, data = self.download(page, '[data-export="rehearsals"]')
        self.assertTrue(data.decode("utf-8-sig").startswith("Slide,Title,Planned seconds,Run 1 seconds"))
        name, review = self.download(page, '[data-action="save-review"]')
        runs = json.loads(review)["rehearsals"]
        self.assertEqual(len(runs), 1)
        self.assertEqual(runs[0]["slides"][0]["n"], 1)
        self.assertGreaterEqual(runs[0]["slides"][0]["secs"], 1)

    def test_check_a_deck_against_the_brief(self):
        page = self.open()
        page.click('[data-view="story"]')
        text = page.inner_text(".brief-block")
        self.assertIn("3 questions of 6 answered in a title", text)
        self.assertIn("No slide uses its words.", text)
        page.click(".brief-block summary")
        page.fill("#briefBox", "1. What should the board decide now?\n2. Which city should Wrenbury launch in first?")
        page.click('[data-action="read-brief"]')
        self.assertIn("1 question of 2 answered in a title", page.inner_text(".brief-block"))
        page.click('[data-view="deck"]')
        page.click('[data-sample="outline"]')
        page.click('[data-view="story"]')
        self.assertIn("Paste the case brief", page.inner_text(".brief-block"))

    def test_hostile_text_in_a_deck_is_shown_as_text(self):
        page = self.open()
        page.click("#pasteFold summary")
        page.fill("#pasteBox", '## <img src=x onerror="window.__hit=1"> grew 40%\n- <script>window.__hit=2</script> \u00a3420m market\n## "Quotes" & <b>tags</b> cost \u00a31bn')
        page.click('[data-action="read-paste"]')
        for v in VIEWS:
            page.click('[data-view="%s"]' % v)
        page.click('[data-view="story"]')
        page.click('[data-rewrite="1"]')
        self.assertIsNone(page.evaluate("window.__hit || null"))
        self.assertEqual(page.locator("#views img").count(), 0)
        self.assertIn('<img src=x onerror="window.__hit=1"> grew 40%', page.inner_text("#trow-1"))

    def test_settings_change_mid_rehearsal(self):
        page = self.open()
        page.click('[data-view="rehearse"]')
        page.click('[data-clock="start"]')
        for _ in range(17):
            page.keyboard.press("ArrowRight")
        self.assertIn("Slide 18", page.inner_text("#clock"))
        page.click('[data-view="deck"]')
        page.click('[data-set="mode"][data-val="read"]')
        page.click('#view-deck details:has(#appendix) summary')
        page.select_option("#appendix", "10")
        page.click('[data-view="rehearse"]')
        page.wait_for_timeout(400)
        self.assertIn("Slide 9", page.inner_text("#clock"))
        page.keyboard.press("Escape")
        page.wait_for_selector("#rehearsals")

    def test_a_big_deck_stays_responsive(self):
        sys.path.insert(0, os.path.join(ROOT, "companion"))
        from ghostdeck.pptx_writer import build_pptx
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        slides = [{"layout": "content", "title": "Slide %d shows revenue grew %d%% in 2026" % (i, i % 40),
                   "bullets": ["Market worth \u00a3%dm" % (400 + i), "CAC of \u00a340 per user", (1, "Detail %d" % i)],
                   "notes": "Talk about slide %d. " % i * 12,
                   "chart": {"type": "bar", "categories": ["2024", "2025", "2026"], "series": [{"name": "Revenue", "values": [100, 120, 140]}]} if i % 5 == 0 else None}
                  for i in range(300)]
        path = build_pptx({"title": "Big deck", "slides": slides}, os.path.join(tmp, "big-deck.pptx"))
        page = self.open()
        start = page.evaluate("performance.now()")
        page.set_input_files("#fileInput", path)
        page.wait_for_function("document.querySelector('#deckChip').textContent.indexOf('big-deck.pptx') === 0", timeout=60000)
        took = page.evaluate("performance.now()") - start
        self.assertLess(took, 15000)
        for v in VIEWS:
            t0 = page.evaluate("performance.now()")
            page.click('[data-view="%s"]' % v)
            self.assertLess(page.evaluate("performance.now()") - t0, 2500, v)
        t0 = page.evaluate("performance.now()")
        page.click('[data-filter="status"][data-val="all"]')
        self.assertLess(page.evaluate("performance.now()") - t0, 2500)
        # the fix list draws the first rows and offers the rest
        rows = page.locator("#view-fixes ul.issues.stagger > li").count()
        self.assertEqual(rows, 60)
        more = page.locator('#view-fixes ul.issues.stagger ~ p [data-more="fixes"]')
        self.assertIn("more of", more.inner_text())
        more.click()
        self.assertEqual(page.locator("#view-fixes ul.issues.stagger > li").count(), 160)

    def test_print_the_review_pack_and_cue_cards(self):
        page = self.open()
        page.evaluate("window.print = () => { window.__printed = (window.__printed || 0) + 1; }")
        page.click('[data-view="fixes"]')
        page.click('[data-export="print"]')
        page.wait_for_function("window.__printed === 1")
        pack = page.inner_text("#printPack")
        self.assertIn("The storyline, title by title", pack)
        self.assertIn("Against the brief", pack)
        self.assertIn("Fix list", pack)
        page.emulate_media(media="print")
        self.assertTrue(page.is_visible("#printPack"))
        self.assertTrue(page.is_hidden("main"))
        page.emulate_media(media="screen")
        page.click('[data-view="rehearse"]')
        page.click('[data-export="cards"]')
        page.wait_for_function("window.__printed === 2")
        self.assertEqual(page.locator("#printPack .card").count(), 18)

    def test_settings_change_the_review(self):
        page = self.open()
        page.click('[data-set="mode"][data-val="read"]')
        page.click('[data-view="rehearse"]')
        self.assertIn("not timed", page.inner_text("#view-rehearse .verdict"))
        page.click('[data-view="deck"]')
        page.click('[data-set="mode"][data-val="live"]')
        page.click('[data-step="minutes"][data-by="1"]')
        page.click('[data-step="minutes"][data-by="1"]')
        page.click('[data-view="rehearse"]')
        self.assertIn("for a 12 min slot", page.inner_text("#view-rehearse .verdict"))

    def test_compare_with_an_earlier_version(self):
        page = self.open()
        page.click('[data-sample="v2"]')
        page.set_input_files("#compareInput", os.path.join(SAMPLES, "case-deck-v1.pptx"))
        page.wait_for_selector("#compareBlock")
        self.assertIn("fixed", page.inner_text("#compareBlock"))

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(width=390, height=844)
        for v in VIEWS:
            page.click('[data-view="%s"]' % v)
            page.wait_for_timeout(60)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, v)
            small = page.evaluate("""() => [...document.querySelectorAll('.btn, .out, .chip-btn, .status button, .thumb, .pick, .stepper button')]
                .filter(b => b.offsetParent && b.getBoundingClientRect().height < 44).map(b => b.textContent.trim().slice(0, 30))""")
            self.assertEqual(small, [], v)

    def test_content_is_visible_without_motion_and_when_printed(self):
        page = self.open()
        hidden = page.evaluate("""() => [...document.querySelectorAll('#view-deck .reveal')].filter(e => getComputedStyle(e).opacity !== '1').length""")
        self.assertEqual(hidden, 0)
        page.emulate_media(media="print")
        self.assertTrue(page.is_hidden(".hero"))

    def test_choosing_a_step_shows_its_top(self):
        for width, height in ((1280, 800), (390, 844)):
            page = self.open(width=width, height=height)
            head_js = """(v) => {
                const bars = document.querySelector('.topbar').offsetHeight + document.querySelector('#sorter').offsetHeight;
                return Math.round(document.querySelector('#view-' + v + ' .view-head').getBoundingClientRect().top - bars);
            }"""
            for v in ("story", "slides", "fixes", "numbers"):
                page.click('[data-view="%s"]' % v)
                page.wait_for_timeout(120)
                gap = page.evaluate(head_js, v)
                self.assertTrue(-2 <= gap <= 60, (width, v, gap))
                tab = page.evaluate("""(v) => { const t = document.querySelector('#tab-' + v).getBoundingClientRect(),
                    s = document.querySelector('.sorter-track').getBoundingClientRect(); return t.left >= s.left - 1 && t.right <= s.right + 1; }""", v)
                self.assertTrue(tab, (width, v))
                page.mouse.wheel(0, 1500)
                page.wait_for_timeout(60)

    def test_with_motion_on_nothing_stays_hidden_after_a_click(self):
        page = self.open(motion=True)
        hidden_js = """(sel) => [...document.querySelectorAll(sel + ' .reveal')].filter(e => {
            const r = e.getBoundingClientRect();
            return r.top < innerHeight && r.bottom > 0 && getComputedStyle(e).opacity === '0';
        }).length"""

        def settled(view):
            page.wait_for_timeout(900)
            self.assertEqual(page.evaluate(hidden_js, "#view-" + view), 0, view)

        page.click('[data-view="fixes"]')
        settled("fixes")
        page.locator("#view-fixes .status button").nth(1).click()
        settled("fixes")
        page.click('[data-filter="status"][data-val="all"]')
        settled("fixes")
        page.click('[data-view="slides"]')
        settled("slides")
        page.locator("#view-slides [data-slide]").nth(5).click()
        settled("slides")
        page.click('[data-view="story"]')
        settled("story")
        page.locator('#view-story [data-rewrite]').first.click()
        settled("story")
        # scrolling down still brings the rest in
        page.mouse.wheel(0, 2500)
        settled("story")


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class FrameTest(unittest.TestCase):
    """The portfolio site shows the app in an iframe; it must work there too."""

    def test_inside_frames(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copy(APP, os.path.join(tmp, "app.html"))
        shutil.copy(os.path.join(SAMPLES, "case-deck-v2.pptx"), os.path.join(tmp, "case-deck-v2.pptx"))
        with open(os.path.join(tmp, "host.html"), "w") as f:
            f.write('<!doctype html><title>host</title><iframe id="plain" src="app.html" width="1100" height="800"></iframe>'
                    '<iframe id="boxed" src="app.html" sandbox="allow-scripts allow-downloads" width="390" height="800"></iframe>')
        handler = lambda *a, **k: http.server.SimpleHTTPRequestHandler(*a, directory=tmp, **k)  # noqa: E731
        httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
        httpd.RequestHandlerClass.log_message = lambda *a: None
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.shutdown)
        port = httpd.server_address[1]
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(accept_downloads=True)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.goto("http://127.0.0.1:%d/host.html" % port)
            for fid in ("plain", "boxed"):
                frame = page.frame_locator("#" + fid)
                frame.locator("#view-deck .verdict").wait_for()
                frame.locator("#fileInput").set_input_files(os.path.join(tmp, "case-deck-v2.pptx"))
                frame.locator("#deckChip", has_text="case-deck-v2.pptx").wait_for(state="attached")
                frame.locator('[data-view="fixes"]').click()
                with page.expect_download() as info:
                    frame.locator('[data-export="csv"]').click()
                self.assertEqual(info.value.suggested_filename, "case-deck-v2-fix-list.csv")
            browser.close()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
