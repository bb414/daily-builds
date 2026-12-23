"""Drives the browser app in headless Chromium. Skipped if Playwright is missing."""

import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

APP = (Path(__file__).resolve().parent.parent / "app" / "index.html").as_uri()


@unittest.skipIf(sync_playwright is None, "Playwright for Python is not installed")
class TestUi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, hash_=""):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        self.errors, self.requests = [], []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
        page.goto(APP + hash_)
        page.wait_for_function("document.querySelector('#cards .num') !== null")
        return page

    def test_loads_cleanly_offline(self):
        page = self.open()
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])
        self.assertEqual(len(page.query_selector_all("#cards .card")), 4)
        self.assertIn("flatters", page.inner_text("#verdict-title"))
        self.assertEqual(page.get_attribute("[data-preset=typical]", "aria-pressed"), "true")

    def test_presets_and_sliders_update_the_results(self):
        page = self.open()
        before = page.inner_text("#cards")
        page.click("[data-preset=clean]")
        page.wait_for_timeout(400)
        self.assertNotEqual(page.inner_text("#cards"), before)
        self.assertEqual(page.get_attribute("[data-preset=clean]", "aria-pressed"), "true")
        page.fill("#d-zombies", "0.8")
        page.dispatch_event("#d-zombies", "input")
        page.wait_for_timeout(400)
        self.assertEqual(page.inner_text("#o-zombies"), "80%")
        self.assertEqual(page.get_attribute("[data-preset=clean]", "aria-pressed"), "false")
        self.assertEqual(self.errors, [])

    def test_every_control_has_a_label(self):
        page = self.open()
        unlabelled = page.evaluate("""() => Array.from(document.querySelectorAll('input, select, textarea')).filter(el => {
            if (el.getAttribute('aria-label')) return false;
            return !(el.id && document.querySelector('label[for="' + el.id + '"]'));
        }).map(el => el.id || el.outerHTML)""")
        self.assertEqual(unlabelled, [])
        for svg in page.query_selector_all("svg[role=img]"):
            self.assertTrue(svg.get_attribute("aria-label"))

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(390, 844)
        width = page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(width, 390)

    def test_extreme_settings_stay_responsive(self):
        page = self.open()
        page.fill("#deals", "8000")
        page.dispatch_event("#deals", "input")
        page.click("[data-preset=chaos]")
        page.wait_for_timeout(1200)
        self.assertEqual(self.errors, [])
        self.assertNotIn("n/a", page.inner_text("#cards"))


    def test_links_restore_settings(self):
        page = self.open(hash_="#seed=7&deals=3000&blanks=0.2&zombies=0.66")
        self.assertEqual(page.input_value("#seed"), "7")
        self.assertEqual(page.inner_text("#deals-out"), "3,000")
        self.assertEqual(page.inner_text("#o-zombies"), "66%")
        page.click("[data-preset=clean]")
        page.wait_for_timeout(300)
        self.assertIn("zombies=0&", page.evaluate("location.hash"))

    def test_broken_links_fall_back_safely(self):
        page = self.open(hash_="#seed=%E0%A4%A&deals=abc&zombies=0x10&blanks=0.5")
        self.assertEqual(self.errors, [])
        self.assertEqual(page.inner_text("#o-blanks"), "50%")
        self.assertEqual(page.inner_text("#deals-out"), "4,000")
        self.assertEqual(page.inner_text("#o-zombies"), "35%")

    def test_save_and_load_settings_files(self):
        import json, tempfile, os
        page = self.browser.new_page(accept_downloads=True)
        page.goto(APP + "#seed=9")
        page.wait_for_function("document.querySelector('#cards .num') !== null")
        with page.expect_download() as dl:
            page.click("#save-file")
        data = json.loads(open(dl.value.path(), encoding="utf-8").read())
        self.assertEqual(data["settings"]["seed"], 9)
        data["settings"]["retrofill"] = 0.7
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "s.json")
            with open(good, "w", encoding="utf-8") as fh:
                json.dump(data, fh)
            page.set_input_files("#load-file", good)
            page.wait_for_timeout(300)
            self.assertEqual(page.inner_text("#o-retrofill"), "70%")
            bad = os.path.join(d, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write("{oops")
            page.set_input_files("#load-file", bad)
            page.wait_for_timeout(300)
            self.assertIn("not a Fit to train settings file", page.inner_text("#share-note"))
            self.assertEqual(page.inner_text("#o-retrofill"), "70%")

    def test_compare_and_robustness(self):
        page = self.open(hash_="#deals=1000")
        page.click("#pin-a")
        page.click("[data-preset=chaos]")
        page.wait_for_timeout(400)
        self.assertGreaterEqual(len(page.query_selector_all("#compare-table tbody tr")), 9)
        page.click("#run-robust")
        page.wait_for_function("document.querySelector('#robust-out .robust-summary') !== null", timeout=30000)
        self.assertIn("of 12", page.inner_text("#robust-out"))
        page.click("[data-preset=tidy]")
        page.wait_for_timeout(400)
        self.assertIn("changed since the last test", page.inner_text("#robust-out"))
        self.assertEqual(self.errors, [])
    def test_phone_layout_stays_readable(self):
        page = self.open(390, 844)
        # The bar of numbers waits until the results board has scrolled away, then stays in view.
        page.wait_for_function("getComputedStyle(document.querySelector('#mini')).visibility === 'hidden'")
        page.locator("#d-loggingShift").scroll_into_view_if_needed()
        page.wait_for_function("getComputedStyle(document.querySelector('#mini')).visibility === 'visible'")
        self.assertTrue(page.is_visible("#mini"))
        self.assertIn("Back-test", page.inner_text("#mini"))
        display = page.evaluate("getComputedStyle(document.querySelector('#audit-table tbody tr')).display")
        self.assertEqual(display, "grid")  # a small card, not a table row
        labels = page.evaluate("Array.from(document.querySelectorAll('#audit-table td')).every(td => td.dataset.label)")
        self.assertTrue(labels)
        width = page.evaluate("document.querySelector('#promise-chart svg').viewBox.baseVal.width")
        self.assertLessEqual(width, 400)
        page.set_viewport_size({"width": 1280, "height": 900})
        page.wait_for_timeout(600)
        self.assertFalse(page.is_visible("#mini"))
        self.assertGreater(page.evaluate("document.querySelector('#promise-chart svg').viewBox.baseVal.width"), 600)

    def test_keyboard_users_can_skip_to_results(self):
        page = self.open()
        page.keyboard.press("Tab")
        self.assertEqual(page.evaluate("document.activeElement.className"), "skip")
        page.keyboard.press("Enter")
        self.assertEqual(page.evaluate("document.activeElement.id"), "results")
        self.assertIn("seed=", page.evaluate("location.hash"))
        page.click(".jump a[href='#fix-section']")
        self.assertEqual(page.evaluate("document.activeElement.id"), "fix-section")
        self.assertIn("seed=", page.evaluate("location.hash"))

    def test_hurdles_are_the_settings(self):
        page = self.open()
        height = "getComputedStyle(document.querySelector('#d-blanks').parentNode).getPropertyValue('--v')"
        page.click("[data-preset=clean]")
        self.assertEqual(float(page.evaluate(height)), 0)
        box = page.locator(".hurdle").first.bounding_box()
        page.mouse.move(box["x"] + 60, box["y"] + box["height"] - 30)
        page.mouse.down()
        page.mouse.move(box["x"] + 60, box["y"] + box["height"] - 72, steps=5)
        page.mouse.up()
        self.assertEqual(page.inner_text("#o-blanks"), "40%")
        self.assertAlmostEqual(float(page.evaluate(height)), 0.5)
        self.assertEqual(self.errors, [])

    def test_folded_sections_open_from_their_links(self):
        page = self.open(390, 844)
        self.assertFalse(page.is_visible("#calib-chart svg"))
        page.click(".jump a[href='#why-section']")
        page.wait_for_selector("#calib-chart svg")
        self.assertEqual(page.evaluate("document.activeElement.id"), "why-section")
        page.wait_for_timeout(200)
        self.assertLessEqual(page.evaluate("document.querySelector('#calib-chart svg').viewBox.baseVal.width"), 390)

    def test_a_preset_pressed_by_mistake_can_be_undone(self):
        page = self.open()
        self.assertFalse(page.is_visible("#undo-line"))
        page.fill("#d-zombies", "0.75")
        page.click("[data-preset=clean]")
        self.assertEqual(page.inner_text("#o-zombies"), "0%")
        page.click("#undo")
        self.assertEqual(page.inner_text("#o-zombies"), "75%")
        self.assertFalse(page.is_visible("#undo-line"))
        self.assertEqual(page.evaluate("document.activeElement.id"), "d-blanks")

    def test_an_empty_world_number_changes_nothing(self):
        page = self.open()
        page.fill("#seed", "")
        page.press("#seed", "Tab")
        self.assertEqual(page.input_value("#seed"), "2026")
        self.assertIn("Still on world 2026", page.inner_text("#share-note"))
        page.fill("#seed", "-5")
        page.press("#seed", "Tab")
        self.assertIn("this is world 5", page.inner_text("#share-note"))
        page.click("[data-preset=clean]")
        self.assertEqual(page.inner_text("#share-note"), "")

    def test_pinning_says_what_to_do_next(self):
        page = self.open()
        page.click("#pin-a")
        self.assertIn("nothing has changed since", page.inner_text("#compare-table"))
        page.click("#compare-table a")
        self.assertEqual(page.evaluate("document.activeElement.id"), "settings")
        page.click("[data-preset=clean]")
        page.wait_for_function("document.querySelectorAll('#compare-table tbody tr').length > 8")
        self.assertNotIn("luck", page.inner_text("#compare-table caption"))
        page.click("#new-world")
        page.wait_for_function("document.querySelector('#compare-table caption').textContent.includes('luck')")
        page.click("#pin-line a")
        self.assertEqual(page.evaluate("document.activeElement.id"), "compare-section")

    def test_a_fair_back_test_is_not_blamed_on_a_habit(self):
        page = self.open(hash_="#seed=7&deals=4000&blanks=0&retrofill=0.1&zombies=0.65&recreated=0.35&placeholders=0.65&loggingShift=0.55")
        page.wait_for_function("document.querySelector('#verdict-fix').textContent !== ''")
        self.assertIn("fair guide", page.inner_text("#verdict-title"))
        self.assertNotIn("overpromise", page.inner_text("#verdict-fix"))
        self.assertIn("before rounding", page.inner_text("#cards"))  # 0.66 - 0.64 is shown as +0.01

    def test_nothing_is_cut_off_on_a_narrow_phone(self):
        page = self.open(320, 640)
        self.assertLessEqual(page.evaluate("document.querySelector('.gap-line .to').getBoundingClientRect().right"), 320)
        page.wait_for_selector("#path-chart svg")
        for width in (320, 768):
            page.set_viewport_size({"width": width, "height": 800})
            page.wait_for_timeout(900)
            clash = page.evaluate("""() => {
                const r = Array.from(document.querySelectorAll('#path-chart text')).map(t => [t.textContent, t.getBoundingClientRect()]);
                const hit = [];
                r.forEach((a, i) => r.slice(i + 1).forEach(b => {
                    if (a[1].left < b[1].right && b[1].left < a[1].right && a[1].top + 3 < b[1].bottom && b[1].top + 3 < a[1].bottom) hit.push(a[0] + ' / ' + b[0]);
                }));
                return hit;
            }""")
            self.assertEqual(clash, [], width)


if __name__ == "__main__":
    unittest.main()
