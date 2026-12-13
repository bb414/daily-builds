"""The companion and the browser app's model give the same answers.

Each check sends the same inputs to src/model.js (through tests/dump_model.js
and Node) and to the Python port, and compares the results: numbers to
within 1e-6, mark ids (which are random) ignored. Page items come from
pdf.js, exactly as the app reads them, and go to both implementations.
Skipped when Node is not installed.
"""
import base64
import io
import json
import math
import os
import unittest
from datetime import datetime

from PIL import Image
from pypdf import PdfReader

import support
from dottedline import geometry, ink, kit, marks, rawpdf, record, sign, spots, templates, textdiff
from dottedline.extract import read_page
from dottedline.verify import verify

PDFS = ["tenancy-agreement.pdf", "returned-tenancy-agreement.pdf", "sponsorship-agreement.pdf", "membership-form.pdf",
        "offer-acceptance.pdf", "kit-loan-form-scan.pdf", "damaged-letter.pdf", "locked-agreement.pdf"]
LABELS = ["Tenant initials", "Landlord's initials", "Signed by the Tenant", "Signed for and on behalf of the Club",
          "Signature:", "Sign up for the newsletter", "Date:", "Dated this", "Print name:", "Name in capitals",
          "Position", "Job title", "Witness's signature", "Signed for the Parent or guardian", "For the Society",
          "Sign and print name", "Initialled", "Please sign here", "Signature of the Borrower", "Full name",
          "Capacity", "Applicant signature:", "Each party signs and dates this agreement", "\u00a0Date…",
          "Signature and date", "Signed for and on behalf of the Landlord", "By the Borrower", "Of the Guarantor",
          "Sign below with the date", "Signed by or for the Tenant"]
TEXTS = ["Alex Morgan", "13/12/2026", "£725 per month", "Łukasz", "Zoë – €5",
         "\U0001F58A pen", "", "WWWWWWWWWWWWWWWW"]
VIEWS = [[20, 30, 575, 812], [575, 812, 20, 30], [0, 0, 595.28, 841.89]]
ROTATIONS = [0, 90, 180, 270, -90, 450, 89]
WHEN = "2026-12-13T10:04:00"


def unwrap(v):
    if isinstance(v, dict) and set(v) == {"$base64"}:
        return base64.b64decode(v["$base64"])
    return v


def synthetic_rgba(w=120, h=60):
    """A dark stroke and specks on paper with a shadow, made the same way every time."""
    img = Image.new("RGBA", (w, h))
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = 238 - int(80 * x / w) - int(25 * y / h)
            px[x, y] = (v, v - 2, v - 6, 255)
    for i in range(90):
        x, y = 12 + i, int(30 + 14 * math.sin(i / 9))
        for dx in (0, 1, 2):
            px[x, y + dx] = (25, 30, 85, 255)
    for x, y in ((5, 5), (6, 5), (100, 55)):
        px[x, y] = (10, 10, 10, 255)
    return list(img.tobytes())


def words(text, y=100):
    return [{"t": t, "x": 50 + 30 * i, "y": y, "w": 25, "h": 10} for i, t in enumerate(text.split())]


@unittest.skipUnless(support.have("node"), "Node.js is not installed")
class AgreementTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = support.TempDir()
        d = cls.tmp.__enter__()
        # The landlord's returned copy is left out: both sides have signed it, so nothing is left to sign.
        cls.signed = {name: os.path.join(d, "js-" + name) for name in PDFS[:4] if not name.startswith("returned")}
        with open(support.sample("sample-kit.json"), encoding="utf-8") as f:
            cls.raw_kit = json.load(f)
        cls.kit = kit.validate_kit(cls.raw_kit)["kit"]
        calls = [{"fn": "extract", "args": [support.sample(n)] + (["sample"] if "locked" in n else [])} for n in PDFS]
        calls += [{"fn": "signFile", "args": [support.sample(n), cls.signed[n], support.sample("sample-kit.json"),
                                              "Society" if "sponsorship" in n else None, WHEN]} for n in cls.signed]
        cls.first = support.run_model(calls)
        for res in cls.first:
            if "error" in res:
                raise AssertionError(res["error"])
        cls.pages = {n: cls.first[i]["value"] for i, n in enumerate(PDFS)}
        cls.js_signing = {n: cls.first[len(PDFS) + i]["value"] for i, n in enumerate(cls.signed)}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.__exit__(None, None, None)

    def same(self, js, py, where="", ignore=("id",)):
        """Compare a JavaScript result with a Python one."""
        js = unwrap(js)
        if isinstance(js, dict):
            self.assertIsInstance(py, dict, where)
            keys = set(js) | set(py)
            for k in sorted(keys - set(ignore)):
                self.assertIn(k, js, "%s: %s only in Python" % (where, k))
                self.assertIn(k, py, "%s: %s only in JavaScript" % (where, k))
                self.same(js[k], py[k], "%s.%s" % (where, k), ignore)
        elif isinstance(js, list):
            py = list(py)
            self.assertEqual(len(js), len(py), where)
            for i, (a, b) in enumerate(zip(js, py)):
                self.same(a, b, "%s[%d]" % (where, i), ignore)
        elif isinstance(js, bool) or js is None or isinstance(js, (str, bytes)):
            self.assertEqual(js, py, where)
        else:
            self.assertTrue(abs(js - py) <= 1e-6, "%s: %r != %r" % (where, js, py))

    def run_pairs(self, pairs):
        """pairs: [(call, python result)]. Runs every call in one go and compares."""
        results = support.run_model([c for c, _ in pairs])
        for (call, py), res in zip(pairs, results):
            self.assertNotIn("error", res, call["fn"])
            self.same(res["value"], py, call["fn"])

    def all_spots(self, name):
        return [s for i, pg in enumerate(self.pages[name]) for s in spots.find_spots(pg, i)]

    def test_geometry(self):
        pairs = []
        for view in VIEWS:
            for r in ROTATIONS:
                g = geometry.page_geom(view, r)
                pairs.append(({"fn": "pageGeom", "args": [view, r]}, g))
                for p in ((0, 0), (12.5, 40.25), (g["W"], g["H"])):
                    pairs.append(({"fn": "displayToUser", "args": [p[0], p[1], g]}, geometry.display_to_user(*p, g)))
                    pairs.append(({"fn": "userToDisplay", "args": [p[0] + 30, p[1] + 40, g]},
                                  geometry.user_to_display(p[0] + 30, p[1] + 40, g)))
                rect, box = [100, 200, 160, 220], {"x": 50, "y": 60, "w": 40, "h": 10}
                pairs.append(({"fn": "userRectToDisplay", "args": [rect, g]}, geometry.user_rect_to_display(rect, g)))
                pairs.append(({"fn": "imagePlacement", "args": [box, g]}, geometry.image_placement(box, g)))
        self.run_pairs(pairs)

    def test_find_spots_on_every_sample_page(self):
        pairs = []
        for name in PDFS:
            for i, page in enumerate(self.pages[name]):
                pairs.append(({"fn": "findSpots", "args": [page, i]}, spots.find_spots(page, i)))
                pairs.append(({"fn": "textLines", "args": [page["items"]]}, spots.text_lines(page["items"])))
        self.assertEqual([len(self.all_spots(n)) for n in PDFS], [20, 20, 8, 7, 2, 0, 2, 2])
        self.run_pairs(pairs)

    def test_form_field_names_in_camel_case_and_headings(self):
        fields = [{"type": "Tx", "name": "tenantName", "box": {"x": 100, "y": 100, "w": 150, "h": 18}},
                  {"type": "Tx", "name": "landlordDateSigned", "box": {"x": 100, "y": 200, "w": 150, "h": 18}},
                  {"type": "Sig", "name": "guarantorSignature", "box": {"x": 100, "y": 300, "w": 150, "h": 30}},
                  {"type": "Tx", "name": "tenant_name_2", "box": {"x": 300, "y": 100, "w": 150, "h": 18}},
                  {"type": "Tx", "name": "notes", "box": {"x": 300, "y": 400, "w": 150, "h": 18}}]
        items = [{"str": "For the Landlord", "x": 50, "base": 500, "size": 11, "w": 85},
                 {"str": "Signature:", "x": 50, "base": 540, "size": 10, "w": 47},
                 {"str": "______________________", "x": 110, "base": 540, "size": 10, "w": 122},
                 {"str": "Sign and print name:", "x": 50, "base": 600, "size": 10, "w": 92},
                 {"str": "________________", "x": 150, "base": 600, "size": 10, "w": 89}]
        page = {"W": 600, "H": 800, "items": items, "fields": fields, "lines": [], "hasText": True}
        found = spots.find_spots(page, 0)
        self.assertEqual([(s["kind"], s["role"]) for s in found],
                         [("name", "Tenant"), ("name", "Tenant"), ("date", "Landlord"),
                          ("signature", "Guarantor"), ("signature", "Landlord"), ("signature", "Landlord")])
        self.run_pairs([({"fn": "findSpots", "args": [page, 0]}, found)])

    def test_tables_slashed_dates_and_places_already_written_in(self):
        def word(t, x, base, size=10.5):
            return {"str": t, "x": x, "base": base, "size": size, "w": marks.helvetica_width(t, size)}
        items = [word("I agree to keep to it.", 56, 120), word("Signed:", 56, 160), word("....................................", 100, 160),
                 word("Print name:", 56, 190), word("________________________", 120, 190), word("Priya Shah", 128, 188, 11),
                 word("Date:", 56, 220), word("___ / ___ / ______", 90, 220),
                 word("6. Signed on behalf of the society", 56, 300, 13),
                 word("Role", 60, 340, 10), word("Name", 200, 340, 10), word("Signature", 330, 340, 10), word("Date", 470, 340, 10),
                 word("Society president", 60, 375, 10), word("Welfare officer", 60, 410, 10)]
        page = {"W": 595, "H": 842, "items": items, "fields": [], "lines": [], "hasText": True}
        found = spots.find_spots(page, 0)
        self.assertEqual(sum(1 for s in found if s["source"] == "table"), 6)
        self.assertEqual([s.get("prefilled") for s in found if s["kind"] == "name" and s["source"] == "text"], ["text"])
        date = [s for s in found if s.get("parts")][0]
        mark = marks.marks_for_spots([date], None, self.kit)[0]
        when = datetime.fromisoformat(WHEN)
        doc = {"name": "volunteer-agreement.pdf", "sha256": "cd" * 32, "pageCount": 2, "size": 9000}
        first = record.build_record(doc, [mark], dict(self.kit, name="Priya Shah"), when, "append")
        second = record.build_record(doc, [mark], self.kit, when, "append", first)
        self.run_pairs([({"fn": "findSpots", "args": [page, 0]}, found),
                        ({"fn": "datePieces", "args": [mark, self.kit, {"$date": WHEN}]}, marks.date_pieces(mark, self.kit, when)),
                        ({"fn": "writtenIn", "args": [found[0], items]}, spots.written_in(found[0], items)),
                        ({"fn": "buildRecord", "args": [doc, [mark], self.kit, {"$date": WHEN}, "append", first]}, second),
                        ({"fn": "signersOf", "args": [second]}, record.signers_of(second)),
                        ({"fn": "recordChain", "args": [second]}, record.record_chain(second))])

    def test_tables_headed_position_and_boxes_already_typed_in(self):
        def word(t, x, base, size=10):
            return {"str": t, "x": x, "base": base, "size": size, "w": marks.helvetica_width(t, size)}
        items = [word("Position", 60, 350), word("Name", 190, 350), word("Signature", 310, 350), word("Date signed", 470, 350),
                 word("Treasurer", 60, 385), word("__/__/____", 470, 385)]
        fields = [{"type": "Tx", "name": "society_position", "box": {"x": 100, "y": 600, "w": 150, "h": 18}, "filled": True},
                  {"type": "Tx", "name": "sponsor_position", "box": {"x": 300, "y": 600, "w": 150, "h": 18}, "filled": False}]
        page = {"W": 595, "H": 842, "items": items, "fields": fields, "hasText": True,
                "lines": [{"x1": 56, "x2": 560, "y": 330}, {"x1": 56, "x2": 560, "y": 362}, {"x1": 60, "x2": 260, "y": 500}]}
        found = spots.find_spots(page, 0)
        self.assertEqual(sorted((s["role"] or "-") + ":" + s["kind"] + ":" + (s.get("prefilled") or "") for s in found),
                         ["Society:text:text", "Sponsor:text:", "Treasurer:date:", "Treasurer:name:", "Treasurer:signature:"])
        self.run_pairs([({"fn": "findSpots", "args": [page, 0]}, found),
                        ({"fn": "outputName", "args": ["lease-signed.pdf"]}, sign.output_name("lease-signed.pdf")),
                        ({"fn": "outputName", "args": ["Lease Signed.PDF", "{name} signed {date}"]},
                         sign.output_name("Lease Signed.PDF", "{name} signed {date}"))])

    def test_in_spots_wants_most_of_the_change_inside(self):
        place = [{"x": 120, "y": 150, "w": 168, "h": 40}]
        boxes = [{"x": 40, "y": 100, "w": 500, "h": 120}, {"x": 130, "y": 160, "w": 60, "h": 12},
                 {"x": 270, "y": 160, "w": 60, "h": 12}, {"x": 200, "y": 170, "w": 0, "h": 0},
                 {"x": 116, "y": 140, "w": 10, "h": 10}]
        self.assertEqual([textdiff.in_spots(b, place) for b in boxes], [False, True, False, False, True])
        self.run_pairs([({"fn": "inSpots", "args": [b, place]}, textdiff.in_spots(b, place)) for b in boxes] +
                       [({"fn": "inSpots", "args": [boxes[4], place, 0]}, textdiff.in_spots(boxes[4], place, 0))])

    def test_labels_and_roles(self):
        pairs = [({"fn": "kindOfLabel", "args": [t]}, spots.kind_of_label(t)) for t in LABELS]
        pairs += [({"fn": "roleOfLabel", "args": [t]}, spots.role_of_label(t)) for t in LABELS]
        for name in PDFS:
            found = self.all_spots(name)
            roles = spots.roles_in(found)
            texts = [[ln["text"] for ln in spots.text_lines(p["items"])] for p in self.pages[name]]
            pairs.append(({"fn": "rolesIn", "args": [found]}, roles))
            for signer in ("Alex Morgan", "Dana Whitcombe", "", None):
                pairs.append(({"fn": "guessRole", "args": [texts, signer, roles]},
                              spots.guess_role(texts, signer, roles)))
        odd = [{"role": r} for r in ("Tenant", "Élève", "agent", "Co-tenant", "Co tenant", "Tenant", "Zed")]
        pairs.append(({"fn": "rolesIn", "args": [odd]}, spots.roles_in(odd)))
        a, b = {"x": 0, "y": 0, "w": 10, "h": 10}, {"x": 5, "y": 5, "w": 20, "h": 3}
        pairs.append(({"fn": "overlap", "args": [a, b]}, spots.overlap(a, b)))
        self.run_pairs(pairs)

    def test_marks_and_progress(self):
        pairs = []
        for name, role in (("tenancy-agreement.pdf", "Tenant"), ("sponsorship-agreement.pdf", "Society"),
                           ("offer-acceptance.pdf", None)):
            found = self.all_spots(name)
            planned = marks.marks_for_spots(found, role, self.kit)
            pairs.append(({"fn": "marksForSpots", "args": [found, role, self.kit]}, planned))
            pages = self.pages[name]
            pairs.append(({"fn": "initialsEveryPage", "args": [pages, planned, "bottom-right"]},
                          marks.initials_every_page(pages, planned, "bottom-right")))
            pairs.append(({"fn": "initialsEveryPage", "args": [pages, [], "bottom-left", 12]},
                          marks.initials_every_page(pages, [], "bottom-left", 12)))
            for who in (role, None, "Landlord"):
                pairs.append(({"fn": "progress", "args": [found, planned[:1], who]},
                              marks.progress(found, planned[:1], who)))
            pairs.append(({"fn": "describeMarks", "args": [planned]}, record.describe_marks(planned)))
        self.run_pairs(pairs)

    def test_strokes(self):
        pairs = []
        for art in (self.kit["signature"], self.kit["initialsMark"]):
            for width in (5, 2.5):
                for s in art["strokes"]:
                    pairs.append(({"fn": "strokeSegments", "args": [s, width]}, marks.stroke_segments(s, width)))
            for box in ({"x": 120, "y": 150.89, "w": 168, "h": 40}, {"x": 118, "y": 494, "w": 48.04, "h": 19}):
                pairs.append(({"fn": "fitStrokes", "args": [art["strokes"], box, art["width"]]},
                              marks.fit_strokes(art["strokes"], box, art["width"])))
            pairs.append(({"fn": "strokesBounds", "args": [art["strokes"]]}, marks.strokes_bounds(art["strokes"])))
        pressure = [[0, 0, 0, 0.2], [10, 3, 16, 0.9], [25, 1, 40, 0.5], [30, 9, 41]]
        pairs.append(({"fn": "strokeSegments", "args": [pressure]}, marks.stroke_segments(pressure)))
        pairs.append(({"fn": "strokeSegments", "args": [[[4, 5]]]}, marks.stroke_segments([[4, 5]])))
        self.run_pairs(pairs)

    def test_lift_ink_masks_are_identical(self):
        rgba = synthetic_rgba()
        pairs = []
        for opts, kwargs in (({}, {}), ({"strength": 0.2}, {"strength": 0.2}),
                             ({"strength": 0.9, "speck": 0.01}, {"strength": 0.9, "speck": 0.01})):
            res = ink.lift_ink(bytes(rgba), 120, 60, **kwargs)
            self.assertTrue(res["found"] or kwargs.get("speck"))
            py = dict(res, alpha=list(res["alpha"]))
            pairs.append(({"fn": "liftInkArray", "args": [rgba, 120, 60, opts]}, py))
            pairs.append(({"fn": "inkWarnings", "args": [py, 120, 60]}, ink.ink_warnings(res, 120, 60)))
        self.run_pairs(pairs)

    def test_dates_names_and_text(self):
        pairs = []
        for day in ("2026-12-13T12:00", "2027-01-05T12:00", "1999-07-31T12:00"):
            d = datetime.fromisoformat(day)
            for fmt in list(marks.DATE_FORMATS) + ["unknown"]:
                pairs.append(({"fn": "formatDate", "args": [{"$date": day}, fmt]}, marks.format_date(d, fmt)))
        for original in ("Lease.pdf", "Lease.PDF", "a/b:c?.pdf", "..hidden.pdf", "Tenancy  agreement (final).pdf",
                         "", "café été.pdf", "#1 & 'odd'.pdf", "Q3 $$ report.pdf", "a$&b.pdf",
                         "cost $1 and $' and $`.pdf"):
            pairs.append(({"fn": "outputName", "args": [original]}, sign.output_name(original)))
        for pattern in ("{name} {date}", "{date} $$ {name} $&"):
            pairs.append(({"fn": "outputName", "args": ["x $&.pdf", pattern, {"$date": WHEN}]},
                          sign.output_name("x $&.pdf", pattern, datetime.fromisoformat(WHEN))))
        for t in TEXTS:
            pairs.append(({"fn": "winAnsiOk", "args": [t]}, marks.win_ansi_ok(t)))
            pairs.append(({"fn": "helveticaWidth", "args": [t, 10.5]}, marks.helvetica_width(t, 10.5)))
            for box in ({"w": 81.57, "h": 14}, {"w": 30, "h": 40}, {"w": 400, "h": 60}):
                pairs.append(({"fn": "fitTextSize", "args": [t, box]}, marks.fit_text_size(t, box)))
        self.run_pairs(pairs)

    def test_validate_kit(self):
        kits = [self.raw_kit, None, "kit", 0, [], {},
                {"format": "dotted-line-kit", "name": "Jo Bloggs-Smith", "dateFormat": "d mmmm yyyy", "ink": "#123ABC",
                 "signature": {"type": "typed", "text": "Jo"}, "initialsMark": {"type": "image", "png": "nope"}},
                {"name": "x" * 130, "initials": "ABCDEFGHIJ", "position": 12, "ink": "red",
                 "signature": {"type": "drawn", "strokes": [[[1, 2], [3], ["4", "5", "6", "7", "8"]], "no", []],
                               "width": "30"},
                 "initialsMark": {"type": "drawn", "strokes": []}},
                {"signature": {"type": "image", "png": "data:image/png;base64,AAAA", "w": "12", "h": None}},
                {"signature": {"type": "drawn", "strokes": [[[1, 2]]], "width": None}, "initialsMark": {"kind": 1}}]
        self.run_pairs([({"fn": "validateKit", "args": [k]}, kit.validate_kit(k)) for k in kits] +
                       [({"fn": "initialsOf", "args": [n]}, kit.initials_of(n))
                        for n in ("Alex Morgan", "jo  bloggs-smith", "", None, "émile zola")])

    def test_saved_forms(self):
        tpl = self.kit["templates"][0]
        pairs = []
        for n in ("timesheet-week-49 (2).pdf", "KIT loan form scan.pdf", "", "2026.pdf", "Dvo\u0159\u00e1k form.PDF"):
            pairs.append(({"fn": "nameStem", "args": [n]}, templates.name_stem(n)))
        fps = []
        for name in PDFS:
            fp = templates.form_fingerprint(self.pages[name], name)
            fps.append(fp)
            pairs.append(({"fn": "formFingerprint", "args": [self.pages[name], name]}, fp))
        scan_fp = dict(fps[PDFS.index("kit-loan-form-scan.pdf")], lines=[[221, 265, 321, 406]])
        variants = fps + [scan_fp, dict(scan_fp, stem="other"), dict(scan_fp, sizes=[[612, 792]]), dict(scan_fp, pages=0)]
        for fp in variants:
            pairs.append(({"fn": "matchTemplate", "args": [fp, tpl]}, templates.match_template(fp, tpl)))
            pairs.append(({"fn": "bestTemplate", "args": [fp, self.kit["templates"]]}, templates.best_template(fp, self.kit["templates"])))
        tenancy = templates.form_fingerprint(self.pages["tenancy-agreement.pdf"], "tenancy-agreement.pdf")
        own = {"id": "t2", "label": "Tenancy", "role": "Tenant", "created": None, "fp": tenancy,
               "marks": [{"kind": "initials", "page": 6, "x": 590, "y": 830, "w": 46, "h": 19}, {"kind": "text", "page": 0, "x": 1, "y": 2, "w": 3, "h": 4, "text": "Hi"}]}
        renamed = templates.form_fingerprint(self.pages["tenancy-agreement.pdf"], "tenancy agreement signed copy.pdf")
        pairs.append(({"fn": "matchTemplate", "args": [renamed, own]}, templates.match_template(renamed, own)))
        pairs.append(({"fn": "applyTemplate", "args": [own, self.pages["tenancy-agreement.pdf"]]},
                      templates.apply_template(own, self.pages["tenancy-agreement.pdf"])))
        pairs.append(({"fn": "applyTemplate", "args": [tpl, self.pages["kit-loan-form-scan.pdf"]]},
                      templates.apply_template(tpl, self.pages["kit-loan-form-scan.pdf"])))
        odd = [{"kind": "tick", "page": 0, "x": 1, "y": 1, "w": 2, "h": 2}, {"kind": "stamp", "page": 0, "x": 1, "y": 1, "w": 2, "h": 2},
               {"kind": "date", "page": 1.5, "x": 1, "y": 1, "w": 2, "h": 2}, {"kind": "date", "page": 0, "x": "1", "y": 1, "w": 2, "h": 2},
               {"kind": "name", "page": 2, "x": 0, "y": 0, "w": 0, "h": 2}, None, {"kind": "text", "page": 0, "x": 0, "y": 0, "w": 5, "h": 5, "text": "x" * 130}]
        pairs.append(({"fn": "validMarks", "args": [odd]}, templates.valid_marks(odd)))
        kits = [{"templates": [tpl, {"fp": {}}, "no", {"fp": tpl["fp"], "marks": []}, dict(tpl, label=None, id=None, role="Tenant")]}]
        pairs += [({"fn": "validateKit", "args": [k]}, kit.validate_kit(k)) for k in kits]
        self.run_pairs(pairs)

    def test_several_people_signing(self):
        member = [sp for i, pg in enumerate(self.pages["membership-form.pdf"]) for sp in spots.find_spots(pg, i)]
        assign = {"Witness": "p-sam"}
        js_ids = lambda ms: [dict((k, v) for k, v in m.items() if k != "id") for m in ms]
        pairs = [({"fn": "personOf", "args": [self.raw_kit, w]}, marks.person_of(self.raw_kit, w)) for w in (None, "p-sam", "nobody")]
        res = support.run_model([{"fn": "marksForPeople", "args": [member, "Member", self.kit, assign]},
                                 {"fn": "marksForSpots", "args": [member, "Witness", self.kit, {"who": "p-sam", "strict": True}]},
                                 {"fn": "progress", "args": [member, [], ["Member", "Witness"]]}])
        self.same(js_ids(res[0]["value"]), js_ids(marks.marks_for_people(member, "Member", self.kit, assign)), "marksForPeople")
        self.same(js_ids(res[1]["value"]), js_ids(marks.marks_for_spots(member, "Witness", self.kit, who="p-sam", strict=True)), "strict")
        self.same(res[2]["value"], marks.progress(member, [], ["Member", "Witness"]), "progress")
        ms = [{"kind": "signature", "page": 0, "x": 1, "y": 2, "w": 3, "h": 4, "who": "p-sam"}, {"kind": "date", "page": 0, "x": 1, "y": 2, "w": 3, "h": 4}]
        doc = {"name": "m.pdf", "sha256": "ab" * 32, "pageCount": 1, "size": 10}
        pairs.append(({"fn": "buildRecord", "args": [doc, ms, self.kit, {"$date": WHEN}, "append"]},
                      record.build_record(doc, ms, self.kit, support.WHEN, "append")))
        odd = {"others": [{"name": "Jo"}, {"name": ""}, "x", {"id": "a", "name": "Al", "signature": {"type": "typed", "text": "Al"}},
                          {"id": "a", "name": "Al two", "initialsMark": {"type": "image", "png": "nope"}}]}
        pairs.append(({"fn": "validateKit", "args": [odd]}, kit.validate_kit(odd)))
        self.run_pairs(pairs)

    def test_word_differences(self):
        a = words("The Tenant will pay the Rent of £725 per calendar month in advance")
        b = words("The Tenant will pay the Rent of £775 per month in advance on time")
        cases = [(a, b), (a, a), ([], b), (a, []), (words("x y z"), words("z y x"))]
        first = support.run_model([{"fn": "diffWords", "args": [x, y]} for x, y in cases])
        pairs = []
        for (x, y), res in zip(cases, first):
            ops = textdiff.diff_words(x, y)
            self.same(res["value"], ops, "diffWords")
            pairs.append(({"fn": "groupChanges", "args": [res["value"]]}, textdiff.group_changes(ops)))
        for name in ("tenancy-agreement.pdf", "returned-tenancy-agreement.pdf"):
            items = self.pages[name][0]["items"]
            pairs.append(({"fn": "wordsOf", "args": [items]}, textdiff.words_of(items)))
        box = {"x": 120, "y": 150, "w": 40, "h": 12}
        found = self.all_spots("tenancy-agreement.pdf")
        pairs.append(({"fn": "inSpots", "args": [box, found]}, textdiff.in_spots(box, found)))
        self.run_pairs(pairs)

    def test_records(self):
        doc = {"name": "tenancy-agreement.pdf", "sha256": "ab" * 32, "pageCount": 7, "size": 7728}
        planned = marks.marks_for_spots(self.all_spots("tenancy-agreement.pdf"), "Tenant", self.kit)
        built = record.build_record(doc, planned, self.kit, datetime.fromisoformat(WHEN), "append")
        pairs = [({"fn": "buildRecord", "args": [doc, planned, self.kit, {"$date": WHEN}, "append"]}, built),
                 ({"fn": "recordPageLines", "args": [built]}, record.record_page_lines(built)),
                 ({"fn": "rangeText", "args": [[1, 2, 3, 5, 7, 8, 10]]}, record.range_text([1, 2, 3, 5, 7, 8, 10]))]
        for mode in ("rewrite", "picture"):
            other = dict(built, saveMode=mode, signer=None, signedAt="not a date")
            pairs.append(({"fn": "recordPageLines", "args": [other]}, record.record_page_lines(other)))
        self.run_pairs(pairs)

    def test_raw_bytes(self):
        pairs = []
        for name in PDFS:
            data = support.sample_bytes(name)
            pairs.append(({"fn": "inspectPdfBytes", "args": [{"$file": support.sample(name)}]},
                          rawpdf.inspect_pdf_bytes(data)))
            pairs.append(({"fn": "signedFieldNames", "args": [{"$file": support.sample(name)}]},
                          rawpdf.signed_field_names(data)))
            pairs.append(({"fn": "repairPdf", "args": [{"$file": support.sample(name)}]}, rawpdf.repair_pdf(data)))
        self.run_pairs(pairs)

    def test_records_cross_over_both_ways(self):
        with support.TempDir() as d:
            py_signed = {}
            for name in self.signed:
                raw = support.sample_bytes(name)
                role = "Society" if "sponsorship" in name else None
                out = sign.sign_bytes(raw, name, support.sample_kit(),
                                      sign.Options(role=role, when=datetime.fromisoformat(WHEN)))[0]
                py_signed[name] = os.path.join(d, "py-" + name)
                with open(py_signed[name], "wb") as f:
                    f.write(out)
            calls = [{"fn": "readRecord", "args": [{"$file": p}]} for p in self.signed.values()]
            calls += [{"fn": "readRecord", "args": [{"$file": p}]} for p in py_signed.values()]
            calls += [{"fn": "extract", "args": [p]} for p in py_signed.values()]
            results = support.run_model(calls)
            n = len(self.signed)
            for i, name in enumerate(self.signed):
                js_record = self.js_signing[name]["record"]
                with open(self.signed[name], "rb") as f:
                    self.same(js_record, record.read_record(f.read()), "Python reads the app's record")
                self.same(results[i]["value"], js_record, "the app reads its own record")
                with open(py_signed[name], "rb") as f:
                    py_record = record.read_record(f.read())
                self.same(results[n + i]["value"], py_record, "the app reads the companion's record")
                self.same(js_record["marks"], py_record["marks"], "both sign the same places")
                self.assertEqual(js_record["signedAt"], py_record["signedAt"])
                pdfjs_pages = results[2 * n + i]["value"]
                self.assertEqual(len(pdfjs_pages), len(self.pages[name]), "pdf.js opens the companion's copy")

    def test_the_companion_verifies_the_apps_signed_copies(self):
        for name, path in self.signed.items():
            with self.subTest(name):
                rep = verify(path, support.sample(name))
                self.assertTrue(rep.ok, json.dumps(rep.data, indent=1, ensure_ascii=False)[:3000])
                self.assertEqual(rep.data["record"]["saveMode"], self.js_signing[name]["saveMode"])

    def test_pypdf_and_pdfjs_find_the_same_places(self):
        for name in ("tenancy-agreement.pdf", "sponsorship-agreement.pdf", "offer-acceptance.pdf"):
            data = support.sample_bytes(name)
            names = rawpdf.signed_field_names(data)
            ours = [s for i, p in enumerate(PdfReader(io.BytesIO(data)).pages)
                    for s in spots.find_spots(read_page(p, names), i)]
            theirs = self.all_spots(name)
            self.assertEqual([(s["page"], s["kind"], s["role"]) for s in ours],
                             [(s["page"], s["kind"], s["role"]) for s in theirs], name)
            for a, b in zip(ours, theirs):
                for k in "xywh":
                    self.assertLessEqual(abs(a[k] - b[k]), 3, "%s page %d %s %s" % (name, a["page"], a["kind"], k))


if __name__ == "__main__":
    unittest.main()
