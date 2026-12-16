"""Making, drawing and reading codes, without the browser to compare with."""

import io
import unittest

import numpy as np
import pypdfium2
from PIL import Image
from pypdf import PdfReader

from quietzone.check import easy_distance, judge_code, measure_code, say_distance, say_mm, size_for_distance
from quietzone.decode import decode_bytes, read_message, read_picture
from quietzone.draw import best_logo_share, code_image, code_svg, coverage, data_uri, draw_code, judge_colours, plain_print
from quietzone.encode import TooLong, make_code
from quietzone.pdf import load_fonts
from quietzone.sheets import LABELS, PIECES, Piece, layout_sheets, pages_pdf

from .helpers import greys, photograph, poster


class Encoding(unittest.TestCase):
    def test_the_standard_example(self):
        # Worked through in the standard itself: version 1-M, sixteen codewords.
        code = make_code("01234567", "M", boost=False)
        self.assertEqual((code.version, code.level, code.size), (1, "M", 21))
        self.assertEqual([s.mode for s in code.segments], ["N"])
        self.assertEqual(code.bits_used, 41)

    def test_boost_only_raises_the_level_for_free(self):
        plain, boosted = make_code("HELLO", "L", boost=False), make_code("HELLO", "L")
        self.assertEqual((plain.version, plain.level), (1, "L"))
        self.assertEqual((boosted.version, boosted.level), (1, "H"))

    def test_the_limits(self):
        self.assertEqual(make_code("7" * 7089, "L").version, 40)
        with self.assertRaisesRegex(TooLong, "2,954 characters, when the limit at this repair level is about 2,953"):
            make_code("x" * 2954, "L")
        with self.assertRaisesRegex(ValueError, "nothing to put in"):
            make_code("")

    def test_every_version_reads_back(self):
        for version in range(1, 41):
            text = f"Version {version} ☕"
            with self.subTest(version=version):
                found = read_picture(plain_print(make_code(text, min_version=version), 4, 4), quick=True).codes
                self.assertEqual([(c.text, c.version) for c in found], [(text, version)])


class Drawing(unittest.TestCase):
    def setUp(self):
        self.code = make_code("https://example.org/drawing", "Q")

    def test_every_shape_fills_the_right_modules(self):
        want = np.pad(self.code.grid, 4) == 1
        n = len(want)
        tips = [4, 5, 9, 10, n - 11, n - 10, n - 6, n - 5]
        rounded = np.zeros(want.shape, bool)
        rounded[np.ix_(tips, tips)] = True
        for shape in ("square", "soft", "dot", "tile"):
            for corner in ("square", "round", "soft"):
                with self.subTest(shape=shape, corner=corner):
                    cover = coverage(draw_code(self.code, {"shape": shape, "corner": corner}).shapes[0]["cmds"], self.code.size + 8, 5)
                    wrong = (cover[2::5, 2::5] > 0.5) != want
                    # Rounding takes the very tips off the three corner squares.
                    self.assertFalse((wrong & ~rounded if corner != "square" else wrong).any())

    def test_svg_is_the_size_asked_for(self):
        svg = code_svg(draw_code(self.code), 50, "Tea & <cake>")
        self.assertIn(f'width="{50 / self.code.size * (self.code.size + 8):.3f}'.rstrip("0"), svg)
        self.assertIn("<title>Tea &amp; &lt;cake&gt;</title>", svg)

    def test_a_logo_leaves_repairs_to_spare(self):
        held = io.BytesIO()
        Image.new("RGB", (80, 40), "#d7261e").save(held, "PNG")
        code = make_code("https://example.org/drawing", "H")
        share = best_logo_share(code)
        self.assertGreater(share, 0.1)
        picture = code_image(code, 8, style={"logo": data_uri(held.getvalue(), "png"), "logo_size": share, "logo_ratio": 2})
        found = read_picture(greys(picture)).codes[0]
        self.assertEqual(found.text, code.text)
        self.assertLessEqual(max(found.damage), found.repairs / 2)

    def test_clear_paper(self):
        picture = code_image(self.code, 3, paper="none")
        self.assertEqual(picture.getpixel((0, 0))[3], 0)
        self.assertEqual(picture.getpixel((13, 13)), (11, 46, 74, 255))

    def test_colours(self):
        self.assertEqual([judge_colours(ink, paper)[1] for ink, paper in (
            ("#000", "#fff"), ("#777", "#ccc"), ("#ccc", "#fff"), ("#eee", "#fff"), ("#fff", "#062b45"), ("#000", "none"))],
            ["strong", "fair", "weak", "stop", "flipped", "strong"])


class Reading(unittest.TestCase):
    def test_turned_and_leaning_photos(self):
        for seed, angle in enumerate((0, 0.4, 1.2, 2.5, 3.1, 4.4, 5.6)):
            code = make_code(f"https://example.org/photo/{seed}", min_version=1 + seed)
            with self.subTest(angle=angle):
                found = read_picture(photograph(code, (700, 560), seed, angle)).codes
                self.assertEqual([c.text for c in found], [code.text])

    def test_a_torn_corner_is_repaired(self):
        code = make_code("https://example.org/torn", "Q", min_version=4)
        page = poster((code.text, 8, 100, 100), size=(600, 600))
        torn = code_image(code, 8)
        torn.paste("white", (torn.width - 100, torn.height - 100, torn.width, torn.height))
        page.paste(torn, (100, 100))
        found = read_picture(greys(page)).codes[0]
        self.assertEqual(found.text, code.text)
        self.assertGreater(sum(found.damage), 0)
        self.assertIn("worn", [j["id"] for j in judge_code(found, measure_code(greys(page), found))])

    def test_a_torn_off_square_cannot_be_read(self):
        page = poster(("https://example.org/torn", 8, 100, 100), size=(600, 600))
        page.paste("white", (100, 100, 200, 200))
        self.assertEqual(read_picture(greys(page)).codes, [])

    def test_light_on_dark_and_back_to_front(self):
        page = greys(poster(("https://example.org/window", 8, 60, 60), size=(420, 420)))
        light = read_picture(255 - page).codes[0]
        back = read_picture(page[:, ::-1].copy()).codes[0]
        self.assertEqual((light.text, light.flipped, light.mirrored), ("https://example.org/window", True, False))
        self.assertEqual((back.text, back.flipped, back.mirrored), ("https://example.org/window", False, True))
        self.assertEqual([j["id"] for j in judge_code(light, measure_code(255 - page, light))], ["flipped"])
        # Only being back to front is wrong with it, not its contrast.
        self.assertEqual([j["id"] for j in judge_code(back, measure_code(page[:, ::-1], back))], ["mirrored"])

    def test_perfect_codes_have_nothing_wrong_with_them(self):
        for version in (1, 2, 3, 4, 7, 12):
            for side in (333, 478, 601):
                page = Image.new("L", (side + 40, side + 40), 255)
                page.paste(code_image(make_code("Fine", min_version=version), 12).convert("L").resize((side, side), Image.Resampling.LANCZOS), (20, 20))
                found = read_picture(np.asarray(page)).codes[0]
                with self.subTest(version=version, side=side):
                    self.assertEqual(judge_code(found, measure_code(np.asarray(page), found)), [])
                    self.assertAlmostEqual(found.outline[2][0], 20 + side * (1 - 4 / (found.size + 8)), delta=side / found.size * 0.25)

    def test_the_margin_is_measured(self):
        for quiet, level in ((4, None), (2, "note"), (1, "fix"), (0, "fix")):
            page = Image.new("RGB", (500, 500), "#404040")
            page.paste(code_image(make_code("Margin"), 10, quiet, ink="#000000"), (100, 100))
            found = read_picture(greys(page)).codes[0]
            said = {j["id"]: j["level"] for j in judge_code(found, measure_code(greys(page), found))}
            with self.subTest(quiet=quiet):
                self.assertEqual(said.get("margin"), level)

    def test_a_full_sheet_of_small_labels(self):
        items = [Piece(draw_code(make_code(f"https://example.org/item/{i:03d}"))) for i in range(65)]
        raw = pages_pdf(layout_sheets(items, "L7651", load_fonts()).pages, load_fonts())
        found = read_picture(greys(pypdfium2.PdfDocument(raw)[0].render(scale=200 / 72).to_pil())).codes
        self.assertEqual(sorted(c.text for c in found), [f"https://example.org/item/{i:03d}" for i in range(65)])

    def test_other_character_sets(self):
        self.assertEqual(decode_bytes("naïve".encode("cp1252")), "naïve")
        self.assertEqual(decode_bytes("日本".encode("cp932")), "日本")
        self.assertEqual(decode_bytes("Привет".encode("cp1251"), "cp1251"), "Привет")
        self.assertEqual(decode_bytes(b"\x81a", "cp1252"), "\x81a")

    def test_marks_inside_the_message(self):
        def pack(*parts):
            bits = "".join(format(value, f"0{size}b") for value, size in parts)
            return int(bits.ljust(-(-len(bits) // 8) * 8, "0"), 2).to_bytes(-(-len(bits) // 8), "big")
        # Part two of three, then a named character set, then bytes in it.
        text, said = read_message(pack((3, 4), (1, 4), (2, 4), (77, 8), (7, 4), (22, 8), (4, 4), (2, 8), (0xCF, 8), (0xF0, 8), (0, 4)), 1)
        self.assertEqual((text, said["series"], said["eci"]), ("Пр", {"part": 2, "of": 3, "check": 77}, "cp1251"))
        # The shop-barcode kind, where % stands for a separator and %% for itself.
        text, said = read_message(pack((5, 4), (2, 4), (5, 9), (10 * 45 + 38, 11), (11 * 45 + 38, 11), (38, 6), (0, 4)), 1)
        self.assertEqual((text, said["gs1"]), ("A\x1dB%", True))


class Distances(unittest.TestCase):
    def test_distance_and_size_agree(self):
        self.assertAlmostEqual(size_for_distance(easy_distance(40, 29), 29), 40)
        self.assertEqual([say_distance(v) for v in (404, 994, 995, 1250, 2000, 12345)], ["40 cm", "99 cm", "99 cm", "1.2 m", "2 m", "12.3 m"])
        self.assertEqual([say_mm(v) for v in (4.26, 12.5, 999, 1000, 1125, 1250)], ["4.3 mm", "13 mm", "999 mm", "1.0 m", "1.13 m", "1.25 m"])


class Printing(unittest.TestCase):
    """The PDF writer and the sheets, opened with two other people's readers."""

    def sheet(self, name, count=2, **how):
        fonts = load_fonts()
        items = [Piece(draw_code(make_code(f"https://example.org/{i}")), f"Stall {i}", "Příliš žluťoučký", "#062b45") for i in range(count)]
        made = layout_sheets(items, name, fonts, **how)
        return made, pages_pdf(made.pages, fonts, "Tést ✓")

    def test_opens_elsewhere_and_says_the_right_things(self):
        _, raw = self.sheet("L7160")
        book = PdfReader(io.BytesIO(raw), strict=True)
        self.assertEqual(book.metadata.title, "Tést ✓")
        self.assertEqual(book.trailer["/Root"]["/ViewerPreferences"]["/PrintScaling"], "/None")
        self.assertEqual([round(float(v) / 72 * 25.4) for v in book.pages[0].mediabox[2:]], [210, 297])
        words = " ".join(book.pages[0].extract_text().split())
        self.assertIn("Stall 0", words)
        self.assertIn("žluťoučký", words)
        self.assertIn("žluťoučký", pypdfium2.PdfDocument(raw)[0].get_textpage().get_text_range())

    def test_codes_land_on_their_labels(self):
        made, raw = self.sheet("L7163", 5, start=10)
        self.assertEqual((len(made.pages), made.pages[0].used), (1, [9, 10, 11, 12, 13]))
        label = LABELS["L7163"]
        page = greys(pypdfium2.PdfDocument(raw)[0].render(scale=200 / 72).to_pil())
        for i, found in enumerate(sorted(read_picture(page).codes, key=lambda c: c.text)):
            row, column = divmod(9 + i, 2)
            x, y = (v / 200 * 25.4 for v in found.outline[0])
            left, top = label["x"] + column * label["dx"], label["y"] + row * label["dy"]
            self.assertEqual(found.text, f"https://example.org/{i}")
            self.assertTrue(left < x < left + label["w"] / 2 and top < y < top + label["h"] / 2, (i, x, y))
            width = (found.outline[1][0] - found.outline[0][0]) / 200 * 25.4
            self.assertAlmostEqual(width, made.code_mm, delta=0.3)

    def test_every_piece_prints_and_reads(self):
        for name in PIECES:
            made, raw = self.sheet(name, 1)
            with self.subTest(piece=name):
                found = read_picture(greys(pypdfium2.PdfDocument(raw)[0].render(scale=150 / 72).to_pil())).codes
                # A folded card carries its code on both faces.
                self.assertEqual([c.text for c in found], ["https://example.org/0"] * (2 if name == "tent" else 1))
                self.assertGreater(made.code_mm, 20)

    def test_labels_run_on_to_new_pages(self):
        made, raw = self.sheet("L7165", 10, start=8)
        self.assertEqual([p.used for p in made.pages], [[7], [0, 1, 2, 3, 4, 5, 6, 7], [0]])
        self.assertEqual(len(PdfReader(io.BytesIO(raw)).pages), 3)
        with self.assertRaisesRegex(ValueError, "no sheet called L9999"):
            self.sheet("L9999")
