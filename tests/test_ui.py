"""The browser app, driven in headless Chromium with Playwright for Python.

Skipped (with the reason) when Playwright or its browser is not installed:
    pip install playwright && python -m playwright install chromium
"""
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / 'app' / 'index.html').as_uri()
SAMPLES = ROOT / 'samples'

try:
    from playwright.sync_api import sync_playwright
    _pw = sync_playwright().start()
    try:
        _browser = _pw.chromium.launch()
    except Exception as exc:  # browser missing
        _pw.stop()
        _pw, _browser, SKIP = None, None, f'Chromium for Playwright is not installed ({exc.__class__.__name__})'
    else:
        SKIP = None
except ImportError:
    _pw, _browser, SKIP = None, None, 'Playwright for Python is not installed'


def tearDownModule():
    if _browser:
        _browser.close()
    if _pw:
        _pw.stop()


@unittest.skipIf(SKIP, SKIP)
class AppTest(unittest.TestCase):
    def open(self, width=1280, url=APP, motion='reduce'):
        ctx = _browser.new_context(viewport={'width': width, 'height': 900}, reduced_motion=motion, accept_downloads=True)
        page = ctx.new_page()
        self.errors, self.requests = [], []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:', 'about:')) else None)
        page.goto(url)
        page.wait_for_timeout(200)
        self.addCleanup(ctx.close)
        return page

    def test_opens_worked_through_with_no_errors_or_requests(self):
        page = self.open()
        self.assertIn('10 of 37', page.inner_text('#hero-fact'))
        self.assertIn('237 words', page.inner_text('[data-note=in]'))
        self.assertIn('waiting today', page.inner_text('[data-note=drill]'))
        for v in ('in', 'check', 'drill', 'patterns', 'out'):
            page.click(f'#tab-{v}')
            self.assertTrue(page.is_visible(f'#view-{v} h2'))
        self.assertIn('slipperiest letter', page.inner_text('#view-patterns'))
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])

    def test_first_screen_marks_a_word_as_you_type(self):
        page = self.open()
        self.assertEqual(page.inner_text('#try-mark'), 'Nearly: accents')
        self.assertEqual(page.eval_on_selector_all('#try-word .x', 'els => els.map(e => e.textContent)'), ['č', 'ř'])
        answers = page.evaluate('HacekApp.project.log.length')
        page.click('[data-try="č"]')
        self.assertEqual(page.eval_on_selector_all('#try-word .x', 'els => els.map(e => e.textContent)'), ['ř'])
        page.fill('#try-in', 'večer')
        page.press('#try-in', 'ArrowUp')
        self.assertEqual(page.input_value('#try-in'), 'večeř')
        page.type('#try-in', 'e')
        self.assertEqual(page.inner_text('#try-mark'), 'Right')
        self.assertEqual(page.evaluate('HacekApp.project.log.length'), answers, 'trying a word is not an answer')
        self.assertEqual(self.errors, [])

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(390)
        for v in ('in', 'check', 'drill', 'patterns', 'out'):
            page.click(f'#tab-{v}')
            self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, v)

    def test_own_file_starts_a_new_deck(self):
        page = self.open()
        page.set_input_files('#file-input', str(SAMPLES / 'slovicka-excel.csv'))
        page.wait_for_selector('.source[data-source="slovicka-excel.csv"]')
        text = page.inner_text('#view-in')
        self.assertIn('Windows-1250', text)
        self.assertIn('No meaning given for "nádraží"', text)
        self.assertIn('Your deck', page.inner_text('#deck-name'))
        self.assertEqual(page.evaluate('HacekApp.project.cards.length'), 27)
        page.select_option('select[data-act=remap][data-col="3"]', 'ignore')
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate("HacekApp.project.cards.filter(c => c.notes === 'also a school lesson').length"), 0)
        page.reload()
        page.wait_for_timeout(200)
        self.assertEqual(page.evaluate('HacekApp.project.cards.length'), 27, 'deck kept in this browser')

    def test_ods_workbook_upload(self):
        page = self.open()
        page.set_input_files('#file-input', str(SAMPLES / 'hsk-list.ods'))
        page.wait_for_selector('.source[data-source="hsk-list.ods"]')
        text = page.inner_text('.source[data-source="hsk-list.ods"]')
        self.assertIn('OpenDocument spreadsheet', text)
        self.assertIn('Read 2 sheets', text)
        self.assertEqual(page.evaluate("HacekApp.project.cards.filter(c => c.lang === 'sk').length"), 4)
        page.set_input_files('#file-input', str(ROOT / 'tests' / 'fixtures' / 'anki-exported-slovak.apkg'))
        page.wait_for_timeout(150)
        self.assertIn('Python companion', page.inner_text('#toast'))

    def test_drill_marks_an_accent_slip(self):
        page = self.open()
        page.click('#tab-drill')
        page.click('#view-drill [data-act=start]')
        # The words due are shuffled afresh each day, so a word with ř can come anywhere in the drill: answer the
        # others well, so that none of them comes back, until one does.
        for _ in range(page.evaluate('HacekApp.session.queue.length')):
            cur = page.evaluate('({dir: HacekApp.session.cur.item.dir, lang: HacekApp.session.cur.card.lang, term: HacekApp.session.cur.card.term})')
            if cur['dir'] == 'produce' and cur['lang'] == 'cs' and 'ř' in cur['term'] and '/' not in cur['term']:
                page.fill('#answer', cur['term'].replace('ř', 'r'))
                page.press('#answer', 'Enter')
                self.assertIn('Nearly: accents', page.inner_text('.stamp'))
                self.assertIn('háček missing on ř', page.inner_text('.vnotes'))
                self.assertTrue(page.is_visible('.grade.suggest'))
                before = page.evaluate('HacekApp.project.log.length')
                page.keyboard.press('Enter')
                self.assertEqual(page.evaluate('HacekApp.project.log.length'), before + 1)
                return
            page.fill('#answer', '')
            page.press('#answer', 'Enter')
            page.keyboard.press('4')
        self.fail('no Czech word with ř came up in the whole of the day’s drill')

    def test_drill_settings_stay_open_while_you_change_them(self):
        page = self.open()
        page.click('#tab-drill')
        page.click('.side details summary')
        page.locator('[data-set=newPerDay]').fill('5')
        page.keyboard.press('Tab')
        page.wait_for_timeout(100)
        self.assertTrue(page.is_visible('[data-set=directions]'))
        self.assertEqual(page.evaluate('document.activeElement.dataset.set'), 'slipGrade')
        page.locator('[data-set=newPerDay]').fill('3')
        page.click('[data-act=start]')
        page.wait_for_timeout(150)
        self.assertTrue(page.is_visible('#answer'), 'a press straight after typing a setting is not lost')
        self.assertFalse(page.is_visible('[data-set=directions]'), 'the settings fold away for the drill')

    def test_last_answer_can_be_taken_back(self):
        page = self.open()
        page.click('#tab-drill')
        page.click('#view-drill [data-act=start]')
        state = 'JSON.stringify([HacekApp.project.states, HacekApp.project.log, HacekApp.session.queue, HacekApp.session.pos, HacekApp.session.shown])'
        before = page.evaluate(state)
        page.press('#answer', 'Enter')
        page.keyboard.press('Enter')
        self.assertNotEqual(page.evaluate(state), before)
        page.click('[data-act=undo-grade]')
        self.assertEqual(page.evaluate(state), before)
        self.assertEqual(page.evaluate('document.activeElement.id'), 'answer')

    def test_a_page_left_open_overnight_moves_to_the_new_day(self):
        ctx = _browser.new_context(viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.clock.install(time='2026-12-23T21:00:00')
        page.goto(APP)
        page.click('#tab-drill')
        self.assertIn('23 December 2026', page.inner_text('#view-drill .flash-top'))
        page.clock.set_fixed_time('2026-12-24T08:00:00')
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        self.assertIn('24 December 2026', page.inner_text('#view-drill .flash-top'))

    def test_new_words_from_a_text(self):
        page = self.open()
        page.click('#tab-in')
        page.fill('#reading-text', 'Babička peče buchty a babička má ráda kávu. Jedeme vlakem.')
        page.click('[data-act=reading-find]')
        self.assertIn('of the 9 words are in your deck', page.inner_text('#reading'))
        words = page.eval_on_selector_all('[data-act=reading-pick]', 'els => els.map(e => e.dataset.word)')
        self.assertEqual(words[0], 'babička')
        self.assertNotIn('kávu', words)
        self.assertNotIn('vlakem', words)
        self.assertTrue(page.is_disabled('[data-act=reading-add]'))
        page.fill('[data-pick=meaning][data-word="babička"]', 'grandmother')
        self.assertTrue(page.is_checked('[data-act=reading-pick][data-word="babička"]'))
        page.click('[data-act=reading-pick][data-word="buchty"]')
        page.click('[data-act=reading-add]')
        self.assertIn('still needs a meaning: buchty', page.inner_text('#toast'))
        page.fill('[data-pick=term][data-word="buchty"]', 'buchta')
        page.fill('[data-pick=meaning][data-word="buchty"]', 'filled bun')
        page.click('[data-act=reading-add]')
        added = page.evaluate("HacekApp.project.cards.filter(c => c.term === 'buchta').map(c => [c.meaning, c.notes, c.tags[0]])")
        self.assertEqual(added, [['filled bun', 'Seen in: Babička peče buchty a babička má ráda kávu.', 'Reading: Babička peče buchty a']])

    def test_ready_by_a_date(self):
        page = self.open()
        page.click('#tab-drill')
        page.fill('#plan input[name=target]', '2027-02-01')
        page.select_option('#plan select[name=lang]', 'cs')
        page.click('#plan button[type=submit]')
        self.assertIn('new word', page.inner_text('#plan .result'))
        self.assertTrue(page.is_visible('#plan .chart'))
        with page.expect_download() as d:
            page.click('[data-act=plan-ics]')
        ics = Path(d.value.path()).read_bytes()
        self.assertTrue(ics.startswith(b'BEGIN:VCALENDAR\r\n'))
        self.assertIn(b'SUMMARY:H\xc3\xa1\xc4\x8dek: ', ics)
        page.click('[data-act=plan-use]')
        self.assertEqual(page.evaluate('HacekApp.project.settings.langs'), ['cs'])
        page.fill('#plan input[name=target]', '2026-01-01')
        page.click('#plan button[type=submit]')
        self.assertTrue(page.is_visible('#plan .result'))

    def test_dictation_with_a_voice(self):
        ctx = _browser.new_context(viewport={'width': 1280, 'height': 900}, reduced_motion='reduce')
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.add_init_script("""(() => {
          window.__spoken = [];
          const voices = [{ name: 'A', lang: 'cs-CZ', localService: true }, { name: 'B', lang: 'zh-CN', localService: true }];
          window.SpeechSynthesisUtterance = function (t) { this.text = t; };
          Object.defineProperty(window, 'speechSynthesis', { value: { getVoices: () => voices, speak: u => window.__spoken.push([u.text, u.lang]), cancel: () => {}, addEventListener: () => {} } });
        })();""")
        page.goto(APP)
        page.click('#tab-drill')
        page.click('#view-drill [data-act=practice][data-kind=listen]')
        first = page.evaluate('window.__spoken[0]')
        card = page.evaluate('HacekApp.session.cur.card')
        self.assertIn(card['lang'], ('cs', 'zh'))
        self.assertEqual(first[1], 'cs-CZ' if card['lang'] == 'cs' else 'zh-CN')
        self.assertTrue(page.is_visible('.big-hear'))
        page.fill('#answer', card['reading'] if card['lang'] == 'zh' else card['term'])
        page.press('#answer', 'Enter')
        self.assertIn('It means:', page.inner_text('.verdict'))
        page.click('#suggested')
        entry = page.evaluate('HacekApp.project.log[HacekApp.project.log.length - 1]')
        self.assertEqual((entry['st'], entry['m']), ('p', 'listen'))
        self.assertEqual(len(page.evaluate('window.__spoken')), 2)

    def test_no_voice_explains_itself(self):
        page = self.open()
        page.click('#tab-drill')
        self.assertEqual(page.query_selector_all('#view-drill [data-kind=listen]'), [])
        self.assertIn('voice', page.inner_text('#view-drill .flash'))

    def test_exports_download_real_files(self):
        page = self.open()
        page.click('#tab-out')
        with page.expect_download() as d:
            page.click('[data-act=out-anki]')
        text = Path(d.value.path()).read_text(encoding='utf-8')
        self.assertTrue(text.startswith('#separator:tab\n#html:true'))
        self.assertIn('In Anki choose File', page.inner_text('#out-anki'))
        with page.expect_download() as d:
            page.click('[data-act=out-csv]')
        self.assertTrue(Path(d.value.path()).read_bytes().startswith(b'\xef\xbb\xbfid,language,word'))
        with page.expect_download() as d:
            page.click('[data-act=out-ics]')
        self.assertIn(b'BEGIN:VCALENDAR\r\n', Path(d.value.path()).read_bytes())
        with page.expect_download() as d:
            page.click('#view-out [data-act=save]')
        deck = json.loads(Path(d.value.path()).read_text(encoding='utf-8'))
        self.assertEqual(deck['format'], 'hacek-project')
        self.assertEqual(len(deck['cards']), 237)

    def test_saved_deck_opens_again(self):
        page = self.open()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'mine.hacek.json'
            deck = json.loads((SAMPLES / 'sample-deck.hacek.json').read_text(encoding='utf-8'))
            deck['cards'] = deck['cards'][:12]
            p.write_text(json.dumps(deck), encoding='utf-8')
            page.set_input_files('#deck-input', str(p))
            page.wait_for_timeout(150)
        self.assertEqual(page.evaluate('HacekApp.project.cards.length'), 12)
        self.assertIn('mine', page.inner_text('#deck-name'))

    def test_not_a_deck_explains_itself(self):
        page = self.open()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'other.json'
            p.write_text('{"hello": 1}', encoding='utf-8')
            page.set_input_files('#deck-input', str(p))
            page.wait_for_timeout(150)
        self.assertIn('not a saved Háček deck', page.inner_text('#toast'))
        self.assertEqual(page.evaluate('HacekApp.project.cards.length'), 237)

    def test_works_inside_a_frame(self):
        with tempfile.TemporaryDirectory() as d:
            host = Path(d) / 'host.html'
            host.write_text(f'<!doctype html><title>host</title><iframe src="{APP}" style="width:1000px;height:800px"></iframe>', encoding='utf-8')
            page = self.open(url=host.as_uri())
            frame = page.frames[1]
            frame.wait_for_selector('#hero-fact')
            frame.click('#tab-check')
            frame.set_input_files('#file-input', str(SAMPLES / 'pleco-hsk1.txt'))
            frame.wait_for_selector('.source[data-source="pleco-hsk1.txt"]')
            with page.expect_download() as dl:
                frame.click('#tab-out')
                frame.click('[data-act=out-quizlet]')
            self.assertIn('你好 (nǐhǎo)\thello', Path(dl.value.path()).read_text(encoding='utf-8'))
        self.assertEqual(self.errors, [])

    def test_motion_is_off_when_reduced(self):
        page = self.open(motion='reduce')
        self.assertFalse(page.evaluate("document.documentElement.classList.contains('motion')"))
        page = self.open(motion='no-preference')
        self.assertTrue(page.evaluate("document.documentElement.classList.contains('motion')"))
        # The page has no motion of its own: switching views and importing start no animations.
        page.click('#tab-check')
        page.set_input_files('#file-input', str(SAMPLES / 'pleco-hsk1.txt'))
        page.wait_for_selector('.source[data-source="pleco-hsk1.txt"]')
        self.assertEqual(page.evaluate('document.getAnimations().length'), 0)


if __name__ == '__main__':
    unittest.main()
