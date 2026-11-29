"""Agreement tests: the Python port against the browser model.

Every case runs src/model.js in Node (through tests/js_bridge.js) and
fair_hearing/model.py on the same JSON inputs, and compares the answers:
strings exactly, numbers to within 1e-9 relative (1e-12 absolute near zero),
lists and dicts recursively, true and false only with themselves.

    python3 -m unittest discover -s tests -p "test_*.py" -v

The whole module is skipped when node is not on PATH.
"""

import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FIXTURES = os.path.join(HERE, "fixtures")
BRIDGE = os.path.join(HERE, "js_bridge.js")
SAMPLE = os.path.join(ROOT, "data", "sample-project.json")
sys.path.insert(0, ROOT)

NODE = shutil.which("node")
if NODE is None:
    raise unittest.SkipTest("node is not on PATH, so the JavaScript model cannot run: skipping the agreement tests.")

from fair_hearing import model as M  # noqa: E402


# ----------------------------------------------------------------------
# Running both sides
# ----------------------------------------------------------------------
def py_name(js_name):
    """parseDelimited -> parse_delimited, toCSV -> to_csv, makeICS -> make_ics."""
    s = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", js_name)
    return s.lower()


def _rng_sequence(seed, n):
    rng = M.make_rng(seed)
    return [rng() for _ in range(n)]


def _rand_int_sequence(seed, ns):
    rng = M.make_rng(seed)
    return [M.rand_int(rng, n) for n in ns]


def _shuffle_seeded(seed, arr, times=1):
    rng = M.make_rng(seed)
    return [M.shuffle(rng, arr) for _ in range(times or 1)]


def _chain(value, steps):
    v = value
    for step in steps:
        v = getattr(M, py_name(step[0]))(v, *step[1:])
    return v


def _normal12_sequence(seed, n):
    rng = M.make_rng(seed)
    return [M.normal12(rng) for _ in range(n)]


PY_EXTRA = {"normal12Sequence": _normal12_sequence, "rngSequence": _rng_sequence, "randIntSequence": _rand_int_sequence, "shuffleSeeded": _shuffle_seeded, "chain": _chain}


def node(calls):
    proc = subprocess.run([NODE, BRIDGE], input=json.dumps({"batch": calls}), capture_output=True, text=True, encoding="utf-8")
    if proc.returncode != 0:
        raise RuntimeError("The Node bridge failed:\n" + proc.stderr)
    return json.loads(proc.stdout)


def run_python(fn, args):
    if fn in PY_EXTRA:
        target = PY_EXTRA[fn]
    else:
        target = getattr(M, py_name(fn), None)
        if target is None:
            target = getattr(M, fn)
    try:
        return target(*args) if callable(target) else target
    except Exception as e:  # mirrors the bridge, which reports a thrown error
        return {"__error__": str(e), "__type__": type(e).__name__}


def as_json(v, drop=frozenset()):
    """What JSON.stringify would make of a Python value."""
    if isinstance(v, dict):
        return {(k if isinstance(k, str) else M.js_str(k)): as_json(x, drop) for k, x in v.items() if k not in drop}
    if isinstance(v, (list, tuple)):
        return [as_json(x, drop) for x in v]
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return None
    return v


def differences(py, js, path="result", out=None, limit=10):
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(py, bool) or isinstance(js, bool):
        if not (isinstance(py, bool) and isinstance(js, bool) and py == js):
            out.append("%s: Python %r, JavaScript %r" % (path, py, js))
    elif isinstance(py, (int, float)) and isinstance(js, (int, float)):
        if not (py == js or math.isclose(py, js, rel_tol=1e-9, abs_tol=1e-12)):
            out.append("%s: Python %r, JavaScript %r" % (path, py, js))
    elif isinstance(py, str) and isinstance(js, str):
        if py != js:
            i = next((n for n, (a, b) in enumerate(zip(py, js)) if a != b), min(len(py), len(js)))
            out.append("%s: strings differ at %d: Python %r, JavaScript %r" % (path, i, py[max(0, i - 30):i + 50], js[max(0, i - 30):i + 50]))
    elif py is None and js is None:
        pass
    elif isinstance(py, list) and isinstance(js, list):
        if len(py) != len(js):
            out.append("%s: Python has %d items, JavaScript %d" % (path, len(py), len(js)))
        for i, (a, b) in enumerate(zip(py, js)):
            differences(a, b, "%s[%d]" % (path, i), out, limit)
    elif isinstance(py, dict) and isinstance(js, dict):
        for k in sorted(set(py) - set(js)):
            out.append("%s.%s: only in Python" % (path, k))
        for k in sorted(set(js) - set(py)):
            out.append("%s.%s: only in JavaScript" % (path, k))
        for k in js:
            if k in py:
                differences(py[k], js[k], path + "." + k, out, limit)
    else:
        out.append("%s: Python %s %r, JavaScript %s %r" % (path, type(py).__name__, str(py)[:80], type(js).__name__, str(js)[:80]))
    return out


def call(fn, *args, drop=(), label=None, errors=None):
    return {"fn": fn, "args": list(args), "drop": list(drop), "label": label, "errors": errors}


class Agreement(unittest.TestCase):
    maxDiff = None

    def agree(self, cases):
        """Run every case in one Node launch, then in Python, and compare."""
        payload = [{"fn": c["fn"], "args": c["args"], "drop": c["drop"]} for c in cases]
        js_results = node(payload)
        self.assertEqual(len(js_results), len(cases))
        for c, js in zip(cases, js_results):
            label = c["label"] or "%s%s" % (c["fn"], json.dumps(c["args"], ensure_ascii=False)[:120])
            with self.subTest(label):
                args = json.loads(json.dumps(c["args"]))
                py = as_json(run_python(c["fn"], args), frozenset(c["drop"]))
                js_err = isinstance(js, dict) and "__error__" in js
                py_err = isinstance(py, dict) and "__error__" in py
                if js_err or py_err:
                    self.assertTrue(js_err and py_err, "only one side failed: Python %r, JavaScript %r" % (py, js))
                    if c["errors"] != "any":
                        self.assertEqual(py["__error__"], js["__error__"])
                    continue
                diffs = differences(py, js)
                if diffs:
                    self.fail("\n".join(diffs))
        return js_results


# ----------------------------------------------------------------------
# Fixtures and generated inputs
# ----------------------------------------------------------------------
def fixture(name):
    with open(os.path.join(FIXTURES, name), encoding="utf-8", newline="") as f:
        return f.read()


def project(name):
    return json.loads(fixture(name))


_CACHE = {}


def dev_state():
    if "dev" not in _CACHE:
        _CACHE["dev"] = M.run_all(project("dev-project.json"))
    return _CACHE["dev"]


def score_ctx(state=None):
    s = state or dev_state()
    return {"teams": s["teams"], "judges": s["judges"], "rubric": s["format"]["rubric"]}


COMMENTS = ["Clear structure and a confident close.", "Good use of the data; push the so-what.", "Slides were dense, but the answers were sharp.",
            "A bold, costed recommendation.", "Ran over time; tighten the middle section.", ""]


def heats_sheet(state, seed):
    """Google-Forms-style heats score sheet for every judge and team the draw expects, with slips."""
    rng = random.Random(seed)
    rubric = state["format"]["rubric"]
    quality = {t["id"]: rng.uniform(4.0, 8.5) for t in state["teams"]}
    tendency = {j["id"]: rng.uniform(-1.6, 1.6) for j in state["judges"]}
    jname = {j["id"]: j["name"] for j in state["judges"]}
    tname = {t["id"]: t["name"] for t in state["teams"]}
    rows = [["Timestamp", "Your name", "Round", "Which team are you scoring?"] + ["%s (1-%s)" % (c["name"], M.js_str(c["max"])) for c in rubric] + ["Comments for the team"]]
    for row in state["schedule"]["rows"]:
        tid = row["teamId"]
        if not tid:
            continue
        for jid in row["panel"]:
            marks = []
            for c in rubric:
                v = (quality[tid] + tendency[jid] + rng.uniform(-1.3, 1.3)) * c["max"] / 10.0
                marks.append(max(1, min(c["max"], int(math.floor(v + 0.5)))))
            minute = row["start"] + 26
            stamp = "05/12/2026 %02d:%02d:%02d" % (minute // 60, minute % 60, rng.randint(0, 59))
            rows.append([stamp, jname[jid], "Heats", tname[tid]] + marks + [rng.choice(COMMENTS)])
    body = rows[1:]
    # The slips a real day produces.
    body.pop(len(body) // 2)                                 # a sheet never handed in
    n = len(body)
    again = list(body[3 % n])
    again[0] = again[0][:-2] + "59"
    again[5] = max(1, again[5] - 2)
    again[-1] = "Corrected sheet."
    body.insert(min(7, n), again)                            # a resubmission, later stamp
    n = len(body)
    body[1 % n][4] = "7/10"
    body[2 % n][5] = "8,5"
    body[4 % n][6] = "n/a"
    body[5 % n][4] = 11                                      # out of range
    body[6 % n][1] = body[6 % n][1].replace("a", "e", 1)     # a typo in a judge's name
    body[8 % n][3] = "team " + body[8 % n][3].lower()        # a team name variant
    body.append(["05/12/2026 15:59:00", "James Whitlock", "Heats", "Kestrel Partners"] + [9] * len(rubric) + ["Conflicted sheet"])
    body.append(["05/12/2026 16:00:00", "Someone Else", "Heats", tname[state["teams"][0]["id"]]] + [5] * len(rubric) + [""])
    return M.to_csv([rows[0]] + body)


def final_sheet(state, seed):
    """Long-layout final score sheet from the final panel and order."""
    rng = random.Random(seed)
    rubric = state["format"]["rubric"]
    jname = {j["id"]: j["name"] for j in state["judges"]}
    tname = {t["id"]: t["name"] for t in state["teams"]}
    final = state["final"]
    rows = [["Judge", "Team", "Round", "Criterion", "Score", "Comment"]]
    for tid in final["order"]:
        base = rng.uniform(5.0, 8.0)
        for jid in final["panel"]:
            if any(r["judgeId"] == jid and r["teamId"] == tid for r in final["recusals"]):
                continue
            for n, c in enumerate(rubric):
                mark = max(1, min(c["max"], int(math.floor((base + rng.uniform(-1.5, 1.5)) * c["max"] / 10.0 + 0.5))))
                rows.append([jname[jid], tname[tid], "Final", c["name"], mark, rng.choice(COMMENTS) if n == 0 else ""])
    for rc in final["recusals"][:1]:
        rows.append([jname[rc["judgeId"]], tname[rc["teamId"]], "Grand final", "Total", "40/50", "Scored despite the recusal"])
    return M.to_csv(rows)


def dev_projects():
    """The dev fixture at each stage of the day, plus variants."""
    if "projects" in _CACHE:
        return _CACHE["projects"]
    base = project("dev-project.json")
    st = M.run_all(base)
    draw = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])
    with_draw = json.loads(json.dumps(base))
    with_draw["draw"] = draw
    st = M.run_all(with_draw)
    heats = heats_sheet(st, 11)
    with_heats = json.loads(json.dumps(with_draw))
    with_heats["sources"]["scores"] = [{"name": "heats.csv", "text": heats}]
    st = M.run_all(with_heats)
    finals = final_sheet(st, 12)
    full = json.loads(json.dumps(with_heats))
    full["sources"]["scores"].append({"name": "final.csv", "text": finals})
    full["format"]["items"] = [{"time": 540, "label": "Registration"}, {"time": 720, "label": "Lunch, then briefing"}]
    per_room = json.loads(json.dumps(full))
    per_room["format"].update({"method": "z", "tieBreak": "analysis", "excludeConflicted": False, "anonymiseJudges": False, "showPanelToTeams": True})
    per_room["format"]["advance"] = {"mode": "per-room", "count": 5, "perRoom": 1}
    manual = json.loads(json.dumps(full))
    manual["final"] = {"panel": ["j-oliver-grant", "j-sunita-rao", "j-not-a-judge", "j-felix-brandt"], "finalists": ["t-tidewater", "t-granite", "t-nobody", "t-kestrel-partners"]}
    manual["conflicts"] = {"add": [{"judgeId": "j-oliver-grant", "teamId": "t-granite", "reason": "  Cousin  "}, {"judgeId": "j-x", "teamId": "t-granite"}],
                           "dismiss": ["j-ruth-calloway|t-kestrel-partners", "j-oliver-grant|t-granite"]}
    no_final = json.loads(json.dumps(with_heats))
    no_final["format"]["final"]["enabled"] = False
    ranks = json.loads(json.dumps(full))
    ranks["format"]["method"] = "ranks"
    raw = json.loads(json.dumps(full))
    raw["format"].update({"method": "raw", "shrink": 0})
    stale = json.loads(json.dumps(full))
    stale["format"]["rooms"] = ["Room A", "Room B"]
    empty_finalists = json.loads(json.dumps(full))
    empty_finalists["final"] = {"panel": [], "finalists": []}
    _CACHE["projects"] = {"base": base, "with_draw": with_draw, "with_heats": with_heats, "full": full, "per_room": per_room,
                          "manual": manual, "no_final": no_final, "ranks": ranks, "raw": raw, "stale": stale, "empty_finalists": empty_finalists}
    return _CACHE["projects"]


BIG_TEAMS = ["Alder", "Birch", "Cedar", "Damson", "Elm", "Fir", "Gorse", "Hazel", "Ivy", "Juniper", "Larch", "Maple", "Nettle", "Oak",
             "Poplar", "Quince", "Rowan", "Spruce", "Teasel", "Upas", "Vetch", "Willow", "Yew", "Zelkova"]
BIG_JUDGES = [("Ada Ash", "Ashgrove Partners", "Chair"), ("Ben Beech", "Beechwood Capital", ""), ("Cleo Cork", "Corkhill Advisory", "Chair"),
              ("Dev Dogwood", "Dogwood Labs", ""), ("Eve Elder", "Ashgrove Partners", ""), ("Finn Frond", "Frondbury Trust", "Chair"),
              ("Gail Gale", "Galeforce Ventures", ""), ("Hal Holly", "Hollyhock LLP", ""), ("Isla Iris", "Irisfield Health", "Chair"),
              ("Jo Jasmine", "Jasmine Street Studio", ""), ("Kit Kelp", "Kelp and Partners", ""), ("Lia Lotus", "Lotus Digital", "")]


def big_project():
    """24 teams, all sent to the final, so that places run past tenth."""
    if "big" in _CACHE:
        return json.loads(json.dumps(_CACHE["big"]))
    insts = ["Northgate University", "Southmoor College", "Westmere University", "Eastbrook Institute"]
    teams = [["Team name", "University", "Member 1 name", "Member 1 email", "Member 2 name"]]
    for i, n in enumerate(BIG_TEAMS):
        teams.append([n, insts[i % 4], n + " Lead", n.lower() + "@students.example", n + " Second"])
    judges = [["Name", "Organisation", "Email", "Role", "Available from", "Available until"]]
    for name, org, role in BIG_JUDGES:
        judges.append([name, org, name.split()[0].lower() + "@" + org.split()[0].lower() + ".example", role, "12:00", "19:00"])
    p = M.empty_project()
    p["format"].update({"eventName": "Spring Pitch League", "date": "2027-02-20", "rooms": ["Red", "Green", "Blue", "Gold"], "panelSize": 2, "seed": 4})
    p["format"]["heats"] = {"start": 780, "present": 5, "questions": 2, "changeover": 1, "breaks": [{"afterSlot": 3, "minutes": 10, "label": "Tea"}], "rotate": "breaks", "rotateEvery": 3}
    p["format"]["final"] = {"enabled": True, "gap": 10, "present": 4, "questions": 2, "changeover": 1, "panelSize": 3, "room": "Great Hall"}
    p["sources"]["teams"] = M.to_csv(teams)
    p["sources"]["judges"] = M.to_csv(judges)
    st = M.run_all(p)
    p["draw"] = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])
    p["final"]["finalists"] = [t["id"] for t in st["teams"]]
    st = M.run_all(p)
    p["sources"]["scores"] = [{"name": "heats.csv", "text": heats_sheet(st, 31)}]
    st = M.run_all(p)
    p["sources"]["scores"].append({"name": "final.csv", "text": final_sheet(st, 32)})
    _CACHE["big"] = p
    return json.loads(json.dumps(p))


# ----------------------------------------------------------------------
# Text, numbers and CSV cells
# ----------------------------------------------------------------------
NAMES = ["  Team  Kestrel ", "The Kestrel team", "kestrel", "Team No 5", "team number 12", "Team", "The Team", "Dr. Ruth Calloway",
         "Prof Professor Xu", "Mr  Mrs Smith", "Judge Judy", "Lady", "Jos\u00e9 \u00d1\u00fa\u00f1ez", "Zo\u00eb  O\u2019Brien", "A\u00a0B\u2007C\u202fD",
         "\ufeffBOM name", "\u0130stanbul Ltd", "Stra\u00dfe & S\u00f6hne", "\ufb01nance", "\uff26\uff55\uff4c\uff4c\uff57\uff49\uff44\uff54\uff48", "\u0141\u00d3D\u0179",
         "Hawthorn and Co", "Hawthorn & Co.", "", "   ", None, 5, 3.5, True, "line\nbreak\ttab", "\u2003em\u2003space", "x\u200by", "\u00c5ngstr\u00f6m",
         "\x1fUnit separator\x1f", "\x85Next line\x85", "\u3000Ideographic\u3000", "\u180eMongolian vowel separator"]


class TestTextHelpers(Agreement):
    def test_keys(self):
        cases = []
        for n in NAMES:
            for fn in ("clean", "key", "teamKey", "personKey"):
                cases.append(call(fn, n))
        self.agree(cases)

    def test_levenshtein_plural_list_text(self):
        pairs = [("kestrel", "kestral", 1), ("kestrel", "kestrel", 0), ("a", "abcdef", 2), ("helen achterberg", "helen achterburg", 2),
                 ("ruth", "truth", 1), ("abc", "xyz", 1), ("", "abc", 5), ("northstar", "nothstra", 2), ("ab", "ba", 1)]
        cases = [call("levenshtein", a, b, c) for a, b, c in pairs]
        cases += [call("plural", n, "judge") for n in (0, 1, 2, 1.5, 21)] + [call("plural", 3, "person", "people"), call("plural", 1, "person", "people"), call("plural", 2, "x", "")]
        cases += [call("listText", items) for items in ([], ["a"], ["a", "b"], ["a", "b", "c"], ["Room A", "Room B", "Room C", "Room D"])]
        cases += [call("freeText", a, b) for a, b in ((0, 1440), (600, 1440), (0, 870), (840, 960), (565, 1439))]
        self.agree(cases)

    def test_rounding(self):
        rng = random.Random(3)
        values = [0.05, 0.15, 0.25, 0.35, 0.45, 1.005, 1.25, 2.675, -0.05, -0.15, -0.25, -1.25, 61.15, 61.25, 99.95, 0.04999999999999999,
                  0.49999999999999994, 1e-9, 123456.789, 0, 4.35, 8.345, 1 / 3, 2 / 3, 100 / 7, -100 / 7, 1e15 + 0.3]
        values += [rng.uniform(-100, 100) for _ in range(150)] + [round(rng.uniform(0, 100), 2) for _ in range(150)]
        cases = [call("fmt1", v) for v in values] + [call("round1", v) for v in values]
        self.agree(cases)

    def test_csv_cells_and_number_strings(self):
        values = [3, 3.0, 61.1, 0.1 + 0.2, 100 / 3, 1e-7, 1.5e-6, 0.000001, 0.0000001, 1e21, 1.2345e21, 1e16, 123456789012, -5, -5.5, -0.0,
                  2 ** 53, 2 ** 53 + 2.0, 5e-324, 1.7976931348623157e308, "-5", "-5.5", "-x", "=SUM(A1)", "+44 1234", "@home", "\tTab", "\rcr", " lead",
                  "trail ", "a,b", 'say "hi"', "line\nbreak", "\u00a0nbsp", True, False, None, "", "plain", "-", "--", "- 5", "-5.", "'quoted'"]
        cases = [call("csvCell", v) for v in values]
        cases.append(call("toCSV", [values[:10], values[10:25], values[25:], [], [""]]))
        cases.append(call("toCSV", []))
        self.agree(cases)

    def test_fmt_clock(self):
        values = [0, 5, 59, 60, 600, 780, 1439, 1440, 780.5, 61.25, -10, -61, None, "540", "", "abc", 1000, 99999, True, [], [600]]
        self.agree([call("fmtClock", v) for v in values])


# ----------------------------------------------------------------------
# Delimited text and headings
# ----------------------------------------------------------------------
class TestDelimited(Agreement):
    TEXTS = [
        "a,b,c\n1,2,3\n",
        "\ufeffName,Team\r\nAnn,Kestrel\r\n",
        'Name,Notes\nAnn,"Likes commas, and ""quotes"""\nBen,"Two\nlines"\n',
        'a;b;c\n1;"2;3";4\n',
        "a\tb\tc\n1\t2\t3\n4\t5\t6",
        "a|b|c\n1|2|3\n",
        "a,b\n\n\n1,2\n,\n  ,  \n",
        "only one line",
        "",
        "\ufeff",
        "x,y\r1,2\r3,4\r",
        'a,"unterminated\nquote,still going',
        'a,  "spaced quote",b\nc,x"y"z,"q"after\n',
        'a,b\n"",""\n"a""b",c\n',
        "h1,h2\n1,2\n3",
        '\ufeffSemi;colon;file\n"x";"y";"z"\n1;2;3\n',
        "mixed,commas;and;semis\n1,2;3;4\n5,6;7;8\n",
        "trailing,comma,\n1,2,\n",
        '"quoted header","second"\r\n"v1","v2"\r\n',
        "\u2028line sep,x\n",
    ]

    def test_parse_delimited(self):
        cases = [call("parseDelimited", t) for t in self.TEXTS]
        cases += [call("parseDelimited", t, d) for t in self.TEXTS[:6] for d in (",", ";", "\t")]
        cases += [call("parseDelimited", None), call("parseDelimited", 12345)]
        cases += [call("sniffDelimiter", t) for t in self.TEXTS]
        for name in ("teams-google-forms.csv", "teams-per-person.csv", "teams-members-column.csv", "teams-microsoft-forms.csv", "judges-panel.csv", "judges-pasted.csv"):
            cases.append(call("parseDelimited", fixture(name), label="parseDelimited " + name))
        self.agree(cases)

    def test_match_headers(self):
        heads = [["Timestamp", "Team name", "University", "Member 1 name", "Member 1 email", "Member 2 name"],
                 ["ID", "Start time", "Completion time", "Email", "Name", "Name of your team", "Which university do you attend?"],
                 ["Team", "First name", "Surname", "Email", "Year of study", "Degree programme", "Notes"],
                 ["", "Team (if known)", "Team name", "Uni", "Group", "Comments", "Any timing constraints on the day?"],
                 ["Judge", "Team", "Criterion", "Score", "Out of", "Feedback for the team", "Round", "Room"],
                 ["Name", "Firm", "Email", "Can chair?", "Arrives", "Leaves", "Conflicts", "Max panels"]]
        cases = []
        for h in heads:
            for fields in (M.TEAM_FIELDS, M.JUDGE_FIELDS, M.SCORE_FIELDS):
                cases.append(call("matchHeaders", h, fields))
        self.agree(cases)


# ----------------------------------------------------------------------
# Times and dates
# ----------------------------------------------------------------------
CLOCKS = ["9", "9:30", "9.30", "9.30am", "9:30 am", "09:30", "0930", "1330", "13:30", "1:30", "1:30pm", "12", "12am", "12pm", "12:00",
          "12.00 p.m.", "12 a.m.", "7", "8", "7:00", "6:59", "6.15", "11 am", "noon", "Midday", "12 noon", "24:00", "23:59", "25", "1260",
          "9:60", "", "  ", None, "abc", "10ish", "4pm", "4 PM", "4p.m.", "16:00:00", "9:30:15am", "\u0661\u0662:\u0660\u0660",
          "\uff11\uff12\uff1a\uff13\uff10", "\u00a09:15\u00a0", "3.45", "00:00", "0", "2pm-5pm", "half past nine", "1", "12:5"]
WINDOWS = ["not before 14:00", "must leave by 4pm (train)", "10:00-13:00", "10am to 1pm", "morning only", "afternoon", "lecture till 11",
           "only if we can go early", "", "N/A", "from 12.30", "until noon", "2pm-5pm", "9.30am", "n / a", "none.", "Any time", "flexible", "-",
           "all day", "not before 11am, must leave by 3pm", "arriving at 1pm", "arrive by 13:30", "leaving at 4", "need to go at 5pm",
           "available from 2", "after 2", "before 3pm", "till 4pm", "busy until 2pm", "We have a seminar until 2pm",
           "Two of us have a seminar until 2pm, so not before 14:00 please", "work shift until 3, then free", "free after the 1pm lecture",
           "13:00 \u2013 15:30", "1 \u2212 3", "11-1", "2-4", "12-2pm", "9-11", "15:00 to 13:00", "evening", "Evenings only", "mornings are best",
           "from 5pm until 3pm", "not after 4", "finish by 16:30", "latest 5", "gone by 6", "away by 3.30", "starting 1:30", "start at 2",
           "earliest 1pm", "only after 3", "not until 2", "not available before 11am", "between 1 and 3", "ok", "fine", "Nope",
           "can\u2019t do mornings", "tbc", "exam until 12 noon", "lab until midday", "class until 1, leave by 5", "Arrive 12:30, leave 16:00",
           "\u00a0from\u00a014:00\u00a0", None,
           # "not ... after" means until then, "not ... before/until/till" means from then
           "not available after 3pm", "not after 16:00", "free after 1pm", "not free until 2pm", "not free before 10", "not available till 1pm",
           "Not after 4pm please", "not available after 3pm, not before 11", "available after 2pm", "not not after 3", "knot after 3",
           "lecture till 11, not after 4", "not available before 9.30am", "not free after midday", "not before noon, not after 5", "\U0001f600\U0001f600\U0001f600\U0001f600\U0001f600\U0001f600\U0001f600\U0001f600 lecture \U0001f600 until 2pm"]
STAMPS = ["16/11/2026 09:11", "16/11/2026 09:11:05", "2026-11-16", "2026-11-16 09:11", "2026-11-16T09:11:05Z", "11/28/26 10:01:12",
          "11/28/26, 10:01 PM", "28/11/26 12:30 am", "28.11.2026", "28-11-2026 7:05", "1/2/2026", "13/13/2026", "2026-13-01", "2026-02-31",
          "yesterday", "", None, "  2026-1-5  ", "5/1/99", "12/25/2026 12:00:00 pm", "00/12/2026", "2026-11-16 9:5", "16/11/2026\u00a009:11"]
DATES = ["2026-12-05", "5/12/2026", "05.12.26", "5th December 2026", "Saturday 5 Dec 2026", "1st jan 2027", "31 June 2026", "32/01/2026",
         "2026-00-10", "10 Smarch 2026", "", None, "December 5, 2026", "12 ma 2026", "3 MAY 2026", "Mon 2nd Feb 2026", "2026-1-9", "9-1-2026"]
ISO_DATES = ["2026-12-05", "2027-01-01", "2000-02-29", "1999-12-31", "2026-03-29", "2024-02-29", "2026-11-29", "1900-03-01", "2100-12-31"]


class TestTimes(Agreement):
    def test_parse_clock(self):
        self.agree([call("parseClock", s) for s in CLOCKS])

    def test_parse_window(self):
        self.assertGreaterEqual(len(WINDOWS), 40)
        self.agree([call("parseWindow", s) for s in WINDOWS + CLOCKS])

    def test_stamps_and_dates(self):
        cases = [call("parseStamp", s) for s in STAMPS] + [call("parseDate", s) for s in DATES]
        cases += [call("longDate", s) for s in ISO_DATES + [""]] + [call("dayOfWeek", s) for s in ISO_DATES]
        self.agree(cases)


# ----------------------------------------------------------------------
# Seeded random numbers
# ----------------------------------------------------------------------
class TestRandom(Agreement):
    def test_named_seeds(self):
        res = self.agree([call("rngSequence", s, 20) for s in (1, 7, 20261205)])
        for seed, js in zip((1, 7, 20261205), res):
            self.assertEqual(_rng_sequence(seed, 20), js, "mulberry32 differs for seed %d" % seed)

    def test_sequences_and_shuffles(self):
        seeds = [0, 1, 2, 7, 7919, 20261205, 4294967295, 4294967296, -1, 123.9, 2 ** 40 + 5]
        cases = [call("rngSequence", s, 50) for s in seeds]
        cases += [call("randIntSequence", s, [3, 18, 54, 13, 1, 2, 100000, 7, 29, 19, 37, 3, 3, 3, 4294967296, 2147483648, 65536, 1000003] * 40) for s in seeds]
        cases += [call("shuffleSeeded", s, list(range(18)), 4) for s in seeds]
        cases += [call("shuffleSeeded", 5, ["a", "b", "c"], 3), call("shuffleSeeded", 5, [], 2), call("shuffleSeeded", 5, ["only"], 2)]
        self.agree(cases)


# ----------------------------------------------------------------------
# Formats and timing
# ----------------------------------------------------------------------
class TestFormat(Agreement):
    def test_constants(self):
        self.agree([call(n) for n in ("VERSION", "RUBRICS", "METHODS", "TEAM_TEMPLATE", "JUDGE_TEMPLATE")] + [call("defaultFormat"), call("emptyProject")])

    def test_normalise_format(self):
        odd = [None, {}, {"rooms": []}, {"rooms": [" Room 1 ", "", None, "Hall\u00a0B"]}, {"panelSize": "4", "shrink": "1.5", "seed": -42.7},
               {"panelSize": 0, "shrink": "abc", "seed": 0}, {"panelSize": 99, "shrink": -3, "seed": 1e12}, {"panelSize": "two", "seed": "7"},
               {"heats": {"present": 0, "questions": 0, "changeover": 0, "breaks": [{"afterSlot": 5, "minutes": 10}, {"afterSlot": "2", "minutes": "15.7", "label": " Lunch "}, {}]}},
               {"final": {"present": -5, "questions": "x", "changeover": None, "panelSize": 40}, "advance": {"count": 0, "perRoom": -2, "mode": "per-room"}},
               {"rubric": [{"name": "Only a name"}, {"id": "x", "weight": "30", "max": "5"}, {"id": "y", "weight": -1, "max": 0.5}]},
               {"rubric": []}, {"teamSize": {"min": 1}}, {"heats": "nonsense", "final": None, "advance": []},
               project("dev-project.json")["format"], project("small-project.json")["format"], {"seed": 2.5, "shrink": 0},
               {"heats": {"start": "1.30pm"}, "final": {"gap": "45"}}, {"heats": {"start": "teatime"}, "final": {"gap": "soon"}},
               {"heats": {"start": 5000.7}, "final": {"gap": -10}}, {"heats": {"start": True}, "final": {"gap": 1e9}}, {"heats": {"start": "9:05"}},
               {"rubric": "pitch"}, {"rubric": "Moot"}, {"rubric": "  hackathon "}, {"rubric": "no such scheme"}, {"rubric": 7}]
        results = self.agree([call("normaliseFormat", f) for f in odd])
        self.assertEqual((results[-10]["heats"]["start"], results[-10]["final"]["gap"]), (810, 45))
        self.assertEqual((results[-9]["heats"]["start"], results[-9]["final"]["gap"]), (780, 30))
        self.assertEqual([c["id"] for c in results[-5]["rubric"]], [c["id"] for c in M.RUBRICS["pitch"]["criteria"]])

    def test_timing(self):
        cases = []
        for heats in ({}, {"breaks": [{"afterSlot": 3, "minutes": 20, "label": "Tea"}]},
                      {"breaks": [{"afterSlot": 2, "minutes": 10}, {"afterSlot": 4, "minutes": 0}, {"afterSlot": 9, "minutes": 5}], "rotate": "breaks"},
                      {"rotate": "every", "rotateEvery": 2}, {"rotate": "every", "rotateEvery": "x"}, {"rotate": "never", "breaks": [{"afterSlot": 1, "minutes": 5}]},
                      {"breaks": [{"afterSlot": 2, "minutes": 10}, {"afterSlot": 2, "minutes": 5}]}):
            f = M.normalise_format({"heats": heats})
            for n in (0, 1, 3, 6, 7):
                cases.append(call("heatTiming", f, n))
            cases.append(call("finalTiming", f, 4, 1000))
            cases.append(call("finalTiming", f, 0, 900))
        self.agree(cases)


# ----------------------------------------------------------------------
# Teams
# ----------------------------------------------------------------------
INLINE_TEAMS = [
    "", "\n\n,,\n", "Name,Email\nAnn,ann@x.example\n", "Team name\nKestrel\n",
    "Team,Member 1,Member 2\nKestrel,Ann,Ben\nKestrel,Ann,Ben\n",
    "Team,Members,University\nA,Ann Ash; Ben Birch,Uni of X\nB,,Uni of X\nC,\"Cy Cedar, cy@c.example\",\n",
    "Group name,Your name,Email\nThe Owls,Olu Owl,OLU@owl.example\nOwls team,Ola Owl,ola@owl.example\n",
    "Team,Participant name,Email\nRed,Ann,ann@red.example\nRed,Ann,ann@red.example\nBlue,Ann,ann@red.example\n",
    "team,team member 1 name,team member 1 email,team member 2 email\nT1,,first.last@uni.example,second_person@uni.example\n",
    "Submitted at,Team name,Lead email,Any timing constraints\n2026-11-01 10:00,Alpha,a@a.example,until 3pm\n2026-11-02 10:00,Alpha,a2@a.example,from 1pm\nnot a date,Alpha,a3@a.example,\n",
    "Timestamp,Team name,Contact,Earliest,Latest\n01/11/2026,Gamma,Gil,9am,noon\n02/11/2026,Delta,Dee,whenever,\n03/11/2026,Epsilon,Eve,,later\n",
    "Notes\nnothing here\nTeam name,Member 1 name,Member 2 name\nZeta,Zed,Zoe\n",
    "1st member,2nd member,3rd member name,Team\nAnn,Ben,Cy,Theta\n",
    "Participant 1,Participant 2,Participant 3 email,Participant 4 year,Team\nAnn,Ben,cy@x.example,2,Iota\n",
]


class TestTeams(Agreement):
    def test_fixture_layouts(self):
        cases = []
        for name in ("teams-google-forms.csv", "teams-members-column.csv", "teams-per-person.csv", "teams-microsoft-forms.csv"):
            cases.append(call("importTeams", fixture(name), label="importTeams " + name))
            cases.append(call("importTeams", fixture(name), {"teamSize": {"min": 3, "max": 3}}, label="importTeams " + name + " (teams of 3)"))
        cases.append(call("importTeams", project("dev-project.json")["sources"]["teams"], label="importTeams dev-project"))
        cases.append(call("importTeams", M.TEAM_TEMPLATE, label="importTeams template"))
        self.agree(cases)

    def test_inline_layouts(self):
        self.agree([call("importTeams", t) for t in INLINE_TEAMS] + [call("importTeams", INLINE_TEAMS[4], {"teamSize": {"min": "1", "max": "2"}})])

    def test_member_columns_and_people(self):
        headers = ["Member 2 name", "Team member 3 - email", "Second member's full name", "Participant 4", "member1", "Members", "Student 2 year",
                   "1st team member email address", "Name of member 3", "Email address of participant 2", "Person five", "Teammate 6 phone",
                   "Seventh member", "Ninth member", "Member 0 name", "Member 10 email", "Team member 007 full name", "Members 2", "Third team members name",
                   "full name of team member 4", "participant 2 student id", "member 3 e-mail", "Member 3 (optional)", ""]
        people = ["Ann Ash; Ben Birch", "Ann Ash, Ben Birch and Cy Cedar", "Ann Ash and Ben Birch", "Ann & Ben", "Ann Ash <ann@x.example>",
                  "ann.ash@x.example", "first_last@x.example", "[Ben] (ben@x.example)", "- Cy -", "One\nTwo\r\nThree", "A | B | C", "", None,
                  "Andrew Anderson", "Sandra AND Ben", "\u2013 Dee \u2013", "x@y", "Mr. X, Mrs. Y", ";;;", "Ann Ash: ann@x.example, Ben: ben@x.example"]
        self.agree([call("memberColumn", h) for h in headers] + [call("splitPeople", p) for p in people])


# ----------------------------------------------------------------------
# Judges
# ----------------------------------------------------------------------
INLINE_JUDGES = [
    "", "Name\n", "Name,Role\nA B,Chair\nC D,No\nE F,n\nG H,senior partner\nI J,not keen\nK L,0\nM N,lead judge\nO P,1\nQ R,happy\nS T,Head of renewables\n"
    "U V,Newcastle partner\nW X,never chaired\nY Z,brand new\nA C,Senior notary\nB D,Not now\nC E,Renewables lead\nD F,first time\nE G,first-timer\n",
    "Judge,Max sessions,Until\nAl,2,15:00\nBo,two,3pm\nCy, 3 ,later\nDi,-1,\nEd,1.9,\n",
    "Assessor\tCompany\tTimes available\nAl\tACME\t9-11\nBo\tACME\tall day\n",
    "Your name,Works at,Email address,Declared interests\nDr Al Ash,Ash LLP,\"Al <al@ash.example>\",none\nAl Ash,Ash LLP,,\n",
]


class TestJudges(Agreement):
    def test_messier_signups_and_column_choices(self):
        eventbrite = ("Order #,Order Date,First Name,Last Name,Email,Ticket Type,Attendee Status,What is your team called?,University\n"
                      "1001,20/11/2026 10:00,Ana,Silva,ana@x.example,Competitor,Attending,Owls,X Uni\n"
                      "1001,20/11/2026 10:00,Ben,Ode,ben@x.example,Competitor,Attending,Owls,X Uni\n"
                      "1002,20/11/2026 11:00,Cy,Ng,cy@y.example,Competitor,Attending,Hawks,Y Uni\n"
                      "1003,20/11/2026 11:30,Di,Ray,di@y.example,Competitor,Attending,Hawk,Y Uni\n"
                      "1004,20/11/2026 12:00,Ed,Fox,ed@y.example,Competitor,Attending,the hawks,Y Uni\n"
                      "1005,20/11/2026 12:30,Flo,Kay,flo@z.example,Competitor,Attending,Kestrel Partner,Z Uni\n"
                      "1006,20/11/2026 12:40,Gil,May,gil@z.example,Competitor,Attending,Kestrel Partners,Z Uni\n"
                      "1007,20/11/2026 12:50,Hal,Roe,hal@z.example,Competitor,Attending,Kestrel Partners,Z Uni\n")
        odd = "Crew,Where from,Person A,Person B,Person C e-mail\nOwls,X,Ana,Ben,c@x.example\nHawks,Y,Cy,Di,\n"
        cases = [
            call("importTeams", eventbrite),
            call("importTeams", "Group,Uni,People\nOwls,X,\"A, B, C\"\n"),
            call("importTeams", "Squad,College,Student 1,Student 2\nOwls,X,A,B\n"),
            call("importTeams", "Project name,Members\nRoboBin,\"A; B\"\n"),
            call("importTeams", odd),
            call("importTeams", odd, {"columns": {"team": "Crew", "institution": "Where from"}}),
            call("importTeams", odd, {"columns": {"team": "Not there"}}),
            call("importTeams", "Team name,University\nOwls,X\n", {"columns": {"team": "(none)"}}),
            call("importTeams", "Team name,University,Notes\nOwls,X,n\n", {"columns": {"institution": "(none)", "notes": "University"}}),
            call("importJudges", "Judge,Firm,Team name\nAnn Rinder,Fern,Owls\n"),
            call("importJudges", "Who,Firm\nAnn Rinder,Fern\n", {"columns": {"name": "Who", "organisation": "Firm"}}),
            call("importJudges", "Name (as on the programme),Firm\nAnn Rinder,Fern\n"),
            call("matchHeaders", ["Attendee Status", "First Name", "Team name"], {"person": ["attendee"], "team": ["team name"]}, {"exact": ["person"], "start": []}),
            call("matchHeaders", ["Team name", "Name of judge"], {"name": ["name"]}, {"exact": [], "start": ["name"]}),
            call("applyColumns", {"team": 0, "institution": 1}, ["Team", "Uni", "Other"], {"institution": "Other", "team": "(none)", "x": ""}),
            call("memberColumn", "Person A"), call("memberColumn", "Member e-mail"), call("memberColumn", "Participant b email"),
            call("similarTeamKey", "hawk", "hawks"), call("similarTeamKey", "a", "b"), call("similarTeamKey", "kestrel partner", "kestrel partners"),
            call("similarTeamKey", "owls", "owl"), call("similarTeamKey", "lantern", "lanterns"), call("similarTeamKey", "granite", "grenite"),
        ]
        for proj_cols in ({"team": "Team name"}, {"team": "(none)"}, []):
            p = project("small-project.json")
            p["sources"]["teamsColumns"] = proj_cols
            cases.append(call("runAll", p, drop=["ctx", "state"], label="runAll with team columns %r" % (proj_cols,)))
            cases.append(call("loadProject", json.dumps(p), label="loadProject with team columns %r" % (proj_cols,)))
        self.agree(cases)

    def test_names_in_any_script_and_unreadable_team_files(self):
        uni = ("Team name,Members,University\n\u017dlu\u0165ou\u010dk\u00fd k\u016f\u0148,\"Ji\u0159\u00ed Nov\u00e1k; Zo\u00eb \u00c5ngstr\u00f6m\",Uniwersytet \u0141\u00f3dzki\n"
               "\u4e2d\u6587\u961f,\"\u674e\u534e, \u738b\u82b3\",\u5317\u4eac\u5927\u5b66\n\u00c9quipe \u00c9t\u00e9_2,\"A B; C D\",X\n")
        cases = [call("key", x) for x in ["\u4e2d\u6587\u961f", "\u017dlu\u0165ou\u010dk\u00fd k\u016f\u0148", "snake_case_name", "\u0141\u00f3d\u017a", "\u0391\u03b8\u03ae\u03bd\u03b1 2026", "a\u0301b", "\uff21\uff22\uff23"]]
        cases.append(call("importTeams", uni))
        with open(os.path.join(ROOT, "data", "sample-project.json"), encoding="utf-8") as f:
            sample = json.load(f)
        for text in ["", "   \n", "Team name,University\n", "\u0000\u0001PK garbage"]:
            p = json.loads(json.dumps(sample))
            p["sources"]["teams"] = text
            cases.append(call("runAll", p, drop=["ctx", "state"], label="runAll with unreadable teams %r" % text[:10]))
        self.agree(cases)

    def test_heats_that_run_too_late(self):
        with open(os.path.join(ROOT, "data", "sample-project.json"), encoding="utf-8") as f:
            sample = json.load(f)
        cases = []
        for rooms, start in ((["Room A"], 780), (["Room A", "Room B"], 780), (["Room A"], 540), (["Room A", "Room B", "Room C"], 1200)):
            p = json.loads(json.dumps(sample))
            p["format"]["rooms"] = rooms
            p["format"]["heats"]["start"] = start
            p["draw"] = None
            cases.append(call("runAll", p, drop=["ctx", "state"], label="runAll %d rooms from %d" % (len(rooms), start)))
        self.agree(cases)
        # and with a draw, the warning itself
        for rooms, start, kind in ((["Room A"], 1000, "error"), (["Room A"], 780, "warn"), (["Room A", "Room B", "Room C"], 1200, "warn")):
            p = json.loads(json.dumps(sample))
            p["format"]["rooms"] = rooms
            p["format"]["heats"]["start"] = start
            st = M.run_all(p)
            p["draw"] = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])
            info = M.run_all(p)["drawInfo"]
            self.assertTrue(any(x["kind"] == "too-long" and x["level"] == kind for x in info["problems"]))
            self.agree([call("describeDraw", p["draw"], st["teams"], st["judges"], st["conflicts"], st["format"], drop=["ctx", "state"])])

    def test_judges(self):
        cases = [call("importJudges", fixture(n), label="importJudges " + n) for n in ("judges-panel.csv", "judges-pasted.csv")]
        cases.append(call("importJudges", project("dev-project.json")["sources"]["judges"], label="importJudges dev-project"))
        cases.append(call("importJudges", M.JUDGE_TEMPLATE, label="importJudges template"))
        cases += [call("importJudges", t) for t in INLINE_JUDGES]
        self.agree(cases)


# ----------------------------------------------------------------------
# Conflicts of interest
# ----------------------------------------------------------------------
class TestConflicts(Agreement):
    def test_find_conflicts(self):
        st = dev_state()
        teams, judges = st["teams"], st["judges"]
        fx_teams = M.import_teams(fixture("teams-google-forms.csv"))["teams"] + M.import_teams(fixture("teams-members-column.csv"))["teams"]
        fx_judges = M.import_judges(fixture("judges-panel.csv"))["judges"] + M.import_judges(fixture("judges-pasted.csv"))["judges"]
        manual = {"add": [{"judgeId": "j-tom-okonjo", "teamId": "t-northstar", "reason": "Former intern"}, {"judgeId": "j-tom-okonjo", "teamId": "t-northstar", "reason": ""},
                          {"judgeId": "j-nobody", "teamId": "t-northstar"}, {"judgeId": "j-ruth-calloway", "teamId": "t-kestrel-partners", "reason": "Supervisor"}],
                  "dismiss": ["j-ruth-calloway|t-northstar", "j-ruth-calloway|t-kestrel-partners", "j-sunita-rao|t-granite", "no|such"]}
        cases = [
            call("findConflicts", teams, judges, label="dev"),
            call("findConflicts", teams, judges, {"sameInstitution": False}, label="dev, same institution off"),
            call("findConflicts", teams, judges, {"manual": manual}, label="dev, manual add and dismiss"),
            call("findConflicts", teams, judges, {"sameInstitution": 0, "manual": {"add": []}}, label="dev, sameInstitution 0"),
            call("findConflicts", fx_teams, fx_judges, label="fixtures"),
            call("findConflicts", fx_teams, fx_judges, {"manual": {"dismiss": ["j-lena-marsh|t-quarry-analytics"]}}, label="fixtures, dismiss"),
            call("findConflicts", [], judges), call("findConflicts", teams, []),
        ]
        emails = ["a@students.ashcombe-uni.example", "x@cs.oxford.ac.uk", "y@gmail.com", "Z@Example.COM", "w@sub.firm.co.uk", "nobody", "",
                  None, "a@b@c.example", "  q@mail.com ", "t@uni.edu.au", "u@x.example.org", "v@hotmail.co.uk", "p@proton.me", "m@me.com"]
        cases += [call("emailDomain", e) for e in emails]
        orgs = [("Ashcombe University", "ashcombe university"), ("Ashcombe", "Ashcombe University"), ("Ashcombe Uni", "Ashcombe University"),
                ("Larchmont Advisory", "Larchmont"), ("", "x"), ("Brackenfield University (alumna)", "Brackenfield University"), ("LSE", "LSE Students"),
                ("Seabrook", "Seabrook Consulting Ltd"), ("Northlight Strategy", "Northlight")]
        cases += [call("sameOrg", a, b) for a, b in orgs]
        self.agree(cases)


# ----------------------------------------------------------------------
# The draw
# ----------------------------------------------------------------------
def draw_setups():
    if "setups" in _CACHE:
        return _CACHE["setups"]
    dev = dev_state()
    small = M.run_all(project("small-project.json"))
    variant = project("dev-project.json")
    variant["format"].update({"rooms": ["North", "South"], "panelSize": 2})
    variant["format"]["heats"].update({"rotate": "every", "rotateEvery": 2, "breaks": [{"afterSlot": 4, "minutes": 15, "label": "Lunch"}]})
    variant = M.run_all(variant)
    _CACHE["setups"] = {"dev": dev, "variant": variant, "small": small}
    return _CACHE["setups"]


class TestDraw(Agreement):
    SEEDS = (1, 2, 7, 99)

    def test_make_draw(self):
        cases = []
        for name, st in draw_setups().items():
            for seed in self.SEEDS:
                cases.append(call("makeDraw", st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": seed}, label="makeDraw %s seed %d" % (name, seed)))
        st = draw_setups()["dev"]
        pins = {"cells": [{"teamId": "t-tidewater", "room": 0, "slot": 5}, {"teamId": "t-granite", "room": 2, "slot": 0}, {"teamId": "t-tidewater", "room": 1, "slot": 1},
                          {"teamId": "t-nobody", "room": 0, "slot": 0}, {"teamId": "t-meridian", "room": 7, "slot": 0}, {"teamId": "t-juniper", "room": 2, "slot": 0}],
                "seats": [{"judgeId": "j-helen-achterberg", "room": 1, "session": 1, "seat": 0}, {"judgeId": "j-helen-achterberg", "room": 2, "session": 1, "seat": 1},
                          {"judgeId": "j-tom-okonjo", "room": 1, "session": 1, "seat": 0}, {"judgeId": "j-lena-marsh", "room": 0, "session": 0, "seat": 2},
                          {"judgeId": "j-x", "room": 0, "session": 0, "seat": 0}, {"judgeId": "j-ade-bankole", "room": 0, "session": 3, "seat": 0}]}
        cases.append(call("makeDraw", st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": 5, "pins": pins}, label="makeDraw dev with pins"))
        cases.append(call("makeDraw", st["teams"], st["judges"], st["conflicts"], st["format"], label="makeDraw dev, format seed"))
        cases.append(call("makeDraw", st["teams"], [], st["conflicts"], st["format"], {"seed": 3}, label="makeDraw with no judges"))
        cases.append(call("makeDraw", [], st["judges"], [], st["format"], label="makeDraw with no teams"))
        cases.append(call("makeDraw", st["teams"][:1], st["judges"][:2], [], st["format"], {"seed": 4}, label="makeDraw with one team"))
        js_draws = self.agree(cases)
        # Draws must match exactly, not merely to within a tolerance.
        for c, js in zip(cases, js_draws):
            py = M.make_draw(*json.loads(json.dumps(c["args"])))
            for k in ("cells", "panels", "seed", "penalty", "iterations", "pins"):
                self.assertEqual(py[k], js[k], "%s: %s differs" % (c["label"], k))

    def test_draw_speed(self):
        st = dev_state()
        t0 = time.perf_counter()
        d = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])
        secs = time.perf_counter() - t0
        sys.stderr.write("\n    make_draw on the 18-team, 12-judge fixture took %.3f s (%d iterations) ... " % (secs, d["iterations"]))
        self.assertLess(secs, 5.0)

    def test_describe_draw(self):
        cases = []
        for name, st in draw_setups().items():
            for seed in self.SEEDS[:2]:
                d = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": seed})
                cases.append(call("describeDraw", d, st["teams"], st["judges"], st["conflicts"], st["format"], label="describeDraw %s seed %d" % (name, seed)))
                cases.append(call("drawFits", d, M.draw_context(st["teams"], st["judges"], st["conflicts"], st["format"])))
                cases.append(call("heatSchedule", d, st["teams"], st["judges"], st["format"], label="heatSchedule %s seed %d" % (name, seed)))
        st = draw_setups()["dev"]
        good = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"], {"seed": 1})
        broken = json.loads(json.dumps(good))
        # Put conflicted, unavailable and double-booked judges on panels, empty some seats, move a team out of its window.
        broken["panels"][0][0] = ["j-james-whitlock", "j-james-whitlock", None]
        broken["panels"][1][0] = ["j-ade-bankole", "j-helen-achterberg", "j-tom-okonjo"]
        broken["panels"][2][1] = [None, None, "j-lena-marsh"]
        broken["panels"][1][1] = ["j-lena-marsh", "j-marcus-feld", "j-unknown"]
        others = [x for row in broken["cells"] for x in row if x not in ("t-kestrel-partners", "t-tidewater")]
        broken["cells"] = [["t-kestrel-partners", "t-tidewater"] + others[:4], others[4:10], others[10:16]]
        cases.append(call("describeDraw", broken, st["teams"], st["judges"], st["conflicts"], st["format"], label="describeDraw broken"))
        cases.append(call("heatSchedule", broken, st["teams"], st["judges"], st["format"], label="heatSchedule broken"))
        stale = {"cells": good["cells"][:2], "panels": good["panels"][:2]}
        cases.append(call("describeDraw", stale, st["teams"], st["judges"], st["conflicts"], st["format"], label="describeDraw stale"))
        cases.append(call("describeDraw", good, [], st["judges"], st["conflicts"], st["format"], label="describeDraw no teams"))
        dup = json.loads(json.dumps(good))
        dup["cells"][0][0] = dup["cells"][1][0]
        cases.append(call("describeDraw", dup, st["teams"], st["judges"], st["conflicts"], st["format"], label="describeDraw duplicated team"))
        one_session = json.loads(json.dumps(st["format"]))
        one_session["heats"]["rotate"] = "never"
        d1 = M.make_draw(st["teams"], st["judges"], st["conflicts"], one_session, {"seed": 2})
        cases.append(call("describeDraw", d1, st["teams"], st["judges"], st["conflicts"], one_session, label="describeDraw one session"))
        split = json.loads(json.dumps(good))
        split["panels"][0][1], split["panels"][1][1], split["panels"][2][1] = split["panels"][0][0], split["panels"][1][0], split["panels"][2][0]
        cases.append(call("describeDraw", split, st["teams"], st["judges"], st["conflicts"], st["format"], label="describeDraw rooms never linked"))
        for d in (good, broken, dup):
            ctx = M.draw_context(st["teams"], st["judges"], st["conflicts"], st["format"])
            cases.append(call("drawToState", d, ctx))
            cases.append(call("penalty", M.draw_to_state(d, ctx), ctx))
            cases.append(call("drawFits", d, ctx))
        ctx = M.draw_context(st["teams"], st["judges"], st["conflicts"], st["format"])
        cases += [call("drawFits", x, ctx) for x in (None, {}, {"cells": [], "panels": []}, {"cells": good["cells"]})]
        cases.append(call("drawContext", st["teams"], st["judges"], st["conflicts"], st["format"]))
        self.agree(cases)

    def test_penalty_on_random_states(self):
        st = draw_setups()["dev"]
        ctx = M.draw_context(st["teams"], st["judges"], st["conflicts"], st["format"])
        rng = random.Random(8)
        cases = []
        for _ in range(40):
            teams = list(range(len(st["teams"]))) + [-1] * (ctx["nRooms"] * ctx["nSlots"] - len(st["teams"]))
            rng.shuffle(teams)
            cells = [teams[r * ctx["nSlots"]:(r + 1) * ctx["nSlots"]] for r in range(ctx["nRooms"])]
            panels = [[[rng.randrange(-1, len(st["judges"])) for _ in range(ctx["P"])] for _ in range(ctx["nSessions"])] for _ in range(ctx["nRooms"])]
            cases.append(call("penalty", {"cells": cells, "panels": panels}, ctx))
        self.agree(cases)


# ----------------------------------------------------------------------
# The final
# ----------------------------------------------------------------------
class TestFinal(Agreement):
    def test_make_final(self):
        st = M.run_all(dev_projects()["with_draw"])
        end = st["schedule"]["timing"]["end"]
        loads = {jid: len(v) for jid, v in st["schedule"]["byJudge"].items()}
        fin = ["t-kestrel-partners", "t-granite", "t-tidewater", "t-copperleaf"]
        tight = json.loads(json.dumps(st["format"]))
        tight["final"]["panelSize"] = 11
        cases = [
            call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], end),
            call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], end, {"loads": loads}),
            call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], end, {"seed": 42, "loads": loads}),
            call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], end, {"panel": ["j-james-whitlock", "j-x", "j-grace-mwangi"]}),
            call("makeFinal", fin + ["t-northstar", "t-saltmarsh"], st["teams"], st["judges"], st["conflicts"], tight, end, {"seed": 3}),
            call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], 1080),
            call("makeFinal", [], st["teams"], st["judges"], st["conflicts"], st["format"], end),
        ]
        for seed in range(6):
            cases.append(call("makeFinal", fin, st["teams"], st["judges"], st["conflicts"], st["format"], end, {"seed": seed}))
        # A finalist who must leave early is given the first slot; one who cannot make any slot is reported.
        timed = json.loads(json.dumps(st["teams"]))
        for t in timed:
            if t["id"] == "t-granite":
                t["latest"] = end + 60
            if t["id"] == "t-tidewater":
                t["latest"] = end - 60
        for seed in range(4):
            cases.append(call("makeFinal", fin, timed, st["judges"], st["conflicts"], st["format"], end, {"seed": seed}))
        # Nobody free for the whole final
        early = json.loads(json.dumps(st["judges"]))
        for j in early:
            j["until"] = end
        cases.append(call("makeFinal", fin, st["teams"], early, st["conflicts"], st["format"], end))
        results = self.agree(cases)
        js = results[-5]
        self.assertEqual(js["order"][0] if "order" in js else js["lots"][0], "t-granite")
        self.assertTrue(any("Tidewater" in p["message"] and "final at" in p["message"] for p in js["problems"]))
        self.assertTrue(any("No judge is free" in p["message"] for p in results[-1]["problems"]))


# ----------------------------------------------------------------------
# Score sheets
# ----------------------------------------------------------------------
class TestScores(Agreement):
    def test_parse_score(self):
        values = ["7", "7.5", "8,5", "7/10", "7 / 10", "4 out of 5", "3 of 5", "41/50", "85%", "60 pts", "60 points", "9 marks", "1 pt", "n/a", "N / A",
                  "-", "none", "absent", "did not score", "DNS", "", None, "abc", "7/0", "-2", "-2/10", "12/10", "1e3", "seven", " 9 ", "9.", ".5", 7, 7.25]
        cases = []
        for v in values:
            for mx in (10, 50, None, 0, 10.0):
                cases.append(call("parseScore", v, mx))
        self.agree(cases)

    def test_import_scores_layouts(self):
        ctx = score_ctx()
        cases = []
        for name in ("scores-wide.csv", "scores-long.csv", "scores-total.csv", "scores-matrix.csv"):
            cases.append(call("importScores", fixture(name), ctx, label="importScores " + name))
            cases.append(call("importScores", fixture(name), dict(ctx, round="final"), label="importScores " + name + " (final)"))
        rubric_names = ",".join(c["name"] for c in ctx["rubric"])
        inline = [
            "", "\n,,\n", "Nothing,Here\n1,2\n", "Judge,Team\nHelen Achterberg,Kestrel Partners\n",
            "Team,Helen Achterberg,Tom Okonjo\nKestrel Partners,70,80\n",
            "Judge,Team,Problem structuring,Delivery\nHelen Achterberg,Kestrel Partners,7,8\n",
            "Judge,Team,Total,Problem structuring\nHelen Achterberg,Kestrel Partners,40,\nTom Okonjo,Northstar,40,6\n",
            "Judge,Team,Score\nHelen Achterberg,Kestrel Partners,33\nHelen Achterberg,Kestrel,34\nHelen,Northstar,35\nRuth,Northstar,36\n",
            "Timestamp,Judge,Team,Total\n2026-12-05 14:00,Helen Achterberg,Kestrel Partners,30\n2026-12-05 13:00,Helen Achterberg,Kestrel Partners,40\n",
            "Judge,Team,Round," + rubric_names + "\nHelen Achterberg,Kestrel Partners,Final,7,7,7,7,7\nHelen Achterberg,Kestrel Partners,,6,6,6,6,6\n",
            "Judge;Team;Criterion;Score\nHelen Achterberg;Kestrel Partners;Total;45\nHelen Achterberg;Kestrel Partners;Overall mark;46\n",
            "x\ny\nz\nJudge,Team,Total\nHelen Achterberg,Kestrel Partners,30\n",
            ",Helen Achterberg,Unknown Judge,Another Unknown\nKestrel Partners,70,60,50\nNorthstar,71,61,51\n",
            ",Zed Unknown,12,Helen Achterberg,Tom Okonjo\nKestrel Partners,70,60,50,40\nNorthstar,1,2,3,4\n",
            # a matrix with "Team" in the corner; a heading with the word "judge" in it still reads as a judge column
            "Team,Helen Achterberg,Tom Okonjo\nKestrel Partners,70,80\nNorthstar,7/10,8 out of 10\n",
            "Team,Judge Helen Achterberg,Tom Okonjo,Sunita Rao\nKestrel Partners,70,80,75\n",
            # "7/10" in a total sheet with no out-of column, and with a blank out-of cell
            "Judge,Team,Total\nHelen Achterberg,Kestrel Partners,7/10\nTom Okonjo,Kestrel Partners,41/50\nSunita Rao,Kestrel Partners,8 out of 10\nMarcus Feld,Kestrel Partners,7/0\nAde Bankole,Kestrel Partners,35\n",
            "Judge,Team,Total,Out of\nHelen Achterberg,Kestrel Partners,7/10,\nTom Okonjo,Kestrel Partners,7/10,50\nSunita Rao,Kestrel Partners,7/10,10\nMarcus Feld,Kestrel Partners,35,x\n",
            "Judge,Team,Score\nHelen Achterberg,Kestrel Partners,3 of 4\n",
        ]
        cases += [call("importScores", t, ctx) for t in inline]
        cases.append(call("importScores", fixture("scores-matrix-team-corner.csv"), ctx, label="importScores scores-matrix-team-corner.csv"))
        res = self.agree(cases)
        # The fixes in src/model.js: a "Team" corner is a matrix, and "7/10" keeps its own scale.
        corner = res[-1]
        self.assertEqual(corner["layout"], "matrix")
        self.assertTrue(any(e.get("outOf") == 10 and e["total"] == 7 for e in corner["entries"]))
        self.assertTrue(any('"A. N. Other" (row 3)' in i["message"] for i in corner["issues"]))

    def test_check_scores(self):
        st = M.run_all(dev_projects()["with_draw"])
        ctx = score_ctx(st)
        expected = {"heats": {}}
        for row in st["schedule"]["rows"]:
            for jid in row["panel"]:
                if row["teamId"]:
                    expected["heats"][jid + "|" + row["teamId"]] = {"room": row["room"], "start": row["start"]}
        cases = []
        for name in ("scores-wide.csv", "scores-long.csv", "scores-total.csv", "scores-matrix.csv"):
            entries = M.import_scores(fixture(name), ctx)["entries"]
            cases.append(call("checkScores", entries, dict(ctx, conflicts=st["conflicts"], expected=expected), label="checkScores " + name))
            cases.append(call("checkScores", entries, dict(ctx, conflicts=st["conflicts"], excludeConflicted=False), label="checkScores " + name + " keeping conflicted"))
            cases.append(call("checkScores", entries, dict(ctx, expected={"heats": {}, "final": {"j-helen-achterberg|t-kestrel-partners": {"room": "Main hall"}}}), label="checkScores " + name + " empty expectations"))
        entries = M.import_scores(heats_sheet(st, 11), ctx)["entries"]
        cases.append(call("checkScores", entries, dict(ctx, conflicts=st["conflicts"], expected=expected), label="checkScores generated heats"))
        fractions = M.import_scores("Judge,Team,Total\nHelen Achterberg,Kestrel Partners,7/10\nTom Okonjo,Northstar,41/50\nSunita Rao,Granite,8 out of 10\n", ctx)["entries"]
        matrix = M.import_scores(fixture("scores-matrix-team-corner.csv"), ctx)["entries"]
        cases.append(call("checkScores", fractions, ctx, label="checkScores 7/10 with no out-of column"))
        cases.append(call("checkScores", matrix, dict(ctx, expected={"heats": {}}), label="checkScores Team-corner matrix, no draw"))
        res = self.agree(cases)
        self.assertEqual([round(x["pct"], 6) for x in res[-2]["scored"]], [70.0, 82.0, 80.0])
        self.assertFalse(any("not on that panel" in i["message"] for i in res[-1]["issues"]))


# ----------------------------------------------------------------------
# Results
# ----------------------------------------------------------------------
def scored_for(name):
    st = M.run_all(dev_projects()[name])
    return st


class TestResults(Agreement):
    def test_compute_results(self):
        cases = []
        for name in ("with_heats", "full", "raw"):
            st = scored_for(name)
            rctx = {"teams": st["teams"], "judges": st["judges"], "rubric": st["format"]["rubric"], "shrink": st["format"]["shrink"]}
            cases.append(call("computeResults", st["scored"], dict(rctx, round="heats"), label="computeResults %s heats" % name))
            cases.append(call("computeResults", st.get("finalScored") or [], dict(rctx, round="final"), label="computeResults %s final" % name))
            for lam in (0, 0.5, 10):
                cases.append(call("computeResults", st["scored"], dict(rctx, shrink=lam), label="computeResults %s shrink %s" % (name, lam)))
        st = scored_for("full")
        base = {"teams": st["teams"], "judges": st["judges"], "rubric": st["format"]["rubric"]}
        tiny = [
            [{"judgeId": "j-helen-achterberg", "teamId": "t-northstar", "round": "heats", "scores": {}, "total": 30, "pct": 60.0, "comment": "", "line": 2, "excluded": False}],
            [{"judgeId": "j-helen-achterberg", "teamId": t["id"], "round": "heats", "scores": {"structure": 5}, "total": None, "pct": 50.0 + i % 3, "comment": "c", "line": i, "excluded": False} for i, t in enumerate(st["teams"][:6])],
            [{"judgeId": j["id"], "teamId": "t-granite", "round": "heats", "scores": {}, "total": None, "pct": 40.0 + 7 * i, "comment": "", "line": i, "excluded": i == 2} for i, j in enumerate(st["judges"][:5])],
            # two disconnected groups of judges and teams, and a wild outlier
            [{"judgeId": st["judges"][a]["id"], "teamId": st["teams"][b]["id"], "round": "heats", "scores": {"analysis": 6, "delivery": 7}, "total": None,
              "pct": (99.0 if (a, b) == (1, 2) else 55.0 + a + 2 * b), "comment": "", "line": 10 * a + b, "excluded": False}
             for a, b in [(0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1), (0, 2), (1, 2), (2, 2), (5, 7), (6, 7), (5, 8), (6, 8), (0, 3), (3, 3), (4, 3)]],
        ]
        for i, data in enumerate(tiny):
            cases.append(call("computeResults", data, base, label="computeResults small case %d" % i))
        cases.append(call("computeResults", [], base, label="computeResults no data"))
        self.agree(cases)

    def test_tied_close_calls(self):
        def team(tid, adjusted, raw, analysis):
            return {"teamId": tid, "name": tid.title(), "n": 3, "raw": raw, "z": adjusted, "adjusted": adjusted, "ranks": adjusted, "se": 2.5, "shift": 0,
                    "judges": [], "criteria": {"analysis": analysis, "delivery": None}, "component": 0}
        base = [team("alpha", 80, 80, 8), team("bravo", 75, 75, 7), team("charlie", 70, 70, 7), team("delta", 60, 61, 7)]
        cases = []
        for label, fifth in (("tie-break", team("echo", 60, 62, 6)), ("plain average", team("echo", 60, 59, 7)), ("name", team("echo", 60, 61, 7)),
                             ("missing criterion", team("echo", 60, 61, None)), ("within 1e-9", team("echo", 60 - 5e-10, 61, 7)), ("close, not tied", team("echo", 59.5, 61, 7))):
            res = {"teams": base + [fifth], "grandSd": 9.0}
            for tb in ("analysis", "", "delivery"):
                for method in ("adjusted", "ranks"):
                    ctx = {"method": method, "advance": {"mode": "overall", "count": 4, "perRoom": 1}, "tieBreak": tb}
                    cases.append(call("decideAdvance", res, ctx, label="tied close call: %s, tieBreak %r, %s" % (label, tb, method)))
                    cases.append(call("decideAdvance", res, dict(ctx, advance={"mode": "per-room", "count": 4, "perRoom": 1}, roomOf={"alpha": "A", "delta": "B", "echo": "B"}),
                                      label="tied close call per room: %s, tieBreak %r, %s" % (label, tb, method)))
        res = self.agree(cases)
        settled = set(cc["resolvedBy"] for r in res for cc in r["closeCalls"])
        self.assertTrue({"tieBreak", "raw", "name", ""} <= settled, settled)

    def test_rank_and_advance(self):
        cases = []
        for name in ("with_heats", "full", "per_room"):
            st = scored_for(name)
            res = st["heatResults"]
            for method in ("adjusted", "raw", "z", "ranks", "unknown"):
                for tb in ("", "analysis", "nope"):
                    cases.append(call("rankBy", res, method, tb, label="rankBy %s %s %s" % (name, method, tb)))
            for method in ("adjusted", "raw", "z", "ranks"):
                for adv in ({"mode": "overall", "count": 4, "perRoom": 1}, {"mode": "overall", "count": 30, "perRoom": 0},
                            {"mode": "per-room", "count": 4, "perRoom": 1}, {"mode": "per-room", "count": 2, "perRoom": 2}, {"mode": "per-room", "count": 9, "perRoom": 0}):
                    cases.append(call("decideAdvance", res, {"method": method, "advance": adv, "roomOf": st["roomOf"], "tieBreak": "analysis"},
                                      label="decideAdvance %s %s %s" % (name, method, json.dumps(adv))))
            cases.append(call("decideAdvance", res, {"advance": {"mode": "per-room", "count": 3, "perRoom": 1}}, label="decideAdvance %s without rooms" % name))
            # decideAdvanceSimple now has the same default advance as decideAdvance
            cases.append(call("decideAdvance", res, {"method": "raw"}, label="decideAdvance %s without advance" % name))
            cases.append(call("decideAdvance", res, {}, label="decideAdvance %s with an empty context" % name))
            jby = {j["id"]: j for j in st["judges"]}
            for t in res["teams"]:
                cases.append(call("explainTeam", t, res, jby, label="explainTeam %s %s" % (name, t["teamId"])))
            cases.append(call("explainTeam", dict(res["teams"][0], judges=[]), res, {}, label="explainTeam no judges"))
        self.agree(cases)


# ----------------------------------------------------------------------
# The whole pipeline and everything it exports
# ----------------------------------------------------------------------
EXPORT_STEPS = [
    [["toCSV"]], [["scoreTemplate"]], [["orderOfPlayCSV"]], [["resultsCSV", "heats"]], [["resultsCSV", "final"]], [["resultsCSV"]],
    [["conflictRegisterCSV"]], [["announcement"]], [["eventsForAll"]], [["eventsForAll"], ["makeICS", {"name": "Winter Case Challenge", "stamp": "20261205T090000Z"}]],
    [["eventsForAll"], ["makeICS"]], [["mailMerge", "teams"]], [["mailMerge", "judges"]], [["mailMerge", "feedback"]], [["mailMerge", "nobody"]],
]


def export_cases(proj, label):
    st = M.run_all(proj)
    cases = [call("chain", proj, [["runAll"]] + steps, label="%s %s" % (label, " then ".join(s[0] for s in steps)))
             for steps in EXPORT_STEPS if steps[0][0] != "toCSV"]
    for t in st["teams"] + [{"id": "t-nobody"}]:
        cases.append(call("chain", proj, [["runAll"], ["teamItinerary", t["id"]]], label="%s teamItinerary %s" % (label, t["id"])))
        cases.append(call("chain", proj, [["runAll"], ["eventsForTeam", t["id"]], ["makeICS", {"name": t.get("name")}]], label="%s team calendar %s" % (label, t["id"])))
        cases.append(call("chain", proj, [["runAll"], ["feedbackText", t["id"]]], label="%s feedbackText %s" % (label, t["id"])))
        cases.append(call("chain", proj, [["runAll"], ["feedbackFor", t["id"]]], label="%s feedbackFor %s" % (label, t["id"])))
    for j in st["judges"] + [{"id": "j-nobody"}]:
        cases.append(call("chain", proj, [["runAll"], ["judgeItinerary", j["id"]]], label="%s judgeItinerary %s" % (label, j["id"])))
        cases.append(call("chain", proj, [["runAll"], ["eventsForJudge", j["id"]], ["makeICS"]], label="%s judge calendar %s" % (label, j["id"])))
    return cases


class TestPipeline(Agreement):
    def test_run_all_stages(self):
        projs = dev_projects()
        cases = [call("runAll", projs[name], label="runAll " + name) for name in projs]
        cases.append(call("runAll", project("small-project.json"), label="runAll small-project"))
        cases.append(call("runAll", None, label="runAll empty"))
        cases.append(call("runAll", M.empty_project(), label="runAll empty project"))
        self.agree(cases)

    def test_run_all_small_with_draw_and_scores(self):
        proj = project("small-project.json")
        st = M.run_all(proj)
        proj["draw"] = M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])
        st = M.run_all(proj)
        proj["sources"]["scores"] = [{"name": "heats.csv", "text": heats_sheet(st, 21)}]
        st = M.run_all(proj)
        proj["sources"]["scores"].append({"name": "final.csv", "text": final_sheet(st, 22)})
        _CACHE["small_full"] = proj
        self.agree([call("runAll", proj, label="runAll small-project with scores")] + export_cases(proj, "small"))

    def test_exports_full_day(self):
        self.agree(export_cases(dev_projects()["full"], "full"))

    def test_exports_other_stages(self):
        cases = []
        for name in ("base", "with_draw", "with_heats", "per_room", "manual", "no_final", "stale", "empty_finalists"):
            proj = dev_projects()[name]
            for steps in EXPORT_STEPS:
                if steps[0][0] == "toCSV":
                    continue
                cases.append(call("chain", proj, [["runAll"]] + steps, label="%s %s" % (name, " then ".join(s[0] for s in steps))))
            for tid in ("t-kestrel-partners", "t-tidewater", "t-copperleaf"):
                cases.append(call("chain", proj, [["runAll"], ["teamItinerary", tid]], label="%s teamItinerary %s" % (name, tid)))
                cases.append(call("chain", proj, [["runAll"], ["feedbackText", tid]], label="%s feedbackText %s" % (name, tid)))
            for jid in ("j-helen-achterberg", "j-oliver-grant", "j-marcus-feld"):
                cases.append(call("chain", proj, [["runAll"], ["judgeItinerary", jid]], label="%s judgeItinerary %s" % (name, jid)))
        self.agree(cases)

    def test_exports_per_room_and_manual(self):
        self.agree(export_cases(dev_projects()["per_room"], "per-room") + export_cases(dev_projects()["manual"], "manual"))

    def test_results_csv_final_room(self):
        st = as_json(M.run_all(dev_projects()["full"]), frozenset(["ctx", "state"]))
        no_final = dict(st, final=None)
        other_room = dict(st, final=dict(st["final"], room="Great Hall"))
        cases = [call("resultsCSV", s, rnd, label="resultsCSV %s %s" % (name, rnd))
                 for name, s in (("as run", st), ("no final", no_final), ("other room", other_room)) for rnd in ("final", "heats")]
        res = self.agree(cases)
        # The final results show the final's room, not each team's heat room.
        self.assertEqual(set(r.split(",")[2] for r in res[0].split("\r\n")[1:-1]), {"Main hall"})
        self.assertIn(",Great Hall,", res[4])

    def test_ordinals_beyond_ten(self):
        proj = big_project()
        st = M.run_all(proj)
        order, ranking = st["final"]["order"], st["finalRanking"]
        self.assertEqual(len(ranking), 24)
        cases = [call("runAll", proj, label="runAll 24 finalists")]
        for steps in ([["resultsCSV", "final"]], [["resultsCSV", "heats"]], [["announcement"]], [["orderOfPlayCSV"]], [["scoreTemplate"]],
                      [["eventsForAll"], ["makeICS"]]):
            cases.append(call("chain", proj, [["runAll"]] + steps, label="24 finalists " + steps[0][0]))
        picks = set(order[i] for i in (9, 10, 11, 12, 20, 21, 22, 23)) | set(ranking[i] for i in (9, 10, 11, 12, 20, 21, 22, 23))
        for tid in sorted(picks):
            for steps in ([["teamItinerary", tid]], [["feedbackText", tid]], [["eventsForTeam", tid], ["makeICS"]]):
                cases.append(call("chain", proj, [["runAll"]] + steps, label="24 finalists %s %s" % (steps[0][0], tid)))
        res = self.agree(cases)
        results_final, announce = res[1], res[3]
        for word in ("Tenth place", "11th place", "12th place", "13th place", "21st place", "22nd place", "23rd place", "24th place"):
            self.assertIn(word, results_final)
            self.assertIn(word, announce)

    def test_ics_folding(self):
        long_text = "Panel: " + ", ".join(["Helen Achterberg", "Zo\u00eb O\u2019Brien", "\u5c71\u7530\u592a\u90ce", "\U0001f600 emoji"] * 6)
        events = [{"uid": "x@y", "date": "2026-12-05", "start": 780, "end": 805, "summary": "A; B, C\\D\nE", "location": "Room A", "description": long_text},
                  {"uid": "z@y", "date": "2026-12-05", "start": 0, "end": 1439, "summary": "", "location": "", "description": ""},
                  {"uid": "q@y", "date": "2026-12-05", "start": 600, "end": 615}]
        cases = [call("makeICS", events), call("makeICS", events, {"name": "Caf\u00e9; \u201cday\u201d"}), call("makeICS", [])]
        cases += [call("icsFold", s) for s in ("short", "x" * 75, "x" * 76, "x" * 200, "\u00e9" * 80, "\U0001f600" * 40, "a" * 74 + "\u00e9" + "b" * 80, "")]
        self.agree(cases)


# ----------------------------------------------------------------------
# Project files
# ----------------------------------------------------------------------
class TestProjectFiles(Agreement):
    def test_save_project_is_byte_identical(self):
        projs = dict(dev_projects())
        projs["dev-fixture"] = project("dev-project.json")
        projs["small"] = project("small-project.json")
        odd = M.empty_project()
        odd["format"].update({"shrink": 0.00001, "seed": 2.5, "eventName": "Caf\u00e9 \u201cnight\u201d\t\u0001", "rooms": ["A", "B\u2028C"]})
        odd["format"]["rubric"][0]["weight"] = 1e-7
        odd["extra"] = {"10": "ten", "2": "two", "b": 1.0, "a": [1.5, -0.0, 1e21, 123456789.125]}
        odd["savedAt"] = "2026-12-05T18:40:00"
        projs["odd"] = odd
        cases = [call("saveProject", p, label="saveProject " + name) for name, p in projs.items()]
        res = self.agree(cases)
        for (name, p), js in zip(projs.items(), res):
            self.assertEqual(M.save_project(json.loads(json.dumps(p))), js, "saveProject %s is not byte-identical" % name)
        dev_text = fixture("dev-project.json")
        self.assertEqual(M.save_project(json.loads(dev_text)), node([{"fn": "saveProject", "args": [json.loads(dev_text)]}])[0])

    def test_load_project(self):
        good = fixture("dev-project.json")
        texts = [good, "\ufeff" + good, M.save_project(dev_projects()["full"]), "not json", "", "null", "[]", "5", '"text"', '{"app": "other"}',
                 '{"app": "fair-hearing", "version": 2}', '{"app": "fair-hearing", "version": "2"}', '{"app": "fair-hearing", "version": "1"}',
                 '{"app": "fair-hearing"}', '{"app": "fair-hearing", "sources": {"teams": 5, "scores": [{"name": "", "text": null}, {}]}, "final": {"finalists": []}, "draw": 0}',
                 '{"app": "fair-hearing", "version": NaN}', '{"app": "fair-hearing", "conflicts": {"add": [{"judgeId": "a"}]}, "savedAt": "x", "format": {"rooms": ["  X  "]}}',
                 "\ufeff\ufeff{}", '{"app": "fair-hearing", "app": "fair-hearing", "version": 1.0}', None]
        cases = [call("loadProject", t, label="loadProject %r" % (t[:40] if isinstance(t, str) else t)) for t in texts]
        cases.append(call("chain", good, [["loadProject"], ["saveProject"]], label="load then save"))
        cases.append(call("chain", good, [["loadProject"], ["runAll"]], drop=["ctx"], label="load then runAll"))
        self.agree(cases)


# ----------------------------------------------------------------------
# The shipped sample project (made by tools/make_samples.py)
# ----------------------------------------------------------------------
# ----------------------------------------------------------------------
# On the day: withdrawals, judges' changes and repairing the draw
# ----------------------------------------------------------------------
JS_OPS = {"withdraw": "withdrawTeam", "change": "setJudgeChange", "restore": "restoreTeam"}


def sample_project():
    with open(SAMPLE, encoding="utf-8") as f:
        return M.load_project(f.read())


def day_scenario(name, project, ops):
    """Cases for a sequence of day-of changes. Each step is compared on the same input in both
    languages; the next step starts from the Python result (already checked to agree)."""
    cases = []
    p = json.loads(json.dumps(project))
    for n, op in enumerate(ops):
        label = "%s step %d %s" % (name, n + 1, " ".join(M.js_str(x) if not isinstance(x, (dict, str)) else (x if isinstance(x, str) else json.dumps(x)) for x in op))
        if op[0] == "repair":
            cases.append(call("repairDraw", p, label=label))
            r = M.repair_draw(json.loads(json.dumps(p)))
            if "draw" in r:
                p = dict(p, draw=json.loads(json.dumps(r["draw"])))
        else:
            fn = JS_OPS[op[0]]
            cases.append(call(fn, p, *op[1:], label=label))
            p = getattr(M, py_name(fn))(json.loads(json.dumps(p)), *json.loads(json.dumps(list(op[1:]))))
        cases.append(call("runAll", p, drop=["ctx", "state"], label=label + ", then runAll"))
        cases.append(call("saveProject", p, label=label + ", then saveProject"))
    return cases, p


@unittest.skipUnless(os.path.exists(SAMPLE), "data/sample-project.json has not been made yet (run python3 tools/make_samples.py)")
class TestDayOf(Agreement):
    def test_withdrawals_and_judge_changes(self):
        base = sample_project()
        cases = []
        scenarios = [
            ("brief scenario", [("withdraw", "t-tidewater"), ("change", "j-priya-natarajan", {"absent": True}), ("change", "j-tom-okonjo", {"until": 870}), ("repair",)]),
            ("late arrivals", [("change", "j-helen-achterberg", {"from": 840}), ("change", "j-felix-brandt", {"from": 900, "until": 1000}), ("repair",),
                               ("change", "j-helen-achterberg", None), ("repair",)]),
            ("everyone leaves early", [("change", "j-oliver-grant", {"until": 840}), ("change", "j-grace-mwangi", {"until": 840}), ("change", "j-ade-bankole", {"absent": True}),
                                       ("change", "j-lena-marsh", {"absent": True}), ("repair",)]),
            ("withdraw and restore, slot free", [("withdraw", "t-granite"), ("withdraw", "t-granite"), ("repair",), ("restore", "t-granite"), ("repair",), ("restore", "t-granite")]),
            ("odd changes", [("change", "j-tom-okonjo", {}), ("change", "j-sunita-rao", {"absent": False, "from": None, "until": 960}), ("change", "j-nobody", {"absent": True}),
                             ("change", "j-marcus-feld", True), ("withdraw", "t-nobody"), ("restore", "t-never-withdrawn"), ("repair",)]),
            ("a room left with no teams", [("withdraw", "t-lighthouse-strategy"), ("withdraw", "t-juniper"), ("withdraw", "t-hawthorn-and-co"),
                                          ("change", "j-priya-natarajan", {"absent": True}), ("repair",), ("restore", "t-juniper"), ("repair",)]),
            ("emptied room frees judges", [("withdraw", "t-lighthouse-strategy"), ("withdraw", "t-juniper"), ("withdraw", "t-hawthorn-and-co"),
                                          ("change", "j-tom-okonjo", {"until": 870}), ("change", "j-felix-brandt", {"absent": True}),
                                          ("change", "j-helen-achterberg", {"until": 870}), ("change", "j-ade-bankole", {"absent": True}),
                                          ("change", "j-priya-natarajan", {"absent": True}), ("repair",)]),
            ("three withdrawals", [("withdraw", "t-kestrel-partners"), ("withdraw", "t-northstar"), ("withdraw", "t-lantern"), ("change", "j-james-whitlock", {"absent": True}), ("repair",),
                                   ("restore", "t-northstar"), ("repair",)]),
        ]
        for name, ops in scenarios:
            c, _ = day_scenario(name, base, ops)
            cases += c
        # A team comes back but its old slot has been taken (as if dragged there in the app): the repair places it.
        p = M.withdraw_team(base, "t-meridian")
        w = p["dayOf"]["withdrawn"][0]
        mover = next(t for row in p["draw"]["cells"] for t in row if t and t != "t-meridian")
        for row in p["draw"]["cells"]:
            for k, t in enumerate(row):
                if t == mover:
                    row[k] = None
        p["draw"]["cells"][w["room"]][w["slot"]] = mover
        c, last = day_scenario("restore into a taken slot", p, [("restore", "t-meridian"), ("repair",)])
        cases += c
        self.assertTrue(any(row.count("t-meridian") for row in last["draw"]["cells"]))
        # A judge with a new conflict, and a judge no longer on the list
        conflicted = json.loads(json.dumps(base))
        row = M.run_all(base)["schedule"]["rows"][0]
        conflicted["conflicts"]["add"].append({"judgeId": row["panel"][0], "teamId": row["teamId"], "reason": "Met the team at a careers fair"})
        conflicted["sources"]["judges"] = "\r\n".join(x for x in conflicted["sources"]["judges"].split("\r\n") if not x.startswith("Lena Marsh"))
        c, _ = day_scenario("conflict and a judge removed", conflicted, [("repair",)])
        cases += c
        self.agree(cases)

    def test_sample_draw_unchanged_by_the_busy_rule(self):
        # Empty seats in rooms with no teams no longer count; the shipped sample's draw must not move.
        st = M.run_all(sample_project())
        with open(SAMPLE, encoding="utf-8") as f:
            saved = json.load(f)["draw"]
        res = self.agree([call("makeDraw", st["teams"], st["judges"], st["conflicts"], st["format"], label="makeDraw for the sample")])
        for d in (res[0], M.make_draw(st["teams"], st["judges"], st["conflicts"], st["format"])):
            self.assertEqual((d["cells"], d["panels"], d["penalty"]), (saved["cells"], saved["panels"], saved["penalty"]))

    def test_edges(self):
        base = sample_project()
        st = M.run_all(base)
        gone = M.withdraw_team(M.withdraw_team(base, "t-tidewater"), "t-granite")
        gst = M.run_all(gone)
        two_rooms = json.loads(json.dumps(gone))
        two_rooms["format"]["rooms"] = ["Room A", "Room B"]
        no_draw_key = {k: v for k, v in base.items() if k != "draw"}
        everyone = json.loads(json.dumps(base))
        for t in st["teams"]:
            everyone = M.withdraw_team(everyone, t["id"])
        cases = [
            call("describeDraw", gone["draw"], gst["teams"], gst["judges"], gst["conflicts"], gst["format"], label="describeDraw on a shape-locked draw with fewer teams"),
            call("describeDraw", gone["draw"], gst["teams"], gst["judges"], gst["conflicts"], M.normalise_format(two_rooms["format"]), label="describeDraw when the shape no longer fits"),
            call("drawShape", gone["draw"], gst["teams"], gst["format"]), call("drawShape", base["draw"], st["teams"], st["format"]),
            call("drawShape", gone["draw"], st["teams"] + st["teams"], st["format"]), call("drawShape", None, [], st["format"]),
            call("drawShape", dict(gone["draw"], cells=[]), [], st["format"]), call("drawShape", dict(gone["draw"], cells=[[]]), [], st["format"]),
            call("drawContext", gst["teams"], gst["judges"], gst["conflicts"], gst["format"], {"nRooms": 3, "nSlots": 6}),
            call("makeDraw", gst["teams"], gst["judges"], gst["conflicts"], gst["format"], {"seed": 3, "shape": {"nRooms": 3, "nSlots": 7}}, label="makeDraw with a shape"),
            call("makeDraw", gst["teams"], gst["judges"], gst["conflicts"], gst["format"], {"seed": 3, "shape": None}),
            call("applyDayOf", st["teams"], st["judges"], {"withdrawn": [{"teamId": "t-granite"}, {"teamId": "t-nobody"}], "judges": [
                {"judgeId": "j-tom-okonjo", "absent": False, "from": 800, "until": None}, {"judgeId": "j-tom-okonjo", "absent": False, "from": None, "until": 900},
                {"judgeId": "j-helen-achterberg", "absent": True, "from": 700, "until": 800}, {"judgeId": "j-grace-mwangi", "absent": False, "from": 600, "until": 2000},
                {"judgeId": "j-lena-marsh", "absent": False, "from": None, "until": None}]}),
            call("applyDayOf", st["teams"], st["judges"], None), call("applyDayOf", st["teams"], st["judges"], {}),
            call("repairDraw", two_rooms, label="repairDraw with more teams than slots"),
            call("repairDraw", project("dev-project.json"), label="repairDraw with no draw"),
            call("repairDraw", no_draw_key, label="repairDraw with no draw key"),
            call("repairDraw", everyone, label="repairDraw with every team withdrawn"),
            call("runAll", everyone, drop=["ctx", "state"], label="runAll with every team withdrawn"),
            call("withdrawTeam", dict(base, dayOf=None), "t-granite"), call("setJudgeChange", {k: v for k, v in base.items() if k != "dayOf"}, "j-tom-okonjo", {"absent": True}),
            call("restoreTeam", dict(gone, draw=None), "t-granite"),
            call("withdrawTeam", dict(base, draw=dict(base["draw"], pins={"cells": [{"teamId": "t-granite", "room": 0, "slot": 1}, {"teamId": "t-juniper", "room": 0, "slot": 0}], "seats": []})), "t-granite"),
        ]
        odd = ['null', '[]', '"x"', '5', '{"withdrawn": "x", "judges": {}}',
               '{"withdrawn": [null, 5, {"teamId": 5}, {"teamId": "t-a", "room": "1", "slot": 2.5}, {"teamId": "t-b"}], "judges": [{"judgeId": "j-a", "absent": "yes", "from": "720", "until": 900}, {"judgeId": 3}, ["j-x"], {"judgeId": "j-b", "from": 1.5}]}']
        for d in odd:
            text = json.dumps(dict(base, dayOf=None)).replace('"dayOf": null', '"dayOf": ' + d)
            cases.append(call("loadProject", text, label="loadProject with dayOf " + d[:40]))
        # score sheets for withdrawn teams are left out, with a note
        ctx = {"teams": gst["teams"], "judges": gst["judges"], "rubric": gst["format"]["rubric"], "withdrawn": gst["withdrawn"]}
        for name in ("scores-wide.csv", "scores-matrix.csv", "scores-long.csv"):
            cases.append(call("importScores", fixture(name), ctx, label="importScores %s with withdrawn teams" % name))
        cases.append(call("importScores", "Judge,Team,Total\r\nHelen Achterberg,Granite,40\r\nTom Okonjo,granit,41\r\nTom Okonjo,Tidewater,30\r\nTom Okonjo,Nowhere,30\r\n", ctx))
        cases.append(call("importScores", base["sources"]["scores"][0]["text"], ctx, label="importScores the sample's sheet with two teams withdrawn"))
        cases.append(call("importScores", base["sources"]["scores"][0]["text"], dict(ctx, withdrawn=[]), label="importScores with an empty withdrawn list"))
        self.agree(cases)


@unittest.skipUnless(os.path.exists(SAMPLE), "data/sample-project.json has not been made yet (run python3 tools/make_samples.py)")
class TestChances(Agreement):
    def test_normal12(self):
        res = self.agree([call("normal12Sequence", seed, 40) for seed in (1, 7, 20261205, 0, 4294967295)])
        self.assertEqual(res[0], _normal12_sequence(1, 40))

    def test_advance_chances(self):
        st = M.run_all(sample_project())
        f = st["format"]
        base = {"teams": st["teams"], "judges": st["judges"], "shrink": f["shrink"], "roomOf": st["roomOf"]}
        cases = []
        for method in ("adjusted", "raw"):
            for adv in ({"mode": "overall", "count": 4, "perRoom": 1}, {"mode": "per-room", "count": 4, "perRoom": 1}):
                for seed in (1, 7):
                    cases.append(call("advanceChances", st["heatResults"], dict(base, method=method, advance=adv), 50, seed,
                                      label="advanceChances heats %s %s seed %d" % (method, adv["mode"], seed)))
        for seed in (1, 7):
            cases.append(call("advanceChances", st["finalResults"], dict(base, method="adjusted", advance={"mode": "overall", "count": 1, "perRoom": 0}), 50, seed,
                              label="advanceChances final seed %d" % seed))
        empty = M.compute_results([], {"teams": st["teams"], "judges": st["judges"], "rubric": f["rubric"]})
        cases.append(call("advanceChances", empty, base, 50, 1, label="advanceChances on an empty result"))
        cases.append(call("advanceChances", st["heatResults"], {"teams": st["teams"], "judges": st["judges"]}, 0, None, label="advanceChances with defaults (200 runs)"))
        cases.append(call("advanceChances", st["heatResults"], dict(base, method="ranks", advance={"mode": "overall", "count": 6, "perRoom": 0}), 30, 3,
                          label="advanceChances ranks, six through"))
        res = self.agree(cases)
        self.assertEqual(res[-2]["runs"], 200)
        self.assertEqual(sum(res[0]["through"].values()), 50 * 4)


def series_round(base, name, shift=5, drop_team=None, withdraw=None):
    """A copy of a round whose heat sheets are re-entered as totals out of 100, shift points higher."""
    st = M.run_all(base)
    tb = {t["id"]: t for t in st["teams"]}
    jb = {j["id"]: j for j in st["judges"]}
    rows = [["Judge", "Team", "Total", "Out of"]]
    for x in st["scored"]:
        if x["round"] == "heats" and not x["excluded"] and tb[x["teamId"]]["name"] != drop_team:
            rows.append([jb[x["judgeId"]]["name"], tb[x["teamId"]]["name"], M.js_round((x["pct"] + shift) * 1e6) / 1e6, 100])
    p = json.loads(json.dumps(base))
    p["sources"]["scores"] = [{"name": name + ".csv", "text": M.to_csv(rows)}]
    p["format"]["eventName"] = name
    p["format"]["date"] = ""
    if withdraw:
        p = M.withdraw_team(p, withdraw)
    return p


@unittest.skipUnless(os.path.exists(SAMPLE), "data/sample-project.json has not been made yet (run python3 tools/make_samples.py)")
class TestSeries(Agreement):
    def test_series(self):
        a = sample_project()
        b = series_round(a, "Round two", 5)
        c = series_round(a, "Round three", -7, drop_team="Granite")
        d = series_round(a, "Round four", 2, withdraw="t-juniper")
        no_scores = json.loads(json.dumps(a))
        no_scores["sources"]["scores"] = []
        no_scores["format"]["eventName"] = "Not marked yet"
        other = json.loads(json.dumps(big_project()).replace("Juniper", "Jacaranda").replace("juniper", "jacaranda"))  # share nothing with the sample
        cases = [
            call("seriesResults", [a], label="series: the sample alone"),
            call("seriesResults", [a], {"top": 4}, label="series: the sample alone, top 4"),
            call("seriesResults", [a, b], {"top": 4}, label="series: the sample and a copy 5 points higher"),
            call("seriesResults", [a, b, c], {"top": 4}, label="series: three rounds, a team missing one"),
            call("seriesResults", [a, d, c], {"top": 4, "shrink": 0}, label="series: a withdrawal, shrink 0"),
            call("seriesResults", [a, b, c], {"top": 1, "shrink": 4}, label="series: top 1, shrink 4"),
            call("seriesResults", [a, b, c], {"top": 30}, label="series: top more than the teams"),
            call("seriesResults", [a, no_scores, b], {"top": 4}, label="series: a round with no scores"),
            call("seriesResults", [a, other], {"top": 4}, label="series: rounds that share nothing"),
            call("seriesResults", [no_scores], label="series: nothing marked"),
            call("seriesResults", [M.empty_project()]), call("seriesResults", [], {"top": 4}),
        ]
        cases += [call("chain", ps, [["seriesResults", {"top": 4}], ["seriesCSV"]], label="seriesCSV %d" % n) for n, ps in enumerate(([a], [a, b, c], [a, no_scores, b], [a, other]))]
        res = self.agree(cases)
        self.assertTrue(abs(res[2]["rounds"][1]["difficulty"] + 5) < 1e-6)
        self.assertEqual(res[2]["rounds"][0]["difficulty"], 0)
        self.assertTrue(res[8]["problems"])
        self.assertIsNone(res[7]["rounds"][1]["difficulty"])

    def test_sample_rounds(self):
        folder = os.path.join(ROOT, "data", "series")
        if not os.path.isdir(folder):
            self.skipTest("no data/series folder (run python3 tools/make_samples.py)")
        texts = []
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                texts.append(f.read())
        ps = [M.load_project(t) for t in texts]
        cases = [call("chain", t, [["loadProject"], ["runAll"]], label="series sample %d: loadProject then runAll" % (k + 1)) for k, t in enumerate(texts)]
        cases += [call("seriesResults", ps, {"top": k, "shrink": s}, label="series sample, top %d, shrink %d" % (k, s)) for k, s in ((4, 2), (1, 0), (6, 4), (9, 2))]
        cases.append(call("chain", ps, [["seriesResults", {"top": 4}], ["seriesCSV"]], label="series sample CSV"))
        res = self.agree(cases)
        sr = res[3]
        self.assertEqual([r["sheets"] for r in sr["rounds"]], [16, 14, 16])
        self.assertEqual(sr["problems"], [])
        hardest = max(sr["rounds"], key=lambda r: r["difficulty"])
        self.assertEqual(hardest["index"], 2)
        for st in res[:3]:
            self.assertFalse(st["format"]["final"]["enabled"])
            self.assertFalse([x for k in st["issues"] for x in st["issues"][k] if x.get("level") == "error"])


@unittest.skipUnless(os.path.exists(SAMPLE), "data/sample-project.json has not been made yet (run python3 tools/make_samples.py)")
class TestSampleProject(Agreement):
    def test_sample_run_all(self):
        with open(SAMPLE, encoding="utf-8") as f:
            text = f.read()
        proj = M.load_project(text)
        cases = [call("chain", text, [["loadProject"], ["runAll"]], label="sample loadProject then runAll"),
                 call("chain", text, [["loadProject"], ["saveProject"]], label="sample round trip")]
        cases += export_cases(proj, "sample")
        self.agree(cases)
        st = M.run_all(proj)
        self.assertEqual(len(st["teams"]), 18)
        self.assertEqual(len(st["judges"]), 12)
        self.assertTrue(st["finalRanking"])

    def test_sample_score_sheets(self):
        folder = os.path.join(ROOT, "data", "score-sheets")
        if not os.path.isdir(folder):
            self.skipTest("no data/score-sheets folder")
        with open(SAMPLE, encoding="utf-8") as f:
            st = M.run_all(M.load_project(f.read()))
        ctx = score_ctx(st)
        cases = []
        for name in sorted(os.listdir(folder)):
            with open(os.path.join(folder, name), encoding="utf-8", newline="") as f:
                cases.append(call("importScores", f.read(), ctx, label="importScores score-sheets/" + name))
        for name in ("messy-scores.csv", "winter-case-challenge-scores.csv"):
            path = os.path.join(ROOT, "data", name)
            if os.path.exists(path):
                with open(path, encoding="utf-8", newline="") as f:
                    cases.append(call("importScores", f.read(), ctx, label="importScores " + name))
        for name in ("messy-teams-export.csv", "winter-case-challenge-teams.csv"):
            path = os.path.join(ROOT, "data", name)
            if os.path.exists(path):
                with open(path, encoding="utf-8", newline="") as f:
                    cases.append(call("importTeams", f.read(), label="importTeams " + name))
        self.agree(cases)


if __name__ == "__main__":
    unittest.main()
