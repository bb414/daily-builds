"""Browser tests: open the app in headless Chromium and use it like a person would."""

import base64
import json
import time
import unittest

from assurance_mix import model as M

from helpers import APP

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

URL = APP.as_uri()


@unittest.skipIf(sync_playwright is None, "Playwright for Python is not installed")
class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("Chromium is not available: %s" % e)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def setUp(self):
        self.errors, self.requests = [], []

    def open(self, width=1280, suffix="", unfold=True):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        page.on("console", lambda m: self.errors.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(URL + suffix)
        page.wait_for_selector("#summary .tile")
        if unfold:
            page.click("#answers > summary")
            page.click("#unfold")
            self.assertEqual(page.locator(".clause:not([open])").count(), 0)
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [], "console errors")
        self.assertEqual(self.requests, [], "network requests")

    def test_loads_with_the_first_example(self):
        page = self.open()
        self.assertIn("£105k", page.inner_text("#summary"))
        self.assertEqual(page.locator("#risk .risk-row").count(), 5)
        self.assertGreater(page.locator("#frontier svg circle").count(), 5)
        self.assertEqual(page.title(), "Assurance mix")
        page.wait_for_selector("#ladder .rung")
        self.assertEqual(page.locator("#ladder .rung").count(), 3)
        self.assertIn("This system now", page.inner_text("#ladder"))
        page.close()

    def test_first_screen_and_folded_clauses(self):
        for width in (1280, 390):
            page = self.open(width, unfold=False)
            page.wait_for_selector("#robust .prob-row", state="attached")
            big = page.locator("#summary .lead .big").bounding_box()
            self.assertLessEqual(big["x"] + big["width"], width)
            self.assertLess(big["y"] + big["height"], 844, "the sum is on the first screen")
            self.assertEqual(page.locator(".clause[open]").count(), 1, "only the plan starts open")
            self.assertIn("£46k for the pilot, £143k by full scale", page.inner_text("#f-ladder"))
            self.assertIn("59%", page.inner_text("#f-robust"))
            self.assertIn("Goes live in 9 weeks", page.inner_text("#timeline-sub"))
            page.click("#frontier-title")
            page.wait_for_function("document.querySelector('#frontier svg').clientWidth > 300")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            page.close()

    def test_seal_matches_the_plan(self):
        page = self.open()
        label = page.get_attribute("#seal svg", "aria-label")
        plan = M.analyse(json.loads(json.dumps(M.DATA["examples"][0])))
        for before, after in zip(plan["risk"], plan["cheapest"]["residual"]):
            shown = tuple(int(x["score"] * 10 + 0.5) / 10 for x in (before, after))  # the page rounds halves up
            self.assertIn("%.1f before assurance and %.1f after" % shown, label)
        page.close()

    def test_every_control_has_a_label(self):
        page = self.open()
        unlabelled = page.evaluate("""() => Array.from(document.querySelectorAll('input, select, button, [role=tab]')).filter(el => {
            if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return false;
            if (el.id && document.querySelector('label[for="' + el.id + '"]')) return false;
            if (el.closest('label')) return false;
            return !(el.textContent || '').trim();
        }).map(el => el.outerHTML.slice(0, 80))""")
        self.assertEqual(unlabelled, [])
        page.close()

    def test_changing_the_example_and_limits(self):
        page = self.open()
        page.select_option("#example", "policy")
        self.assertIn("£6k", page.inner_text("#summary"))
        page.select_option("#q-stage", "scale")
        self.assertEqual(page.input_value("#example"), "custom")
        page.click("#appetite-presets button[data-v='4']")
        self.assertEqual(page.input_value("#appetite"), "4")
        page.fill("#budget", "10")
        page.wait_for_timeout(300)
        self.assertIn("£10k or less", page.inner_text("#summary"))
        page.close()

    def test_unreachable_appetite_and_short_deadline(self):
        page = self.open()
        page.fill("#appetite", "1")
        page.wait_for_timeout(300)
        self.assertIn("Out of reach", page.inner_text("#summary"))
        page.fill("#weeks", "1")
        page.wait_for_timeout(300)
        self.assertIn("No plan fits", page.inner_text("#summary"))
        self.assertIn("No plan fits in 1 week", page.inner_text("#notes"))
        page.close()

    def test_tabs_and_custom_plan(self):
        page = self.open()
        page.click("#tab-custom")
        self.assertEqual(page.get_attribute("#tab-custom", "aria-selected"), "true")
        self.assertTrue(page.is_visible("#custom-list"))
        page.click("#custom-clear")
        # DPIA is required, so it stays ticked and disabled
        self.assertTrue(page.is_checked("#custom-list input[data-t='dpia']"))
        self.assertTrue(page.is_disabled("#custom-list input[data-t='dpia']"))
        page.check("#custom-list input[data-t='conformity']")
        self.assertTrue(page.is_checked("#custom-list input[data-t='docs']"))
        self.assertIn("needs model and data documentation", page.inner_text("#view-note"))
        # keyboard: arrow keys move between tabs
        page.focus("#tab-custom")
        page.keyboard.press("ArrowLeft")
        self.assertEqual(page.get_attribute("#tab-budget", "aria-selected"), "true")
        page.close()

    def test_must_and_rule_out(self):
        page = self.open()
        page.check("input[name='c-biasIndependent'][value='exclude']", force=True)
        self.assertNotIn("Independent bias audit", page.inner_text("#plan-table"))
        page.check("input[name='c-redteam'][value='must']", force=True)
        self.assertIn("Independent red teaming", page.inner_text("#plan-table"))
        page.close()

    def test_robustness_card(self):
        page = self.open()
        page.wait_for_selector("#robust .prob-row")
        self.assertIn("59%", page.inner_text("#robust"))
        page.click("#confidence button[data-v='0.7']")
        page.wait_for_timeout(300)
        page.click("#use-robust")
        page.wait_for_timeout(300)
        self.assertEqual(page.get_attribute("#tab-custom", "aria-selected"), "true")
        page.close()

    def test_done_option(self):
        page = self.open()
        page.check("input[name='c-conformity'][value='done']", force=True)
        page.wait_for_timeout(200)
        self.assertIn("Already done", page.inner_text("#catalogue"))
        # documentation is a prerequisite of a done conformity assessment, so it is always included
        self.assertIn("Independent conformity assessment", page.inner_text("#plan-table"))
        page.close()

    def test_save_open_and_share(self):
        page = self.open()
        page.select_option("#example", "fraud")
        page.fill("#budget", "77")
        page.wait_for_timeout(300)
        with page.expect_download() as dl:
            page.click("#save")
        path = dl.value.path()
        saved = json.loads(open(path, encoding="utf-8").read())
        self.assertEqual(saved["budget"], 77)
        # the Python companion reads the same file and finds the same cheapest plan
        cheapest = page.inner_text("#summary").split("\n")[2]
        self.assertEqual(cheapest, "£%dk" % M.analyse(saved)["cheapest"]["cost"])
        # open it again in a fresh page
        page2 = self.open()
        page2.set_input_files("#open-file", path)
        page2.wait_for_timeout(400)
        self.assertEqual(page2.input_value("#example"), "fraud")
        self.assertEqual(page2.input_value("#budget"), "77")
        self.assertIn("Opened", page2.inner_text("#file-status"))
        # a broken file changes nothing
        page2.set_input_files("#open-file", files=[{"name": "bad.json", "mimeType": "application/json", "buffer": b"{not json"}])
        page2.wait_for_timeout(300)
        self.assertIn("not valid JSON", page2.inner_text("#file-status"))
        self.assertEqual(page2.input_value("#budget"), "77")
        page2.close()
        # share link round trip
        page.click("#share")
        url = page.input_value("#share-url")
        self.assertIn("#settings=", url)
        page3 = self.open(suffix="#" + url.split("#", 1)[1])
        self.assertEqual(page3.input_value("#budget"), "77")
        self.assertEqual(page3.input_value("#example"), "fraud")
        page3.close()
        page.close()

    def test_a_file_that_is_not_settings_changes_nothing(self):
        page = self.open()
        page.fill("#budget", "77")
        page.wait_for_timeout(300)
        page.set_input_files("#open-file", files=[{"name": "other.json", "mimeType": "application/json", "buffer": b'{"hello": 1}'}])
        page.wait_for_function("document.getElementById('file-status').textContent.includes('nothing was changed')")
        self.assertEqual(page.input_value("#budget"), "77")
        # a link pasted into the open page changes only the address, and is read all the same
        page.evaluate("location.hash = '#settings=' + encodeURIComponent(JSON.stringify({budget: 60, appetite: 12}))")
        page.wait_for_function("document.getElementById('budget').value === '60'")
        self.assertEqual(page.input_value("#appetite"), "12")
        page.close()

    def test_keyboard_keeps_its_place(self):
        page = self.open()
        page.click("#tab-custom")
        page.focus("#custom-list input[data-t='conformity']")
        page.keyboard.press("Space")
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-t')"), "conformity")
        self.assertTrue(page.is_checked("#custom-list input[data-t='conformity']"))
        self.assertIn("Your own mix", page.inner_text("#mobile-sum"))
        page.focus("#catalogue input[data-t='redteam'][value='auto']")
        page.keyboard.press("ArrowRight")
        page.keyboard.press("ArrowRight")
        self.assertTrue(page.is_checked("#catalogue input[data-t='redteam'][value='done']"), "two arrows, two steps")
        self.assertIn("Uses 1 choice you made", page.inner_text("#summary"))
        page.click("#choices-clear")
        self.assertNotIn("choice you made", page.inner_text("#summary"))
        self.assertTrue(page.is_checked("#catalogue input[data-t='redteam'][value='auto']"))
        page.close()

    def test_own_answers_and_own_mix_are_not_lost(self):
        page = self.open()
        page.click("#tab-custom")
        page.click("#custom-clear")
        page.check("#custom-list input[data-t='conformity']")
        mix = "Array.from(document.querySelectorAll('#custom-list input:checked')).map(x => x.dataset.t).join()"
        mine = page.evaluate(mix)
        page.select_option("#q-stage", "scale")
        self.assertEqual(page.evaluate(mix), mine, "changing an answer keeps the mix")
        page.select_option("#example", "policy")
        self.assertNotEqual(page.evaluate(mix), mine)
        page.select_option("#example", "custom")
        self.assertEqual(page.input_value("#q-stage"), "scale")
        self.assertEqual(page.evaluate(mix), mine)
        page.close()

    def test_robust_plan_opens_the_plan_clause(self):
        page = self.open(unfold=False)
        page.click("#plan-title")
        page.click("#robust-title")
        page.click("#use-robust")
        self.assertTrue(page.is_visible("#custom-list"))
        self.assertEqual(page.evaluate("document.activeElement.id"), "tab-custom")
        page.close()

    def test_seal_labels_stay_readable_over_the_rosette(self):
        # Hide the lettering, photograph what lies behind each label and compare it with the label's own colour.
        for width in (1280, 390, 320):
            page = self.open(width, unfold=False)
            page.fill("#appetite", "0.5")
            page.wait_for_function("document.querySelectorAll('#seal .over').length === 5")
            boxes = page.evaluate("""() => Array.from(document.querySelectorAll('#seal svg > text')).map(t => {
                const b = t.getBoundingClientRect();
                return {x: b.x + scrollX, y: b.y + scrollY, w: b.width, h: b.height, ink: getComputedStyle(t).fill, over: t.textContent};
            })""")
            for i, a in enumerate(boxes):
                self.assertGreaterEqual(a["x"], 0)
                self.assertLessEqual(a["x"] + a["w"], width)
                for b in boxes[i + 1:]:
                    apart = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] + 3 or b["y"] + b["h"] <= a["y"] + 3
                    self.assertTrue(apart, "%s and %s overlap at %d" % (a["over"], b["over"], width))
            page.add_style_tag(content="#seal svg > text { fill: transparent !important } .mobile-bar { display: none !important }")
            shot = base64.b64encode(page.screenshot(full_page=True)).decode("ascii")
            worst = page.evaluate("""async ([src, boxes]) => {
                const img = new Image(); img.src = 'data:image/png;base64,' + src; await img.decode();
                const c = document.createElement('canvas'); c.width = img.width; c.height = img.height;
                const g = c.getContext('2d', {willReadFrequently: true}); g.drawImage(img, 0, 0);
                const lum = (r, gr, b) => [r, gr, b].map(v => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); })
                    .reduce((s, v, i) => s + v * [0.2126, 0.7152, 0.0722][i], 0);
                let low = 99;
                for (const b of boxes) {
                    const ink = lum(...b.ink.match(/[0-9.]+/g).slice(0, 3).map(Number));
                    const d = g.getImageData(Math.ceil(b.x), Math.ceil(b.y + b.h * 0.25), Math.floor(b.w) - 1, Math.floor(b.h * 0.5)).data;
                    for (let i = 0; i < d.length; i += 4) low = Math.min(low, (lum(d[i], d[i + 1], d[i + 2]) + 0.05) / (ink + 0.05));
                }
                return low;
            }""", [shot, boxes])
            self.assertGreaterEqual(worst, 4.5, "contrast at %d" % width)
            page.close()

    def test_bad_share_link(self):
        page = self.open(suffix="#settings=%7Bbroken")
        self.assertIn("could not be read", page.inner_text("#file-status"))
        page.close()
        odd = "%7B%22answers%22%3A%7B%22stakes%22%3A%22nope%22%7D%2C%22budget%22%3A%22x%22%7D"
        page = self.open(suffix="#settings=" + odd)
        self.assertIn("Unknown answer", page.inner_text("#file-status"))
        self.assertEqual(page.input_value("#budget"), "150")
        page.close()

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(390)
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        page.close()

    def test_extreme_settings_stay_responsive(self):
        page = self.open()
        page.select_option("#example", "grant")
        page.evaluate("""() => { for (const r of document.querySelectorAll("#catalogue input[value='must']:not(:disabled)")) { r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); } }""")
        t = time.time()
        page.fill("#budget", "5000")
        page.fill("#weeks", "104")
        page.fill("#appetite", "0.5")
        page.wait_for_timeout(300)
        self.assertLess(time.time() - t, 3)
        self.assertIn("Out of reach", page.inner_text("#summary"))
        page.close()


if __name__ == "__main__":
    unittest.main()
