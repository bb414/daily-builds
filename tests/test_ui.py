"""Drives the browser app in headless Chromium: no errors, no network, the
main interactions work, every control has a name, and nothing is wider than
a phone screen. Skipped when Playwright is not installed."""

import json
import os
import sys
import tempfile
import unittest
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from whatwouldittake import cli, model as M  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
URL = "file://" + os.path.join(ROOT, "app", "index.html")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

UNNAMED_CONTROLS = """
() => Array.from(document.querySelectorAll('input, select, button, textarea')).filter(e => {
  if (e.closest('[hidden]')) return false;
  const label = e.labels && e.labels.length ? e.labels[0].textContent.trim() : '';
  return !(label || e.getAttribute('aria-label') || (e.tagName === 'BUTTON' && e.textContent.trim()));
}).map(e => e.outerHTML.slice(0, 80))
"""


@unittest.skipIf(sync_playwright is None, "Playwright for Python is not installed")
class UiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280):
        page = self.browser.new_page(viewport={"width": width, "height": 900})
        self.errors = []
        self.requests = []
        page.on("console", lambda m: self.errors.append(m.text) if m.type in ("error", "warning") else None)
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.on("request", lambda r: self.requests.append(r.url) if not r.url.startswith("file:") else None)
        page.goto(URL)
        page.wait_for_selector("#plans .plan")
        return page

    def tearDown(self):
        self.assertEqual(self.errors, [], "console errors")
        self.assertEqual(self.requests, [], "network requests")

    def test_route_flips_the_decision(self):
        page = self.open()
        self.assertIn("Not shortlisted", page.inner_text("#decision"))
        page.click("#plans .plan button")
        page.wait_for_function("document.querySelector('#decision .verdict').textContent === 'Shortlisted'")
        self.assertNotIn("Not shortlisted", page.inner_text("#decision"))
        self.assertIn("nothing to change", page.inner_text("#plans"))
        page.close()

    def test_presets_and_inputs(self):
        page = self.open()
        self.assertEqual(page.locator("#preset option").count(), 8)
        page.select_option("#preset", label="No route within a year")
        self.assertIn("No route within these limits", page.inner_text("#plans"))
        page.select_option("#preset", label="Near miss")
        page.fill("#f-test", "95")
        page.press("#f-test", "Enter")
        page.locator("#f-test").blur()
        page.wait_for_function("document.querySelector('#decision .verdict').textContent === 'Shortlisted'")
        self.assertEqual(page.input_value("#preset"), "")
        page.fill("#f-test", "-40")
        page.locator("#f-test").blur()
        self.assertEqual(page.input_value("#f-test"), "0")
        page.fill("#f-experience", "")
        page.locator("#f-experience").blur()
        self.assertEqual(page.input_value("#f-experience"), "7")
        page.fill("#cap-1", "")
        page.locator("#cap-1").blur()
        self.assertEqual(page.input_value("#cap-1"), "12")
        page.fill("#cap-1", "500")
        page.locator("#cap-1").blur()
        self.assertEqual(page.input_value("#cap-1"), "36")
        page.close()

    def test_rules_change_the_routes(self):
        page = self.open()
        before = page.inner_text("#plans")
        page.uncheck("#act-0")
        after = page.inner_text("#plans")
        self.assertNotEqual(before, after)
        self.assertNotIn("Test score:", after)
        page.close()

    def test_tabs_and_keyboard(self):
        page = self.open()
        page.focus("#tab-applicant")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.get_attribute("#tab-cohort", "aria-selected"), "true")
        self.assertFalse(page.is_hidden("#panel-cohort"))
        self.assertTrue(page.is_hidden("#panel-applicant"))
        self.assertEqual(page.locator("#kpis .kpi").count(), 4)
        self.assertEqual(page.locator("#hist svg rect").count(), 14)
        page.keyboard.press("ArrowRight")
        self.assertFalse(page.is_hidden("#panel-hold"))
        page.keyboard.press("End")
        self.assertFalse(page.is_hidden("#panel-about"))
        page.close()

    def test_hold_tab_and_route_checks(self):
        page = self.open()
        cards = page.locator("#plans .plan .hold")
        self.assertGreater(cards.count(), 0)
        self.assertRegex(cards.first.inner_text(), "^(Still works|Breaks) after next year")
        page.click("#tab-hold")
        self.assertEqual(page.locator("#holdTable tbody tr").count(), 7)
        before = page.inner_text("#holdTable")
        page.click("#retrainNext")
        self.assertEqual(page.inner_text("#retrainOut"), "2")
        self.assertNotEqual(before, page.inner_text("#holdTable"))
        page.fill("#points", "4")
        page.dispatch_event("#points", "change")
        self.assertIn("+4 test points", page.inner_text("#pointsOut"))
        page.click("#tab-applicant")
        page.select_option("#margin", "0.3")
        self.assertIn("aim for 0.8", page.inner_text("#margin"))
        page.close()

    def test_notice_and_copy(self):
        page = self.open()
        text = page.inner_text("#notice")
        self.assertIn("Outcome: not shortlisted", text)
        self.assertIn("Route A: an aptitude test score of 66 instead of 64.", text)
        page.click("#copyNotice")
        page.wait_for_function("document.getElementById('noticeMsg').textContent !== ''", timeout=3000)
        self.assertRegex(page.inner_text("#noticeMsg"), "Copied|Could not copy")
        page.close()

    def test_notice_matches_python_word_for_word(self):
        world = cli.World()
        settings = M.default_settings()
        nxt = M.next_model(0, 1)
        page = self.open()
        for preset in M.PRESETS:
            page.select_option("#preset", label=preset["name"])
            score, sh, res = cli.explain_one(world, preset["x"], settings)
            expected = cli.notice_text(preset["x"], score, sh, res, settings, 0, nxt)
            self.assertEqual(page.inner_text("#notice").strip(), expected, preset["name"])
        page.close()

    def test_setup_download_load_and_link(self):
        page = self.open()
        page.uncheck("#act-0")
        with page.expect_download() as info:
            page.click("#saveSetup")
        saved = json.loads(open(info.value.path(), encoding="utf-8").read())
        self.assertEqual(saved["tool"], "what-would-it-take")
        self.assertFalse(saved["rules"]["test"]["canChange"])
        saved["applicant"]["test"] = 90
        saved["rules"]["experience"]["weight"] = 2.5
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "good.json")
            with open(good, "w", encoding="utf-8") as fh:
                json.dump(saved, fh)
            page.set_input_files("#loadSetup", good)
            page.wait_for_function("document.getElementById('setupMsg').textContent.startsWith('Loaded')")
            self.assertEqual(page.input_value("#f-test"), "90")
            self.assertEqual(page.input_value("#w-1"), "2.5")
            self.assertFalse(page.is_checked("#act-0"))
            bad = os.path.join(d, "bad.json")
            with open(bad, "w", encoding="utf-8") as fh:
                fh.write('{"applicant": {"gap": 99}}')
            page.set_input_files("#loadSetup", bad)
            page.wait_for_function("document.getElementById('setupMsg').textContent.startsWith('Could not')")
            self.assertIn("applicant.gap", page.inner_text("#setupMsg"))
            self.assertEqual(page.input_value("#f-test"), "90")
        page.close()
        link = {"applicant": {"test": 47, "experience": 24, "projects": 3, "certs": 0, "degree": 3, "gap": 0},
                "margin": 0.1, "nextYear": {"points": 2, "retrain": 3}}
        page = self.browser.new_page()
        page.goto(URL + "#setup=" + quote(json.dumps(link)))
        page.wait_for_selector("#plans .plan")
        self.assertEqual(page.input_value("#f-experience"), "24")
        self.assertEqual(page.input_value("#margin"), "0.1")
        self.assertEqual(page.input_value("#preset"), "4")
        page.click("#tab-hold")
        self.assertEqual(page.inner_text("#retrainOut"), "3")
        page.goto(URL + "#setup=%7Bbroken")
        page.wait_for_function("document.getElementById('setupMsg').textContent.includes('damaged')", timeout=3000)
        page.close()

    def test_link_problem_is_said_at_the_top_and_old_links_are_dropped(self):
        page = self.open()
        page.goto(URL + "#setup=%7Bbroken")
        page.wait_for_selector("#linkMsg", state="visible")
        self.assertIn("damaged", page.inner_text("#linkMsg"))
        self.assertLess(page.locator("#linkMsg").bounding_box()["y"], 800)
        # A copied link stays in the address only while it still describes the page.
        page.click("#copyLink")
        self.assertIn("#setup=", page.url)
        page.select_option("#preset", label="Four ways in")
        self.assertNotIn("#setup=", page.url)
        # A second link pasted into the open page is kept, not dropped as an old one.
        page.click("#copyLink")
        page.goto(URL + "#setup=" + quote(json.dumps({"applicant": {"test": 47, "experience": 24, "projects": 3,
                                                                    "certs": 0, "degree": 3, "gap": 0}})))
        page.wait_for_function("document.getElementById('f-test').value === '47'")
        self.assertIn("#setup=", page.url)
        page.close()

    def test_the_answer_follows_the_form_down_the_page(self):
        for width in (390, 1280):
            page = self.open(width)
            self.assertTrue(page.is_hidden("#dock"))
            page.locator("#f-gap").scroll_into_view_if_needed()
            page.evaluate("document.getElementById('card-rules').scrollIntoView()")
            page.wait_for_selector("#dock", state="visible")
            self.assertIn("Not shortlisted", page.inner_text("#dock"))
            self.assertIn("test score 64 to 66", page.inner_text("#dock"))
            page.fill("#f-test", "95")
            page.locator("#f-test").blur()
            page.evaluate("document.getElementById('card-rules').scrollIntoView()")
            page.wait_for_function("document.getElementById('dockVerdict').textContent.startsWith('Shortlisted')")
            page.click("#dockUp")
            page.wait_for_selector("#dock", state="hidden")
            page.close()

    def test_trying_a_route_on_a_phone_shows_the_result(self):
        page = self.open(390)
        go = page.locator("#plans .plan:not([hidden]) .btn.go")
        go.evaluate("e => window.scrollTo(0, e.getBoundingClientRect().top + scrollY - 200)")
        go.click()
        page.wait_for_timeout(900)
        top = page.locator("#plans .btn.back").bounding_box()["y"]
        self.assertTrue(0 <= top < 850, top)
        page.close()

    def test_nothing_is_cut_off_or_overlaps_in_the_climb(self):
        clipped = """() => [...document.querySelectorAll('.plan:not([hidden]) .step')]
            .filter(e => e.scrollHeight > e.clientHeight + 1 || e.scrollWidth > e.clientWidth + 1).map(e => e.textContent)"""
        for width in (320, 360, 390, 768, 1280):
            page = self.open(width)
            headline = page.locator("h1").bounding_box()
            self.assertLessEqual(headline["y"] + headline["height"], page.locator("#h-plans").bounding_box()["y"] + 1, width)
            self.assertEqual(page.evaluate(clipped), [], width)
            page.select_option("#preset", label="Four ways in")
            for k in range(page.locator(".route").count()):
                page.locator(".route").nth(k).click()
                self.assertEqual(page.evaluate(clipped), [], (width, k))
            page.select_option("#preset", label="No route within a year")
            self.assertTrue(page.is_visible("#plans .btn.back"))
            page.evaluate("[0, 1].forEach(j => { const e = document.getElementById('cap-' + j); e.value = 24; "
                          "e.dispatchEvent(new Event('change')); }); [4, 5].forEach(j => document.getElementById('act-' + j).click())")
            page.wait_for_selector("#plans .climb.many")
            self.assertEqual(page.evaluate(clipped), [], width)
            page.close()

    def test_mistakes_can_be_undone(self):
        page = self.open()
        page.fill("#f-projects", "999")
        page.locator("#f-projects").blur()
        self.assertIn("outside 0 to 6", page.inner_text("#f-projects-limit"))
        page.fill("#f-test", "58")
        page.locator("#f-test").blur()
        self.assertTrue(page.is_hidden("#f-projects-limit"))
        # An example does not lose the applicant set by hand.
        page.select_option("#preset", label="Four ways in")
        page.select_option("#preset", label="Custom applicant")
        self.assertEqual((page.input_value("#f-test"), page.input_value("#f-projects")), ("58", "6"))
        # The rules have a way back, shown only once they differ.
        self.assertTrue(page.is_hidden("#resetRules"))
        page.uncheck("#act-0")
        page.select_option("#margin", "0.1")
        page.click("#tab-cohort")
        self.assertIn("rules you changed", page.inner_text("#cohortRules"))
        page.click("#tab-applicant")
        page.click("#resetRules")
        self.assertTrue(page.is_checked("#act-0"))
        self.assertEqual(page.input_value("#margin"), "0")
        self.assertTrue(page.is_hidden("#resetRules"))
        page.close()

    def test_explanation_gap_card(self):
        page = self.open()
        page.click("#tab-cohort")
        self.assertEqual(page.locator("#gapKpis .kpi").count(), 2)
        self.assertGreater(page.locator("#gapMatrix tbody tr").count(), 3)
        page.close()

    def test_every_control_has_a_name(self):
        page = self.open()
        for tab in ("#tab-applicant", "#tab-cohort", "#tab-hold", "#tab-about"):
            page.click(tab)
            self.assertEqual(page.evaluate(UNNAMED_CONTROLS), [], tab)
        page.close()

    def test_phone_width_has_no_sideways_scroll(self):
        page = self.open(390)
        for tab in ("#tab-applicant", "#tab-cohort", "#tab-hold", "#tab-about"):
            page.click(tab)
            page.wait_for_timeout(50)
            width = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(width, 390, tab)
        page.close()


if __name__ == "__main__":
    unittest.main()
