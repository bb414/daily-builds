"""Drives the real app in headless Chromium (Playwright for Python).

    python3 -m unittest tests/test_ui.py      (from the project folder)

Skips itself if Playwright or its browser is not installed.
"""
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def data(*parts):
    return os.path.join(ROOT, "data", *parts)


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("No browser for Playwright: %s" % exc)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, url=APP, motion="reduce"):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion, accept_downloads=True)
        page = ctx.new_page()
        page.errors = []
        page.requests = []
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("request", lambda r: page.requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url)
        page.wait_for_selector(".board-table")
        self.addCleanup(ctx.close)
        return page

    def test_opens_on_the_sample_worked_through(self):
        page = self.open()
        self.assertIn("Wednesday 9 December at 09:00", page.inner_text("#hero-detail"))
        self.assertIn("53 days before", page.inner_text("#hero-detail"))
        rows = page.query_selector_all("#board .board-table tbody tr")
        self.assertEqual(len(rows), 7)
        self.assertIn("Harbourline", rows[0].inner_text())
        self.assertIn("Harbourline", page.text_content("#scene-rows"))
        self.assertEqual(page.errors, [])
        self.assertEqual(page.requests, [], "the app must not fetch anything")

    def test_every_view_renders_and_fits_a_phone(self):
        for width in (1280, 390):
            page = self.open(width=width)
            for tab in ["departures", "programmes", "referees", "statements", "documents", "arrivals", "pack"]:
                page.click("#tab-" + tab)
                self.assertTrue(page.is_visible("#view-" + tab))
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width, tab)
            self.assertEqual(page.errors, [])

    def test_keyboard_moves_between_tabs(self):
        page = self.open()
        page.focus("#tab-departures")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.evaluate("document.activeElement.id"), "tab-programmes")
        self.assertTrue(page.is_visible("#view-programmes"))
        page.keyboard.press("End")
        self.assertTrue(page.is_visible("#view-pack"))

    def test_board_row_opens_the_programme_and_its_source(self):
        page = self.open()
        page.click("#board .board-table tbody tr >> nth=0")
        self.assertTrue(page.is_visible("#view-programmes"))
        self.assertIn("MSc Applied Artificial Intelligence", page.inner_text(".detail-title"))
        self.assertIn("This date binds you", page.inner_text(".dates-table"))

    def test_changing_funding_moves_the_binding_date(self):
        page = self.open()
        page.uncheck("#set-funding")
        self.assertIn("Lowmont", page.inner_text("#board .board-table tbody tr >> nth=0"))
        page.check("#set-funding")
        self.assertIn("Harbourline", page.inner_text("#board .board-table tbody tr >> nth=0"))

    def test_ticking_a_task_is_kept_after_reload(self):
        page = self.open()
        task = page.get_attribute(".todo input[type=checkbox]:not(:checked)", "data-task")
        page.click('[data-task="%s"]' % task)
        page.wait_for_timeout(400)
        page.reload()
        page.wait_for_selector(".board-table")
        self.assertTrue(page.evaluate("(id) => !!FinalCallUI.state.project.done[id]", task))
        self.assertNotIn(task, [t.get_attribute("data-task") for t in page.query_selector_all(".todo input:not(:checked)")])

    def import_files(self, page, paths):
        page.click("#tab-programmes")
        with page.expect_file_chooser() as fc:
            page.click("#drop .btn >> text=Choose files")
        fc.value.set_files(paths)
        page.wait_for_selector(".problems")

    def test_bringing_your_own_pages_starts_your_own_plan(self):
        page = self.open()
        self.import_files(page, [data("messy", "eastreach-saved-as-single-file.mhtml"), data("sample", "pages", "lowmont-msc-management-technology.txt")])
        page.wait_for_timeout(200)
        self.assertEqual(len(page.query_selector_all(".ticket")), 2)
        self.assertIn("Read 2 pages", page.inner_text(".problems"))
        self.assertIn("Eastreach University", page.inner_text(".tickets"))
        self.assertIn("Your plan", page.inner_text("#plan-label"))
        page.click("#tab-departures")
        self.assertEqual(len(page.query_selector_all("#board .board-table tbody tr")), 2)
        self.assertEqual(page.errors, [])

    def test_a_tab_always_opens_its_view_at_the_top(self):
        page = self.open(width=390, height=844)
        page.click("#tab-programmes")
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        page.click("#tab-departures")
        page.wait_for_timeout(100)
        self.assertGreaterEqual(page.evaluate("document.querySelector('#view-departures').getBoundingClientRect().top"), 0)

    def test_a_date_can_be_typed_and_tab_moves_on(self):
        page = self.open()
        page.click("#tab-programmes")
        box = page.locator(".dates-table input[type=date]").first
        key = box.get_attribute("id")
        # what a bare date box makes of the same keys, whichever order this browser puts day and month in
        page.evaluate("() => { const i = document.createElement('input'); i.type = 'date'; i.id = 'bare'; i.value = '2027-01-31'; document.body.append(i); i.focus(); }")
        page.keyboard.type("03042027", delay=20)
        bare = page.input_value("#bare")
        page.evaluate("document.querySelector('#bare').remove()")
        box.focus()
        page.keyboard.type("03042027", delay=20)
        page.keyboard.press("Tab")
        page.wait_for_timeout(100)
        self.assertEqual(page.input_value("#" + key), bare)
        self.assertIn(bare, page.evaluate("FinalCallUI.state.project.programmes.flatMap(p => p.dates.map(d => d.date))"))
        self.assertNotEqual(page.evaluate("document.activeElement.tagName"), "BODY", "Tab keeps your place")

    def test_a_fold_stays_open_and_tab_moves_to_the_next_field(self):
        page = self.open()
        page.click("#tab-programmes")
        page.click("details.fold summary >> text=Names, country and time zone")
        page.locator("[id^=pe-inst-]").fill("Another University")
        page.keyboard.press("Tab")
        page.wait_for_timeout(100)
        self.assertTrue(page.is_visible("[id^=pe-country-]"))
        self.assertTrue(page.evaluate("document.activeElement.id").startswith("pe-country-"))

    def test_a_press_straight_after_typing_is_not_lost(self):
        page = self.open()
        page.click("#tab-referees")
        before = page.locator("[id^=r-name-]").count()
        page.locator("[id^=r-name-]").first.click()
        page.keyboard.type("X")
        page.click("[data-action=add-ref]")
        page.wait_for_timeout(100)
        self.assertEqual(page.locator("[id^=r-name-]").count(), before + 1)

    def test_your_own_plan_says_what_its_dates_assume(self):
        page = self.open()
        self.import_files(page, [data("messy", "eastreach-saved-as-single-file.mhtml")])
        self.assertIn("needs no funding", page.inner_text(".next-step"))
        page.click("[data-action=open-you]")
        self.assertEqual(page.evaluate("document.activeElement.id"), "pf-name")
        page.check("#pf-funding")
        self.assertTrue(page.is_checked("#set-funding") or page.evaluate("FinalCallUI.state.project.profile.needFunding"))
        self.assertEqual(page.locator(".next-step").count(), 0)

    def test_messy_tracker_word_draft_and_exam_calendar(self):
        page = self.open()
        self.import_files(page, [data("messy", "tracker-excel-semicolons.csv"), data("messy", "strathlinn-personal-statement.docx"), data("sample", "exam-timetable.ics"), data("messy", "not-a-page.bin")])
        text = page.inner_text(".problems")
        self.assertIn("columns read as", text)
        self.assertIn("next spring", text)
        self.assertIn("No university or programme name", text)
        self.assertIn("1 statement draft", text)
        self.assertIn("2 busy periods", text)
        self.assertIn("not-a-page.bin", text)
        page.click("#tab-statements")
        self.assertIn("strathlinn-personal-statement", page.inner_text("#view-statements"))
        self.assertEqual(page.errors, [])

    def test_a_third_applicant_from_scratch(self):
        fx = os.path.join(ROOT, "tests", "fixtures", "third-applicant")
        files = [os.path.join(fx, "pages", f) for f in sorted(os.listdir(os.path.join(fx, "pages")))]
        files += [os.path.join(fx, "tracker.csv"), os.path.join(fx, "referees.csv"), os.path.join(fx, "drafts", "lough-carrig-personal-statement.md")]
        page = self.open(width=390, height=844)
        self.import_files(page, files)
        text = page.inner_text(".problems")
        self.assertIn("Read 5 pages", text)
        self.assertIn("2 referees", text, "a referee whose role mentions a programme is still a referee")
        self.assertNotIn("No header row", text)
        self.assertIn("read as 1 May 2027 (day first)", text, "a tracker date that reads both ways is still flagged, in words")
        page.click("#tab-departures")
        board = page.inner_text("#board")
        self.assertIn("Lough Carrig", board)
        self.assertNotIn("Postgraduate taught", board)
        self.assertEqual(len(page.query_selector_all("#board .board-table tbody tr")), 6)
        page.click("#tab-programmes")
        page.click("#you > summary")
        box = page.evaluate("document.querySelector('#pf-taught').getBoundingClientRect().width")
        self.assertGreater(box, 0)
        self.assertLessEqual(box, 24, "a checkbox is a checkbox, not a full-width field")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertEqual(page.errors, [])

    def test_details_typed_on_the_sample_come_into_your_own_plan(self):
        page = self.open()
        page.click("#tab-programmes")
        page.click("#you > summary")
        page.select_option("#pf-home", "India")
        page.fill("#pf-name", "Ishaan Varghese-Lund")
        page.dispatch_event("#pf-name", "change")
        fx = os.path.join(ROOT, "tests", "fixtures", "fourth-applicant", "pages")
        self.import_files(page, [os.path.join(fx, "rideau-valley-meng-water-resources.txt")])
        prof = page.evaluate("FinalCallUI.state.project.profile")
        self.assertEqual(prof["homeCountry"], "India")
        self.assertEqual(prof["name"], "Ishaan Varghese-Lund")
        self.assertNotEqual(prof["degree"].get("subject"), "BSc Business and Management", "the sample student's own details stay behind")
        self.assertEqual(page.errors, [])

    def test_dropping_a_newer_copy_of_a_page_shows_what_moved(self):
        page = self.open()
        self.import_files(page, [data("messy", "aldermoor-msc-ai-for-business-resaved.html")])
        text = page.inner_text(".problems")
        self.assertIn("Aldermoor University was already in your plan", text)
        self.assertIn("Round 2 deadline moved", text)
        self.assertIn("up to 800 words", text)
        self.assertEqual(len(page.query_selector_all(".ticket")), 7, "updated, not added twice")
        self.assertIn("Sample plan", page.inner_text("#plan-label"), "a re-read of a sample page is not a new plan")

    def test_arrivals_tracks_the_offer_and_the_waiting(self):
        page = self.open()
        page.click("#tab-arrivals")
        text = page.inner_text("#view-arrivals")
        self.assertIn("1 offer and 1 application waiting to hear", text)
        self.assertIn("Reply to Strathlinn by Fri 15 Jan", text)
        self.assertIn("Conditional on 2:1 (on track)", text)
        self.assertIn("\u00a327,450", text)
        page.fill("#of-sch-" + page.get_attribute("[data-field='offer.scholarship.amount']", "data-prog"), "5000")
        page.keyboard.press("Tab")
        page.wait_for_timeout(200)
        self.assertIn("\u00a322,450", page.inner_text("#view-arrivals"))
        self.assertEqual(page.errors, [])

    def test_planning_the_cut_makes_a_draft_that_fits(self):
        page = self.open()
        page.click("#tab-statements")
        plan = "#view-statements .result:has(h4:text-is('Harbourline')) .cutplan"
        page.click(plan + " summary")
        self.assertIn("Plan the cut to 500 words", page.inner_text(plan))
        self.assertIn("Cut paragraph", page.inner_text(plan))
        page.click("[data-action=save-cut] >> nth=0")
        page.wait_for_timeout(200)
        text = page.inner_text("#view-statements")
        self.assertIn("(cut for Harbourline)", text)
        drafts = page.query_selector_all("#view-statements .draft")
        self.assertEqual(len(drafts), 4)
        self.assertNotIn("over the limit", drafts[-1].inner_text())
        self.assertEqual(page.errors, [])

    def test_pasting_a_page(self):
        page = self.open()
        page.click("#tab-programmes")
        with open(data("sample", "pages", "halvorsen-ms-technology-management.txt"), encoding="utf-8") as fh:
            page.fill("#paste-box", fh.read())
        page.click("text=Read this page")
        page.wait_for_selector(".ticket")
        self.assertIn("Halvorsen", page.inner_text(".detail-inst"))
        self.assertIn("Priority", page.inner_text(".dates-table"))

    def test_downloads_are_real_files(self):
        page = self.open()
        page.click("#tab-pack")
        with page.expect_download() as dl:
            page.click("text=Download the calendar")
        path = dl.value.path()
        with open(path, encoding="utf-8", newline="") as fh:
            ics = fh.read()
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertIn("applications.ics", page.inner_text("#stub"))
        with page.expect_download() as dl2:
            page.click("[data-action=dl-tracker]")
        with open(dl2.value.path(), encoding="utf-8-sig") as fh:
            self.assertTrue(fh.read().startswith("Institution,Programme,Status"))

    def test_save_and_reopen_a_plan(self):
        page = self.open()
        page.click("#tab-pack")
        with page.expect_download() as dl:
            page.click("[data-action=save-plan] >> nth=-1")
        saved = dl.value.path()
        with open(saved, encoding="utf-8") as fh:
            plan = json.loads(fh.read())
        self.assertEqual(plan["app"], "final-call")
        page.click("[data-action=new-plan]")
        self.assertEqual(len(page.query_selector_all("#board .board-table tbody tr")), 0)
        with page.expect_file_chooser() as fc:
            page.click(".top-actions >> text=Open a plan")
        fc.value.set_files(saved)
        page.wait_for_timeout(300)
        page.click("#tab-departures")
        self.assertEqual(len(page.query_selector_all("#board .board-table tbody tr")), 7)

    def test_a_bad_plan_file_gets_a_plain_message(self):
        page = self.open()
        bad = os.path.join(tempfile.mkdtemp(), "plan.json")
        with open(bad, "w") as fh:
            fh.write('{"hello": 1}')
        with page.expect_file_chooser() as fc:
            page.click(".top-actions >> text=Open a plan")
        fc.value.set_files(bad)
        page.wait_for_timeout(300)
        self.assertIn("not a Final call plan", page.inner_text("#toast"))

    def test_works_inside_a_frame(self):
        folder = tempfile.mkdtemp()
        host = os.path.join(folder, "host.html")
        with open(host, "w") as fh:
            fh.write('<!doctype html><title>host</title><iframe id="f" src="%s" style="width:1100px;height:900px"></iframe>' % APP)
        ctx = self.browser.new_context(viewport={"width": 1200, "height": 1000}, reduced_motion="reduce", accept_downloads=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("file://" + host)
        frame = page.frame_locator("#f")
        frame.locator("#board .board-table").wait_for()
        frame.locator("#tab-programmes").click()
        with page.expect_file_chooser() as fc:
            frame.locator("#drop .btn >> text=Choose files").click()
        fc.value.set_files(data("sample", "pages", "wealdbridge-ma-ai-policy.md"))
        frame.locator(".ticket").first.wait_for()
        frame.locator("#tab-pack").click()
        with page.expect_download() as dl:
            frame.locator("text=Download the calendar").click()
        with open(dl.value.path(), encoding="utf-8", newline="") as fh:
            self.assertTrue(fh.read().startswith("BEGIN:VCALENDAR\r\n"))
        self.assertEqual(errors, [])

    def test_nothing_is_hidden_with_motion_on(self):
        page = self.open(motion="no-preference")
        page.wait_for_timeout(900)
        page.mouse.wheel(0, 2400)
        page.wait_for_timeout(900)
        hidden = page.evaluate("""Array.from(document.querySelectorAll('.view:not([hidden]) .section, .board-table tbody tr')).filter(e => parseFloat(getComputedStyle(e).opacity) < 0.99).length""")
        self.assertEqual(hidden, 0)


if __name__ == "__main__":
    unittest.main()
