"""Drives the finished app in a real browser, the way a person would: types,
drops files in, saves things, then opens what was saved.

    python -m unittest tests/test_app.py        (needs Playwright and Chromium)
"""
import contextlib
import functools
import http.server
import io
import json
import pathlib
import sys
import tempfile
import threading
import unittest
import zipfile

from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))

from quietzone import cli, files  # noqa: E402

APP = (ROOT / "app" / "index.html").as_uri()
SAMPLES = ROOT / "samples"


def texts(picture):
    """Reads codes with the companion, a separate reader from the app's."""
    return [c.text for c in files.Picture("", picture).read().codes]


def texts_in(path):
    return [c.text for p in files.open_pictures(path) for c in p.read().codes]


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.play = sync_playwright().start()
        cls.browser = cls.play.chromium.launch()
        cls.tmp = pathlib.Path(tempfile.mkdtemp())

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.play.stop()

    def open(self, width=1280, height=800, url=APP, **more):
        context = self.browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True, **more)
        self.addCleanup(context.close)
        page = context.new_page()
        self.trouble = []
        page.on("pageerror", lambda e: self.trouble.append(str(e)))
        page.on("console", lambda m: self.trouble.append(m.text) if m.type == "error" else None)
        page.on("request", lambda r: self.trouble.append("asked for " + r.url) if not r.url.startswith(("file:", "data:", "blob:", "http://127.0.0.1")) else None)
        page.goto(url)
        page.wait_for_selector(".shot")
        page.wait_for_selector(".filebar")
        return page

    def save(self, page, selector):
        with page.expect_download() as d:
            page.click(selector)
        path = self.tmp / d.value.suggested_filename
        d.value.save_as(path)
        return path

    def test_opens_worked_through_without_errors_or_requests(self):
        page = self.open()
        self.assertIn("m", page.inner_text("#far"))
        self.assertEqual(page.locator(".shot").count(), 6)
        self.assertEqual(page.locator(".code").count(), 3)
        self.assertEqual(page.locator(".filebar button").count(), 2)
        page.wait_for_selector("text=Every code has been read back")
        self.assertEqual(self.trouble, [])

    def test_the_tiled_code_on_the_first_screen_scans(self):
        page = self.open(reduced_motion="reduce")
        shot = Image.open(io.BytesIO(page.screenshot()))
        self.assertEqual(texts(shot), ["https://example.org/wexcombe-lido/join"])
        page.click("#loose")
        self.assertTrue(page.locator("#loose").is_hidden())

    def test_typing_remakes_the_code_and_every_format_saves(self):
        page = self.open()
        page.fill("#f-url", "example.org/rugby/kit?utm_source=x")
        page.wait_for_selector("text=Left out")
        page.fill("#mm", "60")
        want = "https://example.org/rugby/kit"
        png = self.save(page, "[data-save=png]")
        with Image.open(png) as im:
            self.assertEqual(texts(im.convert("RGB")), [want])
            span = im.width / im.info["dpi"][0] * 25.4
        self.assertAlmostEqual(span * 29 / 37, 60, delta=0.1)
        svg = self.save(page, "[data-save=svg]").read_text()
        self.assertIn("mm", svg)
        self.assertNotIn("NaN", svg)
        pdf = self.save(page, "[data-save=pdf]")
        self.assertEqual(texts_in(pdf), [want])
        self.assertIn("Saved", page.inner_text("#saved"))
        self.assertEqual(self.trouble, [])

    def test_each_kind_of_code_has_a_form_that_works(self):
        page = self.open()
        for kind in ["wifi", "contact", "event", "pay", "message", "email", "phone", "text"]:
            page.select_option("#kind", kind)
            self.assertEqual(page.get_attribute("#save", "aria-disabled"), "false", kind)
            self.assertEqual(page.locator("#say-notes .bad").count(), 0, kind)
        page.select_option("#kind", "wifi")
        page.fill("#f-ssid", "Our hall")
        page.fill("#f-password", "short")
        self.assertIn("at least 8", page.inner_text("#say-notes"))
        self.assertEqual(page.get_attribute("#save", "aria-disabled"), "true")

    def test_invented_details_never_reach_a_real_code(self):
        page = self.open()
        page.select_option("#kind", "pay")
        page.select_option("#f-scheme", "cz")
        self.assertEqual(page.locator("#say-notes .bad").count(), 0)
        page.fill("#f-name", "Our own club")
        self.assertEqual([page.input_value("#f-" + k) for k in ("account", "amount", "reference")], ["", "", ""])
        self.assertEqual(page.get_attribute("#save", "aria-disabled"), "true")
        self.assertIn("Waiting for the details", page.inner_text("#stale"))
        page.select_option("#kind", "contact")
        self.assertEqual(page.input_value("#f-email"), "")

    def test_a_corrected_list_keeps_its_choices_and_turns_pages(self):
        page = self.open()
        page.click("#list-in >> text=Paste rows")
        rows = "Stall no.\tSociety\tSign-up link\n" + "".join("%d\tSociety %d\thttps://example.org/%d\n" % (i, i, i) for i in range(1, 25))
        page.fill("#paste", rows)
        page.wait_for_selector("text=24 codes ready")
        self.assertIn("with the name from “Society”", page.inner_text(".columns summary"))
        page.locator("rect.hit").nth(2).click()
        page.fill("#paste", rows.replace("example.org/7", "example.org/seven"))
        page.wait_for_selector("text=example.org/seven")
        page.click(".pager button:has-text('Next')")
        self.assertIn("Sheet 2 of 2", page.inner_text(".pager"))
        sheet = texts_in(self.save(page, "text=Save the sheets"))
        self.assertEqual(len(sheet), 24)
        self.assertEqual(len(set(sheet)), 24)

    def test_a_logo_is_fitted_and_still_reads(self):
        page = self.open()
        logo = self.tmp / "logo.png"
        Image.new("RGB", (300, 200), (215, 38, 30)).save(logo)
        page.click("#look summary")
        page.set_input_files("#logo-file", str(logo))
        page.wait_for_selector("text=The logo uses")
        with Image.open(self.save(page, "[data-save=png]")) as im:
            self.assertEqual(texts(im.convert("RGB")), ["https://example.org/wexcombe-lido/join"])

    def test_a_logo_too_big_to_read_is_never_called_tested(self):
        page = self.open()
        logo = self.tmp / "big logo.png"
        art = Image.new("RGB", (300, 300), (204, 34, 34))
        ImageDraw.Draw(art).ellipse((60, 60, 240, 240), fill="white")
        art.save(logo)
        page.fill("#f-url", "https://swap.example.org/tables")
        page.click("#look summary")
        page.set_input_files("#logo-file", str(logo))
        page.wait_for_selector("text=The logo uses")
        page.fill("#logo-range", "34")
        page.wait_for_selector("text=The logo covers more than the code can repair")
        page.wait_for_selector("#reach.tested,#reach.failed")
        with Image.open(self.save(page, "[data-save=png]")) as im:
            self.assertEqual(texts(im.convert("RGB")), [], "another reader cannot read it either")
        self.assertEqual(page.inner_text("#far"), "No luck")
        self.assertIn("does not read", page.inner_text("#saved"))
        self.assertTrue(page.is_hidden("#loose"))
        page.fill("#logo-range", "22")
        page.wait_for_selector("#reach.tested")

    def test_the_same_code_on_every_label_is_described_once(self):
        page = self.open()
        path = self.save(page, "#print-opts .go")
        page.set_input_files("#read-in input[type=file]", str(path))
        page.wait_for_selector("text=1 to 4. Opens")
        self.assertEqual(page.locator("#read-out .code").count(), 1)
        self.assertIn("Too small for someone a step or two back", page.inner_text("#read-out .code"))
        page.select_option("#read-out select", label="holding it")
        page.wait_for_selector("text=Nothing wrong with it")

    def test_rows_left_out_of_a_saved_list_are_named(self):
        page = self.open()
        page.click("#list-in >> text=Paste rows")
        page.fill("#paste", "Stall\tLink\tLine\nFudge\thttps://example.org/fudge\tTry some\nBrittle\t\tCrunchy\n")
        page.wait_for_selector("text=1 code ready from 2 rows")
        self.assertIn("save the rest without it", page.inner_text("#list-say"))
        self.assertIn("Crunchy", page.inner_text(".rows"))
        self.save(page, "text=Save the sheets")
        self.assertIn("Left out: Brittle.", page.inner_text("#list-done"))

    def test_printing_labels_from_the_first_empty_one(self):
        page = self.open()
        page.click(".things button:has-text('Sticky labels')")
        page.locator("rect.hit").nth(19).click()
        path = self.save(page, "#print-opts .go")
        self.assertEqual(texts_in(path), ["https://example.org/wexcombe-lido/join"] * 2)

    def test_a_list_of_your_own(self):
        page = self.open()
        page.click("#list-in >> text=Paste rows")
        page.fill("#paste", "Stall\tLink\nFudge\thttps://example.org/fudge\nBrittle\thttps://example.org/brittle\n")
        page.wait_for_selector("text=2 codes ready from 2 rows")
        box = self.save(page, "text=PNG files")
        with zipfile.ZipFile(box) as z:
            self.assertEqual(z.namelist(), ["01 Fudge.png", "02 Brittle.png", "which code is which.csv"])
            self.assertEqual(texts(Image.open(io.BytesIO(z.read("02 Brittle.png"))).convert("RGB")), ["https://example.org/brittle"])
        sheet = self.save(page, "text=Save the sheets")
        self.assertTrue(sheet.read_bytes().startswith(b"%PDF"))
        self.assertEqual(self.trouble, [])

    def test_knocking_tiles_off_and_choosing_toughness(self):
        page = self.open()
        page.wait_for_selector("#knock-say >> text=Still reads")
        page.click("text=Mend it")
        page.wait_for_selector("text=Nothing missing yet")
        page.click("text=Cover a bit")
        page.wait_for_selector("#knock-say >> text=Still reads")
        box = page.locator("#knock-code").bounding_box()
        page.locator("#knock-code").scroll_into_view_if_needed()
        box = page.locator("#knock-code").bounding_box()
        page.mouse.move(box["x"] + 20, box["y"] + 20)
        page.mouse.down()
        for k in range(7):
            page.mouse.move(box["x"] + 22 + (k % 2) * 80, box["y"] + 20 + k * 12, steps=12)
        page.mouse.up()
        page.wait_for_selector("text=corner squares has gone")
        page.click("text=Mend it")
        page.wait_for_selector("text=Nothing missing yet")
        page.click(".tough button:has-text('Toughest')")
        page.wait_for_selector(".tough button[aria-checked=true]:has-text('Toughest')")
        self.assertEqual(self.trouble, [])

    def test_links_built_from_a_pattern_and_contact_cards(self):
        page = self.open()
        page.click("#list-in >> text=Paste rows")
        page.fill("#paste", "Table\tArea\n1\tTerrace\n2\tBar & grill\n")
        page.wait_for_selector("text=Write the link above")
        page.wait_for_selector("#pattern")
        page.fill("#pattern", "https://example.org/order?t={Table}&a=")
        page.press("#pattern", "End")
        page.click(".pattern button:has-text('Area')")
        page.wait_for_selector("text=order?t=2&a=Bar%20%26%20grill")
        page.fill("#paste", "Name\tMobile\tRole\nIvo Marsh\t07700 900111\tCoach\nPriya Dell\t07700 900222\tCoach\n")
        page.wait_for_selector("text=Ivo Marsh")
        self.assertEqual(page.input_value("#list-mode"), "contact")
        self.assertEqual(page.locator(".rows svg").count(), 2)

    def test_a_proof_is_checked_against_the_list(self):
        page = self.open()
        sheet = self.save(page, "text=Save the sheets")
        proof = page.locator("#proof input[type=file]")
        proof.set_input_files(str(sheet))
        page.wait_for_selector("text=All 11 rows are on it", timeout=60000)
        page.locator("#proof input[type=file]").set_input_files(str(SAMPLES / "noticeboard.jpg"))
        page.wait_for_selector("text=Not on your list")
        words = page.inner_text("#proof")
        self.assertIn("2 of 11 rows are right" if "2 of 11" in words else "1 of 11 rows are right", words)
        self.assertIn("Cycle racks is missing", words)
        self.assertIn("wexcombe-gala-sample", words)
        self.assertIn("Missing", self.save(page, "text=Save this as a spreadsheet").read_text("utf-8-sig"))
        self.assertEqual(self.trouble, [])

    def test_a_kept_set_up_opens_again_and_runs_the_weekly_command(self):
        page = self.open()
        page.click("#look summary")
        page.click("#swatches button >> nth=2")
        page.click("#shape button:has-text('Soft')")
        page.locator("#list-in input[type=file]").set_input_files(str(SAMPLES / "class-registers.xlsx"))
        page.wait_for_selector("text=4 codes ready from 4 rows")
        page.locator("#list-out select").last.select_option("custom")
        page.locator(".ruler input").first.fill("42")
        page.wait_for_timeout(1200)
        kept = self.save(page, "#keep")
        self.assertIn("list and all", page.inner_text("#kept"))
        fresh = self.open()
        fresh.set_input_files("#keep-file", str(kept))
        fresh.wait_for_selector("text=4 codes ready from 4 rows")
        self.assertEqual(fresh.input_value("#ink"), "#7a1420")
        self.assertEqual(fresh.locator("#list-out select").last.input_value(), "custom")
        out = self.tmp / "weekly"
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            code = cli.main(["sheet", str(SAMPLES / "class-registers.xlsx"), "--job", str(kept), "-o", str(out)])
        self.assertEqual(code, 0, said.getvalue())
        self.assertEqual(len(texts_in(out / "class-registers.pdf")), 5)
        self.assertIn("#7a1420", (out / "codes" / "01 Tadpoles.svg").read_text())
        wrong = self.tmp / "other.json"
        wrong.write_text("{}")
        fresh.set_input_files("#keep-file", str(wrong))
        fresh.wait_for_selector("text=not something this page kept")
        self.assertEqual(self.trouble, [])

    def test_the_list_follows_the_look_and_nothing_stale_is_saved(self):
        page = self.open()
        page.wait_for_selector("text=Every code has been read back")
        page.click("#look summary")
        page.click("#swatches button >> nth=2")
        page.fill("#f-url", "https://example.org/changed")
        path = self.save(page, "#print-opts .go")
        self.assertEqual(set(texts_in(path)), {"https://example.org/changed"})
        page.wait_for_function("document.querySelector('.rows svg path').getAttribute('fill') === '#7a1420'")
        page.evaluate("""() => { for (const [id, v] of [['ink', '#f2f2f2'], ['paper', '#ffffff']]) { const e = document.getElementById(id); e.value = v; e.dispatchEvent(new Event('input')); } }""")
        self.assertIn("too alike", page.inner_text("#say-notes"))
        page.wait_for_selector("text=These colours are too alike to scan")
        page.click("text=Save the sheets")
        self.assertIn("Nothing was saved", page.inner_text("#list-done"))
        self.assertEqual(self.trouble, [])

    def test_a_huge_logo_is_shrunk_before_it_is_used(self):
        page = self.open()
        photo = self.tmp / "photo.png"
        Image.effect_noise((2400, 1600), 90).convert("RGB").save(photo)
        page.click("#look summary")
        page.set_input_files("#logo-file", str(photo))
        page.wait_for_selector("text=The logo uses")
        page.wait_for_function("document.querySelector('.rows image')")
        self.assertLess(page.evaluate("document.body.innerHTML.length"), 6_000_000)
        page.wait_for_selector("text=Every code has been read back")

    def test_focus_stays_put_when_a_section_redraws(self):
        page = self.open()
        for selector in [".things button >> nth=3", "#how button >> nth=2", ".tough button >> nth=2", ".tally button >> nth=0", ".filebar button >> nth=1"]:
            page.locator(selector).focus()
            page.keyboard.press("Enter")
            page.wait_for_timeout(900)
            self.assertNotEqual(page.evaluate("document.activeElement.tagName"), "BODY", selector)
        page.locator(".tough button >> nth=2").focus()
        page.keyboard.press("ArrowDown")
        self.assertIn("Toughest", page.evaluate("document.activeElement.textContent"))

    def test_a_tampered_set_up_shows_what_the_code_really_holds(self):
        page = self.open()
        page.click(".code >> nth=0 >> text=Use a clean copy")
        kept = json.loads(self.save(page, "#keep").read_text())
        kept["fields"]["url"] = "https://bank.example"
        kept["custom"] = {"w": 40}
        kept["style"]["logo"] = "data:image/png;base64,AAAA"
        path = self.tmp / "tampered.json"
        path.write_text(json.dumps(kept))
        page.set_input_files("#keep-file", str(path))
        page.wait_for_selector("text=without its logo")
        self.assertEqual(page.input_value("#f-url"), "https://example.org/wexcombe-lido/lanes")
        self.assertEqual(self.trouble, [])

    def test_the_look_is_remembered_when_asked(self):
        page = self.open()
        page.click("#look summary")
        page.click("#swatches button >> nth=3")
        page.check("#look-keep")
        page.reload()
        page.wait_for_selector(".filebar")
        self.assertEqual(page.input_value("#ink"), "#0d4a3c")

    def test_reading_awkward_pictures(self):
        page = self.open()
        pick = page.locator("#read-in input[type=file]")
        pick.set_input_files([str(SAMPLES / "awkward" / "window sticker from inside.jpg"), str(SAMPLES / "awkward" / "only copy left.jpg")])
        page.wait_for_selector("text=back to front")
        page.click(".filebar button:has-text('only copy')")
        page.wait_for_selector("text=1934-opening")
        page.click("text=Use a clean copy")
        self.assertIn("exact copy", page.inner_text("#say-notes"))
        with Image.open(self.save(page, "[data-save=png]")) as im:
            self.assertEqual(texts(im.convert("RGB")), ["https://example.org/wexcombe-lido/history/1934-opening"])

    def test_posters_locked_files_and_documents(self):
        page = self.open()
        page.click(".filebar button:has-text('gala poster')")
        page.wait_for_selector("text=14 mm wide, easy to read from 14 cm")
        self.assertIn("A3", page.inner_text(".pic figcaption"))
        self.assertIn("Nothing on page 2", page.inner_text(".pic figcaption"))
        self.assertIn("make it at least 145 mm", page.inner_text("#read-out"))
        awkward = SAMPLES / "awkward"
        page.locator("#read-in input[type=file]").set_input_files([str(awkward / n) for n in ("wifi notice.docx", "poster cut short.pdf", "locked poster (password is heron).pdf")])
        page.wait_for_selector("form.trouble")
        self.assertIn("Joins the Wi-Fi network", page.inner_text("#read-out"))
        self.assertIn("damaged or cut short", page.inner_text("#read-out"))
        page.fill("form.trouble input", "wrong")
        page.click("form.trouble button")
        page.wait_for_selector("text=did not open it")
        page.fill("form.trouble input", "heron")
        page.click("form.trouble button")
        page.wait_for_selector("text=gala/enter")
        page.click("text=Use a clean copy >> nth=0")
        self.assertEqual(page.input_value("#mm"), "88")
        self.assertEqual(self.trouble, [])

    def test_bad_files_are_explained(self):
        page = self.open()
        for name, data, say in [("empty.png", b"", "is empty"), ("notes.jpg", b"not a picture at all, sorry", "damaged or is not a picture"), ("IMG_1.heic", b"\0\0\0\x18ftypheic\0\0\0\0", "HEIC")]:
            path = self.tmp / name
            path.write_bytes(data)
            page.locator("#read-in input[type=file]").set_input_files(str(path))
            page.wait_for_selector(".trouble >> text=" + say)
        blank = self.tmp / "blank.png"
        Image.new("RGB", (600, 400), "white").save(blank)
        page.locator("#read-in input[type=file]").set_input_files(str(blank))
        page.wait_for_selector("text=No QR code found")
        old = self.tmp / "old.xls"
        old.write_bytes(bytes([0xD0, 0xCF, 0x11, 0xE0]) * 20)
        page.locator("#list-in input[type=file]").set_input_files(str(old))
        page.wait_for_selector("#list-trouble")
        self.assertIn(".xls", page.inner_text("#list-trouble"))
        self.assertEqual(self.trouble, [])

    def test_phone_width_has_no_sideways_scroll_and_big_targets(self):
        page = self.open(390, 844, reduced_motion="reduce")
        wide = page.evaluate("document.documentElement.scrollWidth")
        self.assertLessEqual(wide, 390)
        small = page.evaluate("""() => Array.from(document.querySelectorAll('button,select,input:not([type=checkbox]):not([type=file]):not([type=range]),#gauge a'))
            .filter(e => e.offsetParent && e.getBoundingClientRect().height < 40).map(e => e.outerHTML.slice(0, 80))""")
        self.assertEqual([s for s in small if 'class="link"' not in s], [])

    def test_on_a_phone_one_screen_takes_an_address_and_offers_a_tested_code(self):
        page = self.open(390, 844, reduced_motion="reduce", has_touch=True, is_mobile=True, device_scale_factor=2)
        page.wait_for_selector("#reach.tested")
        self.assertEqual(texts(Image.open(io.BytesIO(page.screenshot())).convert("RGB")), ["https://example.org/wexcombe-lido/join"])
        self.assertTrue(page.evaluate("document.querySelector('[data-save=png]').getBoundingClientRect().bottom <= document.querySelector('#gauge').getBoundingClientRect().top"))
        page.tap("#f-url")
        page.wait_for_function("getSelection().toString().startsWith('https://example.org')")
        page.keyboard.type("example.org/my-club")
        page.keyboard.press("Enter")
        page.wait_for_selector("#reach.tested")
        self.assertEqual(texts(Image.open(io.BytesIO(page.screenshot())).convert("RGB")), ["https://example.org/my-club"])
        self.assertEqual(texts_in(self.save(page, "[data-save=png]")), ["https://example.org/my-club"])
        self.assertEqual(self.trouble, [])

    def test_works_inside_a_frame(self):
        (self.tmp / "frame.html").write_text('<iframe src="/app/index.html" style="width:1000px;height:700px" allow="clipboard-write; fullscreen"></iframe>')
        root = self.tmp / "site"
        (root / "app").mkdir(parents=True, exist_ok=True)
        (root / "app" / "index.html").write_bytes((ROOT / "app" / "index.html").read_bytes())
        (root / "frame.html").write_text((self.tmp / "frame.html").read_text())
        quiet = type("Quiet", (http.server.SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(quiet, directory=str(root)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        context = self.browser.new_context(viewport={"width": 1100, "height": 800}, accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        bad = []
        page.on("pageerror", lambda e: bad.append(str(e)))
        page.goto("http://127.0.0.1:%d/frame.html" % server.server_port)
        frame = page.frames[1]
        frame.wait_for_selector(".filebar")
        frame.locator("#read-in input[type=file]").set_input_files(str(SAMPLES / "awkward" / "only copy left.jpg"))
        frame.wait_for_selector("text=1934-opening")
        with page.expect_download() as d:
            frame.click("[data-save=svg]")
        self.assertTrue(d.value.suggested_filename.endswith(".svg"))
        self.assertEqual(bad, [])

    def test_every_control_has_a_name(self):
        page = self.open()
        unnamed = page.evaluate("""() => Array.from(document.querySelectorAll('button,input:not([type=file]),select,textarea,a,canvas,[role=img]')).filter(e => {
            const l = e.labels && e.labels.length ? e.labels[0].textContent : '';
            return !(e.getAttribute('aria-label') || l || e.textContent || e.title || '').trim();
        }).map(e => e.outerHTML.slice(0, 90))""")
        self.assertEqual(unnamed, [])


if __name__ == "__main__":
    unittest.main()
