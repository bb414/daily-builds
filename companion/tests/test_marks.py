"""Marks: planning, pen strokes, text sizes and dates."""
import unittest
from datetime import date, datetime, timedelta, timezone

import support
from dottedline.marks import (DATE_FORMATS, fit_box, fit_strokes, fit_text_size, format_date, helvetica_width,
                              initials_every_page, local_iso, mark_text, marks_for_spots, progress, stroke_segments,
                              strokes_bounds, win_ansi_ok)

SPOTS = [
    {"id": "p0s0", "page": 0, "kind": "initials", "role": "Tenant", "x": 124, "y": 780, "w": 48, "h": 19},
    {"id": "p0s1", "page": 0, "kind": "initials", "role": "Landlord", "x": 283, "y": 780, "w": 48, "h": 19},
    {"id": "p1s0", "page": 1, "kind": "text", "role": None, "x": 50, "y": 100, "w": 140, "h": 14},
    {"id": "p1s1", "page": 1, "kind": "unknown", "role": None, "x": 50, "y": 200, "w": 140, "h": 36},
    {"id": "p1s2", "page": 1, "kind": "date", "role": None, "x": 50, "y": 300, "w": 80, "h": 14},
]


class PlanTest(unittest.TestCase):
    def test_marks_for_the_role_and_for_anyone(self):
        marks = marks_for_spots(SPOTS, "Tenant", {"position": "Treasurer"})
        self.assertEqual([(m["spot"], m["kind"]) for m in marks], [("p0s0", "initials"), ("p1s0", "text"),
                                                                   ("p1s2", "date")])
        self.assertEqual(marks[1]["text"], "Treasurer")
        self.assertNotEqual(marks[0]["id"], marks[1]["id"])
        self.assertEqual([m["spot"] for m in marks_for_spots(SPOTS, "Tenant", {})], ["p0s0", "p1s2"])

    def test_initials_on_every_page_without_them(self):
        marks = marks_for_spots(SPOTS, "Tenant", {})
        pages = [{"W": 595.28, "H": 841.89}, {"W": 782, "H": 555}]
        extra = initials_every_page(pages, marks, "bottom-right")
        self.assertEqual(len(extra), 1)
        self.assertEqual((extra[0]["page"], extra[0]["x"], extra[0]["y"], extra[0]["auto"]), (1, 708, 508, True))
        left = initials_every_page(pages, [], "bottom-left", 10)
        self.assertEqual([m["x"] for m in left], [10, 10])

    def test_progress(self):
        marks = marks_for_spots(SPOTS, "Tenant", {})
        p = progress(SPOTS, marks, "Tenant")
        self.assertEqual((p["needed"], p["done"], p["left"], p["pagesLeft"]), (3, 2, 1, [1]))
        self.assertEqual(progress(SPOTS, [], None)["needed"], 4)

    def test_mark_text(self):
        kit = {"name": "Alex Morgan", "dateFormat": "d mmmm yyyy"}
        when = date(2026, 12, 3)
        self.assertEqual(mark_text({"kind": "date"}, kit, when), "3 December 2026")
        self.assertEqual(mark_text({"kind": "name"}, kit, when), "Alex Morgan")
        self.assertEqual(mark_text({"kind": "name", "text": "A. Morgan"}, kit, when), "A. Morgan")
        self.assertEqual(mark_text({"kind": "signature"}, kit, when), "")


class StrokeTest(unittest.TestCase):
    def test_segments_follow_the_points(self):
        stroke = [[0, 0, 0], [10, 0, 12], [20, 5, 24]]
        segs = stroke_segments(stroke, 4)
        self.assertEqual(len(segs), 8)
        self.assertEqual((segs[0]["x1"], segs[0]["y1"]), (0, 0))
        self.assertEqual((segs[-1]["x2"], segs[-1]["y2"]), (20, 5))
        self.assertTrue(all(1.8 <= s["w"] <= 5 for s in segs))
        self.assertEqual(stroke_segments([[3, 4]]), [{"x1": 3, "y1": 4, "x2": 3.01, "y2": 4, "w": 5}])
        self.assertEqual(stroke_segments([]), [])

    def test_pressure_sets_the_width(self):
        light = stroke_segments([[0, 0, 0, 0.1], [50, 0, 10, 0.1]], 5)
        heavy = stroke_segments([[0, 0, 0, 1.0], [50, 0, 10, 1.0]], 5)
        self.assertLess(light[-1]["w"], heavy[-1]["w"])

    def test_fitted_ink_stays_inside_the_box(self):
        kit = support.sample_kit()
        strokes = kit["signature"]["strokes"]
        b = strokes_bounds(strokes)
        self.assertTrue(b[0] >= 0 and b[2] <= 600 and b[1] >= 0 and b[3] <= 200)
        box = {"x": 120, "y": 150, "w": 168, "h": 40}
        segs = fit_strokes(strokes, box, 5)
        xs = [v for s in segs for v in (s["x1"], s["x2"])]
        ys = [v for s in segs for v in (s["y1"], s["y2"])]
        self.assertGreaterEqual(min(xs), box["x"])
        self.assertLessEqual(max(xs), box["x"] + box["w"])
        self.assertGreaterEqual(min(ys), box["y"])
        self.assertLessEqual(max(ys), box["y"] + box["h"])
        self.assertEqual(strokes_bounds([]), [0, 0, 1, 1])

    def test_fit_box_keeps_the_aspect(self):
        self.assertEqual(fit_box(2, {"x": 0, "y": 0, "w": 100, "h": 20}), {"x": 30, "y": 0, "w": 40, "h": 20})
        self.assertEqual(fit_box(2, {"x": 0, "y": 0, "w": 100, "h": 20}, "left")["x"], 0)


class TextTest(unittest.TestCase):
    def test_win_ansi(self):
        self.assertTrue(win_ansi_ok("Alex Morgan \u00a3725 \u20ac \u2014 Zo\u00eb"))
        self.assertFalse(win_ansi_ok("\u0141ukasz"))
        self.assertFalse(win_ansi_ok("\U0001F600"))
        self.assertFalse(win_ansi_ok("tab\there"))

    def test_widths_and_sizes(self):
        self.assertAlmostEqual(helvetica_width("Hello", 10), 22.78)
        self.assertAlmostEqual(helvetica_width("\u00a3\u0141", 10), 11.16)
        self.assertEqual(fit_text_size("13/12/2026", {"w": 81.57, "h": 14}), 10.92)
        self.assertEqual(fit_text_size("x" * 200, {"w": 50, "h": 14}), 5)

    def test_dates_in_every_format(self):
        d = date(2026, 3, 7)
        got = {f: format_date(d, f) for f in DATE_FORMATS}
        self.assertEqual(got, {"dd/mm/yyyy": "07/03/2026", "d mmmm yyyy": "7 March 2026", "yyyy-mm-dd": "2026-03-07",
                               "dd.mm.yyyy": "07.03.2026", "mm/dd/yyyy": "03/07/2026"})
        self.assertEqual(format_date(d, "unknown"), "07/03/2026")

    def test_local_iso_has_the_offset(self):
        self.assertRegex(local_iso(datetime(2026, 12, 13, 10, 4)), r"^2026-12-13T10:04:00[+-]\d\d:\d\d$")
        when = datetime(2026, 12, 13, 10, 4, tzinfo=timezone(timedelta(hours=-5, minutes=-30)))
        self.assertEqual(datetime.fromisoformat(local_iso(when)), when)


if __name__ == "__main__":
    unittest.main()
