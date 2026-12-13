"""The signing record: building, embedding, reading and describing it."""
import json
import unittest

import support
from dottedline.record import (SIMPLE_NOTE, build_record, describe_marks, range_text, read_record, record_hex_bytes,
                               record_json, record_page_lines, signed_on_text)

MARKS = [{"page": 0, "kind": "initials", "x": 124.04, "y": 780.89, "w": 48.04, "h": 19},
         {"page": 1, "kind": "initials", "x": 124, "y": 780.89, "w": 48.04, "h": 19},
         {"page": 2, "kind": "initials", "x": 124, "y": 780.89, "w": 48.04, "h": 19},
         {"page": 6, "kind": "signature", "x": 120, "y": 150.89, "w": 168, "h": 40},
         {"page": 6, "kind": "date", "x": 365, "y": 173.39, "w": 81.57, "h": 14}]
DOC = {"name": "tenancy-agreement.pdf", "sha256": "ab" * 32, "pageCount": 7, "size": 7728}


class RecordTest(unittest.TestCase):
    def test_build(self):
        rec = build_record(DOC, MARKS, {"name": "Alex Morgan"}, support.WHEN, "append")
        self.assertEqual(rec["format"], "dotted-line-record")
        self.assertEqual(rec["document"], {"name": "tenancy-agreement.pdf", "sha256": "ab" * 32, "pages": 7,
                                           "bytes": 7728})
        self.assertEqual(rec["marks"][0], {"page": 1, "kind": "initials", "box": [124, 780.9, 48, 19]})
        self.assertTrue(rec["signedAt"].startswith("2026-12-13T10:04:00"))
        self.assertIsNone(build_record(DOC, [], {"name": ""}, support.WHEN, "rewrite")["signer"])

    def test_stored_as_utf16_hex_and_read_back(self):
        rec = build_record(DOC, MARKS, {"name": "Zoë Łukasz \U0001F58A"}, support.WHEN, "append")
        hexed = record_hex_bytes(rec).hex().upper().encode()
        self.assertTrue(hexed.startswith(b"FEFF"))
        pdf = b"%PDF-1.7\n1 0 obj\n<< /DottedLineRecord <" + hexed[:40] + b"\n" + hexed[40:] + b"> >>\nendobj\n"
        self.assertEqual(read_record(pdf), json.loads(record_json(rec)))
        self.assertTrue(record_json(rec).startswith('{"format":"dotted-line-record","version":1,"signer":"Zoë'))

    def test_the_last_record_wins_and_bad_ones_are_ignored(self):
        first = record_hex_bytes({"n": 1}).hex().encode()
        second = record_hex_bytes({"n": 2}).hex().encode()
        self.assertEqual(read_record(b"/DottedLineRecord <" + first + b"> /DottedLineRecord <" + second + b">"),
                         {"n": 2})
        self.assertEqual(read_record(b"/DottedLineRecord <" + b'{"n":3}'.hex().encode() + b">"), {"n": 3})
        self.assertIsNone(read_record(b"/DottedLineRecord <" + b"not json".hex().encode() + b">"))
        self.assertIsNone(read_record(b"%PDF-1.4 nothing here"))

    def test_describing_marks(self):
        self.assertEqual(describe_marks(MARKS), ["Initials on pages 1 to 3", "Signature on page 7", "Date on page 7"])
        self.assertEqual(range_text([1, 2, 4, 5, 6, 9]), "1, 2, 4 to 6, 9")
        self.assertEqual(range_text([]), "")

    def test_record_page_lines(self):
        rec = build_record(DOC, MARKS, {"name": "Alex Morgan"}, support.WHEN, "append")
        lines = record_page_lines(rec)
        texts = [ln.get("text") for ln in lines]
        self.assertEqual(texts[0], "Signing record")
        self.assertIn(SIMPLE_NOTE, texts)
        self.assertIn("7 pages, 7728 bytes before signing", texts)
        self.assertIn("abab" * 8, texts)
        self.assertIn("Initials on pages 1 to 3", texts)
        self.assertEqual(texts[-1], "Added to the end of the original file, which is kept byte for byte.")
        self.assertEqual(signed_on_text("2026-12-13T10:04:00+01:00"), "2026-12-13 at 10:04:00 (UTC+01:00)")
        self.assertEqual(signed_on_text("sometime"), "sometime")


if __name__ == "__main__":
    unittest.main()
