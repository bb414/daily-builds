"""The browser app, driven in headless Chromium with Playwright: it opens
worked through, makes no network requests, fits a phone, reads your own
files (and films made here with ffmpeg), saves what it says it saves, and
works inside a frame as the portfolio site shows it.

Skipped when Playwright or its browser is not installed. Run with
python3 -m unittest tests.test_ui
"""

import os
import shutil
import subprocess
import tempfile
import unittest
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'app', 'index.html')
SAMPLES = os.path.join(ROOT, 'samples')

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


def ffmpeg(*args):
    subprocess.run(['ffmpeg', '-v', 'error', '-y'] + list(args), check=True)


@unittest.skipUnless(sync_playwright, 'Playwright is not installed')
class BrowserApp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='oncue-ui-')
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest('no browser for Playwright: ' + str(e))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def open(self, width=1280, height=900, url=None):
        page = self.browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce', accept_downloads=True)
        self.errors, self.requests = [], []
        page.on('pageerror', lambda e: self.errors.append(str(e)))
        page.on('console', lambda m: self.errors.append(m.text) if m.type == 'error' else None)
        page.on('request', lambda r: self.requests.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        page.goto(url or 'file://' + APP)
        page.wait_for_function('window.OnCueApp && window.OnCueApp.state.files.length === 3')
        return page

    def state(self, page, expr):
        return page.evaluate('() => { const s = window.OnCueApp.state, f = s.files[s.active]; return ' + expr + '; }')

    def drop(self, page, *paths):
        before = self.state(page, 's.files.map(f => f.id).join()')
        page.set_input_files('#fileInput', list(paths))
        page.wait_for_function('(b) => document.getElementById("busy").hidden && window.OnCueApp.state.files.map(f => f.id).join() !== b', arg=before)

    def test_opens_worked_through_with_no_requests_or_errors(self):
        page = self.open()
        self.assertEqual(page.inner_text('#heroValue'), '2.5')
        self.assertEqual(page.inner_text('#heroWord').lower(), 'seconds late')
        self.assertIn('2.47 s late', page.inner_text('#panel'))
        self.assertEqual(self.state(page, 's.files.map(f => !!f.sync).join()'), 'true,true,true')
        for mode in ('read', 'check', 'edit', 'save', 'script', 'sync'):
            page.click('#tab-' + mode)
            self.assertTrue(page.inner_text('#panel').strip())
        self.assertEqual(self.errors, [])
        self.assertEqual(self.requests, [])
        page.close()

    def test_fits_a_phone_in_every_view(self):
        page = self.open(390, 844)
        for mode in ('read', 'sync', 'check', 'edit', 'save', 'script'):
            page.click('#tab-' + mode)
            wide = page.evaluate('document.documentElement.scrollWidth')
            self.assertLessEqual(wide, 390, mode + ' is wider than the phone')
        small = page.evaluate("""() => Array.from(document.querySelectorAll('#panel button, #openBtn, .tbtn, .mode'))
            .filter(b => b.offsetParent && b.getBoundingClientRect().height < 40).map(b => b.textContent.trim())""")
        self.assertEqual(small, [])
        page.close()

    def test_every_control_has_a_name(self):
        page = self.open()
        for mode in ('read', 'sync', 'check', 'edit', 'save', 'script'):
            page.click('#tab-' + mode)
            nameless = page.evaluate("""() => Array.from(document.querySelectorAll('button, input, select, textarea, [role=slider]'))
                .filter(el => el.offsetParent || el.type === 'file')
                .filter(el => el.type !== 'file' && !(el.getAttribute('aria-label') || el.labels && el.labels.length || el.textContent.trim() || el.title))
                .map(el => el.outerHTML.slice(0, 80))""")
            self.assertEqual(nameless, [], mode)
        page.close()

    def test_your_own_messy_file_is_read_and_a_bad_one_explained(self):
        page = self.open()
        self.drop(page, os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'), os.path.join(SAMPLES, 'awkward', 'not-really-subtitles.srt'))
        self.assertEqual(self.state(page, 's.files.length'), 1)
        self.assertEqual(self.state(page, 's.mode'), 'read')
        panel = page.inner_text('#panel')
        self.assertIn('Central European (Windows-1250)', panel)
        self.assertIn('web page saved under a subtitle name', panel)
        self.assertIn('Máme zavřeno.', panel)
        self.assertIsNone(self.state(page, 's.media'))
        # the slate now speaks of this file, not the sample
        self.assertEqual(page.inner_text('#heroValue'), '47')
        self.assertIn('Low.Tide.2026.cs.srt', page.inner_text('#heroLine'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_the_slate_follows_what_is_open(self):
        page = self.open()
        page.click('.reel[data-i="2"]')
        page.click('[data-act="one-shift"]')
        self.assertIn('one shift does not fit every line', page.inner_text('#heroLine'))
        page.click('.reel[data-i="0"]')
        page.click('summary:has-text("Move every line")')
        page.fill('#shiftBy', '1,5')
        page.click('[data-act="shift"]')
        self.assertEqual(page.inner_text('#heroValue'), '1.5')
        self.assertIn('later', page.inner_text('#heroWord').lower())
        self.assertIn('Move every line', page.inner_text('details[open]'))
        page.set_input_files('#fileInput', [os.path.join(SAMPLES, 'Low.Tide.2026.wav')])
        page.wait_for_function('() => { const s = window.OnCueApp.state; return !s.files.length && s.media && s.media.activity; }', timeout=60000)
        self.assertIn('of sound', page.inner_text('#heroWord').lower())
        self.assertEqual(page.inner_text('#slFile'), 'none open')
        self.assertEqual(self.errors, [])
        page.close()

    def test_a_script_dropped_as_a_file_opens_under_from_a_script(self):
        page = self.open()
        page.set_input_files('#fileInput', [os.path.join(SAMPLES, 'Low.Tide.2026.script.txt')])
        page.wait_for_function('() => window.OnCueApp.state.mode === "script"')
        self.assertIn('Mara: We\u2019re closed.', page.input_value('#scriptText'))
        self.assertEqual(self.state(page, 's.files.length'), 0)
        self.assertIn('has no times', page.inner_text('#busy'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_a_zip_from_a_subtitle_site_opens(self):
        page = self.open()
        self.drop(page, os.path.join(SAMPLES, 'awkward', 'subtitles-pack.zip'))
        self.assertEqual(self.state(page, 's.files.map(f => f.name).join()'), 'Low.Tide.2026.en.srt,Low.Tide.2026.cs.srt')
        page.close()

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg is not installed')
    def test_a_film_is_heard_and_the_subtitles_synced(self):
        film = os.path.join(self.tmp, 'Low.Tide.2026.webm')
        ffmpeg('-f', 'lavfi', '-i', 'color=c=black:s=160x90:r=12', '-i', os.path.join(SAMPLES, 'Low.Tide.2026.wav'), '-shortest',
               '-c:v', 'libvpx', '-deadline', 'realtime', '-b:v', '40k', '-c:a', 'libopus', '-b:a', '24k', film)
        page = self.open()
        page.set_input_files('#fileInput', [os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'), film])
        page.wait_for_function('() => { const s = window.OnCueApp.state; return s.media && s.media.name === "Low.Tide.2026.webm" && s.files.length === 1 && s.files[0].sync; }', timeout=60000)
        self.assertAlmostEqual(self.state(page, 'f.sync.a'), 25 / (24000 / 1001), places=6)
        self.assertIn('made for a 25 frames-a-second release', page.inner_text('#panel'))
        self.assertFalse(page.is_hidden('#video'))
        page.close()

    @unittest.skipUnless(shutil.which('ffmpeg'), 'ffmpeg is not installed')
    def test_sound_a_browser_cannot_decode_is_named(self):
        film = os.path.join(self.tmp, 'ac3.mkv')
        ffmpeg('-f', 'lavfi', '-i', 'color=c=black:s=64x36:r=12', '-i', os.path.join(SAMPLES, 'Low.Tide.2026.wav'), '-shortest',
               '-c:v', 'libx264', '-preset', 'ultrafast', '-c:a', 'ac3', film)
        page = self.open()
        page.set_input_files('#fileInput', [film])
        page.wait_for_function('() => { const s = window.OnCueApp.state; return s.media && s.media.name === "ac3.mkv" && s.media.note; }', timeout=60000)
        self.assertIn('Dolby Digital (AC-3)', page.inner_text('#panel'))
        page.close()

    def test_saving_gives_the_file_it_describes(self):
        page = self.open()
        page.click('#tab-save')
        with page.expect_download() as dl:
            page.click('[data-act="save"]')
        d = dl.value
        self.assertEqual(d.suggested_filename, 'Low.Tide.2026.en.srt')
        with open(d.path(), encoding='utf-8') as fh:
            text = fh.read()
        self.assertTrue(text.startswith('1\n00:00:05,330 --> '))
        self.assertIn('Saved Low.Tide.2026.en.srt', page.inner_text('#savedMsg'))
        page.check('input[name="outFmt"][value="vtt"]')
        page.select_option('#outEnc', 'windows-1252')
        page.click('.reel[data-i="1"]')
        self.assertIn('has no room for', page.inner_text('#encWarn'))
        with page.expect_download() as dl:
            page.click('[data-act="zip"]')
        self.assertEqual(dl.value.suggested_filename, 'subtitles-on-cue.zip')
        page.close()

    def test_mending_then_undo(self):
        page = self.open()
        page.click('#tab-check')
        before = self.state(page, 'f.cues.length')
        page.click('[data-act="apply-fix"]')
        self.assertEqual(self.state(page, 'f.cues.length'), before - 1)
        self.assertNotIn('Make ', page.inner_text('[data-act="apply-fix"]').replace('Nothing to change', ''))
        page.click('[data-act="undo"]')
        self.assertEqual(self.state(page, 'f.cues.length'), before)
        page.close()

    def test_syncing_again_keeps_mends_and_edits(self):
        page = self.open()
        page.click('#tab-check')
        page.click('[data-act="apply-fix"]')
        page.click('#tab-sync')
        page.click('[data-act="sync-sound"]')
        page.wait_for_function('() => document.getElementById("busy").hidden')
        texts = self.state(page, 'f.cues.map(c => c.text).join("|")')
        self.assertNotIn('example-subs', texts)
        self.assertIn('I\u2019m starting', texts)
        self.assertIn('Already on cue', page.inner_text('#panel'))
        # the director's cut is lined up in parts on its own; one shift is a click away
        page.click('.reel[data-i="2"]')
        self.assertEqual(self.state(page, 'f.sync.source'), 'parts')
        page.click('[data-act="one-shift"]')
        self.assertEqual(self.state(page, 'f.sync.source'), 'sound')
        self.assertIn('still out in places', page.inner_text('#panel').lower())
        page.click('[data-act="parts"]')
        self.assertEqual(self.state(page, 'f.sync.source'), 'parts')
        # an edited line survives syncing again, in parts
        page.click('#tab-edit')
        page.click('.cue[data-cue="0"]')
        page.fill('#edText', 'We are closed, I said.')
        page.press('#edText', 'Tab')
        page.click('#tab-sync')
        page.click('[data-act="sync-sound"]')
        page.wait_for_function('() => document.getElementById("busy").hidden')
        self.assertEqual(self.state(page, 'f.cues[0].text'), 'We are closed, I said.')
        truth = page.evaluate('() => OnCue.sampleTimeline(7).lines.map(l => l.start)')
        starts = self.state(page, 'f.cues.map(c => c.start)')
        self.assertTrue(all(abs(a - b) <= 250 for a, b in zip(starts, truth)))
        self.assertEqual(self.errors, [])
        page.close()

    def test_a_file_that_cannot_be_opened_says_so_where_you_are_looking(self):
        page = self.open(390, 844)
        bad = os.path.join(SAMPLES, 'awkward', 'not-really-subtitles.srt')
        page.set_input_files('#fileInput', [bad])
        page.wait_for_function('() => /Could not open/.test(document.getElementById("busy").textContent)')
        self.assertTrue(page.evaluate('() => { const r = document.querySelector(".notread").getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; }'))
        # the next good file clears the complaint
        self.drop(page, os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'))
        self.assertEqual(self.state(page, 's.rejected.length'), 0)
        self.assertEqual(page.locator('.reel.bad').count(), 0)
        # a file opened by mistake can be closed, and brought back
        self.drop(page, os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'))
        page.click('#tab-read')
        page.click('[data-act="close"]')
        self.assertEqual(self.state(page, 's.files.map(f => f.name).join()'), 'Low.Tide.2026.en.srt')
        page.click('[data-act="reopen"]')
        self.assertEqual(self.state(page, 'f.name'), 'Low.Tide.2026.cs.srt')
        self.assertEqual(self.errors, [])
        page.close()

    def test_reading_the_letters_again_keeps_the_file_on_cue(self):
        page = self.open()
        page.click('.reel[data-i="1"]')
        page.click('#tab-read')
        start = self.state(page, 'f.cues[0].start')
        page.select_option('#encPick', 'windows-1252')
        page.select_option('#encPick', 'windows-1250')
        self.assertEqual(self.state(page, 'f.sync && f.sync.source'), 'sound')
        self.assertEqual(self.state(page, 'f.cues[0].start'), start)
        self.assertEqual(self.errors, [])
        page.close()

    def test_the_right_film_after_the_wrong_one_is_heard_afresh(self):
        # the same sound with 4 seconds of quiet in front, under another name
        with wave.open(os.path.join(SAMPLES, 'Low.Tide.2026.wav')) as w:
            params, frames = w.getparams(), w.readframes(w.getnframes())
        later = os.path.join(self.tmp, 'Low.Tide.long-opening.wav')
        with wave.open(later, 'wb') as w:
            w.setparams(params)
            w.writeframes((bytes([128]) if params.sampwidth == 1 else bytes(params.sampwidth)) * params.nchannels * params.framerate * 4 + frames)
        page = self.open()
        self.drop(page, os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'))
        for film in (os.path.join(SAMPLES, 'Low.Tide.2026.wav'), later):
            page.set_input_files('#fileInput', [film])
            page.wait_for_function('(n) => { const s = window.OnCueApp.state; return s.media && s.media.name === n && s.media.activity && s.files[0].sync && s.files[0].sync.sourceName === n; }', arg=os.path.basename(film), timeout=60000)
        self.assertLess(abs(self.state(page, 'f.cues[0].start') - 9330), 250)
        self.assertIn('Low.Tide.long-opening.wav', page.inner_text('#panel'))
        self.assertEqual(self.errors, [])
        page.close()

    def test_a_press_after_typing_is_not_swallowed(self):
        page = self.open()
        page.click('#tab-edit')
        page.click('.cue[data-cue="0"]')
        page.fill('#edText', 'We are closed, I said.')
        page.click('.cue[data-cue="1"]')
        page.wait_for_function('() => /Line 2 of/.test(document.getElementById("panel").textContent)')
        self.assertEqual(self.state(page, 's.selected'), 1)
        self.assertEqual(self.state(page, 'f.cues[0].text'), 'We are closed, I said.')
        # the keyboard stays where it was when the list is drawn again
        page.wait_for_function('() => document.activeElement.getAttribute("data-cue") === "1"')
        page.close()

    def test_a_typed_name_is_kept_and_saved_is_only_said_while_true(self):
        page = self.open()
        page.click('#tab-save')
        page.fill('#outName', 'Evening showing.srt')
        page.check('input[name="outFmt"][value="vtt"]')
        self.assertEqual(page.input_value('#outName'), 'Evening showing.vtt')
        page.click('#tab-check')
        page.click('#tab-save')
        self.assertEqual(page.input_value('#outName'), 'Evening showing.vtt')
        with page.expect_download() as dl:
            page.click('[data-act="save"]')
        self.assertEqual(dl.value.suggested_filename, 'Evening showing.vtt')
        self.assertIn('Saved Evening showing.vtt', page.inner_text('#savedMsg'))
        page.click('#tab-check')
        page.click('[data-act="apply-fix"]')
        page.click('#tab-save')
        self.assertEqual(page.inner_text('#savedMsg'), '')
        page.close()

    def test_captions_from_a_script(self):
        page = self.open()
        page.click('#tab-script')
        page.click('[data-act="time-script"]')
        self.assertEqual(self.state(page, 'f.name'), 'Low.Tide.2026.en.captions.srt')
        self.assertEqual(self.state(page, 's.mode'), 'edit')
        self.assertLess(abs(self.state(page, 'f.cues[0].start') - 5400), 400)
        page.close()

    def test_works_inside_a_frame(self):
        host = os.path.join(self.tmp, 'host.html')
        with open(host, 'w', encoding='utf-8') as fh:
            fh.write('<!doctype html><title>host</title><iframe id="f" src="file://' + APP + '" style="width:1000px;height:900px" sandbox="allow-scripts allow-downloads allow-same-origin"></iframe>')
        page = self.browser.new_page(viewport={'width': 1100, 'height': 1000}, accept_downloads=True)
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.goto('file://' + host)
        frame = page.frame_locator('#f')
        frame.locator('#heroValue').wait_for()
        self.assertEqual(frame.locator('#heroValue').inner_text(), '2.5')
        frame.locator('#fileInput').set_input_files(os.path.join(SAMPLES, 'Low.Tide.2026.directors-cut.en.srt'))
        frame.locator('.reel[data-i="0"]').wait_for()
        frame.locator('#tab-save').click()
        with page.expect_download() as dl:
            frame.locator('[data-act="save"]').click()
        self.assertEqual(dl.value.suggested_filename, 'Low.Tide.2026.directors-cut.en.srt')
        self.assertEqual(errors, [])
        page.close()


if __name__ == '__main__':
    unittest.main()
