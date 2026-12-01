"""Decks written by other programs: python-pptx (PowerPoint's own default
template) and LibreOffice Impress, read by both the browser model and the
companion. Each test is skipped when that program is not installed."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))
from ghostdeck import dump, model  # noqa: E402

try:
    import pptx
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    from pptx.util import Inches
except ImportError:  # pragma: no cover
    pptx = None

NODE = shutil.which("node")
SOFFICE = shutil.which("soffice") or shutil.which("libreoffice")


def js_dump(path):
    out = subprocess.run([NODE, os.path.join(ROOT, "tests", "parity_dump.js"), path, "{}"], capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


class FormatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)

    @unittest.skipIf(pptx is None, "python-pptx is not installed")
    def test_a_deck_made_with_powerpoints_default_template(self):
        prs = pptx.Presentation()
        s = prs.slides.add_slide(prs.slide_layouts[0])
        s.shapes.title.text = "Freshers' week plan"
        s.placeholders[1].text = "Committee, September"
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = "Sign-ups doubled to 240 after the stall moved"
        body = s.placeholders[1].text_frame
        body.text = "120 sign-ups last year"
        p = body.add_paragraph()
        p.text = "Stall by the library entrance"
        p.level = 1
        s.notes_slide.notes_text_frame.text = "Thank the stall team."
        s = prs.slides.add_slide(prs.slide_layouts[5])
        s.shapes.title.text = "Sign-ups by day"
        data = CategoryChartData()
        data.categories = ["Mon", "Tue", "Wed"]
        data.add_series("Sign-ups", (60, 100, 80))
        s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), data)
        rows = s.shapes.add_table(3, 2, Inches(7), Inches(2), Inches(2), Inches(1)).table
        for r, (a, b) in enumerate([("Day", "Share"), ("Mon", "25%"), ("Tue", "42%")]):
            rows.cell(r, 0).text, rows.cell(r, 1).text = a, b
        path = os.path.join(self.tmp, "made-by-python-pptx.pptx")
        prs.save(path)
        deck = model.read_pptx(open(path, "rb").read(), "made.pptx")
        self.assertEqual([sl["title"] for sl in deck["slides"]], ["Freshers' week plan", "Sign-ups doubled to 240 after the stall moved", "Sign-ups by day"])
        self.assertEqual(deck["slides"][1]["paras"][1]["level"], 1)
        self.assertEqual(deck["slides"][1]["notes"], "Thank the stall team.")
        self.assertEqual(deck["slides"][2]["charts"][0]["series"][0]["vals"], [60, 100, 80])
        self.assertEqual(deck["slides"][2]["tables"][0]["rows"][2], ["Tue", "42%"])
        if NODE:
            self.assertEqual(json.loads(json.dumps(dump.dump(path, {}))), js_dump(path))

    @unittest.skipIf(not SOFFICE, "LibreOffice is not installed")
    def test_the_sample_deck_saved_as_odp_and_back_by_libreoffice(self):
        src = os.path.join(ROOT, "samples", "case-deck-v1.pptx")
        shutil.copy(src, self.tmp)
        env = dict(os.environ, HOME=self.tmp)
        for fmt, out in (("odp", "odp"), ('pptx:Impress MS PowerPoint 2007 XML', "resaved")):
            subprocess.run([SOFFICE, "--headless", "--convert-to", fmt, "--outdir", os.path.join(self.tmp, out),
                            os.path.join(self.tmp, "case-deck-v1.pptx")], capture_output=True, timeout=180, env=env)
        original = model.read_pptx(open(src, "rb").read(), "v1.pptx")
        for path in (os.path.join(self.tmp, "odp", "case-deck-v1.odp"), os.path.join(self.tmp, "resaved", "case-deck-v1.pptx")):
            if not os.path.exists(path):
                self.skipTest("LibreOffice could not convert the deck here")
            deck = model.read_any(open(path, "rb").read(), os.path.basename(path))
            self.assertEqual([s["title"] for s in deck["slides"]], [s["title"] for s in original["slides"]], path)
            self.assertEqual([s["notes"] for s in deck["slides"]], [s["notes"] for s in original["slides"]], path)
            self.assertEqual([s["hidden"] for s in deck["slides"]], [s["hidden"] for s in original["slides"]], path)
            self.assertEqual([[c["series"][0]["vals"] for c in s["charts"]] for s in deck["slides"]],
                             [[c["series"][0]["vals"] for c in s["charts"]] for s in original["slides"]], path)
            checks = {i["check"] for i in model.analyse(deck)["issues"]}
            for want in ("no-answer-first", "chart-claim", "figure-mismatch", "placeholder", "over-time"):
                self.assertIn(want, checks, path)
            if NODE:
                self.assertEqual(json.loads(json.dumps(dump.dump(path, {}))), js_dump(path), path)

    def test_csv_exports_parse_as_spreadsheets(self):
        import csv
        import io
        deck = model.read_pptx(open(os.path.join(ROOT, "samples", "case-deck-v1.pptx"), "rb").read(), "v1")
        brief = open(os.path.join(ROOT, "samples", "case-brief.txt"), encoding="utf-8").read()
        a = model.analyse(deck, {"brief": brief, "speakers": ["Ava", "Ben"]})
        marks = {a["issues"][0]["id"]: {"status": "fixed", "note": 'Ava: "done", 3 Dec\nchecked'}}
        rows = list(csv.reader(io.StringIO(model.issues_csv(a, marks), newline="")))
        self.assertEqual(len(rows), len(a["issues"]) + 1)
        self.assertTrue(all(len(r) == 8 for r in rows))
        self.assertEqual(rows[1][6:], ["Fixed", 'Ava: "done", 3 Dec\nchecked'])
        run = list(csv.reader(io.StringIO(model.run_sheet_csv(a), newline="")))
        self.assertEqual(len(run), len(a["timing"]["rows"]) + 1)
        self.assertEqual({r[3] for r in run[1:]}, {"Ava", "Ben"})
        runs = [{"at": "x", "slides": [{"n": r["n"], "secs": r["secs"]} for r in a["timing"]["rows"]]}]
        times = list(csv.reader(io.StringIO(model.rehearsal_csv(a, runs), newline="")))
        self.assertEqual(times[-1][:4], ["", "Total", str(a["timing"]["total"]), str(a["timing"]["total"])])
        templ = list(csv.reader(io.StringIO(model.template_csv(), newline="")))
        self.assertEqual(templ[0], ["Slide", "Section", "Title", "Body", "Notes", "Source", "Speaker"])

    def test_the_odp_sample(self):
        deck = model.read_any(open(os.path.join(ROOT, "samples", "impress-deck.odp"), "rb").read(), "impress-deck.odp")
        self.assertEqual(deck["kind"], "odp")
        self.assertEqual(deck["title"], "Kit and travel budget")
        self.assertEqual(deck["slides"][1]["title"], "Away travel costs rose 30% this season")
        self.assertEqual([p["level"] for p in deck["slides"][1]["paras"]][:3], [0, 1, 2])
        self.assertEqual(deck["slides"][1]["charts"][0]["series"][0]["vals"], [2400, 3100])
        self.assertTrue(deck["slides"][4]["hidden"])
        self.assertEqual(deck["slides"][3]["titleSource"], "guessed")
        checks = [i["check"] for i in model.analyse(deck)["issues"]]
        self.assertIn("shares-total", checks)
        self.assertNotIn("chart-claim", checks)


if __name__ == "__main__":
    unittest.main()
