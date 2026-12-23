"""Tests that use the app as a visitor does, in headless Chromium.

They need Playwright for Python with Chromium and are skipped without it.
Run with: python -m unittest discover -s tests
"""

import unittest
from pathlib import Path

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None

APP = (Path(__file__).resolve().parents[1] / "app" / "index.html").as_uri()
IDLE = """document.getElementById('results').getAttribute('aria-busy') === 'false' &&
    document.getElementById('fix-show').getAttribute('aria-busy') === 'false'"""


@unittest.skipUnless(sync_playwright, "Playwright for Python is not installed")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # pragma: no cover - no browser available
            cls.pw.stop()
            raise unittest.SkipTest(f"No Chromium available: {exc}")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=800, url=APP):
        page = self.browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
        self.addCleanup(page.close)
        self.problems = []
        page.on("console", lambda m: self.problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.problems.append(str(e)))
        page.on("request", lambda r: self.problems.append("network: " + r.url)
                if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url)
        page.wait_for_function(IDLE)
        return page

    def slide(self, page, field, value):
        """Moves a slider and waits for the results that follow."""
        page.locator(f"#{field}").evaluate(
            "(e, v) => { e.value = v; e.dispatchEvent(new Event('input', { bubbles: true })); }", str(value))
        page.wait_for_function(IDLE)

    def test_opens_with_the_answer_and_no_requests(self):
        page = self.open()
        board = page.inner_text("#board")
        for figure in ("15%", "66%", "Never", "Q9"):
            self.assertIn(figure, board)
        self.assertIn("Organisation B (strategy first) finishes £10.5m up after 3 years", page.inner_text("#lede"))
        self.assertIn("add explicit stop criteria", page.inner_text("#fix-intro"))
        self.assertEqual(self.problems, [])

    def test_a_setting_changes_the_results_and_the_link(self):
        page = self.open()
        before = page.inner_text("#board")
        self.slide(page, "a-strategyQuarter", 1)
        self.assertNotEqual(page.inner_text("#board"), before)
        self.assertEqual(page.input_value("#preset-a"), "custom")
        other = self.open(url=page.url)
        self.assertEqual(other.input_value("#a-strategyQuarter"), "1")
        self.assertEqual(other.inner_text("#board"), page.inner_text("#board"))
        self.assertEqual(self.problems, [])

    def test_a_reset_can_be_undone(self):
        page = self.open()
        self.slide(page, "a-pilots", 35)
        mine = page.inner_text("#board")
        page.click("#reset")
        page.wait_for_function(IDLE)
        self.assertEqual(page.input_value("#a-pilots"), "20")
        page.click("#undo")
        page.wait_for_function(IDLE)
        self.assertEqual(page.input_value("#a-pilots"), "35")
        self.assertEqual(page.inner_text("#board"), mine)
        expect(page.locator("#toast")).to_have_text("Your setup is back.")
        expect(page.locator("#reset")).to_be_focused()
        self.assertEqual(self.problems, [])

    def test_trying_a_preset_does_not_lose_your_settings(self):
        page = self.open()
        self.slide(page, "a-pilots", 35)
        page.select_option("#preset-a", "governance")
        page.wait_for_function(IDLE)
        self.assertEqual(page.input_value("#a-pilots"), "12")
        page.select_option("#preset-a", "custom")
        page.wait_for_function(IDLE)
        self.assertEqual(page.input_value("#a-pilots"), "35")
        self.assertEqual(self.problems, [])

    def test_watching_the_years_and_the_scenarios(self):
        page = self.open()
        page.click("#play")
        expect(page.locator("#scrub-out")).to_have_text("Q1")
        page.click("#play")
        expect(page.locator("#play-text")).to_have_text("Carry on")
        page.click("#run-robust")
        expect(page.locator("#robust-status")).to_contain_text("Organisation B beats organisation A in 11 of 11", timeout=60000)
        self.assertEqual(page.locator("#table-robust tbody tr").count(), 11)
        self.assertEqual(self.problems, [])

    def test_phone_folds_sections_but_keeps_their_answers(self):
        page = self.open(390, 844)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertLess(page.evaluate("document.documentElement.scrollHeight"), 4200)
        expect(page.locator("#gist-stall")).to_have_text("Mostly unclear ROI: 76% in A, 93% in B.")
        expect(page.locator("#chart-barriers")).to_be_hidden()
        page.focus("#h-stall button")
        page.keyboard.press("Enter")
        self.assertEqual(page.get_attribute("#h-stall button", "aria-expanded"), "true")
        expect(page.locator("#chart-barriers")).to_be_visible()
        # Opened charts are drawn at the phone's own width, so their text is not shrunk.
        drawn = page.evaluate("document.getElementById('chart-barriers').viewBox.baseVal.width")
        self.assertAlmostEqual(drawn, page.locator("#chart-barriers").bounding_box()["width"], delta=1)
        self.assertEqual(self.problems, [])

    def test_every_section_shows_on_a_wide_screen(self):
        page = self.open()
        self.assertEqual(page.locator(".fold-btn").count(), 0)
        for chart in ("lanes-a", "lanes-b", "chart-outcomes", "chart-time", "chart-barriers", "chart-levers"):
            expect(page.locator("#" + chart)).to_be_visible()

    def test_airport_labels_stay_inside_a_phone(self):
        page = self.open(390, 844)
        for quarter in range(13):
            page.locator("#scrub").evaluate(
                "(e, q) => { e.value = q; e.dispatchEvent(new Event('input', { bubbles: true })); }", str(quarter))
            for left, right in page.evaluate("""[...document.querySelectorAll('#planes text')].filter(t => t.textContent)
                    .map(t => t.getBoundingClientRect()).map(r => [r.left, r.right])"""):
                self.assertGreaterEqual(left, 0)
                self.assertLessEqual(right, 390)


if __name__ == "__main__":
    unittest.main()
