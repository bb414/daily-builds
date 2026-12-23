"""Drive the browser app in headless Chromium: the sample opens worked
through, awkward files are handled, your own PDF can be signed from start
to finish, marks can be placed by mouse and keyboard, kits save and open,
downloads are real PDFs, the copy check works, and the app runs inside a
frame and at phone width with no outside requests.

    python3 -m unittest tests/test_ui.py
"""
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = "file://" + os.path.join(ROOT, "app", "index.html")
sys.path.insert(0, os.path.join(ROOT, "tools"))

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

from pypdf import PdfReader  # noqa: E402
import make_samples  # noqa: E402


def own_pdf(path):
    """A small two-page letter of our own, not one of the bundled samples."""
    pdf = make_samples.PDF()
    pages = pdf.reserve()
    c1 = make_samples.Canvas()
    c1.text(56, 770, "Room booking form", 18, "F2")
    c1.wrap(56, 740, "Please confirm the booking of the seminar room for the society's spring case competition on 6 March 2027.")
    c2 = make_samples.Canvas()
    c2.text(56, 700, "Signed for the Society:", 11, "F2")
    c2.text(56, 660, "Signature:", 10.5)
    c2.text(118, 660, "____________________________", 10.5)
    c2.text(330, 660, "Date:", 10.5)
    c2.text(362, 660, "______________", 10.5)
    refs = [make_samples.add_page(pdf, pages, c1), make_samples.add_page(pdf, pages, c2)]
    data = make_samples.finish(pdf, pages, refs, "Room booking form", file_id="524f4f4d")
    with open(path, "wb") as f:
        f.write(data)
    return path


def joint_pdf(path):
    """A one-page letting form that two tenants and the landlord sign."""
    pdf = make_samples.PDF()
    pages = pdf.reserve()
    c = make_samples.Canvas()
    c.text(56, 770, "Garden flat letting form", 18, "F2")
    c.wrap(56, 740, "The rent is paid on the first day of each month and the garden is shared with the flat above.")
    y = 660
    for who in ("Tenant 1", "Tenant 2", "Landlord"):
        c.text(56, y, "Signed by " + who, 11, "F2")
        c.text(56, y - 32, "Signature:", 10.5)
        c.text(118, y - 32, "____________________________", 10.5)
        c.text(330, y - 32, "Date:", 10.5)
        c.text(362, y - 32, "______________", 10.5)
        y -= 110
    refs = [make_samples.add_page(pdf, pages, c)]
    with open(path, "wb") as f:
        f.write(make_samples.finish(pdf, pages, refs, "Letting form", file_id="4a4f494e"))
    return path


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


@unittest.skipIf(sync_playwright is None, "Playwright is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch()
        cls.tmp = tempfile.mkdtemp()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def open(self, width=1280, height=900, motion="reduce", url=APP):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, reduced_motion=motion, accept_downloads=True)
        page = ctx.new_page()
        page.errors, page.outside = [], []
        page.on("console", lambda m: page.errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        page.on("request", lambda r: page.outside.append(r.url) if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url)
        page.wait_for_selector("html[data-ready=yes]", timeout=60000)
        self.addCleanup(ctx.close)
        return page

    def view(self, page, name):
        page.click("#tab-" + name)
        page.wait_for_timeout(300)

    def assert_clean(self, page):
        self.assertEqual(page.errors, [])
        self.assertEqual(page.outside, [])

    def test_opens_with_the_sample_worked_through(self):
        page = self.open()
        hero = page.inner_text("#hero-detail")
        self.assertIn("all 10 places", hero)
        self.assertIn("£725", hero)
        self.assertIn("£775", hero)
        self.assertEqual(page.locator(".doc").count(), 3)
        self.assertIn("All 14 places filled", page.inner_text("[data-status=place]"))
        self.assertIn("Changed on page 1", page.inner_text("[data-status=check]"))
        for name in ("docs", "marks", "place", "save", "check"):
            self.view(page, name)
            self.assertTrue(page.is_visible("#view-" + name))
        self.assert_clean(page)

    def test_phone_width_never_scrolls_sideways(self):
        page = self.open(390, 844)
        for name in ("docs", "marks", "place", "save", "check"):
            self.view(page, name)
            page.wait_for_timeout(800)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"), 390, name)
        for sel in ("[data-act=pick-docs]", "#tab-docs", ".tool"):
            # The main button belongs to the first screen, which steps aside in the other steps.
            self.view(page, "place" if sel == ".tool" else "docs")
            box = page.locator(sel).first.bounding_box()
            self.assertGreaterEqual(box["height"], 44, sel)
        self.assert_clean(page)

    def type_signature(self, page, name="Rosa Whitfield"):
        self.view(page, "marks")
        page.fill("#k-name", name)
        page.click(".sig-block [data-mode=type]")
        page.wait_for_function("!document.querySelector('#next-go').disabled")

    def test_joint_tenants_are_asked_which_lines_are_theirs(self):
        page = self.open(390, 844)
        page.set_input_files("#file-docs", joint_pdf(os.path.join(self.tmp, "letting form.pdf")))
        page.wait_for_selector("[data-open]")
        self.type_signature(page)
        self.view(page, "place")
        self.assertIn("2 people can sign as the tenant on page 1", page.inner_text("#whose"))
        self.assertEqual(page.locator("[data-whose]").all_inner_texts(), ["Tenant 1", "Tenant 2", "Both are mine"])
        self.assertEqual(page.inner_text("#next-say"), "Which lines are yours?")
        # Saving without answering is possible, but says what is odd about the copy.
        self.view(page, "save")
        page.wait_for_selector(".checks li")
        self.assertIn("Your signature is on 2 lines on page 1", page.inner_text("#outputs"))
        self.view(page, "place")
        page.click("[data-whose='1']")
        self.assertEqual(page.locator("#stage .mark").count(), 2)
        self.assertEqual(page.inner_text("#next-say"), "All 2 filled")
        self.assertEqual([m.split(" ")[0] for m in page.locator("#page-list .st").all_inner_texts()], ["Left", "Left", "Filled", "Filled", "Left", "Left"])
        # A wrong answer can be changed, and filling again keeps it.
        page.click("[data-whose=ask]")
        page.click("[data-whose='0']")
        self.assertIn("your lines are Tenant 1", page.inner_text("#whose"))
        self.view(page, "save")
        page.wait_for_selector("#outputs .out-actions [data-dl]")
        self.assertNotIn("Your signature is on 2 lines", page.inner_text("#outputs"))
        self.assert_clean(page)

    def test_saved_note_goes_when_the_copy_changes(self):
        page = self.open()
        page.set_input_files("#file-docs", own_pdf(os.path.join(self.tmp, "booking.pdf")))
        page.wait_for_selector("[data-open]")
        self.type_signature(page)
        self.view(page, "save")
        with page.expect_download():
            page.click("#save-main [data-dl]")
        self.view(page, "place")
        self.view(page, "save")
        page.wait_for_selector("#save-main [data-dl]")
        self.assertEqual(page.locator(".done-note").count(), 1)
        self.view(page, "place")
        page.locator("#stage .mark").first.focus()
        page.keyboard.press("ArrowRight")
        self.view(page, "save")
        page.wait_for_selector("#save-main [data-dl]")
        page.wait_for_timeout(300)
        self.assertEqual(page.locator(".done-note").count(), 0)
        self.assert_clean(page)

    def test_a_scan_opens_on_its_lines_and_a_locked_file_compares(self):
        page = self.open()
        locked = os.path.join(ROOT, "samples", "locked-agreement.pdf")
        page.set_input_files("#file-docs", locked)
        page.fill("[data-pw] input", "wrong")
        page.press("[data-pw] input", "Enter")
        page.wait_for_selector("text=That password did not work")
        self.assertTrue(page.evaluate("document.activeElement.closest('[data-pw]') !== null"))
        page.keyboard.type("sample")
        page.keyboard.press("Enter")
        page.wait_for_selector("[data-open]")
        self.type_signature(page, "Alex Morgan")
        self.view(page, "place")
        # Four typed marks on a page of pictures must not make it look like a different page.
        for kind in ("name", "date", "name", "date"):
            page.click("[data-tool=%s]" % kind)
            box = page.locator("#stage .page").bounding_box()
            page.mouse.click(box["x"] + box["width"] * 0.7, box["y"] + 40 + 30 * page.locator("#stage .mark").count())
            page.keyboard.press("Escape")
        self.view(page, "save")
        page.wait_for_selector("#save-main [data-dl]", timeout=60000)
        self.view(page, "check")
        page.click("[data-as=pair]")
        page.wait_for_selector("#verdict .verdict-box", timeout=60000)
        verdict = page.inner_text("#verdict")
        self.assertNotIn("Cannot compare", verdict)
        self.assertNotIn("not in your original", verdict)
        page.set_input_files("#file-docs", os.path.join(ROOT, "samples", "kit-loan-form-scan.pdf"))
        page.wait_for_function("document.querySelectorAll('[data-open]').length === 2")
        page.locator("[data-open]").nth(1).click()
        self.assertRegex(page.inner_text("#progress"), r"\d possible places on page 1")
        self.assertEqual(page.inner_text("#next-say"), "Nothing on this file yet")
        self.assert_clean(page)

    def test_awkward_files(self):
        page = self.open()
        page.click("[data-act=awkward]")
        page.wait_for_function("document.querySelectorAll('.doc').length === 7")
        page.wait_for_selector("[data-pw] input")
        offer = page.inner_text("[data-doc] >> nth=3")
        self.assertIn("certificate-based digital signature from Admissions Office", offer)
        member = page.inner_text("[data-doc] >> nth=4")
        self.assertIn("2 tick boxes left for you to decide", member)
        damaged = page.inner_text("[data-doc] >> nth=5")
        self.assertIn("cut off before the end", damaged)
        page.fill("[data-pw] input", "wrong")
        page.click("[data-pw] button")
        page.wait_for_selector("text=That password did not work")
        page.fill("[data-pw] input", "sample")
        page.click("[data-pw] button")
        page.wait_for_function("!document.querySelector('[data-pw]') && document.querySelectorAll('.doc')[6].textContent.includes('pictures')")
        locked = page.inner_text("[data-doc] >> nth=6")
        self.assertIn("rebuilt from pictures of the pages", locked)
        # Tick boxes are offered as flags and ticked only when you click them.
        self.view(page, "place")
        page.select_option("#pick-doc", label="membership-form.pdf (done)")
        page.wait_for_selector("#stage .spot[title*='tick box']")
        before = page.locator("#stage .mark").count()
        page.click("#stage .spot[title*='tick box'] >> nth=0")
        self.assertEqual(page.locator("#stage .mark").count(), before + 1)
        self.assertEqual(page.evaluate("window.DottedLine.state.docs[4].marks.slice(-1)[0].kind"), "tick")
        self.view(page, "save")
        page.wait_for_selector("text=7 signed copies ready", timeout=60000)
        out = page.inner_text("#outputs")
        self.assertIn("Made from pictures of the pages", out)
        self.assertIn("changed after signing", out)
        self.assert_clean(page)

    def test_sign_your_own_pdf_from_start_to_finish(self):
        page = self.open()
        path = own_pdf(os.path.join(self.tmp, "room-booking.pdf"))
        page.set_input_files("#file-docs", path)
        page.wait_for_function("document.querySelectorAll('.doc').length === 1 && document.querySelector('.doc .tag')")
        self.assertIn("2 places to sign", page.inner_text(".doc"))
        self.assertIn("Make your signature", page.inner_text("[data-status=marks]"))
        self.view(page, "save")
        self.assertIn("no signature in your kit", page.inner_text("#save-lead"))
        self.view(page, "marks")
        page.fill("#k-name", "Sam Patel")
        self.assertEqual(page.input_value("#k-initials"), "SP")
        pad = page.locator(".pad-block[data-art=signature] canvas")
        pad.scroll_into_view_if_needed()
        box = pad.bounding_box()
        page.mouse.move(box["x"] + 40, box["y"] + box["height"] * 0.6)
        page.mouse.down()
        for i in range(30):
            page.mouse.move(box["x"] + 40 + i * 12, box["y"] + box["height"] * (0.6 - 0.25 * ((i % 6) / 5)), steps=2)
        page.mouse.up()
        self.assertIn("Sam Patel", page.inner_text("[data-status=marks]"))
        self.view(page, "place")
        self.assertIn("All 2 places filled", page.inner_text("#progress"))
        self.view(page, "save")
        page.wait_for_selector("text=1 signed copy ready", timeout=30000)
        with page.expect_download() as dl:
            page.click("#save-main .btn.primary")
        target = os.path.join(self.tmp, dl.value.suggested_filename)
        dl.value.save_as(target)
        self.assertEqual(dl.value.suggested_filename, "room-booking-signed.pdf")
        page.wait_for_selector(".done-note")
        with open(target, "rb") as f:
            data = f.read()
        with open(path, "rb") as f:
            self.assertTrue(data.startswith(f.read()), "the original is kept byte for byte")
        reader = PdfReader(io.BytesIO(data))
        self.assertEqual(len(reader.pages), 2)
        self.assertRegex(reader.pages[1].extract_text(), r"\d\d/\d\d/\d{4}")
        record = json.loads(reader.metadata["/DottedLineRecord"])
        self.assertEqual(record["signer"], "Sam Patel")
        self.assertEqual([m["kind"] for m in record["marks"]], ["signature", "date"])
        self.assert_clean(page)

    def test_placing_marks_by_mouse_and_keyboard(self):
        page = self.open()
        self.view(page, "place")
        page.wait_for_selector("#stage .page canvas")
        count = lambda: page.locator("#stage .mark").count()
        before = count()
        page.click("[data-tool=date]")
        stage = page.locator("#stage .page").bounding_box()
        page.mouse.click(stage["x"] + stage["width"] * 0.7, stage["y"] + stage["height"] * 0.1)
        self.assertEqual(count(), before + 1)
        mark = page.locator("#stage .mark.sel")
        b0 = mark.bounding_box()
        page.mouse.move(b0["x"] + 5, b0["y"] + 5)
        page.mouse.down()
        page.mouse.move(b0["x"] - 60, b0["y"] + 40, steps=5)
        page.mouse.up()
        b1 = page.locator("#stage .mark.sel").bounding_box()
        self.assertAlmostEqual(b1["x"], b0["x"] - 65, delta=3)
        page.locator("#stage .mark.sel").focus()
        x0 = page.evaluate("(() => { const s = window.DottedLine.state; const d = s.docs.find(x => x.id === s.cur.doc); return d.marks.find(m => m.id === s.selected).x; })()")
        page.keyboard.press("Shift+ArrowRight")
        x1 = page.evaluate("(() => { const s = window.DottedLine.state; const d = s.docs.find(x => x.id === s.cur.doc); return d.marks.find(m => m.id === s.selected).x; })()")
        self.assertAlmostEqual(x1 - x0, 10, delta=0.01)
        page.keyboard.press("Delete")
        self.assertEqual(count(), before)
        # Every page gets initials; clearing and filling puts the found places back.
        page.click(".more-opts summary")
        page.click("[data-act=clear-marks]")
        self.assertIn("10 of 14 places left", page.inner_text("[data-status=place]"))
        page.click("[data-act=fill]")
        self.assertIn("All 14 places filled", page.inner_text("[data-status=place]"))
        page.select_option("#pick-role", "Landlord")
        self.assertIn("Landlord", page.inner_text("#place-bar"))
        self.assert_clean(page)

    def test_photo_typed_and_kit_files(self):
        page = self.open()
        self.view(page, "marks")
        page.click(".pad-block[data-art=signature] [data-mode=photo]")
        page.click("[data-photo=sample]")
        page.wait_for_selector("[data-ph=after] img")
        self.assertIn("turned upright", page.inner_text("[data-ph-cap]"))
        art = page.evaluate("window.DottedLine.state.kit.signature")
        self.assertEqual(art["type"], "image")
        self.assertGreater(art["w"], art["h"], "the sideways phone photo comes out landscape")
        page.click(".pad-block[data-art=initials] [data-mode=type]")
        page.click(".pad-block[data-art=initials] [data-font=formal]")
        self.assertEqual(page.evaluate("window.DottedLine.state.kit.initialsMark.font"), "formal")
        with page.expect_download() as dl:
            page.click("#view-marks [data-act=save-kit]")
        target = os.path.join(self.tmp, "kit.json")
        dl.value.save_as(target)
        with open(target) as f:
            kit = json.load(f)
        self.assertEqual(kit["format"], "dotted-line-kit")
        self.assertTrue(kit["signature"]["png"].startswith("data:image/png;base64,"))
        self.assertIn("png", kit["initialsMark"], "typed marks carry a picture for the companion")
        kit["name"] = "Priya Shah"
        with open(target, "w") as f:
            json.dump(kit, f)
        page.set_input_files("#file-kit", target)
        page.wait_for_function("document.querySelector('#k-name').value === 'Priya Shah'")
        # The companion reads the same kit, typed initials and all.
        sys.path.insert(0, os.path.join(ROOT, "companion"))
        from dottedline.kit import load_kit
        loaded, problems = load_kit(target)
        self.assertEqual(loaded["initialsMark"]["type"], "typed")
        self.assertTrue(loaded["initialsMark"]["png"].startswith("data:image/png;base64,"))
        self.assertEqual(problems, [])
        self.assert_clean(page)

    def test_saved_forms_and_sessions(self):
        page = self.open()
        scan = page.inner_text("[data-doc] >> nth=2")
        self.assertIn("saved form \u201cLarchfield RFC kit form\u201d", scan)
        self.view(page, "place")
        page.select_option("#pick-doc", label="sponsorship-agreement.pdf (done)")
        page.click(".more-opts summary")
        page.click("[data-act=remember]")
        page.fill("#remember-name", "Society sponsorship")
        page.press("#remember-name", "Enter")
        page.wait_for_selector("text=Update saved form")
        self.view(page, "marks")
        forms = page.inner_text("#forms-list")
        self.assertIn("Society sponsorship", forms)
        self.assertIn("Larchfield RFC kit form", forms)
        page.click("[data-forget=t-kit-form]")
        self.assertNotIn("Larchfield RFC kit form", page.inner_text("#forms-list"))
        # Save the session, then carry on in a fresh page.
        self.view(page, "docs")
        with page.expect_download() as dl:
            page.click("[data-act=save-project]")
        session = os.path.join(self.tmp, dl.value.suggested_filename)
        dl.value.save_as(session)
        with open(session) as f:
            saved = json.load(f)
        self.assertEqual(saved["format"], "dotted-line-project")
        self.assertEqual(len(saved["docs"]), 3)
        fresh = self.open()
        fresh.set_input_files("#file-docs", session)
        fresh.wait_for_function("document.querySelectorAll('.doc').length === 3 && [...document.querySelectorAll('.doc')].every(d => d.textContent.includes('Reopened'))", timeout=60000)
        self.assertIn("Reopened from your saved session with 10 marks", fresh.inner_text("[data-doc] >> nth=0"))
        self.assertIn("Your files", fresh.inner_text("#top-note"))
        self.assert_clean(page)
        self.assert_clean(fresh)

    def test_a_witness_signs_on_the_same_device(self):
        page = self.open()
        page.click("[data-act=awkward]")
        page.wait_for_function("document.querySelectorAll('.doc').length === 7 && !document.querySelector('.doc .reading')", timeout=60000)
        self.view(page, "place")
        page.select_option("#pick-doc", label="membership-form.pdf (done)")
        self.assertIn("All 3 places filled", page.inner_text("#progress"))
        page.click(".more-opts summary")
        page.select_option("[data-assign=Witness]", label="Sam Patel")
        self.assertIn("All 5 places filled", page.inner_text("#progress"))
        sam = page.evaluate("window.DottedLine.state.docs[4].marks.filter(m => m.who === 'p-sam').map(m => m.kind)")
        self.assertEqual(sorted(sam), ["name", "signature"])
        # Step 2 edits each person's marks separately.
        self.view(page, "marks")
        page.click("[data-person=p-sam]")
        self.assertEqual(page.input_value("#k-name"), "Sam Patel")
        self.assertEqual(page.inner_text("#details h3"), "Sam Patel\u2019s details")
        page.click("[data-act=add-person]")
        page.fill("#k-name", "Jordan Lee")
        self.assertIn("Jordan Lee", page.inner_text("#people"))
        page.click("[data-act=remove-person]")
        self.assertNotIn("Jordan Lee", page.inner_text("#people"))
        self.view(page, "save")
        page.wait_for_selector("text=6 signed copies ready", timeout=60000)   # the locked one still needs its password
        self.assertIn("Sam Patel", page.evaluate("JSON.stringify(window.DottedLine.state.outputs[window.DottedLine.state.docs[4].id].record.alsoSignedBy)"))
        self.assert_clean(page)

    def test_zip_of_all_signed_copies(self):
        page = self.open()
        self.view(page, "save")
        page.wait_for_selector("text=3 signed copies ready", timeout=60000)
        with page.expect_download() as dl:
            page.click("[data-act=zip]")
        target = os.path.join(self.tmp, dl.value.suggested_filename)
        dl.value.save_as(target)
        with zipfile.ZipFile(target) as z:
            names = sorted(z.namelist())
            self.assertEqual(names, ["kit-loan-form-scan-signed.pdf", "sponsorship-agreement-signed.pdf", "tenancy-agreement-signed.pdf"])
            for n in names:
                self.assertTrue(PdfReader(io.BytesIO(z.read(n))).pages)
        self.assert_clean(page)

    def test_check_a_returned_copy(self):
        page = self.open()
        self.view(page, "check")
        verdict = page.inner_text("#verdict")
        self.assertIn("£775", verdict)
        self.assertIn("£725", verdict)
        self.assertIn("Rent", page.inner_text(".change-list"))
        page.click("[data-cpage='6']")
        page.wait_for_selector(".page[data-side=b] .hl.fine")
        # Compare a copy signed here with its original: only the places changed.
        self.view(page, "save")
        page.wait_for_selector("text=3 signed copies ready", timeout=60000)
        with page.expect_download() as dl:
            page.click("[data-dl] >> nth=0")
        signed = os.path.join(self.tmp, "signed-tenancy.pdf")
        dl.value.save_as(signed)
        self.view(page, "check")
        with page.expect_file_chooser() as fc:
            page.click("#slot-b")
        fc.value.set_files(signed)
        page.wait_for_function("document.querySelector('#verdict .lvl') && document.querySelector('#slot-b').textContent.includes('signed-tenancy')", timeout=60000)
        text = page.inner_text("#verdict")
        self.assertIn("Only the signing places changed", text)
        self.assertIn("byte for byte", text)
        self.assertIn("signing record: signed by Alex Morgan", text)
        self.assert_clean(page)

    def test_places_already_filled_in_are_left_alone(self):
        page = self.open()
        page.set_input_files("#file-docs", os.path.join(ROOT, "samples", "returned-tenancy-agreement.pdf"))
        page.wait_for_function("document.querySelectorAll('.doc').length === 1 && !document.querySelector('.doc .reading')", timeout=60000)
        # Both sides have signed, dated, named and initialled every page: typed words and drawn ink both count.
        self.assertIn("20 places are already filled in", page.inner_text("#doc-list"))
        filled = page.evaluate("window.DottedLine.state.docs[0].spots.filter(s => s.page === 6 && s.prefilled).map(s => s.kind + ':' + s.role + ':' + s.prefilled).sort()")
        self.assertEqual(filled, sorted(["date:Landlord:text", "date:Tenant:text", "name:Landlord:text", "name:Tenant:text", "signature:Landlord:ink",
                                         "signature:Tenant:ink", "initials:Landlord:ink", "initials:Tenant:ink"]))
        self.assertEqual(page.evaluate("window.DottedLine.state.docs[0].marks.length"), 0)
        self.view(page, "place")
        page.click("#thumbs [data-page='6']")
        page.wait_for_selector("#page-list li.before")
        self.assertIn("Already filled", page.inner_text("#page-list"))
        self.assertEqual(page.locator("#stage .spot.quiet").count(), 8)
        self.assert_clean(page)

    def test_leave_a_place_empty_and_nudge_a_clicked_mark(self):
        page = self.open()
        self.view(page, "place")
        self.assertIn("All 10 places filled", page.inner_text("#progress"))
        mid = page.evaluate("(() => { const d = window.DottedLine.state.docs[0], p = window.DottedLine.state.cur.page; return d.marks.filter(m => m.page === p && m.spot)[0].id; })()")
        where = "(id => window.DottedLine.state.docs[0].marks.find(m => m.id === id).x)"
        x0 = page.evaluate(where, mid)
        page.click("[data-mark='%s']" % mid)
        page.keyboard.press("ArrowRight")
        self.assertAlmostEqual(page.evaluate(where, mid) - x0, 1, places=3)
        page.click(".mark-pop [data-pop=skip]")
        self.assertIn("All 9 places filled", page.inner_text("#progress"))
        # Filling again keeps it empty.
        page.evaluate("document.querySelector('.place-actions [data-act=fill]').click()")
        self.assertIn("All 9 places filled", page.inner_text("#progress"))
        self.assert_clean(page)

    def test_your_role_follows_your_name_and_popovers_close(self):
        page = self.open()
        page.set_input_files("#file-docs", os.path.join(ROOT, "samples", "tenancy-agreement.pdf"))
        page.wait_for_function("window.DottedLine.state.docs.length === 1 && window.DottedLine.state.docs[0].status === 'ready'", timeout=60000)
        before = page.evaluate("window.DottedLine.state.docs[0].role")
        self.view(page, "marks")
        page.fill("#k-name", "Alex Morgan")
        page.wait_for_function("window.DottedLine.state.docs[0].role === 'Tenant'", timeout=5000)
        self.assertNotEqual(before, "Tenant", "with no name yet, the tenant was not the first guess")
        self.view(page, "place")
        page.click("#thumbs [data-page='6']")
        mid = page.evaluate("window.DottedLine.state.docs[0].marks.filter(m => m.page === 6 && m.kind === 'date')[0].id")
        page.click("[data-mark='%s']" % mid)
        page.wait_for_selector("#stage .mark-pop")
        page.keyboard.press("Escape")
        page.wait_for_function("!document.querySelector('#stage .mark-pop')", timeout=3000)
        # A mark near the foot of the page opens its popover above it, inside the page.
        low = page.evaluate("window.DottedLine.state.docs[0].marks.filter(m => m.page === 6 && m.kind === 'initials')[0].id")
        page.click("[data-mark='%s']" % low)
        box, pop = page.locator("#stage .page").bounding_box(), page.locator("#stage .mark-pop").bounding_box()
        self.assertLessEqual(pop["y"] + pop["height"], box["y"] + box["height"] + 1)
        self.assert_clean(page)

    def test_check_a_copy_signed_here(self):
        page = self.open()
        self.view(page, "save")
        page.wait_for_selector("text=3 signed copies ready", timeout=60000)
        self.view(page, "check")
        page.wait_for_selector("#check-offers [data-check-out]")
        page.click("#check-offers [data-as=pair] >> nth=0")
        page.wait_for_function("document.querySelector('#slot-b').textContent.includes('tenancy-agreement-signed') && document.querySelector('#verdict .lvl')", timeout=60000)
        text = page.inner_text("#verdict")
        self.assertIn("Only the signing places changed", text)
        self.assertIn("adds 1 update on top", text)
        page.click("#check-offers [data-as=sent] >> nth=0")
        page.wait_for_function("document.querySelector('#slot-a').textContent.includes('tenancy-agreement-signed') && !window.DottedLine.state.check.b", timeout=60000)
        # Your own files clear the sample comparison away.
        page.set_input_files("#file-docs", own_pdf(os.path.join(self.tmp, "booking-for-check.pdf")))
        page.wait_for_function("!window.DottedLine.state.check.a && !window.DottedLine.state.check.result", timeout=60000)
        self.assert_clean(page)

    def test_checking_scans_and_copies_with_an_extra_page(self):
        page = self.open()
        self.view(page, "check")
        page.click("[data-act=scan-pair]")
        page.wait_for_function("document.querySelector('#slot-b').textContent.includes('returned-kit') && document.querySelector('#verdict .lvl')", timeout=60000)
        verdict = page.inner_text("#verdict")
        self.assertIn("added outside the signing places on page 1 of the scanned copy", verdict)
        self.assertIn("lined up with your original (turned 1.5 degrees, 97% of the size)", verdict)
        self.assertIn("3 changes sit inside the signing places", verdict)
        page.wait_for_function("document.querySelectorAll('.page[data-side=b] .hl.fine').length === 3")
        self.assertEqual(page.locator(".page[data-side=b] .hl:not(.fine)").count(), 1)
        # A copy with a page slipped into the middle: the rest still pair up.
        from pypdf import PdfWriter
        tenancy = PdfReader(os.path.join(ROOT, "samples", "tenancy-agreement.pdf"))
        extra = PdfReader(os.path.join(ROOT, "samples", "sponsorship-agreement.pdf"))
        w = PdfWriter()
        for i, p in enumerate(tenancy.pages):
            if i == 2:
                w.add_page(extra.pages[0])
            w.add_page(p)
        target = os.path.join(self.tmp, "longer-copy.pdf")
        with open(target, "wb") as f:
            w.write(f)
        page.click("[data-act=typed-pair]")
        page.wait_for_function("document.querySelector('#slot-b').textContent.includes('returned-tenancy') && document.querySelector('#verdict .lvl')", timeout=60000)
        with page.expect_file_chooser() as fc:
            page.click("#slot-b")
        fc.value.set_files(target)
        page.wait_for_function("document.querySelector('#slot-b').textContent.includes('longer-copy') && document.querySelector('#verdict .lvl')", timeout=60000)
        verdict = page.inner_text("#verdict")
        self.assertIn("Page 3 of the copy is not in your original.", verdict)
        self.assertIn("Pages were paired up by their wording", verdict)
        self.assertIn("Page added", page.inner_text(".change-list"))
        self.assertEqual(len(page.inner_text(".change-list").strip().split("\n")), 3, "nothing else is flagged")
        self.assert_clean(page)

    def test_unreadable_files_are_explained(self):
        page = self.open()
        files = []
        for name, data in (("empty.pdf", b""), ("noise.pdf", bytes(range(256)) * 8),
                           ("broken.pdf", b"%PDF-1.7\n" + bytes(range(256)) * 4), ("letter.docx", b"PK\x03\x04" + b"0" * 64),
                           ("photo.pdf", read_bytes(os.path.join(ROOT, "samples", "signature-photo.jpg")))):
            path = os.path.join(self.tmp, name)
            with open(path, "wb") as f:
                f.write(data)
            files.append(path)
        page.set_input_files("#file-docs", files)
        page.wait_for_function("document.querySelectorAll('.doc').length === 5 && !document.querySelector('.doc .reading')", timeout=60000)
        text = page.inner_text("#doc-list")
        self.assertIn("This file is empty", text)
        self.assertIn("This file is not a PDF", text)
        self.assertIn("could not be read, even after trying to repair it", text)
        self.assertIn("This is a Word document", text)
        self.assertIn("This is a photo (JPEG), not a PDF", text)
        self.assertIn("5 to fix", page.inner_text("[data-status=docs]"))
        self.assertEqual(page.outside, [])

    def test_a_long_document_stays_responsive(self):
        pdf = make_samples.PDF()
        pages_ref = pdf.reserve()
        refs = []
        for i in range(120):
            c = make_samples.Canvas()
            c.text(56, 770, "Clause %d" % (i + 1), 14, "F2")
            c.wrap(56, 740, "The parties agree the terms set out in this clause, which forms part of the agreement. " * 6)
            c.text(56, 50, "Initials", 9)
            c.text(100, 50, "__________", 9)
            refs.append(make_samples.add_page(pdf, pages_ref, c))
        path = os.path.join(self.tmp, "long-contract.pdf")
        with open(path, "wb") as f:
            f.write(make_samples.finish(pdf, pages_ref, refs, "Long contract", file_id="4c4f4e47"))
        page = self.open()
        page.set_input_files("#file-docs", path)
        page.wait_for_selector(".doc .reading", timeout=10000)
        # The page answers while it reads.
        t = page.evaluate("(() => { const t = performance.now(); return new Promise(r => setTimeout(() => r(performance.now() - t), 0)); })()")
        self.assertLess(t, 400)
        page.wait_for_function("document.querySelector('.doc .tag')", timeout=90000)
        self.assertIn("120 places to sign", page.inner_text(".doc"))
        self.view(page, "marks")
        page.click(".pad-block[data-art=signature] [data-mode=type]")
        page.fill("[data-typed]", "Sam Patel")
        self.view(page, "save")
        page.wait_for_selector("text=1 signed copy ready", timeout=120000)
        self.assertIn("Opens correctly: 120 pages", page.inner_text("#outputs"))
        self.assert_clean(page)

    def test_works_inside_a_frame(self):
        frame_page = os.path.join(self.tmp, "frame.html")
        with open(frame_page, "w") as f:
            f.write('<!doctype html><title>frame</title><iframe src="%s" style="width:1200px;height:900px"></iframe>' % APP)
        ctx = self.browser.new_context(viewport={"width": 1280, "height": 1000}, accept_downloads=True, reduced_motion="reduce")
        self.addCleanup(ctx.close)
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("file://" + frame_page)
        frame = page.frame_locator("iframe")
        frame.locator("html[data-ready=yes]").wait_for(timeout=60000)
        inner = page.frames[1]
        inner.set_input_files("#file-docs", own_pdf(os.path.join(self.tmp, "framed.pdf")))
        inner.wait_for_function("document.querySelectorAll('.doc').length === 1 && document.querySelector('.doc .tag')")
        inner.click("#tab-marks")
        inner.click(".pad-block[data-art=signature] [data-mode=type]")
        inner.fill("[data-typed]", "Sam Patel")
        inner.click("#tab-save")
        inner.wait_for_selector("text=1 signed copy ready", timeout=30000)
        with page.expect_download() as dl:
            inner.click("#save-main .btn.primary")
        self.assertEqual(dl.value.suggested_filename, "framed-signed.pdf")
        self.assertEqual(errors, [])

    def test_motion_never_hides_content(self):
        page = self.open(motion="reduce")
        self.assertEqual(page.evaluate("document.querySelectorAll('.enter').length"), 0)
        moving = self.open(motion="no-preference")
        moving.evaluate("window.scrollTo(0, document.body.scrollHeight)")
        moving.wait_for_timeout(900)
        hidden = moving.evaluate("[...document.querySelectorAll('.enter')].filter(e => !e.classList.contains('in') && e.offsetParent).length")
        self.assertEqual(hidden, 0)
        moving.emulate_media(media="print")
        self.assertEqual(moving.evaluate("getComputedStyle(document.querySelector('#view-docs .view-head')).opacity"), "1")
        self.assert_clean(page)


if __name__ == "__main__":
    unittest.main()
