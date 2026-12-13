"""The overlay writer: a standalone PDF of marks that renders where it should."""
import io
import os
import unittest

from PIL import Image
from pypdf import PdfReader

import support
from dottedline.geometry import page_geom
from dottedline.kit import data_url_from_png
from dottedline.overlay import OverlayDocument, draw_mark, draw_record_page, num, pdf_text, text_picture
from dottedline.record import build_record, record_page_lines

A4 = [0, 0, 595.28, 841.89]
BOX = {"x": 100, "y": 100, "w": 160, "h": 40}


def photo_kit():
    buf = io.BytesIO()
    img = Image.new("RGBA", (90, 30), (0, 0, 0, 0))
    img.paste((0, 0, 0, 255), (5, 10, 85, 20))
    img.save(buf, "PNG")
    kit = dict(support.sample_kit())
    kit["signature"] = {"type": "image", "png": data_url_from_png(buf.getvalue()), "w": 90, "h": 30}
    return kit


class WriterTest(unittest.TestCase):
    def test_numbers_and_strings(self):
        self.assertEqual([num(v) for v in (1.0, 0.5, -0.00001, 12.34567)], ["1", "0.5", "0", "12.3457"])
        self.assertEqual(pdf_text("(a\\b) £€"), "(\\(a\\\\b\\) \\243\\200)")

    def test_the_overlay_is_a_readable_pdf(self):
        doc = OverlayDocument()
        g = page_geom([20, 30, 575, 812], 90)
        d = doc.new_page(g, [0, 0, 595.28, 841.89], taken={"/DLFont1"})
        notes = draw_mark(d, dict(BOX, kind="name", page=0), support.sample_kit(), support.WHEN)
        self.assertEqual(notes, [])
        reader = PdfReader(io.BytesIO(doc.to_bytes()))
        page = reader.pages[0]
        self.assertEqual(page["/Rotate"], 90)
        self.assertEqual([float(v) for v in page["/CropBox"]], [20, 30, 575, 812])
        self.assertEqual(list(page["/Resources"]["/Font"]), ["/DLFont2"])
        self.assertIn("Alex Morgan", page.extract_text())
        self.assertEqual(len(reader.trailer["/Root"]["/DottedLineWrap"]), 2)

    def test_pictures_share_one_image_with_a_soft_mask(self):
        doc, kit = OverlayDocument(), photo_kit()
        g = page_geom(A4, 0)
        for page in range(3):
            draw_mark(doc.new_page(g, A4), dict(BOX, kind="signature", page=page), kit, support.WHEN)
        reader = PdfReader(io.BytesIO(doc.to_bytes()))
        refs = {p["/Resources"]["/XObject"].raw_get("/DLImg1").idnum for p in reader.pages}
        self.assertEqual(len(refs), 1)
        image = reader.get_object(refs.pop())
        self.assertEqual((image["/Width"], image["/Height"]), (90, 30))
        self.assertEqual(image["/SMask"].get_object()["/ColorSpace"], "/DeviceGray")


@unittest.skipUnless(support.have("pdftoppm"), "pdftoppm is not installed")
class RenderTest(unittest.TestCase):
    def render_overlay(self, doc, page=1):
        with support.TempDir() as d:
            path = os.path.join(d, "overlay.pdf")
            with open(path, "wb") as f:
                f.write(doc.to_bytes())
            return support.render(path, page)

    def test_every_kind_of_mark_lands_in_its_box_on_every_rotation(self):
        kit = support.sample_kit()
        for rotate in (0, 90, 180, 270):
            doc = OverlayDocument()
            g = page_geom([20, 30, 575, 812], rotate)
            d = doc.new_page(g, [0, 0, 595.28, 841.89])
            boxes = {"signature": {"x": 60, "y": 60, "w": 160, "h": 40},
                     "initials": {"x": 300, "y": 60, "w": 48, "h": 19},
                     "date": {"x": 60, "y": 200, "w": 90, "h": 14}, "name": {"x": 300, "y": 200, "w": 140, "h": 14}}
            for kind, box in boxes.items():
                draw_mark(d, dict(box, kind=kind, page=0), kit, support.WHEN)
            img = self.render_overlay(doc)
            self.assertEqual(img.size, (round(g["W"]), round(g["H"])))
            for kind, box in boxes.items():
                self.assertGreater(support.ink_pixels(img, box), 10, "%s at %d degrees" % (kind, rotate))
            self.assertEqual(support.ink_pixels(img, {"x": 60, "y": 300, "w": 300, "h": 200}), 0)

    def test_photo_art_and_text_helvetica_cannot_show(self):
        kit = photo_kit()
        kit["name"] = "Łukasz Żółć"
        doc = OverlayDocument()
        d = doc.new_page(page_geom(A4, 0), A4)
        draw_mark(d, dict(BOX, kind="signature", page=0), kit, support.WHEN)
        name_box = {"x": 100, "y": 300, "w": 140, "h": 14}
        notes = draw_mark(d, dict(name_box, kind="name", page=0), kit, support.WHEN)
        self.assertIn("drawn as a picture", notes[0])
        img = self.render_overlay(doc)
        self.assertGreater(support.ink_pixels(img, BOX), 100)
        self.assertGreater(support.ink_pixels(img, name_box), 10)

    def test_the_record_page(self):
        doc = OverlayDocument()
        record = build_record({"name": "a.pdf", "sha256": "0" * 64, "pageCount": 2, "size": 100},
                              [{"page": 0, "kind": "signature", "x": 1, "y": 2, "w": 3, "h": 4}],
                              {"name": "Łukasz"}, support.WHEN, "append")
        draw_record_page(doc, record_page_lines(record))
        reader = PdfReader(io.BytesIO(doc.to_bytes()))
        text = reader.pages[0].extract_text()
        self.assertIn("Signing record", text)
        self.assertIn("Signature on page 1", text)
        self.assertGreater(text_picture("Łukasz", 10, "#1a1a1f").width, 50)


if __name__ == "__main__":
    unittest.main()
