"""Signing the samples: incremental saves, records, rendering and batches."""
import csv
import hashlib
import io
import os
import shutil
import subprocess
import unittest

from pypdf import PdfReader, PdfWriter

import support
from dottedline.record import read_record, signers_of
from dottedline.sign import AlreadySigned, Options, SignProblem, output_name, sign_bytes, sign_paths, trailer_size
from dottedline.verify import summary_lines, verify

CASES = [("tenancy-agreement.pdf", "Tenant", 10), ("sponsorship-agreement.pdf", "Society", 4),
         ("offer-acceptance.pdf", "Applicant", 2)]


def sign_sample(name, role=None, **options):
    raw = support.sample_bytes(name)
    signed, outcome = sign_bytes(raw, name, support.sample_kit(), Options(role=role, when=support.WHEN, **options))
    return raw, signed, outcome


def write(folder, name, data):
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(data)
    return path


class SignSamplesTest(unittest.TestCase):
    def test_each_sample_is_signed_as_an_incremental_update(self):
        for name, role, places in CASES:
            with self.subTest(name):
                raw, signed, out = sign_sample(name, role)
                self.assertTrue(signed.startswith(raw), "the original must be a byte-for-byte prefix")
                self.assertEqual(out.save_mode, "append")
                self.assertEqual((out.role, out.places_found, out.places_filled, out.places_left),
                                 (role, places, places, 0))
                before, after = PdfReader(io.BytesIO(raw)), PdfReader(io.BytesIO(signed))
                self.assertEqual(len(after.pages), len(before.pages))
                record = read_record(signed)
                self.assertEqual(record, out.record)
                self.assertEqual(record["document"]["bytes"], len(raw))
                self.assertEqual(record["saveMode"], "append")
                self.assertEqual(len(record["marks"]), places)
                self.assertEqual(out.signed_sha256, hashlib.sha256(signed).hexdigest())

    def test_the_role_is_guessed_from_the_signers_name(self):
        _, _, out = sign_sample("tenancy-agreement.pdf")
        self.assertEqual((out.role, out.role_reason), ("Tenant", "your name is next to it"))
        _, _, out = sign_sample("sponsorship-agreement.pdf")
        self.assertEqual(out.role, "Society")
        self.assertIn("--role Sponsor", out.role_reason)

    @unittest.skipUnless(support.have("qpdf"), "qpdf is not installed")
    def test_qpdf_finds_nothing_wrong(self):
        with support.TempDir() as d:
            for name, role, _ in CASES:
                path = write(d, name, sign_sample(name, role, record_page=True)[1])
                proc = subprocess.run(["qpdf", "--check", path], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    @unittest.skipUnless(support.have("pdftoppm"), "pdftoppm is not installed")
    def test_ink_appears_in_every_mark_box(self):
        with support.TempDir() as d:
            for name, role, _ in CASES:
                raw, signed, out = sign_sample(name, role)
                path = write(d, name, signed)
                original = write(d, "original-" + name, raw)
                pages = {}
                for m in out.record["marks"]:
                    pages.setdefault(m["page"], []).append(m)
                for page, marks in pages.items():
                    after, before = support.render(path, page), support.render(original, page)
                    for m in marks:
                        box = dict(zip("xywh", m["box"]))
                        with self.subTest(name=name, page=page, kind=m["kind"]):
                            self.assertGreater(support.ink_pixels(after, box), 5)
                            self.assertEqual(support.ink_pixels(before, box), 0)

    @unittest.skipUnless(support.have("pdftoppm"), "pdftoppm is not installed")
    def test_the_rotated_landscape_page_gets_upright_initials(self):
        with support.TempDir() as d:
            path = write(d, "t.pdf", sign_sample("tenancy-agreement.pdf", "Tenant")[1])
            img = support.render(path, 5)
            self.assertEqual(img.size, (782, 555))
            self.assertGreater(support.ink_pixels(img, {"x": 118, "y": 494, "w": 48, "h": 19}), 20)
            self.assertEqual(support.ink_pixels(img, {"x": 277, "y": 494, "w": 48, "h": 19}), 0)

    def test_form_fields_get_their_values(self):
        _, signed, _ = sign_sample("sponsorship-agreement.pdf", "Society")
        fields = PdfReader(io.BytesIO(signed)).get_fields()
        self.assertEqual(fields["society_name"]["/V"], "Alex Morgan")
        self.assertEqual(fields["society_position"]["/V"], "Treasurer")
        self.assertEqual(fields["society_date"]["/V"], "13/12/2026")
        self.assertNotIn("/V", fields["sponsor_name"])

    def test_record_page_and_initials_on_every_page(self):
        raw, signed, out = sign_sample("offer-acceptance.pdf", "Applicant", record_page=True, initial_every_page=True)
        reader = PdfReader(io.BytesIO(signed))
        self.assertEqual(len(reader.pages), 2)
        self.assertIn("Signing record", reader.pages[1].extract_text())
        self.assertEqual(sorted(m["kind"] for m in out.record["marks"]), ["date", "initials", "signature"])
        self.assertEqual(out.record["document"]["pages"], 1)

    def test_an_existing_digital_signature_is_mentioned(self):
        _, _, out = sign_sample("offer-acceptance.pdf")
        self.assertTrue(any("certificate-based digital signature" in n for n in out.notes))

    def test_a_signed_copy_can_be_signed_again(self):
        _, first, _ = sign_sample("tenancy-agreement.pdf", "Tenant")
        landlord = dict(support.sample_kit(), name="Dana Whitcombe", initials="DW")
        second, out = sign_bytes(first, "tenancy-agreement-signed.pdf", landlord, Options(role="Landlord", when=support.WHEN))
        self.assertTrue(second.startswith(first))
        rec = read_record(second)
        self.assertEqual(rec["document"]["bytes"], len(first))
        self.assertEqual(rec["previous"]["signer"], "Alex Morgan", "the first signing is kept in the record")
        self.assertEqual(signers_of(rec), ["Alex Morgan", "Dana Whitcombe"])
        self.assertEqual(len(PdfReader(io.BytesIO(second)).pages), 7)
        self.assertTrue(any("already signed with Dotted line by Alex Morgan" in n for n in out.notes))
        # The tenant's own places are filled, so signing again as the tenant finds nothing new;
        # and the same person signing again is stopped unless asked.
        with self.assertRaises(AlreadySigned):
            sign_bytes(first, "tenancy-agreement-signed.pdf", support.sample_kit(), Options(role="Landlord", when=support.WHEN))
        again, _ = sign_bytes(first, "tenancy-agreement-signed.pdf", support.sample_kit(),
                              Options(role="Landlord", when=support.WHEN, force=True))
        self.assertTrue(again.startswith(first))

    def test_a_twice_signed_copy_verifies_against_the_true_original(self):
        original, first, _ = sign_sample("tenancy-agreement.pdf", "Tenant")
        landlord = dict(support.sample_kit(), name="Dana Whitcombe", initials="DW")
        second, _ = sign_bytes(first, "tenancy-agreement-signed.pdf", landlord, Options(role="Landlord", when=support.WHEN))
        with support.TempDir() as d:
            rep = verify(write(d, "twice.pdf", second), write(d, "original.pdf", original))
            self.assertTrue(rep.ok, rep.data)
            self.assertIn("first of 2 signings", " ".join(c["text"] for c in rep.data["checks"]))
            before = [v for k, v in summary_lines(rep) if k == "Signed before by"]
            self.assertEqual(len(before), 1)
            self.assertTrue(before[0].startswith("Alex Morgan, "), before)

    @unittest.skipUnless(support.have("qpdf"), "qpdf is not installed")
    def test_a_file_with_a_cross_reference_stream(self):
        with support.TempDir() as d:
            src = os.path.join(d, "stream.pdf")
            subprocess.run(["qpdf", "--object-streams=generate", support.sample("tenancy-agreement.pdf"), src],
                           check=True)
            with open(src, "rb") as f:
                raw = f.read()
            signed, out = sign_bytes(raw, "stream.pdf", support.sample_kit(), Options(when=support.WHEN))
            self.assertEqual(out.save_mode, "append")
            self.assertTrue(signed.startswith(raw))
            self.assertIn(b"/Type /XRef", signed[len(raw):])
            path = write(d, "signed.pdf", signed)
            proc = subprocess.run(["qpdf", "--check", path], capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stdout)


class AwkwardFilesTest(unittest.TestCase):
    def test_a_damaged_file_is_repaired_and_rewritten(self):
        raw, signed, out = sign_sample("damaged-letter.pdf")
        self.assertEqual(out.save_mode, "rewrite")
        self.assertFalse(signed.startswith(raw))
        self.assertEqual(read_record(signed)["saveMode"], "rewrite")
        self.assertTrue(any("damaged" in n for n in out.notes))
        self.assertEqual(len(PdfReader(io.BytesIO(signed)).pages), 1)

    def test_locked_scanned_and_unsuitable_files_are_explained(self):
        with self.assertRaisesRegex(SignProblem, "needs a password"):
            sign_sample("locked-agreement.pdf")
        no_forms = dict(support.sample_kit(), templates=[])
        with self.assertRaisesRegex(SignProblem, "scan"):
            sign_bytes(support.sample_bytes("kit-loan-form-scan.pdf"), "kit-loan-form-scan.pdf", no_forms, Options())
        with self.assertRaisesRegex(SignProblem, "Landlord, Tenant"):
            sign_sample("tenancy-agreement.pdf", "Guarantor")
        with self.assertRaisesRegex(SignProblem, "not a PDF"):
            sign_bytes(b"hello", "x.pdf", support.sample_kit(), Options())

    def test_a_file_locked_only_against_changes_is_rewritten(self):
        writer = PdfWriter(clone_from=PdfReader(support.sample("tenancy-agreement.pdf")))
        writer.encrypt(user_password="", owner_password="owner only", algorithm="AES-128")
        buf = io.BytesIO()
        writer.write(buf)
        signed, out = sign_bytes(buf.getvalue(), "locked.pdf", support.sample_kit(), Options(when=support.WHEN))
        self.assertEqual(out.save_mode, "rewrite")
        self.assertTrue(any("owner password" in n for n in out.notes))
        reader = PdfReader(io.BytesIO(signed))
        self.assertFalse(reader.is_encrypted)
        self.assertEqual(read_record(signed)["saveMode"], "rewrite")
        with support.TempDir() as d:
            rep = verify(write(d, "signed.pdf", signed), write(d, "locked.pdf", buf.getvalue()))
            self.assertTrue(rep.ok, rep.data)

    def test_a_dry_run_writes_nothing(self):
        _, signed, out = sign_sample("tenancy-agreement.pdf", dry_run=True)
        self.assertIsNone(signed)
        self.assertEqual(out.status, "would sign")


class BatchTest(unittest.TestCase):
    def test_a_folder_with_a_log(self):
        with support.TempDir() as d:
            for name in ("tenancy-agreement.pdf", "locked-agreement.pdf", "notes-signed.pdf"):
                shutil.copy(support.sample("offer-acceptance.pdf" if name.endswith("-signed.pdf") else name),
                            os.path.join(d, name))
            seen = []
            outcomes, logs = sign_paths([d], support.sample_kit(), Options(when=support.WHEN), report=seen.append)
            self.assertEqual([o.status for o in seen], ["skipped", "already signed", "signed"])
            self.assertEqual(len(outcomes), 2)
            signed = os.path.join(d, "signed", "tenancy-agreement-signed.pdf")
            self.assertTrue(os.path.exists(signed))
            self.assertEqual(logs, [os.path.join(d, "signed", "signing-log.csv")])
            with open(logs[0], newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual(list(rows[0]), ["file", "signed_file", "pages", "role", "places_found", "places_filled",
                                             "places_left", "marks", "save_mode", "original_sha256", "signed_sha256",
                                             "notes"])
            self.assertEqual([r["save_mode"] for r in rows], ["", "append"])
            self.assertIn("password", rows[0]["notes"])
            self.assertEqual(rows[1]["marks"], "Initials on pages 1 to 7; Signature on page 7; Date on page 7; "
                                               "Name on page 7")

            again, _ = sign_paths([d], support.sample_kit(), Options(when=support.WHEN))
            self.assertIn("already exists", again[1].notes[0])
            forced, _ = sign_paths([os.path.join(d, "tenancy-agreement.pdf")], support.sample_kit(),
                                   Options(when=support.WHEN, force=True, out_dir=os.path.join(d, "elsewhere")))
            self.assertEqual(forced[0].status, "signed")
            with open(logs[0], newline="", encoding="utf-8") as f:
                self.assertEqual(len(list(csv.DictReader(f))), 4)

    def test_dry_runs_and_missing_paths(self):
        with support.TempDir() as d:
            shutil.copy(support.sample("tenancy-agreement.pdf"), d)
            outcomes, logs = sign_paths([d], support.sample_kit(), Options(dry_run=True))
            self.assertEqual((outcomes[0].status, logs), ("would sign", []))
            self.assertFalse(os.path.exists(os.path.join(d, "signed")))
            with self.assertRaisesRegex(SignProblem, "does not exist"):
                sign_paths([os.path.join(d, "missing.pdf")], support.sample_kit(), Options())

    def test_recursive_folders(self):
        with support.TempDir() as d:
            os.makedirs(os.path.join(d, "inner"))
            shutil.copy(support.sample("offer-acceptance.pdf"), os.path.join(d, "inner"))
            self.assertEqual(sign_paths([d], support.sample_kit(), Options(dry_run=True))[0], [])
            found = sign_paths([d], support.sample_kit(), Options(dry_run=True), recursive=True)[0]
            self.assertEqual([os.path.basename(o.file) for o in found], ["offer-acceptance.pdf"])


class NamesTest(unittest.TestCase):
    def test_output_names(self):
        self.assertEqual(output_name("Lease.PDF"), "Lease-signed.pdf")
        self.assertEqual(output_name("a/b:c?.pdf"), "a-b-c--signed.pdf")
        self.assertEqual(output_name("..hidden.pdf"), "hidden-signed.pdf")
        self.assertEqual(output_name("x.pdf", "{name} ({date})", support.WHEN), "x (2026-12-13).pdf")
        self.assertEqual(output_name("", "   "), "signed.pdf")

    def test_dollar_signs_in_names_stay_as_they_are(self):
        self.assertEqual(output_name("Q3 $$ report.pdf"), "Q3 $$ report-signed.pdf")
        self.assertEqual(output_name("a$&b.pdf"), "a$-b-signed.pdf")
        self.assertEqual(output_name("x.pdf", "{name} $& {date}", support.WHEN), "x $- 2026-12-13.pdf")

    def test_trailer_size(self):
        self.assertEqual(trailer_size(support.sample_bytes("tenancy-agreement.pdf")), 18)
        self.assertEqual(trailer_size(b"%PDF"), 0)


if __name__ == "__main__":
    unittest.main()


class SavedFormTest(unittest.TestCase):
    """A form saved in the kit places the marks, even on a scan the companion cannot read."""

    def test_a_scan_is_signed_from_the_saved_form(self):
        raw, signed, out = sign_sample("kit-loan-form-scan.pdf")
        self.assertEqual([m["kind"] for m in out.marks], ["name", "signature", "date"])
        self.assertTrue(any("saved form" in n for n in out.notes))
        self.assertFalse(any("no text layer" in n for n in out.notes))
        self.assertTrue(signed.startswith(raw))
        self.assertEqual(len(read_record(signed)["marks"]), 3)

    def test_the_file_name_pattern_is_what_recognises_a_scan(self):
        raw = support.sample_bytes("kit-loan-form-scan.pdf")
        _, out = sign_bytes(raw, "KIT loan form scan.pdf", support.sample_kit(), Options(when=support.WHEN, dry_run=True))
        self.assertEqual(len(out.marks), 3)
        with self.assertRaisesRegex(SignProblem, "scan"):
            sign_bytes(raw, "something else.pdf", support.sample_kit(), Options(when=support.WHEN, dry_run=True))

    def test_a_role_given_on_the_command_line_wins_over_a_saved_form(self):
        _, _, out = sign_sample("tenancy-agreement.pdf", "Landlord")
        self.assertEqual(out.role, "Landlord")


class SeveralPeopleTest(unittest.TestCase):
    """Someone else in the kit signs a role too, for example a witness."""

    def test_a_witness_signs_with_their_own_signature(self):
        raw, signed, out = sign_sample("membership-form.pdf", also={"Witness": "Sam Patel"})
        self.assertEqual(out.role, "Member")
        self.assertEqual(out.also, {"Witness": "Sam Patel"})
        self.assertEqual((out.places_found, out.places_left), (5, 0))
        rec = read_record(signed)
        self.assertEqual(rec["alsoSignedBy"], ["Sam Patel"])
        self.assertEqual(sorted(m["kind"] for m in rec["marks"] if m.get("by") == "Sam Patel"), ["name", "signature"])
        self.assertTrue(signed.startswith(raw))

    def test_unknown_people_and_roles_are_explained(self):
        with self.assertRaisesRegex(SignProblem, "Jo Bloggs is not in your kit"):
            sign_sample("membership-form.pdf", also={"Witness": "Jo Bloggs"})
        with self.assertRaisesRegex(SignProblem, "Nothing here is marked for the Guarantor"):
            sign_sample("membership-form.pdf", also={"Guarantor": "Sam Patel"})

