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

    SQUAD = "Name,Plays,Scrum trained\n" + "".join("%s,%s,%s\n" % x for x in [
        ("Gethin Prowse", "Loosehead", "Y"), ("Aled Winslow", "Hooker", "Y"), ("Dario Keane", "Tighthead", "Y"), ("Joel Santer", "Lock", ""),
        ("Piers Nolan", "Lock", ""), ("Sandy Farrow", "Blindside", ""), ("Kit Rowntree", "Openside", ""), ("Louis Garrod", "Number 8", ""),
        ("Rowan Speight", "Scrum-half", ""), ("Jonty Marsh", "Fly-half", ""), ("Owen Tranmer", "Left wing", ""), ("Will Teasdale", "Inside centre", ""),
        ("Lachie Bourne", "Outside centre", ""), ("Reuben Slade", "Right wing", ""), ("Harri Quill", "Fullback", ""), ("Hamish Rudd", "Prop", "Y"),
        ("Fintan Moss", "Hooker", "Y"), ("Ade Corrigan", "Fly-half", "")])

    def own_files(self, page, *more):
        names = [line.split(",")[0] for line in self.SQUAD.splitlines()[1:]]
        chat = "[21/12/2026, 18:01:12] Jonty Marsh: Who's available this Saturday? Replies please\n"
        for i, n in enumerate(names):
            text = "can only do bench, knee is sore" if n == "Fintan Moss" else "in"
            chat += "[21/12/2026, 18:%02d:05] %s: %s\n" % (10 + i, n, text)
        files = [{"name": n, "mimeType": "text/plain", "buffer": t.encode()} for n, t in (("squad.csv", self.SQUAD), ("chat.txt", chat))]
        page.set_input_files("#file-any", files + list(more))
        page.wait_for_function("SelectionNightApp.state().sources.length === 1 && !SelectionNightApp.state().isSample")

    PAINT = {"name": "paint.csv", "mimeType": "text/csv", "buffer": b"Colour,Count\nred,3\nblue,4\n"}

    def test_a_file_it_cannot_read_says_so_in_sight_and_keeps_the_sample(self):
        page = self.page(390, 844)
        page.click('[data-action="use-own"]')
        page.set_input_files("#file-any", self.PAINT)
        page.wait_for_selector("#replies-notice .red")
        box = page.locator("#replies-notice .red").bounding_box()
        self.assertTrue(0 <= box["y"] < 500, box)
        page.click("#tab-pick")
        self.assertEqual(page.evaluate("SelectionNightApp.result().squad.players.length"), 60)
        self.assertTrue(page.evaluate("SelectionNightApp.state().isSample"))

    def test_several_files_are_all_reported(self):
        page = self.page()
        self.own_files(page, self.PAINT)
        said = page.inner_text("#replies-notice")
        for bit in ("No replies found in paint.csv", "18 players from squad.csv", "18 replies from"):
            self.assertIn(bit, said)

    def test_a_club_with_one_side_can_drop_the_second_and_undo(self):
        page = self.page()
        self.own_files(page)
        page.click("#tab-pick")
        self.assertIn("Not enough players for 2 teams", page.inner_text("#v-pick"))
        page.click('[data-action="fewer-teams"]')
        self.assertEqual(page.locator("#v-pick .team").count(), 1)
        self.assertGreater(page.locator(".bench-in .shirt").count(), 0)
        page.click("#toast .linkish")
        self.assertEqual(page.locator("#v-pick .team").count(), 2)
        self.assertEqual(page.problems, [])

    def test_an_out_that_offers_something_is_put_up_to_look_at(self):
        page = self.page()
        self.own_files(page)
        self.assertIn("Fintan Moss", page.inner_text("table.squad"))

    def test_a_change_keeps_your_place_and_the_next_press(self):
        page = self.page()
        page.click('[data-filter="all"]')
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-filter')"), "all")
        box = page.locator("select.st").nth(3)
        box.select_option("out")
        box.focus()
        page.keyboard.press("ArrowDown")
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate("document.activeElement.className.split(' ')[0]"), "st")
        page.click("#tab-pick")
        page.click("#settings summary")
        page.fill("#set-club", "Tarn RFC")
        page.keyboard.press("Tab")
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate("document.activeElement.id"), "set-format")
        page.fill("#set-club", "Tarn Park RFC")
        page.click("#tab-sheet")
        self.assertTrue(page.is_visible("#v-sheet"))
        page.wait_for_function("document.getElementById('clubname').textContent.indexOf('Tarn Park RFC') === 0")

    def test_removing_replies_can_be_undone(self):
        page = self.page()
        page.click("[data-remove-source='0']")
        self.assertNotIn("46 in", page.inner_text("#v-replies .result"))
        page.click("#toast .linkish")
        self.assertIn("46 in", page.inner_text("#v-replies .result"))

    def test_the_replies_page_is_not_endless_on_a_phone(self):
        page = self.page(390, 844)
        self.assertLess(page.evaluate("document.documentElement.scrollHeight"), 5000)
        rows = page.locator("table.squad tbody tr").count()
        page.click('[data-action="more-rows"]')
        self.assertGreater(page.locator("table.squad tbody tr").count(), rows)

    def test_every_view_fits_a_phone(self):
        page = self.page(390, 844)
        for v in ("replies", "pick", "sheet", "ahead", "season", "how"):
            page.click("#tab-" + v)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, v)
        self.assertEqual(page.problems, [])

    def test_the_narrowest_phones_do_not_grow_a_wider_page(self):
        for width in (320, 360):
            ctx = self.browser.new_context(viewport={"width": width, "height": 700}, is_mobile=True, has_touch=True, reduced_motion="reduce")
            self.addCleanup(ctx.close)
            page = ctx.new_page()
            page.goto(APP)
            for v in ("replies", "pick", "sheet", "ahead", "season", "how"):
                page.tap("#tab-" + v)
                self.assertEqual(page.evaluate("innerWidth"), width, v)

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
