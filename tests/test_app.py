"""End-to-end tests of the browser app in headless Chromium (Playwright for Python).

They open app/index.html as a visitor would, wait for the painted sample to be packed,
then do the job with a photo of their own: add it, pack it, open the zip and check what
came out. Skipped when Playwright or its browser is not available.
"""

import io
import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))
sys.path.insert(0, str(ROOT / "tests"))

from travel_light import model as M  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
    HAVE_PLAYWRIGHT = True
except ImportError:  # pragma: no cover
    HAVE_PLAYWRIGHT = False

APP = (ROOT / "app" / "index.html").resolve().as_uri()
READY = "window.TravelLightApp && window.TravelLightApp.state.sampleReady"
PACKED = ("window.TravelLightApp.state.files.length && window.TravelLightApp.state.files"
          ".every(f => f.rec && !['working', 'waiting', 'reading'].includes(f.status))")


def phone_photo():
    """A sideways phone photo with a GPS position, made the way phones store them."""
    from PIL import Image, ImageDraw

    im = Image.new("RGB", (1600, 1200), (90, 140, 200))
    d = ImageDraw.Draw(im)
    for i in range(0, 1600, 40):
        d.rectangle([i, 600, i + 20, 1200], fill=(40 + i % 120, 120, 60))
    exif = Image.Exif()
    exif[0x010F], exif[0x0110], exif[0x0112] = "Testphone", "T2", 6
    exif[0x8825] = {1: "N", 2: (51.0, 30.0, 12.0), 3: "W", 4: (0.0, 7.0, 30.0)}
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95, exif=exif.tobytes())
    return buf.getvalue()


@unittest.skipUnless(HAVE_PLAYWRIGHT, "Playwright is not installed")
class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        try:
            cls.browser = cls.pw.chromium.launch()
        except Exception as e:  # pragma: no cover
            cls.pw.stop()
            raise unittest.SkipTest("no headless browser: %s" % e)
        cls.tmp = tempfile.TemporaryDirectory()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.tmp.cleanup()

    def open(self, width=1280, height=860, url=APP):
        ctx = self.browser.new_context(viewport={"width": width, "height": height}, accept_downloads=True,
                                       reduced_motion="reduce")
        page = ctx.new_page()
        page.problems = []
        page.on("console", lambda m: page.problems.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page.problems.append(str(e)))
        page.on("request", lambda r: page.problems.append("request " + r.url)
                if not r.url.startswith(("file:", "data:", "blob:")) else None)
        page.goto(url)
        return ctx, page

    def wait_packed(self, page):
        page.wait_for_function(READY, timeout=120000)
        page.wait_for_function(PACKED, timeout=120000)

    def test_opens_worked_through_with_no_errors_or_requests(self):
        ctx, page = self.open()
        try:
            self.wait_packed(page)
            files = page.evaluate("window.TravelLightApp.state.files.map(f => [f.name, f.status, f.out ? f.out.verify.ok : null])")
            self.assertEqual(len(files), 14)
            done = [f for f in files if f[1] == "done"]
            self.assertGreaterEqual(len(done), 10)
            self.assertTrue(all(f[2] for f in done), files)
            lede = page.inner_text("#lede")
            self.assertRegex(lede, r"14 files weigh [\d.]+ MB and pack to [\d.]+ MB for email and chat\. Eight say where")
            self.assertEqual(page.get_attribute("#marker", "data-for"), "DSC_0082.JPG")
            for view in ("sheet", "hidden", "tray", "compare"):
                page.click("#tab-" + view)
                self.assertTrue(page.is_visible("#view-" + view))
            page.focus("#tab-compare")
            page.keyboard.press("ArrowRight")
            self.assertEqual(page.get_attribute("#tab-hidden", "aria-selected"), "true")
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_your_own_photo_from_add_to_zip(self):
        ctx, page = self.open()
        try:
            page.wait_for_function(READY, timeout=120000)
            src = pathlib.Path(self.tmp.name) / "IMG_9001.JPG"
            src.write_bytes(phone_photo())
            page.set_input_files("#file-input", str(src))
            page.wait_for_function("window.TravelLightApp.state.files.length === 1 && window.TravelLightApp.state.files[0].status === 'done'", timeout=60000)
            out = page.evaluate("(() => { const f = window.TravelLightApp.state.files[0]; return [f.out.width, f.out.height, f.out.format, f.out.verify.ok, f.rec.location]; })()")
            self.assertEqual(out[:4], [1200, 1600, "jpeg", True])
            self.assertAlmostEqual(out[4]["lat"], 51.503333, places=5)
            self.assertIn("1 file on the table", page.inner_text("#room-status"))
            with page.expect_download() as dl:
                page.click("#bar-pack")
            path = dl.value.path()
            self.assertRegex(dl.value.suggested_filename, r"^travel-light-\d{4}-\d\d-\d\d-\d{4}\.zip$")
            with zipfile.ZipFile(path) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.namelist(), ["IMG_9001.jpg"])
                data = z.read("IMG_9001.jpg")
            rec = M.analyse_file(data, "IMG_9001.jpg")
            self.assertIsNone(rec["location"])
            self.assertEqual(rec["hidden"], [])
            self.assertEqual((rec["width"], rec["height"]), (1200, 1600))
            self.assertTrue(page.is_visible("#done"))
            self.assertIn("Packed: travel-light-", page.inner_text("#done"))
            with page.expect_download() as dl2:
                page.click("#save-csv")
            csv = pathlib.Path(dl2.value.path()).read_text(encoding="utf-8-sig")
            self.assertIn("IMG_9001.JPG,IMG_9001.jpg,JPEG photo", csv)
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_your_own_photos_never_wait_for_the_sample(self):
        src = pathlib.Path(self.tmp.name) / "IMG_9002.JPG"
        src.write_bytes(phone_photo())
        one = ("(() => { const s = window.TravelLightApp.state; return !s.isSample && s.files.length === 1"
               " && s.files[0].name === 'IMG_9002.JPG' && s.files[0].status === 'done' && !s.running; })()")
        count = "window.TravelLightApp.state.files.filter(f => f.rec).length"
        # put down the moment the page answers, before the sample has begun
        ctx, page = self.open()
        try:
            page.wait_for_function("window.TravelLightApp", polling=5)
            page.set_input_files("#file-input", str(src))
            page.wait_for_function(one, timeout=60000)
            self.assertIn("Your file weighs", page.inner_text("#lede"))
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()
        # part way through: the sample stops while a file chooser is open, and goes on if it is cancelled
        ctx, page = self.open()
        try:
            page.wait_for_function(count + " >= 1", timeout=120000)
            with page.expect_file_chooser() as chooser:
                page.click(".add-label")
            page.wait_for_timeout(2500)
            held = page.evaluate(count)
            self.assertLess(held, 14)
            page.wait_for_timeout(1500)
            self.assertEqual(page.evaluate(count), held)
            page.dispatch_event("#file-input", "cancel")
            page.wait_for_function("n => " + count + " > n", arg=held, timeout=60000)
            with page.expect_file_chooser() as chooser:
                page.click(".add-label")
            chooser.value.set_files(str(src))
            page.wait_for_function(one, timeout=60000)
            page.wait_for_timeout(1500)
            self.assertTrue(page.evaluate(one))
            self.assertEqual(page.evaluate("window.TravelLightApp.state.alike.length"), 0)
            self.assertEqual(page.problems, [])
            # cleared by a slip of the finger, the table can be laid again
            page.click("#tab-sheet")
            page.click("#clear-table")
            self.assertEqual(page.evaluate("window.TravelLightApp.state.files.length"), 0)
            page.click("text=Put it back")
            page.wait_for_function(one, timeout=60000)
            self.assertIn("1 file", page.inner_text("#sheet-sub"))
            self.assertEqual(page.inner_text("#clear-table"), "Clear the table")
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_awkward_files_dropped_together(self):
        import rawfiles
        ctx, page = self.open()
        try:
            page.wait_for_function(READY, timeout=120000)
            folder = pathlib.Path(self.tmp.name) / "awkward"
            folder.mkdir(exist_ok=True)
            for name, build in rawfiles.ALL.items():
                (folder / name).write_bytes(build())
            (folder / "empty.jpg").write_bytes(b"")
            (folder / "page.jpg").write_bytes(b"<!DOCTYPE html><html><body>not a photo</body></html>")
            page.set_input_files("#file-input", sorted(str(p) for p in folder.iterdir()))
            page.wait_for_function("window.TravelLightApp.state.files.length === 6 && " + PACKED[len("window.TravelLightApp.state.files.length && "):], timeout=60000)
            got = dict(page.evaluate("window.TravelLightApp.state.files.map(f => [f.name, [f.status, f.out ? f.out.width : 0, f.out ? f.out.height : 0]])"))
            self.assertEqual(got["DSC_0101.DNG"], ["done", 1200, 1600])
            self.assertEqual(got["P1000042.RW2"], ["done", 1200, 800])
            self.assertEqual(got["IMG_0007.CR3"], ["done", 1620, 1080])
            self.assertEqual(got["DSC_0001.NEF"][0], "skip")
            self.assertEqual(got["empty.jpg"][0], "skip")
            self.assertEqual(got["page.jpg"][0], "skip")
            page.click("#tab-sheet")
            self.assertIn("need you", page.inner_text("#sheet-sub"))
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_upload_limit_preset_fits_every_photo(self):
        ctx, page = self.open()
        try:
            self.wait_packed(page)
            page.select_option("#bar-preset", "portal")
            page.wait_for_timeout(300)
            page.wait_for_function(PACKED, timeout=120000)
            sizes = page.evaluate("window.TravelLightApp.state.files.filter(f => f.out).map(f => [f.name, f.out.size, f.out.fits])")
            self.assertTrue(sizes)
            for name, size, fits in sizes:
                self.assertLessEqual(size, 1940000, name)
                self.assertTrue(fits, name)
        finally:
            ctx.close()

    def test_framing_a_shaped_copy(self):
        ctx, page = self.open()
        try:
            self.wait_packed(page)
            page.select_option("#bar-preset", "social")
            page.wait_for_timeout(300)
            page.wait_for_function(PACKED, timeout=120000)
            page.evaluate("window.TravelLightApp.selectItem(window.TravelLightApp.state.files[1].id)")
            page.click("#frame-toggle")
            crop = page.evaluate("window.TravelLightApp.state.files[1].out.crop")
            self.assertEqual((crop["width"], crop["height"]), (2419, 3024))
            page.focus("#frame-box")
            for _ in range(5):
                page.keyboard.press("ArrowRight")
            page.wait_for_function("window.TravelLightApp.state.files[1].focus && window.TravelLightApp.state.files[1].status === 'done'", timeout=30000)
            moved = page.evaluate("window.TravelLightApp.state.files[1].out.crop")
            self.assertGreater(moved["x"], crop["x"])
            self.assertEqual((page.evaluate("window.TravelLightApp.state.files[1].out.width"), page.evaluate("window.TravelLightApp.state.files[1].out.height")), (1080, 1350))
            self.assertIn("framed where you put it", page.inner_text("#photo-card"))
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_whole_pack_fits_a_total_or_splits(self):
        ctx, page = self.open()
        try:
            self.wait_packed(page)
            page.click("#tab-tray")
            page.fill("#w-mb", "3")
            page.check("input[name=whole][value=shrink]")
            page.wait_for_timeout(300)
            page.wait_for_function(PACKED + " && !window.TravelLightApp.state.running", timeout=120000)
            self.assertLessEqual(page.evaluate("window.TravelLightApp.packSummary().after"), 3e6)
            self.assertIn("Fits in one go", page.inner_text("#slip"))
            page.check("input[name=whole][value=split]")
            page.fill("#w-mb", "2")
            page.dispatch_event("#w-mb", "change")
            page.wait_for_timeout(300)
            page.wait_for_function(PACKED + " && !window.TravelLightApp.state.running", timeout=120000)
            got = []
            page.on("download", lambda d: got.append(d))
            page.click("#pack-zip")
            page.wait_for_timeout(2500)
            self.assertGreaterEqual(len(got), 3)
            total = 0
            for d in got:
                self.assertRegex(d.suggested_filename, r"-part-\d-of-\d\.zip$")
                with zipfile.ZipFile(d.path()) as z:
                    self.assertIsNone(z.testzip())
                    total += len(z.namelist())
                self.assertLessEqual(pathlib.Path(d.path()).stat().st_size, 2e6)
            self.assertEqual(total, 12)
            self.assertIn("Packed into", page.inner_text("#done"))
        finally:
            ctx.close()

    def test_fixes_from_the_fresh_eyes_audit(self):
        ctx, page = self.open()
        try:
            self.wait_packed(page)
            # The split line shows on first open and stays on however often a photo is picked.
            for _ in range(3):
                self.assertTrue(page.is_visible("#split"))
                page.evaluate("window.TravelLightApp.selectItem(window.TravelLightApp.state.files[0].id)")
            # The way to add photos is on the first screen.
            box = page.locator("#add-slot").bounding_box()
            self.assertLess(box["y"] + box["height"], 860)
            self.assertIn("use the slot at the top of the strip", page.inner_text("#lede"))
            # Upload forms never get WebP.
            page.select_option("#bar-preset", "portal")
            page.wait_for_timeout(300)
            page.wait_for_function(PACKED + " && !window.TravelLightApp.state.running", timeout=120000)
            formats = page.evaluate("window.TravelLightApp.state.files.filter(f => f.out).map(f => f.out.format)")
            self.assertNotIn("webp", formats)
            # The names pattern can be cleared and retyped.
            page.click("#tab-tray")
            page.fill("#n-pattern", "")
            page.type("#n-pattern", "Trip {n}")
            names = page.locator("#name-list .new").all_inner_texts()
            self.assertEqual(names[:2], ["Trip 01.jpg", "Trip 02.jpg"])
            self.assertEqual(page.input_value("#n-pattern"), "Trip {n}")
        finally:
            ctx.close()

    def test_the_same_file_twice_is_not_laid_out_again(self):
        ctx, page = self.open()
        try:
            page.wait_for_function(READY, timeout=120000)
            src = pathlib.Path(self.tmp.name) / "twice.jpg"
            src.write_bytes(phone_photo())
            page.set_input_files("#file-input", str(src))
            page.wait_for_function("window.TravelLightApp.state.files.length === 1 && window.TravelLightApp.state.files[0].status === 'done'", timeout=60000)
            page.set_input_files("#file-input", str(src))
            page.wait_for_timeout(500)
            self.assertEqual(page.evaluate("window.TravelLightApp.state.files.length"), 1)
            self.assertIn("already on the table", page.inner_text("#room-status"))
        finally:
            ctx.close()

    def test_works_inside_a_frame(self):
        host = pathlib.Path(self.tmp.name) / "host.html"
        host.write_text('<!doctype html><title>host</title><iframe id="f" src="%s" style="width:1100px;height:800px"></iframe>' % APP)
        ctx, page = self.open(url=host.as_uri())
        try:
            frame = page.frame_locator("#f")
            app = page.frames[1]
            app.wait_for_function(READY, timeout=120000)
            app.wait_for_function(PACKED, timeout=120000)
            frame.locator("#tab-tray").click()
            self.assertTrue(frame.locator("#pack-zip").is_enabled())
            self.assertEqual(page.problems, [])
        finally:
            ctx.close()

    def test_phone_width_has_no_sideways_scroll(self):
        ctx, page = self.open(width=390, height=844)
        try:
            self.wait_packed(page)
            for view in ("compare", "sheet", "hidden", "tray"):
                page.evaluate("v => window.TravelLightApp.showView(v)", view)
                page.wait_for_timeout(150)
                over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                self.assertLessEqual(over, 0, view)
            box = page.locator("#bar-pack").bounding_box()
            self.assertGreaterEqual(box["height"], 44)
        finally:
            ctx.close()

    def test_settings_file_round_trip(self):
        ctx, page = self.open()
        try:
            page.wait_for_function(READY, timeout=120000)
            page.click("#tab-tray")
            page.check("input[name=preset][value=web]")
            page.fill("#n-pattern", "{date} {n}")
            with page.expect_download() as dl:
                page.click("#save-settings")
            saved = json.loads(pathlib.Path(dl.value.path()).read_text())
            self.assertEqual(saved["preset"], "web")
            self.assertEqual(saved["naming"]["pattern"], "{date} {n}")
            bad = pathlib.Path(self.tmp.name) / "bad.json"
            bad.write_text("{\"app\": \"something else\"}")
            page.set_input_files("#open-settings", str(bad))
            page.wait_for_timeout(200)
            self.assertIn("not saved by Travel light", page.inner_text("#done"))
        finally:
            ctx.close()


if __name__ == "__main__":
    unittest.main()
