"""Drives the finished app in a real browser: the whole job, awkward files,
a frame, a phone-sized screen, the keyboard, and a check that nothing is sent.

    python3 -m pytest tests/test_app.py -q      (needs Playwright and Chromium)
"""
import csv
import email
import email.policy
import io
import json
import pathlib
import unittest
import zipfile

import pypdf
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "app" / "index.html").as_uri()
SAMPLES = ROOT / "samples"


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=800, motion="reduce", **kw):
        self.problems, self.requests = [], []
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion, **kw)
        page = ctx.new_page()
        page.on("pageerror", lambda e: self.problems.append(str(e)))
        page.on("console", lambda m: self.problems.append(m.text) if m.type in ("error", "warning") else None)
        page.on("request", lambda r: self.requests.append(r.url) if r.url.startswith("http") else None)
        self.addCleanup(ctx.close)
        page.goto(APP)
        page.wait_for_function("document.body.dataset.ready === 'true'")
        return page

    def bring(self, page, *files):
        page.set_input_files("#pick-any", [str(f) if isinstance(f, pathlib.Path) else f for f in files])
        page.wait_for_timeout(900)

    def make(self, page):
        with page.expect_download(timeout=60000) as d:
            page.click("#make-btn")
        page.wait_for_selector(".done")
        z = zipfile.ZipFile(d.value.path())
        self.assertIsNone(z.testzip())
        return z

    def assert_quiet(self):
        self.assertEqual(self.problems, [])
        self.assertEqual(self.requests, [])

    def test_sample_from_start_to_zip(self):
        page = self.open()
        self.assertIn("40 certificates", page.inner_text("#lede-result"))
        z = self.make(page)
        names = z.namelist()
        self.assertEqual(sum(n.startswith("certificates/") for n in names), 40)
        self.assertEqual(sum(n.startswith("results letters/") for n in names), 40)
        self.assertEqual(sum(n.endswith(".eml") for n in names), 39)
        everyone = pypdf.PdfReader(io.BytesIO(z.read("Everyone - certificates.pdf")))
        self.assertEqual(len(everyone.pages), 40)
        self.assertIn("Tereza Dvořáková", everyone.pages[1].extract_text())
        msg = email.message_from_bytes(z.read("Email drafts/Tereza Dvořáková.eml"), policy=email.policy.default)
        self.assertEqual(msg["subject"], "Your Winter Case Cup certificate, Tereza")
        self.assertEqual([a.get_filename() for a in msg.iter_attachments()],
                         ["Tereza Dvořáková - certificate.pdf", "Tereza Dvořáková - results letter.docx"])
        log = list(csv.reader(io.StringIO(z.read("Merge log.csv").decode("utf-8-sig"))))
        self.assertEqual(sum(r[3] == "left out" for r in log), 2)
        self.assert_quiet()

    def test_own_files_with_a_form_and_grouped_rows(self):
        page = self.open()
        self.bring(page, SAMPLES / "awkward" / "certificate-with-form-fields.pdf", SAMPLES / "awkward" / "case-cup-results-with-title-rows.xlsx")
        z = self.make(page)
        one = next(n for n in z.namelist() if n.endswith("Kit Lam - certificate with form fields.pdf") or "Łukasz" in n and n.endswith(".pdf"))
        text = pypdf.PdfReader(io.BytesIO(z.read(one))).pages[0].extract_text()
        self.assertIn("Łukasz Wiśniewski" if "Łukasz" in one else "Kit Lam", text)
        page = self.open()
        self.bring(page, SAMPLES / "more" / "rugby-subs-owed.csv", SAMPLES / "more" / "subs-reminder.docx")
        self.assertIn("5 ready", page.inner_text("#tb-status"))
        self.assertIn("£193.00", page.inner_text("#proof") if "Jo Harcastle" in page.inner_text(".proof-bar .who") else self.proof_of(page, "Jo Harcastle"))
        self.assert_quiet()

    def proof_of(self, page, name):
        value = page.evaluate("(n) => [...document.querySelectorAll('#proof-person option')].find((o) => o.textContent.includes(n)).value", name)
        page.select_option("#proof-person", value)
        return page.inner_text("#proof")

    def test_files_it_cannot_use_are_explained_and_change_nothing(self):
        page = self.open()
        self.bring(page, {"name": "photo.png", "mimeType": "image/png", "buffer": b"\x89PNG"}, {"name": "old.doc", "mimeType": "", "buffer": b"\xd0\xcf"},
                   {"name": "broken.pdf", "mimeType": "", "buffer": b"%PDF-1.4 nonsense"}, {"name": "empty.csv", "mimeType": "", "buffer": b""})
        said = page.inner_text(".intake-errors")
        for words in ("photo.png is not a list", "old.doc is an older Word document", "broken.pdf could not be read", "empty.csv is empty"):
            self.assertIn(words, said)
        self.assertIn("40 ready", page.inner_text("#tb-status"))
        self.bring(page, SAMPLES / "awkward" / "results-letter-cut-short.docx", SAMPLES / "winter-case-cup-signups.csv")
        self.assertIn("cut short or damaged", page.inner_text("#board-sheet"))

    def test_changing_a_join_a_cell_and_who_is_in(self):
        page = self.open()
        page.select_option("#joins .join:nth-of-type(2) select >> nth=0", "fixed:")
        page.fill(".fixed-input", "Everyone United")
        page.press(".fixed-input", "Enter")
        self.assertIn("Everyone United", page.inner_text("#proof"))
        page.click("tr[data-id='1'] td.who .cell")
        page.fill(".cell-input", "Priya R. Raman")
        page.press(".cell-input", "Enter")
        self.assertIn("Priya R. Raman", page.inner_text("tr[data-id='1']"))
        page.uncheck("tr[data-id='2'] input")
        self.assertIn("39 ready", page.inner_text("#tb-status"))
        self.assert_quiet()

    def test_text_boxes_move_by_keyboard_and_pointer(self):
        page = self.open()
        left = "parseFloat(document.querySelector('.box[data-id=team]').style.left)"
        before = page.evaluate(left)
        page.focus(".box[data-id=team]")
        for _ in range(3):
            page.keyboard.press("Shift+ArrowRight")
        self.assertAlmostEqual(page.evaluate(left) - before, 30 / 841.89 * 100, places=2)
        page.click("text=Add a text box")
        box = page.locator(".page-pdf").first.bounding_box()
        page.mouse.click(box["x"] + 200, box["y"] + 60)
        self.assertEqual(page.locator("#board-sheet .box").count(), 5)
        page.locator("#box-text").press_sequentially("Hall {{Year", delay=20)
        page.wait_for_timeout(500)          # a pause for thought must not lose the cursor
        page.keyboard.type(" of study}}")
        page.wait_for_timeout(400)
        self.assertIn("Year of study", page.inner_text("#joins"))
        page.locator("#box-size").fill("")
        page.locator("#box-size").press_sequentially("24", delay=350)
        page.wait_for_timeout(400)
        self.assertEqual(page.input_value("#box-size"), "24")
        page.focus(".box.selected")
        page.keyboard.press("Delete")
        self.assertEqual(page.locator("#board-sheet .box").count(), 4)
        self.assert_quiet()

    def test_project_file_brings_everything_back(self):
        page = self.open()
        page.select_option("#joins .join:nth-of-type(2) select >> nth=0", "fixed:")
        page.fill(".fixed-input", "Everyone United")
        page.press(".fixed-input", "Enter")
        page.locator(".out-opt", has_text="A project file").locator("input").check()
        z = self.make(page)
        name = next(n for n in z.namelist() if n.endswith("project.json"))
        self.assertEqual(json.loads(z.read(name))["app"], "your-name-here")
        page = self.open()
        self.bring(page, {"name": "again.json", "mimeType": "application/json", "buffer": z.read(name)})
        self.assertEqual(page.locator(".drawing:not(.add-drawing)").count(), 3)
        self.assertIn("Everyone United", page.inner_text("#proof"))
        self.assert_quiet()

    def test_email_sends_each_person_their_own_existing_file(self):
        page = self.open()
        page.click(".drawing.email")
        page.locator(".own-files input").first.set_input_files([
            {"name": "Priya Raman photo.jpg", "mimeType": "image/jpeg", "buffer": b"jpegbytes"}, {"name": "random.jpg", "mimeType": "image/jpeg", "buffer": b"x"}])
        page.wait_for_timeout(500)
        self.assertIn("random.jpg fits nobody", page.inner_text(".own-files"))
        z = self.make(page)
        msg = email.message_from_bytes(z.read("Email drafts/Priya Raman.eml"), policy=email.policy.default)
        self.assertIn("Priya Raman photo.jpg", [a.get_filename() for a in msg.iter_attachments()])
        other = email.message_from_bytes(z.read("Email drafts/Will Chen.eml"), policy=email.policy.default)
        self.assertEqual(len(list(other.iter_attachments())), 2)

    def test_the_sample_never_mixes_with_your_own_files(self):
        page = self.open()
        self.bring(page, {"name": "club.csv", "mimeType": "text/csv", "buffer": b"Name,Email\nAnn Lee,ann@x.example\nBob Ray,bob@x.example"})
        self.assertIn("Now your letter", page.inner_text("#a1"))
        self.assertIn("Next: your letter", page.inner_text("#tb-status"))
        self.bring(page, {"name": "welcome.txt", "mimeType": "text/plain", "buffer": b"Subject: Welcome, {{First name}}\n\nHi {{First name}}"})
        z = self.make(page)
        self.assertEqual(sorted(n for n in z.namelist() if n.endswith(".eml")), ["Email drafts/Ann Lee.eml", "Email drafts/Bob Ray.eml"])
        self.assertIn("Subject: Welcome, Ann", z.read("Email drafts/Ann Lee.eml").decode())
        self.assertNotIn("Case Cup", z.read("Email drafts/Ann Lee.eml").decode())
        self.assert_quiet()

    def test_gaps_stop_the_main_button_and_are_said_again_at_the_end(self):
        page = self.open()
        self.bring(page, {"name": "club.csv", "mimeType": "text/csv", "buffer": b"Name,Email\nAnn Lee,ann@x.example"},
                   {"name": "t.txt", "mimeType": "text/plain", "buffer": b"Subject: Hi\n\nYour locker is {{Locker code}}."})
        self.assertIn("1 gap to fill", page.inner_text("#tb-status"))
        page.click("text=Fill the gap first")
        self.assertEqual(page.evaluate("document.activeElement.getAttribute('aria-label')"), "Column for Locker code")
        self.make(page)
        self.assertIn("Locker code", page.inner_text(".done .error-box"))
        page.select_option("#joins .join select >> nth=0", "fixed:")
        page.keyboard.type("B12")
        page.keyboard.press("Enter")
        self.assertIn("Your locker is B12.", page.inner_text("#proof"))
        self.assertIn("changed since", page.inner_text("#done"))
        self.assert_quiet()

    def test_words_in_a_file_cannot_run_as_code(self):
        page = self.open()
        evil = '<img src=x onerror="window.hit=1">'
        z = json.dumps({"app": "your-name-here", "version": 1, "list": None, "templates": []})
        self.bring(page, {"name": "p.json", "mimeType": "application/json", "buffer": z.encode()})
        self.bring(page, SAMPLES / "certificate.pdf")
        self.bring(page, {"name": "l.csv", "mimeType": "text/csv", "buffer": ('Name,"' + evil.replace('"', '""') + '"\n"' + evil.replace('"', '""') + ' Lee",x').encode()})
        page.click(".box")
        page.fill("#box-text", evil + "{{Name}}")
        page.wait_for_timeout(600)
        self.assertIsNone(page.evaluate("window.hit || null"))

    def test_works_inside_a_frame(self):
        page = self.browser.new_page(viewport={"width": 1000, "height": 700})
        self.addCleanup(page.close)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        host = ROOT / "tests" / "_frame.html"
        host.write_text(f'<iframe src="{APP}" style="width:100%;height:660px"></iframe>', encoding="utf-8")
        self.addCleanup(host.unlink)
        page.goto(host.as_uri())
        frame = page.frame_locator("iframe")
        frame.locator("body[data-ready=true]").wait_for(timeout=15000)
        frame.locator("#pick-any").set_input_files([str(SAMPLES / "more" / "name-badge.pptx"), str(SAMPLES / "winter-case-cup-signups.csv")])
        with page.expect_download(timeout=60000) as d:
            frame.locator("#make-btn").click()
        self.assertTrue(d.value.suggested_filename.endswith(".zip"))
        self.assertEqual(errors, [])

    def test_fits_a_phone_and_every_control_has_a_name(self):
        for width in (390, 1280):
            page = self.open(width, 844)
            for i in range(page.locator(".drawings [role=listitem]").count()):
                page.locator(".drawings [role=listitem]").nth(i).click()
                page.wait_for_timeout(200)
                self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), width)
                nameless = page.evaluate("""() => [...document.querySelectorAll('input:not([type=file]), select, textarea, button, a')]
                  .filter((n) => !(n.getAttribute('aria-label') || (n.labels && n.labels.length) || n.textContent.trim() && !['SELECT', 'TEXTAREA'].includes(n.tagName))).map((n) => n.outerHTML.slice(0, 90))""")
                self.assertEqual(nameless, [])
        self.assert_quiet()

    def test_nothing_stays_hidden_with_motion_on(self):
        page = self.open(motion="no-preference")
        for sheet in ("a1", "a2", "a3", "a4"):
            page.evaluate("(id) => document.getElementById(id).scrollIntoView({ behavior: 'instant' })", sheet)
            page.wait_for_timeout(700)
        self.assertEqual(page.locator(".sheet.pre").count(), 0)
        self.assertEqual(page.inner_text("#riffle"), "«First name»")
        self.assert_quiet()

    def test_a_long_list_stays_responsive(self):
        page = self.open()
        rows = "\n".join(f"Person{i} Surname{i},p{i}@x.example,Team {i % 9}" for i in range(3000))
        page.set_input_files("#pick-any", {"name": "big.csv", "mimeType": "text/csv", "buffer": ("Full name,Email,Team name\n" + rows).encode()})
        page.locator("#a1 .next-step").wait_for(timeout=8000)
        page.click("text=Write an email")
        page.locator("#tb-status", has_text="3000 ready").wait_for(timeout=8000)
        page.fill("#em-subject", "Hello {{Full name}}")
        page.wait_for_timeout(900)
        ms = page.evaluate("() => { const t = performance.now(); document.querySelector('.schedule td.inc input').click(); return performance.now() - t; }")
        self.assertLess(ms, 900)

    def test_the_page_reads_without_javascript(self):
        ctx = self.browser.new_context(java_script_enabled=False)
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        page.goto(APP)
        self.assertIn("Write the letter once", page.inner_text("main"))
        self.assertIn("needs JavaScript", page.inner_text("main"))


if __name__ == "__main__":
    unittest.main()
