"""The check and watch commands, on the sort of files people really have."""

import io
import os
import time
import zipfile

from PIL import Image
from pypdf import PdfReader, PdfWriter

from quietzone.draw import code_image
from quietzone.encode import make_code
from quietzone.files import Picture
from quietzone.watch import Watcher

from .helpers import InFolder, poster
from .test_commands import rows_of


class Check(InFolder):
    def test_a_poster_pdf_and_its_true_size(self):
        self.expect(0, "make", "https://example.org/menu", "--mm", "40", "-o", "menu.pdf")
        said = self.expect(0, "check", "menu.pdf", "--distance", "45cm")
        self.assertIn("Opens example.org in the browser.", said)
        self.assertIn("40 mm wide, reads easily from 47 cm.", said)
        self.assertIn("Nothing wrong with it.", said)
        said = self.expect(1, "check", "menu.pdf", "--distance", "1.5m")
        self.assertIn("For people 1.5 m away, make it at least 125 mm.", said)
        self.assertIn("not a distance", self.expect(2, "check", "menu.pdf", "--distance", "far"))

    def test_the_reports(self):
        poster(("https://docs.google.com/forms/d/abc/edit", 6, 60, 60), ("Tea & <cake>", 6, 600, 900)).save("board.png")
        self.put("notes.pdf", (lambda b: (poster().save(b, "PDF"), b.getvalue())[1])(io.BytesIO()))
        said = self.expect(1, "check", "board.png", "notes.pdf", "--html", "out/r.html", "--csv", "r.csv", "--distance", "2m", "--quiet")
        self.assertTrue(said.startswith("2 codes in 1 of 2 files. 1 needs fixing. 1 file has no code on it."), said)
        rows = rows_of("r.csv")
        self.assertEqual([(r["Where"], r["Result"]) for r in rows], [("top left", "Read"), ("middle", "Read"), ("", "No code")])
        self.assertIn("editing link", rows[0]["To fix"])
        page = (self.folder / "out/r.html").read_text(encoding="utf-8")
        self.assertIn("Judged for people 2 m away.", page)
        self.assertIn("Tea &amp; &lt;cake&gt;", page)
        self.assertEqual(page.count('src="data:image/png;base64,'), 2)
        for unwanted in ("http://", 'src="http', "<link", "@import", "Georgia", "<script"):
            self.assertNotIn(unwanted, page)

    def test_folders_bundles_and_pages(self):
        one, two = (poster((f"https://example.org/{i}", 6, 60, 60), size=(500, 500)) for i in (1, 2))
        os.makedirs("in/deeper")
        one.save("in/deeper/scan.tif", save_all=True, append_images=[two])
        one.save("in/moving.gif", save_all=True, append_images=[two, one, two], duration=80)
        held = io.BytesIO()
        one.save(held, "PNG")
        with zipfile.ZipFile("in/letter.docx", "w") as z:
            z.writestr("word/document.xml", "<w/>")
            z.writestr("word/media/image1.png", held.getvalue())
        self.put("in/readme.txt", "not looked at")
        Image.new("RGB", (40, 40), "green").save("in/hedge.png")
        self.assertTrue(self.expect(0, "check", "in", "--csv", "r.csv").count("Opens example.org") == 5)
        rows = [(r["File"].replace(os.sep, "/"), r["Where"], r["Says"][-1:]) for r in rows_of("r.csv")]
        self.assertEqual(rows, [("in/deeper/scan.tif", "page 1", "1"), ("in/deeper/scan.tif", "page 2", "2"), ("in/hedge.png", "", ""),
                                ("in/letter.docx", "image1.png", "1"), ("in/moving.gif", "frame 1", "1"), ("in/moving.gif", "frame 2", "2")])

    def test_awkward_pictures(self):
        page = poster(("https://example.org/x", 7, 200, 60), size=(700, 400))
        turned = Image.Exif()
        turned[0x0112] = 6
        page.rotate(90, expand=True).save("sideways.jpg", exif=turned)
        page.convert("CMYK").save("print.jpg")
        page.convert("P").save("few.png")
        Image.fromarray(Picture("", page).grey.astype("uint16") * 257).save("deep.png")
        code_image(make_code("https://example.org/x"), 7, paper="none").save("clear.png")
        for name in ("sideways.jpg", "print.jpg", "few.png", "deep.png", "clear.png"):
            with self.subTest(name=name):
                self.assertIn("Says: https://example.org/x", self.expect(0, "check", name))
        Image.new("L", (1, 1)).save("dot.png")
        self.assertIn("No QR code was found", self.expect(1, "check", "dot.png"))

    def test_seen_but_not_read(self):
        page = poster(("https://example.org/ruined/by/the/rain", 8, 60, 60), size=(500, 500))
        page.paste("white", (160, 160, 400, 400))
        page.save("rain.png")
        self.assertIn("There is a code here, but it could not be read.", self.expect(1, "check", "rain.png"))

    def test_files_that_will_not_open(self):
        self.expect(0, "make", "https://example.org/menu", "-o", "menu.pdf", "-o", "menu.png")
        whole = (self.folder / "menu.pdf").read_bytes()
        locked = PdfWriter(clone_from=PdfReader("menu.pdf"))
        locked.encrypt("secret", algorithm="RC4-128")
        locked.write("locked.pdf")
        for name, content, say in (("empty.png", b"", "The file is empty."), ("short.pdf", whole[:300], "damaged or cut short"),
                                   ("words.png", "hello", "not a picture or a PDF"), ("half.png", (self.folder / "menu.png").read_bytes()[:400], "damaged or cut short"),
                                   ("phone.heic", b"\0\0\0\x18ftypheic" + b"\0" * 40, "Save or share it as a JPEG"), ("bad.zip", b"PK\x03\x04oops", "damaged or cut short"),
                                   ("art.svg", '<svg xmlns="http://www.w3.org/2000/svg"><g/></svg>', "Only SVGs made by Quiet zone")):
            self.put(name, content)
            with self.subTest(name=name):
                self.assertIn(say, self.expect(2, "check", name))
        self.assertIn("needs a password", self.expect(2, "check", "locked.pdf"))
        self.assertIn("1 code in 1 of 2 files. Nothing needs fixing. 1 file could not be opened.", self.expect(1, "check", "menu.pdf", "words.png"))
        self.assertIn("nothing at nowhere", self.expect(2, "check", "nowhere"))


class Watching(InFolder):
    def test_once(self):
        os.mkdir("in")
        self.assertIn("Nothing new", self.expect(0, "watch", "in", "--once"))
        poster(("https://example.org/a", 6, 60, 60), size=(400, 400)).save("in/a.png")
        self.put("in/b.pdf", "not really")
        self.assertIn("b.pdf: 0 codes in 1 file. 1 file could not be opened.", self.expect(1, "watch", "in", "--once"))
        answer = self.folder / "in/a.png.qr.txt"
        self.assertEqual(answer.read_text(encoding="utf-8"), "a.png\n  Opens example.org in the browser.\n  Says: https://example.org/a\n  Nothing wrong with it.\n")
        self.assertIn("Nothing new", self.expect(0, "watch", "in", "--once"))
        poster(("https://example.org/b", 6, 60, 60), size=(400, 400)).save("in/a.png")
        later = time.time() + 5
        os.utime("in/a.png", (later, later))
        self.expect(0, "watch", "in", "--once")
        self.assertIn("https://example.org/b", answer.read_text(encoding="utf-8"))
        self.assertIn("no folder", self.expect(2, "watch", "nowhere"))

    def test_files_still_arriving_are_left(self):
        watcher = Watcher(self.folder)
        page = poster(("https://example.org/a", 6, 60, 60), size=(400, 400))
        self.put("a.png", b"half")
        self.assertEqual(list(watcher.once()), [])
        page.save("a.png")
        self.assertEqual(list(watcher.once()), [])
        (path, sightings), = watcher.once()
        self.assertEqual((path.name, [s.text for s in sightings]), ("a.png", ["https://example.org/a"]))
        self.assertEqual(list(watcher.once()), [])
