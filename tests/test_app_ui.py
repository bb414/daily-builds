"""Drives the browser app in headless Chromium with Playwright.

Skipped if Playwright for Python or a Chromium browser is not available
(pip install -r requirements-dev.txt, then python -m playwright install chromium).
"""

import os
import pathlib
import tempfile
import unittest

from helpers import APP

from stairstep import model, report

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

URL = pathlib.Path(APP).as_uri()


@unittest.skipUnless(sync_playwright, "Playwright for Python is not installed")
class AppTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("No Chromium browser available: %s" % exc)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900):
        context = self.browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        self.problems = []
        page.on("console", lambda m: m.type == "error" and self.problems.append("console: " + m.text))
        page.on("pageerror", lambda e: self.problems.append("page error: %s" % e))
        page.on("request", lambda r: r.url.startswith(("file:", "data:", "blob:")) or self.problems.append("network: " + r.url))
        page.goto(URL)
        page.wait_for_selector(".stairs")
        return page

    def settled(self, page):
        """Waits for the recalculation a change has just started (the status line says so at once)."""
        page.wait_for_function("document.getElementById('status').textContent.startsWith('Updated')")

    def unlabelled(self, page):
        return page.evaluate("""() => [...document.querySelectorAll('button, input, select, a[href]')].filter((el) => {
            const name = (el.getAttribute('aria-label') || '') + (el.labels && el.labels.length ? el.labels[0].textContent : '') + el.textContent;
            return !name.trim();
          }).map((el) => el.outerHTML.slice(0, 80))""")

    def test_loads_and_matches_the_python_numbers(self):
        page = self.open()
        r = model.run({})["results"]
        self.assertIn(report.headline(r), page.locator(".headline").inner_text())
        values = page.locator(".step-value").all_inner_texts()
        self.assertEqual(values, [report.pct1(m["wape"]) for m in r["methods"]])
        self.assertIn("Worth using on %d of 12 products" % r["deployOn"], page.locator("main").inner_text())
        self.assertEqual(page.locator("#sku-title ~ .scroll tbody tr").count(), 12)
        text = page.locator("main").inner_text()
        self.assertIn("the AI would have been picked for %d of 12" % r["chosenAi"], text)
        self.assertIn("include Deepavali and Christmas, but not Chinese New Year, Valentine's Day and Hari Raya Puasa", text)
        self.assertIn("Error would be %s" % report.pct1(r["downOnly"]["wape"]), text)
        self.assertEqual(self.unlabelled(page), [])
        with tempfile.TemporaryDirectory() as d:
            with page.expect_download() as info:
                page.get_by_role("button", name="Download forecasts (CSV)").click()
            app_csv = os.path.join(d, "app.csv")
            info.value.save_as(app_csv)
            run = model.run({})
            py_csv = os.path.join(d, "py.csv")
            report.forecasts_csv(run["data"], run["forecasts"], py_csv)
            with open(app_csv, encoding="utf-8") as a, open(py_csv, encoding="utf-8") as b:
                self.assertEqual(a.read(), b.read(), "the app's CSV should match the Python export exactly")
            with page.expect_download() as info:
                page.get_by_role("button", name="Download results (JSON)").click()
            self.assertTrue(info.value.suggested_filename.endswith(".json"))
        self.assertEqual(self.problems, [])

    def test_settings_change_the_answer(self):
        page = self.open()
        before = page.locator(".headline").inner_text()
        page.locator("#in-holidays").focus()
        page.keyboard.press("Home")
        page.locator("#in-promoLift").focus()
        page.keyboard.press("Home")
        self.settled(page)
        self.assertEqual(page.locator("#out-holidays").inner_text(), "0%")
        self.assertNotEqual(page.locator(".headline").inner_text(), before)
        expected = model.run({"holidays": 0, "promoLift": 0})["results"]
        self.assertIn(report.headline(expected), page.locator(".headline").inner_text())
        page.get_by_role("button", name="Reset all settings").click()
        self.settled(page)
        self.assertEqual(page.locator(".headline").inner_text(), before)
        page.fill("#in-seed", "42")
        self.settled(page)
        self.assertIn(report.headline(model.run({"seed": 42})["results"]), page.locator(".headline").inner_text())
        self.assertEqual(self.problems, [])

    def test_staircase_heights_are_the_error_removed(self):
        page = self.open()
        for action, settings in ((None, {}), ("Over-keen planners", {"overrideRate": 1, "optimism": 0.3})):
            if action:
                page.get_by_role("button", name=action).click()
                self.settled(page)
            methods = model.run(settings)["results"]["methods"]
            label = page.locator(".stairs svg").get_attribute("aria-label")
            for m in methods:
                self.assertIn("%s %s" % (m["name"], report.signed(m["fvaNaive"] * 100)), label)
            # The drawn faces are in proportion: AI step against moving average step.
            page.wait_for_function("""want => { const tall = (m) => document.querySelector('.stairs g.' + m + ' .face').getBBox().height;
                return Math.abs(tall('ai') / tall('average') - want) < 0.005; }""", arg=methods[4]["fvaNaive"] / methods[1]["fvaNaive"])
            tall = {m: page.locator(".stairs g.%s .face" % m).evaluate("e => e.getBBox().height") for m in ("ai", "average")}
            self.assertAlmostEqual(tall["ai"] / tall["average"], methods[4]["fvaNaive"] / methods[1]["fvaNaive"], places=2)
        self.assertEqual(page.locator("#stamp b").inner_text(), "Earns its place")
        page.get_by_role("button", name="Steady sales").click()
        page.wait_for_function("document.querySelector('#stamp b').textContent === 'Not by enough'")
        self.assertEqual(self.problems, [])

    def test_explorer(self):
        page = self.open()
        page.select_option("#ex-sku", label="Gummy bears")
        page.select_option("#ex-store", label="Orchard")
        page.locator("input[data-method=naive]").check()
        summary = page.locator("#ex-summary").inner_text()
        self.assertIn("Naive error", summary)
        self.assertEqual(page.locator("#ex-chart path[stroke='var(--c-naive)']").count(), 1)
        page.locator("input[data-method=ai]").uncheck()
        self.assertNotIn("AI model error", page.locator("#ex-summary").inner_text())
        self.assertEqual(self.problems, [])

    def test_pilot_section(self):
        page = self.open()
        run = model.run({})
        windows = model.pilot_windows(run["data"], run["forecasts"], {}, 13, list(range(8)))
        low = min(w["gain"] for w in windows)
        self.assertIn(report.signed(low * 100), page.locator("#pilot-summary").inner_text())
        self.assertEqual(page.locator("#pilot-chart rect").count(), 40)
        page.select_option("#pilot-length", "8")
        page.select_option("#pilot-stores", "two")
        self.assertEqual(page.locator("#pilot-chart rect").count(), 45)
        self.assertIn("8-week pilot in two stores", page.locator("#pilot-summary").inner_text())
        self.assertEqual(self.problems, [])

    def test_settings_travel_in_the_address_and_in_files(self):
        page = self.open()
        page.locator("#in-noise").focus()
        page.keyboard.press("End")
        self.settled(page)
        self.assertIn("noise=0.6", page.evaluate("location.hash"))
        context = self.browser.new_context()
        self.addCleanup(context.close)
        other = context.new_page()
        other.goto(URL + "#seed=42&holidays=0.5&bogus=3&noise=abc")
        other.wait_for_selector(".stairs")
        self.assertEqual(other.locator("#in-seed").input_value(), "42")
        self.assertEqual(other.locator("#out-holidays").inner_text(), "50%")
        expected = model.run({"seed": 42, "holidays": 0.5})["results"]
        self.assertIn(report.headline(expected), other.locator(".headline").inner_text())
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "results.json")
            with open(path, "w") as f:
                f.write('{"settings": {"seed": 9, "insight": 0.6}, "methods": []}')
            page.locator("#load-file").set_input_files(path)
            page.wait_for_function("document.getElementById('link-note').textContent.startsWith('Loaded')")
            self.settled(page)
            self.assertIn(report.headline(model.run({"seed": 9, "insight": 0.6})["results"]), page.locator(".headline").inner_text())
            with open(path, "w") as f:
                f.write('{"nothing": 1}')
            page.locator("#load-file").set_input_files(path)
            page.wait_for_function("document.getElementById('link-note').textContent.startsWith('No Stairstep')")
        self.assertEqual(self.problems, [])

    def test_world_number_box_always_shows_the_world_in_use(self):
        page = self.open()
        for typed in ("-5", ""):
            page.fill("#in-seed", typed)
            page.press("#in-seed", "Tab")
            self.assertEqual(page.locator("#in-seed").input_value(), "0")
        page.wait_for_function("location.hash === '#seed=0'")
        self.assertEqual(self.problems, [])

    def test_link_pasted_into_an_open_page_is_followed(self):
        page = self.open()
        page.evaluate("location.hash = '#seed=42&holidays=0.5'")
        expected = report.headline(model.run({"seed": 42, "holidays": 0.5})["results"])
        page.wait_for_function("t => document.querySelector('.headline').textContent.includes(t)", arg=expected)
        self.assertEqual(page.locator("#in-seed").input_value(), "42")
        self.assertEqual(page.locator("#out-holidays").inner_text(), "50%")
        self.assertEqual(self.problems, [])

    def test_messages_are_seen_and_do_not_go_stale(self):
        page = self.open(1280, 800)
        page.get_by_text("Share or reload").click()
        page.locator("#load-file").set_input_files({"name": "sales.csv", "mimeType": "text/csv", "buffer": b"week,store"})
        page.wait_for_function("document.getElementById('link-note').textContent.includes('nothing changed')")
        inside = page.evaluate("""() => { const n = document.getElementById('link-note').getBoundingClientRect(),
            p = document.querySelector('.panel').getBoundingClientRect(); return n.bottom <= p.bottom && n.top >= p.top; }""")
        self.assertTrue(inside, "the message should be scrolled into sight inside the settings panel")
        page.get_by_role("button", name="Reset all settings").click()
        self.assertEqual(page.locator("#link-note").inner_text(), "")
        self.settled(page)
        with page.expect_download():
            page.get_by_role("button", name="Download results (JSON)").click()
        self.assertIn("stairstep-results-world-7.json", page.locator("#dl-note").inner_text())
        self.assertEqual(self.problems, [])

    def test_stamp_and_buttons_cover_nothing(self):
        for width in (320, 390, 570, 700, 768, 961, 1280):
            page = self.open(width, 800)
            hidden = page.evaluate("""() => {
                const text = (el) => { const r = document.createRange(); r.selectNodeContents(el); return [...r.getClientRects()]; };
                const s = document.getElementById('stamp').getBoundingClientRect();
                return text(document.querySelector('.intro p')).filter((r) => r.right > s.left && r.left < s.right && r.bottom > s.top && r.top < s.bottom).length; }""")
            self.assertEqual(hidden, 0, "the stamp covers the introduction at %d" % width)
            if width >= 961:
                fits = page.evaluate("(() => { const p = document.querySelector('.panel'); return p.scrollWidth <= p.clientWidth; })()")
                self.assertTrue(fits, "the settings panel is wider than its frame at %d" % width)
        self.assertEqual(self.problems, [])

    def test_phone_layout(self):
        page = self.open(390, 844)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        # The one-press changes sit under the staircase, so both fit on one phone screen.
        gap = page.evaluate("document.getElementById('tries').getBoundingClientRect().bottom - document.getElementById('stairs-chart').getBoundingClientRect().top")
        self.assertLess(gap, 844)
        self.assertEqual(self.problems, [])


if __name__ == "__main__":
    unittest.main()
