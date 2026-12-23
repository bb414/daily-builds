"""Drives the browser app in headless Chromium: the pitch, the substitution board and phone width.

Skipped when Playwright for Python or its Chromium is not installed.
"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "Playwright for Python is not installed")
class AppInBrowser(unittest.TestCase):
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

    def page(self, width=1280, height=900):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.problems = []
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        page.on("request", lambda r: page.problems.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(APP)
        page.wait_for_timeout(300)
        return page

    def who(self, page, n, kind="pos"):
        return page.get_attribute("#sh-0-%s-%d" % (kind, n), "data-id")

    def test_the_fifteen_stand_where_they_should(self):
        page = self.page()
        self.assertEqual(page.locator("#hero-pitch .shirt").count(), 15)
        page.click("#tab-pick")
        at = {n: page.locator("#sh-0-pos-%d" % n).bounding_box() for n in range(1, 16)}
        x = {n: b["x"] + b["width"] / 2 for n, b in at.items()}
        y = {n: b["y"] + b["height"] / 2 for n, b in at.items()}
        self.assertTrue(x[1] < x[2] < x[3], "loosehead on the left, tighthead on the right")
        self.assertTrue(x[6] < x[4] < x[5] < x[7], "flankers outside the locks")
        self.assertTrue(max(y[1], y[2], y[3]) < min(y[4], y[5]) < y[8] < y[9] < y[10] < y[12] < y[13] < y[14] < y[15])
        self.assertTrue(x[10] < x[12] < x[13] < x[14] and x[11] < x[9], "left wing left, right wing right")
        boxes = list(at.values())
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                over = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"]) > 1 and min(a["y"] + a["height"], b["y"] + b["height"]) - max(a["y"], b["y"]) > 1
                self.assertFalse(over, (a, b))

    def test_press_two_players_to_swap_them_and_undo(self):
        page = self.page()
        page.click("#tab-pick")
        ten, twelve, sub = self.who(page, 10), self.who(page, 12), self.who(page, 22, "bench")
        page.click("#sh-0-pos-10")
        page.click("#sh-0-pos-12")
        self.assertEqual((self.who(page, 10), self.who(page, 12)), (twelve, ten))
        page.click('[data-action="swap-undo"]')
        self.assertEqual((self.who(page, 10), self.who(page, 12)), (ten, twelve))
        page.click("#sh-0-bench-22")
        page.click("#sh-0-pos-10")
        self.assertEqual(self.who(page, 10), sub)
        self.assertEqual(page.problems, [])

    def test_the_front_row_only_takes_trained_players(self):
        page = self.page()
        page.click("#tab-pick")
        two = self.who(page, 2)
        page.click("#sh-0-pos-2")
        page.click("#sh-0-pos-15")
        self.assertEqual(self.who(page, 2), two)
        self.assertIn("front row", page.inner_text("#toast"))

    def test_bring_someone_in_from_the_board(self):
        page = self.page(390, 844)
        page.click("#tab-pick")
        page.click("#sh-0-pos-14")
        shirt, board = page.locator("#sh-0-pos-14").bounding_box(), page.locator("#subboard").bounding_box()
        self.assertLessEqual(shirt["y"] + shirt["height"], board["y"])
        new = page.get_attribute(".bring >> nth=0", "data-bring")
        page.click(".bring >> nth=0")
        self.assertEqual(self.who(page, 14), new)
        page.keyboard.press("Escape")
        self.assertFalse(page.is_visible("#subboard"))

    def test_every_view_fits_a_phone(self):
        page = self.page(390, 844)
        for v in ("replies", "pick", "sheet", "ahead", "season", "how"):
            page.click("#tab-" + v)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, v)
        self.assertEqual(page.problems, [])

    def test_other_sports_get_the_same_board_without_the_pitch(self):
        page = self.page()
        page.click("#tab-pick")
        page.click("#settings summary")
        page.select_option("#set-format", "sevens")
        page.click("#tab-pick")
        self.assertEqual(page.locator(".pitch.plain").count() > 0, True)
        page.click("#sh-0-pos-5")
        self.assertTrue(page.is_visible("#subboard"))
        self.assertEqual(page.problems, [])


if __name__ == "__main__":
    unittest.main()
