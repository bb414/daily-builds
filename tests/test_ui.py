"""Drives the real app in headless Chromium: loading files, picking columns,
the views, downloads, working inside a frame, and no network requests.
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
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, url=APP):
        page = self.browser.new_page(viewport={'width': width, 'height': height}, accept_downloads=True)
        self.errors, self.requests = [], []
        page.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        page.goto(url)
        page.wait_for_selector('#steps .step')
        return page

    def tmp(self, name, text):
        d = tempfile.mkdtemp()
        p = os.path.join(d, name)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(text)
        return p

    def test_opens_worked_through_with_no_errors_or_requests(self):
        page = self.open()
        self.assertIn('£692.93', page.inner_text('#hero-lede'))
        self.assertIn('3.5 h unpaid', page.inner_text('#steps'))
        for view in ['check', 'hours', 'year', 'takeaway', 'payslips']:
            page.click('.step[data-go="%s"]' % view)
            self.assertTrue(page.is_visible('#' + view))
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])
        page.close()

    def test_own_files_replace_the_sample_and_messy_rows_are_explained(self):
        page = self.open()
        page.set_input_files('#file-input', os.path.join(ROOT, 'samples', 'messy', 'northgate-payslips-by-hand.csv'))
        page.wait_for_function("document.querySelector('#import-report').innerText.includes('TBC')")
        report = page.inner_text('#import-report')
        self.assertIn('14 payslips', report)
        self.assertIn('Pay date "TBC" could not be read.', report)
        self.assertIn('Duplicate of the payslip paid on', report)
        self.assertNotIn('Sample', page.inner_text('#who'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_column_picker_reads_an_unknown_table(self):
        page = self.open()
        path = self.tmp('mystery.csv', 'When,Paid,Kept\n28/11/2026,120.00,96.00\n05/12/2026,80.00,64.00\n')
        page.set_input_files('#file-input', path)
        page.wait_for_selector('select[data-act="col-key"]')
        self.assertIn('Pick what each column holds', page.inner_text('#import-report'))
        page.select_option('select[data-act="col-key"][data-col="0"]', 'payDate')
        page.select_option('select[data-act="col-key"][data-col="1"]', 'gross')
        page.select_option('select[data-act="col-key"][data-col="2"]', 'net')
        page.wait_for_function("document.querySelector('#import-report').innerText.includes('2 payslips')")
        self.assertIn('2 payslips', page.inner_text('#steps'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_picking_a_payslip_shows_that_payslip(self):
        page = self.open()
        page.click('.step[data-go="check"]')
        value = page.evaluate("Array.from(document.querySelectorAll('#slip-pick option')).find(o => o.textContent.startsWith('24 Jul')).value")
        page.select_option('#slip-pick', value)
        page.wait_for_function("document.querySelector('.slip-head').innerText.includes('24 Jul 2026')")
        self.assertIn('1257L M1', page.inner_text('.slip-head'))
        page.click('.line-btn:has-text("Income tax")')
        self.assertIn('Non-cumulative basis', page.inner_text('#check'))
        page.close()

    def test_paste_type_and_correct(self):
        page = self.open()
        page.click('[data-act="toggle-paste"]')
        page.fill('#paste-text', 'Corner Cafe\nPay date: 28/11/2026\nTax code: 1257L\nBasic pay 40.00 12.71 508.40\nPAYE tax 0.00\nNational Insurance 0.00\nNet pay 508.40\n')
        page.click('[data-act="read-paste"]')
        page.wait_for_function("document.querySelector('#steps').innerText.includes('1 payslip')")
        page.click('.step[data-go="check"]')
        self.assertIn('Every line on this payslip adds up', page.inner_text('#check'))
        page.click('[data-act="toggle-fix"]')
        page.fill('[data-fix="tax"]', '101.60')
        page.click('[data-act="apply-fix"]')
        page.wait_for_function("document.querySelector('#check').innerText.includes('not match')")
        self.assertIn('BR', page.inner_text('#check'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_earlier_job_and_year_inputs(self):
        page = self.open()
        page.click('.step[data-go="year"]')
        before = page.inner_text('.year-big')
        page.fill('#e-name', 'Summer cafe')
        page.fill('#e-pay', '1800')
        page.fill('#e-tax', '64')
        page.click('[data-act="add-earlier"]')
        page.wait_for_function("document.querySelector('.earlier-list') !== null")
        self.assertIn('Summer cafe', page.inner_text('.earlier-list'))
        self.assertNotEqual(before, page.inner_text('.year-big'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_downloads_and_messages(self):
        page = self.open()
        page.click('.step[data-go="takeaway"]')
        for kind, ext in [('ledger', '.csv'), ('checks', '.csv'), ('shifts', '.csv'), ('ics', '.ics'), ('save', '.json')]:
            with page.expect_download() as d:
                page.click('[data-act="file"][data-kind="%s"]' % kind)
            dl = d.value
            self.assertTrue(dl.suggested_filename.endswith(ext), dl.suggested_filename)
            with open(dl.path(), encoding='utf-8-sig') as fh:
                text = fh.read()
            self.assertGreater(len(text), 100)
        self.assertIn('Saved', page.inner_text('#done-note'))
        with page.expect_download() as d:
            page.click('[data-act="eml"]')
        with open(d.value.path(), encoding='utf-8') as fh:
            self.assertIn('Subject: Questions about my payslips', fh.read())
        self.assertEqual(self.errors, [])
        page.close()

    def test_works_inside_a_frame(self):
        frame_page = self.tmp('frame.html', '<!doctype html><title>frame</title><iframe src="%s" style="width:1000px;height:800px" sandbox="allow-scripts allow-downloads allow-same-origin"></iframe>' % APP)
        page = self.browser.new_page(viewport={'width': 1100, 'height': 900}, accept_downloads=True)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto('file://' + frame_page)
        frame = page.frame_locator('iframe')
        frame.locator('.step[data-go="year"]').click()
        self.assertIn('too much tax', frame.locator('#year').inner_text())
        frame.locator('#file-input').set_input_files(os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-04.txt'))
        frame.locator('#steps').get_by_text('1 payslip').wait_for()
        frame.locator('.step[data-go="takeaway"]').click()
        with page.expect_download() as d:
            frame.locator('[data-act="file"][data-kind="ledger"]').click()
        self.assertTrue(d.value.suggested_filename.endswith('.csv'))
        self.assertEqual(errors, [])
        page.close()

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(390, 844)
        for view in ['payslips', 'check', 'hours', 'year', 'takeaway']:
            page.click('.step[data-go="%s"]' % view)
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, view)
        page.close()

    def test_a_step_always_opens_at_its_top(self):
        page = self.open(390, 844)
        page.emulate_media(reduced_motion='reduce')
        page.reload()
        page.click('.step[data-go="year"]')
        page.evaluate('window.scrollTo(0, document.documentElement.scrollHeight)')
        page.click('.step[data-go="hours"]')
        page.wait_for_timeout(100)
        self.assertGreaterEqual(page.evaluate("document.querySelector('#h-hours').getBoundingClientRect().top"), 0)
        page.close()

    def test_hours_on_a_phone_show_the_problem_and_fold_the_rest(self):
        page = self.open(390, 844)
        page.click('.step[data-go="hours"]')
        text = page.inner_text('#hours')
        for bit in ['£40.25', '£105.85', '£342.00', '33.5 h', '62.8 h']:
            self.assertIn(bit, text)
        self.assertLess(page.evaluate("document.querySelector('#hours').offsetHeight"), 3800)
        page.click('#hours .phone-fold summary >> text=Hours in each pay period')
        self.assertTrue(page.locator('#hours .phone-fold .hours-table').is_visible())
        page.click('#hours [data-act="show-all"]')
        self.assertTrue(page.locator('#hours .phone-fold .hours-table').is_visible(), 'still open after the page is drawn again')
        page.close()

    def test_removing_a_job_can_be_undone(self):
        page = self.open()
        rows = page.locator('tr[data-slip]').count()
        page.click('[data-act="toggle-job"]')
        page.click('[data-act="remove-job"]')
        self.assertLess(page.locator('tr[data-slip]').count(), rows)
        page.click('#toast .link-btn')
        self.assertEqual(page.locator('tr[data-slip]').count(), rows)
        page.close()

    def test_a_new_check_does_not_overwrite_the_last_one(self):
        ctx = self.browser.new_context()
        page = ctx.new_page()
        page.goto(APP)
        page.set_input_files('#file-input', os.path.join(ROOT, 'samples', 'messy', 'northgate-payslips-by-hand.csv'))
        page.locator('#who').get_by_text('14 payslips').wait_for()
        page.reload()
        page.set_input_files('#file-input', os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-04.txt'))
        page.locator('#who').get_by_text('1 payslip').wait_for()
        page.click('[data-act="reopen"]')
        self.assertIn('14 payslips', page.inner_text('#who'))
        page.click('[data-act="reopen"]')
        self.assertIn('1 payslip', page.inner_text('#who'))
        self.assertNotIn('14 payslips', page.inner_text('#who'))
        ctx.close()

    def test_text_that_could_not_be_read_stays_in_the_box(self):
        page = self.open()
        page.click('.step[data-go="hours"]')
        page.fill('#rota-text', 'Sat 5 Dec 9am-5pm, 30 min break\nsome time on Sunday')
        page.click('[data-act="add-rota"]')
        self.assertEqual(page.input_value('#rota-text'), 'some time on Sunday')
        page.close()

    def test_text_that_is_not_a_payslip_is_not_counted_as_one(self):
        page = self.open()
        page.click('[data-act="toggle-paste"]')
        page.fill('#paste-text', 'nothing useful here at all')
        page.click('[data-act="read-paste"]')
        self.assertIn('No pay date or amounts were found', page.inner_text('#import-report'))
        self.assertEqual(page.locator('tr[data-slip]').count(), 0)
        self.assertEqual(page.input_value('#paste-text'), 'nothing useful here at all')
        page.close()

    def test_payslips_fit_the_width_of_a_small_phone_and_a_tablet(self):
        for width in (320, 768):
            page = self.open(width)
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), width)
            page.close()

    def test_tab_and_a_typed_date_keep_your_place(self):
        page = self.open()
        page.click('[data-act="toggle-person"]')
        page.fill('#p-name', 'Sam')
        page.keyboard.press('Tab')
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate('document.activeElement.id'), 'p-dob')
        page.keyboard.type('03042006', delay=20)
        typed = page.input_value('#p-dob')
        self.assertTrue(typed.startswith('2006-'), typed)
        page.keyboard.press('Tab')
        page.wait_for_timeout(100)
        self.assertEqual(page.input_value('#p-dob'), typed)
        page.close()

    def test_complete_without_scripts(self):
        ctx = self.browser.new_context(java_script_enabled=False)
        page = ctx.new_page()
        page.goto(APP)
        # Headings are printed in capitals by the stylesheet, so compare without case.
        text = page.inner_text('body').upper()
        for bit in ['£692.93', 'Line by line', 'Hours worked, hours paid', '931L', 'What to send']:
            self.assertIn(bit.upper(), text)
        ctx.close()


if __name__ == '__main__':
    unittest.main()
