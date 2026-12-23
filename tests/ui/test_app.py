"""Browser tests: open the app in headless Chromium and do the job.

Run from the repository root (needs Playwright for Python and its Chromium):

    python -m unittest tests.ui.test_app -v

They load app/index.html straight from disk, so build it first with
`python tools/build_app.py`.
"""

import asyncio
import io
import os
import tempfile
import unittest
import zipfile

from pypdf import PdfReader

try:
    from playwright.async_api import async_playwright
except ImportError:  # pragma: no cover
    async_playwright = None

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
SAMPLES = os.path.join(ROOT, 'samples')


def run(coro):
    return asyncio.run(coro)


async def open_app(p, width=1280, height=900, url=APP):
    browser = await p.chromium.launch()
    ctx = await browser.new_context(viewport={'width': width, 'height': height}, accept_downloads=True, reduced_motion='reduce')
    page = await ctx.new_page()
    page.problems = []
    page.on('pageerror', lambda e: page.problems.append('error: ' + str(e)))
    page.on('console', lambda m: m.type == 'error' and page.problems.append('console: ' + m.text))
    page.on('request', lambda r: not r.url.startswith(('file:', 'data:', 'blob:')) and page.problems.append('request: ' + r.url))
    await page.goto(url)
    return browser, page


async def wait_for_samples(page):
    await page.wait_for_function("document.querySelectorAll('.doc-tab').length >= 5", timeout=60000)


async def save_download(page, click):
    async with page.expect_download() as info:
        await click()
    d = await info.value
    path = os.path.join(tempfile.mkdtemp(), d.suggested_filename)
    await d.save_as(path)
    return path


@unittest.skipIf(async_playwright is None, 'Playwright for Python is not installed')
class App(unittest.TestCase):

    def test_opens_worked_through_on_the_sample(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                fact = await page.inner_text('#ledeFact')
                self.assertIn('4 black boxes', fact)
                self.assertIn('Payday advance Swiftcash', fact)
                glows = await page.eval_on_selector_all('.glow', 'els => els.map(e => e.textContent)')
                self.assertIn('31926604', glows)
                self.assertIn('52-41-08', glows)
                status = await page.inner_text('[data-status="saying"]')
                self.assertRegex(status, r'\d+ things to take out')
                self.assertEqual(await page.eval_on_selector_all('.file', 'els => els.length'), 5)
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_black_boxes_lift_and_a_sealed_one_has_nothing_under_it(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                self.assertEqual(await page.locator('.lid').count(), 4)
                await page.locator('.lid').nth(0).focus()
                before = await page.locator('.lid').nth(0).get_attribute('aria-expanded')
                await page.keyboard.press('Enter')
                self.assertNotEqual(await page.locator('.lid').nth(0).get_attribute('aria-expanded'), before)
                await page.click('#liftAll')
                labels = await page.eval_on_selector_all('.lid.up', 'els => els.map(e => e.getAttribute("aria-label")).join(" ")')
                for word in ['Mira Okafor', '52-41-08', '31926604', 'GB11']:
                    self.assertIn(word, labels)
                await page.click('#sealDemo')
                await page.wait_for_selector('#xray.sealed', timeout=60000)
                self.assertIn('none found', await page.inner_text('#ledeFact'))
                self.assertEqual(await page.locator('.glow').count(), 0)
                await page.click('#liftAll')
                self.assertEqual(await page.locator('.lid.up[aria-label$="nothing underneath"]').count(), 4)
                self.assertEqual(await page.locator('.file').count(), 5, 'the sample is not added to your files')
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_seal_download_and_check_every_file(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.click('#sealBtn')
                await page.wait_for_selector('.done-line', timeout=120000)
                self.assertIn('nothing left underneath', await page.inner_text('.done-line'))
                self.assertEqual(await page.eval_on_selector_all('.stamp.bad', 'els => els.length'), 0)
                paths = {}
                for btn in await page.query_selector_all('.res .dl'):
                    path = await save_download(page, btn.click)
                    paths[os.path.basename(path)] = path
                self.assertEqual(sorted(paths), ['affordability-budget redacted.xlsx', 'banking-app-screenshot redacted.png',
                                                 'payslip-march redacted.pdf', 'reference-letter redacted.docx', 'statement-march redacted.pdf'])
                text = ''.join(pg.extract_text() for pg in PdfReader(paths['statement-march redacted.pdf']).pages)
                for gone in ['31926604', '52-41-08', 'GB11', 'Book Barn', 'A Okafor']:
                    self.assertNotIn(gone, text)
                self.assertIn('Mira Okafor', text, 'the name stays for a letting agent, and stays searchable')
                self.assertIn('Student Loans Co refund', text, 'money in stays readable')
                reader = PdfReader(paths['statement-march redacted.pdf'])
                self.assertFalse(reader.metadata)
                pay = ''.join(pg.extract_text() for pg in PdfReader(paths['payslip-march redacted.pdf']).pages)
                self.assertNotIn('PX 52 71 06 A', pay)
                with zipfile.ZipFile(paths['reference-letter redacted.docx']) as z:
                    body = z.read('word/document.xml').decode()
                    self.assertNotIn('late payments', body)
                    self.assertNotIn('07700 900461', body)
                    self.assertNotIn('docProps/thumbnail.jpeg', z.namelist())
                with zipfile.ZipFile(paths['affordability-budget redacted.xlsx']) as z:
                    allx = ''.join(z.read(n).decode('utf-8', 'replace') for n in z.namelist() if n.endswith('.xml'))
                    for gone in ['31926604', '4000 0012 3456 7899', 'Swiftcash', 'Dad pays half', 'mira.okafor']:
                        self.assertNotIn(gone, allx)
                zpath = await save_download(page, lambda: page.click('text=Save all as a zip'))
                with zipfile.ZipFile(zpath) as z:
                    self.assertIn('redaction record.csv', z.namelist())
                    record = z.read('redaction record.csv').decode('utf-8-sig')
                    self.assertTrue(record.startswith('File,Page or part,What'))
                    self.assertNotIn('31926604', record, 'the record never holds the details')
                note = await page.input_value('#handover')
                self.assertIn('Before sending, I took out', note)
                self.assertNotIn('31926604', note)
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_your_own_files_replace_the_sample_and_locked_files_open(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.set_input_files('#addInput', [os.path.join(SAMPLES, 'awkward', 'payslip-february-locked.pdf'),
                                                         os.path.join(SAMPLES, 'awkward', 'not-really-a.pdf'),
                                                         os.path.join(SAMPLES, 'awkward', 'statement-cut-short.pdf')])
                await page.wait_for_selector('.pw-form input', timeout=60000)
                self.assertEqual(await page.eval_on_selector_all('.file', 'els => els.length'), 3, 'the samples made way')
                shelf = await page.inner_text('#shelf')
                self.assertIn('locked with a password', shelf)
                self.assertIn('does not start like a PDF', shelf)
                await page.wait_for_function("/rescued/.test(document.querySelector('#shelf').innerText)", timeout=60000)
                await page.fill('.pw-form input', 'wrong')
                await page.click('.pw-form button')
                await page.wait_for_function("/did not open it/.test(document.querySelector('#shelf').innerText)", timeout=30000)
                await page.fill('.pw-form input', 'sample')
                await page.click('.pw-form button')
                await page.wait_for_function("document.querySelectorAll('.doc-tab').length == 2", timeout=60000)
                self.assertIn('NI number', await page.inner_text('#findList'))
                await page.click('#sealBtn')
                await page.wait_for_selector('.done-line', timeout=120000)
                self.assertIn('nothing left underneath', await page.inner_text('.done-line'))
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_drawing_a_box_and_repeating_it(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.click('#drawToggle')
                box = await page.query_selector('#markLayer')
                b = await box.bounding_box()
                await page.mouse.move(b['x'] + b['width'] * 0.55, b['y'] + b['height'] * 0.02)
                await page.mouse.down()
                await page.mouse.move(b['x'] + b['width'] * 0.95, b['y'] + b['height'] * 0.06, steps=5)
                await page.mouse.up()
                self.assertFalse(await page.is_hidden('#boxTools'))
                await page.click('#boxEveryPage')
                await page.wait_for_timeout(300)
                self.assertEqual(await page.eval_on_selector_all('.m.drawn', 'els => els.length'), 1)
                await page.click('#nextPage')
                await page.wait_for_timeout(800)
                self.assertEqual(await page.eval_on_selector_all('.m.drawn', 'els => els.length'), 1, 'the same box on page 2')
                await page.keyboard.press('Escape')
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_unticking_a_find_and_choosing_a_purpose(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                before = await page.inner_text('[data-status="saying"]')
                await page.check('#pur-public', force=True)
                await page.wait_for_timeout(300)
                after = await page.inner_text('[data-status="saying"]')
                self.assertGreater(int(after.split()[0]), int(before.split()[0]), 'sharing widely hides more')
                if not await page.query_selector('details.fgroup[open]'):
                    await page.click('details.fgroup > summary')
                first_id = await page.get_attribute('details.fgroup[open] .fitem input', 'id')
                await page.click('#' + first_id)
                self.assertFalse(await page.is_checked('#' + first_id))
                self.assertEqual(await page.evaluate('document.activeElement.id'), first_id, 'focus stays on the box just unticked')
                await page.wait_for_timeout(200)
                self.assertEqual(await page.eval_on_selector_all('.m.off', 'els => els.length') > 0, True)
                await page.fill('#wordInput', 'Larch Row')
                await page.press('#wordInput', 'Enter')
                await page.wait_for_timeout(300)
                self.assertIn('Larch Row', await page.inner_text('#wordChips'))
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_works_inside_a_frame_and_at_phone_width(self):
        async def go():
            async with async_playwright() as p:
                host = os.path.join(tempfile.mkdtemp(), 'host.html')
                with open(host, 'w') as f:
                    f.write('<!doctype html><title>host</title><iframe src="%s" style="width:1100px;height:900px" sandbox="allow-scripts allow-downloads allow-same-origin"></iframe>' % APP)
                browser, page = await open_app(p, url='file://' + host)
                frame = page.frames[1]
                await frame.wait_for_function("document.querySelectorAll('.doc-tab').length >= 5", timeout=60000)
                await frame.click('#sealBtn')
                await frame.wait_for_selector('.done-line', timeout=120000)
                path = await save_download(page, lambda: frame.click('.res .dl'))
                self.assertTrue(os.path.getsize(path) > 1000)
                await browser.close()
                browser, page = await open_app(p, width=390, height=844)
                await wait_for_samples(page)
                width = await page.evaluate('document.documentElement.scrollWidth')
                self.assertLessEqual(width, 390, 'nothing wider than the phone')
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_the_result_counts_the_same_things_as_the_summary(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.wait_for_function("document.querySelector('.doc-tab:last-child .n').textContent !== '0'")
                planned = int((await page.inner_text('#sealSum')).split()[0])
                await page.click('#sealBtn')
                await page.wait_for_selector('.done-line', timeout=120000)
                done = await page.inner_text('.done-line')
                self.assertIn('%d things taken out' % planned, done)
                # The letter's email address is also behind a link: said, not counted twice.
                self.assertIn('1 link address behind the words', await page.inner_text('.done-next'))
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())

    def test_a_payment_line_kept_by_mistake_can_be_taken_out_again(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.wait_for_timeout(500)
                before = await page.inner_text('#sealSum')
                row = page.locator('#markLayer rect[data-key^="row|"]').first
                key = await row.get_attribute('data-key')
                same = page.locator('#markLayer rect[data-key="%s"]' % key).first
                await row.scroll_into_view_if_needed()
                b = await row.bounding_box()
                x, y = b['x'] + b['width'] / 2, b['y'] + b['height'] / 2
                await page.mouse.click(x, y)
                self.assertIn('off', (await same.get_attribute('class')).split(), 'kept, and still shown')
                self.assertNotEqual(await page.inner_text('#sealSum'), before)
                await page.mouse.click(x, y)
                self.assertNotIn('off', (await same.get_attribute('class')).split())
                self.assertEqual(await page.inner_text('#sealSum'), before)
                await browser.close()
        run(go())

    def test_a_finger_draws_a_box_on_a_phone(self):
        async def go():
            async with async_playwright() as p:
                browser = await p.chromium.launch()
                ctx = await browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True, reduced_motion='reduce')
                page = await ctx.new_page()
                await page.goto(APP)
                await wait_for_samples(page)
                await page.tap('#drawToggle')
                await page.evaluate("document.querySelector('#sheetWrap').scrollIntoView()")
                await page.wait_for_timeout(300)
                b = await page.locator('#markLayer').bounding_box()
                cdp = await ctx.new_cdp_session(page)
                at = lambda k: [{'x': b['x'] + 40 + 30 * k, 'y': b['y'] + 60 + 25 * k}]
                await cdp.send('Input.dispatchTouchEvent', {'type': 'touchStart', 'touchPoints': at(0)})
                for k in range(1, 6):
                    await cdp.send('Input.dispatchTouchEvent', {'type': 'touchMove', 'touchPoints': at(k)})
                await cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
                await page.wait_for_timeout(300)
                self.assertEqual(await page.locator('.m.drawn').count(), 1, 'the drag draws, it does not scroll the page')
                await browser.close()
        run(go())

    def test_a_picture_with_no_boxes_is_not_stamped_as_clean(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.set_input_files('#addInput', [os.path.join(SAMPLES, 'payslip-march.pdf'), os.path.join(SAMPLES, 'banking-app-screenshot.png')])
                await page.wait_for_function("document.querySelectorAll('.doc-tab').length === 2 && !document.querySelector('#sealBtn').disabled", timeout=60000)
                await page.wait_for_timeout(500)
                self.assertIn('Nothing is marked in banking-app-screenshot.png', await page.inner_text('#sealSum'))
                await page.click('#sealBtn')
                await page.wait_for_selector('.done-line', timeout=120000)
                self.assertEqual(await page.locator('.stamp').all_inner_texts(), ['NOTHING UNDERNEATH', 'NOTHING MARKED'])
                await browser.close()
        run(go())

    def test_checking_someone_elses_word_file(self):
        async def go():
            async with async_playwright() as p:
                browser, page = await open_app(p)
                await wait_for_samples(page)
                await page.set_input_files('#checkInput', os.path.join(SAMPLES, 'reference-letter.docx'))
                await page.wait_for_function("/reference-letter.docx/.test(document.querySelector('#checkResults').innerText) && !/Checking/.test(document.querySelector('#checkResults').innerText)", timeout=60000)
                text = await page.inner_text('#checkResults')
                self.assertNotIn('statement-february-blacked-out.pdf', text, 'your own check replaces the sample')
                self.assertIn('risky thing', text)
                self.assertIn('Words blacked out with highlighting', text)
                self.assertIn('Tracked changes', text)
                self.assertEqual(page.problems, [])
                await browser.close()
        run(go())


if __name__ == '__main__':
    unittest.main()
