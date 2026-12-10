"""Checks that the figures quoted in the README come from the tool itself.

The worked example is recomputed from the sample data with the Python model
(which the agreement tests hold equal to the app) and the companion's history
command, and every figure the README states must match.
"""

import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "companion"))

from whatmoved import model  # noqa: E402

SAMPLE = os.path.join(ROOT, "data", "sample")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def money(pence):
    return model.money(pence, "GBP")


class ReadmeFigures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.readme = read(os.path.join(ROOT, "README.md"))
        weekly = os.path.join(SAMPLE, "weekly")
        names = sorted(n for n in os.listdir(weekly) if n.endswith(".csv"))[-6:]
        files = [{"name": n, "text": read(os.path.join(weekly, n))} for n in names]
        files.append({"name": "targets-2026-q4.csv", "text": read(os.path.join(SAMPLE, "targets-2026-q4.csv"))})
        agreed = json.loads(read(os.path.join(SAMPLE, "agreed-2026-11-30.json")))["agreed"]
        cls.r = model.analyse({"files": files, "agreed": agreed})

    def assertQuoted(self, text):
        self.assertTrue(text in self.readme, "README does not say: %s" % text)

    def test_bridge(self):
        b = self.r["cmp"]["bridge"]
        c = self.r["cmp"]["counts"]
        self.assertTrue(b["balanced"])
        self.assertQuoted("| Start, 30 Nov | %s |" % money(b["start"]))
        self.assertQuoted("| New (%d deals) | +%s |" % (c["new"], money(b["new"])))
        self.assertQuoted("| Pushed out (%d) | −%s |" % (c["pushed"], money(b["pushed"])))
        self.assertQuoted("| Won (%d) | −%s |" % (c["won"], money(b["won"])))
        self.assertQuoted("| Lost (%d) | −%s |" % (c["lost"], money(b["lost"])))
        self.assertQuoted("| **End, 7 Dec** | **%s** |" % money(b["end"]))

    def test_forecast_and_headline(self):
        t = self.r["forecastB"]["total"]
        self.assertQuoted("%s won, %s with commit, %s with best case" % (money(t["won"]), money(t["commitForecast"]), money(t["bestForecast"])))
        self.assertQuoted("%s weighted" % money(t["weightedForecast"]))
        self.assertQuoted("cover the %s left to target only %.1f times" % (money(t["gap"]), model.js_round(t["coverage"] * 10) / 10))
        self.assertQuoted("(still %s short of target)" % money(t["targetPence"] - t["bestForecast"]))
        a = self.r["forecastA"]["total"]
        self.assertQuoted("commit fell by %s" % money(a["commit"] - t["commit"]))

    def test_checks_and_promises(self):
        issues = self.r["issues"]
        deals = {i["key"] for i in issues}
        self.assertQuoted("%d checks on %d deals" % (len(issues), len(deals)))
        high = [i for i in issues if i["severity"] == "high"]
        self.assertEqual(len(high), 1)
        self.assertIn("Millbrook Brewing", high[0]["deal"]["name"])
        kept = [p for p in self.r["promises"] if p["status"] == "kept"]
        self.assertEqual(len(kept), 2)
        self.assertQuoted("two are now in the CRM")

    def test_close_dates_and_weeks(self):
        tot = self.r["weekly"]["total"]
        self.assertQuoted("%d deals were due to close before the next export; %d did, %d were pushed and %d were left with a date in the past"
                          % (tot["due"], tot["closed"], tot["pushed"], tot["overdue"]))
        priya = [p for p in self.r["weekly"]["people"] if p["name"] == "Priya Natarajan"][0]
        self.assertEqual(priya["closed"], 0)
        self.assertQuoted("closed none of her %d" % priya["due"])
        first = self.r["weekly"]["weeks"][0]
        self.assertQuoted("from %s on 9 November" % money(first["bridge"]["end"]))

    def test_history_figures(self):
        with tempfile.TemporaryDirectory() as out:
            env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "companion"))
            subprocess.run([sys.executable, "-m", "whatmoved", "history", os.path.join(SAMPLE, "weekly"),
                            "--targets", os.path.join(SAMPLE, "targets-2026-q4.csv"), "--out", out],
                           check=True, env=env, stdout=subprocess.DEVNULL)
            rates = json.loads(read(os.path.join(out, "stage-rates.json")))
            for s in rates["stages"]:
                self.assertQuoted("| %s | %d%% (%d won, %d lost)" % (s["name"], model.js_round(s["winRate"] * 100), s["won"], s["lost"]))
            with open(os.path.join(out, "backtest.csv"), encoding="utf-8-sig") as f:
                rows = [r for r in csv.DictReader(f) if r["Window"] == "Q3 2026"]
            exports = [r for r in rows if r["Export"][:1].isdigit()]
            self.assertQuoted("%d exports during the quarter" % len(exports))
            actual = rows[0]["Actually won"]
            self.assertQuoted("£%s actually won" % format(int(float(actual)), ","))
            verdicts = [r["Verdict"] for r in rows if r["Verdict"]]
            self.assertTrue(verdicts and "Won plus commit" in verdicts[0], verdicts)


if __name__ == "__main__":
    unittest.main()
