"""Drives the browser app in headless Chromium (skipped if Playwright is not installed)."""

import json
import tempfile
import unittest
from pathlib import Path

from saveorsink import model as M

ROOT = Path(__file__).resolve().parents[1]
APP_URL = (ROOT / "app" / "index.html").as_uri()

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright for Python is not installed")
class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("Chromium is not available: %s" % exc)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        self.errors, self.requests = [], []
        page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url))
        page.goto(APP_URL)
        page.wait_for_selector("#table-card table")
        return page

    def settle(self, page):
        # Timed by the page's own clock, so it always comes after the page's 120 ms pause however busy the machine is.
        page.evaluate("new Promise(done => setTimeout(done, 400))")

    def test_loads_with_results_and_no_requests(self):
        page = self.open()
        self.assertIn("The verdict", page.inner_text("#verdict-card"))
        self.assertEqual(page.locator("#table-card tbody tr").count(), len(M.RULES))
        self.assertTrue(page.locator("#year-card path.bal").count() == 1)
        self.assertEqual(self.errors, [])
        self.assertTrue(all(u.startswith(("file:", "data:", "blob:")) for u in self.requests), self.requests)
        page.close()

    def test_changing_a_setting_updates_the_results(self):
        page = self.open()
        before = page.inner_text("#table-card tbody")
        page.select_option("#c-rescue", "never")
        self.settle(page)
        after = page.inner_text("#table-card tbody")
        self.assertNotEqual(before, after)
        page.locator("#c-rent").fill("900")
        self.settle(page)
        self.assertIn("£900", page.inner_text("#c-rent-out"))
        self.assertNotEqual(after, page.inner_text("#table-card tbody"))
        self.assertEqual(self.errors, [])
        page.close()

    def test_presets_and_the_year_view(self):
        page = self.open()
        page.select_option("#preset", "tight")
        self.settle(page)
        self.assertEqual(page.input_value("#c-loanPerTerm"), "3600")
        page.click("[data-view='weekly']")
        self.assertEqual(page.get_attribute("[data-view='weekly']", "aria-pressed"), "true")
        first = page.inner_text("#year-card .facts")
        page.click("#next-year")
        self.assertIn("Year 2 of", page.inner_text("#year-desc"))
        self.assertNotEqual(first, page.inner_text("#year-card .facts"))
        self.assertEqual(self.errors, [])
        page.close()

    def test_tuning_map(self):
        page = self.open()
        page.wait_for_selector("#tune-out table.map")
        self.assertEqual(page.locator("#tune-out table.map button").count(), 25)
        self.assertEqual(page.locator("#tune-out button.here").count(), 1)
        self.assertEqual(page.locator("#tune-out button.front").count(), 1)
        page.select_option("#preset", "tight")
        page.select_option("#c-rescue", "never")
        # Wait for the new map itself: a fixed pause is too short on a busy machine.
        page.wait_for_function("document.querySelector('.tune-lead').textContent.includes('is the dial that matters')")
        self.assertIn("Looks ahead", page.inner_text(".tune-lead"))
        page.click("details[data-group='Saving rules'] > summary")
        page.click("#tune-out button[data-a='56'][data-b='400']")
        page.wait_for_function("(document.querySelector('#tune-out button.here') || {dataset: {}}).dataset.a === '56'")
        # The group the reader opened stays open when the controls are redrawn.
        self.assertTrue(page.evaluate("document.querySelector(\"details[data-group='Saving rules']\").open"))
        self.assertEqual(page.input_value("#c-smart-horizon"), "56")
        self.assertEqual(page.input_value("#c-smart-buffer"), "400")
        self.assertIn("Your current settings", page.get_attribute("#tune-out button.here", "aria-label"))
        self.assertEqual(page.evaluate("document.activeElement.dataset.a"), "56")
        page.click("[data-tune='planner']")
        page.wait_for_function("document.querySelectorAll('#tune-out table.map button').length === 20")
        self.assertEqual(page.locator("#tune-out table.map button").count(), 20)
        self.assertIn("share of spare money saved", page.inner_text("#tune-out").lower())
        self.assertEqual(self.errors, [])
        page.close()

    def test_save_open_and_link(self):
        page = self.open()
        page.select_option("#preset", "shifts")
        page.locator("#c-rent").fill("610")
        self.settle(page)
        with page.expect_download() as info:
            page.click("#save-file")
        saved = json.loads(Path(info.value.path()).read_text())
        self.assertEqual(saved["rent"], 610)
        self.assertEqual(M.validate_settings(saved), [])
        saved["rent"] = 700
        with tempfile.TemporaryDirectory() as d:
            good, bad = Path(d) / "good.json", Path(d) / "bad.json"
            good.write_text("\ufeff" + json.dumps(saved), encoding="utf-8")
            bad.write_text(json.dumps(dict(saved, rent=-5)), encoding="utf-8")
            page.set_input_files("#file-in", str(good))
            page.wait_for_timeout(600)
            self.assertEqual(page.input_value("#c-rent"), "700")
            self.assertIn("Opened good.json", page.inner_text("#io-msg"))
            self.assertEqual(page.evaluate("document.activeElement.id"), "open-file")
            page.set_input_files("#file-in", str(bad))
            page.wait_for_timeout(300)
            self.assertIn("rent must be", page.inner_text("#io-msg"))
            self.assertEqual(page.input_value("#c-rent"), "700")
        page.context.grant_permissions(["clipboard-read", "clipboard-write"])
        page.click("#copy-link")
        page.wait_for_timeout(300)
        url = page.evaluate("location.href")
        self.assertIn("#s=", url)
        self.assertEqual(M.decode_link(url)["rent"], 700)
        page.close()
        page = self.browser.new_page()
        page.goto(APP_URL + "#" + M.encode_link(dict(M.default_settings("tight"), rent=333)))
        page.wait_for_selector("#table-card table")
        self.assertEqual(page.input_value("#c-rent"), "333")
        self.assertEqual(page.input_value("#preset"), "tight")
        page.goto(APP_URL + "#" + M.encode_link(dict(M.default_settings("tight"), rent=333, preset="mine")))
        page.wait_for_timeout(500)
        self.assertEqual(page.input_value("#preset"), "custom")
        page.goto(APP_URL + "#" + M.encode_link(dict(M.default_settings("tight"), rent=333)))
        page.wait_for_timeout(500)
        self.assertIn("Opened the settings in the link", page.inner_text("#io-msg"))
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "other.json"
            f.write_text(json.dumps(dict(M.default_settings("steady"), rent=777)), encoding="utf-8")
            page.set_input_files("#file-in", str(f))
            page.wait_for_timeout(600)
        # Opening a file replaces the settings from the link, so the old link leaves the address bar.
        self.assertEqual(page.input_value("#c-rent"), "777")
        self.assertNotIn("#", page.evaluate("location.href"))
        page.goto(APP_URL + "#" + M.encode_link(dict(M.default_settings("tight"), rent=333)))
        page.wait_for_timeout(500)
        self.assertEqual(page.input_value("#c-rent"), "333")
        page.locator("#c-rent").fill("400")
        self.settle(page)
        self.assertNotIn("#", page.evaluate("location.href"))
        # A new link pasted into the same tab is picked up too.
        page.goto(APP_URL + "#" + M.encode_link(dict(M.default_settings("shifts"), rent=444)))
        page.wait_for_timeout(500)
        self.assertEqual(page.input_value("#c-rent"), "444")
        page.goto(APP_URL + "#s=abc")
        page.wait_for_timeout(300)
        self.assertIn("damaged", page.inner_text("#io-msg"))
        self.assertEqual(page.input_value("#c-rent"), "444")
        page.close()
        page = self.browser.new_page()
        page.goto(APP_URL + "#s=abc")
        page.wait_for_selector("#table-card table")
        self.assertIn("damaged", page.inner_text("#io-msg"))
        self.assertEqual(page.input_value("#preset"), "steady")
        page.close()

    def test_verdict_never_recommends_a_rule_that_costs_money(self):
        page = self.open()
        page.select_option("#preset", "tight")
        page.locator("#c-overdraftLimit").fill("0")
        page.select_option("#c-rescue", "never")
        page.wait_for_timeout(800)
        text = page.inner_text("#verdict-card")
        self.assertNotIn("Smart saver leaves the most", text)
        for line in text.splitlines():
            if "leaves the most set aside" in line:
                rule = line.split(", ", 1)[1].split(" leaves")[0]
                self.assertNotIn(rule + " leave", text.split(line, 1)[1])
        page.close()

    def test_map_shows_days_when_every_year_goes_past_the_limit(self):
        page = self.open()
        page.select_option("#c-rescue", "never")
        page.locator("#c-overdraftLimit").fill("0")
        page.wait_for_timeout(1500)
        self.assertIn("for how long", page.inner_text(".tune-lead"))
        self.assertIn("days past", page.inner_text("#tune-out table.map"))
        label = page.get_attribute("#tune-out button.front", "aria-label")
        self.assertIn("days a year on average", label)
        page.locator("#c-startBalance").fill("-1000")
        self.assertEqual(page.inner_text("#c-startBalance-out"), "-£1,000")
        self.assertEqual(self.errors, [])
        page.close()

    def test_phone_layout_fits(self):
        page = self.open(390, 844)
        page.click("#tune-fold > summary")
        page.wait_for_selector("#tune-out table.map")
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertLessEqual(page.locator("#tune-out table.map").bounding_box()["width"],
                             page.locator("#tune-card").bounding_box()["width"])
        self.assertLess(page.locator(".results").bounding_box()["y"], page.locator(".settings").bounding_box()["y"])
        page.close()

    def test_the_fleet_shows_the_verdict(self):
        page = self.open()
        self.assertEqual(page.locator("#fleet .berth").count(), len(M.RULES) - 1)
        self.assertEqual(page.get_attribute("#fleet .win", "data-berth"), "smart")
        self.assertIn("Smart saver wins", page.inner_text("#verdict-card"))
        self.assertEqual(page.locator("#fleet .down").count(), 0)
        amounts = page.evaluate("[...document.querySelectorAll('#table-card tbody tr td:nth-child(2)')].slice(1).map(e => Math.round(parseFloat(e.textContent.replace(/[^0-9.]/g, ''))))")
        fleet = page.evaluate("[...document.querySelectorAll('#fleet .tag b')].map(e => Number(e.textContent.replace(/[^0-9]/g, '')))")
        self.assertEqual(fleet, amounts)
        page.click("#fleet [data-berth='planner']")
        self.assertEqual(page.get_attribute("[data-view='planner']", "aria-pressed"), "true")
        page.select_option("#preset", "tight")
        page.select_option("#c-rescue", "never")
        page.wait_for_function("document.querySelectorAll('#fleet .down').length === 4")
        self.assertEqual(page.locator("#fleet .win").count(), 0)
        self.assertIn("Nothing stays saved", page.inner_text("#verdict-card"))
        self.assertEqual(self.errors, [])
        page.close()

    def test_every_rule_sinks(self):
        for width in (1280, 390, 320):
            page = self.open(width)
            page.evaluate("document.querySelectorAll('#controls details').forEach(d => { d.open = true; })")
            page.select_option("#c-rescue", "never")
            page.locator("#c-overdraftLimit").fill("0")
            page.wait_for_function("document.querySelectorAll('#fleet .down').length === 5")
            self.assertIn("Every rule sinks", page.inner_text("#verdict-card"))
            self.assertIn("Every rule sinks", page.text_content("#now"))
            # Labels stay on the page and never cover one another.
            boxes = page.evaluate("[...document.querySelectorAll('#fleet .tag')].map(e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })")
            for i, a in enumerate(boxes):
                self.assertGreaterEqual(a[0], 0)
                self.assertLessEqual(a[2], width)
                for b in boxes[i + 1:]:
                    self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3], (width, a, b))
            page.click("#verdict-card .try a")
            page.wait_for_selector("#tune-out table.map")
            self.assertEqual(self.errors, [])
            page.close()

    def test_the_word_under_the_water_is_readable(self):
        page = self.open()
        ratio = page.evaluate(r"""() => {
            const lum = c => c.map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); })
                .reduce((t, v, i) => t + v * [0.2126, 0.7152, 0.0722][i], 0);
            const word = getComputedStyle(document.querySelector('.sink')).color.match(/\d+/g).map(Number);
            return (lum(word) + 0.05) / (lum([8, 112, 123]) + 0.05);
        }""")
        self.assertGreaterEqual(ratio, 4.5)
        page.close()

    def test_changes_can_be_undone(self):
        page = self.open()
        start = page.inner_text("#table-card tbody")
        self.assertFalse(page.is_visible("#undo-all"))
        page.locator("#c-rent").fill("900")
        page.select_option("#c-rescue", "never")
        page.wait_for_selector("#undo-all")
        page.click("#undo-all")
        self.assertEqual(page.input_value("#c-rent"), "520")
        self.assertEqual(page.input_value("#c-rescue"), "overdrawn")
        self.assertEqual(page.inner_text("#table-card tbody"), start)
        self.assertFalse(page.is_visible("#undo-all"))
        self.assertEqual(page.evaluate("document.activeElement.id"), "new-years")
        page.close()

    def test_a_damaged_link_is_reported_at_the_top(self):
        page = self.browser.new_page(viewport={"width": 390, "height": 844})
        page.goto(APP_URL + "#s=abc")
        page.wait_for_selector("#table-card table")
        self.assertIn("damaged", page.inner_text("#link-msg"))
        page.close()

    def test_the_map_opens_when_a_phone_is_turned(self):
        page = self.open(390, 844)
        self.assertFalse(page.is_visible("#tune-out"))
        page.set_viewport_size({"width": 844, "height": 390})
        page.wait_for_selector("#tune-out table.map")
        page.close()

    def test_phone_controls_are_big_enough_to_press(self):
        page = self.open(390, 844)
        page.evaluate("document.querySelectorAll('details').forEach(d => { d.open = true; })")
        page.wait_for_selector("#tune-out table.map")
        small = page.evaluate("""() => [...document.querySelectorAll('button, select, summary, a, input[type=range]')]
            .filter(e => e.getClientRects().length && e.getBoundingClientRect().height < 43.5).map(e => e.outerHTML.slice(0, 80))""")
        self.assertEqual(small, [])
        page.click("#all-figures")
        self.assertTrue(page.is_visible("#table-card td[data-label='Moved into savings']"))
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        page.close()

    def test_every_control_has_a_name(self):
        page = self.open()
        unnamed = page.evaluate("""() => [...document.querySelectorAll('button, select, input')]
            .filter(el => {
              const label = el.labels && el.labels.length ? el.labels[0].textContent : '';
              return !(el.getAttribute('aria-label') || el.textContent.trim() || label.trim());
            }).map(el => el.outerHTML)""")
        self.assertEqual(unnamed, [])
        page.close()


if __name__ == "__main__":
    unittest.main()
