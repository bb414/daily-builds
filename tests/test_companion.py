"""Tests for the companion's commands (python -m fair_hearing ...).

Every command is tested through its job function in fair_hearing.jobs, and
at least once as a real subprocess. Files are written only to temporary
folders; the inputs are the shipped samples in data/.

    python3 -m unittest discover -s tests -p "test_*.py" -v
"""

import csv
import html.parser
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
SAMPLE = os.path.join(DATA, "sample-project.json")
SHEETS = os.path.join(DATA, "score-sheets")
TEAMS = os.path.join(DATA, "winter-case-challenge-teams.csv")
JUDGES = os.path.join(DATA, "winter-case-challenge-judges.csv")
MESSY_TEAMS = os.path.join(DATA, "messy-teams-export.csv")
DEV = os.path.join(HERE, "fixtures", "dev-project.json")
LEAGUE = os.path.join(HERE, "fixtures", "league-project.json")
STAMP = "20261201T090000Z"
sys.path.insert(0, ROOT)

from fair_hearing import jobs as J  # noqa: E402
from fair_hearing import model as M  # noqa: E402
from fair_hearing import report as R  # noqa: E402
from fair_hearing import stress as S  # noqa: E402


NODE = shutil.which("node")


def node_call(fn, *args):
    proc = subprocess.run([NODE, os.path.join(HERE, "js_bridge.js")], input=json.dumps({"fn": fn, "args": list(args)}),
                          capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(proc.stdout)


def cli(*args, check=None):
    proc = subprocess.run([sys.executable, "-m", "fair_hearing"] + list(args), cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if check is not None and proc.returncode != check:
        raise AssertionError("exit %d, expected %d\nstdout:\n%s\nstderr:\n%s" % (proc.returncode, check, proc.stdout[-3000:], proc.stderr[-3000:]))
    return proc


def sample_state():
    with open(SAMPLE, encoding="utf-8-sig") as f:
        return M.run_all(M.load_project(f.read()))


def read_str(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return f.read()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


class TempDir(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="fair-hearing-test-")
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def write(self, name, data):
        p = self.path(name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data if isinstance(data, bytes) else data.encode("utf-8"))
        return p


def assert_valid_ics(tc, path):
    data = read_bytes(path)
    text = data.decode("utf-8")
    name = os.path.basename(path)
    tc.assertTrue(text.endswith("\r\n"), name + " should end with CRLF")
    tc.assertNotIn("\n", text.replace("\r\n", ""), name + " has a bare LF")
    tc.assertNotIn("\r", text.replace("\r\n", ""), name + " has a bare CR")
    lines = text.split("\r\n")[:-1]
    for ln in lines:
        tc.assertLessEqual(len(ln.encode("utf-8")), 75, "%s has a line over 75 octets: %r" % (name, ln[:40]))
    unfolded = []
    for ln in lines:
        if ln.startswith(" "):
            unfolded[-1] += ln[1:]
        else:
            unfolded.append(ln)
    tc.assertEqual(unfolded[0], "BEGIN:VCALENDAR")
    tc.assertEqual(unfolded[-1], "END:VCALENDAR")
    stack, events = [], 0
    for ln in unfolded:
        if ln.startswith("BEGIN:"):
            stack.append(ln[6:])
            if ln == "BEGIN:VEVENT":
                events += 1
                fields = set()
        elif ln.startswith("END:"):
            tc.assertTrue(stack and stack[-1] == ln[4:], "%s: %s does not close %s" % (name, ln, stack[-1:] or "nothing"))
            if ln == "END:VEVENT":
                tc.assertTrue({"UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"} <= fields, "%s: an event lacks %s" % (name, {"UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY"} - fields))
            stack.pop()
        elif stack and stack[-1] == "VEVENT":
            fields.add(ln.split(":", 1)[0].split(";", 1)[0])
    tc.assertEqual(stack, [], name + " has unclosed blocks")
    if events:
        tc.assertIn("DTSTAMP:" + STAMP, text)
    return events


class HTMLCheck(html.parser.HTMLParser):
    """Collects tags, and checks that non-void tags are closed in order."""
    VOID = {"meta", "link", "br", "img", "hr", "input", "col", "area", "base", "source", "wbr", "circle", "line", "rect", "path"}

    def __init__(self):
        super().__init__()
        self.stack, self.errors, self.tags = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        if tag not in self.VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag):
        if tag in self.VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append("</%s> while %s is open" % (tag, self.stack[-1:] or "nothing"))
        else:
            self.stack.pop()


def assert_self_contained_html(tc, path):
    text = read_bytes(path).decode("utf-8")
    name = os.path.basename(path)
    tc.assertTrue(text.startswith("<!doctype html>"), name)
    tc.assertNotIn('src="http', text)
    tc.assertNotIn('href="http', text)
    tc.assertNotIn("http", text, name + " mentions http")
    tc.assertNotIn("<script", text)
    tc.assertNotIn("@import", text)
    tc.assertNotIn("<link", text)
    tc.assertIn("@media print", text)
    p = HTMLCheck()
    p.feed(text)
    p.close()
    tc.assertEqual(p.errors, [], name)
    tc.assertEqual(p.stack, [], name + " has unclosed tags")
    return text, p


# ----------------------------------------------------------------------
# Reading files
# ----------------------------------------------------------------------
class TestReadingFiles(TempDir):
    CSV = "Name,Organisation\r\nZo\u00eb O\u2019Brien,Caf\u00e9 Partners\r\n"

    def test_encodings(self):
        cases = {"utf8.csv": self.CSV.encode("utf-8"), "bom.csv": b"\xef\xbb\xbf" + self.CSV.encode("utf-8"),
                 "le.csv": b"\xff\xfe" + self.CSV.encode("utf-16-le"), "be.csv": b"\xfe\xff" + self.CSV.encode("utf-16-be"),
                 "ansi.csv": self.CSV.encode("cp1252")}
        for name, data in cases.items():
            with self.subTest(name):
                self.assertEqual(J.read_text(self.write(name, data)), self.CSV)
        # bytes that Windows-1252 leaves undefined read as the C1 controls, as in a browser
        self.assertEqual(J.read_text(self.write("odd.csv", b"a\x81b\x9dc\xe9")), "a\x81b\x9dc\u00e9")

    def test_refused_files(self):
        for name in ("teams.xlsx", "teams.XLS", "teams.ods", "notes.docx"):
            with self.subTest(name):
                with self.assertRaises(J.JobError) as e:
                    J.read_text(self.write(name, b"whatever"))
                self.assertIn("Save or export it as CSV first", str(e.exception))
        with self.assertRaises(J.JobError) as e:
            J.read_text(self.write("disguised.csv", b"PK\x03\x04" + b"\x00" * 40))
        self.assertIn("spreadsheet workbook", str(e.exception))
        with self.assertRaises(J.JobError) as e:
            J.read_text(self.write("binary.csv", b"a\x00b\x00" * 20 + b"\xff\xd8"))
        self.assertIn("does not look like a text file", str(e.exception))
        proc = cli("check", "--teams", self.write("t.xlsx", b"x"), "--judges", JUDGES, check=2)
        self.assertIn("t.xlsx is a XLSX file", proc.stderr)

    def test_utf16_teams_read_like_utf8(self):
        with open(TEAMS, encoding="utf-8-sig") as f:
            text = f.read()
        le = self.write("teams-utf16.csv", b"\xff\xfe" + text.encode("utf-16-le"))
        a = J.check(teams=TEAMS, judges=JUDGES)["state"]["teams"]
        b = J.check(teams=le, judges=JUDGES)["state"]["teams"]
        self.assertEqual(a, b)


# ----------------------------------------------------------------------
# check
# ----------------------------------------------------------------------
class TestCheck(TempDir):
    def test_clean_sample_passes(self):
        r = J.check(project=SAMPLE)
        self.assertEqual(r["exit_code"], 0)
        self.assertEqual(r["counts"]["error"], 0)
        self.assertEqual(len(r["conflicts"]), 9)
        self.assertTrue(any("winter-case-challenge-scores.csv" in g["file"] for g in r["groups"]))
        self.assertIn("18 teams and 12 judges read", r["summary"])
        text = R.check_text(r)
        self.assertIn("Grace Mwangi and Foxglove", text)
        self.assertTrue(text.rstrip().endswith(r["summary"]))

    def test_messy_export_fails(self):
        r = J.check(teams=MESSY_TEAMS, judges=JUDGES)
        self.assertEqual(r["exit_code"], 1)
        self.assertTrue(any(i["level"] == "error" and "has no team name" in i["message"] for g in r["groups"] for i in g["issues"]))
        self.assertEqual(r["groups"][0]["file"], "messy-teams-export.csv")

    def test_csv_files_carry_a_byte_order_mark_for_excel(self):
        out = self.path("bom")
        J.draw(project=SAMPLE, out=out, stamp="20261201T090000Z")
        with open(os.path.join(out, "order-of-play.csv"), "rb") as f:
            self.assertTrue(f.read().startswith(b"\xef\xbb\xbf"))
        with open(os.path.join(out, "everything.ics"), "rb") as f:
            self.assertTrue(f.read().startswith(b"BEGIN:VCALENDAR"))

    def test_column_choices_on_the_command_line(self):
        path = os.path.join(self.tmp, "crews.csv")
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write("Crew,Where from,Person A,Person B\nOwls,X Uni,Ana Silva,Ben Ode\nHawks,Y Uni,Cy Ng,Di Ray\n")
        bad = J.check(teams=path, judges=JUDGES)
        self.assertEqual(bad["exit_code"], 1)
        good = J.check(teams=path, judges=JUDGES, team_columns=["team=Crew", "institution=Where from"])
        self.assertEqual(good["exit_code"], 0)
        self.assertIn("2 teams", good["summary"])
        out = cli("check", "--teams", path, "--judges", JUDGES, "--team-column", "team=Crew", check=0)
        self.assertIn("0 to fix", out.stdout)
        with self.assertRaises(J.JobError):
            J.parse_column_choices(["no equals sign"])
        self.assertEqual(J.parse_column_choices(["institution="]), {"institution": "(none)"})

    def test_subprocess(self):
        ok = cli("check", "--project", SAMPLE, check=0)
        self.assertIn("Note  Team Copperleaf signed up 2 times", ok.stdout)
        self.assertIn("0 to fix", ok.stdout)
        bad = cli("check", "--teams", MESSY_TEAMS, "--judges", JUDGES, check=1)
        self.assertIn("Fix   Row", bad.stdout)
        self.assertIn("1 to fix", bad.stdout)

    def test_scores_folder_and_inputs(self):
        r = J.check(teams=TEAMS, judges=JUDGES, scores=[SHEETS])
        self.assertEqual([g["file"].split(" (")[0] for g in r["groups"][3:15]], sorted(os.listdir(SHEETS)))
        self.assertEqual(sum(sf["count"] for sf in r["state"]["scoreFiles"]), 74)
        with self.assertRaises(J.JobError):
            J.check(teams=TEAMS)
        with self.assertRaises(J.JobError):
            J.check(teams=TEAMS, judges=self.path("missing.csv"))
        bad = self.write("bad.json", "{not json")
        with self.assertRaises(J.JobError) as e:
            J.check(project=bad)
        self.assertIn("not valid JSON", str(e.exception))


# ----------------------------------------------------------------------
# draw
# ----------------------------------------------------------------------
class TestDraw(TempDir):
    def test_reproduces_the_apps_draw(self):
        with open(SAMPLE, encoding="utf-8-sig") as f:
            saved = json.load(f)
        r = J.draw(project=SAMPLE, out=self.path("out"), stamp=STAMP)
        self.assertEqual(r["draw"]["seed"], saved["format"]["seed"])
        self.assertEqual(r["draw"]["cells"], saved["draw"]["cells"])
        self.assertEqual(r["draw"]["panels"], saved["draw"]["panels"])
        with open(self.path("out", "project.json"), encoding="utf-8-sig") as f:
            text = f.read()
        p = M.load_project(text)
        self.assertEqual(p["draw"]["cells"], saved["draw"]["cells"])
        self.assertEqual(p["format"]["seed"], saved["format"]["seed"])
        self.assertEqual(text, M.save_project(r["project"]))

    def test_keeps_a_saved_draw_unless_asked(self):
        # A draw moved by hand in the app is kept, so the handouts match what people were sent.
        with open(SAMPLE, encoding="utf-8-sig") as f:
            saved = json.load(f)
        cells = saved["draw"]["cells"]
        cells[0][0], cells[1][0] = cells[1][0], cells[0][0]
        moved = self.write("moved.json", json.dumps(saved))
        r = J.draw(project=moved, date="2026-12-05")
        self.assertTrue(r["kept"])
        self.assertEqual(r["draw"]["cells"], cells)
        self.assertIn("Kept the draw saved in the project", R.draw_text(r))
        again = J.draw(project=moved, redraw=True)
        self.assertFalse(again["kept"])
        self.assertNotEqual(again["draw"]["cells"], cells)
        self.assertFalse(J.draw(project=moved, rooms="Room A,Room B,Room C")["kept"])
        self.assertTrue(J.draw(project=moved, team_columns=[], judge_columns=[])["kept"])  # as the command line passes them
        proc = cli("draw", "--project", moved, check=0)
        self.assertIn("Kept the draw saved in the project", proc.stdout)
        # A saved draw that no longer fits is refused rather than quietly replaced.
        saved["format"]["rooms"] = ["Room A"]
        shrunk = self.write("shrunk.json", json.dumps(saved))
        with self.assertRaises(J.JobError) as cm:
            J.draw(project=shrunk)
        self.assertIn("--redraw", str(cm.exception))

    def test_breaks_flag(self):
        r = J.draw(teams=TEAMS, judges=JUDGES, breaks=["2:15:Coffee", "4:30"])
        self.assertEqual(r["state"]["format"]["heats"]["breaks"], [{"afterSlot": 2, "minutes": 15, "label": "Coffee"}, {"afterSlot": 4, "minutes": 30, "label": "Break"}])
        for bad in ("two:15", "3", "0:10", "3:-5"):
            with self.subTest(bad):
                with self.assertRaises(J.JobError):
                    J.draw(teams=TEAMS, judges=JUDGES, breaks=[bad])

    def test_files_and_calendars(self):
        out = self.path("out")
        r = J.draw(project=SAMPLE, out=out, stamp=STAMP)
        st = r["state"]
        for name in ("project.json", "order-of-play.csv", "everything.ics", "conflict-register.csv", "score-template.csv", "mail-merge-teams.csv", "mail-merge-judges.csv"):
            self.assertTrue(os.path.isfile(os.path.join(out, name)), name)
        self.assertEqual(len(os.listdir(os.path.join(out, "teams"))), 2 * len(st["teams"]))
        self.assertEqual(len(os.listdir(os.path.join(out, "judges"))), 2 * len(st["judges"]))
        self.assertEqual(len(r["written"]), 7 + 2 * 18 + 2 * 12)
        self.assertEqual(assert_valid_ics(self, os.path.join(out, "everything.ics")), len(M.events_for_all(st)))
        for kind, people, events in (("teams", st["teams"], M.events_for_team), ("judges", st["judges"], M.events_for_judge)):
            slugs = J.slugs_for(people)
            for x in people:
                base = os.path.join(out, kind, slugs[x["id"]])
                with self.subTest(base):
                    self.assertEqual(assert_valid_ics(self, base + ".ics"), len(events(st, x["id"])))
                    with open(base + ".txt", encoding="utf-8-sig") as f:
                        self.assertEqual(f.read(), (M.team_itinerary if kind == "teams" else M.judge_itinerary)(st, x["id"]) + "\n")
        self.assertTrue(os.path.isfile(os.path.join(out, "teams", "hawthorn-and-co.txt")))
        self.assertTrue(os.path.isfile(os.path.join(out, "judges", "dr-ruth-calloway.ics")))
        with open(os.path.join(out, "order-of-play.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.order_of_play_csv(st))
        with open(os.path.join(out, "mail-merge-judges.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.mail_merge(st, "judges"))

    def test_reproducible_output(self):
        J.draw(project=SAMPLE, out=self.path("a"), stamp=STAMP)
        J.draw(project=SAMPLE, out=self.path("b"), stamp=STAMP)
        for folder, _, files in os.walk(self.path("a")):
            for name in files:
                other = os.path.join(self.path("b"), os.path.relpath(os.path.join(folder, name), self.path("a")))
                self.assertEqual(read_bytes(os.path.join(folder, name)), read_bytes(other), name)

    def test_tries_keeps_the_lowest_penalty(self):
        # In the 24-team league fixture seed 6 draws worse (1,780) than seeds 7 and 8 (1,380 each),
        # so trying 6, 7 and 8 must skip 6 and, of the tie, keep the lower seed.
        st = M.run_all(M.load_project(read_str(LEAGUE)))
        penalties = {s: M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": s})["penalty"] for s in (6, 7, 8)}
        self.assertGreater(penalties[6], penalties[7])
        self.assertEqual(penalties[7], penalties[8])
        r = J.draw(project=LEAGUE, seed=6, tries=3)
        self.assertEqual({t["seed"]: t["penalty"] for t in r["tried"]}, penalties)
        self.assertEqual(r["draw"]["seed"], 7)
        self.assertEqual(r["project"]["format"]["seed"], 7)
        self.assertEqual((r["spread"]["lowest"], r["spread"]["highest"]), (penalties[7], penalties[6]))
        self.assertEqual(r["draw"], M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": 7}))
        self.assertIn("Seed 7 had the lowest", R.draw_text(r))
        # when every seed ties, the first is kept
        same = J.draw(project=SAMPLE, tries=4)
        self.assertEqual(len(set(t["penalty"] for t in same["tried"])), 1)
        self.assertEqual(same["draw"]["seed"], same["tried"][0]["seed"])
        self.assertIn("every one gave a penalty of", R.draw_text(same))

    def test_quick_flags_and_format_file(self):
        fmt = self.write("format.json", json.dumps({"heats": {"present": 12, "breaks": [{"afterSlot": 2, "minutes": 10, "label": "Coffee"}]}, "final": {"room": "Great Hall"}}))
        r = J.draw(teams=TEAMS, judges=JUDGES, format_path=fmt, event="Spring Pitch", date="6/3/2027", rooms="North, South", start="1.30pm", panel=2, seed=3)
        f = r["state"]["format"]
        self.assertEqual((f["eventName"], f["date"], f["rooms"], f["heats"]["start"], f["panelSize"], f["seed"]), ("Spring Pitch", "2027-03-06", ["North", "South"], 810, 2, 3))
        self.assertEqual((f["heats"]["present"], f["heats"]["questions"], f["heats"]["breaks"][0]["label"], f["final"]["room"]), (12, 10, "Coffee", "Great Hall"))
        self.assertEqual(r["draw"], M.make_draw(r["state"]["teams"], r["state"]["judges"], r["state"]["conflicts"], f, {"seed": 3}))
        for bad in ({"date": "the fifth"}, {"start": "lunchtime"}, {"rooms": " , "}, {"tries": 0}):
            with self.subTest(bad):
                with self.assertRaises(J.JobError):
                    J.draw(teams=TEAMS, judges=JUDGES, **bad)

    def test_no_date_means_no_calendars(self):
        r = J.draw(teams=TEAMS, judges=JUDGES, out=self.path("out"))
        self.assertFalse(os.path.exists(self.path("out", "everything.ics")))
        self.assertTrue(r["warnings"])
        self.assertTrue(os.path.isfile(self.path("out", "teams", "granite.txt")))

    def test_subprocess(self):
        proc = cli("draw", "--project", SAMPLE, "--out", self.path("out"), "--stamp", STAMP, check=0)
        self.assertIn("Order of play", proc.stdout)
        self.assertIn("(seed 7, penalty 960)", proc.stdout)
        self.assertIn("Wrote 67 files.", proc.stdout)
        assert_valid_ics(self, self.path("out", "everything.ics"))
        proc = cli("draw", "--teams", TEAMS, "--judges", JUDGES, "--date", "not a date", check=2)
        self.assertIn("Could not read the date", proc.stderr)


# ----------------------------------------------------------------------
# collect
# ----------------------------------------------------------------------
class TestCollect(TempDir):
    def test_merged_sheets_match_the_main_sheet(self):
        r = J.collect(SHEETS, SAMPLE, out=self.path("merged.csv"))
        merged, main = r["state"], sample_state()
        self.assertEqual(merged["decision"]["through"], main["decision"]["through"])
        self.assertEqual(merged["finalRanking"], main["finalRanking"])
        for key in ("heatResults", "finalResults"):
            a = {t["teamId"]: t for t in merged[key]["teams"]}
            b = {t["teamId"]: t for t in main[key]["teams"]}
            self.assertEqual(set(a), set(b))
            for tid in a:
                self.assertLess(abs(a[tid]["adjusted"] - b[tid]["adjusted"]), 0.15, "%s %s" % (key, tid))
        self.assertEqual(r["sheets"], 74)
        self.assertEqual([x["file"] for x in r["files"]], sorted(os.listdir(SHEETS)))
        self.assertEqual(set(x["layout"] for x in r["files"]), {"wide", "long", "total"})
        self.assertEqual(r["duplicates"], [])

    def test_merged_file_is_exact(self):
        # Reading the merged file gives exactly the marks the separate files give.
        st = sample_state()
        ctx = {"teams": st["teams"], "judges": st["judges"], "rubric": st["format"]["rubric"]}
        separate = []
        for name in sorted(os.listdir(SHEETS)):
            separate += M.import_scores(J.read_text(os.path.join(SHEETS, name)), ctx)["entries"]
        merged = M.import_scores(J.collect(SHEETS, SAMPLE)["merged"], ctx)["entries"]
        a = M.check_scores(separate, ctx)["scored"]
        b = M.check_scores(merged, ctx)["scored"]
        self.assertEqual(len(a), len(b))
        for x, y in zip(sorted(a, key=lambda e: (e["judgeId"], e["teamId"], e["round"])), sorted(b, key=lambda e: (e["judgeId"], e["teamId"], e["round"]))):
            self.assertEqual((x["judgeId"], x["teamId"], x["round"], x["comment"]), (y["judgeId"], y["teamId"], y["round"], y["comment"]))
            self.assertTrue(math.isclose(x["pct"], y["pct"], rel_tol=1e-12), (x, y))

    def test_duplicates_fractions_and_chase(self):
        folder = self.path("sheets")
        os.makedirs(folder)
        for name in ("01-helen-achterberg.csv", "04-marcus-feld.csv"):
            shutil.copy(os.path.join(SHEETS, name), os.path.join(folder, name))
        shutil.copy(os.path.join(SHEETS, "01-helen-achterberg.csv"), os.path.join(folder, "05-helen-again.csv"))
        self.write("sheets/06-grid.csv", ",Tom Okonjo,Sunita Rao\r\nGranite,7/10,\r\nJuniper,,41/50\r\nNorthstar,8 out of 10,\r\n")
        self.write("sheets/notes.md", "ignored: not a sheet")
        r = J.collect(folder, SAMPLE, out=self.path("merged.csv"), chase=self.path("chase.csv"), save_project=self.path("scored.json"))
        self.assertEqual([x["file"] for x in r["files"]], ["01-helen-achterberg.csv", "04-marcus-feld.csv", "05-helen-again.csv", "06-grid.csv"])
        dup = [d for d in r["duplicates"] if d["judge"] == "Helen Achterberg"]
        helen = M.import_scores(J.read_text(os.path.join(SHEETS, "01-helen-achterberg.csv")),
                                {"teams": r["state"]["teams"], "judges": r["state"]["judges"], "rubric": r["state"]["format"]["rubric"]})["entries"]
        self.assertEqual(len(dup), len(set((e["judgeId"], e["teamId"], e["round"]) for e in helen)))
        self.assertEqual(dup[0]["files"], ["01-helen-achterberg.csv", "05-helen-again.csv"])
        with open(self.path("merged.csv"), encoding="utf-8-sig", newline="") as f:
            merged = f.read()
        self.assertIn("Tom Okonjo,Granite,Heats,,,,,,7/10,10,,06-grid.csv", merged)
        self.assertIn("Sunita Rao,Juniper,Heats,,,,,,41,50,,06-grid.csv", merged)
        st = r["state"]
        granite = [x for x in st["scored"] if x["judgeId"] == "j-tom-okonjo" and x["teamId"] == "t-granite"]
        self.assertEqual(len(granite), 1)
        self.assertAlmostEqual(granite[0]["pct"], 70.0)
        # The chase list: what the draw expects but nobody sent, with emails, rooms and times
        with open(self.path("chase.csv"), encoding="utf-8-sig", newline="") as f:
            chase = f.read()
        self.assertTrue(chase.startswith("Judge,Email,Team,Round,Room,Time\r\n"))
        self.assertEqual(len(r["chase"]), len(st["missing"]) + len(st.get("finalMissing") or []))
        self.assertTrue(any(c["judge"] == "James Whitlock" and c["email"] and c["round"] == "Heats" and c["time"] for c in r["chase"]))
        self.assertTrue(any(c["round"] == "Final" for c in r["chase"]))
        p = M.load_project(read_str(self.path("scored.json")))
        self.assertEqual([s["name"] for s in p["sources"]["scores"]], ["merged.csv"])
        self.assertEqual(M.run_all(p)["scored"], st["scored"])

    def test_kept_sheet_goes_last(self):
        # Two stamped sheets for the same judge and team: the merged file must keep the later one.
        folder = self.path("sheets")
        self.write("sheets/a.csv", "Timestamp,Judge,Team,Total\r\n05/12/2026 15:00,Tom Okonjo,Granite,40\r\n")
        self.write("sheets/b.csv", "Timestamp,Judge,Team,Total\r\n05/12/2026 14:00,Tom Okonjo,Granite,20\r\n")
        r = J.collect(folder, SAMPLE)
        self.assertEqual(r["duplicates"][0]["kept"], "a.csv")
        got = [x for x in r["state"]["scored"] if x["judgeId"] == "j-tom-okonjo" and x["teamId"] == "t-granite"]
        self.assertEqual(got[0]["total"], 40)

    def test_subprocess(self):
        proc = cli("collect", SHEETS, "--project", SAMPLE, "--out", self.path("m.csv"), "--chase", self.path("c.csv"), check=0)
        self.assertIn("Chase list: 1 sheet still to come in", proc.stdout)
        self.assertIn("Tom Okonjo", proc.stdout)
        self.assertTrue(os.path.isfile(self.path("m.csv")))
        to_stdout = cli("collect", SHEETS, "--project", SAMPLE, check=0)
        self.assertTrue(to_stdout.stdout.startswith("Judge,Team,Round,Problem structuring,"))
        self.assertIn("Merged 74 sheets from 12 files.", to_stdout.stderr)
        cli("collect", self.path("nowhere"), "--project", SAMPLE, check=2)


# ----------------------------------------------------------------------
# results
# ----------------------------------------------------------------------
class TestResults(TempDir):
    def test_report_and_files(self):
        r = J.results(SAMPLE, csv=self.path("r.csv"), markdown=self.path("r.md"), html=self.path("r.html"), runs=0)
        st, doc = r["state"], r["doc"]
        self.assertEqual(set(s["teamId"] for s in doc["standings"] if s["through"]), set(st["decision"]["through"]))
        text = R.results_text(doc)
        for phrase in ("Heats standings", "Going through", "Judge tendencies", "Sheets to check", "Missing sheets", "The final", "Winners"):
            self.assertIn(phrase, text)
        if any(cc["tied"] for cc in st["decision"]["closeCalls"]):
            self.assertIn("the tie was settled by", text)
        self.assertEqual(len(doc["outliers"]), len(st["heatResults"]["outliers"]))
        self.assertEqual(len(doc["missing"]), len(st["missing"]) + len(st.get("finalMissing") or []))
        with open(self.path("r.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.results_csv(st, "heats"))
        with open(self.path("r-final.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.results_csv(st, "final"))
        md = read_str(self.path("r.md"))
        self.assertIn("| Place | Team | Room |", md)
        html_text, parsed = assert_self_contained_html(self, self.path("r.html"))
        self.assertIn("<svg", html_text)
        self.assertEqual(sum(1 for tag, _ in parsed.tags if tag == "circle"), len(st["heatResults"]["judges"]))
        for colour in ("#f4efe4", "#1d1b33", "#2f4cd6", "#ff4f9e", "#ffd23f"):
            self.assertIn(colour, html_text)

    def test_chances(self):
        r = J.results(SAMPLE, csv=self.path("r.csv"), markdown=self.path("r.md"), html=self.path("r.html"))
        st, doc = r["state"], r["doc"]
        f = st["format"]
        ctx = {"teams": st["teams"], "judges": st["judges"], "shrink": f["shrink"], "method": f["method"], "advance": f["advance"], "roomOf": st["roomOf"]}
        heats = M.advance_chances(st["heatResults"], ctx, 200, 1)
        final = M.advance_chances(st["finalResults"], dict(ctx, advance={"mode": "overall", "count": 1, "perRoom": 0}), 200, 1)
        self.assertEqual((r["chances"], r["finalChances"]), (heats, final))
        for row in doc["standings"]:
            self.assertEqual(row["chance"], M.js_round(heats["through"][row["teamId"]] / 2))
        # the How sure sentence, worded as in the app
        through = st["decision"]["through"]
        last_in = sorted(through, key=lambda t: heats["through"][t])[0]
        sure = [x for x in doc["decision"] if x.startswith("How sure: ")]
        self.assertEqual(len(sure), 1)
        name = {t["id"]: t["name"] for t in st["teams"]}
        self.assertIn("but %s only %d%% of the time" % (name[last_in], M.js_round(heats["through"][last_in] / 2)), sure[0])
        self.assertTrue(sure[0].endswith("Treat that place as open." if heats["through"][last_in] / 200 < 0.6 else "The result is fairly settled."))
        solid = [name[t] for t in through if heats["through"][t] / 200 >= 0.9]
        if solid:
            self.assertIn(M.list_text(solid) + " would go through in at least 9 runs out of 10", sure[0])
        text = R.results_text(doc)
        for phrase in ("Chance through", "Chance of winning", sure[0][:60]):
            self.assertIn(phrase, text)
        md, page = read_str(self.path("r.md")), read_str(self.path("r.html"))
        for out in (md, page):
            self.assertIn("Chance through", out)
            self.assertIn("Chance of winning", out)
            self.assertIn("How sure: if the same judges marked again", out)
        assert_self_contained_html(self, self.path("r.html"))
        rows = list(csv.reader(io.StringIO(read_str(self.path("r.csv")), newline="")))
        at = rows[0].index("Chance through (%)")
        self.assertEqual(rows[0][at - 1], "Goes through")
        ranked = M.rank_by(st["heatResults"], f["method"], f["tieBreak"])
        self.assertEqual([int(x[at]) for x in rows[1:]], [M.js_round(heats["through"][t["teamId"]] / 2) for t in ranked])
        without = [x[:at] + x[at + 1:] for x in rows]
        self.assertEqual(M.to_csv(without), M.results_csv(st, "heats"))
        frows = list(csv.reader(io.StringIO(read_str(self.path("r-final.csv")), newline="")))
        self.assertIn("Chance of winning (%)", frows[0])
        at_f = frows[0].index("Chance of winning (%)")
        self.assertEqual([int(x[at_f]) for x in frows[1:]], [M.js_round(final["first"][t["teamId"]] / 2) for t in M.rank_by(st["finalResults"], f["method"], f["tieBreak"])])
        # --runs 0 leaves the chances out
        off = J.results(SAMPLE, runs=0)
        self.assertIsNone(off["chances"])
        self.assertFalse(any(x.startswith("How sure") for x in off["doc"]["decision"]))
        self.assertNotIn("Chance", R.results_text(off["doc"]))
        with self.assertRaises(J.JobError):
            J.results(SAMPLE, runs=-1)

    @unittest.skipUnless(NODE, "node is not on PATH")
    def test_chances_match_the_app(self):
        r = J.results(SAMPLE)
        st = r["state"]
        f = st["format"]
        ctx = {"teams": st["teams"], "judges": st["judges"], "shrink": f["shrink"], "method": f["method"], "advance": f["advance"], "roomOf": st["roomOf"]}
        js = node_call("advanceChances", json.loads(json.dumps(st["heatResults"])), json.loads(json.dumps(ctx)), 200, 1)
        self.assertEqual(r["chances"]["through"], js["through"])
        self.assertEqual(r["chances"]["first"], js["first"])

    def test_chances_subprocess(self):
        proc = cli("results", "--project", SAMPLE, "--runs", "20", check=0)
        self.assertIn("Chance through", proc.stdout)
        self.assertIn("How sure:", proc.stdout)
        proc = cli("results", "--project", SAMPLE, "--runs", "0", check=0)
        self.assertNotIn("Chance through", proc.stdout)

    def test_methods(self):
        by_method = {m: J.results(SAMPLE, method=m)["doc"] for m in M.METHODS}
        for m, doc in by_method.items():
            st = J.results(SAMPLE, method=m)["state"]
            self.assertEqual([s["teamId"] for s in doc["standings"]], [t["teamId"] for t in M.rank_by(st["heatResults"], m, st["format"]["tieBreak"])])
        self.assertNotEqual([s["teamId"] for s in by_method["raw"]["standings"]], [s["teamId"] for s in by_method["adjusted"]["standings"]])
        with self.assertRaises(J.JobError):
            J.results(SAMPLE, method="best")

    def test_scores_from_files(self):
        # The sample's own sheet, given as a file with --scores, gives the same standings.
        with open(SAMPLE, encoding="utf-8-sig") as f:
            saved = json.load(f)
        sheet = self.write("sheet.csv", saved["sources"]["scores"][0]["text"])
        given = J.results(SAMPLE, scores=[sheet], runs=0)["doc"]
        own = J.results(SAMPLE, runs=0)["doc"]
        self.assertEqual([s["teamId"] for s in given["standings"]], [s["teamId"] for s in own["standings"]])
        r = J.feedback(SAMPLE, self.path("fb"), scores=[sheet])
        self.assertEqual(len(r["pages"]), 18)
        with self.assertRaises(J.JobError):
            J.results(SAMPLE, scores=[self.path("nowhere.csv")])

    def test_no_scores(self):
        doc = J.results(os.path.join(HERE, "fixtures", "dev-project.json"))["doc"]
        self.assertEqual(doc["standings"], [])
        self.assertIn("No heats scores yet", R.results_text(doc))
        self.write("x.html", R.results_html(doc))
        assert_self_contained_html(self, self.path("x.html"))

    def test_subprocess(self):
        proc = cli("results", "--project", SAMPLE, "--method", "raw", "--html", self.path("r.html"), check=0)
        self.assertIn("Ranked by: Plain average of the judges\u2019 marks", proc.stdout)
        assert_self_contained_html(self, self.path("r.html"))


# ----------------------------------------------------------------------
# feedback
# ----------------------------------------------------------------------
class TestFeedback(TempDir):
    def test_pages(self):
        r = J.feedback(SAMPLE, self.path("fb"))
        st = r["state"]
        pages = sorted(n for n in os.listdir(self.path("fb")) if n.endswith(".html") and n != "index.html")
        self.assertEqual(len(pages), 18)
        self.assertEqual(sorted(p["file"] for p in r["pages"]), pages)
        index, parsed = assert_self_contained_html(self, self.path("fb", "index.html"))
        self.assertEqual(sorted(a["href"] for tag, a in parsed.tags if tag == "a"), pages)
        with open(self.path("fb", "feedback.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.mail_merge(st, "feedback"))
        judge_names = [j["name"] for j in st["judges"]]
        for p in r["pages"]:
            text, _ = assert_self_contained_html(self, self.path("fb", p["file"]))
            fb = M.feedback_for(st, p["teamId"])
            self.assertIn(R.esc(p["name"]), text)
            if fb["comments"]:
                self.assertIn("Judge 1", text)
                self.assertFalse(any(R.esc(n) in text for n in judge_names), p["file"])
            for c in fb["criteria"]:
                if c["label"] == "strength":
                    self.assertIn("Strength", text)

    def test_named(self):
        r = J.feedback(SAMPLE, self.path("fb"), named=True)
        self.assertTrue(r["named"])
        st = r["state"]
        fb = M.feedback_for(st, r["pages"][0]["teamId"])
        text = read_str(self.path("fb", r["pages"][0]["file"]))
        for c in fb["comments"]:
            self.assertIn(R.esc(c["who"]), text)
            self.assertNotEqual(c["who"][:6], "Judge ")

    def test_subprocess(self):
        proc = cli("feedback", "--project", SAMPLE, "--out", self.path("fb"), check=0)
        self.assertIn("Wrote 18 feedback pages", proc.stdout)
        self.assertEqual(len(os.listdir(self.path("fb"))), 20)


# ----------------------------------------------------------------------
# stress
# ----------------------------------------------------------------------
class TestStress(TempDir):
    def test_quick_run_and_reproducible(self):
        t0 = time.perf_counter()
        a = J.stress(SAMPLE, runs=20, csv=self.path("s.csv"))
        self.assertLess(time.perf_counter() - t0, 10)
        b = J.stress(SAMPLE, runs=20)
        self.assertEqual(a["rows"], b["rows"])
        self.assertEqual(len(a["rows"]), 8)
        for row in a["rows"]:
            self.assertTrue(0 <= row["exact"] <= 1 and 0 <= row["bestThrough"] <= 1 and 0 <= row["leftOut"] <= 4)
        self.assertNotEqual(J.stress(SAMPLE, runs=20, seed=2)["rows"], a["rows"])
        with open(self.path("s.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), S.to_csv(a))
        self.assertIn("invented competitions", a["reading"])

    def test_adjusted_is_at_least_as_good_as_raw(self):
        r = J.stress(SAMPLE, runs=200)
        rows = {(x["design"], x["method"]): x for x in r["rows"]}
        adj, raw = rows[("rotating", "adjusted")], rows[("rotating", "raw")]
        self.assertGreaterEqual(adj["exact"], raw["exact"])
        self.assertLessEqual(adj["leftOut"], raw["leftOut"])

    def test_parts(self):
        rng = M.make_rng(9)
        xs = [S.normal(rng) for _ in range(20000)]
        mean = 0.0
        for x in xs:
            mean += x
        mean /= len(xs)
        var = 0.0
        for x in xs:
            var += (x - mean) ** 2
        self.assertLess(abs(mean), 0.03)
        self.assertLess(abs(math.sqrt(var / (len(xs) - 1)) - 1), 0.03)
        st = sample_state()
        fixed = S.fixed_panels(st["draw"])
        for room in fixed["panels"]:
            self.assertTrue(all(p == room[0] for p in room))
        self.assertEqual(fixed["cells"], st["draw"]["cells"])
        self.assertEqual(len(S.expected_pairs(st, st["draw"])[0]), sum(len(r["panel"]) for r in st["schedule"]["rows"] if r["teamId"]))
        with self.assertRaises(J.JobError):
            J.stress(DEV)

    def test_subprocess(self):
        proc = cli("stress", "--project", SAMPLE, "--runs", "20", "--csv", self.path("s.csv"), check=0)
        self.assertIn("Stress test: 20 invented competitions", proc.stdout)
        self.assertIn("Allowing for tough and lenient judges", proc.stdout)
        self.assertTrue(os.path.isfile(self.path("s.csv")))


# ----------------------------------------------------------------------
# repair (changes on the day)
# ----------------------------------------------------------------------
SCENARIO = [("withdraw", "Tidewater"), ("absent", "Priya Natarajan"), ("leaves", "Tom Okonjo=14:30")]


class TestRepair(TempDir):
    @unittest.skipUnless(NODE, "node is not on PATH")
    def test_matches_the_apps_repair(self):
        r = J.repair(SAMPLE, SCENARIO, out=self.path("out"), stamp=STAMP)
        with open(SAMPLE, encoding="utf-8-sig") as f:
            proj = M.load_project(f.read())
        steps = [["withdrawTeam", "t-tidewater"], ["setJudgeChange", "j-priya-natarajan", {"absent": True}], ["setJudgeChange", "j-tom-okonjo", {"until": 870}]]
        js_project = node_call("chain", proj, steps)
        js = node_call("repairDraw", js_project)
        self.assertEqual(r["repair"]["draw"]["cells"], js["draw"]["cells"])
        self.assertEqual(r["repair"]["draw"]["panels"], js["draw"]["panels"])
        self.assertEqual(r["repair"]["tell"], js["tell"])
        self.assertEqual(r["repair"]["changes"], js["changes"])
        self.assertEqual(r["problems"], js["problems"])
        self.assertEqual(r["project"]["dayOf"], js_project["dayOf"])
        self.assertEqual(r["exit_code"], 1)  # one Room B seat in session 2 nobody free can fill
        # one message per judge: Dr Ruth Calloway joins Room C and sits on the Room B panel left a judge short
        ruth = [t["message"] for t in r["repair"]["tell"] if t["id"] == "j-ruth-calloway"]
        self.assertEqual(len(ruth), 1)
        self.assertIn("Please join the Room C panel", ruth[0])
        self.assertIn("nobody free could take their place", ruth[0])
        # messages.csv parses back: one row per person, the app's messages
        with open(self.path("out", "messages.csv"), encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        self.assertEqual(rows[0], ["Name", "Email", "Message"])
        self.assertEqual(rows[1:], [[t["name"], t["email"], t["message"]] for t in js["tell"]])
        p = M.load_project(read_str(self.path("out", "project.json")))
        self.assertEqual(p["draw"]["panels"], js["draw"]["panels"])
        self.assertTrue(p["draw"]["shapeLocked"])
        self.assertEqual([w["teamId"] for w in p["dayOf"]["withdrawn"]], ["t-tidewater"])
        st = M.run_all(p)
        with open(self.path("out", "order-of-play.csv"), encoding="utf-8-sig", newline="") as f:
            self.assertEqual(f.read(), M.order_of_play_csv(st))
        for slug in ("james-whitlock", "dr-ruth-calloway", "grace-mwangi", "priya-natarajan", "tom-okonjo"):
            with open(self.path("out", "judges", slug + ".txt"), encoding="utf-8-sig") as f:
                self.assertEqual(f.read(), M.judge_itinerary(st, "j-" + slug.replace("dr-", "")) + "\n")
            assert_valid_ics(self, self.path("out", "judges", slug + ".ics"))
        self.assertIn("No heats panels.", read_str(self.path("out", "judges", "priya-natarajan.txt")))

    def test_names_are_matched_forgivingly(self):
        for name in ("Tidewater", "team tidewater", "The Tidewater Team", "Tidewatr", "t-tidewater"):
            with self.subTest(name):
                r = J.repair(SAMPLE, [("withdraw", name)])
                self.assertEqual([w["teamId"] for w in r["project"]["dayOf"]["withdrawn"]], ["t-tidewater"])
                self.assertEqual(r["exit_code"], 0)
        for name in ("Ruth Calloway", "Dr Ruth Calloway", "calloway", "Prof Ruth Caloway"):
            with self.subTest(name):
                r = J.repair(SAMPLE, [("absent", name)])
                self.assertEqual(r["project"]["dayOf"]["judges"][0]["judgeId"], "j-ruth-calloway")

    def test_unknown_or_unclear_names_are_refused(self):
        with self.assertRaises(J.JobError) as e:
            J.repair(SAMPLE, [("absent", "Nobody Known")])
        self.assertIn('Not sure which judge "Nobody Known" means', str(e.exception))
        with self.assertRaises(J.JobError) as e:
            J.repair(SAMPLE, [("withdraw", "Copper")])
        self.assertIn('"Copperleaf"', str(e.exception))
        for bad in (("leaves", "Tom Okonjo"), ("leaves", "Tom Okonjo=teatime"), ("arrives", "=14:00")):
            with self.subTest(bad):
                with self.assertRaises(J.JobError):
                    J.repair(SAMPLE, [bad])
        proc = cli("repair", "--project", SAMPLE, "--absent", "Professor Nobody", check=2)
        self.assertIn("Not sure which judge", proc.stderr)
        self.assertIn("nearest names", proc.stderr)

    def test_order_and_combinations(self):
        r = J.repair(SAMPLE, [("absent", "Tom Okonjo"), ("clear", "Tom Okonjo")])
        self.assertEqual(r["project"]["dayOf"]["judges"], [])
        r = J.repair(SAMPLE, [("clear", "Tom Okonjo"), ("absent", "Tom Okonjo")])
        self.assertEqual(r["project"]["dayOf"]["judges"], [{"judgeId": "j-tom-okonjo", "absent": True, "from": None, "until": None}])
        r = J.repair(SAMPLE, [("arrives", "Helen Achterberg=13:30"), ("leaves", "Helen Achterberg=4pm")])
        self.assertEqual(r["project"]["dayOf"]["judges"], [{"judgeId": "j-helen-achterberg", "absent": False, "from": 810, "until": 960}])
        r = J.repair(SAMPLE, [("withdraw", "Granite"), ("restore", "Granite")])
        self.assertEqual(r["project"]["dayOf"]["withdrawn"], [])
        with open(SAMPLE, encoding="utf-8-sig") as f:
            self.assertEqual(r["repair"]["draw"]["cells"], json.load(f)["draw"]["cells"])
        self.assertEqual(r["repair"]["changes"], [])
        self.assertIn("Granite restored.", r["applied"])
        self.assertIn("had not withdrawn", J.repair(SAMPLE, [("restore", "Juniper")])["applied"][0])

    def test_room_with_no_teams_left(self):
        ops = [("withdraw", "Lighthouse Strategy"), ("withdraw", "Juniper"), ("withdraw", "Hawthorn and Co"), ("absent", "Priya Natarajan")]
        r = J.repair(SAMPLE, ops)
        text = R.repair_text(r)
        self.assertIn("Panels stood down (no teams left to hear)", text)
        # a room with no teams is checked first, so Priya Natarajan's seat is stood down too
        self.assertIn("Room A, 14:50 to 16:20: Priya Natarajan, Sunita Rao and Oliver Grant are no longer needed.", text)
        self.assertNotIn("You will hear .", text)
        self.assertTrue(all(x is None for x in r["repair"]["draw"]["panels"][0][1]))
        everyone = [("withdraw", t["name"]) for t in sample_state()["teams"]]
        r = J.repair(SAMPLE, everyone)
        self.assertEqual(r["problems"], ["Every team has withdrawn, so there is nothing to draw."])
        self.assertEqual(r["exit_code"], 1)

    @unittest.skipUnless(NODE, "node is not on PATH")
    def test_judges_freed_by_an_emptied_room_are_reseated(self):
        ops = [("withdraw", "Lighthouse Strategy"), ("withdraw", "Juniper"), ("withdraw", "Hawthorn and Co"), ("absent", "Priya Natarajan"),
               ("absent", "Felix Brandt"), ("absent", "Ade Bankole"), ("leaves", "Tom Okonjo=14:30"), ("leaves", "Helen Achterberg=14:30")]
        r = J.repair(SAMPLE, ops)
        rep = r["repair"]
        names = r["names"]
        room_c = [names.get(x) for x in rep["draw"]["panels"][2][1]]
        self.assertIn("Oliver Grant", room_c)
        self.assertTrue(any(c["to"] == "j-oliver-grant" and c["room"] == "Room C" for c in rep["changes"]))
        self.assertTrue(all(x is None for x in rep["draw"]["panels"][0][1]), "Room A has no teams after the break")
        seated = set(x for room in rep["draw"]["panels"] for x in room[1] if x)
        st = r["state"]
        sess = st["schedule"]["timing"]["sessions"][1]
        loads = {j["id"]: sum(1 for room in rep["draw"]["panels"] for p in room if j["id"] in p) for j in st["judges"]}
        idle = [j["name"] for j in st["judges"] if j["id"] not in seated and j["from"] <= sess["start"] and j["until"] >= sess["end"] and loads[j["id"]] < j["maxSessions"]]
        conflicted = set((c["judgeId"], c["teamId"]) for c in st["conflicts"] if not c["dismissed"])
        by_name = {j["name"]: j["id"] for j in st["judges"]}
        for room, panels in enumerate(rep["draw"]["panels"]):
            teams_here = [rep["draw"]["cells"][room][k] for k in sess["slots"] if rep["draw"]["cells"][room][k]]
            if teams_here and None in panels[1]:
                could = [n for n in idle if not any((by_name[n], t) in conflicted for t in teams_here)]
                self.assertEqual(could, [], "an empty seat in %s while %s could sit there" % (st["format"]["rooms"][room], could))
        with open(SAMPLE, encoding="utf-8-sig") as f:
            proj = M.load_project(f.read())
        steps = [["withdrawTeam", "t-lighthouse-strategy"], ["withdrawTeam", "t-juniper"], ["withdrawTeam", "t-hawthorn-and-co"],
                 ["setJudgeChange", "j-priya-natarajan", {"absent": True}], ["setJudgeChange", "j-felix-brandt", {"absent": True}],
                 ["setJudgeChange", "j-ade-bankole", {"absent": True}], ["setJudgeChange", "j-tom-okonjo", {"until": 870}],
                 ["setJudgeChange", "j-helen-achterberg", {"until": 870}], ["repairDraw"]]
        js = node_call("chain", proj, steps)
        self.assertEqual((rep["draw"]["cells"], rep["draw"]["panels"], rep["tell"], rep["problems"]), (js["draw"]["cells"], js["draw"]["panels"], js["tell"], js["problems"]))
        text = R.repair_text(r)
        self.assertIn("Panels stood down (no teams left to hear)", text)

    def test_no_draw(self):
        r = J.repair(DEV, [("withdraw", "Granite")], out=self.path("out"))
        self.assertEqual(r["exit_code"], 1)
        self.assertEqual(r["problems"], ["There is no draw to repair yet."])
        self.assertFalse(os.path.exists(self.path("out")))
        self.assertIn("There is no draw to repair yet.", R.repair_text(r))

    def test_subprocess(self):
        args = ["repair", "--project", SAMPLE]
        for kind, value in SCENARIO:
            args += ["--" + kind, value]
        proc = cli(*(args + ["--out", self.path("out"), "--stamp", STAMP]), check=1)
        for phrase in ("Seats given", "Seats left empty", "Messages to send", "To Grace Mwangi <", "Problems remaining", "Wrote 13 files."):
            self.assertIn(phrase, proc.stdout)
        self.assertTrue(os.path.isfile(self.path("out", "messages.csv")))
        ok = cli("repair", "--project", SAMPLE, "--withdraw", "Tidewater", check=0)
        self.assertIn("Nobody needs telling.", ok.stdout)


SERIES = [os.path.join(DATA, "series", "round-%d.json" % k) for k in (1, 2, 3)]


def series_projects(paths=SERIES):
    return [M.load_project(read_str(p)) for p in paths]


@unittest.skipUnless(all(os.path.exists(p) for p in SERIES), "data/series has not been made yet (run python3 tools/make_samples.py)")
class TestSeries(TempDir):
    def test_report_and_files(self):
        r = J.series(SERIES, top=4, csv=self.path("s.csv"), markdown=self.path("s.md"), html=self.path("s.html"))
        sr, doc = r["series"], r["doc"]
        self.assertEqual(sr, M.series_results(series_projects(), {"top": 4, "shrink": 2}))
        self.assertEqual(r["written"], [self.path("s.csv"), self.path("s.md"), self.path("s.html")])
        # the rounds, and how much harder each was than the easiest
        self.assertEqual([x["sheets"] for x in doc["rounds"]], [16, 14, 16])
        self.assertEqual([x["teams"] for x in doc["rounds"]], [8, 7, 8])
        self.assertEqual(doc["rounds"][1]["against"], "the easiest")
        easiest = sr["rounds"][1]["difficulty"]
        for k in (0, 2):
            self.assertEqual(doc["rounds"][k]["against"], "%s points harder" % M.fmt1(sr["rounds"][k]["difficulty"] - easiest))
        self.assertGreater(sr["rounds"][2]["difficulty"], sr["rounds"][0]["difficulty"] + 5)
        self.assertEqual(doc["hardest"], "Hardest round: %s (%s points harder than %s)." % (
            sr["rounds"][2]["label"], M.fmt1(sr["rounds"][2]["difficulty"] - easiest), sr["rounds"][1]["label"]))
        # the series table
        self.assertEqual([s["team"] for s in doc["standings"]], [t["name"] for t in sr["teams"]])
        self.assertEqual([s["selected"] for s in doc["standings"]], [True] * 4 + [False] * 4)
        ember = next(s for s in doc["standings"] if s["team"] == "Ember")
        self.assertIsNone(ember["byRound"][1])
        self.assertEqual(ember["roundsPlayed"], 2)
        cut = sr["cut"]
        self.assertFalse(cut["close"])
        self.assertEqual(doc["cut"], "The top 4 are clear: %s is %s points ahead of %s, more than the %s points of judging noise."
                         % (cut["inName"], M.fmt1(cut["gap"]), cut["outName"], M.fmt1(cut["noise"])))
        # plain averaging, worked out here from the round files
        plain = {}
        for k, p in enumerate(series_projects()):
            st = M.run_all(p)
            names = {t["id"]: t["name"] for t in st["teams"]}
            for x in st["scored"]:
                if x["round"] == "heats" and not x.get("excluded"):
                    plain.setdefault(names[x["teamId"]], {}).setdefault(k, []).append(x["pct"])
        means = {n: sum(sum(v) / len(v) for v in rs.values()) / len(rs) for n, rs in plain.items()}
        expect = sorted(means, key=lambda n: (-means[n], n))[:4]
        self.assertEqual([x["team"] for x in doc["plain"]], expect)
        for x in doc["plain"]:
            self.assertAlmostEqual(x["average"], means[x["team"]], places=9)
        self.assertEqual(expect[3], "Ashdown Analysts")
        self.assertEqual(doc["plain"][3]["seriesPlace"], 5)
        self.assertEqual(doc["plainNote"], "Plain averaging would have selected Ashdown Analysts instead of Ember.")
        # judges, toughest first
        self.assertEqual([j["name"] for j in doc["judges"]], [j["name"] for j in sorted(sr["judges"], key=lambda j: j["tendency"])])
        self.assertEqual(doc["judges"][0]["name"], "Imogen Hartley")
        self.assertEqual(doc["judges"][-1]["name"], "Bethany Cole")
        self.assertEqual(doc["judges"][0]["reading"], "tougher than the field")
        self.assertEqual(doc["judges"][-1]["reading"], "more generous than the field")
        self.assertEqual({j["name"]: j["rounds"] for j in doc["judges"]}["Imogen Hartley"], 3)
        self.assertEqual(doc["problems"], [])
        self.assertIn("The rounds are linked", doc["linkNote"])
        # what is printed and written
        text = R.series_text(doc)
        for phrase in ("Rounds", "Against the easiest", "Across the rounds", "Plain averaging, for comparison", "Judges across the series, toughest first",
                       doc["plainNote"], "13.1 points harder", "Rounds sat"):
            self.assertIn(phrase, text)
        ember_line = next(ln for ln in text.split("\n") if "  Ember  " in ln)
        self.assertIn("\u2013", ember_line)
        self.assertIn("\u00b1", ember_line)
        self.assertEqual(read_str(self.path("s.csv")), M.series_csv(sr))
        md = read_str(self.path("s.md"))
        self.assertIn("| Place | Team | R1 | R2 | R3 | Across rounds | Sheets | Selected |", md)
        self.assertIn(doc["plainNote"], md)
        page, parsed = assert_self_contained_html(self, self.path("s.html"))
        self.assertIn("<svg", page)
        self.assertEqual(sum(1 for tag, _ in parsed.tags if tag == "circle"), len(sr["judges"]))
        self.assertEqual(page.count(">Selected</span>"), 4)
        self.assertIn("A dash is a round the team missed.", page)
        for colour in ("#f4efe4", "#1d1b33", "#2f4cd6", "#ff4f9e", "#ffd23f"):
            self.assertIn(colour, page)

    @unittest.skipUnless(NODE, "node is not on PATH")
    def test_matches_the_app(self):
        r = J.series(SERIES, top=4, shrink=2)
        ps = json.loads(json.dumps(series_projects()))
        js = node_call("seriesResults", ps, {"top": 4, "shrink": 2})
        self.assertEqual(json.loads(json.dumps(r["series"])), js)
        self.assertEqual(M.series_csv(r["series"]), node_call("chain", ps, [["seriesResults", {"top": 4}], ["seriesCSV"]]))

    def test_top_and_shrink(self):
        sr = J.series(SERIES, top=2)["series"]
        cut = sr["cut"]
        self.assertTrue(cut["close"])  # Gatehouse and Cobalt Strategy are within the noise
        doc = J.series(SERIES, top=2)["doc"]
        self.assertEqual(doc["cut"], "Too close to call for the last place: %s is %s points ahead of %s across the series, within the %s points of judging noise. "
                         "A deciding round, or the judges\u2019 view, should settle it." % (cut["inName"], M.fmt1(cut["gap"]), cut["outName"], M.fmt1(cut["noise"])))
        self.assertEqual(doc["plainNote"], "Plain averaging selects the same top 2, in the same order.")
        one = J.series(SERIES, top=1)["doc"]
        self.assertEqual(sum(s["selected"] for s in one["standings"]), 1)
        self.assertEqual(len(one["plain"]), 1)
        for top in (8, 30):
            doc = J.series(SERIES, top=top)["doc"]
            self.assertNotIn("cut", J.series(SERIES, top=top)["series"])
            self.assertEqual(doc["cut"], "There are 8 teams, so every team is in the top %d." % top)
            self.assertEqual(doc["plainNote"], "Every team is in the top %d either way." % top)
            self.assertTrue(all(s["selected"] for s in doc["standings"]))
        ps = series_projects()
        for shrink in (0, 4):
            self.assertEqual(J.series(SERIES, shrink=shrink)["series"], M.series_results(ps, {"top": 4, "shrink": shrink}))
        loose = {j["name"]: j["tendency"] for j in J.series(SERIES, shrink=0)["series"]["judges"]}
        tight = {j["name"]: j["tendency"] for j in J.series(SERIES, shrink=4)["series"]["judges"]}
        self.assertGreater(abs(loose["Imogen Hartley"]), abs(tight["Imogen Hartley"]))
        for bad in ({"top": 0}, {"shrink": -1}):
            with self.assertRaises(J.JobError):
                J.series(SERIES, **bad)
        with self.assertRaises(J.JobError):
            J.series([])
        with self.assertRaises(J.JobError):
            J.series([self.path("nowhere.json")])
        with self.assertRaises(J.JobError):
            J.series([TEAMS])

    def test_one_round_and_rounds_that_share_nothing(self):
        doc = J.series([SERIES[0]])["doc"]
        self.assertEqual(doc["rounds"][0]["against"], "the only round marked")
        self.assertEqual(doc["hardest"], "")
        self.assertEqual(doc["linkNote"], "None.")
        r = J.series([SAMPLE, SERIES[0]])
        self.assertEqual(r["series"]["problems"], ["Some rounds share no team and no judge with the others, so how hard each round was cannot be told apart "
                                                   "from how strong its teams were. Their scores are compared as they stand."])
        text = R.series_text(r["doc"])
        self.assertIn("Some rounds share no team and no judge", text)
        self.assertNotIn("The rounds are linked", text)
        self.write("x.html", R.series_html(r["doc"]))
        page, _ = assert_self_contained_html(self, self.path("x.html"))
        self.assertIn("Some rounds share no team and no judge", page)

    def test_no_scores(self):
        r = J.series([DEV, DEV])
        doc = r["doc"]
        self.assertEqual(r["series"]["problems"], ["None of these rounds has heat score sheets yet."])
        self.assertEqual([x["against"] for x in doc["rounds"]], ["no heat score sheets"] * 2)
        self.assertEqual((doc["standings"], doc["plain"], doc["judges"], doc["cut"]), ([], [], [], ""))
        text = R.series_text(doc)
        self.assertIn("None of these rounds has heat score sheets yet.", text)
        self.assertNotIn("Across the rounds", text)
        self.write("x.html", R.series_html(doc))
        assert_self_contained_html(self, self.path("x.html"))
        self.assertIn("None of these rounds", R.series_markdown(doc))

    def test_subprocess(self):
        proc = cli(*(["series"] + SERIES + ["--top", "4", "--html", self.path("s.html"), "--csv", self.path("s.csv")]), check=0)
        for phrase in ("Series results (across 3 rounds)", "Hardest round: Autumn case series: round 3", "The top 4 are clear: Ember is",
                       "Plain averaging would have selected Ashdown Analysts instead of Ember.", "Imogen Hartley", "Wrote "):
            self.assertIn(phrase, proc.stdout)
        assert_self_contained_html(self, self.path("s.html"))
        self.assertTrue(read_str(self.path("s.csv")).startswith("Place,Team,Rounds played,Sheets,Strength across rounds"))
        bad = cli("series", SERIES[0], "--top", "0", check=2)
        self.assertIn("fair_hearing: --top must be 1 or more.", bad.stderr)
        self.assertEqual(cli("series", check=2).returncode, 2)


class TestHelp(unittest.TestCase):
    def test_help_for_every_command(self):
        top = cli("--help", check=0)
        for command in ("check", "draw", "stress", "collect", "results", "feedback", "repair", "series"):
            self.assertIn(command, top.stdout)
            with self.subTest(command):
                proc = cli(command, "--help", check=0)
                self.assertIn("usage: python -m fair_hearing " + command, proc.stdout)
                self.assertIn("example", proc.stdout)
        self.assertEqual(cli().returncode, 2)


if __name__ == "__main__":
    unittest.main()
