"""Reading raw PDF bytes: damage, encryption, signatures and repair."""
import io
import unittest

from pypdf import PdfReader

import support
from dottedline.rawpdf import inspect_pdf_bytes, pdf_date_to_iso, repair_pdf, signed_field_names, unescape_pdf_string


class InspectTest(unittest.TestCase):
    def test_a_plain_file(self):
        info = inspect_pdf_bytes(support.sample_bytes("tenancy-agreement.pdf"))
        self.assertTrue(info["isPdf"])
        self.assertEqual((info["version"], info["xrefKind"], info["revisions"], info["problems"]),
                         ("1.7", "table", 1, []))
        self.assertFalse(info["encrypted"])

    def test_damaged_locked_and_not_a_pdf(self):
        self.assertIn("truncated", inspect_pdf_bytes(support.sample_bytes("damaged-letter.pdf"))["problems"])
        self.assertTrue(inspect_pdf_bytes(support.sample_bytes("locked-agreement.pdf"))["encrypted"])
        self.assertEqual(inspect_pdf_bytes(b"hello")["problems"], ["not-pdf"])
        self.assertIn("junk-before-header", inspect_pdf_bytes(b"junk%PDF-1.4\n%%EOF")["problems"])

    def test_an_existing_digital_signature(self):
        sigs = inspect_pdf_bytes(support.sample_bytes("offer-acceptance.pdf"))["signatures"]
        self.assertEqual(len(sigs), 1)
        self.assertEqual(sigs[0]["name"], "Admissions Office, University of Kestrel Vale")
        self.assertEqual(sigs[0]["date"], "2026-12-01T09:30")
        self.assertEqual(sigs[0]["subFilter"], "adbe.pkcs7.detached")
        self.assertTrue(sigs[0]["coversWholeFile"])
        self.assertFalse(sigs[0]["certifies"])

    def test_signed_field_names(self):
        self.assertEqual(signed_field_names(support.sample_bytes("offer-acceptance.pdf")), ["university_signature"])
        self.assertEqual(signed_field_names(support.sample_bytes("sponsorship-agreement.pdf")), [])

    def test_small_parsers(self):
        self.assertEqual(pdf_date_to_iso("D:2026"), "2026-01-01")
        self.assertIsNone(pdf_date_to_iso(None))
        self.assertEqual(unescape_pdf_string(r"a\(b\)\\c\101\n"), "a(b)\\cA\n")


class RepairTest(unittest.TestCase):
    def test_a_cut_off_file_is_rebuilt(self):
        fixed = repair_pdf(support.sample_bytes("damaged-letter.pdf"))
        self.assertEqual((fixed["objects"], fixed["dropped"]), (5, 0))
        reader = PdfReader(io.BytesIO(fixed["bytes"]))
        self.assertEqual(len(reader.pages), 1)
        self.assertIn("volunteer coaching", reader.pages[0].extract_text())

    def test_nothing_to_save(self):
        self.assertIsNone(repair_pdf(b"%PDF-1.4\nno objects at all"))
        self.assertIsNone(repair_pdf(b"%PDF-1.4\n1 0 obj\n<< /Foo 1 >>\nendobj\n"))

    def test_a_missing_catalogue_is_made(self):
        data = (b"%PDF-1.4\n1 0 obj\n<< /Type /Pages /Kids [2 0 R] /Count 1 >>\nendobj\n"
                b"2 0 obj\n<< /Type /Page /Parent 1 0 R /MediaBox [0 0 200 200] >>\nendobj\n")
        fixed = repair_pdf(data)
        self.assertIn(b"3 0 obj\n<< /Type /Catalog /Pages 1 0 R >>", fixed["bytes"])
        self.assertEqual(len(PdfReader(io.BytesIO(fixed["bytes"])).pages), 1)


if __name__ == "__main__":
    unittest.main()
