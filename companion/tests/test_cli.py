"""The command line: every command, its output and its exit codes."""
import json
import os
import shutil
import subprocess
import sys
import unittest

import support


class SpotsCommandTest(unittest.TestCase):
    def test_a_table_of_places(self):
        code, out, err = support.run_cli("spots", support.sample("tenancy-agreement.pdf"))
        self.assertEqual(code, 0, err)
        self.assertIn("tenancy-agreement.pdf: 7 pages, 20 places to sign", out)
        self.assertIn("Roles named: Landlord (10 places), Tenant (10 places)", out)
        self.assertRegex(out, r"7\s+signature\s+Tenant\s+Signature:\s+likely\s+120, 150.9, 168, 40")

    def test_one_role_as_json(self):
        code, out, _ = support.run_cli("spots", support.sample("sponsorship-agreement.pdf"), "--role", "sponsor",
                                       "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual({s["role"] for s in data["spots"]}, {"Sponsor"})
        self.assertEqual(len(data["spots"]), 4)

    def test_scans_and_locked_files(self):
        code, out, _ = support.run_cli("spots", support.sample("kit-loan-form-scan.pdf"))
        self.assertEqual(code, 0)
        self.assertIn("no text layer: it is a scan", out)
        self.assertIn("browser app", out)
        code, out, err = support.run_cli("spots", support.sample("locked-agreement.pdf"))
        self.assertEqual(code, 2)
        self.assertIn("needs a password", err)
        self.assertNotIn("Traceback", err)

    def test_missing_files(self):
        code, _, err = support.run_cli("spots", "/no/such/file.pdf")
        self.assertEqual((code, err.strip()), (2, "Error: /no/such/file.pdf does not exist."))


class SignCommandTest(unittest.TestCase):
    def test_signing_a_folder(self):
        with support.TempDir() as d:
            for name in ("tenancy-agreement.pdf", "kit-loan-form-scan.pdf"):
                shutil.copy(support.sample(name), d)
            code, out, err = support.run_cli("sign", d, "--kit", support.sample("sample-kit.json"), "--date",
                                             "2026-12-13", "--out", os.path.join(d, "out"), "--record-page")
            self.assertEqual(code, 1, err)
            self.assertIn("Kit: Alex Morgan, signature drawn, initials drawn.", out)
            self.assertIn("Signed as the Tenant (your name is next to it). 10 of 10 places filled.", out)
            self.assertIn("Not signed: It is a scan with no text layer", out)
            self.assertIn("Signed 1 file. 1 could not be signed (see above).", out)
            self.assertTrue(os.path.exists(os.path.join(d, "out", "tenancy-agreement-signed.pdf")))
            self.assertTrue(os.path.exists(os.path.join(d, "out", "signing-log.csv")))

            code, out, _ = support.run_cli("sign", os.path.join(d, "tenancy-agreement.pdf"), "--kit",
                                           support.sample("sample-kit.json"), "--out", os.path.join(d, "out"))
            self.assertEqual(code, 1)
            self.assertIn("Use --force to replace it", out)

    def test_a_dry_run(self):
        with support.TempDir() as d:
            shutil.copy(support.sample("sponsorship-agreement.pdf"), d)
            code, out, _ = support.run_cli("sign", d, "--kit", support.sample("sample-kit.json"), "--dry-run")
            self.assertEqual(code, 0)
            self.assertIn("Would sign as the Society", out)
            self.assertIn("4 of 4 places would be filled", out)
            self.assertIn("Dry run: 1 file would be signed. Nothing was saved.", out)
            self.assertEqual(os.listdir(d), ["sponsorship-agreement.pdf"])

    def test_mistakes_get_plain_messages(self):
        kit = support.sample("sample-kit.json")
        cases = [(["--kit", "/no/kit.json"], "The kit file /no/kit.json does not exist."),
                 (["--kit", kit, "--date", "13/12/2026"], "--date should look like 2026-12-13"),
                 (["--kit", kit, "/no/such/folder"], "/no/such/folder does not exist.")]
        for extra, message in cases:
            args = ["sign"] + ([support.sample("tenancy-agreement.pdf")] if "/no/such/folder" not in extra else [])
            code, _, err = support.run_cli(*(args + extra))
            self.assertEqual(code, 2)
            self.assertIn(message, err)
        code, _, err = support.run_cli("sign", support.sample("tenancy-agreement.pdf"))
        self.assertEqual(code, 2)
        self.assertIn("--kit", err)


class VerifyAndRegisterCommandTest(unittest.TestCase):
    def test_verify_and_register(self):
        with support.TempDir() as d:
            shutil.copy(support.sample("tenancy-agreement.pdf"), d)
            support.run_cli("sign", d, "--kit", support.sample("sample-kit.json"))
            signed = os.path.join(d, "signed", "tenancy-agreement-signed.pdf")
            code, out, _ = support.run_cli("verify", signed, "--original", os.path.join(d, "tenancy-agreement.pdf"))
            self.assertEqual(code, 0)
            self.assertIn("Signed by    Alex Morgan", out)
            self.assertIn("ok  Page 5: original content kept, 1 addition.", out)
            self.assertTrue(out.rstrip().endswith("Everything checks out."))
            code, out, _ = support.run_cli("verify", signed, "--json")
            self.assertEqual((code, json.loads(out)["ok"]), (0, True))
            code, out, _ = support.run_cli("verify", os.path.join(d, "tenancy-agreement.pdf"))
            self.assertEqual(code, 1)
            self.assertIn("PROBLEM", out)

            code, out, _ = support.run_cli("register", d, "--csv", os.path.join(d, "reg.csv"))
            self.assertEqual(code, 0)
            self.assertIn("Found 2 PDFs", out)
            self.assertIn("1 with a signing record, 1 without.", out)
            self.assertIn("No record:\n  tenancy-agreement.pdf", out)
            self.assertTrue(os.path.exists(os.path.join(d, "reg.csv")))
            code, _, err = support.run_cli("register", os.path.join(d, "nowhere"))
            self.assertEqual(code, 2)
            self.assertIn("is not a folder", err)


class KitFromPhotoCommandTest(unittest.TestCase):
    def test_a_kit_from_the_sample_photo(self):
        with support.TempDir() as d:
            out_path = os.path.join(d, "kit.json")
            code, out, err = support.run_cli("kit-from-photo", support.sample("signature-photo.jpg"), "--name",
                                             "Alex Morgan", "--out", out_path)
            self.assertEqual(code, 0, err)
            self.assertIn("EXIF orientation 6", out)
            self.assertNotIn("Warning", out)
            with open(out_path, encoding="utf-8") as f:
                kit = json.load(f)
            self.assertEqual((kit["format"], kit["version"], kit["initials"]), ("dotted-line-kit", 1, "AM"))
            self.assertEqual(kit["signature"]["source"], "photo")
            self.assertGreater(kit["signature"]["w"], kit["signature"]["h"])
            code, _, err = support.run_cli("kit-from-photo", support.sample("signature-photo.jpg"), "--name", "A",
                                           "--out", out_path)
            self.assertEqual(code, 2)
            self.assertIn("already exists", err)
            code, out, _ = support.run_cli("sign", support.sample("offer-acceptance.pdf"), "--kit", out_path,
                                           "--out", d)
            self.assertEqual(code, 0)
            self.assertIn("signature from a photo", out)

    def test_bad_options(self):
        with support.TempDir() as d:
            out_path = os.path.join(d, "kit.json")
            for extra, message in ((["--ink", "blue"], "--ink should be a colour"),
                                   (["--strength", "3"], "--strength should be between 0 and 1")):
                code, _, err = support.run_cli("kit-from-photo", support.sample("signature-photo.jpg"), "--name",
                                               "A", "--out", out_path, *extra)
                self.assertEqual(code, 2)
                self.assertIn(message, err)
            blank = os.path.join(d, "blank.png")
            support.Image.new("RGB", (200, 100), "white").save(blank)
            code, out, err = support.run_cli("kit-from-photo", blank, "--name", "A", "--out", out_path)
            self.assertEqual(code, 2)
            self.assertIn("No ink was found", out)
            self.assertIn("no ink was found", err)


class ModuleEntryTest(unittest.TestCase):
    def test_python_dash_m(self):
        proc = subprocess.run([sys.executable, "-m", "dottedline", "--help"], cwd=support.COMPANION,
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0)
        for command in ("spots", "sign", "verify", "register", "kit-from-photo"):
            self.assertIn(command, proc.stdout)
        proc = subprocess.run([sys.executable, "-m", "dottedline", "--version"], cwd=support.COMPANION,
                              capture_output=True, text=True)
        self.assertIn("Dotted line companion 1.0", proc.stdout)


if __name__ == "__main__":
    unittest.main()
