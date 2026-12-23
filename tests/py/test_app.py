"""Drives the browser app in headless Chromium through the jobs people do on
its sheets: finding the row that disagrees, leaving a row out and putting it
back, unlocking a statement, and saving. Skipped when Playwright for Python is
not installed.

    python3 -m unittest tests.py.test_app
"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
SAMPLES = os.path.join(ROOT, "samples")
AWKWARD = os.path.join(SAMPLES, "awkward")
LOCKED = os.path.join(AWKWARD, "northgate-saver-2026 (password is fudge).pdf")
SEPTEMBER = os.path.join(SAMPLES, "kestrel-vale-2026-09.pdf")
CARD = os.path.join(SAMPLES, "larkspur-card-2026-11.pdf")

# The payment of 46.00 on 9 November is missing, so the row after it disagrees.
LOST = (b"Date,Description,Money out,Money in,Balance\r\n"
        b"02/11/2026,Turnip Yard Grocers,12.40,,487.60\r\n"
        b"04/11/2026,Rent share,,325.00,812.60\r\n"
        b"12/11/2026,Deposit,150.00,,616.60\r\n"
        b"17/11/2026,Tutoring,,60.00,676.60\r\n")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright for Python is not installed")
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

    def open(self, width=1280, height=900):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion="reduce", accept_downloads=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(APP)
        self.status(page, "4 statements")
        return page

    def status(self, page, words):
        page.wait_for_function("w => document.getElementById('panel-status').textContent.includes(w)", arg=words)

    def feed(self, page, files, words):
        page.set_input_files("#file-input", files)
        self.status(page, words)
        page.wait_for_selector("#sheet-in:not([hidden])")

    def sheet(self, page, name):
        page.click('.panel-keys a[href="#sheet-%s"]' % name)

    def lost(self):
        return {"name": "november.csv", "mimeType": "text/csv", "buffer": LOST}

    def test_a_statement_with_a_row_to_look_at_leads_to_that_row(self):
        page = self.open()
        self.feed(page, self.lost(), "1 to look at")
        page.get_by_role("button", name="Go to that row").click()
        self.assertEqual(page.locator("#rows tr[data-id]").count(), 1)
        self.assertIn("Deposit", page.inner_text("#rows"))
        # Files fed in afterwards are not hidden behind that filter.
        self.feed(page, SEPTEMBER, "2 statements")
        self.sheet(page, "rows")
        self.assertEqual(page.get_attribute("#rows-show-all", "aria-pressed"), "true")
        self.assertEqual(self.errors, [])

    def test_a_row_left_out_stays_in_its_place_and_can_be_put_back(self):
        page = self.open()
        self.feed(page, SEPTEMBER, "1 statement")
        self.sheet(page, "rows")
        rows = page.locator("#rows tr[data-id]")
        total = rows.count()
        name = rows.nth(3).locator(".desc").inner_text()
        rows.nth(3).click()
        page.get_by_role("button", name="Leave this row out").click()
        self.status(page, "%d rows" % (total - 1))
        self.assertEqual(rows.count(), total)
        self.assertIn(name, rows.nth(3).inner_text())
        self.assertIn("Left out by you", rows.nth(3).inner_text())
        self.assertIn("%d rows" % (total - 1), page.inner_text("#rows tfoot"))
        self.assertEqual(page.evaluate("document.activeElement.textContent"), "Put it back")
        page.keyboard.press("Enter")
        self.status(page, "%d rows" % total)
        self.assertEqual(rows.nth(3).locator(".desc").inner_text(), name)
        self.assertTrue(rows.nth(3).evaluate("tr => tr === document.activeElement"))
        self.assertEqual(self.errors, [])

    def test_a_locked_statement_is_asked_for_first_and_keeps_the_keyboard(self):
        page = self.open()
        self.feed(page, [SEPTEMBER, LOCKED], "1 unread")
        self.assertIn("Could not be read", page.locator("#statements .acct").first.inner_text())
        box = page.locator("#statements input[type=password]")
        box.fill("wrong")
        box.press("Enter")
        self.assertIn("That password does not open this file", page.inner_text("#statements"))
        self.assertTrue(box.evaluate("i => i === document.activeElement"))
        box.fill("fudge")
        box.press("Enter")
        self.status(page, "2 statements")
        self.assertEqual(self.errors, [])

    def test_the_receipt_claims_only_what_was_checked(self):
        page = self.open()
        self.feed(page, os.path.join(AWKWARD, "larkspur-card-recent.ofx"), "1 statement")
        self.sheet(page, "out")
        with page.expect_download():
            page.click(".save-big")
        words = page.inner_text(".receipt")
        self.assertNotIn("Every one was checked", words)
        self.assertIn("could not be checked", words)
        # Feeding in more makes the receipt out of date, so it goes.
        self.feed(page, SEPTEMBER, "2 statements")
        self.sheet(page, "out")
        self.assertEqual(page.locator(".receipt").count(), 0)

    def test_an_account_that_arrives_later_is_saved_too(self):
        page = self.open()
        self.feed(page, [SEPTEMBER, LOCKED], "1 unread")
        self.sheet(page, "out")
        first = page.locator('#export input[id^="out-acc-"]').first
        first.uncheck()
        self.feed(page, CARD, "2 statements")
        self.sheet(page, "out")
        ticks = page.locator('#export input[id^="out-acc-"]').evaluate_all("a => a.map(x => x.checked)")
        self.assertEqual(sorted(ticks), [False, True])

    def test_every_key_and_the_page_picker_fit_a_narrow_phone(self):
        page = self.open(320, 640)
        over = "sel => [...document.querySelectorAll(sel)].filter(e => e.getBoundingClientRect().right > innerWidth).length"
        self.assertEqual(page.evaluate(over, ".panel-keys a"), 0)
        self.feed(page, os.path.join(AWKWARD, "pennyroyal-2026-02-to-03 (font without a letter map).pdf"), "1 statement")
        self.sheet(page, "map")
        self.assertEqual(page.evaluate(over, ".map-pick select"), 0)


if __name__ == "__main__":
    unittest.main()
