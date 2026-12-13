"""Reading pages with pypdf: text items as pdf.js makes them, fonts, fields."""
import io
import unittest
import zlib

from pypdf import PdfReader

import support
from dottedline.extract import (CORE_FONT_METRICS, Font, field_name, painted_boxes, parse_to_unicode, read_page,
                                terminal_field)

HELV = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
TIMES_BOLD = "<< /Type /Font /Subtype /Type1 /BaseFont /Times-Bold /Encoding /WinAnsiEncoding >>"
CMAP = (b"/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n1 begincodespacerange <0000> <FFFF> "
        b"endcodespacerange\n2 beginbfchar <0001> <0048> <0002> <0069> endbfchar\n"
        b"1 beginbfrange <0003> <0004> <0041> endbfrange\n1 beginbfrange <0010> <0011> [<0078> <00790307>] "
        b"endbfrange\nendcmap")


def make_pdf(content, resources, extra=(), page_extra=""):
    """A one-page PDF. extra: more object bodies, numbered from 5 on."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents 4 0 R /Resources %s %s >>"
            % (resources, page_extra)]
    data = zlib.compress(content.encode("latin-1"))
    objs.append(b"<< /Filter /FlateDecode /Length %d >>\nstream\n" % len(data) + data + b"\nendstream")
    objs += list(extra)
    out, offsets = bytearray(b"%PDF-1.7\n"), []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + (body if isinstance(body, bytes) else body.encode("latin-1")) + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return PdfReader(io.BytesIO(bytes(out)))


def items_of(reader):
    return read_page(reader.pages[0])["items"]


def rounded(items):
    return [(it["str"], round(it["x"], 3), round(it["base"], 3), it["size"], round(it["w"], 3)) for it in items]


class TextItemTest(unittest.TestCase):
    def test_items_join_and_split_as_pdfjs_does(self):
        content = ("BT /F1 10 Tf 50 700 Td (Hello) Tj ET BT /F1 10 Tf 76 700 Td (World) Tj ET "
                   "BT /F1 10 Tf 50 680 Td (Gap) Tj ET BT /F1 10 Tf 72 680 Td (Next) Tj ET "
                   "BT /F1 10 Tf 50 660 Td (A    B   C  D) Tj ET "
                   "BT /F1 10 Tf 50 640 Td [(Ke) 200 (rn) -600 (ed)] TJ ET "
                   "BT /F1 10 Tf 50 620 Td (  lead and trail  ) Tj ET "
                   "BT /F1 10 Tf 2 Tc 2 0 0 1 50 580 Tm (Wide) Tj ET "
                   "BT /F1 10 Tf 50 560 Td (Same) Tj /F1 12 Tf ( size) Tj ET")
        reader = make_pdf(content, "<< /Font << /F1 5 0 R >> >>", [HELV])
        # What pdf.js gives for the same page (see tests/dump_model.js's extract).
        self.assertEqual(rounded(items_of(reader)), [
            ("Hello World", 50, 100, 10, 52.11), ("Gap Next", 50, 120, 10, 42.56), ("A", 50, 140, 10, 6.67),
            ("B", 67.79, 140, 10, 6.67), ("C D", 82.8, 140, 10, 20), ("Kern ed", 50, 160, 10, 36.24),
            ("lead and trail", 55.56, 180, 10, 57.25), ("W i d e", 50, 220, 10, 57.56),
            ("S a m e", 50, 240, 10, 32.12), ("s i z e", 89.456, 240, 12, 27.336)])

    @unittest.skipUnless(CORE_FONT_METRICS, "this pypdf release has no metrics for the standard fonts")
    def test_standard_font_widths(self):
        reader = make_pdf("BT /F2 12 Tf 2 Tc 50 600 Td (Bold Times) Tj ET", "<< /Font << /F2 5 0 R >> >>",
                          [TIMES_BOLD])
        self.assertEqual(rounded(items_of(reader)), [("B o l d T i m e s", 50, 200, 12, 76.344)])

    def test_text_in_a_form_xobject_and_a_scaled_matrix(self):
        form = b"<< /Type /XObject /Subtype /Form /BBox [0 0 600 800] /Matrix [1 0 0 1 100 0] /Length 39 >>\n" \
               b"stream\nBT /F1 12 Tf 10 300 Td (Inside) Tj ET\nendstream"
        reader = make_pdf("q 2 0 0 2 0 0 cm BT /F1 10 Tf 10 10 Td (Big) Tj ET Q /Fm Do",
                          "<< /Font << /F1 5 0 R >> /XObject << /Fm 6 0 R >> >>", [HELV, form])
        got = [(it["str"], it["x"], it["base"], it["size"]) for it in items_of(reader)]
        self.assertEqual(got, [("Big", 20, 780, 20), ("Inside", 110, 500, 12)])

    def test_composite_and_re_encoded_fonts(self):
        type0 = "<< /Type /Font /Subtype /Type0 /BaseFont /Test /Encoding /Identity-H " \
                "/DescendantFonts [6 0 R] /ToUnicode 7 0 R >>"
        cid = "<< /Type /Font /Subtype /CIDFontType2 /BaseFont /Test /DW 1000 /W [1 [500 250] 3 4 600] >>"
        cmap = b"<< /Length %d >>\nstream\n" % len(CMAP) + CMAP + b"\nendstream"
        simple = ("<< /Type /Font /Subtype /Type1 /BaseFont /Custom /FirstChar 65 /Widths [400 300] "
                  "/Encoding << /BaseEncoding /WinAnsiEncoding /Differences [65 /eacute /uni0141] >> >>")
        reader = make_pdf("BT /F3 10 Tf 50 500 Td <000100020003> Tj ET BT /F4 10 Tf 50 400 Td (AB) Tj ET",
                          "<< /Font << /F3 5 0 R /F4 8 0 R >> >>", [type0, cid, cmap, simple])
        got = [(it["str"], it["w"]) for it in items_of(reader)]
        self.assertEqual(got, [("HiA", 13.5), ("éŁ", 7.0)])

    def test_cmap_ranges_and_arrays(self):
        class Stream:
            def get_data(self):
                return CMAP
        cmap = parse_to_unicode(Stream())
        self.assertEqual((cmap[1], cmap[3], cmap[4], cmap[0x10], cmap[0x11]), ("H", "A", "B", "x", "ẏ"))
        font = Font({"/Subtype": "/Type1", "/BaseFont": "/Courier"})
        self.assertEqual(font.decode(b"a "), [("a", 600, False), (" ", 600, True)])


class FieldTest(unittest.TestCase):
    def test_widgets_with_parents_and_values(self):
        parent = "<< /FT /Sig /T (tenant) /Kids [6 0 R] /V 7 0 R >>"
        widget = "<< /Type /Annot /Subtype /Widget /Parent 5 0 R /T (signature) /Rect [100 100 300 140] >>"
        text = "<< /Type /Annot /Subtype /Widget /FT /Tx /T (landlord_date) /Rect [300 50 400 66] >>"
        link = "<< /Type /Annot /Subtype /Link /Rect [0 0 10 10] >>"
        reader = make_pdf("", "<< >>", [parent, widget, "<< /Type /Sig >>", text, link],
                          page_extra="/Annots [6 0 R 8 0 R 9 0 R]")
        fields = read_page(reader.pages[0])["fields"]
        self.assertEqual([(f["type"], f["name"], f["signed"], f["annot"]) for f in fields],
                         [("Sig", "tenant.signature", True, 0), ("Tx", "landlord_date", False, 1)])
        self.assertEqual(fields[0]["box"], {"x": 100, "y": 660, "w": 200, "h": 40})
        widget_obj = reader.pages[0]["/Annots"][0].get_object()
        self.assertEqual(field_name(widget_obj), "tenant.signature")
        self.assertIs(terminal_field(widget_obj), widget_obj)


class PaintTest(unittest.TestCase):
    def test_painted_boxes_in_display_space(self):
        image = b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray " \
                b"/BitsPerComponent 8 /Length 1 >>\nstream\n\x00\nendstream"
        reader = make_pdf("0 0 1 rg 10 20 30 40 re f 4 w 100 700 m 200 700 l S q 50 0 0 25 300 400 cm /Im Do Q "
                          "50 50 m 60 60 l n", "<< /XObject << /Im 5 0 R >> >>", [image])
        page = reader.pages[0]
        boxes = painted_boxes(page["/Contents"], page["/Resources"], read_page(page)["g"])
        self.assertEqual(boxes, [{"x": 10, "y": 740, "w": 30, "h": 40}, {"x": 98, "y": 98, "w": 104, "h": 4},
                                 {"x": 300, "y": 375, "w": 50, "h": 25}])

    def test_the_sample_pages(self):
        reader = PdfReader(support.sample("tenancy-agreement.pdf"))
        page = read_page(reader.pages[4])
        self.assertEqual((page["W"], page["H"], page["g"]["rotate"]), (782, 555, 90))
        first = page["items"][0]
        self.assertEqual((first["str"], first["x"], first["base"], first["size"]), ("Schedule of contents", 50, 60, 17))
        self.assertTrue(page["hasText"])


if __name__ == "__main__":
    unittest.main()
