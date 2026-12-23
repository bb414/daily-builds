"""Drives the browser app in headless Chromium: every view, real file uploads,
downloads, saving and reopening, phone width and running inside a frame.

Skipped when Playwright for Python or its Chromium is not installed.
"""

import csv
import io
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
SAMPLE = os.path.join(ROOT, "data", "sample")

try:
    from playwright.sync_api import sync_playwright
    HAVE_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    HAVE_PLAYWRIGHT = False


@unittest.skipUnless(HAVE_PLAYWRIGHT, "Playwright for Python is not installed")
class AppInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("Chromium is not available: %s" % e)
        cls.url = "file://" + APP

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def page(self, width=1280, height=900, motion="reduce"):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion, accept_downloads=True)
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.requests = []
        page.on("request", lambda r: page.requests.append(r.url))
        page.goto(self.url)
        page.wait_for_selector("#view-moved h2")
        self.addCleanup(ctx.close)
        return page

    def download_text(self, page, click):
        with page.expect_download() as info:
            click()
        path = info.value.path()
        with open(path, encoding="utf-8-sig") as f:
            return info.value.suggested_filename, f.read()

    def test_opens_on_the_worked_sample_without_errors_or_requests(self):
        page = self.page()
        lede = page.inner_text("#heroLede")
        self.assertIn("£192,500", lede)
        self.assertIn("pushed into next year", lede)
        self.assertIn("1.2 times", lede)
        self.assertIn("£411,750 to £157,000", page.inner_text("#view-moved .lede"))
        for view in ["exports", "checks", "forecast", "pack", "moved"]:
            page.click("#tab-" + view)
            self.assertTrue(page.is_visible("#view-%s h2" % view))
        self.assertEqual(page.errors, [])
        self.assertEqual([u for u in page.requests if not u.startswith(("file:", "data:", "blob:"))], [])

    def test_static_hero_matches_what_the_app_computes(self):
        with open(APP, encoding="utf-8") as f:
            html = f.read()
        start = html.index('id="heroLede">') + len('id="heroLede">')
        static = html[start:html.index("</p>", start)]
        page = self.page()
        self.assertEqual(page.eval_on_selector("#heroLede", "e => e.innerHTML"), static)

    def test_bridge_rows_filter_the_deal_list(self):
        page = self.page()
        page.click('.bridge .row[data-flow="pushed"]')
        self.assertIn("Pushed out deals", page.inner_text("#view-moved .section h3"))
        self.assertEqual(page.locator("#view-moved .flow-group").count(), 1)
        self.assertEqual(page.locator("#view-moved .flow-group .move").count(), 9)
        page.keyboard.press("Tab")
        page.click('[data-act="flow-clear"]')
        self.assertGreater(page.locator("#view-moved .flow-group").count(), 1)

    def test_uploading_a_messy_report_pair_gives_the_same_bridge(self):
        page = self.page()
        page.click("#tab-exports")
        page.set_input_files("#filePick", [os.path.join(SAMPLE, "messy", "report-2026-11-30.csv"),
                                            os.path.join(SAMPLE, "messy", "report-2026-12-07.csv")])
        page.wait_for_function("document.querySelector('#view-moved:not([hidden]) .lede')")
        self.assertIn("£411,750 to £157,000", page.inner_text("#view-moved .lede"))
        page.click("#tab-exports")
        meta = page.inner_text("#view-exports .files")
        self.assertIn("Salesforce-style opportunity report", meta)
        self.assertIn("rows skipped", meta)
        page.click('[data-act="map-toggle"]')
        self.assertIn("Totals or footer row", page.inner_text("#view-exports .file-detail"))
        self.assertEqual(page.errors, [])

    def test_a_file_that_is_not_an_export_is_explained(self):
        page = self.page()
        page.click("#tab-exports")
        with tempfile.TemporaryDirectory() as d:
            junk = os.path.join(d, "shopping-list.csv")
            with open(junk, "w") as f:
                f.write("eggs\nmilk\nbread\n")
            broken = os.path.join(d, "broken.xlsx")
            with open(broken, "wb") as f:
                f.write(b"not really a workbook")
            page.set_input_files("#filePick", [junk, broken])
            page.wait_for_selector("#view-exports .warnings")
        text = page.inner_text("#view-exports")
        self.assertIn("broken.xlsx", text)
        self.assertIn("not a readable .xlsx", text)
        self.assertEqual(page.errors, [])

    def test_review_ticks_agree_a_change_and_crm_update(self):
        page = self.page()
        page.click("#tab-checks")
        before = page.inner_text(".progress p")
        page.locator('.issue [data-act="review"][data-val="discussed"]').first.click()
        self.assertNotEqual(page.inner_text(".progress p"), before)
        page.locator('.issue [data-act="agree-open"]').first.click()
        page.fill('form.agree input[name="close"]', "2027-02-26")
        page.fill('form.agree input[name="nextStep"]', "Call the finance director on Friday")
        page.click('form.agree button[type="submit"]')
        page.click("#tab-pack")
        name, text = self.download_text(page, lambda: page.click('[data-act="crm-update"]'))
        self.assertTrue(name.endswith("-crm-update.csv"))
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0][0], "Record ID")
        self.assertIn("Close Date", rows[0])
        self.assertIn("2027-02-26", rows[1])

    def test_every_download_in_the_pack(self):
        page = self.page()
        page.click("#tab-pack")
        for what, first in [("movements", "Deal"), ("checks", "Severity"), ("forecast", "Owner"), ("deals", "Deal ID")]:
            name, text = self.download_text(page, lambda: page.click('[data-act="csv"][data-what="%s"]' % what))
            self.assertTrue(name.endswith(what + ".csv"))
            self.assertEqual(next(csv.reader(io.StringIO(text)))[0], first)
        name, ics = self.download_text(page, lambda: page.click('[data-act="ics"]'))
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR"))
        self.assertIn("BEGIN:VEVENT", ics)
        name, eml = self.download_text(page, lambda: page.locator('[data-act="eml"]').first.click())
        self.assertTrue(name.endswith(".eml"))
        self.assertIn("X-Unsent: 1", eml)
        self.assertIn("Prepared", page.inner_text(".email-list"))

    def test_save_and_reopen_a_review(self):
        page = self.page()
        page.click("#tab-checks")
        page.locator('.issue [data-act="review"][data-val="fixed"]').first.click()
        name, text = self.download_text(page, lambda: page.click('.bar [data-act="save-project"]'))
        saved = json.loads(text)
        self.assertEqual(saved["app"], "what-moved")
        self.assertTrue(saved["review"])
        ticked = len(saved["review"])
        fresh = self.page()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            fresh.set_input_files("#projectPick", path)
        fresh.wait_for_function("document.querySelector('#toast.show')")
        fresh.click("#tab-checks")
        self.assertIn("%d of" % ticked, fresh.inner_text(".progress p"))

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.page(width=390, height=844)
        for view in ["moved", "exports", "checks", "forecast", "pack"]:
            page.click("#tab-" + view)
            page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            if view == "exports":
                for b in page.locator('[data-act="map-toggle"]').all()[:2]:
                    b.click()
                page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            width = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(width, 390, view)
        small = page.evaluate("""() => [...document.querySelectorAll('.bridge text, .fc-chart text')]
            .map(t => parseFloat(getComputedStyle(t).fontSize)).filter(s => s < 11).length""")
        self.assertEqual(small, 0)

    def test_the_biggest_change_has_the_first_sheet_to_itself(self):
        page = self.page()
        self.assertIn("−£192,500", page.inner_text("#heroBig"))
        self.assertIn("pushed into next year", page.inner_text("#heroBig"))
        page.click("#tab-forecast")
        self.assertFalse(page.is_visible("#heroBig"))
        self.assertIn("130500", page.inner_text("#formula") + page.inner_text("#statusSel").replace(",", ""))
        self.assertEqual(page.errors, [])

    def test_phone_shows_a_formula_when_a_figure_is_tapped(self):
        page = self.page(width=390, height=844)
        self.assertFalse(page.is_visible("#fbar"))
        page.click("#heroBig [data-cell]")
        self.assertIn("=43250+38500", page.inner_text("#formula"))
        page.click("#fxMore")
        self.assertFalse(page.is_visible("#fbar"))
        self.assertEqual(page.locator("#view-moved .flow-group[open]").count(), 1)
        small = page.evaluate("""() => [...document.querySelectorAll('body *')].filter(e => e.getClientRects().length &&
            [...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) && parseFloat(getComputedStyle(e).fontSize) < 12).length""")
        self.assertEqual(small, 0)

    def test_nothing_waits_hidden_for_motion(self):
        page = self.page(motion="no-preference")
        page.click("#tab-forecast")
        page.wait_for_timeout(50)
        hidden = page.evaluate("""() => [...document.querySelectorAll('.enter:not(.play)')]
            .filter(e => getComputedStyle(e).opacity !== '1').length""")
        self.assertEqual(hidden, 0)

    def test_works_inside_a_frame_with_uploads_and_downloads(self):
        with tempfile.TemporaryDirectory() as d:
            host = os.path.join(d, "host.html")
            with open(host, "w") as f:
                f.write('<!doctype html><title>host</title><iframe id="f" src="%s" style="width:1100px;height:900px"></iframe>' % self.url)
            ctx = self.browser.new_context(viewport={"width": 1200, "height": 1000}, reduced_motion="reduce", accept_downloads=True)
            self.addCleanup(ctx.close)
            page = ctx.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("file://" + host)
            frame = page.frame_locator("#f")
            frame.locator("#view-moved h2").wait_for()
            frame.locator("#tab-exports").click()
            frame.locator("#filePick").set_input_files([os.path.join(SAMPLE, "messy", "pipedrive-eu-2026-11-30.csv"),
                                                        os.path.join(SAMPLE, "messy", "pipedrive-eu-2026-12-07.csv")])
            frame.locator("#view-moved:not([hidden]) .lede").wait_for()
            self.assertIn("£411,750 to £157,000", frame.locator("#view-moved .lede").inner_text())
            frame.locator("#tab-pack").click()
            with page.expect_download() as info:
                frame.locator('[data-act="csv"][data-what="movements"]').click()
            self.assertTrue(info.value.suggested_filename.endswith("movements.csv"))
            self.assertEqual(errors, [])

    def test_exported_files_open_in_the_programs_they_are_for(self):
        import email
        from email import policy
        page = self.page()
        page.click("#tab-pack")
        with page.expect_download() as info:
            page.click('[data-act="ics"]')
        with open(info.value.path(), "rb") as f:
            raw = f.read()
        lines = raw.split(b"\r\n")
        self.assertEqual(lines[0], b"BEGIN:VCALENDAR")
        self.assertEqual(lines[-2], b"END:VCALENDAR")
        self.assertTrue(all(len(l) <= 75 for l in lines), "lines must fold at 75 octets")
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))
        self.assertEqual(raw.count(b"BEGIN:VEVENT"), raw.count(b"END:VEVENT"))
        for l in lines:
            if l.startswith(b"DTSTART"):
                self.assertRegex(l.decode(), r"^DTSTART;VALUE=DATE:\d{8}$")
        with page.expect_download() as info:
            page.locator('[data-act="eml"]').first.click()
        with open(info.value.path(), "rb") as f:
            msg = email.message_from_binary_file(f, policy=policy.default)
        self.assertEqual(msg["X-Unsent"], "1")
        self.assertIn("Pipeline review", msg["Subject"])
        body = msg.get_content()
        self.assertTrue(body.startswith("Hi "))
        self.assertIn("> ", body)

    def test_every_control_has_a_name(self):
        page = self.page()
        missing = []
        for view in ["exports", "moved", "checks", "forecast", "pack"]:
            page.click("#tab-" + view)
            page.evaluate("document.querySelectorAll('details').forEach(d => d.open = true)")
            missing += page.evaluate("""() => [...document.querySelectorAll('button, input:not([type=hidden]), select, textarea, [role=button]')]
                .filter(e => e.offsetParent !== null || e.closest('.bridge'))
                .filter(e => {
                  const own = (e.getAttribute('aria-label') || e.textContent || '').trim();
                  const lab = e.id && document.querySelector('label[for="' + e.id + '"]');
                  return !own && !e.closest('label') && !lab && !e.getAttribute('placeholder');
                }).map(e => e.outerHTML.slice(0, 80))""")
        self.assertEqual(missing, [])

    def test_the_same_file_twice_is_not_counted_twice(self):
        page = self.page()
        page.click("#tab-exports")
        f = os.path.join(SAMPLE, "weekly", "deals-2026-12-07.csv")
        page.set_input_files("#filePick", [f])
        page.wait_for_selector("#toast.show")
        page.set_input_files("#filePick", [f])
        page.wait_for_selector("#view-exports .warnings")
        self.assertIn("already loaded", page.inner_text("#view-exports .warnings"))
        self.assertEqual(page.locator("#view-exports .file").count(), 1)

    def test_the_narrowest_phones_keep_the_tabs_on_the_screen(self):
        for width in (320, 360):
            ctx = self.browser.new_context(viewport={"width": width, "height": 700}, is_mobile=True, has_touch=True, reduced_motion="reduce")
            self.addCleanup(ctx.close)
            page = ctx.new_page()
            page.goto(self.url)
            page.wait_for_selector("#view-moved h2")
            for view in ["exports", "moved", "checks", "forecast", "pack"]:
                page.tap("#tab-" + view, timeout=4000)
                self.assertEqual(page.evaluate("innerWidth"), width, view)

    HEAD = "Opportunity Name,Owner,Stage,Amount,Close Date\n"

    def own_pair(self, page):
        """Two exports whose names carry no year, so both take the day they were saved."""
        with tempfile.TemporaryDirectory() as d:
            for name, close in (("pipeline-one.csv", "22/12/2026"), ("pipeline-two.csv", "29/01/2027")):
                with open(os.path.join(d, name), "w") as f:
                    f.write(self.HEAD + "Harbour survey,Leah Okafor,Proposal,18500,%s\nLift repairs,Rhys Mallory,Negotiation,9200,18/12/2026\n" % close)
                os.utime(os.path.join(d, name), (1798000000, 1798000000))
            page.set_input_files("#filePick", [os.path.join(d, "pipeline-one.csv"), os.path.join(d, "pipeline-two.csv")])
            page.wait_for_selector("#toast.show")

    def test_two_exports_with_one_date_ask_for_the_dates(self):
        page = self.page()
        self.own_pair(page)
        self.assertIn("Check the dates", page.inner_text("#toast"))
        self.assertTrue(page.is_visible("#view-exports .is-from [data-file-date]"))
        page.click("#tab-moved")
        self.assertIn("wrong way round", page.inner_text("#view-moved .warnings"))
        page.click('#view-moved .warnings [data-act="go"]')
        box = page.locator("#view-exports .is-from [data-file-date]")
        box.click(position={"x": 14, "y": 15})
        page.keyboard.type("12152026")          # a part at a time, as a person types it
        self.assertEqual(page.evaluate("document.activeElement.type"), "date")
        page.keyboard.press("Enter")
        page.wait_for_function("document.querySelector('#toast').textContent.includes('Dates set')")
        self.assertEqual(page.evaluate("WhatMoved.state.r.A.date"), "2026-12-15")
        page.click("#tab-moved")
        self.assertEqual(page.locator("#view-moved .warnings").count(), 0)
        self.assertEqual(page.errors, [])

    def test_a_change_keeps_the_section_open_and_your_place(self):
        page = self.page()
        page.click("#tab-exports")
        page.click("summary:has-text('Targets')")
        first = page.locator('#view-exports .target-grid [data-target]').last
        first.fill("300000")
        page.locator('#view-exports .target-grid [data-target="Tom Whitlock"]').fill("76000")
        page.keyboard.press("Tab")
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-target')"), "_team")
        self.assertTrue(page.locator('#view-exports .target-grid [data-target="Tom Whitlock"]').is_visible())
        page.click("#tab-checks")
        page.locator('.issue [data-act="review"][data-val="discussed"]').first.focus()
        page.keyboard.press("Enter")
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-val')"), "discussed")
        # A click straight after typing is not lost to the redraw.
        page.click("#tab-forecast")
        page.locator("#view-forecast [data-target]").first.fill("71000")
        page.click("#tab-pack")
        self.assertTrue(page.is_visible("#view-pack h2"))
        self.assertEqual(page.evaluate("WhatMoved.state.project.settings.targets['Aisha Kamara']"), 71000)

    def test_targets_and_unreadable_files_are_named_for_what_they_are(self):
        page = self.page()
        with tempfile.TemporaryDirectory() as d:
            paint, targets = os.path.join(d, "paint.csv"), os.path.join(d, "targets.csv")
            with open(paint, "w") as f:
                f.write("Colour,Count\nred,3\nblue,4\n")
            with open(targets, "w") as f:
                f.write("Rep,Target\nLeah Okafor,30000\nRhys Mallory,40000\n")
            page.set_input_files("#filePick", paint)
            page.wait_for_selector("#toast.show")
            self.assertIn("No deals found in paint.csv", page.inner_text("#toast"))
            self.own_pair(page)
            page.set_input_files("#filePick", targets)
            page.wait_for_function("document.querySelector('#toast').textContent.includes('Targets read')")
        self.assertTrue(page.is_visible("#view-forecast h2"))

    def test_going_back_to_the_sample_or_removing_a_file_can_be_undone(self):
        page = self.page()
        self.own_pair(page)
        page.click('#view-exports [data-act="load-sample"]')
        self.assertIn("£192,500", page.inner_text("#heroBig"))
        page.click("#toast .link")
        self.assertEqual(page.locator("#view-exports .file").count(), 2)
        page.locator('#view-exports [data-act="remove-file"]').first.click()
        self.assertEqual(page.locator("#view-exports .file").count(), 1)
        page.click("#toast .link")
        self.assertEqual(page.locator("#view-exports .file").count(), 2)


if __name__ == "__main__":
    unittest.main()
