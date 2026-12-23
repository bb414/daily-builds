"""Drives the browser app in headless Chromium. Skipped if Playwright for Python is not installed."""

import unittest
from pathlib import Path

try:
    from playwright.sync_api import expect, sync_playwright
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None

APP = (Path(__file__).resolve().parent.parent / "app" / "index.html").as_uri()


@unittest.skipUnless(sync_playwright, "Playwright for Python is not installed")
class AppTests(unittest.TestCase):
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

    def open(self, width=1280, height=900, url=APP):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        self.problems = []
        page.on("console", lambda m: self.problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.problems.append(str(e)))
        page.on("request", lambda r: self.problems.append("network: " + r.url)
                if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url)
        return page

    def test_opens_on_the_model_with_the_default_answer(self):
        page = self.open()
        self.assertFalse(page.is_hidden("#panel-model"))
        self.assertIn("88.9%", page.inner_text("#model-tiles"))
        self.assertEqual(page.locator("#error-table tbody tr").count(), 4)
        self.assertEqual(page.locator("#waffle .cell").count(), 100)
        self.assertIn("That makes 89 right", page.inner_text("#waffle-text"))
        self.assertEqual(self.problems, [])

    def test_sliders_work_from_the_keyboard(self):
        page = self.open()
        before = page.inner_text("#model-tiles")
        page.focus("#s-aiSignal")
        for _ in range(10):
            page.keyboard.press("ArrowLeft")
        self.assertNotEqual(page.inner_text("#model-tiles"), before)
        self.assertEqual(page.get_attribute("#s-aiSignal", "aria-valuetext"), "0.5 (weak)")
        self.assertEqual(self.problems, [])

    def test_circles_show_the_outcome_and_can_be_dragged(self):
        page = self.open()
        self.assertEqual(page.locator("#waffle .cell.won").count(), 89)
        self.assertEqual(page.locator("#waffle .cell.none").count(), 7)
        areas = [page.locator(c).evaluate("e => e.r.baseVal.value ** 2") for c in (".c-person", ".c-ai")]
        self.assertAlmostEqual(areas[0] / areas[1], 0.75 / 0.85, places=3)
        box = page.locator(".c-ai").bounding_box()
        x, y = box["x"] + box["width"] - 12, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 25, y, steps=4)
        page.mouse.up()
        self.assertLess(float(page.input_value("#s-overlap")), 0.2)
        self.assertNotIn("88.9%", page.inner_text(".tile.pair"))
        before = page.inner_text(".tile.pair")
        box = page.locator(".knob.k-person .disc").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x - 12, y, steps=4)
        page.mouse.up()
        self.assertGreater(float(page.input_value("#s-human")), 0.75)
        self.assertNotEqual(page.inner_text(".tile.pair"), before)
        self.assertEqual(self.problems, [])

    def test_choosing_a_rule_updates_the_closer_look(self):
        page = self.open()
        page.check("input[name=mapRule][value=fixed]", force=True)
        expect(page.locator("#waffle-text")).to_contain_text("defer at a fixed rate")
        self.assertIn("defer at a fixed rate", page.inner_text("#map-rule-hint"))
        self.assertIn("defer at a fixed rate", page.inner_text("#lever-rule"))
        self.assertIn("on 0% of this map", page.inner_text("#map-note"))
        self.assertEqual(page.locator("#waffle .cell").count(), 100)

    def test_presets_and_settings_link(self):
        page = self.open()
        page.select_option("#preset", label="Two equals with honest confidence")
        self.assertIn("Equally accurate", page.inner_text("#preset-hint"))
        self.assertEqual(page.input_value("#s-human"), "0.8")
        self.assertIn("93.5%", page.inner_text("#model-tiles"))
        url = page.url
        self.assertIn("#model?human=0.8&ai=0.8", url)
        self.assertIn("Biggest gains", page.inner_text("#lever-note"))
        problems = self.problems
        other = self.open(url=url)
        self.assertEqual(other.input_value("#s-humanSignal"), "2")
        self.assertIn("93.5%", other.inner_text("#model-tiles"))
        other.close()
        page.click("#tab-about")
        self.assertNotIn("#model?", page.url)
        self.assertEqual(problems + self.problems, [])

    def test_link_carries_the_chosen_rule(self):
        page = self.open()
        self.assertNotIn("rule=", page.url)
        page.select_option("#preset", label="Expert reviewer, weaker model")
        page.check("input[name=mapRule][value=fixed]", force=True)
        self.assertIn("&rule=fixed", page.url)
        answer = page.inner_text(".tile.pair")
        other = self.open(url=page.url)
        self.assertTrue(other.is_checked("input[name=mapRule][value=fixed]"))
        self.assertEqual(other.inner_text(".tile.pair"), answer)
        bad = self.open(url=APP + "#model?human=0.8&rule=nonsense")
        self.assertTrue(bad.is_checked("input[name=mapRule][value=surer]"))
        self.assertEqual(self.problems, [])

    def test_link_pasted_into_an_open_page_is_followed(self):
        page = self.open()
        page.click("#tab-about")
        page.evaluate("location.hash = '#model?human=0.8&ai=0.8&overlap=0&aiSignal=2&humanSignal=2'")
        expect(page.locator(".tile.pair")).to_contain_text("93.5%")
        self.assertFalse(page.is_hidden("#panel-model"))
        self.assertEqual(page.input_value("#s-human"), "0.8")
        self.assertEqual(self.problems, [])

    def test_the_answer_is_said_in_words(self):
        page = self.open()
        self.assertEqual(page.inner_text("#answer"),
                         "Here, yes: together they get 88.9% right. The AI alone gets 85%, the person alone 75%.")
        page.check("input[name=mapRule][value=fixed]", force=True)
        self.assertIn("Here, no: together they get 82.0% right.", page.inner_text("#answer"))
        self.assertIn("3.0 points worse than the AI alone", page.inner_text(".tile.pair"))
        same = self.open(url=APP + "#model?human=0.7&ai=0.7&overlap=1")
        self.assertIn("Here, it makes no difference: together they get 70.0% right. Each alone gets 70%.", same.inner_text("#answer"))

    def test_link_message_is_in_sight_and_goes_when_settings_change(self):
        page = self.open(1280, 800)
        page.click("#copy-link")
        expect(page.locator("#link-status")).not_to_be_empty()
        self.assertTrue(page.evaluate("""() => { const n = document.getElementById('link-status').getBoundingClientRect(),
            c = document.querySelector('.controls').getBoundingClientRect(); return n.bottom <= Math.min(c.bottom, innerHeight); }"""))
        page.check("input[name=mapRule][value=optimal]", force=True)
        expect(page.locator("#link-status")).to_be_empty()

    def test_reference_labels_do_not_run_into_each_other(self):
        page = self.open(390, 844, APP + "#model?human=0.9&ai=0.78")
        boxes = page.evaluate("""() => [...document.querySelectorAll('#error-chart text')].filter((t) => /alone \\d/.test(t.textContent))
            .map((t) => { const r = t.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; })""")
        self.assertEqual(len(boxes), 2)
        (a, b) = boxes
        self.assertFalse(a[0] < b[2] and b[0] < a[2] and a[1] < b[3] - 3 and b[1] < a[3] - 3, boxes)

    def test_extreme_settings_stay_responsive(self):
        for params in ["human=0.99&ai=0.5&overlap=-1&aiSignal=4&humanSignal=4&aiBias=2&humanBias=-2&threshold=0.99&deferRate=1",
                       "human=0.5&ai=0.5&overlap=1&aiSignal=0&humanSignal=0&aiBias=-2&humanBias=2&threshold=0.5&deferRate=0"]:
            page = self.open(url=APP + "#model?" + params)
            ms = page.evaluate("""() => {
                const s = document.getElementById('s-aiSignal');
                const t0 = performance.now();
                for (let i = 0; i < 10; i++) { s.value = String(i * 0.4); s.dispatchEvent(new Event('input')); }
                return (performance.now() - t0) / 10;
            }""")
            self.assertLess(ms, 150, f"one redraw took {ms:.0f} ms")
            self.assertNotIn("NaN", page.inner_text("#panel-model"))
            self.assertEqual(page.locator("#waffle .cell").count(), 100)
            self.assertEqual(self.problems, [])
            page.close()

    def test_fits_a_phone(self):
        page = self.open(390, 844)
        width = page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(width, 390)
        self.assertEqual(self.problems, [])

    def test_tabs_work_from_the_keyboard(self):
        page = self.open()
        page.focus("#tab-model")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.get_attribute("#tab-about", "aria-selected"), "true")
        self.assertFalse(page.is_hidden("#panel-about"))
        self.assertTrue(page.is_hidden("#panel-model"))
        page.keyboard.press("Home")
        self.assertFalse(page.is_hidden("#panel-model"))


if __name__ == "__main__":
    unittest.main()
