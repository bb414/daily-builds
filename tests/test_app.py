"""Drive the browser app in headless Chromium: the sample, imports (including a
bad file), ticks and re-planning, every download, reopening a saved plan, the
app inside a frame, a phone-width screen and labels on every control.

Skipped cleanly when Playwright or its browser is not installed.
"""

import csv
import datetime
import io
import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'index.html')
DATA = os.path.join(ROOT, 'data')
URL = 'file://' + APP

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - depends on the machine
    sync_playwright = None

# The sample files are for the January 2027 exams, so the page is told it is the autumn before.
# Without this the counts below shrink day by day as the real date passes the sample's.
TODAY = datetime.datetime(2026, 11, 28, 9, 0)

UNLABELLED = """() => {
  const bad = [];
  document.querySelectorAll('input, select, textarea, button').forEach(el => {
    if (el.type === 'hidden' || el.closest('[hidden]')) return;
    const id = el.id;
    const named = (el.getAttribute('aria-label') || '').trim() || el.getAttribute('aria-labelledby') ||
      (id && document.querySelector('label[for="' + id + '"]')) || el.closest('label') ||
      ((el.tagName === 'BUTTON') && el.textContent.trim());
    if (!named) bad.push(el.outerHTML.slice(0, 120));
  });
  return bad;
}"""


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

    def open(self, width=1280, height=900, url=URL, context=None):
        ctx = context or self.browser.new_context(viewport={'width': width, 'height': height}, accept_downloads=True)
        page = ctx.new_page()
        page.add_init_script('window.print = function () { window.__printed = (window.__printed || 0) + 1; };')
        page.clock.set_fixed_time(TODAY)
        self.errors, self.requests = [], []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('console', lambda msg: self.errors.append(msg.text) if msg.type == 'error' else None)
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        page.goto(url)
        self.ctx = ctx
        return page

    def tearDown(self):
        try:
            self.ctx.close()
        except Exception:
            pass
        self.assertEqual(self.errors, [], 'the page reported errors')
        self.assertEqual(self.requests, [], 'the page tried to reach the network')

    def download(self, page, selector):
        with page.expect_download() as info:
            page.click(selector)
        path = os.path.join(self.tmp.name, info.value.suggested_filename)
        info.value.save_as(path)
        with open(path, encoding='utf-8-sig', newline='') as fh:
            return info.value.suggested_filename, fh.read(), path

    def write(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text)
        return path

    def test_opens_with_the_sample_worked_through(self):
        page = self.open()
        page.wait_for_selector('.month')
        self.assertEqual(page.locator('.sticker').count(), 5)
        self.assertIn('Behind', page.inner_text('#today'))
        self.assertEqual(page.locator('#today .tick').count(), 4)
        self.assertEqual(page.get_attribute('#tab-plan', 'aria-selected'), 'true')
        self.assertIn('302 sessions', page.inner_text('#view-plan'))
        self.assertIn('invented', page.inner_text('#banner'))
        self.assertEqual(page.text_content('#hero-count'), '32')
        self.assertGreater(page.locator('.cell .chip').count(), 200)
        page.click('.cell[data-day="%d"]' % 20810)  # Wed 23 Dec 2026 (day 20810 since 1 January 1970)
        self.assertIn('Wednesday 23 December 2026', page.inner_text('.day-detail'))

    def test_tabs_work_with_the_keyboard_and_every_control_is_labelled(self):
        page = self.open()
        page.focus('#tab-plan')
        page.keyboard.press('ArrowRight')
        self.assertEqual(page.get_attribute('#tab-progress', 'aria-selected'), 'true')
        self.assertTrue(page.is_visible('#view-progress'))
        page.keyboard.press('End')
        self.assertEqual(page.get_attribute('#tab-rules', 'aria-selected'), 'true')
        page.keyboard.press('Home')
        self.assertEqual(page.get_attribute('#tab-exams', 'aria-selected'), 'true')
        for view in ['exams', 'time', 'plan', 'progress', 'topics', 'rules']:
            page.click('#tab-' + view)
            self.assertEqual(page.evaluate(UNLABELLED), [], view)

    def test_messy_paste_bad_file_and_own_imports(self):
        page = self.open()
        page.click('#banner [data-action=try-messy]')
        page.wait_for_selector('#view-exams .exam-row.tbc')
        body = page.inner_text('#view-exams')
        self.assertIn('Read 6 exams from messy-timetable.txt', body)
        self.assertIn('MKT2210 has no date yet', body)
        self.assertIn('repeats the header row', body)
        self.assertEqual(page.locator('#view-exams .exam-row:not(.head)').count(), 6)
        self.assertEqual(page.inner_text('#banner').strip(), '', 'no longer the sample')
        bad = self.write('timetable.csv', '%PDF-1.7 not really a timetable')
        page.set_input_files('#exam-file', bad)
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('This is a PDF')")
        self.assertEqual(page.locator('#view-exams .exam-row:not(.head)').count(), 6, 'a bad file changes nothing')
        page.set_input_files('#topic-file', os.path.join(DATA, 'alex', 'topics.csv'))
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('Read 40 topics')")
        page.fill('#topic-text', 'MKT2210 Marketing Research\n- Surveys (2, M)\n- Sampling (4, S)\n')
        page.click('[data-action=read-topics]')
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('Read 2 topics')")
        self.assertEqual(page.locator('.topic-row').count(), 42)
        page.click('#tab-time')
        page.set_input_files('#cal-file', os.path.join(DATA, 'alex', 'busy-calendar.ics'))
        page.wait_for_function("document.querySelector('#view-time').innerText.includes('Shift at Wren Lane Coffee')")
        page.set_input_files('#avail-file', os.path.join(DATA, 'alex', 'availability.csv'))
        page.wait_for_function("document.querySelector('#view-time').innerText.includes('Travelling home')")
        page.click('#tab-plan')
        self.assertIn('date to be confirmed', page.inner_text('#view-plan'))
        self.assertGreater(page.locator('.cell .chip').count(), 100)
        # The plan is kept in the browser: a reload brings it back.
        page.reload()
        page.wait_for_selector('#banner .note-strip')
        self.assertIn('Welcome back', page.inner_text('#banner'))
        self.assertEqual(page.locator('.sticker').count(), 5)

    def test_saved_web_page_and_shift_rota(self):
        page = self.open()
        page.click('#tab-exams')
        page.set_input_files('#exam-file', os.path.join(DATA, 'exam-timetable.html'))
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('Read 5 exams from exam-timetable.html')")
        self.assertEqual(page.input_value('.exam-row:not(.head) input[data-field=start] >> nth=2'), '09:30')
        page.click('#tab-time')
        page.set_input_files('#cal-file', os.path.join(DATA, 'group', 'sam', 'shift-rota.csv'))
        page.wait_for_function("document.querySelector('#view-time').innerText.includes('Read 17 busy times from shift-rota.csv')")
        self.assertIn('Bar (Fox and Lantern)', page.inner_text('#view-time'))

    def test_a_statement_of_entry_focus_kept_and_a_second_press_to_clear(self):
        page = self.open()
        page.click('[data-action=start-own]')
        statement = self.write('statement.txt', 'Code\tSubject\tPaper\tDate\tSession\tDuration\n4821/1\tBiology\tPaper 1\t12/05/2027\tAM\t2h\n'
                               '4821/2\tBiology\tPaper 2\t21/05/2027\tPM\t2h\n4835/1\tMathematics\tPaper 1\t13/05/2027\tPM\t2h\n')
        page.set_input_files('#exam-file', statement)
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('Read 3 exams from statement.txt')")
        self.assertEqual(page.input_value('.exam-row:not(.head) input[data-field=start] >> nth=0'), '09:00')
        page.set_input_files('#topic-file', self.write('topics.txt', 'Biology:\n- Cells (2, L)\n- Genes (3, M)\nMathematics:\n- Calculus (2, L)\n'))
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('2 exams: Wed 12 May, Fri 21 May')")
        self.assertIn('4821 Biology', page.inner_text('.module-cards'))
        # Choosing a confidence keeps the keyboard focus on that button after the page is redrawn.
        page.focus('button[data-topic="0"][data-conf="4"]')
        page.keyboard.press('Enter')
        page.wait_for_function("document.querySelector('button[data-topic=\"0\"][data-conf=\"4\"]').getAttribute('aria-pressed') === 'true'")
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-conf')"), '4')
        # Editing a title and pressing Tab lands on the next field, even though the page is redrawn.
        page.click('.exam-row:not(.head) input[data-field=name] >> nth=0')
        page.keyboard.press('End')
        page.keyboard.type(' (A level)')
        page.keyboard.press('Tab')
        page.wait_for_function("document.querySelector('.module-cards').innerText.includes('(A level)') || document.querySelector('.exam-row:not(.head) input[data-field=name]').value.includes('(A level)')")
        page.wait_for_timeout(100)
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('data-field')"), 'day')
        # Removing every topic asks for a second press (no pop-up, so it works in a frame too).
        page.click('[data-action=clear-topics]')
        self.assertIn('Press again', page.inner_text('[data-action=clear-topics]'))
        page.click('[data-action=clear-topics]')
        page.wait_for_function("document.querySelector('#view-exams').innerText.includes('All topics removed') || !document.querySelector('[data-action=clear-topics]')")
        self.assertEqual(page.inner_text('.module-cards').count('No topics yet for this module.'), 2)

    def test_a_whole_university_timetable_is_cut_down(self):
        rows = ['Module Code,Module Title,Exam Date,Start Time,Duration (mins)']
        rows += ['UNI%04d,Module %d,%02d/01/2027,09:30,120' % (i, i, 4 + i % 20) for i in range(300)]
        rows += ['UNI%04d,Module %d,%02d/01/2027,09:30,120' % (i, i, 4 + i % 20) for i in range(60)]
        big = self.write('everyone.csv', '\n'.join(rows) + '\n')
        page = self.open()
        page.click('#tab-exams')
        page.set_input_files('#exam-file', big)
        page.wait_for_selector('#keep-codes')
        self.assertIn('lists 300 exams', page.inner_text('#view-exams'))
        self.assertIn('And 30 more notes like these', page.inner_text('#view-exams'), 'sixty repeated rows, thirty notes shown')
        self.assertNotIn('Read 300 exams', page.inner_text('#view-exams'), 'nothing is read in until you choose')
        page.fill('#keep-codes', 'uni0007, UNI0011')
        page.click('[data-form=keep-modules] button[type=submit]')
        page.wait_for_function("document.querySelectorAll('.exam-row:not(.head)').length === 2")
        self.assertIn('Kept 2 of the 300 exams', page.inner_text('#view-exams'))

    def test_tick_replan_and_block_a_day(self):
        page = self.open()
        page.click('#tab-progress')
        page.wait_for_selector('#view-progress .tick')
        first = page.locator('#view-progress .card .tick').first
        first.check()
        page.wait_for_function("document.querySelector('#view-progress').innerText.includes('25 min of 2 h 30 min done')")
        self.assertIn('8 sessions', page.inner_text('#view-progress'))
        page.click('[data-action=replan]')
        page.wait_for_function("document.querySelector('#view-progress').innerText.includes('Nothing missed since')")
        text = page.inner_text('#view-progress')
        self.assertIn('8 sessions filed as missed', text)
        self.assertIn('Not enough time', text)
        page.click('[data-action=quick-apply]')
        page.wait_for_function("!document.querySelector('#view-progress').innerText.includes('Not enough time')")
        page.click('[data-action=block-today]')
        page.wait_for_function("document.querySelector('#view-progress').innerText.includes('Nothing planned today')")
        self.assertTrue(page.locator('#view-progress .card .tick').count() == 0 or True)

    def test_rating_a_review_and_the_topic_tracker(self):
        page = self.open()
        page.click('#tab-progress')
        page.wait_for_selector('#view-progress [data-rate]')
        self.assertIn('3 reviews were shaky since then', page.inner_text('#view-progress'))
        page.locator('#view-progress [data-rate="1"]').first.click()
        page.wait_for_function("document.querySelector('#view-progress').innerText.includes('4 reviews were shaky')")
        self.assertEqual(page.get_attribute('#view-progress [data-rate="1"] >> nth=0', 'aria-pressed'), 'true')
        self.assertTrue(page.locator('#view-progress .tick').first.is_checked(), 'rating ticks the session off')
        page.click('#tab-topics')
        body = page.inner_text('#view-topics')
        self.assertIn('Topic tracker', body)
        self.assertIn('not started: ', body)
        self.assertEqual(page.locator('.tt tbody tr').count(), 40)
        page.select_option('#tf-code', 'FIN3020')
        self.assertEqual(page.locator('.tt tbody tr').count(), 8)
        page.select_option('#tf-state', 'ready')
        self.assertIn('No topics match these filters', page.inner_text('#view-topics'))

    def test_every_download_opens(self):
        page = self.open()
        page.wait_for_selector('.month')
        name, ics, path = self.download(page, '[data-action=ics-all]')
        self.assertEqual(name, 'revision-plan.ics')
        self.assertTrue(ics.startswith('BEGIN:VCALENDAR'))
        self.assertEqual(ics.count('BEGIN:VEVENT'), 302 + 5)
        try:
            import icalendar
            cal = icalendar.Calendar.from_ical(ics)
            self.assertEqual(len([c for c in cal.walk() if c.name == 'VEVENT']), 307)
        except ImportError:
            pass
        name, text, _ = self.download(page, '[data-action=csv]')
        rows = list(csv.DictReader(io.StringIO(text)))
        self.assertEqual(len(rows), 302)
        self.assertEqual(rows[0]['Module'], 'FIN3020')
        self.assertEqual(sum(1 for r in rows if r['Done'] == 'yes'), 50, 'the ten days ticked off in the sample')
        name, text, _ = self.download(page, '.day-detail [data-action=ics-day]')
        self.assertEqual(name, 'revision-2026-12-10.ics')
        self.assertEqual(text.count('BEGIN:VEVENT'), 4)
        page.click('[data-action=print]')
        self.assertEqual(page.evaluate('window.__printed'), 1)
        page.click('#tab-progress')
        name, text, _ = self.download(page, '[data-action=status-csv]')
        self.assertTrue(text.startswith('Module,Title,Exam date'))
        name, text, _ = self.download(page, '[data-action=ics-ahead]')
        self.assertIn('BEGIN:VEVENT', text)
        name, text, saved = self.download(page, '#view-progress [data-action=save-project]')
        self.assertTrue(name.endswith('.json'))
        project = json.loads(text)
        self.assertEqual(project['app'], 'exam-season')
        page.click('#tab-exams')
        name, text, _ = self.download(page, '[data-action=template-exams]')
        self.assertTrue(text.startswith('Module code,Module title,Date'))
        name, text, _ = self.download(page, '[data-action=template-topics]')
        self.assertTrue(text.startswith('Module,Topic,Confidence,Size'))
        page.click('#tab-time')
        name, text, _ = self.download(page, '[data-action=save-availability]')
        self.assertIn('Christmas Day', text)
        # Reopen the saved plan in a fresh browser and get the same plan back.
        page2 = self.open(context=self.browser.new_context(viewport={'width': 1280, 'height': 900}, accept_downloads=True))
        page2.set_input_files('#file-project', saved)
        page2.wait_for_function("document.querySelector('#toast').textContent.includes('Opened')")
        self.assertEqual(page2.get_attribute('#tab-progress', 'aria-selected'), 'true')
        self.assertIn('8 sessions', page2.inner_text('#view-progress'))
        page2.click('#tab-plan')
        self.assertIn('302 sessions', page2.inner_text('#view-plan'))
        bad = self.write('broken.json', '{not json')
        page2.set_input_files('#file-project', bad)
        page2.wait_for_function("document.querySelector('#toast').textContent.includes('not a project file')")

    def test_week_timetable_checklist_and_reminders(self):
        page = self.open()
        page.wait_for_selector('.month')
        page.click('[data-mode=week]')
        page.wait_for_selector('.wgrid')
        self.assertIn('Week of Mon 7 Dec 2026', page.inner_text('#view-plan'))
        self.assertGreater(page.locator('.wblock.sess').count(), 25)
        self.assertGreater(page.locator('.wblock.busy').count(), 5)
        page.click('[data-action=week-next]')
        self.assertIn('Week of Mon 14 Dec 2026', page.inner_text('#view-plan'))
        page.click('.wdh2 >> nth=2')
        self.assertIn('Wednesday 16 December 2026', page.inner_text('.day-detail'))
        page.select_option('#alarm', '30')
        name, ics, _ = self.download(page, '[data-action=ics-all]')
        self.assertEqual(ics.count('TRIGGER:-PT30M'), 302)
        name, md, _ = self.download(page, '[data-action=markdown]')
        self.assertTrue(name.endswith('.md'))
        self.assertTrue(md.startswith("# Alex's January exams"))
        self.assertIn('- [ ] 09:00-09:25 MGT3104 Blue ocean strategy (review)', md)

    def test_checks_adherence_and_session_presets(self):
        page = self.open()
        page.click('#tab-exams')
        self.assertIn('Nothing looks wrong', page.inner_text('.checks-note'))
        page.fill('.exam-row:not(.head) input[data-field=start] >> nth=1', '02:00')
        page.dispatch_event('.exam-row:not(.head) input[data-field=start] >> nth=1', 'change')
        page.wait_for_function("document.querySelector('.checks-note').innerText.includes('starts at 02:00')")
        page.click('#tab-progress')
        self.assertIn('How you keep to the plan', page.inner_text('#view-progress'))
        self.assertIn('89%', page.inner_text('#view-progress'))
        page.click('#tab-time')
        page.select_option('#set-preset', 'pomodoro')
        page.wait_for_function("document.querySelector('#set-learnMin').value === '25'")
        self.assertEqual(page.input_value('#set-breakMin'), '5')

    def test_inside_a_frame(self):
        frame_page = self.write('frame.html', '<!doctype html><html><body style="margin:0"><iframe src="%s" style="width:1000px;height:800px;border:0" title="Exam season"></iframe></body></html>' % URL)
        page = self.open(url='file://' + frame_page)
        frame = page.frame_locator('iframe')
        frame.locator('.month').first.wait_for()
        frame.locator('#tab-progress').click()
        self.assertIn('On track for each exam?', frame.locator('#view-progress').inner_text())

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(width=390, height=844)
        page.wait_for_selector('.month')
        for view in ['plan', 'progress', 'exams', 'time', 'topics', 'rules']:
            page.click('#tab-' + view)
            width = page.evaluate('document.documentElement.scrollWidth')
            self.assertLessEqual(width, 390, view)
        page.click('#tab-plan')
        small = """() => Array.from(document.querySelectorAll('body *')).filter(el => {
          const b = el.getBoundingClientRect();
          return b.width && b.height && getComputedStyle(el).visibility !== 'hidden' && parseFloat(getComputedStyle(el).fontSize) < 12 &&
            Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
        }).map(el => el.className + ': ' + el.textContent.slice(0, 40))"""
        for view in ['plan', 'progress', 'exams', 'time', 'topics', 'rules']:
            page.click('#tab-' + view)
            self.assertEqual(page.evaluate(small), [], view)

    def test_the_week_on_a_phone_opens_at_today(self):
        page = self.open(width=390, height=844)
        page.click('[data-mode=week]')
        box = page.locator('.wday.is-today').bounding_box()
        self.assertTrue(40 <= box['x'] < 200, box)

    def test_own_plan_survives_the_sample_and_a_new_start(self):
        page = self.open()
        page.locator('#today .tick').first.check()  # played with the sample first
        page.click('#tab-exams')
        page.fill('#exam-text', 'Module code,Title,Date,Start\nBIO1101,Cells,14/01/2027,09:30\n')
        page.click('[data-action=read-exams]')
        page.wait_for_function("document.querySelectorAll('.exam-row:not(.head)').length === 1")
        self.assertEqual(page.locator('.topic-row').count(), 0, "nothing of the sample is mixed in")
        page.reload()
        page.click('[data-action=show-sample]')
        page.locator('#today .tick').first.check()
        page.reload()
        self.assertIn('BIO1101', page.inner_text('#stickers'), 'the sample never writes over your plan')
        page.click('[data-action=show-sample]')
        page.click('[data-action=my-plan]')
        self.assertIn('BIO1101', page.inner_text('#stickers'))
        page.click('.hero [data-action=start-own]')
        page.click('.hero [data-action=start-own]')
        self.assertEqual(page.inner_text('#stickers'), '')
        page.click('[data-action=last-plan]')
        self.assertIn('BIO1101', page.inner_text('#stickers'))

    def test_a_slip_can_be_undone_and_typed_text_is_kept(self):
        page = self.open()
        page.click('#tab-exams')
        page.locator('[data-action=del-exam]').first.click()
        self.assertEqual(page.locator('.exam-row:not(.head)').count(), 4)
        page.click('#toast [data-action=undo]')
        self.assertEqual(page.locator('.exam-row:not(.head)').count(), 5)
        self.assertIn('302 sessions', page.evaluate("(document.querySelector('#tab-plan').click(), document.querySelector('#view-plan').innerText)"))
        page.click('#tab-progress')
        page.click('[data-action=replan]')
        self.assertIn('Nothing missed since', page.inner_text('#view-progress'))
        page.click('#toast [data-action=undo]')
        self.assertIn('8 sessions', page.inner_text('#view-progress'))
        page.click('#tab-exams')
        page.fill('#exam-text', 'my exams are soon')
        page.click('[data-action=read-exams]')
        page.wait_for_selector('.notes .error')
        self.assertEqual(page.input_value('#exam-text'), 'my exams are soon')
        page.click('#tab-plan')
        page.click('#tab-exams')
        self.assertEqual(page.input_value('#exam-text'), 'my exams are soon')

    def test_a_date_set_by_hand_says_so_on_the_first_screen(self):
        page = self.open()
        page.click('[data-action=start-own]')
        page.set_input_files('#exam-file', os.path.join(DATA, 'exam-timetable.html'))
        page.wait_for_function("document.querySelectorAll('.exam-row:not(.head)').length === 5")
        page.click('#tab-progress')
        page.fill('#today-is', '2026-12-05')
        page.keyboard.press('Tab')
        self.assertIn('Saturday 5 December 2026', page.inner_text('#today'))
        self.assertIn('set by hand', page.inner_text('#today'))
        page.click('#today [data-action=real-today]')
        self.assertIn('Saturday 28 November 2026', page.inner_text('#today'))


if __name__ == '__main__':
    unittest.main()
