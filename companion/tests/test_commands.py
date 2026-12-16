"""Every command, run as a person would run it, in an empty folder."""

import csv
import http.server
import json
import os
import re
import ssl
import threading
import time
import unittest
import urllib.error
from unittest import mock

import numpy as np
import pypdfium2
from PIL import Image
from pypdf import PdfReader, PdfWriter

from quietzone import links
from quietzone.decode import read_picture
from quietzone.files import open_pictures
from quietzone.pdf import load_fonts
from quietzone.sheets import LABELS

from .helpers import InFolder, poster, read_texts, stall_workbook

STALLS = "Stall,Web address,Qty,Price\nCakes,www.example.org/cakes,2,£3\nJam,www.example.org/jam,,\nBees,https://example.org/bees,0,x\n"


def rows_of(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class Make(InFolder):
    def test_all_three_files_at_their_true_size(self):
        said = self.expect(0, "make", "https://example.org/menu?utm_source=x", "--mm", "5cm", "-o", "a.svg", "-o", "a.png", "-o", "deep/a.pdf")
        self.assertIn("Left out 13 characters of tracking", said)
        self.assertIn("Easy to read from up to 60 cm away.", said)
        for name in ("a.svg", "a.png", "deep/a.pdf"):
            self.assertEqual(read_texts(name), ["https://example.org/menu"], name)
        for name in ("a.svg", "deep/a.pdf"):
            page = next(open_pictures(name))
            self.assertAlmostEqual(page.image.width * page.mm_per_pixel, 50 / 25 * 33, delta=0.2)
        with Image.open("a.png") as picture:
            self.assertAlmostEqual(picture.width / picture.info["dpi"][0] * 25.4, 50 / 25 * 33, delta=0.1)

    def test_in_the_terminal(self):
        said = self.expect(0, "make", "--kind", "wifi", "--ssid", "Hall Guest", "--password", "longenough1", "--terminal")
        lines = [line for line in said.split("\n") if re.fullmatch("[ ▀▄█]{20,}", line)]
        grid = np.array([[c in "▀█" for c in line] if half == 0 else [c in "▄█" for c in line] for line in lines for half in (0, 1)])
        picture = np.kron(np.where(grid, 0, 255).astype(np.uint8), np.ones((6, 6), np.uint8))
        self.assertEqual(read_picture(picture).codes[0].text, "WIFI:T:WPA;S:Hall Guest;P:longenough1;;")
        self.assertEqual(os.listdir(), [])

    def test_every_kind(self):
        for words, start in ((["--kind", "contact", "Ana Example", "--work-phone", "01632 960001"], "BEGIN:VCARD"),
                             (["--kind", "event", "Fair", "--date", "2027-07-03", "--start", "10:00", "--end", "16:00"], "BEGIN:VEVENT"),
                             (["--kind", "pay", "DE89370400440532013000", "--name", "Invented Club", "--amount", "5"], "BCD"),
                             (["--kind", "message", "07700 900123", "--body", "Hi"], "https://wa.me/447700900123"),
                             (["--kind", "email", "a@example.org", "--subject", "Hi"], "mailto:a@example.org?subject=Hi"),
                             (["--kind", "phone", "601 123 456", "--country", "420"], "tel:+420601123456"),
                             (["just some words"], "just some words")):
            with self.subTest(words=words):
                self.expect(0, "make", *words, "-o", "x.png")
                self.assertTrue(read_texts("x.png")[0].startswith(start))

    def test_a_logo_and_a_colour(self):
        Image.new("RGB", (60, 60), "#d7261e").save("logo.png")
        self.expect(0, "make", "example.org", "--logo", "logo.png", "--shape", "dot", "--corner", "round", "--ink", "062b45", "-o", "x.svg", "-o", "x.pdf")
        self.assertIn("<title>Opens example.org in the browser.</title>", (self.folder / "x.svg").read_text(encoding="utf-8"))
        self.assertIn("data:image/png", (self.folder / "x.svg").read_text(encoding="utf-8"))
        self.assertEqual(read_texts("x.pdf"), ["https://example.org"])

    def test_things_to_fix(self):
        self.assertIn("at least 8 characters", self.expect(1, "make", "--kind", "wifi", "Hall", "--password", "short"))
        self.assertIn("Use --kind text if you want", self.expect(1, "make", "--kind", "link", "hello there"))
        self.assertIn("too alike", self.expect(1, "make", "example.org", "--ink", "#eee"))
        self.assertIn("too much for one QR code", self.expect(1, "make", "x" * 3000))
        self.assertIn("should end in", self.expect(2, "make", "example.org", "-o", "x.gif"))
        self.assertIn("not a time", self.expect(2, "make", "--kind", "event", "Fair", "--date", "2027-07-03", "--start", "ten"))
        self.assertIn("not a colour", self.expect(2, "make", "example.org", "--ink", "none"))
        self.assertEqual(os.listdir(), [])


class Sheet(InFolder):
    def test_a_list_to_labels_and_files(self):
        self.put("stalls.csv", STALLS + "Tea,,1,\n")
        said = self.expect(1, "sheet", "stalls.csv", "--sheet", "L7163", "--start", "3", "--each", "png", "--mm", "30")
        self.assertIn("Row 5 (Tea): No link in this row.", said)
        self.assertIn("Row 4 (Bees) asks for no copies", said)
        self.assertIn("3 codes on 1 page (14 to a sheet, 99.1 × 38.1 mm)", said)
        folder = self.folder / "stalls codes"
        self.assertEqual(sorted(p.name for p in folder.rglob("*.*")), ["01 Cakes.png", "02 Jam.png", "03 Bees.png", "index.csv", "stalls.pdf"])
        self.assertEqual(read_texts(folder / "codes" / "02 Jam.png"), ["https://www.example.org/jam"])
        self.assertEqual([r["File"] for r in rows_of(folder / "index.csv")], ["01 Cakes.png", "02 Jam.png", "03 Bees.png", ""])
        page = next(open_pictures(folder / "stalls.pdf"))
        top = min(y for c in page.read().codes for _, y in c.outline) * page.mm_per_pixel
        self.assertGreater(top, LABELS["L7163"]["y"] + LABELS["L7163"]["dy"])

    def test_strict_makes_nothing(self):
        self.put("stalls.csv", STALLS + "Tea,,1,\n")
        self.assertIn("Nothing was made", self.expect(1, "sheet", "stalls.csv", "--strict"))
        self.assertEqual(os.listdir(), ["stalls.csv"])

    def test_a_saved_job(self):
        self.put("tables.csv", "Table,Room\n4,Back bar\n5,Hall\n")
        self.expect(0, "sheet", "tables.csv", "--pattern", "https://example.org/order?table={Table}", "--sheet", "tent", "--each", "none",
                    "--title", "Room", "-o", "out", "--save-job", "job.json")
        os.rename("out/tables.pdf", "first.pdf")
        self.put("tables.csv", "Table,Room\n6,Loft\n")
        self.expect(0, "sheet", "--job", "job.json")
        self.assertEqual(read_texts("out/tables.pdf"), ["https://example.org/order?table=6"] * 2)
        self.assertIn("Loft", pypdfium2.PdfDocument("out/tables.pdf")[0].get_textpage().get_text_range())
        # Anything typed wins over what was saved.
        self.assertIn("(Square stickers to cut out)", self.expect(0, "sheet", "--job", "job.json", "--sheet", "stickers"))
        self.put("job.json", json.dumps({"colour": "red"}))
        self.assertIn("choices this does not know: colour", self.expect(2, "sheet", "--job", "job.json"))

    def test_other_lists_and_layouts(self):
        self.put("stalls.xlsx", stall_workbook())
        said = self.expect(0, "sheet", "stalls.xlsx", "--custom", "50x20", "2x3", "5x6", "55x22.5", "--outlines", "-o", "out")
        self.assertIn("4 codes on 1 page (your own labels)", said)
        self.put("people.tsv", "Name\tMobile\tClub\nAna Example\t07700 900123\tInvented Club\n")
        self.expect(0, "sheet", "people.tsv", "--sheet", "cards", "-o", "people")
        self.assertIn("TEL;TYPE=CELL:+447700900123", read_texts("people/people.pdf")[0])

    def test_words_no_font_here_can_print(self):
        self.put("stalls.csv", "Stall,Link\n茶,https://example.org/tea\n")
        with mock.patch("quietzone.words._font_files", return_value=[]):
            said = self.expect(1, "sheet", "stalls.csv")
        self.assertIn("Row 2 (茶): no typeface on this computer can print “茶”", said)
        self.assertEqual(read_texts("stalls codes/stalls.pdf"), ["https://example.org/tea"])

    def test_when_it_cannot_run(self):
        self.put("stalls.csv", STALLS)
        self.put("plain.csv", "Colour,Size\nred,4\n")
        self.put("old.xls", b"\xd0\xcf\x11\xe0" * 100)
        for words, say in ((["nowhere.csv"], "Could not read nowhere.csv"), (["old.xls"], "old .xls file"), ([], "Say which list"),
                           (["stalls.csv", "--link", "Address"], "The columns are Stall, Web address, Qty, Price"),
                           (["plain.csv"], "No column of links was found"), (["stalls.csv", "--start", "22"], "only 21 to a page"),
                           (["stalls.csv", "--custom", "60x20", "4x3", "5x5", "62x22"], "do not fit on an A4 page")):
            with self.subTest(words=words):
                self.assertIn(say, self.expect(2, "sheet", *words))
        with mock.patch("quietzone.pdf.FONT_FOLDER", self.folder):
            load_fonts.cache_clear()
            self.assertIn("typeface for printing is missing", self.expect(2, "sheet", "stalls.csv"))


class Proof(InFolder):
    def setUp(self):
        super().setUp()
        self.put("stalls.csv", STALLS)

    def test_a_sheet_against_its_own_list(self):
        self.expect(0, "sheet", "stalls.csv")
        said = self.expect(0, "proof", "stalls.csv", "stalls codes/stalls.pdf", "--csv", "proof.csv")
        self.assertIn("2 of 2 rows are right. 3 codes were read from 1 file.", said)
        self.assertEqual([(r["Result"], r["Found"]) for r in rows_of("proof.csv")], [("there", "2"), ("there", "1")])

    def test_a_designers_mistakes(self):
        poster(("https://www.example.org/cakes", 7, 60, 60), ("https://www.example.org/jan", 7, 700, 60), ("https://other.example/", 7, 60, 1300)).save("proof.pdf", resolution=150)
        said = self.expect(1, "proof", "stalls.csv", "proof.pdf", "--csv", "proof.csv")
        self.assertIn("Too few: Row 2 (Cakes) is there 1 time, not 2.", said)
        self.assertIn("Missing: Row 3 (Jam)", said)
        self.assertIn("proof.pdf, top right opens https://www.example.org/jan\n  It looks meant for Row 3 (Jam)", said)
        self.assertIn("Extra: proof.pdf, bottom left opens https://other.example/, which is not on the list.", said)
        self.assertEqual([r["Result"] for r in rows_of("proof.csv")], ["short", "missing", "wrong", "extra"])

    def test_photos_without_counting_copies(self):
        poster(("https://www.example.org/cakes", 7, 60, 60)).save("one.jpg")
        poster(("https://www.example.org/jam", 7, 60, 60)).save("two.jpg")
        self.expect(1, "proof", "stalls.csv", "one.jpg", "two.jpg")
        self.expect(0, "proof", "stalls.csv", "one.jpg", "two.jpg", "one.jpg", "--ignore-copies")


class Stamp(InFolder):
    def test_a_turned_page_in_a_longer_pdf(self):
        book = PdfWriter()
        for turn in (0, 90):
            book.add_blank_page(595, 842).rotate(turn)
        book.write("poster.pdf")
        before = (self.folder / "poster.pdf").read_bytes()
        said = self.expect(0, "stamp", "poster.pdf", "https://example.org/fair", "--pages", "2", "--at", "top-right", "--mm", "40", "--edge", "8")
        self.assertIn("Wrote poster with code.pdf and read the code back.", said)
        self.assertEqual((self.folder / "poster.pdf").read_bytes(), before)
        first, second = open_pictures("poster with code.pdf")
        self.assertEqual(first.read().codes, [])
        corner = second.read().codes[0].outline[1]
        wide = second.image.width * second.mm_per_pixel
        self.assertAlmostEqual(wide, 297, delta=0.5)
        margin = 8 + 40 / 25 * 4
        self.assertAlmostEqual(wide - corner[0] * second.mm_per_pixel, margin, delta=0.4)
        self.assertAlmostEqual(corner[1] * second.mm_per_pixel, margin, delta=0.4)

    def test_a_picture_at_an_exact_spot(self):
        Image.new("RGB", (1240, 1754), "#8fd8d8").save("flyer.jpg", dpi=(150, 150))
        self.expect(0, "stamp", "flyer.jpg", "example.org", "--x", "100", "--y", "150", "--mm", "30")
        with Image.open("flyer with code.jpg") as picture:
            self.assertEqual(round(picture.info["dpi"][0]), 150)
            x, y = read_picture(np.asarray(picture.convert("L"))).codes[0].outline[0]
        self.assertAlmostEqual(x / 150 * 25.4, 100, delta=0.4)
        self.assertAlmostEqual(y / 150 * 25.4, 150, delta=0.4)

    def test_warnings(self):
        page = Image.new("RGB", (1240, 1754), "white")
        page.paste("#062b45", (900, 1500, 1240, 1600))
        page.save("poster.pdf", resolution=150)
        said = self.expect(1, "stamp", "poster.pdf", "example.org", "--edge", "0", "-o", "new.pdf")
        self.assertIn("covers something already printed", said)
        self.assertIn("very near the edge", said)
        self.assertEqual(len(PdfReader("new.pdf").pages), 1)

    def test_refusals(self):
        Image.new("RGB", (1240, 1754), "white").save("poster.png", dpi=(150, 150))
        for words, say in ((["--mm", "400"], "does not fit"), (["-o", "poster.png"], "write over the original"), (["--x", "4"], "both --x and --y"),
                           (["--mm", "4"], "too few dots"), (["--paper", "none"], "needs its own paper"), (["-o", "x.csv"], "ending in .png")):
            with self.subTest(words=words):
                self.assertIn(say, self.expect(2, "stamp", "poster.png", "example.org", *words))
        self.put("bad.pdf", b"%PDF-1.4\nnothing")
        self.assertIn("damaged or cut short", self.expect(2, "stamp", "bad.pdf", "example.org"))
        self.assertEqual(sorted(os.listdir()), ["bad.pdf", "poster.png"])


class Sites(http.server.BaseHTTPRequestHandler):
    """Stands in for the whole web: it is the proxy the commands are told to
    use, so any name at all ends up here and nothing leaves the computer."""
    seen = []

    def answer(self):
        self.seen.append((self.command, self.path, self.headers["User-Agent"]))
        page = self.path.rsplit("/", 1)[-1]
        to = {"old": "http://example.org/ok", "private": "http://example.org/login?next=private", "away": "http://other.example/ok", "loop": self.path}.get(page)
        if page == "dead":
            self.close_connection = True
            return
        if page == "slow":
            time.sleep(1.6)
        self.send_response(301 if to else {"gone": 404, "busy": 503}.get(page, 405 if page == "shy" and self.command == "HEAD" else 200))
        if to:
            self.send_header("Location", to)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = answer

    def log_message(self, *_):
        pass


class Links(InFolder):
    def setUp(self):
        super().setUp()
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Sites)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        Sites.seen.clear()
        clean = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
        here = f"http://127.0.0.1:{server.server_port}"
        patched = mock.patch.dict(os.environ, {**clean, "http_proxy": here, "https_proxy": here}, clear=True)
        patched.start()
        self.addCleanup(patched.stop)

    def test_a_list_where_all_is_well(self):
        self.put("links.csv", "Name,Link\nA,http://example.org/ok\nB,http://example.org/shy\nC,http://example.org/old\n")
        said = self.expect(0, "links", "links.csv", "--csv", "out.csv")
        self.assertIn("This goes online. It is about to visit 3 addresses", said)
        self.assertIn("It answers after 1 forward, at http://example.org/ok.", said)
        self.assertEqual([(r["Code"], r["Forwards"]) for r in rows_of("out.csv")], [("200", "0"), ("200", "0"), ("200", "1")])
        self.assertIn(("GET", "http://example.org/shy", links.AGENT), Sites.seen)

    def test_what_goes_wrong(self):
        pages = {"gone": "this page is not there", "private": "ends at a sign-in page", "loop": "forwards in circles", "dead": "Nothing answers",
                 "slow": "No answer within 1 second.", "busy": "would not answer this check (code 503)", "away": "It ends up on other.example, not example.org."}
        self.put("links.txt", "\n".join(f"http://example.org/{page}" for page in pages) + "\nhttp://192.168.1.5/menu\n")
        said = self.expect(1, "links", "links.txt", "--timeout", "1")
        for page, say in pages.items():
            with self.subTest(page=page):
                part = said.split(f"\nhttp://example.org/{page}\n")[1].split("\nhttp://")[0]
                self.assertIn(say, part)
        self.assertIn("only works on your own network", said)
        self.assertFalse(any("192.168" in path for _, path, _ in Sites.seen))
        self.assertIn("8 addresses checked. 6 need fixing.", said)

    def test_from_a_poster(self):
        poster(("http://example.org/ok", 6, 60, 60), ("Just words", 6, 600, 60)).save("poster.png")
        self.assertIn("From poster.png, top left", self.expect(0, "links", "poster.png"))
        poster(("Just words", 6, 600, 60)).save("words.png")
        self.assertIn("no web addresses", self.expect(2, "links", "words.png"))

    def test_changes_of_lock_and_bad_certificates(self):
        for start, end, name in (("http://example.org/", "https://example.org/", "to-https"), ("https://example.org/", "http://example.org/", "to-http")):
            v = links.Visit(start, 200, end, [end])
            links.judge_visit(v)
            self.assertEqual([f["id"] for f in v.findings], [name])
        broken = urllib.error.URLError(ssl.SSLCertVerificationError("expired"))
        with mock.patch("quietzone.links._ask", side_effect=broken):
            self.assertIn("security certificate", links.visit("https://example.org/").findings[0]["say"])


class Help(unittest.TestCase):
    def test_every_command_explains_itself(self):
        runner = InFolder()
        self.assertIn("stamp", runner.run_it("--help")[1])
        for name in ("make", "sheet", "check", "proof", "links", "stamp", "watch"):
            code, said = runner.run_it(name, "--help")
            self.assertEqual(code, 0)
            self.assertIn(f"python -m quietzone {name} ", said)
        self.assertEqual(runner.run_it("make", "--mm", "big")[0], 2)
