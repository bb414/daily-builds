"""Checking signed copies, and catching copies changed after signing."""
import io
import os
import unittest
import zlib

from pypdf import PdfReader
from pypdf.generic import ArrayObject, IndirectObject, NameObject

import support
from dottedline.rawpdf import inspect_pdf_bytes
from dottedline.sign import Options, sign_bytes
from dottedline.verify import summary_lines, verify


def signed_sample(name="tenancy-agreement.pdf", role="Tenant"):
    raw = support.sample_bytes(name)
    return raw, sign_bytes(raw, name, support.sample_kit(), Options(role=role, when=support.WHEN))[0]


def append_update(data, objects):
    """Add an incremental update that defines `objects` ({number: body bytes})."""
    reader = PdfReader(io.BytesIO(data))
    root, info = reader.trailer.raw_get("/Root"), reader.trailer.raw_get("/Info")
    size = max(int(reader.trailer["/Size"]), max(objects) + 1)
    out, entries = bytearray(data), []
    for num, body in sorted(objects.items()):
        entries.append((num, len(out)))
        out += b"%d 0 obj\n" % num + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n" + b"".join(b"%d 1\n%010d 00000 n\r\n" % e for e in entries)
    out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R /Prev %d >>\nstartxref\n%d\n%%%%EOF\n" % (
        size, root.idnum, info.idnum, inspect_pdf_bytes(data)["startxref"], xref)
    return bytes(out)


def stream(text):
    data = zlib.compress(text)
    return b"<< /Filter /FlateDecode /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"


def check(test, data, original=None):
    with support.TempDir() as d:
        path = os.path.join(d, "signed.pdf")
        with open(path, "wb") as f:
            f.write(data)
        orig_path = None
        if original is not None:
            orig_path = os.path.join(d, "original.pdf")
            with open(orig_path, "wb") as f:
                f.write(original)
        return verify(path, orig_path)


def texts(rep, section):
    return [c["text"] for c in rep.data[section] if c["ok"] is False]


class VerifyTest(unittest.TestCase):
    def test_a_signed_copy_checks_out(self):
        raw, signed = signed_sample()
        for original in (None, raw):
            rep = check(self, signed, original)
            self.assertTrue(rep.ok, rep.data)
            pages = [c["text"] for c in rep.data["pages"]]
            self.assertEqual(pages[0], "Page 1: original content kept, 1 addition.")
            self.assertEqual(len(pages), 7)
            replaced = [r["what"] for r in rep.data["update"]["replaced"]]
            self.assertIn("page 5", replaced)
            self.assertIn("the document information (where the record is kept)", replaced)
            added = {a["what"] for a in rep.data["update"]["added"]}
            self.assertEqual(added, {"content stream", "font"})
            self.assertEqual([w["after"] for w in rep.data["wording"]], ["13/12/2026", "Alex Morgan"])
        labels = dict(summary_lines(rep))
        self.assertEqual(labels["Signed by"], "Alex Morgan")
        self.assertIn("7 pages", labels["Document"])

    def test_form_fields_and_an_existing_signature(self):
        for name, role in (("sponsorship-agreement.pdf", "Society"), ("offer-acceptance.pdf", None)):
            raw, signed = signed_sample(name, role)
            rep = check(self, signed, raw)
            self.assertTrue(rep.ok, rep.data)

    def test_a_changed_byte_in_the_original_is_caught(self):
        raw, signed = signed_sample()
        reader = PdfReader(io.BytesIO(raw))
        content = reader.pages[0].raw_get("/Contents").idnum
        at = raw.index(b"stream", raw.index(b"\n%d 0 obj" % content)) + 30
        tampered = signed[:at] + bytes([signed[at] ^ 0x20]) + signed[at + 1:]
        rep = check(self, tampered)
        self.assertFalse(rep.ok)
        self.assertIn("has been changed since signing", " ".join(texts(rep, "checks")))
        rep = check(self, tampered, raw)
        self.assertFalse(rep.ok)
        self.assertIn("not a byte-for-byte prefix", " ".join(texts(rep, "checks")))

    def test_redefining_original_content_in_a_later_update_is_caught(self):
        raw, signed = signed_sample()
        content = PdfReader(io.BytesIO(raw)).pages[0].raw_get("/Contents").idnum
        forged = append_update(signed, {content: stream(b"BT /F1 10.5 Tf 186 600 Td (Rent 999 per month) Tj ET")})
        rep = check(self, forged)
        self.assertFalse(rep.ok)
        self.assertIn("Page 1: its original content (object %d) was redefined in the update." % content,
                      texts(rep, "pages"))
        self.assertTrue(any(w["type"] in ("removed", "changed") for w in rep.data["wording"]))

    def test_new_drawing_outside_the_signing_places_is_caught(self):
        raw, signed = signed_sample()
        reader = PdfReader(io.BytesIO(signed))
        page = reader.pages[6]
        new = int(reader.trailer["/Size"])
        page[NameObject("/Contents")] = ArrayObject(list(page.raw_get("/Contents")) + [IndirectObject(new, 0, reader)])
        body = io.BytesIO()
        page.write_to_stream(body)
        forged = append_update(signed, {page.indirect_reference.idnum: body.getvalue(),
                                        new: stream(b"BT /F1 12 Tf 300 400 Td (Deposit waived) Tj ET")})
        rep = check(self, forged, raw)
        self.assertFalse(rep.ok)
        self.assertIn("Page 7: original content kept, but the update draws outside the places the record lists.",
                      texts(rep, "pages"))
        self.assertIn('Page 7: added "Deposit waived", outside the signing places.', texts(rep, "wording"))

    def test_a_large_addition_over_a_signing_place_is_caught(self):
        raw, signed = signed_sample()
        reader = PdfReader(io.BytesIO(signed))
        page = reader.pages[6]
        new = int(reader.trailer["/Size"])
        page[NameObject("/Contents")] = ArrayObject(list(page.raw_get("/Contents")) + [IndirectObject(new, 0, reader)])
        body = io.BytesIO()
        page.write_to_stream(body)
        lines = b" ".join(b"1 0 0 1 60 %d Tm (The Tenant also agrees to pay a fee of 500 on leaving.) Tj" % y
                          for y in range(700, 600, -12))
        forged = append_update(signed, {page.indirect_reference.idnum: body.getvalue(),
                                        new: stream(b"BT /F1 12 Tf " + lines + b" ET")})
        rep = check(self, forged, raw)
        self.assertFalse(rep.ok)
        self.assertTrue(any("outside the signing places" in t for t in texts(rep, "wording")))

    def test_files_without_a_record_or_written_anew(self):
        rep = verify(support.sample("tenancy-agreement.pdf"))
        self.assertFalse(rep.ok)
        self.assertEqual(texts(rep, "checks"), ["There is no Dotted line signing record in this file."])
        raw = support.sample_bytes("damaged-letter.pdf")
        signed = sign_bytes(raw, "damaged-letter.pdf", support.sample_kit(), Options(when=support.WHEN))[0]
        rep = check(self, signed)
        self.assertTrue(rep.ok)
        self.assertIn("written as a new file", rep.data["checks"][0]["text"])
        rep = check(self, signed, raw)
        self.assertTrue(rep.ok, rep.data)
        self.assertEqual([w["after"] for w in rep.data["wording"]], ["13/12/2026"])
        self.assertEqual(check(self, signed, support.sample_bytes("tenancy-agreement.pdf")).ok, False)


if __name__ == "__main__":
    unittest.main()
