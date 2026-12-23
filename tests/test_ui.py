"""Drives the browser app in headless Chromium: the opening screen, posting your
own files, very large mailboxes read from disk, the downloads it makes, and the
app working inside a frame. Skipped when Playwright for Python is not installed.

    python3 -m unittest tests.test_ui
"""

import io
import os
import re
import shutil
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'index.html')
SAMPLES = os.path.join(ROOT, 'samples')

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def bigger_mailbox(copies):
    """The sample Takeout mailbox repeated, each copy with its own Message-IDs."""
    with open(os.path.join(SAMPLES, 'society-inbox.mbox'), 'rb') as fh:
        base = fh.read()
    out = []
    for k in range(copies):
        out.append(re.sub(rb'Message-ID: <([^>]+)>', lambda m: b'Message-ID: <c%d.' % k + m.group(1) + b'>', base))
    return b''.join(out)


@unittest.skipIf(sync_playwright is None, 'Playwright for Python is not installed')
class AppInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest('Chromium is not available: %s' % e)
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def open(self, tune=None, width=1280, height=900):
        ctx = self.browser.new_context(viewport={'width': width, 'height': height}, reduced_motion='reduce',
                                       accept_downloads=True, timezone_id='Europe/London')
        if tune:
            ctx.add_init_script('window.CC_TUNE = %s;' % tune)
        page = ctx.new_page()
        page.errors = []
        page.requests = []
        page.on('pageerror', lambda e: page.errors.append(str(e)))
        page.on('console', lambda m: page.errors.append(m.text) if m.type == 'error' else None)
        page.on('request', lambda r: page.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:', 'about:')) else None)
        page.goto('file://' + APP)
        page.wait_for_selector('#sheet .memo')
        self.addCleanup(ctx.close)
        return page

    def write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, 'wb') as fh:
            fh.write(data)
        return path

    def test_opens_on_the_sample_winmail_dat_with_its_three_files(self):
        page = self.open()
        self.assertIn('Check-out inventory and deposit', page.inner_text('#sheet .memo'))
        self.assertEqual(page.inner_text('#encl .count'), '3')
        self.assertIn('wrapped inside winmail.dat', page.inner_text('#encl'))
        self.assertEqual(page.locator('#encl > .slips > .slip').count(), 3)
        self.assertIn('92', page.inner_text('#n-read'))
        self.assertEqual(page.errors, [])
        self.assertEqual(page.requests, [])

    def test_saving_an_attachment_gives_the_original_bytes(self):
        page = self.open()
        with page.expect_download() as dl:
            page.locator('#encl .slip').first.get_by_role('button', name='Save').click()
        path = dl.value.path()
        with open(path, 'rb') as fh:
            data = fh.read()
        self.assertTrue(data.startswith(b'%PDF'))
        self.assertEqual(dl.value.suggested_filename, 'Check-out inventory 14B.pdf')

    def test_posting_your_own_file_puts_the_samples_away(self):
        page = self.open()
        page.set_input_files('#pick', os.path.join(SAMPLES, 'awkward', 'no-end-boundary.eml'))
        page.wait_for_function("document.querySelector('#n-read').textContent.trim() === '1'")
        self.assertIn('Social booking confirmed', page.inner_text('#sheet .memo'))
        self.assertIn('closing marker', page.inner_text('#sheet'))
        page.click('#tab-in')
        self.assertIn('Your files only', page.inner_text('#view-in'))

    def test_new_files_are_never_hidden_behind_an_old_search_or_filter(self):
        page = self.open()
        page.set_input_files('#pick', os.path.join(SAMPLES, 'society-inbox.mbox'))
        page.wait_for_function("document.querySelector('#n-in').textContent === '1 file'")
        page.fill('#q', 'agenda')
        page.wait_for_function("document.querySelector('#rail-count').textContent.includes(' of ')")
        page.set_input_files('#pick', os.path.join(SAMPLES, 'FW Invoice HR-2026-114.msg'))
        page.wait_for_function("document.querySelector('#n-in').textContent === '2 files'")
        self.assertEqual(page.input_value('#q'), '')
        self.assertIn('FW: Invoice HR-2026-114', page.inner_text('#mlist [aria-current=true]'))
        # Reading one file only opens a message from that file, and a third file still arrives in view.
        page.click('#tab-in')
        page.get_by_role('button', name='Read only these').nth(1).click()
        self.assertEqual(page.locator('#mlist .mrow').count(), 1)
        self.assertIn('FW: Invoice HR-2026-114', page.inner_text('#sheet .memo'))
        page.set_input_files('#pick', os.path.join(SAMPLES, 'awkward', 'no-end-boundary.eml'))
        page.wait_for_function("document.querySelector('#n-in').textContent === '3 files'")
        self.assertIn('Social booking confirmed', page.inner_text('#mlist [aria-current=true]'))
        self.assertEqual(page.errors, [])

    def test_a_file_opened_by_mistake_can_be_taken_out_on_its_own(self):
        page = self.open()
        page.set_input_files('#pick', [os.path.join(SAMPLES, n) for n in ('winmail.dat', 'FW Invoice HR-2026-114.msg', 'deposit-reminder.eml')])
        page.wait_for_function("document.querySelector('#n-read').textContent === '3'")
        page.click('#tab-in')
        page.get_by_role('button', name='Take out FW Invoice HR-2026-114.msg').click()
        self.assertEqual(page.inner_text('#n-read'), '2')
        self.assertEqual(page.locator('#view-in tbody tr').count(), 2)
        # The files after it still answer to their own names.
        page.get_by_role('button', name='Read only these').nth(1).click()
        self.assertIn('deposit-reminder.eml', page.inner_text('#chips'))
        self.assertIn('Deposit return', page.inner_text('#sheet .memo'))
        page.click('#tab-keep')
        self.assertEqual(page.get_by_role('button', name=re.compile('Make the zip')).inner_text(), 'Make the zip of 2 messages')
        self.assertEqual(page.errors, [])

    def test_when_nothing_could_be_read_every_view_says_so(self):
        page = self.open()
        page.set_input_files('#pick', os.path.join(SAMPLES, 'awkward', 'damaged.msg'))
        page.wait_for_selector('#view-in:not([hidden]) .why-not.bad')
        self.assertIn('the reason is under it', page.inner_text('#view-in .lede'))
        page.click('#tab-keep')
        self.assertIn('No messages could be read', page.inner_text('#view-keep'))
        self.assertEqual(page.locator('#view-keep details').count(), 0)
        page.click('#tab-encl')
        self.assertIn('No messages could be read', page.inner_text('#view-encl'))

    def test_saving_choices_stay_inside_the_page_with_long_file_names(self):
        page = self.open()
        path = self.write('long.eml', b'From: a@example.org\r\nTo: b@example.org\r\nSubject: Long\r\nDate: Mon, 02 Nov 2026 09:12:00 +0000\r\n'
                          b'Content-Type: text/csv\r\nContent-Disposition: attachment; filename="' + b'a-very-long-name-' * 6 + b'.csv"\r\n\r\na,b\r\n')
        page.set_input_files('#pick', path)
        page.wait_for_function("document.querySelector('#n-in').textContent === '1 file'")
        page.click('#tab-encl')
        right = page.evaluate("document.querySelector('.encl-side .btn-big').getBoundingClientRect().right")
        self.assertLess(right, 1280)

    def test_tabbing_through_a_preview_comes_back_to_its_buttons(self):
        page = self.open()
        page.locator('#outs button').last.click()
        page.wait_for_selector('#look:not([hidden]) .csv-table')
        self.assertEqual(page.evaluate('document.activeElement.id'), 'look-close')
        page.keyboard.press('Tab')
        self.assertEqual(page.evaluate('document.activeElement.id'), 'look-save')
        page.keyboard.press('Escape')
        self.assertTrue(page.locator('#outs button').last.evaluate('b => b === document.activeElement'))

    def test_a_file_that_is_not_mail_is_explained(self):
        page = self.open()
        page.set_input_files('#pick', os.path.join(SAMPLES, 'awkward', 'Outlook backup.pst'))
        page.wait_for_selector('#view-in:not([hidden]) .why-not')
        self.assertIn('Outlook data file', page.inner_text('#view-in'))
        self.assertIn('drag them into a folder', page.inner_text('#view-in'))

    def test_a_very_large_mailbox_is_read_a_slice_at_a_time(self):
        data = bigger_mailbox(12)
        path = self.write('All mail.mbox', data)
        page = self.open(tune='{big: 200000, slice: 65536}')
        page.set_input_files('#pick', path)
        page.wait_for_function("document.querySelector('#n-read').textContent.replace(/\\D/g, '') === '%d'" % (90 * 12))
        light = page.evaluate("document.querySelectorAll('#mlist .mrow').length")
        self.assertGreater(light, 100)
        # Opening one reads it again from the file: the body and attachments are all there.
        page.fill('#q', 'Check-out inventory')
        page.wait_for_timeout(300)
        page.locator('#mlist .mrow').first.click()
        page.wait_for_selector('#encl .slip')
        self.assertEqual(page.locator('#encl > .slips > .slip').count(), 3)
        frame_text = page.frame_locator('#sheet iframe').locator('body').inner_text()
        self.assertIn('There are no deductions', frame_text)
        with page.expect_download() as dl:
            page.locator('#encl .slip').nth(2).get_by_role('button', name='Save').click()
        with open(dl.value.path(), 'rb') as fh:
            self.assertTrue(fh.read().startswith(b'Meter,'))
        # The keepsake is written in pieces and reads back as a proper zip.
        page.click('#tab-keep')
        with page.expect_download(timeout=120000) as dl:
            page.get_by_role('button', name=re.compile('Make the zip')).click()
        z = zipfile.ZipFile(dl.value.path())
        self.assertIsNone(z.testzip())
        names = z.namelist()
        # Spam and trash (three in each copy) are left out unless ticked.
        self.assertEqual(len([n for n in names if '/Messages/' in n and n.endswith('.eml')]), 87 * 12)
        self.assertTrue(any(re.search(r'Mail archive 2026\.html$', n) for n in names))
        self.assertTrue(any(n.endswith('index.csv') for n in names))
        self.assertFalse(any(n.endswith('.mbox') for n in names))
        self.assertEqual(page.errors, [])

    def test_a_very_large_takeout_zip_is_unpacked_as_a_stream(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('Takeout/Mail/All mail Including Spam and Trash.mbox', bigger_mailbox(6))
            z.writestr('Takeout/archive_browser.html', '<html></html>')
        path = self.write('takeout-20261222.zip', buf.getvalue())
        page = self.open(tune='{big: 100000, slice: 65536}')
        page.set_input_files('#pick', path)
        page.wait_for_function("document.querySelector('#n-read').textContent.replace(/\\D/g, '') === '%d'" % (90 * 6))
        page.click('#tab-in')
        self.assertIn('Zip of mail (inside: Google Takeout mailbox)', page.inner_text('#view-in'))
        self.assertEqual(page.errors, [])

    def test_keeping_one_mailbox_file_per_folder(self):
        import mailbox
        page = self.open()
        page.click('#tab-keep')
        page.get_by_text('A mailbox file for each folder').click()
        self.assertFalse(page.locator('.folder:has-text("Spam") input').is_checked())
        with page.expect_download() as dl:
            page.get_by_role('button', name=re.compile('Make the zip')).click()
        z = zipfile.ZipFile(dl.value.path())
        self.assertIsNone(z.testzip())
        boxes = sorted(n.split('/Mailboxes/')[1] for n in z.namelist() if '/Mailboxes/' in n)
        self.assertIn('Inbox.mbox', boxes)
        self.assertIn('Sent.mbox', boxes)
        self.assertNotIn('Spam.mbox', boxes)
        target = os.path.join(self.tmp, 'Sent.mbox')
        with open(target, 'wb') as fh:
            fh.write(z.read([n for n in z.namelist() if n.endswith('/Mailboxes/Sent.mbox')][0]))
        sent = mailbox.mbox(target)
        try:
            self.assertEqual(len(sent), 11)
            self.assertTrue(all('e.moran@' in (m['From'] or '') for m in sent))
        finally:
            sent.close()
        self.assertEqual(page.locator('#done-box .done').count(), 1)

    def test_a_keepsake_posted_back_is_checked_against_its_fingerprints(self):
        page = self.open()
        page.click('#tab-keep')
        with page.expect_download() as dl:
            page.get_by_role('button', name=re.compile('Make the zip')).click()
        with open(dl.value.path(), 'rb') as fh:
            kept = self.write('keepsake.zip', fh.read())
        with zipfile.ZipFile(kept) as z:
            sums = [n for n in z.namelist() if n.endswith('/checksums.sha256')]
            self.assertEqual(len(sums), 1)
            listed = z.read(sums[0]).decode().splitlines()
            self.assertEqual(len(listed), len(z.namelist()) - 1)
        page.set_input_files('#pick', kept)
        page.wait_for_selector('#view-in:not([hidden]) .why-not.good')
        self.assertIn('match the fingerprints it was made with', page.inner_text('#view-in'))
        # Change one attachment inside, as a careless edit would.
        changed = os.path.join(self.tmp, 'changed.zip')
        with zipfile.ZipFile(kept) as src, zipfile.ZipFile(changed, 'w') as out:
            for info in src.infolist():
                data = src.read(info)
                if info.filename.endswith('Meter readings 30 November.csv'):
                    data = data.replace(b'18422', b'18423')
                out.writestr(info, data)
        page2 = self.open()
        page2.set_input_files('#pick', changed)
        page2.wait_for_selector('#view-in:not([hidden]) .why-not.bad')
        self.assertIn('Meter readings 30 November.csv', page2.inner_text('#view-in'))
        self.assertIn('changed since', page2.inner_text('#view-in'))
        self.assertEqual(page2.locator('#view-in .state-dot.no').count(), 1)  # a failed check never looks like a pass
        self.assertEqual(page.errors + page2.errors, [])

    def test_the_same_file_twice_then_your_own_keepsake_posted_back(self):
        page = self.open()
        eml = os.path.join(SAMPLES, 'deposit-reminder.eml')
        page.set_input_files('#pick', eml)
        page.wait_for_function("document.querySelector('#rail-count').textContent.startsWith('1 message')")
        self.assertEqual(page.inner_text('#toast'), 'Opened 1 message')
        self.assertNotIn('sample mail', page.inner_text('#rail-count'))
        self.assertTrue(page.locator('#foot-sample').is_hidden())
        page.set_input_files('#pick', eml)
        page.wait_for_function("document.querySelector('#toast').textContent.includes('already open')")
        self.assertTrue(page.inner_text('#rail-count').startswith('1 message'))
        self.assertEqual(page.locator('#view-read .sheet .memo').count(), 1)
        page.click('#tab-keep')
        with page.expect_download() as dl:
            page.get_by_role('button', name=re.compile('Make the zip of 1 message')).click()
        with open(dl.value.path(), 'rb') as fh:
            kept = self.write('own-keepsake.zip', fh.read())
        page.wait_for_selector('#done-box .done')
        page.set_input_files('#pick', kept)
        page.wait_for_selector('#view-in:not([hidden]) .why-not.good')
        self.assertIn('nothing in it has changed', page.inner_text('#view-in'))
        self.assertTrue(page.inner_text('#rail-count').startswith('1 message'))
        self.assertEqual(page.errors, [])

    def test_marks_on_your_own_mail_outlast_the_samples(self):
        page = self.open()
        page.get_by_role('button', name='Keep a copy').first.click()  # a mark on a sample message
        eml = self.write('own.eml', b'From: Sam <sam@own.example>\r\nTo: me@own.example\r\nSubject: Boiler service booked\r\n'
                         b'Date: Mon, 14 Dec 2026 10:00:00 +0000\r\nMessage-ID: <own-1@own.example>\r\n\r\nThursday at 9.\r\n')
        page.set_input_files('#pick', eml)
        page.wait_for_function("document.querySelector('#rail-count').textContent.startsWith('1 message')")
        self.assertEqual(page.locator('#chips .chip', has_text='Kept').count(), 0)  # the sample's mark went with the samples
        page.get_by_role('button', name='Keep a copy').first.click()
        page.reload()
        page.wait_for_selector('#sheet .memo')
        page.set_input_files('#pick', eml)
        page.wait_for_function("document.querySelector('#rail-count').textContent.startsWith('1 message')")
        self.assertEqual(page.locator('#chips .chip', has_text='Kept').inner_text().split(), ['Kept', '1'])
        self.assertEqual(page.errors, [])

    def test_works_inside_a_frame(self):
        host = self.write('host.html', ('<!doctype html><title>Host</title><iframe id="f" src="file://%s" '
                                        'style="width:1100px;height:850px"></iframe>' % APP).encode())
        ctx = self.browser.new_context(viewport={'width': 1200, 'height': 900}, reduced_motion='reduce', accept_downloads=True)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto('file://' + host)
        frame = page.frame_locator('#f')
        frame.locator('#sheet .memo').wait_for()
        self.assertEqual(frame.locator('#encl .slip').count(), 3)
        frame.locator('#pick').set_input_files(os.path.join(SAMPLES, 'Sponsorship terms 2027.msg'))
        frame.locator('#sheet .memo:has-text("Sponsorship terms")').wait_for()
        with page.expect_download() as dl:
            frame.get_by_role('button', name='Save as .eml').click()
        with open(dl.value.path(), 'rb') as fh:
            self.assertIn(b'Subject: Sponsorship terms for 2027', fh.read())
        self.assertEqual(errors, [])


if __name__ == '__main__':
    unittest.main()
