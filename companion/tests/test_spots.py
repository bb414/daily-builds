"""Finding the places to sign: labels, roles, lines and the samples."""
import unittest

from pypdf import PdfReader

import support
from dottedline.extract import read_page
from dottedline.rawpdf import signed_field_names
from dottedline.spots import (blanks_in_line, char_x, find_spots, guess_role, kind_of_label, role_of_label, roles_in,
                              text_lines, tidy_role)


def spots_of(name):
    data = support.sample_bytes(name)
    names = signed_field_names(data)
    pages = [read_page(p, names) for p in PdfReader(support.sample(name)).pages]
    return pages, [s for i, pg in enumerate(pages) for s in find_spots(pg, i)]


def item(s, x, base, size=10.0, w=None):
    return {"str": s, "x": x, "base": base, "size": size, "w": w if w is not None else len(s) * size * 0.5}


class LabelTest(unittest.TestCase):
    def test_kinds(self):
        cases = {"Tenant initials": "initials", "Initialled": "initials", "Signature:": "signature",
                 "Signed": "signature", "Sign up here": None, "Date:": "date", "Dated": "date",
                 "Print name": "name", "Name in capitals": "name", "Position": "text", "Job title": "text",
                 "Address": None}
        for label, kind in cases.items():
            self.assertEqual(kind_of_label(label), kind, label)

    def test_roles(self):
        self.assertEqual(role_of_label("Signed by the Tenant"), "Tenant")
        self.assertEqual(role_of_label("Landlord's initials"), "Landlord")
        self.assertEqual(role_of_label("Landlord’s signature"), "Landlord")
        self.assertEqual(role_of_label("Signed for the Parent or guardian"), "Parent or guardian")
        self.assertIsNone(role_of_label("Print name"))
        self.assertIsNone(role_of_label("Your signature"))
        self.assertEqual(tidy_role("TENANT's"), "Tenant")

    def test_joining_words_are_not_roles_and_capital_for_counts(self):
        self.assertIsNone(role_of_label("Sign and print name"))
        self.assertIsNone(role_of_label("Signature and date"))
        self.assertIsNone(role_of_label("Sign below with the date"))
        self.assertEqual(role_of_label("For the Society"), "Society")
        self.assertEqual(role_of_label("By the Borrower"), "Borrower")
        self.assertEqual(role_of_label("Signed for and on behalf of the Landlord"), "Landlord")

    def test_lines_group_items_by_baseline(self):
        items = [item("Date:", 300, 100.5), item("Signature:", 50, 100), item("_____", 110, 101),
                 item("Next line", 50, 130), item("  ", 10, 100)]
        lines = text_lines(items)
        self.assertEqual([ln["text"] for ln in lines], ["Signature: _____ Date:", "Next line"])
        self.assertEqual(lines[0]["x"], 50)

    def test_blanks_take_the_label_before_them(self):
        line = text_lines([item("Signed: ____________ Date: ________", 50, 100, w=175)])[0]
        parts = blanks_in_line(line)
        self.assertEqual([b["label"] for b in parts["blanks"]], ["Signed:", "Date:"])
        # Positions follow Helvetica's letter widths: "Signed: " is narrower than 8 even shares.
        self.assertAlmostEqual(parts["blanks"][0]["x1"], char_x(line["items"][0], 8))
        self.assertLess(parts["blanks"][0]["x1"], 50 + 8 * 5)


class FindSpotsTest(unittest.TestCase):
    def test_a_blank_under_a_heading_takes_its_role(self):
        page = {"W": 600, "H": 800, "lines": [], "fields": [],
                "items": [item("Signed by the Tenant", 50, 100), item("Signature:", 50, 140),
                          item("______________", 110, 140, w=77.8)]}
        spots = find_spots(page, 0)
        self.assertEqual([(s["kind"], s["role"], s["id"]) for s in spots], [("signature", "Tenant", "p0s0")])
        self.assertNotIn("base", spots[0])

    def test_drawn_lines_on_a_scan(self):
        page = {"W": 600, "H": 800, "items": [], "fields": [], "hasText": False,
                "lines": [{"x1": 100, "x2": 300, "y": 400}, {"x1": 100, "x2": 120, "y": 500}]}
        spots = find_spots(page, 2)
        self.assertEqual([(s["kind"], s["guess"], s["confidence"]) for s in spots],
                         [("unknown", "signature", "possible")])

    def test_a_field_replaces_the_text_spot_it_covers(self):
        page = {"W": 600, "H": 800, "lines": [],
                "items": [item("Date:", 50, 140), item("__________", 80, 140, w=55.6)],
                "fields": [{"type": "Tx", "name": "tenant_date", "box": {"x": 80, "y": 126, "w": 60, "h": 16}},
                           {"type": "Sig", "name": "old", "box": {"x": 80, "y": 300, "w": 60, "h": 16},
                            "signed": True}]}
        spots = find_spots(page, 0)
        self.assertEqual([(s["source"], s["role"], s["field"]) for s in spots], [("field", "Tenant", "tenant_date")])

    def test_a_heading_starting_with_for_names_the_role(self):
        page = {"W": 600, "H": 800, "lines": [], "fields": [],
                "items": [item("For the Landlord", 50, 100), item("Signature:", 50, 140),
                          item("______________", 110, 140, w=77.8)]}
        self.assertEqual([(s["kind"], s["role"]) for s in find_spots(page, 0)], [("signature", "Landlord")])

    def test_camel_case_field_names(self):
        page = {"W": 600, "H": 800, "lines": [], "items": [],
                "fields": [{"type": "Tx", "name": "tenantName", "box": {"x": 100, "y": 100, "w": 150, "h": 18}},
                           {"type": "Tx", "name": "landlordDate", "box": {"x": 100, "y": 200, "w": 150, "h": 18}}]}
        self.assertEqual([(s["kind"], s["role"], s["field"]) for s in find_spots(page, 0)],
                         [("name", "Tenant", "tenantName"), ("date", "Landlord", "landlordDate")])

    def test_roles_and_the_guess(self):
        spots = [{"role": "Tenant"}, {"role": "Landlord"}, {"role": "Tenant"}, {"role": None}]
        self.assertEqual(roles_in(spots), [{"role": "Tenant", "count": 2}, {"role": "Landlord", "count": 1}])
        roles = roles_in(spots)
        self.assertEqual(guess_role([["Landlord   Dana Whitcombe"]], "Dana Whitcombe", roles), "Landlord")
        self.assertEqual(guess_role([["Nobody"]], "Dana Whitcombe", roles), "Tenant")
        self.assertIsNone(guess_role([], "x", []))


class SampleTest(unittest.TestCase):
    def test_tenancy_has_twenty_places(self):
        pages, spots = spots_of("tenancy-agreement.pdf")
        self.assertEqual(len(spots), 20)
        self.assertEqual(roles_in(spots), [{"role": "Landlord", "count": 10}, {"role": "Tenant", "count": 10}])
        for i in range(7):
            mine = sorted((s["role"], s["kind"]) for s in spots if s["page"] == i and s["kind"] == "initials")
            self.assertEqual(mine, [("Landlord", "initials"), ("Tenant", "initials")], "page %d" % (i + 1))
        last = sorted((s["role"], s["kind"]) for s in spots if s["page"] == 6 and s["kind"] != "initials")
        self.assertEqual(last, [("Landlord", "date"), ("Landlord", "name"), ("Landlord", "signature"),
                                ("Tenant", "date"), ("Tenant", "name"), ("Tenant", "signature")])

    def test_the_rotated_page_has_its_initials_at_the_foot_of_the_landscape_view(self):
        pages, spots = spots_of("tenancy-agreement.pdf")
        self.assertEqual((pages[4]["W"], pages[4]["H"]), (782, 555))
        tenant = [s for s in spots if s["page"] == 4 and s["role"] == "Tenant"][0]
        self.assertEqual((tenant["x"], tenant["y"], tenant["w"], tenant["h"]), (118, 494, 48.04, 19))

    def test_a_sentence_about_signing_is_not_a_place(self):
        pages, spots = spots_of("tenancy-agreement.pdf")
        self.assertIn("Each party signs and dates this agreement", " ".join(it["str"] for it in pages[5]["items"]))
        self.assertEqual([s["kind"] for s in spots if s["page"] == 5], ["initials", "initials"])

    def test_sponsorship_fields_for_both_parties(self):
        _, spots = spots_of("sponsorship-agreement.pdf")
        self.assertTrue(all(s["page"] == 2 and s["source"] == "field" for s in spots))
        got = sorted((s["role"], s["kind"]) for s in spots)
        self.assertEqual(got, sorted((r, k) for r in ("Society", "Sponsor") for k in ("name", "text", "signature",
                                                                                      "date")))

    def test_an_already_signed_field_is_not_offered(self):
        _, spots = spots_of("offer-acceptance.pdf")
        self.assertEqual([(s["kind"], s["role"]) for s in spots], [("signature", "Applicant"), ("date", None)])

    def test_a_scan_has_no_text_and_no_places(self):
        pages, spots = spots_of("kit-loan-form-scan.pdf")
        self.assertFalse(pages[0]["hasText"])
        self.assertEqual(spots, [])


if __name__ == "__main__":
    unittest.main()


class FormLayoutsTest(unittest.TestCase):
    """Labels under lines, an X to sign by, written dates, tick boxes and witnesses."""

    def test_the_membership_form(self):
        pages = [read_page(p) for p in PdfReader(support.sample("membership-form.pdf")).pages]
        found = find_spots(pages[0], 0)
        self.assertEqual([(s["kind"], s["role"]) for s in found],
                         [("name", None), ("tick", None), ("tick", None), ("signature", "Member"), ("date", None),
                          ("signature", "Witness"), ("name", "Witness")])
        self.assertIn("under it", found[3]["why"])
        self.assertEqual(guess_role([], "Alex Morgan", roles_in(found)), "Member")

    def test_dates_and_names_that_are_not_yours(self):
        for label in ("Date of birth", "Start date", "Expiry date", "Date of arrival", "Emergency contact name",
                      "Company name", "Name of club"):
            self.assertIsNone(kind_of_label(label), label)
        self.assertEqual(kind_of_label("Date of signing"), "date")
        self.assertEqual(kind_of_label("Date signed"), "date")
        self.assertEqual(kind_of_label("Name of signatory"), "name")
        self.assertEqual(kind_of_label(" X "), "signature")

