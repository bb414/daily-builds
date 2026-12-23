"""Drives the browser app in headless Chromium: the sample loads with no
errors, every step renders, coding and search work, files upload and
download, and the page works inside a frame without any network requests.

Run: python3 -m unittest tests.test_ui   (skips if Playwright is missing)
"""
import os
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = 'file://' + os.path.join(ROOT, 'app', 'index.html')
SAMPLE = os.path.join(ROOT, 'sample')

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, 'Playwright is not installed')
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, **kw):
        page = self.browser.new_page(viewport={'width': width, 'height': height}, accept_downloads=True, **kw)
        page.errors = []
        page.requests = []
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        page.on('console', lambda m: page.errors.append(m.text) if m.type == 'error' else None)
        page.on('request', lambda r: page.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        page.goto(APP)
        page.wait_for_selector('.trow')
        return page

    def test_sample_loads_worked_through_and_every_step_renders(self):
        page = self.open()
        self.assertIn('7 of 8 people', page.inner_text('#hero-lead'))
        self.assertIn('3 of the 43 quotes', page.inner_text('#hero-lead'))
        self.assertEqual(page.locator('.trow').count(), 8)
        for view, text in [('code', 'P01'), ('codebook', 'Benefits hard to measure'), ('themes', 'Framework matrix'),
                           ('questions', 'guide questions were asked in every interview'), ('second', '0.54'), ('write', 'Findings draft')]:
            page.click('#tab-' + view)
            self.assertIn(text, page.inner_text('#v-' + view))
        self.assertEqual(page.errors, [])
        self.assertEqual(page.requests, [])
        page.close()

    def test_coding_a_sentence_and_taking_it_away(self):
        page = self.open()
        page.click('#tab-code')
        before = page.locator('.mchip:not(.sug)').count()
        page.click('#reader .sen[data-s="1"]')
        page.click('.pal-code[data-code="c-data-not-ready"]')
        self.assertEqual(page.locator('.mchip:not(.sug)').count(), before + 1)
        page.keyboard.press('Escape')
        page.click('#reader .sen[data-s="1"]')
        page.click('.pal-code[data-code="c-data-not-ready"]')
        self.assertEqual(page.locator('.mchip:not(.sug)').count(), before)
        page.close()

    def test_a_step_comes_into_view_from_the_cover(self):
        page = self.open(reduced_motion='reduce')
        page.click('#tab-themes')
        self.assertIn('comes up most: 7 of 8 people', page.inner_text('#v-themes h2'))
        self.assertLess(page.evaluate("document.querySelector('#v-themes h2').getBoundingClientRect().top"), 300)
        page.evaluate('window.scrollTo(0, 0)')
        page.click('.score-row[data-id="' + page.evaluate('ITW_UI.S.p.transcripts[2].id') + '"]')
        self.assertEqual(page.inner_text('.reader-head h3'), 'P03')
        page.close()

    def test_typing_a_code_name_beside_the_selected_sentence(self):
        page = self.open()
        page.click('#tab-code')
        before = page.evaluate('ITW_UI.S.p.segments.length')
        page.click('#reader .sen[data-s="5"]')
        self.assertTrue(page.is_visible('#pen'))
        page.keyboard.type('worr')
        self.assertEqual(page.locator('#pen .pen-code.at').inner_text(), 'Worries about jobs')
        page.keyboard.press('Enter')
        self.assertEqual(page.evaluate('ITW_UI.S.p.segments.length'), before + 1)
        # Back in the transcript, the arrow moves on and the number key codes the next sentence.
        self.assertEqual(page.evaluate('document.activeElement.id'), 'reader')
        page.keyboard.press('ArrowDown')
        page.keyboard.press('1')
        self.assertEqual(page.evaluate('ITW_UI.S.p.segments.length'), before + 2)
        page.keyboard.press('Escape')
        self.assertFalse(page.is_visible('#pen'))
        self.assertEqual(page.errors, [])
        page.close()

    def test_search_and_code_the_hits(self):
        page = self.open()
        page.click('#tab-code')
        page.fill('#q', 'budget funding')
        page.press('#q', 'Enter')
        self.assertIn('6 sentences in 3 of 8 interviews', page.inner_text('.search-results h3'))
        page.select_option('#q-code', 'c-funding-cycle-mismatch')
        page.click('[data-act="search-code"]')
        self.assertIn('coded as', page.inner_text('#toast'))
        page.close()

    def test_own_files_upload_and_the_findings_download(self):
        page = self.open()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'interview-01.txt')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write('Interviewer: How long have you volunteered?\nAlex Moss: Three years. The rota is a mess.\n'
                         'Interviewer: What keeps you coming back?\nAlex Moss: The people, honestly.\n')
            with page.expect_file_chooser() as chooser:
                page.click('[data-act="start-own"]')
            chooser.value.set_files([path, os.path.join(SAMPLE, 'codebook.csv')])
            page.wait_for_selector('.import-log')
            log = page.inner_text('.import-log')
            self.assertIn('interview-01.txt', log)
            self.assertIn('15 new codes', log)
            page.click('#tab-code')
            page.click('#reader .sen[data-s="2"]')
            page.click('.pal-code[data-code="c-skills-and-confidence-gap"]')
            page.click('#tab-write')
            with page.expect_download() as dl:
                page.click('[data-act="export"][data-what="findings-docx"]')
            out = os.path.join(tmp, dl.value.suggested_filename)
            dl.value.save_as(out)
            self.assertTrue(zipfile.is_zipfile(out))
            with zipfile.ZipFile(out) as z:
                self.assertIn('Skills and confidence gap', z.read('word/document.xml').decode('utf-8'))
            self.assertIn('Saved', page.inner_text('.done-panel'))
            # The hero button now adds to your study rather than wiping it,
            # and an empty file is refused without taking a P number.
            self.assertEqual(page.inner_text('#start-own'), 'Add more interviews')
            empty = os.path.join(tmp, 'a-empty.txt')
            open(empty, 'w').close()
            with page.expect_file_chooser() as chooser:
                page.click('#start-own')
            chooser.value.set_files([empty])
            page.wait_for_selector('.import-log')
            self.assertIn('The file is empty.', page.inner_text('.import-log'))
            self.assertEqual(page.evaluate('ITW_UI.S.p.transcripts.map(function (t) { return t.pid + " " + t.file; })'), ['P01 interview-01.txt'])
            self.assertEqual(page.evaluate('ITW_UI.S.p.segments.length'), 1)
        self.assertEqual(page.errors, [])
        page.close()

    def test_starting_afresh_keeps_the_previous_study(self):
        context = self.browser.new_context(viewport={'width': 1280, 'height': 900})
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto(APP)
        page.wait_for_selector('.trow')
        with tempfile.TemporaryDirectory() as tmp:
            def add(name, who):
                path = os.path.join(tmp, name)
                with open(path, 'w', encoding='utf-8') as fh:
                    fh.write('Interviewer: How is it going?\n' + who + ': Fine, thanks.\nInterviewer: Why?\n' + who + ': The rota works.\n')
                with page.expect_file_chooser() as chooser:
                    page.click('#start-own')
                chooser.value.set_files([path])
                page.wait_for_selector('.import-log')
                page.wait_for_timeout(800)
            add('first.txt', 'Alex Moss')
            page.reload()
            page.wait_for_selector('.trow')
            self.assertEqual(page.inner_text('#reopen'), 'Reopen \u201cMy study\u201d')
            add('second.txt', 'Sam Ellery')
            self.assertEqual(page.evaluate('ITW_UI.S.p.name'), 'My study 2')
            self.assertEqual(page.inner_text('#reopen'), 'Switch back to \u201cMy study\u201d')
            page.click('#reopen')
            self.assertEqual(page.evaluate('ITW_UI.S.p.transcripts.map(function (t) { return t.file; })'), ['first.txt'])
            self.assertEqual(page.inner_text('#reopen'), 'Switch back to \u201cMy study 2\u201d')
        self.assertEqual(errors, [])
        context.close()

    def test_the_keyboard_keeps_its_place_when_a_step_is_redrawn(self):
        page = self.open(reduced_motion='reduce')
        page.click('[data-act="see-names"]')
        self.assertEqual(page.evaluate("document.activeElement.closest('#names') !== null"), True)
        left = page.locator('[data-act="anon-ok"]').count()
        page.focus('[data-act="anon-ok"]')
        page.keyboard.press('Enter')
        self.assertEqual(page.locator('[data-act="anon-ok"]').count(), left - 1)
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-act')"), 'anon-ok')
        page.click('#tab-code')
        page.fill('#pal-filter', 'Quick wins')
        page.press('#pal-filter', 'Enter')
        self.assertEqual(page.evaluate("ITW_UI.S.p.codebook.codes.slice(-1)[0].name"), 'Quick wins')
        self.assertEqual(page.errors, [])
        page.close()

    def test_long_steps_fold_on_a_phone_and_open_again(self):
        page = self.open(390, 844, reduced_motion='reduce')
        for view, part, inside in [('codebook', '.theme-col', '.code-card'), ('write', '.draft-part', 'ul')]:
            page.click('#tab-' + view)
            self.assertLess(page.evaluate('document.documentElement.scrollHeight'), 4400, view)
            second = page.locator('#v-' + view + ' ' + part).nth(1)
            self.assertFalse(second.locator(inside).first.is_visible())
            second.locator('.foldbtn').click()
            self.assertTrue(second.locator(inside).first.is_visible())
        self.assertFalse(page.is_visible('[data-what="codebook-docx"]'))
        page.click('.more-ex .foldbtn')
        self.assertTrue(page.is_visible('[data-what="codebook-docx"]'))
        # the step you are on is in view in the row of steps
        page.evaluate("ITW_UI.setView('second')")
        box = page.locator('#tab-second').bounding_box()
        self.assertTrue(box['x'] >= 0 and box['x'] + box['width'] <= 390, box)
        self.assertEqual(page.errors, [])
        page.close()

    def test_works_inside_a_frame_and_at_phone_width(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = os.path.join(tmp, 'host.html')
            with open(host, 'w', encoding='utf-8') as fh:
                fh.write('<!doctype html><iframe id="f" src="' + APP + '" style="width:900px;height:700px;border:0"></iframe>')
            page = self.browser.new_page(viewport={'width': 1000, 'height': 800}, accept_downloads=True)
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto('file://' + host)
            frame = page.frame_locator('#f')
            frame.locator('.trow').first.wait_for()
            frame.locator('#tab-themes').click()
            with page.expect_download() as dl:
                frame.locator('[data-act="export"][data-what="map-svg"]').click()
            self.assertTrue(dl.value.suggested_filename.endswith('.svg'))
            self.assertEqual(errors, [])
            page.close()
        phone = self.open(390, 844)
        self.assertLessEqual(phone.evaluate('document.documentElement.scrollWidth'), 390)
        phone.click('#tab-code')
        phone.click('#reader .sen[data-s="5"]')
        self.assertIn('open', phone.get_attribute('#palette', 'class'))
        # With motion on, the codes sheet must sit inside the screen, not
        # below it (a leftover transform on the step once trapped it).
        phone.wait_for_timeout(700)
        box = phone.locator('#palette').bounding_box()
        self.assertGreater(box['height'], 100)
        self.assertLessEqual(box['y'] + box['height'], 845)
        self.assertGreaterEqual(box['y'], 0)
        phone.close()


if __name__ == '__main__':
    unittest.main()
