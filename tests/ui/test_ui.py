"""Drives the built app in headless Chromium with Playwright and does the job for real:
opens files, fixes what Check raises, saves calendars, opens the saved files, works inside
a frame and at phone width, and makes no network requests.

    python3 -m unittest tests/ui/test_ui.py

Skipped when Playwright is not installed.
"""

import io
import os
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
SAMPLES = os.path.join(ROOT, "samples")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

try:
    import icalendar
except ImportError:  # pragma: no cover
    icalendar = None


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

    def page(self, width=1280, height=800, motion=False):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True,
                                       reduced_motion="no-preference" if motion else "reduce")
        page = ctx.new_page()
        page.errors, page.requests = [], []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: page.requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(APP)
        page.wait_for_timeout(300)
        self.addCleanup(ctx.close)
        return page

    def tearDown(self):
        pass

    def assertClean(self, page):
        self.assertEqual(page.errors, [], "console errors")
        self.assertEqual(page.requests, [], "network requests")

    def download(self, page, click):
        with page.expect_download() as d:
            click()
        path = d.value.path()
        with open(path, "rb") as f:
            return d.value.suggested_filename, f.read()

    def test_opens_worked_through(self):
        p = self.page()
        self.assertIn("9", p.text_content("#n-send"))
        self.assertIn("Priya Shah", p.text_content(".who-name"))
        self.assertEqual(p.locator("#lifted .block").count(), 5)
        self.assertIn("9 hours between shifts", p.text_content(".who-flag"))
        # the highlighter and the biro ring are drawn
        self.assertEqual(p.locator("#marks-under path").count(), 1)
        self.assertEqual(p.locator("#marks .ring path").count(), 1)
        self.assertClean(p)

    def test_pick_another_person(self):
        p = self.page()
        p.click("#grid button.who:has-text('Callum Reid')")
        self.assertIn("Callum Reid", p.text_content(".who-name"))
        self.assertEqual(p.locator("#lifted .block").count(), 6)
        self.assertClean(p)

    def test_fix_the_unknown_code(self):
        p = self.page()
        p.click("#tab-check")
        self.assertIn("Code \u201cST\u201d has no times", p.text_content("#findings"))
        p.fill(".finding.fix input >> nth=0", "17:00")
        p.fill(".finding.fix input >> nth=1", "21:00")
        p.fill(".finding.fix input >> nth=2", "Stocktake")
        p.click(".finding.fix button:has-text('Set the times')")
        self.assertNotIn("has no times", p.text_content("#findings"))
        self.assertEqual(p.text_content("#n-check").strip(), "1")
        self.assertClean(p)

    def test_weekday_fix_moves_the_fixture(self):
        p = self.page()
        p.select_option("#pack", "fixtures")
        p.click("#tab-check")
        p.click("button:has-text('Move to Sat 13 Feb')")
        self.assertNotIn("the day and the date disagree", p.text_content("#findings"))
        self.assertClean(p)

    def test_send_everyone_and_open_the_files(self):
        p = self.page()
        p.click("#tab-send")
        name, data = self.download(p, lambda: p.click("#send-go .btn-ink"))
        self.assertTrue(name.endswith("-calendars.zip"))
        z = zipfile.ZipFile(io.BytesIO(data))
        names = z.namelist()
        self.assertIn("priya-shah.ics", names)
        self.assertIn("messages.txt", names)
        self.assertEqual(len([n for n in names if n.endswith(".ics")]), 9)
        self.assertIn("Hi Priya, here are your shifts", z.read("messages.txt").decode())
        if icalendar:
            cal = icalendar.Calendar.from_ical(z.read("priya-shah.ics"))
            self.assertEqual(len([c for c in cal.walk("VEVENT")]), 5)
        # the ending says what was made, and the blocks are inked
        self.assertIn("Saved", p.text_content("#done"))
        p.click("#tab-sheet")
        self.assertGreater(p.locator("#lifted .block.inked").count(), 0)
        self.assertClean(p)

    def test_spreadsheet_and_csv_outputs(self):
        p = self.page()
        p.click("#tab-send")
        p.check("input[name=dest][value=sheet]")
        name, data = self.download(p, lambda: p.click("#send-go .btn-ink"))
        self.assertTrue(name.endswith(".xlsx"))
        self.assertTrue(zipfile.ZipFile(io.BytesIO(data)).read("xl/workbook.xml"))
        name, data = self.download(p, lambda: p.click("text=Google Calendar CSV"))
        self.assertIn("Subject,Start Date,Start Time", data.decode("utf-8-sig").splitlines()[0])
        name, data = self.download(p, lambda: p.click("text=The corrected rota (.xlsx)"))
        self.assertTrue(name.endswith("checked-rota.xlsx"))
        self.assertClean(p)

    def test_changes_update_file(self):
        p = self.page()
        p.click("#tab-changes")
        self.assertIn("7 changes for 6 people", p.text_content("#changes-title"))
        name, data = self.download(p, lambda: p.click("button:has-text('Save Tom Okafor\u2019s update')"))
        text = data.decode()
        self.assertIn("SEQUENCE:1", text)
        self.assertIn("10:00", p.text_content(".change"))
        self.assertClean(p)

    def test_open_own_file_and_paste(self):
        p = self.page()
        p.set_input_files("#file-input", os.path.join(SAMPLES, "consulting-society-term-card.csv"))
        p.wait_for_timeout(400)
        self.assertIn("consulting-society-term-card.csv", p.text_content("#files"))
        self.assertIn("17", p.text_content("#paper-cap"))
        p.click("#paste-btn")
        p.fill("#paste-text", "Sat 9 Jan 2027  v Hove (H)  KO 2.30pm\nSat 16 Jan 2027  v Lewes (A)  KO 2pm")
        p.click("#paste-go")
        p.wait_for_timeout(300)
        self.assertIn("2 entries", p.text_content("#paper-cap"))
        self.assertClean(p)

    def test_new_version_becomes_the_comparison(self):
        p = self.page()
        p.set_input_files("#file-input", os.path.join(SAMPLES, "rota-w-c-4-jan-2027-draft.xlsx"))
        p.wait_for_timeout(400)
        p.set_input_files("#file-input", os.path.join(SAMPLES, "rota-w-c-4-jan-2027.xlsx"))
        p.wait_for_timeout(400)
        # the draft steps back instead of doubling every shift
        self.assertIn("7 changes for 6 people", p.text_content("#changes-title"))
        self.assertEqual(p.locator("#files .file-tab").count(), 1)
        self.assertIn("9", p.text_content("#n-send"))
        self.assertClean(p)

    def test_open_decisions_flagged_at_send(self):
        p = self.page()
        p.click("#tab-send")
        self.assertIn("still open", p.text_content("#send-warn"))
        self.assertClean(p)

    def test_bad_file_explained(self):
        p = self.page()
        p.set_input_files("#file-input", os.path.join(SAMPLES, "awkward", "not-a-schedule.csv"))
        p.wait_for_timeout(300)
        self.assertIn("No dates", p.text_content("#paper"))
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as f:
            f.write(b"%PDF-1.7\n%junk")
        self.addCleanup(os.unlink, f.name)
        p.set_input_files("#file-input", f.name)
        p.wait_for_timeout(300)
        self.assertIn("copy it and paste it", p.text_content("#paper"))
        self.assertClean(p)

    def test_edit_by_hand(self):
        p = self.page()
        p.locator("#lifted .block").filter(has_text="Early").last.click()
        p.fill("#editor input[inputmode=numeric] >> nth=0", "10:00")
        p.fill("#editor input[inputmode=numeric] >> nth=1", "18:00")
        p.click("#editor .btn-ink")
        self.assertEqual(p.locator(".who-flag").count(), 0)
        self.assertEqual(p.locator("#lifted .block.hand").count(), 1)
        self.assertClean(p)

    def test_hours_view(self):
        p = self.page()
        p.select_option("#pack", "hours")
        p.click("#tab-hours")
        self.assertIn("27h 15m", p.text_content("#hours-title"))
        name, data = self.download(p, lambda: p.click("text=Save these hours (CSV)"))
        self.assertIn("Fernside Caf\u00e9", data.decode("utf-8-sig"))
        self.assertClean(p)

    def test_every_view_at_phone_width_fits(self):
        p = self.page(390, 844)
        for view in ("sheet", "check", "send", "changes", "hours"):
            p.click("#tab-" + view)
            p.wait_for_timeout(150)
            width = p.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(width, 392, view)
        self.assertClean(p)

    def test_motion_is_interruptible(self):
        p = self.page(motion=True)
        for name in ("Tom Okafor", "Mei Lin Tan", "Priya Shah", "Callum Reid"):
            p.click("#grid button.who:has-text('%s')" % name)
        self.assertIn("Callum Reid", p.text_content(".who-name"))
        p.click("#tab-check")
        p.click("#tab-sheet")
        self.assertClean(p)

    def test_works_inside_a_frame(self):
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False) as f:
            f.write('<!DOCTYPE html><html><body><iframe id="f" src="%s" style="width:1100px;height:800px"></iframe></body></html>' % APP)
        self.addCleanup(os.unlink, f.name)
        ctx = self.browser.new_context(accept_downloads=True, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("file://" + f.name)
        page.wait_for_timeout(600)
        frame = page.frame_locator("#f")
        self.assertIn("Priya Shah", frame.locator(".who-name").text_content())
        frame.locator("#file-input").set_input_files(os.path.join(SAMPLES, "fixtures-2nd-xv-pasted.txt"))
        page.wait_for_timeout(400)
        self.assertIn("Fenwick Vale RFC 2nd XV", frame.locator(".who-name").text_content())
        with page.expect_download() as d:
            frame.locator(".who-card .btn-ink").click()
        self.assertTrue(d.value.suggested_filename.endswith(".ics"))
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
