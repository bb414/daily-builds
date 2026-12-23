"""Drive the browser app in headless Chromium: the sample, uploads (good and bad), merging, agreeing a charter, evidence and
a decision, every download opened and checked, reopening a saved project, a frame, a phone and labels.

Skipped cleanly when Playwright or its browser is not installed.
"""

import csv
import io
import json
import os
import tempfile
import unittest

import helpers as h

m = h.m
APP = os.path.join(h.ROOT, 'app', 'index.html')
URL = 'file://' + APP

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None

UNLABELLED = """() => [...document.querySelectorAll('main input, main select, main textarea, main button, nav button, header button')]
  .filter(el => el.offsetParent !== null && el.type !== 'hidden')
  .filter(el => {
    if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return false;
    if (el.labels && el.labels.length && [...el.labels].some(l => l.textContent.trim())) return false;
    if (el.tagName === 'BUTTON' && el.textContent.trim()) return false;
    return true;
  }).map(el => el.outerHTML.slice(0, 120))"""


@unittest.skipIf(sync_playwright is None, 'Playwright for Python is not installed')
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as exc:  # pragma: no cover - depends on the machine
            cls.pw.stop()
            raise unittest.SkipTest('Chromium could not start: %s' % exc)
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def setUp(self):
        self.context = self.browser.new_context(accept_downloads=True)
        self.errors, self.requests = [], []

    def tearDown(self):
        self.context.close()
        self.assertEqual(self.errors, [], 'the page reported errors')
        self.assertEqual(self.requests, [], 'the page tried to reach the network')

    def watch(self, page):
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('console', lambda msg: self.errors.append(msg.text) if msg.type == 'error' else None)
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)

    def open(self, width=1280, height=900, url=URL):
        page = self.context.new_page()
        page.set_viewport_size({'width': width, 'height': height})
        self.watch(page)
        page.goto(url)
        if url == URL:
            page.wait_for_selector('#headline .plant-label')
        return page

    def download(self, page, selector):
        with page.expect_download() as info:
            page.click(selector)
        path = os.path.join(self.tmp.name, info.value.suggested_filename)
        info.value.save_as(path)
        with open(path, encoding='utf-8', newline='') as fh:
            text = fh.read()
        if path.endswith('.csv'):
            # Every CSV download starts with a byte order mark so spreadsheets read it as UTF-8; the rest is the model's text.
            self.assertTrue(text.startswith('\ufeff'), info.value.suggested_filename + ' should start with a byte order mark')
            text = text[1:]
        return info.value.suggested_filename, text, path

    def file(self, name, text, binary=None):
        path = os.path.join(self.tmp.name, name)
        with open(path, 'wb') as fh:
            fh.write(binary if binary is not None else text.encode('utf-8'))
        return path

    def tab(self, page, view):
        page.click('#tab-' + view)
        page.wait_for_selector('#view-%s:not([hidden])' % view)

    def test_sample_loads_worked_through(self):
        page = self.open()
        head = page.inner_text('#headline').lower()
        self.assertIn('29', head)
        self.assertIn('proposed pilots', head)
        self.assertIn('the rule says extend', head)
        self.assertIn('% less time a task', head)
        self.assertIn('invented', page.inner_text('#banner'))
        self.assertEqual(page.locator('#bench svg').count(), 1)
        self.assertIn('Allergen', page.inner_text('#bench'))
        self.tab(page, 'score')
        self.assertEqual(page.locator('.rank-card').count(), 29)
        self.assertEqual(page.locator('#matrix svg circle').count(), 28)
        self.tab(page, 'pilots')
        self.assertEqual(page.locator('.charter').count(), 5)
        self.assertIn('With 4 more people-weeks: add Supplier invoice matching', page.inner_text('#view-pilots'))
        self.assertIn('Make the baseline 7 weeks', page.inner_text('#charter-I17 .preflight'))
        self.tab(page, 'evidence')
        self.assertIn('EXTEND', page.inner_text('#view-evidence .verdict .stamp').upper())
        page.click('[data-act="pick-pilot"][data-id="I01"]')
        self.assertIn('Decided: Scale', page.inner_text('#view-evidence'))
        self.tab(page, 'how')
        self.assertIn('What it cannot tell you', page.inner_text('#view-how'))

    def test_what_changed_and_a_new_checkpoint(self):
        page = self.open()
        card = page.inner_text('#changes')
        self.assertIn('4 new ideas since 14 Aug 2026', card)
        self.assertIn('19 days overdue', card)
        self.download(page, '#save-project')
        self.assertIn('Nothing has changed since the save on 28 Nov 2026', page.inner_text('#changes'))

    def test_upload_the_messy_export_and_a_bad_file(self):
        page = self.open()
        page.click('#hero-own')
        self.assertEqual(page.inner_text('#tab-s-ideas'), '0 ideas, 0 possible duplicates')
        page.set_input_files('#file-ideas', self.file('kettlewick-shop-workshop.csv', h.sample_text('kettlewick-shop-workshop.csv')))
        page.wait_for_selector('#import-report')
        report = page.inner_text('#import-report')
        self.assertIn('7 ideas added', report)
        self.assertIn('"loads" could not be read', page.inner_text('#import-report'))
        page.set_input_files('#file-ideas', self.file('book.xlsx', '', binary=b'PK\x03\x04\x14\x00\x06\x00binary stuff'))
        page.wait_for_selector('#import-report .alert')
        self.assertIn('spreadsheet workbook', page.inner_text('#import-report .alert'))
        page.set_input_files('#file-ideas', self.file('colours.csv', 'Colour,Size\nred,big\n'))
        page.wait_for_selector('#import-report .alert')
        self.assertIn('Choose the idea column by hand', page.inner_text('#import-report'))
        # Choose the column by hand and read it again.
        page.select_option('#map-0', 'title')
        page.click('[data-act="reread"]')
        page.wait_for_selector('#import-report')
        self.assertIn('1 idea added', page.inner_text('#import-report'))
        self.assertIn('8 ideas', page.inner_text('#tab-s-ideas'))

    def test_paste_a_table_type_an_idea_and_merge(self):
        page = self.open()
        page.click('[data-act="toggle-paste"]')
        page.fill('#paste-box', h.sample_text('kettlewick-ideas-form.csv'))
        page.click('[data-act="read-paste"]')
        page.wait_for_selector('#import-report')
        page.set_input_files('#file-ideas', self.file('workshop.csv', h.sample_text('kettlewick-shop-workshop.csv')))
        page.wait_for_function("document.querySelector('#tab-s-ideas').textContent.indexOf('29 ideas') === 0")
        self.assertIn('4 possible duplicates', page.inner_text('#tab-s-ideas'))
        page.click('[data-act="merge"][data-drop="I23"]')
        self.assertIn('3 possible duplicates', page.inner_text('#tab-s-ideas'))
        page.click('[data-act="not-dup"][data-b="I24"]')
        self.assertIn('2 possible duplicates', page.inner_text('#tab-s-ideas'))
        page.click('[data-act="toggle-type"]')
        page.fill('#t-title', 'Check the float at close')
        page.fill('#t-dept', 'Shops')
        page.fill('#t-volume', '300')
        page.fill('#t-minutes', '10')
        page.click('[data-act="add-typed"]')
        self.assertIn('29 ideas', page.inner_text('#tab-s-ideas'))
        self.assertIn('Check the float at close', page.inner_text('#view-ideas'))

    def test_workings_settings_and_a_charter_agreed(self):
        page = self.open()
        self.tab(page, 'score')
        page.click('[data-act="workings"][data-id="I09"]')
        page.wait_for_selector('#rank-I09 .workings')
        page.fill('[data-tri="volume"][data-i="1"][data-id="I09"]', '2000')
        page.dispatch_event('[data-tri="volume"][data-i="1"][data-id="I09"]', 'change')
        self.assertIn('2,000 tasks', page.inner_text('#rank-I09 .calc'))
        page.fill('#w-value', '80')
        page.dispatch_event('#w-value', 'change')
        self.assertIn('value \u00d7 80', page.inner_text('#view-score'))
        self.tab(page, 'pilots')
        first = page.locator('[data-act="agree"]').first
        ident = first.get_attribute('data-id')
        first.click()
        page.wait_for_selector('.confirm')
        page.click('[data-act="confirm-yes"]')
        page.wait_for_selector('#charter-%s .lock' % ident)
        self.assertIn('Criteria fixed', page.inner_text('#charter-' + ident))

    def test_evidence_upload_and_a_decision(self):
        page = self.open()
        self.tab(page, 'evidence')
        page.click('[data-act="remove-evidence"][data-kind="timelog"]')
        self.assertIn('waiting for evidence', page.inner_text('#view-evidence').lower())
        page.click('[data-act="choose-evidence"][data-kind="timelog"]')
        page.set_input_files('#file-evidence', self.file('replies.csv', h.sample_text('pilot-replies-timelog.csv')))
        page.wait_for_selector('#view-evidence .verdict .stamp.extend')
        page.select_option('#dec-v', 'scale')
        page.click('[data-act="decide"]')
        self.assertIn('add a note', page.inner_text('#toast'))
        page.fill('#dec-n', 'The team wants it; we accept the risk on mistakes.')
        page.fill('#dec-b', 'Rhona Patel')
        page.click('[data-act="decide"]')
        page.click('[data-act="confirm-yes"]')
        page.wait_for_selector('text=Decided: Scale')
        self.assertIn('None running now; 2 pilots already decided', page.inner_text('#headline'), 'review 17: the headline after the last running pilot is decided')
        name, text, _ = self.download(page, '[data-act="dl-decisions"]')
        rows = list(csv.reader(io.StringIO(text)))
        self.assertEqual(rows[0][:4], ['Date', 'ID', 'Pilot', 'Decision'])
        self.assertEqual(rows[-1][3], 'Scale')
        self.assertEqual(rows[-1][4], 'Extend')
        self.assertIn('we accept the risk', rows[-1][-1])

    def test_every_download(self):
        page = self.open()
        p = m.read_project(h.sample_text('sample-project.json'))['project']
        an = m.analyse(p)
        name, text, _ = self.download(page, '[data-act="dl-register"]')
        self.assertEqual(text, m.register_csv(p))
        name, text, _ = self.download(page, '[data-act="dl-template"]')
        self.assertEqual(text, h.sample_text('templates/ideas-template.csv'))
        self.assertEqual(len(m.read_ideas(text, name)['ideas']), 1)
        name, text, _ = self.download(page, '[data-act="dl-questions"]')
        self.assertIn('Who owns or looks after the data it would need? *', text)
        self.tab(page, 'score')
        name, text, _ = self.download(page, '[data-act="dl-scored"]')
        self.assertEqual(text, m.scored_csv(an))
        self.tab(page, 'pilots')
        name, text, _ = self.download(page, '[data-act="dl-portfolio"]')
        self.assertEqual(text, m.portfolio_csv(an))
        name, text, _ = self.download(page, '[data-act="dl-md"]')
        self.assertEqual(text, m.charters_markdown(an['drafts'] + p['pilots'], p['settings']['org']))
        name, text, _ = self.download(page, '.packet [data-act="dl-ics"]')
        self.assertEqual(text, m.ics_file(an['drafts'] + p['pilots'], m.from_iso('2026-11-28')))
        try:
            import icalendar
            self.assertEqual(len(icalendar.Calendar.from_ical(text).walk('VEVENT')), 10, 'only what is still to come')
        except ImportError:
            pass
        self.tab(page, 'evidence')
        name, text, _ = self.download(page, '[data-act="dl-template-file"][data-name="time-log-template.csv"]')
        self.assertTrue(text.startswith('Date,Person,Phase,Minutes'))
        name, text, path = self.download(page, '#save-project')
        self.assertTrue(name.endswith('-project.json'))
        saved = json.loads(text)
        self.assertEqual(saved['snapshot']['date'], '2026-11-28', 'saving sets a new checkpoint')
        saved['snapshot'] = json.loads(h.sample_text('sample-project.json'))['snapshot']
        self.assertEqual(json.dumps(saved, indent=2, ensure_ascii=False) + '\n', h.sample_text('sample-project.json'))

    def test_save_and_reopen(self):
        page = self.open()
        page.click('#hero-own')
        page.set_input_files('#file-ideas', self.file('m.tsv', h.sample_text('marrowby-workshop.tsv')))
        page.wait_for_selector('#import-report')
        name, text, path = self.download(page, '#save-project')
        saved = json.loads(text)
        self.assertEqual(len(saved['ideas']), 9)
        page.click('[data-act="sample"]') if page.locator('[data-act="sample"]').count() else page.click('#hero-student')
        page.set_input_files('#file-project', path)
        page.wait_for_function("document.querySelector('#tab-s-ideas').textContent.indexOf('9 ideas') === 0")
        self.assertIn('Your project', page.inner_text('#proj-name'))
        page.set_input_files('#file-project', self.file('bad.json', '{"not": "a project"'))
        page.wait_for_function("document.querySelector('#toast').textContent.indexOf('not a project file') >= 0")

    def test_student_sample_and_estimate_sheets(self):
        page = self.open()
        page.click('#hero-student')
        self.assertEqual(page.input_value('#org-name'), 'Marrowby Garden Centre')
        self.assertIn('9 ideas', page.inner_text('#tab-s-ideas'))
        name, text, _ = self.download(page, '[data-act="dl-ratings-sheet"]')
        self.assertTrue(text.startswith('Idea ID,Idea,Rater,'))
        page.click('[data-act="try-ratings"]')
        page.click('[data-act="confirm-yes"]')
        page.wait_for_selector('#ratings-report')
        report = page.inner_text('#ratings-report')
        self.assertIn('4 people, 23 estimates, 1 disagreement to talk through', report)
        self.assertIn('Minutes each: the likely figures run from 2 min to 10 min', report)
        name, text, _ = self.download(page, '[data-act="dl-ratings"]')
        self.assertIn('Plant care answers,Minutes each,4,', text)
        page.set_input_files('#file-ratings', [os.path.join(h.DATA, 'marrowby-estimates', n + '.csv') for n in ('aisha', 'tom')])
        page.click('[data-act="confirm-yes"]')
        page.wait_for_function("document.querySelector('#ratings-report').textContent.indexOf('2 people, 12 estimates') >= 0")

    # ---- Loop 6 audit: each of these was a bug found with odd, malformed or very large files.

    def test_printing_from_the_browser_menu_is_not_blank(self):
        page = self.open()
        self.tab(page, 'pilots')
        visible = "[...document.querySelectorAll('%s')].filter(e => e.offsetParent !== null).length"
        page.emulate_media(media='print')
        self.assertEqual(page.evaluate(visible % '.charter'), 5, 'the browser\'s own Print shows the open view')
        self.assertEqual(page.evaluate(visible % '#view-pilots .view-head'), 1)
        page.emulate_media(media='screen')
        page.evaluate('window.print = function () {}')
        page.click('[data-act="print"]')
        page.emulate_media(media='print')
        self.assertEqual(page.evaluate(visible % '.charter'), 5)
        self.assertEqual(page.evaluate(visible % '#view-pilots .view-head'), 0, 'Print charters prints the charters alone')
        page.evaluate("window.dispatchEvent(new Event('afterprint'))")
        self.assertEqual(page.evaluate(visible % '#view-pilots .view-head'), 1)

    def test_old_spreadsheet_and_utf16_files(self):
        page = self.open()
        page.click('#hero-own')
        text = 'Idea,Cost of a mistake (\u00a3)\nCaf\u00e9 orders,\u00a320\n'
        page.set_input_files('#file-ideas', self.file('old.csv', '', binary=text.encode('cp1252')))
        page.wait_for_selector('#import-report')
        self.assertIn('1 idea added', page.inner_text('#toast'))
        page.set_input_files('#file-ideas', self.file('unicode.txt', '', binary=b'\xff\xfe' + 'Idea\tTeam\nNa\u00efve rota\tShops\n'.encode('utf-16-le')))
        page.wait_for_function("document.querySelector('#toast').textContent.indexOf('unicode.txt') >= 0")
        name, csv_text, _ = self.download(page, '[data-act="dl-register"]')
        self.assertIn('Caf\u00e9 orders', csv_text)
        self.assertIn('Na\u00efve rota', csv_text)
        self.assertIn(',20.00,', csv_text, 'the pound sign from the old file was read as money')

    def test_a_huge_export_fills_the_tray_and_the_page_stays_quick(self):
        import time
        page = self.open()
        page.click('#hero-own')
        rows = ''.join('Idea %d about %s,Shops,%d,%d\n' % (i, ('rotas', 'orders', 'labels', 'emails')[i % 4], i % 300 + 1, i % 40 + 1) for i in range(6000))
        page.set_input_files('#file-ideas', self.file('huge.csv', 'Idea,Team,Times per month,Minutes each\n' + rows))
        page.wait_for_selector('#import-report .alert')
        self.assertIn('holds up to 5,000 ideas, so 1,000 more ideas were not added', page.inner_text('#import-report'))
        self.assertIn('5,000 ideas', page.inner_text('#tab-s-ideas'))
        for view in ('score', 'pilots', 'ideas'):
            start = time.time()
            self.tab(page, view)
            self.assertLess(time.time() - start, 3, 'switching to %s should not re-work the analysis' % view)

    def test_thousands_of_bad_rows_are_summarised(self):
        page = self.open()
        self.tab(page, 'evidence')
        page.click('[data-act="choose-evidence"][data-kind="timelog"]')
        log = 'Phase,Minutes\n' + 'before,5\nduring,4\n' * 10 + 'before,ages\n' * 450
        page.set_input_files('#file-evidence', self.file('bad.csv', log))
        page.wait_for_function("document.querySelector('#toast').textContent.indexOf('bad.csv') >= 0")
        self.assertIn('... and 250 more like these.', page.text_content('#view-evidence'))
        self.assertLess(page.evaluate("document.querySelectorAll('#view-evidence ul.msgs li').length"), 260)

    def test_a_full_browser_store_does_not_leave_an_old_copy(self):
        self.context.add_init_script("""(() => {
          const real = Storage.prototype.setItem;
          try { real.call(window.localStorage, 'proof-of-value-project', '{"stale": true}'); } catch (e) {}
          Storage.prototype.setItem = function () { throw new DOMException('full', 'QuotaExceededError'); };
        })()""")
        page = self.open()
        page.click('#hero-own')
        self.assertIn('too big to keep in this browser', page.inner_text('#banner'))
        self.assertIsNone(page.evaluate("localStorage.getItem('proof-of-value-project')"), 'the old copy was removed')

    # ---- Loop 7: the independent review's findings in the browser.

    def test_review_agreeing_pilots_fills_the_round_and_no_more(self):
        page = self.open()
        self.tab(page, 'pilots')
        for _ in range(3):
            page.click('.charter [data-act="agree"]')
            page.click('[data-act="confirm-yes"]')
            page.wait_for_timeout(150)
        gauges = page.inner_text('.totals')
        self.assertIn('15 of 16', gauges)
        self.assertIn('3 of 3', gauges)
        self.assertIn('already agreed', gauges)
        self.assertEqual(page.locator('.pot-card').count(), 0, 'nothing more is proposed once the round is full')

    def test_review_organisation_name_and_columns_on_a_phone(self):
        page = self.open(width=390, height=844)
        page.click('#hero-own')
        page.fill('#org-name', 'Hartwell & Pike Accountants')
        page.press('#org-name', 'Tab')
        self.assertEqual(page.inner_text('#kicker-org').lower(), 'hartwell & pike accountants')
        text = ('Your idea,Which part of the practice do you work in?,Would clients see the output?,Times a month,Minutes each\n'
                'Client onboarding pack,Partners,Yes,20,30\nReceipt coding,Bookkeeping,No,900,4\n')
        page.set_input_files('#file-ideas', self.file('practice.csv', text))
        page.wait_for_selector('#import-report')
        report = page.inner_text('#import-report')
        self.assertIn('Check the columns', report)
        self.assertIn('No column was matched to "Personal data"', report)
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390, 'the column chooser fits a phone')
        self.assertGreater(page.evaluate("document.querySelector('#map-0').getBoundingClientRect().width"), 200, 'the choices are readable')
        self.assertIn('Partners has no rate of its own', page.inner_text('#view-ideas'))
        name, _, _ = self.download(page, '#save-project')
        self.assertTrue(name.startswith('hartwell-pike-accountants'), name)

    def test_review_merge_any_two_by_hand(self):
        page = self.open()
        page.click('#hero-own')
        page.set_input_files('#file-ideas', self.file('two.csv', 'Idea,Team\nChase late payers,Finance\nCredit control emails,Finance\n'))
        page.wait_for_selector('#import-report')
        page.click('.hand-merge summary')
        page.select_option('#mh-keep', 'I01')
        page.select_option('#mh-drop', 'I02')
        page.click('[data-act="merge-hand"]')
        page.click('[data-act="confirm-yes"]')
        page.wait_for_function("document.querySelector('#tab-s-ideas').textContent.indexOf('1 idea,') === 0")

    def test_review_chart_labels_do_not_collide_on_a_phone(self):
        page = self.open(width=390, height=844)
        self.tab(page, 'score')
        labelled = page.evaluate("[...document.querySelectorAll('#matrix text')].map(t => t.textContent)")
        for pid in ('I14', 'I17', 'I05'):
            self.assertIn(pid, labelled, 'every proposed pilot is labelled on the matrix')
        overlap = """(sel) => { const b = [...document.querySelectorAll(sel)].filter(e => e.getBoundingClientRect().width > 0).map(e => e.getBoundingClientRect());
          let n = 0; for (let i = 0; i < b.length; i++) for (let j = i + 1; j < b.length; j++) {
            if (b[i].left < b[j].right - 1 && b[j].left < b[i].right - 1 && b[i].top < b[j].bottom - 1 && b[j].top < b[i].bottom - 1) n++; } return n; }"""
        self.assertEqual(page.evaluate(overlap, '#matrix text'), 0, 'no two matrix labels overlap')
        self.tab(page, 'evidence')
        self.assertEqual(page.evaluate(overlap, '#dotstrip text'), 0, 'no two dot-strip labels overlap')
        self.assertEqual(page.evaluate(overlap, '.interval .tick, .interval .mark span'), 0, 'interval labels stay apart')
        crossing = page.evaluate("""() => { const m = document.querySelector('.interval .mark.min span').getBoundingClientRect(), t = document.querySelector('.interval .mark.target').getBoundingClientRect();
          return t.left > m.left && t.left < m.right && t.top < m.bottom; }""")
        self.assertFalse(crossing, 'the target line does not cut through the minimum label')

    def test_review_text_contrast(self):
        page = self.open()
        script = """() => {
          const lum = (c) => { const v = c.match(/[0-9.]+/g).slice(0, 3).map(Number).map(x => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
            return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
          const bg = (el) => { for (; el; el = el.parentElement) { const c = getComputedStyle(el).backgroundColor; if (c && !/rgba[(].*, 0[)]$/.test(c) && c !== 'transparent') return c; } return 'rgb(255, 255, 255)'; };
          const out = {};
          for (const sel of ['.hint', '.small.muted', '.rank-body .rt .meta', 'td .s', '.chip.twine', '.btn-main', '.stamp.mini small', '.gauge .gs']) {
            const el = [...document.querySelectorAll(sel)].find(e => e.getBoundingClientRect().width > 0);
            if (!el) continue;
            const a = lum(getComputedStyle(el).color), b = lum(bg(el));
            out[sel] = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
          }
          return out; }"""
        ratios = {}
        for view in ('ideas', 'score', 'pilots', 'evidence'):
            self.tab(page, view)
            for sel, ratio in page.evaluate(script).items():
                ratios[sel] = min(ratio, ratios.get(sel, 99))
        self.assertGreaterEqual(len(ratios), 6, 'the styles checked are on the page')
        for sel, ratio in ratios.items():
            self.assertGreaterEqual(ratio, 4.5, '%s has a contrast of %.2f' % (sel, ratio))

    def test_review_sandboxed_frame_is_not_called_too_big(self):
        frame_page = self.file('frame2.html', '<!doctype html><title>frame</title><iframe src="%s" style="width:1100px;height:900px" sandbox="allow-scripts allow-downloads"></iframe>' % URL)
        page = self.open(url='file://' + frame_page)
        frame = page.frames[1]
        frame.wait_for_selector('#headline .plant-label')
        frame.click('#hero-own')
        frame.wait_for_timeout(200)
        self.assertNotIn('too big', frame.inner_text('#banner') if frame.is_visible('#banner') else '')
        self.assertTrue(frame.is_visible('#store-note'), 'it says plainly that projects are not kept here')

    def test_a_housing_cooperative_end_to_end(self):
        """Loop 8: a third kind of organisation's export read in the browser; two proposed pilots that look alike are pointed out."""
        page = self.open()
        page.click('#hero-own')
        with open(os.path.join(h.ROOT, 'tests', 'fixtures', 'coop-ideas.csv'), encoding='utf-8', newline='') as fh:
            page.set_input_files('#file-ideas', self.file('coop-ideas.csv', fh.read()))
        page.wait_for_selector('#import-report')
        report = page.inner_text('#import-report')
        self.assertIn('9 ideas added', report)
        self.assertNotIn('Check the columns', report, 'every question this form asked was found')
        self.assertIn('read month first', report)
        self.tab(page, 'pilots')
        self.assertIn('look like the same idea', page.inner_text('#view-pilots'))
        self.assertLess(page.evaluate("document.getElementsByTagName('*').length"), 4000, 'hidden views are emptied')

    def test_inside_a_frame(self):
        frame_page = self.file('frame.html', '<!doctype html><title>frame</title><iframe src="%s" style="width:1100px;height:900px" sandbox="allow-scripts allow-downloads"></iframe>' % URL)
        page = self.open(url='file://' + frame_page)
        frame = page.frames[1]
        frame.wait_for_selector('#headline .plant-label')
        self.assertIn('Proof', frame.inner_text('h1'))
        frame.click('#tab-score')
        frame.wait_for_selector('.rank-card')

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(width=390, height=844)
        for view in ('ideas', 'score', 'pilots', 'evidence', 'how'):
            self.tab(page, view)
            width = page.evaluate('document.documentElement.scrollWidth')
            self.assertLessEqual(width, 390, 'the %s view scrolls sideways on a phone' % view)
        page.click('#tab-score')
        page.click('[data-act="workings"][data-id="I01"]')
        self.assertLessEqual(page.evaluate('document.documentElement.scrollWidth'), 390)

    def test_every_control_is_labelled(self):
        page = self.open()
        for view in ('ideas', 'score', 'pilots', 'evidence', 'how'):
            self.tab(page, view)
            if view == 'ideas':
                page.click('[data-act="toggle-paste"]')
                page.click('[data-act="toggle-type"]')
            if view == 'score':
                page.click('[data-act="workings"][data-id="I01"]')
                page.click('#view-score details summary')
            self.assertEqual(page.evaluate(UNLABELLED), [], 'unlabelled controls on the %s view' % view)

    # ---- Found by doing the whole job as a stranger.

    def test_the_tray_names_every_idea(self):
        for width in (1280, 768, 390, 320):
            page = self.open(width=width, height=844)
            cells = page.evaluate("""() => [...document.querySelectorAll('.cell[data-id]')].filter(c => c.offsetParent).map(c => {
              const n = c.querySelector('.nm'), r = n.getBoundingClientRect(), b = c.getBoundingClientRect(), k = c.querySelector('b').getBoundingClientRect();
              return [n.textContent, r.left >= b.left && r.right <= b.right && r.bottom <= b.bottom && r.top >= k.bottom - 2, parseFloat(getComputedStyle(n).fontSize)]; })""")
            self.assertGreaterEqual(len(cells), 12)
            for name, inside, size in cells:
                self.assertTrue(name and inside and size >= 12, '%s at %d' % (name, width))
            if width < 641:
                page.click('[data-act="tray-all"]')
                self.assertEqual(page.locator('.cell[data-id]:visible').count(), 29)
            page.close()

    def test_a_press_straight_after_typing_a_figure_counts(self):
        page = self.open()
        self.tab(page, 'pilots')
        page.fill('[data-round="capacity"]', '17')
        page.click('.charter [data-act="agree"]')
        self.assertEqual(page.locator('.confirm').count(), 1, 'the press was not lost to the redraw')
        self.assertEqual(page.input_value('[data-round="capacity"]'), '17')
        page.keyboard.press('Escape')
        self.assertEqual(page.locator('.confirm').count(), 0)
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-act')"), 'agree', 'cancelling goes back to the button')

    def test_the_keyboard_keeps_its_place_and_folds_stay_open(self):
        page = self.open()
        self.tab(page, 'score')
        page.click('text=More settings')
        page.fill('#s-week', '1000')
        page.press('#s-week', 'Tab')
        page.wait_for_timeout(100)
        self.assertTrue(page.locator('#s-week').is_visible(), 'the settings stay unfolded')
        self.assertEqual(page.evaluate('document.activeElement.id'), 's-gov')

    def test_a_half_typed_idea_survives_a_redraw(self):
        page = self.open()
        page.click('#hero-own')
        page.click('[data-act="toggle-type"]')
        page.fill('#t-title', 'Kennel notes')
        page.fill('#org-name', 'Fernhollow Vets')
        page.press('#org-name', 'Tab')
        self.tab(page, 'score')
        self.tab(page, 'ideas')
        self.assertEqual(page.input_value('#t-title'), 'Kennel notes')
        page.click('[data-act="add-typed"]')
        self.assertEqual(page.input_value('#t-title'), '')

    def test_unsaved_ideas_are_not_replaced_without_asking(self):
        page = self.open()
        page.click('#hero-own')
        page.click('[data-act="toggle-type"]')
        page.fill('#t-title', 'Kennel notes')
        page.click('[data-act="add-typed"]')
        page.click('#hero-student')
        self.assertIn('not saved to a file', page.inner_text('.confirm'))
        page.click('[data-act="confirm-no"]')
        self.assertIn('1 idea', page.inner_text('#tab-s-ideas'))
        # Coming back later: the way on is first, and starting again asks before replacing what the browser kept.
        page.reload()
        page.click('#hero-own')
        self.assertIn('kept in this browser', page.inner_text('.confirm'))
        page.click('[data-act="confirm-no"]')
        page.click('#reopen-local')
        self.assertIn('1 idea', page.inner_text('#tab-s-ideas'))

    def test_a_decision_against_the_rule_is_said_beside_the_stamp(self):
        page = self.open()
        self.tab(page, 'evidence')
        page.select_option('#dec-v', 'stop')
        page.fill('#dec-n', 'The tool is being withdrawn')
        page.click('[data-act="decide"]')
        page.click('[data-act="confirm-yes"]')
        page.click('[data-act="pick-pilot"][data-id="I19"]')
        self.assertIn('the decision logged was stop', page.inner_text('.verdict'))


if __name__ == '__main__':
    unittest.main()
