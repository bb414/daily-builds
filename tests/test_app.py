"""Uses the built app in a real browser, the way a person would: python -m unittest discover -s tests

Needs Playwright for Python with Chromium (skipped without it)."""
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from pypdf import PdfReader

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

ROOT = Path(__file__).resolve().parent.parent
SAMPLES, AWKWARD = ROOT / 'samples', ROOT / 'samples' / 'awkward'
APP = (ROOT / 'app' / 'index.html').as_uri()


@unittest.skipIf(sync_playwright is None, 'Playwright is not installed')
class App(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch()
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()
        cls.tmp.cleanup()

    def open(self, width=1280, url=APP, **kw):
        page = self.browser.new_context(viewport={'width': width, 'height': 800}, accept_downloads=True, **{'reduced_motion': 'reduce', **kw}).new_page()
        self.troubles = []
        page.on('pageerror', lambda e: self.troubles.append(f'error: {e}'))
        page.on('console', lambda m: self.troubles.append(m.text) if m.type in ('error', 'warning') else None)
        page.on('request', lambda r: None if r.url.startswith(('file:', 'data:', 'blob:')) else self.troubles.append(f'asked the network for {r.url}'))
        self.addCleanup(lambda: self.assertEqual(self.troubles, []))
        self.addCleanup(page.context.close)
        page.goto(url)
        return page

    def ready(self, **kw):
        page = self.open(**kw)
        page.wait_for_selector('body.is-ready', timeout=60000)
        return page

    def own(self, page, ask, *files):
        """Put the sample away, type a request and add files."""
        page.click('[data-go=ask]')
        page.click('#start-own')
        page.fill('#ask-text', ask)
        page.click('#ask-read')
        if files:
            page.set_input_files('#picker', [str(f) for f in files])
            self.settle(page)

    def settle(self, page):
        page.wait_for_timeout(450)
        page.wait_for_function("!document.body.classList.contains('working') && !document.querySelector('.file.reading')", timeout=60000)
        page.wait_for_timeout(250)
        page.wait_for_function("!document.body.classList.contains('working')", timeout=60000)

    def saved(self, page, what):
        with page.expect_download() as d:
            page.click(what)
        path = Path(self.tmp.name) / d.value.suggested_filename
        d.value.save_as(path)
        return path

    def test_the_first_screen_shows_the_finished_sample(self):
        page = self.ready()
        self.assertEqual(page.inner_text('#n-ask'), '12 of 12 met')
        self.assertIn('Everything highlighted is met', page.inner_text('#verdict'))
        self.assertEqual(page.locator('#strip figure').count(), 8)
        self.assertIn('the only gap', page.inner_text('#files'))

    def test_it_says_something_before_any_script_runs(self):
        page = self.open(java_script_enabled=False)
        self.assertIn('no larger than 1 MB', page.inner_text('#asked'))
        self.assertIn('Malinova_Tereza_204417.pdf', page.inner_text('#verdict'))
        self.assertEqual(page.locator('#strip figure img').count(), 8)

    def test_saving_the_sample(self):
        page = self.ready()
        page.click('[data-go=give]')
        path = self.saved(page, '#v-give [data-do=save]')
        self.assertEqual(path.name, 'Malinova_Tereza_204417.pdf')
        self.assertLess(path.stat().st_size, 1_000_000)
        reader = PdfReader(path, strict=True)
        self.assertEqual([o.title for o in reader.outline], ['Degree transcript', 'Degree certificate', 'CV', 'English language certificate', 'References'])
        self.assertIn('match the originals exactly', page.inner_text('.saved'))

    def test_own_files_from_request_to_email(self):
        page = self.ready()
        self.own(page, 'Please send one PDF under 300 KB, in this order: English language certificate, CV and a reference. Number the pages. Name it Surname_Firstname.pdf', AWKWARD / 'Everything in one file.pdf')
        self.assertIn('has been divided', page.inner_text('#files'))
        self.assertEqual(page.inner_text('#n-give'), '1 to fix')
        page.click('[data-go=give]')
        page.fill('[name=field-surname]', 'Dvořák')
        page.fill('[name=field-firstname]', 'Ema')
        self.settle(page)
        self.assertEqual(page.inner_text('.files-out b'), 'Dvorak_Ema.pdf')
        path = self.saved(page, '#v-give [data-do=save]')
        self.assertEqual(len(PdfReader(path).pages), 4)
        self.assertIn(b'filename="Dvorak_Ema.pdf"', self.saved(page, '[data-do=as-email]').read_bytes())
        self.assertIn('CV', self.saved(page, '[data-do=as-index]').read_text('utf-8-sig'))
        self.assertIn('--- Page 4 ---', self.saved(page, '[data-do=as-text]').read_text('utf-8'))
        with zipfile.ZipFile(self.saved(page, '[data-do=as-pictures]')) as z:
            self.assertEqual(len(z.namelist()), 4)

    def test_pages_can_be_turned_moved_left_out_and_put_back(self):
        page = self.ready()
        self.own(page, 'One PDF', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=pages]')
        page.click('[data-tile="s1:0"]')
        page.click('[data-act=right]')
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '3 in, 1 out')
        page.keyboard.press('Delete')
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '2 in, 2 out')
        page.keyboard.press('Control+z')
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '3 in, 1 out')
        page.click('[data-tile="aside:0"]')
        page.select_option('#move-to', 's2')
        self.settle(page)
        page.drag_and_drop('[data-tile="s1:0"]', '[data-lane="s2"]')
        self.settle(page)
        page.click('[data-go=give]')
        pages = PdfReader(self.saved(page, '#v-give [data-do=save]')).pages
        self.assertEqual(len(pages), 4)
        self.assertEqual(pages[3].rotation, 90)

    def test_awkward_files_are_explained(self):
        page = self.ready()
        self.own(page, 'One PDF', AWKWARD / 'Locked reference (password is sample).pdf', AWKWARD / 'Receipts download cut short.pdf', AWKWARD / 'Office scanner claim.tif')
        page.set_input_files('#picker', [{'name': 'empty.pdf', 'mimeType': 'application/pdf', 'buffer': b''}, {'name': 'song.mp3', 'mimeType': 'audio/mpeg', 'buffer': bytes(range(256)) * 4}])
        self.settle(page)
        said = page.inner_text('#files')
        for words in ('needs a password', 'has been rebuilt', 'This file is empty', 'not a kind of file it recognises'):
            self.assertIn(words, said)
        page.fill('.unlock input', 'wrong')
        page.click('.unlock button')
        page.wait_for_selector('text=That password does not open this file')
        page.fill('.unlock input', 'sample')
        page.click('.unlock button')
        self.settle(page)
        self.assertIn('Unlocked with the password you gave', page.inner_text('#files'))
        self.assertEqual(page.inner_text('#n-pages'), '6 in')

    def test_a_scan_with_a_meaningless_name_can_be_named_on_the_first_view(self):
        page = self.ready(width=390, has_touch=True, is_mobile=True)
        ask = 'One PDF, in this order:\n1. Academic transcript\n2. CV\n3. Copy of your passport\nSave the file as SURNAME_Firstname.pdf.'
        scan = (SAMPLES / 'Transcript scan 2026-12-03.pdf').read_bytes()
        photo = (SAMPLES / 'IMG_5521.JPG').read_bytes()
        self.own(page, ask)
        self.assertEqual(page.evaluate('document.activeElement.id'), 'brought-go')
        page.set_input_files('#picker', [{'name': 'scan0043.pdf', 'mimeType': 'application/pdf', 'buffer': scan}, {'name': 'IMG_2207.jpg', 'mimeType': 'image/jpeg', 'buffer': photo}, {'name': 'Malinova CV.pdf', 'mimeType': 'application/pdf', 'buffer': (SAMPLES / 'Malinova_CV_final_v3.pdf').read_bytes()}])
        self.settle(page)
        self.assertIn('2 files are set aside', page.inner_text('#verdict'))
        page.click('[data-do=say-what]')
        self.assertEqual(page.evaluate('document.activeElement.dataset.what'), page.locator('.brought select.ask-me').first.get_attribute('data-what'))
        first = page.locator('.brought li', has_text='scan0043').locator('select')
        first.select_option(label='Passport (missing)')            # the wrong one, then the right one
        first.select_option(label='Academic transcript (missing)')
        page.locator('.brought li', has_text='IMG_2207').locator('select').select_option(label='Passport (missing)')
        # Until the file has caught up, nothing claims the transcript is missing while its pages are in view.
        page.click('[data-go=pages]')
        self.assertNotIn('Nothing here for', page.inner_text('#sections'))
        self.settle(page)
        self.assertNotIn('Nothing here for', page.inner_text('#sections'))
        # Saving from the first view goes by way of the name they asked for.
        page.click('[data-go=ask]')
        page.click('#verdict [data-do=save]')
        self.assertEqual(page.evaluate('document.activeElement.name'), 'field-surname')
        page.fill('[name=field-surname]', 'Whitfield')
        page.fill('[name=field-firstname]', 'Rosa')
        self.settle(page)
        path = self.saved(page, '#give-body [data-do=save]')
        self.assertEqual(path.name, 'WHITFIELD_Rosa.pdf')
        self.assertEqual(PdfReader(path).outline[0].title, 'Academic transcript')
        # A file that arrives afterwards is not in what was saved, so it no longer says saved.
        self.assertEqual(page.inner_text('#n-give'), 'saved')
        page.set_input_files('#picker', str(SAMPLES / 'english-test-result.pdf'))
        self.settle(page)
        self.assertNotEqual(page.inner_text('#n-give'), 'saved')

    def test_separate_files_parts_and_a_pack_to_finish_later(self):
        page = self.ready()
        self.own(page, 'Send separate PDFs, one per document. Maximum 900 KB each.', SAMPLES / 'Transcript scan 2026-12-03.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=give]')
        with zipfile.ZipFile(self.saved(page, '#v-give [data-do=save]')) as z:
            self.assertEqual(sorted(z.namelist()), ['English test result.pdf', 'Transcript scan 2026-12-03.pdf'])
            self.assertTrue(all(i.file_size < 900_000 for i in z.infolist()))
        page.click('[data-do=unsave]')
        page.check('[name=split][value=parts]')
        self.settle(page)
        self.assertGreaterEqual(page.locator('.files-out p').count(), 1)
        keep = self.saved(page, '[data-do=keep-pack]')
        page.reload()
        page.wait_for_selector('body.is-ready', timeout=60000)
        page.set_input_files('#picker', str(keep))
        self.settle(page)
        self.assertIn('Maximum 900 KB', page.inner_text('#asked'))
        self.assertEqual(page.inner_text('#n-pages'), '3 in, 1 out')

    def test_a_request_dropped_with_the_files_is_read_as_the_request(self):
        page = self.ready()
        page.set_input_files('#picker', [str(p) for p in sorted(SAMPLES.iterdir()) if p.is_file()])
        self.settle(page)
        self.assertIn('no larger than 1 MB', page.inner_text('#asked'))
        self.assertEqual(page.locator('#files .file').count(), 6)

    def test_files_and_instructions_can_arrive_in_either_order(self):
        page = self.ready()
        page.set_input_files('#picker', str(SAMPLES / 'english-test-result.pdf'))     # files first: the box for their words stays open
        self.settle(page)
        self.assertTrue(page.is_visible('#ask-text'))
        self.assertIn('Save the PDF', page.inner_text('#verdict'))
        page.fill('#ask-text', 'One PDF under 2 MB with page numbers')
        page.set_input_files('#picker', str(SAMPLES / 'Malinova_CV_final_v3.pdf'))     # typed but not read yet: read now, not lost
        self.settle(page)
        self.assertIn('under 2 MB', page.inner_text('#asked'))
        self.assertEqual(page.locator('#brought li').count(), 2)

    def test_numbers_labels_contents_and_candidate_number(self):
        page = self.ready()
        self.own(page, 'One PDF. Your candidate number must appear on every page. Do not put your name anywhere.', SAMPLES / 'Reference - Dr Okafor.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=marks]')
        page.fill('[name=text]', 'Candidate 4417')
        page.check('[name=labels]', force=True)
        page.check('[name=contents]', force=True)
        page.check('[name=numbers]', force=True)
        page.select_option('[name=style]', 'each')
        self.settle(page)
        page.click('[data-go=give]')
        page.fill('[name=field-you]', 'Tereza Malinova')
        self.settle(page)
        self.assertIn('Your name is on pages 2 and 3', page.inner_text('.checks'))
        text = [p.extract_text() for p in PdfReader(self.saved(page, '#v-give [data-do=save]')).pages]
        self.assertTrue(all('Candidate 4417' in t for t in text))
        self.assertIn('Appendix B', text[2])
        self.assertTrue(text[2].rstrip().endswith('Appendix B') or 'B1' in text[2])

    def test_saving_straight_after_a_change_saves_the_change(self):
        page = self.ready()
        self.own(page, 'One PDF', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=pages]')
        page.click('[data-tile="s1:0"]')
        page.click('[data-act=out]')
        page.click('[data-go=give]')
        self.assertEqual(len(PdfReader(self.saved(page, '#v-give [data-do=save]')).pages), 2)
        self.assertIn('2 pages', page.inner_text('.saved'))

    def test_a_changed_request_keeps_what_was_done_by_hand(self):
        page = self.ready()
        self.own(page, 'One PDF. We need: your CV and your passport.', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'IMG_5521.JPG', AWKWARD / 'Open book.jpg')
        page.click('[data-go=pages]')
        page.click('[data-tile="s1:1"]')
        page.click('[data-act=right]')
        page.click('[data-place] >> text=Open book.jpg')
        self.settle(page)
        page.click('[data-go=ask]')
        page.click('[data-do=edit-ask]')
        page.fill('#ask-text', 'One PDF. We need: your CV, a utility bill and your passport.')
        page.click('#ask-read')
        self.settle(page)
        page.click('[data-go=pages]')
        self.assertEqual([n.input_value() for n in page.locator('.g-name').all()], ['CV', 'Utility bill', 'Passport'])
        self.assertEqual([page.locator(f'[data-lane="s{i}"] .tile').count() for i in (1, 2, 3)], [2, 0, 1])
        self.assertEqual(page.locator('[data-tile="s1:1"] .paper').get_attribute('data-turn'), '90')

    def ask_again(self, page, ask):
        page.click('[data-go=ask]')
        page.click('[data-do=edit-ask]')
        page.fill('#ask-text', ask)
        page.click('#ask-read')
        self.settle(page)
        page.click('[data-go=pages]')

    def test_what_was_left_out_or_cut_stays_so_when_the_request_changes(self):
        page = self.ready()
        self.own(page, 'We need: your CV, your English test certificate and your portfolio.', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf', AWKWARD / 'Open book.jpg')
        page.click('[data-go=pages]')
        page.click('[data-tile="s1:0"]')
        page.click('[data-act=out]')                         # half of the CV out by hand
        page.click('[data-do=halve-all]')                    # the book cut down the middle, and one half out
        page.click('[data-tile="s3:0"]')
        page.click('[data-act=out]')
        self.settle(page)
        lanes = lambda: {n.input_value(): page.locator(f'[data-lane="{n.get_attribute("data-rename")}"] .tile').count() for n in page.locator('.g-name').all()}
        out = page.locator('[data-lane="aside"] .tile').count()
        self.assertEqual(lanes(), {'CV': 1, 'English test certificate': 1, 'Portfolio': 1})
        self.ask_again(page, 'We need: your CV, your portfolio and your English language certificate.')
        self.assertEqual(lanes(), {'CV': 1, 'Portfolio': 1, 'English language certificate': 1})
        self.assertEqual([n.input_value() for n in page.locator('.g-name').all()], ['CV', 'Portfolio', 'English language certificate'])
        self.assertEqual(page.locator('[data-lane="aside"] .tile').count(), out)
        self.ask_again(page, 'One PDF under 2 MB.')          # nothing listed any more: leave the pages as they are
        self.assertEqual(sum(lanes().values()), 3)

    def test_the_keyboard_keeps_its_place(self):
        page = self.ready()
        self.own(page, 'One PDF', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        focus = lambda: page.evaluate("document.activeElement.dataset.tile || document.activeElement.dataset.act || document.activeElement.dataset.remove || document.activeElement.tagName")
        page.click('[data-go=pages]')
        page.focus('[data-tile="s1:0"]')
        page.keyboard.press('Space')
        page.focus('[data-act=right]')
        page.keyboard.press('Enter')
        self.assertEqual(focus(), 'right')
        page.focus('#actions summary')
        page.keyboard.press('Enter')
        page.keyboard.press('Escape')                        # closes the menu and nothing else
        self.assertEqual(page.locator('#actions details[open]').count(), 0)
        self.assertTrue(page.is_visible('#actions'))
        page.click('#actions summary')
        page.click('[data-act=look]')
        page.click('#zoom-close')
        self.assertEqual(page.evaluate('document.activeElement.textContent'), 'More')
        page.keyboard.press('Delete')
        self.assertEqual(focus(), 's1:0')
        self.settle(page)
        page.click('[data-go=ask]')
        page.focus('[data-remove] >> nth=0')
        page.keyboard.press('Enter')
        self.assertEqual(focus(), 'f8')

    def test_typing_and_clicking_are_not_lost_to_a_redraw(self):
        page = self.ready()
        self.own(page, 'One PDF', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=marks]')
        page.click('label:has([name=header])')
        page.focus('#m-header')
        page.keyboard.type('Case 12')
        box = page.locator('label:has([name=contents])').bounding_box()
        page.mouse.move(box['x'] + 60, box['y'] + 12)
        page.mouse.down()                                    # leaving the box redraws the form under the pointer
        page.wait_for_timeout(120)
        page.mouse.up()
        self.assertTrue(page.is_checked('[name=contents]'))
        page.click('[data-go=pages]')
        page.focus('#t-s1')
        page.keyboard.press('Control+a')
        page.keyboard.type('My C')
        page.wait_for_timeout(1500)                          # the pack is built again meanwhile
        page.keyboard.type('V')
        page.keyboard.press('Tab')
        self.settle(page)
        self.assertEqual(page.input_value('#t-s1'), 'My CV')
        page.click('[data-go=give]')
        text = PdfReader(self.saved(page, '#v-give [data-do=save]')).pages[0].extract_text()
        self.assertIn('My CV', text)
        self.assertIn('Case 12', text)

    def test_a_note_you_wrote_is_kept_and_forgetting_forgets(self):
        page = self.ready()
        self.own(page, 'One PDF called Surname_CV.pdf. Do not include your name.', SAMPLES / 'Malinova_CV_final_v3.pdf')
        page.click('[data-go=give]')
        page.fill('#note', 'Dear Ann, as promised.')
        page.fill('#f-surname', 'Malinová')
        self.settle(page)
        self.assertEqual(page.input_value('#note'), 'Dear Ann, as promised.')
        self.assertIn('Malinov', page.evaluate("localStorage.getItem('one-pdf-please')"))
        page.click('[data-do=fresh-note]')
        self.assertIn('Please find', page.input_value('#note'))
        page.click('[data-go=ask]')
        page.click('[data-do=edit-ask]')
        page.click('[data-do=forget]')
        page.click('#ask-cancel')
        page.click('[data-go=give]')
        self.assertEqual(page.input_value('#f-surname'), '')
        page.fill('#f-surname', 'Again')
        self.settle(page)
        self.assertIsNone(page.evaluate("localStorage.getItem('one-pdf-please')"))

    def test_separate_files_say_which_one_has_your_name(self):
        page = self.ready()
        self.own(page, 'Separate PDFs. Do not include your name anywhere.', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'IMG_5521.JPG')
        page.click('[data-go=give]')
        page.fill('#f-you', 'Tereza Malinová')
        self.settle(page)
        self.assertIn('Your name is on page 1 of Malinova CV final v3.pdf', page.inner_text('.checks'))

    def test_removing_a_file_can_be_undone(self):
        page = self.ready()
        self.own(page, 'One PDF', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-remove] >> nth=0')
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '1 in')
        page.click('[data-do=undo]')
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '3 in, 1 out')
        self.assertEqual(page.locator('#files .file').count(), 2)

    def test_starting_again_while_the_sample_is_still_being_read(self):
        page = self.open()
        page.wait_for_timeout(500)
        page.click('#start-own')
        page.fill('#ask-text', 'One PDF, number the pages')
        page.click('#ask-read')
        page.wait_for_timeout(4000)
        self.assertIn('Choose files', page.inner_text('#verdict'))
        page.set_input_files('#picker', str(SAMPLES / 'english-test-result.pdf'))
        self.settle(page)
        self.assertEqual(page.locator('#files .file').count(), 1)
        self.assertEqual(page.inner_text('#n-pages'), '1 in')

    def test_separate_files_do_not_claim_a_shared_contents_page(self):
        page = self.ready()
        self.own(page, 'Separate PDFs with a contents page, no more than 2 pages each.', SAMPLES / 'Malinova_CV_final_v3.pdf', SAMPLES / 'english-test-result.pdf')
        page.click('[data-go=give]')
        said = page.inner_text('.checks')
        self.assertIn('Separate files have no contents page', said)
        self.assertIn('The longest file is 2 pages', said)

    def test_it_works_inside_a_frame(self):
        host = Path(self.tmp.name) / 'host.html'
        host.write_text(f'<iframe src="{APP}" style="width:1000px;height:700px" sandbox="allow-scripts allow-downloads allow-forms allow-modals"></iframe>')
        page = self.open(url=host.as_uri())
        frame = page.frame_locator('iframe')
        frame.locator('body.is-ready').wait_for(timeout=60000)
        frame.locator('#start-own').click()
        frame.locator('#ask-text').fill('One PDF')
        frame.locator('#ask-read').click()
        frame.locator('#picker').set_input_files(str(SAMPLES / 'english-test-result.pdf'))
        frame.locator('#verdict [data-do=save]').wait_for(timeout=20000)
        with page.expect_download() as d:
            frame.locator('#verdict [data-do=save]').click()
        self.assertTrue(d.value.suggested_filename.endswith('.pdf'))

    def test_every_view_fits_a_phone_and_every_control_has_a_name(self):
        page = self.ready(width=390)
        for view in ('ask', 'pages', 'marks', 'size', 'give'):
            page.click(f'.divider[data-go={view}]')
            page.wait_for_timeout(500)
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, view)
            unnamed = page.evaluate('''() => [...document.querySelectorAll('button,input:not([type=file]),select,textarea,summary')].filter(e => e.offsetParent && !e.textContent.trim() && !e.getAttribute('aria-label') && !(e.labels && [...e.labels].some(l => l.textContent.trim())) && !e.title).map(e => e.outerHTML.slice(0, 120))''')
            self.assertEqual(unnamed, [], view)

    def test_a_long_file_stays_usable(self):
        big = io.BytesIO()
        from pypdf import PdfWriter
        w = PdfWriter()
        for _ in range(100):
            w.append(SAMPLES / 'Malinova_CV_final_v3.pdf')
        w.write(big)
        page = self.ready()
        self.own(page, 'One PDF with page numbers')
        page.evaluate('window.__gap = 0; let last = performance.now(); setInterval(() => { const n = performance.now(); window.__gap = Math.max(window.__gap, n - last); last = n; }, 50)')
        page.set_input_files('#picker', [{'name': 'long.pdf', 'mimeType': 'application/pdf', 'buffer': big.getvalue()}])
        self.settle(page)
        self.assertEqual(page.inner_text('#n-pages'), '200 in, 100 out')
        self.assertLess(page.evaluate('window.__gap'), 1500)


if __name__ == '__main__':
    unittest.main()
