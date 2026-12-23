"""Drives the browser app in headless Chromium. Skipped if Playwright is not installed."""

import json
import os
import time
import unittest

import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from cleanhours import jobs_csv, model  # noqa: E402

APP = "file://" + os.path.join(ROOT, "app", "index.html")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

UNLABELLED_JS = """
() => Array.from(document.querySelectorAll('input, select, textarea, button')).filter(el => {
  if (el.getAttribute('aria-label') || el.getAttribute('aria-labelledby')) return false;
  if (el.tagName === 'BUTTON') return !el.textContent.trim();
  if (el.id && document.querySelector('label[for="' + el.id + '"]')) return false;
  return !el.closest('label');
}).map(el => el.outerHTML.slice(0, 80))
"""


@unittest.skipUnless(sync_playwright, "Playwright is not installed")
class UiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("no headless browser: %s" % e)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900):
        page = self.browser.new_page(viewport={"width": width, "height": height})
        self.problems, self.requests = [], []
        page.on("console", lambda m: self.problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.problems.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
        page.goto(APP)
        page.wait_for_selector("#tiles .tile")
        return page

    def test_loads_cleanly_offline(self):
        page = self.open()
        self.assertEqual(page.title(), "Clean hours")
        self.assertEqual(page.locator("#tiles .tile").count(), 4)
        self.assertIn("does more good than the report shows", page.inner_text("#verdict"))
        self.assertEqual(self.problems, [])
        self.assertEqual(self.requests, [])

    def test_real_grid_only_when_asked(self):
        for width in (1280, 390):
            page = self.open(width)
            asked = []

            def answer(route):
                asked.append(route.request.url)
                if len(asked) == 1:
                    route.fulfill(status=500, headers={"Access-Control-Allow-Origin": "*"}, body="")
                    return
                start = int(time.time() // 1800) * 1800
                iso = lambda t: time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(t))  # noqa: E731
                rows = [{"from": iso(start + 1800 * i), "to": iso(start + 1800 * (i + 1)),
                         "intensity": {"forecast": 50 if 20 <= i < 28 else 200, "actual": None, "index": "low"}} for i in range(96)]
                route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*"}, content_type="application/json", body=json.dumps({"data": rows}))
            page.route("https://api.carbonintensity.org.uk/**", answer)
            page.wait_for_timeout(200)
            self.assertEqual(asked, [])
            page.click("#liveBtn")
            page.wait_for_function("document.getElementById('liveSay').innerText.includes('could not be fetched')")
            page.click("#liveBtn")
            page.wait_for_function("document.getElementById('liveSay').innerText.includes('75% lower')")
            self.assertEqual(page.locator("#liveChart rect").count(), 96)
            page.select_option("#liveHours", "24")
            self.assertEqual(page.evaluate("document.activeElement.id"), "liveBtn")
            page.wait_for_function("document.getElementById('liveSay').innerText.includes('reported')")
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
            self.assertEqual(page.evaluate(UNLABELLED_JS), [])

    def live_page(self, forecasts, width=1280):
        """A page whose forecast requests are answered in turn: a list of numbers, or None for a failure."""
        page = self.open(width)
        left = list(forecasts)

        def answer(route):
            rows, start = left.pop(0), int(time.time() // 1800) * 1800
            if rows is None:
                route.abort()
                return
            iso = lambda t: time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime(t))  # noqa: E731
            data = [{"from": iso(start + 1800 * i), "to": iso(start + 1800 * (i + 1)), "intensity": {"forecast": g}} for i, g in enumerate(rows)]
            route.fulfill(status=200, headers={"Access-Control-Allow-Origin": "*"}, content_type="application/json", body=json.dumps({"data": data}))
        page.route("https://api.carbonintensity.org.uk/**", answer)
        return page

    def said(self, page, text):
        page.wait_for_function("t => document.getElementById('liveSay').innerText.toLowerCase().includes(t.toLowerCase())", arg=text)

    def test_a_failed_refresh_keeps_the_answer_already_there(self):
        page = self.live_page([[200] * 20 + [50] * 8 + [200] * 68, None])
        page.click("#liveBtn")
        self.said(page, "75% lower")
        page.evaluate("window.fetchedHint = document.getElementById('liveHint').textContent")
        page.click("#liveBtn")
        self.said(page, "could not be refreshed")
        self.said(page, "75% lower")
        # Redrawing the rest of the page neither drops the warning nor claims a newer forecast.
        page.check("input[name=preset][value=coal]")
        page.wait_for_function("document.getElementById('verdict').innerText.includes('raises real emissions')")
        self.said(page, "could not be refreshed")
        self.assertEqual(page.evaluate("document.getElementById('liveHint').textContent"), page.evaluate("window.fetchedHint"))

    def test_the_chart_marks_the_start_the_words_advise(self):
        # Half a per cent cleaner tomorrow is not worth waiting for: both say now.
        page = self.live_page([[200] * 40 + [199] * 56])
        page.click("#liveBtn")
        self.said(page, "start now")
        marked = "[...document.querySelectorAll('#liveChart rect')].map((r, i) => r.getAttribute('fill') === 'var(--sun)' ? i : -1).filter(i => i >= 0)"
        self.assertEqual(page.evaluate(marked), list(range(8)))
        self.assertNotIn("reported saving", page.inner_text("#liveSay"))

    def test_a_short_forecast_says_how_short(self):
        for width in (1280, 390):
            page = self.live_page([[220, 230, 240, 250, 180, 170]], width)
            page.click("#liveBtn")
            self.said(page, "covers only the next 3 hours, and your job runs for 4 hours")
            self.assertNotIn("yellow", page.inner_text("#liveHint"))
            page.select_option("#liveHours", "1")
            self.said(page, "start at")
            self.said(page, "a cleaner time may come later")
            self.assertIn("yellow", page.inner_text("#liveHint"))

    def test_jobs_removed_reset_or_replaced_can_be_brought_back(self):
        page = self.open()
        names = "[...document.querySelectorAll('.job input[data-k=name]')].map(e => e.value)"
        page.fill(".job[data-i='0'] input[data-k='name']", "Mine")
        before = page.evaluate(names)
        self.assertFalse(page.is_visible("#undoJobs"))
        page.click("button[data-remove='0']")
        self.assertNotIn("Mine", page.evaluate(names))
        page.click("#undoJobs")
        self.assertEqual(page.evaluate(names), before)
        page.click("#resetJobs")
        self.assertNotIn("Mine", page.evaluate(names))
        page.click("#undoJobs")
        self.assertEqual(page.evaluate(names), before)
        self.assertFalse(page.is_visible("#undoJobs"))
        self.assertEqual(self.problems, [])

    def test_every_control_is_labelled(self):
        page = self.open()
        self.assertEqual(page.evaluate(UNLABELLED_JS), [])

    def test_switching_grid_changes_the_story(self):
        page = self.open()
        page.check("input[name=preset][value=coal]")
        page.wait_for_function("document.getElementById('verdict').innerText.includes('raises real emissions')")
        page.check("input[name=preset][value=sunny]")
        page.wait_for_function("document.getElementById('verdict').innerText.includes('overstates its benefit')")
        self.assertEqual(self.problems, [])

    def test_invalid_job_shows_an_error_and_recovers(self):
        page = self.open()
        field = page.locator(".job[data-i='1'] input[data-k='window']")
        field.fill("2")
        page.wait_for_selector("#errors.show")
        self.assertIn("window", page.inner_text("#errors"))
        field.fill("14")
        page.wait_for_selector("#errors:not(.show)", state="attached")
        self.assertEqual(self.problems, [])

    def test_weather_years_and_one_run(self):
        page = self.open()
        page.click("#tab-years")
        page.wait_for_selector("#yearsChart svg")
        self.assertEqual(page.locator("#yearsTable tbody tr").count(), 5)
        self.assertIn("of 10", page.inner_text("#yearsTable"))
        page.click("#tab-run")
        self.assertEqual(page.locator("#runTable tbody tr").count(), 6)
        page.select_option("#runJob", "0")
        self.assertIn("no slack", page.inner_text("#runHint"))
        page.click("#tab-curves")
        page.wait_for_selector("#curveWind svg")
        self.assertEqual(self.problems, [])

    def test_save_and_load(self):
        page = self.open()
        with page.expect_download() as dl:
            page.click("#saveCsv")
        path = dl.value.path()
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(jobs_csv.parse_jobs(text), model.DEFAULT_JOBS)
        page.set_input_files("#loadCsv", files=[{"name": "two.csv", "mimeType": "text/csv", "buffer": (
            "name,mw,hours,every_days,first_day,release_hour,window,pausable\n"
            "A,4,6,7,0,9,48,yes\nB,1,2,1,0,20,10,no\n").encode()}])
        page.wait_for_function("document.querySelectorAll('.job').length === 2")
        self.assertIn("Loaded 2 jobs", page.inner_text("#fileMsg"))
        page.set_input_files("#loadCsv", files=[{"name": "bad.csv", "mimeType": "text/csv", "buffer": b"name,mw\nA,4\n"}])
        page.wait_for_function("document.getElementById('fileMsg').innerText.includes('Missing column')")
        with page.expect_download() as dl:
            page.click("#saveSettings")
        with open(dl.value.path(), encoding="utf-8") as fh:
            settings = fh.read()
        page.check("input[name=preset][value=coal]")
        page.set_input_files("#loadSettings", files=[{"name": "s.json", "mimeType": "application/json", "buffer": settings.encode()}])
        page.wait_for_function("document.getElementById('fileMsg').innerText.includes('Loaded settings')")
        self.assertTrue(page.is_checked("input[name=preset][value=windy]"))
        self.assertEqual(page.locator(".job").count(), 2)
        self.assertEqual(self.problems, [])

    def test_invalid_jobs_do_not_break_other_controls(self):
        # Regression: with a job removed and another invalid, moving the week or
        # changing the highlighted scheduler used to read jobs that no longer existed.
        page = self.open()
        page.click("button[data-remove='5']")
        page.locator(".job[data-i='1'] input[data-k='window']").fill("1")
        page.wait_for_selector("#errors.show")
        page.fill("#week", "30")
        page.select_option("#focus", "spare")
        page.click("#tab-run")
        page.select_option("#runJob", "4")
        self.assertEqual(self.problems, [])
        self.assertIn("stale", page.get_attribute("#results", "class"))

    def test_bad_settings_files_are_refused(self):
        page = self.open()
        cases = [
            ("not json", "not valid JSON"),
            ('{"app": "other"}', "not a Clean hours settings file"),
            ('{"app": "clean-hours", "slack": 1.1}', "multiple of 0.25"),
            ('{"app": "clean-hours", "preset": "toString"}', "unknown grid"),
            ('{"app": "clean-hours", "jobs": [null]}', "not a job"),
        ]
        for text, expect in cases:
            page.set_input_files("#loadSettings", files=[{"name": "s.json", "mimeType": "application/json", "buffer": text.encode()}])
            page.wait_for_function("t => document.getElementById('fileMsg').innerText.includes(t)", arg=expect)
        self.assertEqual(self.problems, [])

    def test_fits_a_phone_screen(self):
        for width in (390, 320):
            page = self.open(width, 844)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_tabs_show_one_chart_at_a_time_at_full_width(self):
        page = self.open()
        page.focus("#tab-week")
        for key in ("run", "mix", "curves", "years", "week"):
            page.keyboard.press("ArrowRight")
            self.assertEqual(page.evaluate("document.activeElement.id"), "tab-" + key)
            self.assertEqual(page.evaluate("[...document.querySelectorAll('[role=tabpanel]')].filter(p => !p.hidden).map(p => p.id)"), ["p-" + key])
            page.wait_for_selector("#p-%s .chart svg" % key)
            self.assertLessEqual(page.evaluate("k => { const p = document.getElementById('p-' + k); return p.scrollWidth - p.clientWidth; }", key), 0)
        self.assertEqual(self.problems, [])

    def test_phone_folds_the_jobs_and_keeps_controls_big_enough_to_press(self):
        page = self.open(390, 844)
        self.assertEqual(page.locator(".job[open]").count(), 0)
        self.assertFalse(page.is_visible("#windScale"))
        page.click(".job[data-i='1'] summary")
        page.fill(".job[data-i='1'] input[data-k='mw']", "3")
        self.assertIn("3 MW for 4 h", page.inner_text(".job[data-i='1'] summary"))
        page.click("#dials > summary")
        page.click("#addJob")
        self.assertTrue(page.is_visible(".job[data-i='6'] input[data-k='name']"))
        small = page.evaluate("""() => [...document.querySelectorAll('button, select, summary, label.button, .preset, input[type=number], input[type=text], input[type=range]')]
            .filter(e => e.getClientRects().length && e.getBoundingClientRect().height < 43.5).map(e => e.outerHTML.slice(0, 80))""")
        self.assertEqual(small, [])
        self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390)
        self.assertEqual(self.problems, [])

    def test_the_clock_runs_from_morning_to_midnight(self):
        page = self.open()
        self.assertEqual(page.inner_text("#clock"), "06:00")
        page.evaluate("window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' })")
        page.wait_for_function("document.getElementById('clock').textContent === '00:00'")

    def test_extreme_settings_stay_responsive(self):
        page = self.open()
        for sel, value in [("#windScale", "3"), ("#solarScale", "3"), ("#slack", "3"), ("#forecastError", "3")]:
            page.fill(sel, value)
        page.wait_for_function("document.querySelector('#slackOut').textContent.startsWith('3')")
        # The heaviest legal job: 336 hours in one block, every day, with a four-week window.
        page.locator(".job[data-i='0'] input[data-k='window']").fill("672")
        page.locator(".job[data-i='0'] input[data-k='hours']").fill("336")
        start = page.evaluate("performance.now()")
        page.wait_for_function("document.getElementById('verdict').innerText.length > 0 && !document.getElementById('errors').classList.contains('show')")
        page.wait_for_timeout(300)
        elapsed = page.evaluate("performance.now()") - start
        self.assertLess(elapsed, 8000)
        self.assertEqual(page.locator("#tiles .tile").count(), 4)
        self.assertEqual(self.problems, [])


if __name__ == "__main__":
    unittest.main()
