"""Drives the built app (app/index.html) in headless Chromium: every view, uploads,
downloads, saving and reopening a plan, a frame like the portfolio site's, phone width,
reduced motion and a large file. No network request is allowed.

    node tools/build_app.js && python3 -m unittest tests/test_ui.py
"""
import json
import os
import random
import tempfile
import unittest
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'index.html')
APP_URL = 'file://' + APP
MESSY = os.path.join(ROOT, 'data', 'messy')
SAMPLE = os.path.join(ROOT, 'data', 'sample')


def slurp(path):
    with open(path, encoding='utf-8') as fh:
        return fh.read()


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, reduced=False, url=APP_URL):
        ctx = self.browser.new_context(viewport={'width': width, 'height': height}, accept_downloads=True,
                                       reduced_motion='reduce' if reduced else 'no-preference')
        page = ctx.new_page()
        self.errors = []
        self.requests = []
        page.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        page.on('pageerror', lambda e: self.errors.append(str(e)))

        def guard(route):
            u = route.request.url
            if u.startswith(('file:', 'data:', 'blob:')):
                route.continue_()
            else:
                self.requests.append(u)
                route.abort()
        ctx.route('**/*', guard)
        page.goto(url)
        page.wait_for_function("document.querySelector('#heroLine').textContent.indexOf('On Thursday') >= 0")
        self.addCleanup(ctx.close)
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [], 'console errors')
        self.assertEqual(self.requests, [], 'network requests')

    def test_opens_worked_through_on_the_sample(self):
        page = self.open()
        hero = page.inner_text('#heroLine')
        self.assertIn('two orders to send today worth', hero)
        self.assertEqual(page.get_attribute('#tab-shelves', 'aria-selected'), 'true')
        self.assertTrue(page.is_visible('#view-shelves table.shelf'))
        self.assertIn('run short', page.inner_text('#st-shelves'))
        self.assertTrue(page.is_visible('#chartBox svg'))

    def test_every_view_shows_its_part_of_the_job(self):
        page = self.open()
        for view, text in [('files', 'Your files'), ('shelves', 'Shelves on'), ('moves', 'Moves'),
                           ('orders', 'Orders'), ('send', 'Today, ')]:
            page.click('#tab-' + view)
            self.assertTrue(page.is_visible('#view-' + view))
            # headings are printed in capitals, like a receipt, so compare without case
            self.assertIn(text.lower(), page.inner_text('#view-' + view + ' h2').lower())
        # arrow keys move between the steps
        page.focus('#tab-send')
        page.keyboard.press('ArrowLeft')
        self.assertEqual(page.get_attribute('#tab-orders', 'aria-selected'), 'true')

    def test_picking_a_square_explains_it(self):
        page = self.open()
        cells = page.query_selector_all('#view-shelves .cell[data-key]')
        self.assertGreater(len(cells), 50)
        cells[5].click()
        self.assertEqual(cells[5].get_attribute('aria-pressed'), 'true')
        self.assertTrue(page.is_visible('#detail .reasons li'))
        page.click('#view-shelves [data-f="short"]')
        shown = page.query_selector_all('#view-shelves tbody tr:not(.group)')
        self.assertGreater(len(shown), 0)
        page.fill('#view-shelves input[type="search"]', 'fudge')
        page.wait_for_timeout(300)
        names = page.inner_text('#view-shelves tbody')
        self.assertIn('fudge', names.lower())
        self.assertNotIn('Brownie', names)

    def test_changing_an_order_updates_the_totals_and_can_be_undone(self):
        page = self.open()
        page.click('#tab-orders')
        before = page.inner_text('.total-big')
        page.click('#view-orders [data-act="step"][data-d="1"] >> nth=0')
        after = page.inner_text('.total-big')
        self.assertNotEqual(before, after)
        self.assertTrue(page.is_visible('#view-orders tr.changed'))
        page.click('#view-orders [data-act="reset"] >> nth=0')
        self.assertEqual(page.inner_text('.total-big'), before)
        page.click('#view-orders [data-act="why"] >> nth=0')
        self.assertTrue(page.is_visible('#view-orders .why-row li'))
        # taking a one-case line off leaves it listed, ready to put back
        page.click('#view-orders [data-act="step"][data-d="-1"] >> nth=0')
        self.assertTrue(page.is_visible('#view-orders tr.removed'))
        page.click('#view-orders tr.removed [data-act="reset"]')
        self.assertEqual(page.inner_text('.total-big'), before)

    def test_downloads_are_the_files_they_say(self):
        page = self.open()
        page.click('#tab-orders')
        with page.expect_download() as d:
            page.click('#view-orders [data-act="eml"] >> nth=0')
        dl = d.value
        self.assertTrue(dl.suggested_filename.endswith('.eml'))
        text = slurp(dl.path())
        self.assertTrue(text.startswith('To: '))
        self.assertIn('X-Unsent: 1', text)
        self.assertTrue(page.is_visible('#view-orders .stamp'))
        page.click('#tab-send')
        for act, ext in [('dlAllOrders', '.csv'), ('ics', '.ics'), ('dlPlan', '.csv'), ('dlMoves', '.csv')]:
            with page.expect_download() as d:
                page.click('#view-send .export[data-act="%s"]' % act)
            self.assertTrue(d.value.suggested_filename.endswith(ext), act)
        self.assertTrue(page.is_visible('#doneNote'))
        ics = None
        with page.expect_download() as d:
            page.click('#view-send .export[data-act="ics"]')
        ics = slurp(d.value.path())
        self.assertTrue(ics.startswith('BEGIN:VCALENDAR'))

    def test_own_files_replace_the_sample_and_problems_are_explained(self):
        page = self.open()
        page.click('#useOwnBtn')
        self.assertEqual(page.get_attribute('#tab-files', 'aria-selected'), 'true')
        files = [os.path.join(SAMPLE, f) for f in ('products.csv', 'suppliers.csv')] + \
            [os.path.join(MESSY, f) for f in ('station-semicolons-with-totals.csv', 'stock-count-pasted-from-phone.txt',
                                              'not-a-spreadsheet.bin')]
        page.set_input_files('#filePicker', files)
        page.wait_for_function("document.querySelectorAll('#fileList .file').length === 5")
        text = page.inner_text('#view-files')
        self.assertIn('does not look like a text or CSV file', text)
        self.assertIn('station-semicolons-with-totals.csv', text)
        self.assertIn('left out', text)
        self.assertIn('Your files', page.inner_text('#context'))
        # details show the reasons rows were left out
        page.click('#fileList .file:nth-child(3) [data-act="fileToggle"]')
        self.assertIn('total row', page.inner_text('#fileList .file:nth-child(3)'))
        # names not on the product list can be matched by picking
        self.assertIn('not on your product list', text)

    def test_names_and_shops_can_be_matched_joined_and_undone(self):
        page = self.open()
        page.click('#useOwnBtn')
        files = [os.path.join(SAMPLE, f) for f in ('products.csv', 'suppliers.csv', 'high-street-till-items.csv',
                                                    'stock-count.csv')] + \
            [os.path.join(MESSY, 'stock-count-pasted-from-phone.txt')]
        page.set_input_files('#filePicker', files)
        page.wait_for_function("document.querySelectorAll('#fileList .file').length === 5")
        # a name not on the list starts unmatched, not quietly matched to its closest guess
        if page.query_selector('#view-files [data-act="acceptClosest"]'):
            first = page.query_selector('#view-files select[data-act="match"]')
            self.assertEqual(first.evaluate('s => s.value'), '')
            page.click('#view-files [data-act="acceptClosest"]')
            self.assertIn('Your choices', page.inner_text('#view-files'))
            page.click('#view-files [data-act="unmatch"] >> nth=0')
        # two spellings of one place can be joined, then pulled apart again
        shops = page.query_selector_all('#view-files .shop-row')
        self.assertGreater(len(shops), 1)
        name = shops[-1].query_selector('b').inner_text()
        target = page.eval_on_selector('#view-files .shop-row:last-child select[data-act="joinShop"] option:nth-child(2)', 'o => o.value')
        page.select_option('#view-files .shop-row:last-child select[data-act="joinShop"]', target)
        self.assertIn(name + ' is joined to ' + target, page.inner_text('#view-files .joined'))
        self.assertEqual(len(page.query_selector_all('#view-files .shop-row')), len(shops) - 1)
        page.click('#view-files [data-act="unjoin"] >> nth=0')
        self.assertEqual(len(page.query_selector_all('#view-files .shop-row')), len(shops))

    def test_cases_can_be_typed_and_products_added(self):
        page = self.open()
        page.click('#tab-orders')
        before = page.inner_text('.total-big')
        box = page.query_selector('#view-orders [data-act="setCases"]')
        key = box.get_attribute('data-key')
        box.fill('7')
        box.press('Enter')
        page.wait_for_function("document.querySelector('#view-orders tr.changed') !== null")
        self.assertEqual(page.eval_on_selector('#view-orders [data-act="setCases"][data-key="%s"]' % key, 'i => i.value'), '7')
        self.assertNotEqual(page.inner_text('.total-big'), before)
        page.click('#view-orders tr.changed [data-act="reset"]')
        self.assertEqual(page.inner_text('.total-big'), before)
        # anything else the supplier sells can be added by hand
        sel = '#view-orders select[data-act="addLine"] >> nth=0'
        value = page.eval_on_selector(sel, 's => s.querySelector("option[value]:not([value=\'\'])").value')
        page.select_option(sel, value)
        added = page.query_selector_all('#view-orders [data-act="setCases"]')
        added = [a for a in added if a.get_attribute('data-key') == value]
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0].evaluate('i => i.value'), '1')
        self.assertNotEqual(page.inner_text('.total-big'), before)

    def test_an_excel_workbook_is_read_on_the_page(self):
        page = self.open()
        page.click('#useOwnBtn')
        page.set_input_files('#filePicker', [os.path.join(MESSY, 'market-hall-sheet.xlsx'), os.path.join(SAMPLE, 'stock-count.csv'),
                                             os.path.join(SAMPLE, 'products.csv')])
        page.wait_for_function("document.querySelectorAll('#fileList .file').length === 3")
        text = page.inner_text('#fileList')
        self.assertIn('market-hall-sheet.xlsx', text)
        self.assertIn('Sales, one column per day. 31 rows read, all used', text)

    def test_the_delivery_page_checks_the_sample_note(self):
        page = self.open()
        page.click('#tab-delivery')
        lead = page.inner_text('#view-delivery .view-lead')
        self.assertIn('ask for a credit of', lead)
        self.assertIn('to raise', page.inner_text('#st-delivery'))
        self.assertIn('Not ordered', page.inner_text('#view-delivery table'))
        with page.expect_download() as d:
            page.click('#view-delivery [data-act="creditEml"]')
        self.assertIn('items short or different', slurp(d.value.path()))
        # typing the counts instead: everything starts as ordered
        page.click('#view-delivery [data-act="clearNote"]')
        self.assertIn('Every line starts as ordered', page.inner_text('#view-delivery .view-lead'))
        first = page.query_selector('#view-delivery input[data-field="units"]')
        first.fill('0')
        first.press('Tab')
        page.wait_for_timeout(200)
        self.assertIn('Not delivered', page.inner_text('#view-delivery table'))
        self.assertIn('1 line short', page.inner_text('#view-delivery .view-lead'))

    def test_the_order_workbook_downloads_as_a_real_xlsx(self):
        import zipfile
        page = self.open()
        page.click('#tab-send')
        with page.expect_download() as d:
            page.click('#view-send .export[data-act="xlsx"]')
        self.assertEqual(d.value.suggested_filename, 'orders-2026-12-03.xlsx')
        with zipfile.ZipFile(d.value.path()) as z:
            self.assertIsNone(z.testzip())
            names = z.namelist()
            sheet = z.read('xl/worksheets/sheet1.xml').decode('utf-8')
        self.assertIn('xl/workbook.xml', names)
        self.assertIn('<f>G2*H2</f>', sheet)
        self.assertIn("each shop's week", page.inner_text('#view-send').lower())

    def test_a_saved_plan_reopens(self):
        page = self.open()
        page.click('#tab-orders')
        page.click('#view-orders [data-act="step"][data-d="1"] >> nth=0')
        total = page.inner_text('.total-big')
        with page.expect_download() as d:
            page.click('#savePlanBtn')
        path = d.value.path()
        data = json.load(open(path, encoding='utf-8'))
        self.assertEqual(data['app'], 'order-day')
        page.click('#view-files [data-act="clear"]') if page.is_visible('#view-files [data-act="clear"]') else None
        page.click('#tab-files')
        page.click('#view-files [data-act="clear"]')
        self.assertNotEqual(page.inner_text('#st-orders'), '')
        page.set_input_files('#planPicker', path)
        page.wait_for_timeout(500)
        page.click('#tab-orders')
        self.assertEqual(page.inner_text('.total-big'), total)

    def test_works_inside_a_frame(self):
        tmp = tempfile.mkdtemp()
        frame_page = os.path.join(tmp, 'frame.html')
        with open(frame_page, 'w', encoding='utf-8') as fh:
            fh.write('<!doctype html><title>Frame</title><iframe id="f" src="%s" style="width:1100px;height:900px"></iframe>' % APP_URL)
        ctx = self.browser.new_context(viewport={'width': 1200, 'height': 1000}, accept_downloads=True)
        page = ctx.new_page()
        self.errors = []
        self.requests = []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.goto('file://' + frame_page)
        frame = page.frame_locator('#f')
        frame.locator('#heroLine').wait_for()
        page.wait_for_timeout(1200)
        self.assertIn('On Thursday', frame.locator('#heroLine').inner_text())
        frame.locator('#tab-orders').click()
        with page.expect_download() as d:
            frame.locator('#view-orders [data-act="csvOrder"]').first.click()
        self.assertTrue(d.value.suggested_filename.endswith('.csv'))
        frame.locator('#tab-files').click()
        frame.locator('#filePicker').set_input_files(os.path.join(MESSY, 'stock-wide-one-column-per-shop.csv'))
        frame.locator('#fileList .file').first.wait_for()
        self.assertIn('one column per shop', frame.locator('#fileList').inner_text())
        ctx.close()

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(width=390, height=844)
        for view in ('files', 'shelves', 'moves', 'orders', 'send'):
            page.click('#tab-' + view)
            page.wait_for_timeout(350)
            wide = page.evaluate('document.documentElement.scrollWidth')
            self.assertLessEqual(wide, 390, view)
        box = page.query_selector('#chartBox svg')
        page.click('#tab-shelves')
        page.click('#view-shelves .cell[data-key] >> nth=0')
        w = page.evaluate("document.querySelector('#chartBox svg').getAttribute('width')")
        self.assertLessEqual(int(w), 390)
        height = page.evaluate("getComputedStyle(document.querySelector('#useOwnBtn')).height")
        self.assertGreaterEqual(float(height.replace('px', '')), 44)

    def test_reduced_motion_shows_everything(self):
        page = self.open(reduced=True)
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('motion')"))
        for view in ('shelves', 'moves', 'orders', 'send'):
            page.click('#tab-' + view)
            hidden = page.evaluate("""Array.from(document.querySelectorAll('#view-%s *')).filter(e => {
                const s = getComputedStyle(e); return s.opacity === '0' && e.offsetParent !== null; }).length""" % view)
            self.assertEqual(hidden, 0, view)

    def test_a_large_export_stays_responsive(self):
        rng = random.Random(7)
        lines = ['Date,Shop,SKU,Product,Units sold']
        skus = ['TF-SC150', 'TF-VA150', 'FW-MC100', 'QL-SL200', 'LB-BR001', 'QL-CC200']
        for d in range(1, 91):
            day = '%02d/%02d/2026' % ((d - 1) % 28 + 1, 9 + (d - 1) // 28)
            for shop in ('High Street', 'Station', 'Market Hall'):
                for sku in skus:
                    for _ in range(rng.randint(15, 45)):
                        lines.append('%s,%s,%s,,1' % (day, shop, sku))
        tmp = tempfile.mkdtemp()
        big = os.path.join(tmp, 'big-till-export.csv')
        with open(big, 'w', encoding='utf-8') as fh:
            fh.write('\n'.join(lines))
        page = self.open()
        page.click('#useOwnBtn')
        started = page.evaluate('Date.now()')
        page.set_input_files('#filePicker', [big, os.path.join(SAMPLE, 'products.csv'), os.path.join(SAMPLE, 'stock-count.csv'),
                                             os.path.join(SAMPLE, 'suppliers.csv')])
        page.wait_for_function("document.querySelectorAll('#fileList .file').length === 4", timeout=30000)
        took = page.evaluate('Date.now()') - started
        self.assertGreater(len(lines), 40000)
        self.assertLess(took, 8000, 'a %d-row export took %d ms' % (len(lines), took))


if __name__ == '__main__':
    unittest.main()
