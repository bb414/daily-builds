"""Make the sample files that ship with Fair hearing.

Everything here is invented: the competition, the universities, the firms, the
teams, the people, their marks and their comments. The script is seeded, so
running it again gives exactly the same files.

    python tools/make_samples.py

It writes into data/:

- winter-case-challenge-teams.csv     a Google Forms sign-up export (one row per team)
- winter-case-challenge-judges.csv    the judges list a committee keeps
- winter-case-challenge-scores.csv    the judges' score-sheet form responses (heats and final)
- messy-teams-export.csv              a Microsoft-Forms-style export, one row per person, with
                                      a byte order mark, semicolons and other mess
- ticketing-attendees-export.csv      a ticketing site's attendee export, one row per ticket, with the
                                      team name typed differently by each member
- messy-scores.csv                    a hand-typed score sheet with typos and slips
- score-sheets/*.csv                  one file per judge, in four different layouts, for the
                                      companion's "collect" command
- sample-project.json                 the project the app opens with

The heats scores depend on the draw and the final scores on who went through,
so the script uses the companion package to make the draw and the results,
exactly as the app would.
"""

import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from fair_hearing import model as M  # noqa: E402

DATA = os.path.join(ROOT, "data")
SEED = 20261205
SCORE_SEED = 20261231  # chosen so the sample shows the adjustment changing a finalist

INSTITUTIONS = [
    ("Ashcombe University", "ashcombe-uni.example", 4),
    ("Brackenfield University", "brackenfield.example", 3),
    ("Calderbrook College", "calderbrook.example", 3),
    ("Dunmere Business School", "dunmere-bs.example", 3),
    ("Eastwold University", "eastwold.example", 3),
    ("Fernhill University", "fernhill.example", 2),
]
TEAM_NAMES = [
    "Kestrel Partners", "Northstar", "Lighthouse Strategy", "Quarry Analytics", "Bluebell Advisory",
    "Granite", "Hawthorn and Co", "Copperleaf", "Meridian", "Tidewater", "Foxglove", "Ironbridge",
    "Lantern", "Saltmarsh", "Wren Consulting", "Juniper", "Harbourlight", "Oakmoor",
]
FIRST = ["Amira", "Ben", "Chloe", "Dev", "Ella", "Farah", "George", "Hana", "Isaac", "Jas", "Kofi", "Leah",
         "Marek", "Nia", "Oscar", "Priya", "Quinn", "Rosa", "Sami", "Tara", "Umar", "Vera", "Will", "Yusuf",
         "Zara", "Aled", "Bethan", "Callum", "Daria", "Eoin", "Freya", "Gabriel", "Hugo", "Ines", "Jakub",
         "Kiran", "Lucia", "Mei", "Noah", "Olivia", "Pavel", "Ruth", "Sofia", "Theo", "Ursula", "Viktor",
         "Wen", "Xander", "Yara", "Zofia", "Anya", "Bilal", "Cara", "Dominic", "Esme", "Finn", "Grace", "Harvey"]
LAST = ["Achebe", "Bennett", "Chowdhury", "Doyle", "Evans", "Fischer", "Gallagher", "Hussain", "Iqbal",
        "Jones", "Kowalski", "Lindqvist", "Mensah", "Novak", "Okafor", "Patel", "Quigley", "Rahman",
        "Sato", "Thomas", "Underwood", "Varga", "Walsh", "Xu", "Yilmaz", "Zielinski", "Abbott", "Brennan",
        "Costa", "Dvorak", "Ellis", "Fontaine", "Grant", "Horvath", "Ito", "Jensen", "Khan", "Lowe",
        "Moreau", "Nwosu", "Ortiz", "Price", "Reid", "Silva", "Tran", "Usman", "Vance", "Wright"]

# Judges: name, organisation, email domain, role, from, until, conflicts, max sessions, true tendency
JUDGES = [
    ("Helen Achterberg", "Larchmont Advisory", "larchmont-advisory.example", "Chair", "12:00", "19:00", "", "", -8.0),
    ("Tom Okonjo", "Larchmont Advisory", "larchmont-advisory.example", "", "12:00", "19:00", "", "", 1.0),
    ("Sunita Rao", "Pemberton Vale LLP", "pemberton-vale.example", "Chair", "12:00", "19:00", "Brackenfield University (alumna)", "", 2.0),
    ("Marcus Feld", "Pemberton Vale LLP", "pemberton-vale.example", "", "12:00", "15:00", "", "", -2.0),
    ("Dr Ruth Calloway", "Ashcombe University", "ashcombe-uni.example", "Chair", "12:00", "19:00", "", "", 0.5),
    ("James Whitlock", "Northlight Strategy", "northlight.example", "Experienced", "12:00", "19:00", "Kestrel Partners (mentor this term)", "", 6.5),
    ("Ade Bankole", "Quarry Lane Capital", "quarrylane.example", "", "14:30", "19:00", "", "", -1.0),
    ("Lena Marsh", "Northlight Strategy", "northlight.example", "", "12:00", "19:00", "", "1", 3.0),
    ("Oliver Grant", "Hollin Health Trust", "gmail.com", "Chair", "12:00", "19:00", "", "", -3.5),
    ("Priya Natarajan", "Coldharbour Ventures", "coldharbour.example", "", "12:00", "19:00", "", "", 0.0),
    ("Felix Brandt", "Seabrook Consulting", "seabrook.example", "", "12:00", "19:00", "", "", 4.0),
    ("Grace Mwangi", "Seabrook Consulting", "seabrook.example", "Chair", "12:00", "19:00", "", "", -1.5),
]

STRENGTH = {
    "structure": ["Clear issue tree up front made the logic easy to follow.", "Well structured: every slide answered the question on the one before."],
    "analysis": ["Market sizing was sourced and sanity-checked from two directions.", "Good use of the case data, with the key numbers pulled out clearly."],
    "recommendation": ["A decisive recommendation with a sensible phased roll-out.", "The recommendation was specific, costed and tied back to the client's goal."],
    "delivery": ["Confident delivery and clean, readable slides.", "Strong storytelling and well-paced hand-overs between speakers."],
    "questions": ["Handled tough questions calmly and with evidence.", "Excellent answers in Q&A, conceding the right points."],
}
WEAKNESS = {
    "structure": ["The structure jumped between issues; state the framework at the start.", "Hard to follow the thread in the middle section."],
    "analysis": ["Some numbers were not sourced, so the business case felt fragile.", "The analysis stayed descriptive; push to the 'so what'."],
    "recommendation": ["The recommendation hedged; pick one option and defend it.", "Implementation risks were not addressed."],
    "delivery": ["Slides were too dense to read from the back of the room.", "Ran over time and rushed the conclusion."],
    "questions": ["Answers in Q&A drifted; answer first, then explain.", "Struggled when challenged on the cost assumptions."],
}


def people(rng, n, used):
    out = []
    while len(out) < n:
        name = rng.choice(FIRST) + " " + rng.choice(LAST)
        if name in used:
            continue
        used.add(name)
        out.append(name)
    return out


def email(name, domain):
    return name.lower().replace(" ", ".").replace("'", "") + "@" + domain


def make_entrants(rng):
    used = set(j[0] for j in JUDGES)
    teams = []
    names = TEAM_NAMES[:]
    rng.shuffle(names)
    i = 0
    for inst, dom, n in INSTITUTIONS:
        for _ in range(n):
            size = rng.choice([3, 3, 4, 4, 4])
            members = people(rng, size, used)
            teams.append({"name": names[i], "inst": inst, "dom": "students." + dom, "members": members})
            i += 1
    rng.shuffle(teams)
    # Grace Mwangi's brother is in one team: declared as a person, not a team.
    foxglove = [t for t in teams if t["name"] == "Foxglove"][0]
    foxglove["members"][1] = "Daniel Mwangi"
    return teams


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)


def teams_csv(rng, teams):
    head = ["Timestamp", "Team name", "University", "Team lead email"]
    for k in range(1, 5):
        head += ["Team member %d - full name" % k, "Team member %d - university email" % k]
    head += ["Any timing constraints on the day?"]
    rows = [head]
    minute = 0
    constraints = {"Tidewater": "Two of us have a seminar until 2pm, so not before 14:00 please",
                   "Saltmarsh": "must leave by 4pm (train)",
                   "Juniper": "None"}
    for t in teams:
        minute += rng.randint(30, 400)
        day = 16 + minute // 1440
        stamp = "%02d/11/2026 %02d:%02d:%02d" % (day, 8 + (minute // 60) % 14, minute % 60, rng.randint(0, 59))
        lead = email(t["members"][0], t["dom"])
        row = [stamp, t["name"], t["inst"], lead]
        for k in range(4):
            if k < len(t["members"]):
                row += [t["members"][k], email(t["members"][k], t["dom"])]
            else:
                row += ["", ""]
        row.append(constraints.get(t["name"], ""))
        rows.append(row)
    # A team that submitted twice: the first time with a member missing.
    again = [r for r in rows[1:] if r[1] == "Copperleaf"][0]
    first = again[:]
    first[0] = "16/11/2026 07:12:09"
    first[8:10] = ["", ""]
    rows.insert(1, first)
    return M.to_csv(rows)


def judges_csv(judges):
    rows = [["Name", "Organisation", "Email", "Role", "Available from", "Available until", "Conflicts of interest", "Max sessions"]]
    for j in judges:
        name, org, dom, role, a, b, conf, mx, _ = j
        if name == "Grace Mwangi":
            conf = "Daniel Mwangi (my brother)"
        rows.append([name, org, email(name.replace("Dr ", ""), dom), role, a, b, conf, mx])
    return M.to_csv(rows)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def sheet_rows(rng, state, quality, flair, tendency, pairs, round_name, stamp_day):
    """One score-sheet row per (judge, team) pair, as a Google Form would export."""
    rubric = state["format"]["rubric"]
    rows = []
    minute = 0
    for jid, tid, start in pairs:
        marks = {}
        for c in rubric:
            v = quality[tid] + flair[tid][c["id"]] + tendency[jid] + rng.gauss(0, 7)
            marks[c["id"]] = int(clamp(round(v / 10.0), 1, 10))
        best = max(rubric, key=lambda c: (marks[c["id"]], c["id"]))["id"]
        worst = min(rubric, key=lambda c: (marks[c["id"]], c["id"]))["id"]
        comment = rng.choice(STRENGTH[best]) + " " + rng.choice(WEAKNESS[worst])
        minute = start + 25 + rng.randint(0, 9)
        stamp = "%s %02d:%02d:%02d" % (stamp_day, minute // 60, minute % 60, rng.randint(0, 59))
        rows.append({"stamp": stamp, "judge": jid, "team": tid, "marks": marks, "comment": comment, "round": round_name})
    return rows


def main():
    rng = random.Random(SEED)
    teams = make_entrants(rng)
    teams_text = teams_csv(rng, teams)
    judges_text = judges_csv(JUDGES)
    write(os.path.join(DATA, "winter-case-challenge-teams.csv"), teams_text)
    write(os.path.join(DATA, "winter-case-challenge-judges.csv"), judges_text)

    fmt = M.default_format()
    fmt.update({
        "eventName": "Winter Case Challenge",
        "date": "2026-12-05",
        "rooms": ["Room A", "Room B", "Room C"],
        "panelSize": 3,
        "seed": 7,
        "items": [{"time": 540, "label": "Registration and breakfast"}, {"time": 570, "label": "Case released to all teams"},
                  {"time": 720, "label": "Lunch"}, {"time": 1125, "label": "Awards and drinks"}],
    })
    fmt["heats"] = {"start": 780, "present": 15, "questions": 10, "changeover": 5,
                    "breaks": [{"afterSlot": 3, "minutes": 20, "label": "Tea"}], "rotate": "breaks", "rotateEvery": 3}
    fmt["final"] = {"enabled": True, "gap": 30, "present": 12, "questions": 8, "changeover": 5, "panelSize": 5, "room": "Main hall"}
    fmt["advance"] = {"mode": "overall", "count": 4, "perRoom": 1}
    fmt["tieBreak"] = "questions"
    project = M.empty_project()
    project["format"] = fmt
    project["sources"]["teams"] = teams_text
    project["sources"]["judges"] = judges_text
    state = M.run_all(project)
    draw = M.make_draw(state["teams"], state["judges"], state["conflicts"], state["format"])
    project["draw"] = draw
    state = M.run_all(project)

    # True quality and flair for each team, a tendency for each judge.
    srng = random.Random(SCORE_SEED)
    quality, flair = {}, {}
    for t in state["teams"]:
        quality[t["id"]] = srng.gauss(64, 9)
        flair[t["id"]] = {c["id"]: srng.gauss(0, 6) for c in state["format"]["rubric"]}
    tendency = {}
    for j, spec in zip(state["judges"], JUDGES):
        tendency[j["id"]] = spec[8]
    pairs = []
    for row in state["schedule"]["rows"]:
        if row["teamId"]:
            for jid in row["panel"]:
                pairs.append((jid, row["teamId"], row["start"]))
    pairs.sort(key=lambda p: (p[2], p[0]))
    heats = sheet_rows(srng, state, quality, flair, tendency, pairs, "Heats", "05/12/2026")

    # Slips a real day produces: one sheet left out, one resubmitted, one typo in a mark.
    jname = {j["id"]: j["name"] for j in state["judges"]}
    tname = {t["id"]: t["name"] for t in state["teams"]}
    dropped = heats.pop(17)
    fix = dict(heats[9])
    fix["marks"] = dict(fix["marks"])
    heats[9] = dict(heats[9])
    heats[9]["marks"] = dict(heats[9]["marks"])
    heats[9]["marks"]["delivery"] = max(1, fix["marks"]["delivery"] - 4)
    fix["stamp"] = fix["stamp"][:-2] + "59"
    fix["comment"] = fix["comment"] + " (Corrected sheet: delivery mark typed wrongly.)"
    heats.insert(12, fix)
    slip = heats[30]
    slip["marks"] = dict(slip["marks"])
    # three marks typed as 1 (meant 10, 9 and 8?): far below the judge's usual pattern
    slip["marks"]["analysis"] = 1
    slip["marks"]["recommendation"] = 1
    slip["marks"]["delivery"] = 1

    # Heats results decide the final, as they would on the day.
    def sheet_text(rows):
        head = ["Timestamp", "Your name", "Round", "Which team are you scoring?"] + \
            ["%s (1-10)" % c["name"] for c in state["format"]["rubric"]] + ["Comments for the team"]
        out = [head]
        for r in rows:
            out.append([r["stamp"], jname[r["judge"]], r["round"], tname[r["team"]]] +
                       [r["marks"][c["id"]] for c in state["format"]["rubric"]] + [r["comment"]])
        return M.to_csv(out)

    project["sources"]["scores"] = [{"name": "winter-case-challenge-scores.csv", "text": sheet_text(heats)}]
    state = M.run_all(project)
    final = state["final"]
    fpairs = []
    for k, tid in enumerate(final["order"]):
        for jid in final["panel"]:
            if any(r["judgeId"] == jid and r["teamId"] == tid for r in final["recusals"]):
                continue
            fpairs.append((jid, tid, final["timing"]["slots"][k]["start"]))
    finals = sheet_rows(srng, state, quality, flair, tendency, fpairs, "Final", "05/12/2026")
    all_text = sheet_text(heats + finals)
    project["sources"]["scores"] = [{"name": "winter-case-challenge-scores.csv", "text": all_text}]
    write(os.path.join(DATA, "winter-case-challenge-scores.csv"), all_text)
    project["savedAt"] = "2026-12-05T18:40:00"
    write(os.path.join(DATA, "sample-project.json"), M.save_project(project) + "\n")

    # Per-judge files in assorted layouts, for "python -m fair_hearing collect".
    folder = os.path.join(DATA, "score-sheets")
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        os.remove(os.path.join(folder, name))
    rubric = state["format"]["rubric"]
    by_judge = {}
    for r in heats + finals:
        by_judge.setdefault(r["judge"], []).append(r)
    styles = ["wide", "long", "semicolon", "total"]
    for n, j in enumerate(state["judges"]):
        rows = by_judge.get(j["id"], [])
        if not rows:
            continue
        style = styles[n % len(styles)]
        fname = os.path.join(folder, "%02d-%s.csv" % (n + 1, j["id"][2:]))
        if style == "wide":
            out = [["Judge", "Team", "Round"] + [c["name"] for c in rubric] + ["Comments"]]
            for r in rows:
                out.append([j["name"], tname[r["team"]], r["round"]] + [r["marks"][c["id"]] for c in rubric] + [r["comment"]])
            write(fname, M.to_csv(out))
        elif style == "long":
            out = [["Judge", "Team", "Round", "Criterion", "Score", "Comment"]]
            for r in rows:
                for c in rubric:
                    out.append([j["name"], tname[r["team"]], r["round"], c["name"], r["marks"][c["id"]], r["comment"] if c is rubric[0] else ""])
            write(fname, M.to_csv(out))
        elif style == "semicolon":
            lines = ["Judge;Team;Round;" + ";".join(c["name"] for c in rubric) + ";Feedback"]
            for r in rows:
                lines.append(";".join([j["name"], tname[r["team"]], r["round"]] + [str(r["marks"][c["id"]]) for c in rubric] + ['"' + r["comment"].replace('"', '""') + '"']))
            write(fname, "﻿" + "\r\n".join(lines) + "\r\n")
        else:
            out = [["Judge", "Team", "Round", "Total", "Out of", "Comments"]]
            for r in rows:
                tot = sum(r["marks"][c["id"]] * c["weight"] for c in rubric) / sum(c["weight"] for c in rubric) * 5
                out.append([j["name"], tname[r["team"]], r["round"], round(tot, 1), 50, r["comment"]])
            write(fname, M.to_csv(out))

    # A deliberately messy sign-up export: one row per person, a byte order mark, semicolons,
    # a blank row, reordered columns, a missing team name, a quoted field with a semicolon in it.
    mrng = random.Random(SEED + 2)
    lines = ["ID;Start time;Completion time;Email;Name;Full name;Which university do you attend?;Team name;Year of study;Anything we should know?"]
    rid = 1
    for t in teams[:6]:
        for m in t["members"]:
            lines.append("%d;28/11/2026 10:%02d;28/11/2026 10:%02d;%s;%s;%s;%s;%s;%s;%s" % (
                rid, rid, rid + 2, email(m, t["dom"]), "anonymous", m, t["inst"],
                ("team " + t["name"].lower()) if rid % 4 == 0 else t["name"], mrng.choice(["2", "3", "Final"]),
                '"Vegetarian; prefers afternoon"' if rid == 3 else ""))
            rid += 1
        lines.append("")
    lines.append("%d;28/11/2026 11:15;28/11/2026 11:16;late.person@students.example;anonymous;Late Person;Eastwold University;;2;" % rid)
    write(os.path.join(DATA, "messy-teams-export.csv"), "﻿" + "\r\n".join(lines) + "\r\n")

    # A ticketing-site attendee export: one row per ticket, first and last names in separate
    # columns, the team name as a free-text question typed differently by each member.
    trng = random.Random(SEED + 3)
    head = ["Order #", "Order Date", "First Name", "Last Name", "Email", "Ticket Type", "Attendee Status",
            "What is your team called?", "Which university do you attend?", "Dietary requirements"]
    out = [head]
    order_no = 4101
    for t in teams[6:12]:
        for i, m in enumerate(t["members"]):
            first, last = m.split(" ", 1)
            typed = t["name"]
            if i == 1:
                typed = typed.lower()
            elif i == 2 and len(typed) > 6:
                typed = typed[:-1]  # a dropped last letter
            elif i == 3:
                typed = "Team " + typed
            out.append([order_no, "2%d/11/2026 %02d:%02d" % (trng.randint(0, 6), trng.randint(8, 21), trng.randint(0, 59)), first, last,
                        email(m, t["dom"]), "Competitor", "Attending", typed, t["inst"], trng.choice(["", "", "Vegetarian", "None"])])
            order_no += 1
    write(os.path.join(DATA, "ticketing-attendees-export.csv"), M.to_csv(out))

    # A messy score sheet typed by hand after the event.
    mess = [["Judge", "Team", "Total", "Out of", "Notes"]]
    for r in heats[:12]:
        tot = sum(r["marks"][c["id"]] * c["weight"] for c in rubric) / sum(c["weight"] for c in rubric) * 5
        name = jname[r["judge"]]
        team = tname[r["team"]]
        mess.append([name, team, round(tot, 1), 50, ""])
    mess[2][1] = mess[2][1].upper()
    mess[3][0] = mess[3][0].split(" ")[-1]
    mess[4][1] = mess[4][1][:-1] + mess[4][1][-1] * 2 if len(mess[4][1]) > 4 else mess[4][1]
    mess[5][2] = "41,5"
    mess[6][2] = "n/a"
    mess[7][2] = "62"
    mess[8][0] = "Someone Else"
    mess[9][2] = "thirty"
    mess.insert(6, ["", "", "", "", ""])
    write(os.path.join(DATA, "messy-scores.csv"), M.to_csv(mess))

    # Templates
    write(os.path.join(DATA, "templates", "teams-template.csv"), M.TEAM_TEMPLATE)
    write(os.path.join(DATA, "templates", "judges-template.csv"), M.JUDGE_TEMPLATE)
    print("Wrote sample files to", DATA)
    print("Dropped sheet (shows as missing):", jname[dropped["judge"]], "for", tname[dropped["team"]])


if __name__ == "__main__":
    main()
