"""Drive the browser app in headless Chromium: views, uploads, edits, downloads, frames, phone width.

    python -m unittest tests.test_app

Skipped when Playwright for Python is not installed.
"""

import json
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app", "index.html")
DATA = os.path.join(ROOT, "data")

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "Playwright for Python is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, url=None):
        ctx = self.browser.new_context(viewport={"width": width, "height": 900}, accept_downloads=True)
        page = ctx.new_page()
        errors, requests = [], []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("request", lambda r: requests.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url or "file://" + APP)
        page.wait_for_timeout(300)
        self.addCleanup(ctx.close)
        return page, errors, requests

    def download(self, page, selector):
        with page.expect_download() as info:
            page.click(selector)
        path = info.value.path()
        with open(path, "rb") as f:
            raw = f.read()
        if info.value.suggested_filename.endswith(".csv"):
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), "CSV downloads carry a byte order mark for Excel")
        return info.value.suggested_filename, raw.decode("utf-8-sig")

    def test_opens_on_the_worked_sample_without_errors_or_requests(self):
        page, errors, requests = self.open()
        figures = page.inner_text("#figures")
        self.assertIn("18", figures)
        self.assertIn("Juniper", figures)
        self.assertIn("Kestrel Partners went through only once tough and lenient judges were allowed for", figures)
        self.assertTrue(page.is_visible("#view-results"))
        self.assertIn("tie at the cut", page.inner_text("#results-verdict").lower())
        self.assertIn("Decided with 1 heat sheet missing", page.inner_text("#results-verdict"))
        for view in ["signups", "draw", "scores", "results", "papers", "how"]:
            page.click("#tab-" + view)
            self.assertTrue(page.is_visible("#view-" + view), view)
        self.assertEqual(errors, [])
        self.assertEqual(requests, [])

    def test_keyboard_moves_between_tabs(self):
        page, errors, _ = self.open()
        page.focus("#tab-results")
        page.keyboard.press("ArrowRight")
        self.assertEqual(page.get_attribute("#tab-papers", "aria-selected"), "true")
        page.keyboard.press("Home")
        self.assertEqual(page.get_attribute("#tab-signups", "aria-selected"), "true")
        self.assertEqual(errors, [])

    def test_own_files_from_upload_to_draw(self):
        page, errors, _ = self.open()
        page.click("#hero-own")
        self.assertTrue(page.is_visible("#view-signups"))
        self.assertIn("0", page.inner_text("#figures"))
        page.set_input_files("#file-teams", os.path.join(DATA, "messy-teams-export.csv"))
        page.wait_for_timeout(200)
        report = page.inner_text("#report-teams")
        self.assertIn("Read 6 teams (one row per person)", report)
        self.assertIn("no team name", report)
        page.set_input_files("#file-judges", os.path.join(DATA, "winter-case-challenge-judges.csv"))
        page.wait_for_timeout(200)
        page.click("#tab-draw")
        self.assertGreaterEqual(page.locator("#order-of-play .slot:not(.empty)").count(), 6)
        self.assertIn("No judge hears a team they have a conflict with", page.inner_text("#draw-checks"))
        self.assertEqual(errors, [])

    def test_choosing_the_team_column_by_hand(self):
        page, errors, _ = self.open()
        page.click("#hero-own")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "crews.csv")
            with open(path, "w", encoding="utf-8") as f:
                f.write("Crew,Where from,Person A,Person B\nOwls,X Uni,Ana Silva,Ben Ode\nHawks,Y Uni,Cy Ng,Di Ray\n")
            page.set_input_files("#file-teams", path)
            page.wait_for_timeout(200)
        self.assertIn("Choose the team name column", page.inner_text("#report-teams"))
        page.select_option('select[data-col="teams"][data-field="team"]', "Crew")
        page.wait_for_timeout(200)
        self.assertIn("Read 2 teams", page.inner_text("#report-teams"))
        page.select_option('select[data-col="teams"][data-field="institution"]', "Where from")
        page.wait_for_timeout(200)
        self.assertIn("X Uni", page.inner_text("#teams-table"))
        self.assertEqual(errors, [])

    def test_a_ticketing_export_with_spelling_variants(self):
        page, errors, _ = self.open()
        page.click("#hero-own")
        page.set_input_files("#file-teams", os.path.join(DATA, "ticketing-attendees-export.csv"))
        page.wait_for_timeout(200)
        report = page.inner_text("#report-teams")
        self.assertIn("Read 6 teams (one row per person)", report)
        self.assertIn("spelt differently", page.inner_text("#report-teams") + (page.click('[data-more="teams"]') or "") + page.inner_text("#report-teams"))
        self.assertNotIn("Attending", page.inner_text("#teams-table"))
        self.assertEqual(errors, [])

    def test_an_unreadable_teams_file_over_a_worked_project(self):
        page, errors, _ = self.open()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "broken.csv")
            with open(path, "wb") as f:
                f.write(b"\x00\x01 not, a, sign-up\nexport\n")
            page.set_input_files("#file-teams", path)
            page.wait_for_timeout(200)
        for view in ["draw", "scores", "results", "papers", "signups"]:
            page.click("#tab-" + view)
            page.wait_for_timeout(100)
        self.assertIn("Could not find a team name column", page.inner_text("#report-teams"))
        self.assertEqual(errors, [])

    def test_a_workbook_is_refused_with_advice(self):
        page, _, _ = self.open()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "teams.xlsx")
            with open(path, "wb") as f:
                f.write(b"PK\x03\x04 not really a workbook")
            page.set_input_files("#file-teams", path)
            page.wait_for_timeout(200)
        self.assertIn("Save or export it as CSV first", page.inner_text("#report-teams"))

    def test_swapping_two_teams_rechecks_the_draw(self):
        page, errors, _ = self.open()
        page.click("#tab-draw")
        first = page.locator('[data-cell="0,0"] .t-name').inner_text()
        second = page.locator('[data-cell="1,1"] .t-name').inner_text()
        page.click('[data-cell="0,0"]')
        page.click('[data-cell="1,1"]')
        page.wait_for_timeout(100)
        self.assertEqual(page.locator('[data-cell="0,0"] .t-name').inner_text(), second)
        self.assertEqual(page.locator('[data-cell="1,1"] .t-name').inner_text(), first)
        self.assertIn("Swapped", page.inner_text("#toast"))
        self.assertEqual(errors, [])

    def test_downloads_and_project_round_trip(self):
        page, errors, _ = self.open()
        page.click("#tab-papers")
        name, text = self.download(page, '[data-dl="oop"]')
        self.assertTrue(name.endswith("order-of-play.csv"))
        self.assertTrue(text.startswith("Round,Start,End,Room,Team,Institution,Panel"))
        self.assertEqual(text.count("\nHeats,"), 18)
        name, ics = self.download(page, '[data-dl="ics-all"]')
        self.assertTrue(ics.startswith("BEGIN:VCALENDAR"))
        name, merge = self.download(page, '[data-dl="merge-feedback"]')
        self.assertIn("Feedback for Juniper", merge)
        name, project = self.download(page, "#save-project")
        saved = json.loads(project)
        self.assertEqual(saved["app"], "fair-hearing")
        # change something, then reopen the saved file and get the sample back
        page.click("#new-project")
        page.wait_for_timeout(100)
        self.assertNotIn("Juniper", page.inner_text("#figures"))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "saved.fairhearing.json")
            with open(path, "w", encoding="utf-8") as f:
                f.write(project)
            page.set_input_files("#open-project", path)
            page.wait_for_timeout(300)
        self.assertIn("Juniper", page.inner_text("#figures"))
        self.assertEqual(errors, [])

    def test_on_the_day_changes_mend_the_draw(self):
        page, errors, _ = self.open()
        page.click("#tab-draw")
        page.select_option("#day-team-sel", "t-tidewater")
        page.click("#day-team button[type=submit]")
        page.wait_for_timeout(150)
        self.assertIn("Tidewater has withdrawn", page.inner_text("#day-of"))
        self.assertEqual(page.locator('#order-of-play .slot:not(.empty)').count(), 17)
        page.select_option("#day-judge-sel", "j-priya-natarajan")
        page.select_option("#day-judge-what", "absent")
        page.click("#day-judge button[type=submit]")
        page.wait_for_timeout(200)
        day = page.inner_text("#day-of")
        self.assertIn("Who to tell", day)
        self.assertIn("Please join the", day)
        self.assertNotIn("Priya Natarajan", page.inner_text("#order-of-play"))
        self.assertIn("No judge hears a team they have a conflict with", page.inner_text("#draw-checks"))
        page.click("#day-undo")
        page.wait_for_timeout(150)
        self.assertIn("Priya Natarajan", page.inner_text("#order-of-play"))
        self.assertEqual(errors, [])

    def test_series_across_rounds(self):
        page, errors, _ = self.open()
        page.click("#series-sample")
        page.wait_for_timeout(300)
        out = page.inner_text("#series-out")
        self.assertIn("Fernbrook", out)
        self.assertIn("would have selected Ashdown Analysts instead of Ember", out)
        self.assertIn("Hardest round", out)
        with page.expect_download() as info:
            page.click("#series-csv")
        self.assertTrue(info.value.suggested_filename.endswith(".csv"))
        page.check("#series-include")
        page.wait_for_timeout(300)
        self.assertIn("This competition", page.inner_text("#series-out"))
        self.assertEqual(errors, [])

    def test_typing_in_a_paper_sheet(self):
        page, errors, _ = self.open()
        page.click("#tab-scores")
        page.select_option("#ts-judge", "j-tom-okonjo")
        page.select_option("#ts-team", "t-granite")
        for i, box in enumerate(page.locator("[data-mark]").all()):
            box.fill(str(6 + i % 3))
        page.fill("#ts-comment", "Typed in from the paper sheet.")
        page.click("#ts-add")
        page.wait_for_timeout(200)
        self.assertIn("Typed in", page.inner_text("#score-files"))
        self.assertNotIn("Missing: Tom Okonjo", page.inner_text("#score-checks"))
        self.assertEqual(errors, [])

    def test_changing_the_method_changes_who_goes_through(self):
        page, errors, _ = self.open()
        page.click('[data-method="raw"]')
        page.wait_for_timeout(100)
        verdict = page.inner_text("#results-verdict")
        self.assertIn("Quarry Analytics", verdict)
        self.assertEqual(errors, [])

    def test_first_screen_shows_who_won_and_what_the_fair_score_changed(self):
        page, errors, _ = self.open()
        self.assertEqual(page.inner_text("#fig-win .win-name"), "Juniper won")
        picture = page.get_attribute("#fig-board svg", "aria-label")
        self.assertIn("By plain average: Granite, Hawthorn and Co, Juniper and Quarry Analytics", picture)
        self.assertIn("By fair score: Granite, Hawthorn and Co, Juniper and Kestrel Partners", picture)
        # a link on the opening screen brings its view up, not just changes it further down the page
        page.click('#fig-strip [data-go="draw"]')
        page.wait_for_timeout(900)
        top = page.evaluate("document.querySelector('#main').getBoundingClientRect().top")
        self.assertTrue(0 <= top < 200, top)
        self.assertEqual(errors, [])

    def test_a_team_opens_and_closes_its_reasons_in_place(self):
        page, errors, _ = self.open()
        self.assertIn("Why Kestrel Partners sits here", page.inner_text("#team-detail"))
        page.focus('.standing-row[data-team="t-meridian"]')
        page.keyboard.press("Enter")
        self.assertIn("Why Meridian sits here", page.inner_text(".standing-row[data-team='t-meridian'] + .detail-row"))
        page.click('.standing-row[data-team="t-meridian"]')
        self.assertEqual(page.locator("#team-detail").count(), 0)
        self.assertEqual(errors, [])

    def test_a_missing_sheet_can_be_typed_in_from_the_checks(self):
        page, errors, _ = self.open()
        page.click("#tab-scores")
        page.click("[data-typesheet]")
        self.assertEqual(page.input_value("#ts-judge"), "j-tom-okonjo")
        self.assertEqual(page.input_value("#ts-team"), "t-granite")
        self.assertTrue(page.evaluate("document.activeElement.hasAttribute('data-mark')"))
        self.assertEqual(errors, [])

    def own_competition(self, width=1280):
        page, errors, _ = self.open(width=width)
        page.click("#hero-own")
        page.set_input_files("#file-teams", os.path.join(DATA, "winter-case-challenge-teams.csv"))
        page.set_input_files("#file-judges", os.path.join(DATA, "winter-case-challenge-judges.csv"))
        page.wait_for_timeout(300)
        return page, errors

    def test_the_wrong_file_then_the_right_one(self):
        page, errors, _ = self.open()
        page.click("#hero-own")
        page.set_input_files("#file-teams", os.path.join(DATA, "winter-case-challenge-judges.csv"))
        page.wait_for_timeout(200)
        # what went wrong comes before the column choices that mend it
        report = page.inner_text("#report-teams")
        self.assertLess(report.index("Could not find a team name column"), report.index("Choose the team name column\n"))
        self.assertTrue(page.is_hidden("#next-draw"))
        page.set_input_files("#file-teams", os.path.join(DATA, "winter-case-challenge-teams.csv"))
        page.wait_for_timeout(200)
        self.assertFalse(page.evaluate("document.querySelector('#report-teams details').open"))
        page.set_input_files("#file-judges", os.path.join(DATA, "winter-case-challenge-judges.csv"))
        page.click("#next-draw button")
        self.assertTrue(page.is_visible("#order-of-play"))
        self.assertEqual(errors, [])

    def test_undoing_a_change_on_the_day_keeps_sheets_brought_in_since(self):
        page, errors = self.own_competition()
        page.click("#tab-draw")
        page.select_option("#day-judge-sel", "j-priya-natarajan")
        page.click("#day-judge button[type=submit]")
        page.click("#tab-scores")
        self.assertNotIn("Missing:", page.inner_text("#score-checks"))
        page.set_input_files("#file-scores", os.path.join(DATA, "score-sheets", "04-marcus-feld.csv"))
        page.wait_for_timeout(200)
        self.assertIn("Missing:", page.inner_text("#score-checks"))
        page.click("#tab-results")
        self.assertRegex(page.inner_text("#results-verdict"), r"Not final yet: \d+ score sheets still missing")
        page.click("#tab-draw")
        page.click("#day-undo")
        self.assertIn("Priya Natarajan", page.inner_text("#order-of-play"))
        page.click("#tab-scores")
        self.assertIn("04-marcus-feld.csv", page.inner_text("#score-files"))
        self.assertEqual(errors, [])

    def test_a_new_room_after_a_change_on_the_day_is_explained(self):
        page, errors = self.own_competition()
        page.click("#tab-draw")
        page.select_option("#day-judge-sel", "j-priya-natarajan")
        page.click("#day-judge button[type=submit]")
        page.click("#settings-fold summary")
        page.fill("#f-rooms", "Room A, Room B, Room C, Room D")
        page.locator("#f-rooms").blur()
        page.wait_for_timeout(200)
        self.assertIn("You now list 4 rooms, but this draw uses 3", page.inner_text("#draw-checks"))
        self.assertEqual(errors, [])

    def test_typed_marks_stay_when_the_judge_is_corrected(self):
        page, errors, _ = self.open()
        page.click("#tab-scores")
        boxes = page.locator("[data-mark]")
        for box in boxes.all():
            box.fill("7")
        page.select_option("#ts-judge", "j-tom-okonjo")
        self.assertEqual([b.input_value() for b in boxes.all()], ["7"] * boxes.count())
        # and the team is the one that judge still owes a sheet for
        self.assertEqual(page.input_value("#ts-team"), "t-granite")
        self.assertEqual(errors, [])

    def test_the_messy_sample_asks_before_replacing_your_competition(self):
        page, errors = self.own_competition()
        asked = []
        page.once("dialog", lambda d: (asked.append(d.message), d.dismiss()))
        page.click("#try-messy")
        page.wait_for_timeout(200)
        self.assertEqual(len(asked), 1)
        self.assertIn("Read 18 teams", page.inner_text("#report-teams"))
        self.assertEqual(errors, [])

    def test_on_a_phone_changes_on_the_day_start_folded(self):
        page, errors = self.own_competition(width=390)
        page.click("#tab-draw")
        self.assertTrue(page.is_hidden("#day-team"))
        page.click("#day-of summary")
        page.click("#day-team button[type=submit]")
        page.wait_for_timeout(200)
        self.assertTrue(page.is_visible("#day-undo"))
        self.assertEqual(errors, [])

    def test_works_inside_a_frame(self):
        with tempfile.TemporaryDirectory() as tmp:
            host = os.path.join(tmp, "host.html")
            with open(host, "w", encoding="utf-8") as f:
                f.write('<!doctype html><title>Host</title><iframe src="file://%s" style="width:1100px;height:800px"></iframe>' % APP)
            page, errors, requests = self.open(url="file://" + host)
            frame = page.frames[1]
            frame.wait_for_selector("#figures .ticket")
            self.assertIn("Juniper", frame.inner_text("#figures"))
            frame.click("#tab-papers")
            with page.expect_download() as info:
                frame.click('[data-dl="oop"]')
            self.assertTrue(info.value.suggested_filename.endswith(".csv"))
            frame.click("#hero-own")
            frame.set_input_files("#file-teams", os.path.join(DATA, "winter-case-challenge-teams.csv"))
            frame.wait_for_timeout(200)
            self.assertIn("Read 18 teams", frame.inner_text("#report-teams"))
            self.assertEqual(errors, [])
            self.assertEqual(requests, [])

    def test_phone_width_has_no_sideways_scroll(self):
        page, errors, _ = self.open(width=390)
        for view in ["results", "signups", "draw", "scores", "papers", "how"]:
            page.click("#tab-" + view)
            page.wait_for_timeout(100)
            width = page.evaluate("document.documentElement.scrollWidth")
            self.assertLessEqual(width, 390, view)
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
