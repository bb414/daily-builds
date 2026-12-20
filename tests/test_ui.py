"""Drives the page in headless Chromium: the sample opens worked through, the
doubles can be settled, files can be brought in, saved, read back and checked.
Skipped when Playwright for Python is not installed."""

import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, 'Playwright for Python is not installed')
class PageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, **kw):
        ctx = self.browser.new_context(viewport={'width': width, 'height': 800}, accept_downloads=True, reduced_motion='reduce', **kw)
        page = ctx.new_page()
        self.errors, self.requests = [], []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        page.goto(APP)
        page.wait_for_selector('#c-out .drums')
        self.addCleanup(ctx.close)
        return page

    def test_opens_on_the_sample_worked_through(self):
        page = self.open()
        self.assertIn('288 cards in', page.inner_text('#c-in'))
        self.assertIn('168 people out', page.inner_text('#c-out'))
        self.assertEqual(page.locator('#lamps .lamp.lit').count(), 7)
        self.assertIn('Probably the same person', page.inner_text('#view-doubles h2'))
        self.assertIn('Robert Hartley', page.inner_text('#result'))
        self.assertIn('also known as Dad', page.inner_text('#result'))
        self.assertEqual(page.evaluate('document.documentElement.scrollWidth'), 1280)
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])

    def test_settling_doubles_turns_lamps_off(self):
        page = self.open()
        page.click('[data-act="decide"][data-action="merge"]')
        self.assertEqual(page.locator('#lamps .lamp.lit').count(), 6)
        page.click('[data-act="decide"][data-action="apart"]')
        self.assertEqual(page.locator('#lamps .lamp.lit').count(), 5)
        self.assertIn('170 people out', page.inner_text('#c-out'))
        page.click('#toast [data-act="undo"]')
        self.assertIn('168 people out', page.inner_text('#c-out'))
        page.click('[data-act="settle-rest"]')
        self.assertEqual(page.locator('#lamps .lamp.lit').count(), 0)
        self.assertEqual(self.errors, [])

    def test_everyone_search_and_detail(self):
        page = self.open()
        page.click('#tab-everyone')
        page.fill('#ev-search', '07700 900548')
        page.wait_for_timeout(300)
        rows = page.locator('#ev-list .person')
        self.assertEqual(rows.count(), 1)
        rows.first.locator('button').first.click()
        detail = page.inner_text('#ev-list .detail')
        self.assertIn('old-android-contacts.vcf', detail)
        self.assertIn('the 0 at the start had gone', detail)
        self.assertEqual(self.errors, [])

    def test_save_read_back_and_check_the_move(self):
        page = self.open()
        page.click('#tab-put')
        with page.expect_download() as dl:
            page.click('[data-act="export"]')
        path = dl.value.path()
        self.assertEqual(dl.value.suggested_filename, 'contacts-for-iphone.vcf')
        with open(path, 'rb') as f:
            text = f.read().decode('utf-8')
        self.assertEqual(text.count('BEGIN:VCARD'), 168)
        self.assertIn("You're through", page.inner_text('#through'))
        self.assertIn('all 168 people', page.inner_text('#through'))
        # The new phone lost two people on import.
        cards = text.split('END:VCARD\r\n')
        lost = [c for c in cards if 'FN:Jiří Novák' in c or 'FN:Ella Brooks' in c]
        kept = 'END:VCARD\r\n'.join(c for c in cards if c not in lost)
        tmp = tempfile.mkdtemp()
        back = os.path.join(tmp, 'from-icloud.vcf')
        with open(back, 'w', encoding='utf-8') as f:
            f.write(kept)
        page.click('#tab-check')
        page.set_input_files('#check-input', back)
        page.wait_for_selector('.verdict-line')
        self.assertIn('2 people are missing', page.inner_text('#view-check'))
        self.assertIn('Jiří Novák', page.inner_text('#view-check'))
        with page.expect_download() as dl2:
            page.click('[data-act="save-missing"]')
        with open(dl2.value.path(), 'rb') as f:
            self.assertEqual(f.read().decode('utf-8').count('BEGIN:VCARD'), 2)
        self.assertEqual(self.errors, [])

    def test_before_you_save_fixes_in_one_click(self):
        page = self.open()
        page.click('#tab-put')
        before = page.inner_text('.before')
        self.assertIn('7 doubles are still waiting', before)
        self.assertIn('exmaple.com', before)
        self.assertIn('Daniel Ashworth', before)
        page.click('[data-act="fix-all-emails"]')
        self.assertNotIn('exmaple.com', page.inner_text('.before'))
        page.click('[data-act="see-check"]')
        self.assertFalse(page.is_hidden('#view-everyone'))
        self.assertIn('Daniel Ashworth', page.inner_text('#ev-list'))
        self.assertEqual(self.errors, [])

    def test_own_files_replace_the_sample(self):
        page = self.open()
        page.set_input_files('#file-input', [os.path.join(ROOT, 'samples', 'awkward', 'committee-pasted.txt'),
                                             os.path.join(ROOT, 'samples', 'awkward', 'not-really-contacts.vcf')])
        page.wait_for_selector('#view-lines:not([hidden]) .line')
        text = page.inner_text('#view-lines')
        self.assertIn('committee-pasted.txt', text)
        self.assertIn('picture, not an address book', text)
        self.assertNotIn('old-android-contacts.vcf', text)
        self.assertIn('4 people out', page.inner_text('#c-out'))
        self.assertEqual(self.errors, [])

    def test_mapping_a_column_changes_the_book(self):
        page = self.open()
        page.click('#tab-lines')
        sel = page.locator('select[data-act="map"]').nth(1)
        sel.select_option('skip')
        page.wait_for_timeout(200)
        page.click('#tab-everyone')
        page.fill('#ev-search', 'Jon Webb')
        page.wait_for_timeout(300)
        page.locator('#ev-list .person button').first.click()
        self.assertNotIn('Position:', page.inner_text('#ev-list .detail'))
        self.assertEqual(self.errors, [])

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(width=390)
        for tab in ['lines', 'doubles', 'everyone', 'put', 'check']:
            page.click('#tab-' + tab)
            page.wait_for_timeout(150)
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, tab)
        self.assertEqual(self.errors, [])

    def test_works_inside_a_frame(self):
        ctx = self.browser.new_context(viewport={'width': 1100, 'height': 800}, accept_downloads=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        host = os.path.join(tempfile.mkdtemp(), 'host.html')
        with open(host, 'w', encoding='utf-8') as f:
            f.write('<!doctype html><title>host</title><iframe id="f" src="%s" style="width:1000px;height:760px;border:0"></iframe>' % APP)
        page.goto('file://' + host)
        frame = page.frame_locator('#f')
        frame.locator('#c-out .drums').wait_for()
        frame.locator('#tab-put').click()
        with page.expect_download() as dl:
            frame.locator('[data-act="export"]').click()
        self.assertTrue(dl.value.suggested_filename.endswith('.vcf'))
        self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
