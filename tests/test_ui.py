"""Drive the built app in headless Chromium: the real job, end to end.

    python tests/test_ui.py

Needs Playwright for Python. Checks there are no console errors and no network
requests, every step renders, a file can be uploaded, downloads come out right,
it works inside a frame, and nothing is wider than a phone screen.
"""
import os
import sys
import tempfile
import unittest

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
URL = "file://" + APP
MESSY = os.path.join(ROOT, "data", "messy")
SAMPLE = os.path.join(ROOT, "data", "sample")


class AppInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, motion="reduce", url=URL):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion, accept_downloads=True)
        page = ctx.new_page()
        self.errors, self.requests = [], []
        page.on("console", lambda m: self.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:", "about:")) else None)
        page.goto(url)
        page.wait_for_timeout(400)
        return ctx, page

    def test_opens_worked_through_with_no_errors_or_requests(self):
        ctx, page = self.open()
        self.assertIn("£1,577.46", page.inner_text("#hero-detail"))
        self.assertIn("11 files", page.inner_text("#tab-statements"))
        for tab, heading in (("statements", "Your statements"), ("matching", "Every sale, matched"), ("year", "The tax year"),
                             ("plan", "Before 5 April"), ("out", "Take it with you")):
            page.click("#tab-" + tab)
            page.wait_for_timeout(150)
            self.assertEqual(page.inner_text(".view h2").strip(), heading)
            self.assertEqual(page.get_attribute("#tab-" + tab, "aria-selected"), "true")
        page.keyboard.press("ArrowLeft")
        self.assertEqual(page.get_attribute("#tab-plan", "aria-selected"), "true")
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])
        ctx.close()

    def test_bank_of_england_rates_only_when_asked(self):
        ctx, page = self.open()
        asked = []

        def answer(route):
            asked.append(route.request.url)
            if len(asked) == 1:
                route.abort()
            else:
                route.fulfill(status=200, content_type="application/json", headers={"Access-Control-Allow-Origin": "*"},
                              body='[{"date":"2024-01-02","base":"GBP","quote":"USD","rate":1.25},{"date":"2024-06-03","base":"GBP","quote":"USD","rate":1.28}]')
        page.route("https://api.frankfurter.dev/**", answer)
        page.evaluate("(f) => S104UI.addFiles([f])", {"name": "dollars.csv", "text": (
            "Date,Type,Ticker,Quantity,Price,Currency,Fees\n2024-01-02,Buy,ZZT,10,100,USD,0\n2024-06-03,Sell,ZZT,10,128,USD,0\n")})
        page.wait_for_timeout(200)
        self.assertEqual(asked, [])
        page.set_viewport_size({"width": 390, "height": 844})
        panel, inside = (page.locator(x).first.bounding_box() for x in (".sign.block", ".sign.block .form-row"))
        self.assertLessEqual(inside["x"] + inside["width"], panel["x"] + panel["width"])
        page.get_by_role("button", name="Get the Bank of England's daily rates").click()
        page.get_by_text("The rates could not be fetched").wait_for()
        page.get_by_role("button", name="Try again").click()
        page.get_by_text("bank-of-england-USD-2024.csv").first.wait_for()
        self.assertEqual(len(asked), 2)
        self.assertNotIn("ZZT", "".join(asked))
        self.assertEqual(page.evaluate("S104UI.result().problems.filter(p => p.where === 'rates').length"), 0)
        # 1,000 dollars at 1.25 is 800 pounds; 1,280 at 1.28 is 1,000 pounds.
        self.assertEqual(page.evaluate("S104UI.result().match.disposals[0].gain"), 200)
        ctx.close()

    def test_every_control_has_a_name(self):
        ctx, page = self.open()
        for tab in ("statements", "matching", "year", "plan", "out"):
            page.click("#tab-" + tab)
            page.wait_for_timeout(120)
            unnamed = page.evaluate("""() => Array.from(document.querySelectorAll('#views input, #views select, #views textarea, #views button'))
              .filter(el => !(el.getAttribute('aria-label') || el.labels && el.labels.length || (el.textContent || '').trim() || el.getAttribute('title')))
              .map(el => el.outerHTML.slice(0, 80))""")
            self.assertEqual(unnamed, [], tab)
        ctx.close()

    def test_tax_year_figures_and_income_change(self):
        ctx, page = self.open()
        page.click("#tab-year")
        self.assertIn("Report and pay by 31 January 2027", page.inner_text(".verdict"))
        self.assertIn("Against your broker's own figures", page.inner_text("#views"))
        self.assertIn("£1,577.46", page.inner_text(".marker"))
        page.fill("#inc-hint >> xpath=preceding-sibling::input", "90000")
        page.dispatch_event("#inc-hint >> xpath=preceding-sibling::input", "change")
        page.wait_for_timeout(200)
        self.assertIn("£378.59", page.inner_text(".dialog .marker"))   # all at 24% once the band is used up
        ctx.close()

    def test_upload_own_file_and_fix_the_rate(self):
        ctx, page = self.open()
        page.click("#use-own")
        page.set_input_files("#file-input", os.path.join(MESSY, "us-dates-signed-quantities.csv"))
        page.wait_for_timeout(400)
        text = page.inner_text("#views")
        self.assertIn("us-dates-signed-quantities.csv", text)
        self.assertIn("priced in USD", text)
        self.assertEqual(page.locator(".lane .flag").count(), 1)
        page.fill("input[aria-label^='One USD rate']", "1.25")
        page.click("text=Use this rate")
        page.wait_for_timeout(300)
        self.assertIn("1 sale", page.inner_text("#tab-matching"))
        self.assertEqual(self.errors, [])
        ctx.close()

    def test_excel_workbook_upload(self):
        ctx, page = self.open()
        page.click("#use-own")
        page.set_input_files("#file-input", os.path.join(MESSY, "broker-download.xlsx"))
        page.wait_for_timeout(600)
        text = page.inner_text("#views")
        self.assertIn("broker-download (Transactions).csv", text)
        self.assertIn("broker-download (Holdings).csv", text)
        self.assertIn("1 sale", page.inner_text("#tab-matching"))
        self.assertIn("Agrees", text)
        self.assertEqual(self.errors, [])
        ctx.close()

    def test_own_files_open_on_the_year_to_file(self):
        ctx, page = self.open()
        self.assertEqual(page.inner_text("#open-project").strip(), "Open a project")
        page.click("#use-own")
        page.set_input_files("#file-input", os.path.join(SAMPLE, "gia-main-2025-2026.csv"))
        page.wait_for_timeout(400)
        self.assertIn("2025-26", page.inner_text("#tab-year"))
        page.click("#tab-out")
        self.assertEqual(page.eval_on_selector(".feature select", "e => e.value"), "2025-26")
        self.assertIn("never uploaded", page.inner_text(".hero-note"))
        ctx.close()

    def test_browser_save_survives_and_reopens(self):
        ctx, page = self.open()
        page.click("#use-own")
        page.set_input_files("#file-input", os.path.join(SAMPLE, "gia-main-2025-2026.csv"))
        page.wait_for_timeout(300)
        page.reload()
        page.wait_for_timeout(400)
        self.assertTrue(page.is_visible("#reopen-last"))
        page.click("#use-own")
        page.wait_for_timeout(200)
        page.reload()
        page.wait_for_timeout(400)
        page.click("#reopen-last")
        page.wait_for_timeout(300)
        self.assertIn("1 file", page.inner_text("#tab-statements"))
        ctx.close()

    def test_a_planned_sale_date_can_be_typed(self):
        ctx, page = self.open()
        page.click("#tab-plan")
        page.click("text=Add a sale")
        page.wait_for_timeout(200)
        box = page.locator("[data-k='plan-date-1']")
        box.click(position={"x": 14, "y": 18})   # the first part of the date
        page.keyboard.type("01152027")
        page.keyboard.press("Tab")
        page.wait_for_timeout(300)
        self.assertEqual(page.evaluate("S104UI.state.project.plan.sales[1].date"), "2027-01-15")
        self.assertEqual(self.errors, [])
        ctx.close()

    def test_click_straight_after_an_edit_is_not_lost(self):
        ctx, page = self.open()
        page.click("#tab-plan")
        page.locator("[data-k='plan-date-0']").click(position={"x": 14, "y": 18})
        page.keyboard.type("01202027")
        with page.expect_download(timeout=5000) as dl:
            page.click("text=Add the plan to your calendar")
        self.assertIn("BEGIN:VCALENDAR", open(dl.value.path(), encoding="utf-8").read())
        self.assertEqual(page.evaluate("S104UI.state.project.plan.sales[0].date"), "2027-01-20")
        ctx.close()

    def test_tab_after_an_edit_keeps_your_place(self):
        ctx, page = self.open()
        page.click("#tab-year")
        box = page.locator("[data-k='income']")
        box.click()
        box.fill("52000")
        page.keyboard.press("Tab")
        page.wait_for_timeout(300)
        self.assertIn("£378.59", page.inner_text(".dialog .marker"))
        where = page.evaluate("document.activeElement && document.activeElement.closest('#views') ? document.activeElement.tagName : 'outside'")
        self.assertNotEqual(where, "outside")
        ctx.close()

    def test_unknown_columns_can_be_chosen(self):
        ctx, page = self.open()
        page.click("#use-own")
        page.set_input_files("#file-input", os.path.join(MESSY, "unknown-columns.csv"))
        page.wait_for_timeout(300)
        fold = page.locator("details.fold:has-text('Choose the columns yourself')")
        for label, col in (("Date", "When"), ("Buy or sell", "What"), ("Ticker or symbol", "Thing"), ("Quantity", "How many"), ("Price", "Each")):
            fold.locator("label.field", has_text=label).first.locator("select").select_option(col)
        fold.locator("text=Read it this way").click()
        page.wait_for_timeout(300)
        self.assertIn("1 sale", page.inner_text("#tab-matching"))
        ctx.close()

    def test_downloads(self):
        ctx, page = self.open()
        page.click("#tab-out")
        with page.expect_download() as dl:
            page.click(".feature button:has-text('Download the CSV')")
        path = dl.value.path()
        with open(path, encoding="utf-8") as f:
            head = f.readline()
        self.assertTrue(head.startswith("Sale,Holding,Ticker"))
        self.assertIn("saved", page.inner_text("#done"))
        with page.expect_download() as dl:
            page.click(".out-row:has-text('Reminders') button")
        with open(dl.value.path(), encoding="utf-8") as f:
            self.assertIn("BEGIN:VCALENDAR", f.read())
        with page.expect_download() as dl:
            page.click("#save-project")
        with open(dl.value.path(), encoding="utf-8") as f:
            self.assertIn('"kind": "section-104-project"', f.read())
        ctx.close()

    def test_project_file_reopens(self):
        ctx, page = self.open()
        with page.expect_download() as dl:
            page.click("#save-project")
        saved = dl.value.path()
        page.click("#use-own")
        page.set_input_files("#project-input", saved)
        page.wait_for_timeout(400)
        self.assertIn("11 files", page.inner_text("#tab-statements"))
        self.assertIn("£1,577.46", page.inner_text("#hero-detail"))
        ctx.close()

    def test_inside_a_frame(self):
        frame_page = os.path.join(tempfile.mkdtemp(), "frame.html")
        with open(frame_page, "w") as f:
            f.write('<!doctype html><title>frame</title><iframe src="%s" style="width:1000px;height:800px" sandbox="allow-scripts allow-downloads allow-same-origin"></iframe>' % URL)
        ctx, page = self.open(url="file://" + frame_page)
        page.wait_for_timeout(500)
        fr = page.frames[1]
        self.assertIn("£1,577.46", fr.inner_text("#hero-detail"))
        fr.click("#tab-year")
        self.assertIn("The tax year", fr.inner_text(".view h2"))
        fr.click("#use-own")
        fr.set_input_files("#file-input", os.path.join(SAMPLE, "gia-main-2025-2026.csv"))
        fr.wait_for_timeout(400)
        self.assertIn("gia-main-2025-2026.csv", fr.inner_text("#views"))
        fr.click("#tab-out")
        with page.expect_download() as dl:
            fr.click(".out-row:has-text('Every year, every sale') button")
        self.assertTrue(os.path.getsize(dl.value.path()) > 100)
        self.assertEqual(self.errors, [])
        ctx.close()

    def test_first_screen_says_what_is_owed_and_by_when(self):
        ctx, page = self.open()
        self.assertIn("£283.94", page.inner_text("#hero-owe"))
        self.assertIn("31 January 2027", page.get_attribute("#hero-owe .leaf", "aria-label"))
        page.click("#see-year")
        page.wait_for_timeout(150)
        self.assertIn("£283.94", page.inner_text(".dialog .marker"))
        page.click("#use-own")
        page.wait_for_timeout(200)
        self.assertFalse(page.is_visible("#hero-owe"))
        self.assertEqual(self.errors, [])
        ctx.close()

    def test_a_window_rolls_up_and_opens_again(self):
        ctx, page = self.open()
        button = page.locator("#rules [data-roll]")
        button.click()
        self.assertFalse(page.is_visible("#hero-example"))
        self.assertEqual(button.get_attribute("aria-expanded"), "false")
        page.click(".menu-b:has-text('Help')")
        page.click("[data-cmd='rules']")
        self.assertTrue(page.is_visible("#hero-example"))
        ctx.close()

    def test_a_fold_stays_open_after_an_edit(self):
        ctx, page = self.open(width=390, height=844)
        page.click("summary:has-text('Show the 8 holdings')")
        name = page.locator("input[aria-label='Name for BTC']")
        name.fill("Bitcoin")
        name.dispatch_event("change")
        page.wait_for_timeout(200)
        self.assertTrue(page.is_visible("input[aria-label='Name for Bitcoin']"))
        ctx.close()

    def test_phone_width_has_no_sideways_scroll(self):
        ctx, page = self.open(width=390, height=844)
        for tab in ("statements", "matching", "year", "plan", "out"):
            page.click("#tab-" + tab)
            page.wait_for_timeout(150)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, tab)
        ctx.close()

    def test_a_tab_pressed_far_down_opens_at_the_top_of_its_page(self):
        for width, height in ((390, 844), (1280, 800)):
            ctx, page = self.open(width=width, height=height)
            page.click("#tab-matching")
            page.evaluate("window.scrollTo(0, 2600)")
            page.click("#tab-year")
            page.wait_for_timeout(200)
            title, tabs = page.locator(".view h2").first.bounding_box(), page.locator("#lanes").bounding_box()
            self.assertGreaterEqual(title["y"], tabs["y"] + tabs["height"] - 1)
            self.assertLess(title["y"], height / 2)
            ctx.close()

    def test_trades_waiting_for_a_rate_are_not_called_no_trades(self):
        ctx, page = self.open(width=390, height=844)
        page.click("#use-own")
        page.evaluate("(f) => S104UI.addFiles([f])", {"name": "dollars.csv", "text": (
            "Date,Type,Ticker,Quantity,Price,Currency,Fees\n2024-01-02,Buy,ZZT,10,100,USD,0\n2024-06-03,Sell,ZZT,10,128,USD,0\n")})
        page.wait_for_timeout(200)
        self.assertIn("2 trades", page.evaluate("document.getElementById('tab-statements').textContent"))
        self.assertIn("2 waiting for an exchange rate", page.inner_text("#reading"))
        self.assertIn("1 thing to fix", page.inner_text("#toast"))
        self.assertTrue(page.evaluate("document.querySelector('#reading .sign').getBoundingClientRect().top < innerHeight / 2"))
        for tab in ("matching", "year", "plan"):
            page.click("#tab-" + tab)
            page.wait_for_timeout(100)
            self.assertIn("2 trades are waiting for an exchange rate", page.inner_text("#views"), tab)
        page.click("text=Get the rates")
        page.wait_for_timeout(200)
        self.assertIn("Bank of England", page.evaluate("document.activeElement.textContent"))
        ctx.close()

    def test_a_plan_to_sell_more_than_you_hold_says_so(self):
        ctx, page = self.open()
        page.click("#tab-plan")
        page.click("text=Plan: sell 80")
        page.wait_for_timeout(200)
        page.fill("[data-k='plan-qty-1']", "9999")
        page.keyboard.press("Tab")
        page.wait_for_timeout(200)
        self.assertIn("9,919 of the 9,999 are not covered", page.inner_text("#views"))
        page.fill("[data-k='plan-qty-1']", "80")
        page.keyboard.press("Tab")
        page.wait_for_timeout(200)
        self.assertNotIn("are not covered", page.inner_text("#views"))
        ctx.close()

    def test_income_below_zero_is_refused(self):
        ctx, page = self.open()
        page.click("#tab-year")
        page.fill("[data-k='income']", "-5")
        page.keyboard.press("Tab")
        page.wait_for_timeout(200)
        self.assertEqual(page.input_value("[data-k='income']"), "34000")
        self.assertIn("£283.94", page.inner_text(".dialog .marker"))
        ctx.close()

    def test_phone_keeps_the_chosen_holding_in_sight(self):
        ctx, page = self.open(width=390, height=844)
        page.click("#tab-matching")
        page.locator(".chip").last.click()
        page.wait_for_timeout(200)
        box = page.locator(".chip[aria-pressed='true']").bounding_box()
        self.assertGreaterEqual(box["x"], 0)
        self.assertLessEqual(box["x"] + min(box["width"], 300), 390)
        ctx.close()

    def test_the_narrowest_phones_do_not_grow_a_wider_page(self):
        for width in (320, 360):
            ctx = self.browser.new_context(viewport={"width": width, "height": 700}, is_mobile=True, has_touch=True, reduced_motion="reduce")
            page = ctx.new_page()
            page.goto(URL)
            for tab in ("statements", "matching", "year", "plan", "out"):
                page.tap("#tab-" + tab)
                page.evaluate("document.querySelectorAll('#views details').forEach(d => { d.open = true; })")
                page.wait_for_timeout(100)
                self.assertEqual(page.evaluate("innerWidth"), width, tab)
            ctx.close()

    def test_motion_never_hides_content(self):
        ctx, page = self.open(motion="no-preference")
        page.click("#tab-year")
        page.wait_for_timeout(1800)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        page.wait_for_timeout(700)
        hidden = page.evaluate("document.querySelectorAll('.reveal.waiting').length")
        self.assertEqual(hidden, 0)
        ctx.close()
        ctx, page = self.open(motion="reduce")
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('motion')"))
        ctx.close()


if __name__ == "__main__":
    if not os.path.exists(APP):
        sys.exit("Build the app first: node tools/build.js")
    unittest.main(verbosity=1)
