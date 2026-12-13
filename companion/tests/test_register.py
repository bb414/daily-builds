"""The register of signed documents in a folder."""
import csv
import os
import shutil
import unittest

import support
from dottedline.register import COLUMNS, scan, write_csv
from dottedline.sign import Options, sign_paths


class RegisterTest(unittest.TestCase):
    def test_a_folder_of_signed_copies(self):
        with support.TempDir() as d:
            for name in ("tenancy-agreement.pdf", "sponsorship-agreement.pdf", "offer-acceptance.pdf"):
                shutil.copy(support.sample(name), d)
            sign_paths([d], support.sample_kit(), Options(when=support.WHEN))
            with open(os.path.join(d, "signed", "readme.txt"), "w") as f:
                f.write("not a PDF")
            rows = scan(d)
            self.assertEqual([r["file"] for r in rows], [
                "offer-acceptance.pdf", "sponsorship-agreement.pdf", "tenancy-agreement.pdf",
                os.path.join("signed", "offer-acceptance-signed.pdf"),
                os.path.join("signed", "sponsorship-agreement-signed.pdf"),
                os.path.join("signed", "tenancy-agreement-signed.pdf")])
            self.assertEqual([r["signer"] for r in rows[:3]], ["no record"] * 3)
            signed = rows[5]
            self.assertEqual((signed["signer"], signed["document"], signed["pages"], signed["marks"],
                              signed["save_mode"]), ("Alex Morgan", "tenancy-agreement.pdf", 7, 10, "append"))
            self.assertTrue(signed["signed_at"].startswith("2026-12-13T10:04"))
            self.assertEqual(signed["original_sha256"], rows[2]["signed_sha256"])

            out = os.path.join(d, "register.csv")
            write_csv(rows, out)
            with open(out, newline="", encoding="utf-8") as f:
                read = list(csv.DictReader(f))
            self.assertEqual(list(read[0]), COLUMNS)
            self.assertEqual(read[0]["signer"], "no record")
            self.assertEqual(read[0]["signed_at"], "")
            self.assertEqual(read[5]["marks"], "10")

    def test_an_empty_folder(self):
        with support.TempDir() as d:
            self.assertEqual(scan(d), [])


if __name__ == "__main__":
    unittest.main()
