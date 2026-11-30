"""Writes the synthetic sample files that ship with Selection night.

Everything here is invented: the club (Corvid Park RFC), its players, opponents,
phone numbers (all in Ofcom's 07700 900xxx range, kept for drama and testing) and
the messages. The generator is seeded, so running it again gives the same files.

    python tools/make_samples.py            # writes samples/ and refreshes the app's built-in sample
    python tools/make_samples.py --check    # exits 1 if the files on disk differ from a fresh run
"""

import argparse
import csv
import io
import json
import os
import random
import re
import sys
import zipfile
from xml.sax.saxutils import escape

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SEED = 20261130

# name, positions, front-row trained, rating (1-5), usual team, nickname, role, kicker, status
SQUAD = [
    ("Tom Hadley", "Loosehead, Tighthead", "Yes", "4", "1st XV", "Hads", "", "", ""),
    ("Kofi Mensah", "Tighthead prop", "Yes", "5", "1st XV", "", "", "", ""),
    ("Rhys Pengelly", "Hooker", "Yes", "4", "1st XV", "", "VC", "", ""),
    ("Callum Strachan", "LH prop", "Yes", "4", "1st XV", "", "", "", ""),
    ("Sione Vake", "Tighthead / Loosehead", "Yes", "4", "1st XV", "", "", "", ""),
    ("Aled Rowlands", "Hooker", "Yes", "4", "1st XV", "", "", "", ""),
    ("Ollie Brennan", "Hooker, Flanker", "Yes", "3", "2nd XV", "", "", "", ""),
    ("Dan Whitcombe", "Prop (either side)", "Yes", "3", "2nd XV", "Whitty", "", "", ""),
    ("Marcus Ilori", "Hooker", "Yes", "3", "2nd XV", "", "", "", ""),
    ("George Tranter", "LH", "Yes", "2", "2nd XV", "", "", "", ""),
    ("Harvey Linden", "TH", "Yes", "3", "2nd XV", "", "", "", "Injured (calf)"),
    ("Jack Moorcroft", "LH / TH", "Yes", "2", "2nd XV", "", "", "", ""),
    ("Euan McAllister", "Flanker", "Yes", "3", "2nd XV", "", "", "", ""),
    ("Josh Ellery", "Openside, Blindside", "", "4", "1st XV", "", "C", "", ""),
    ("Matt Okonjo", "Number 8", "", "5", "1st XV", "", "", "", ""),
    ("Seb Lowther", "Blindside, Lock", "", "4", "1st XV", "", "", "", ""),
    ("Kieran Doherty", "Back row", "", "3", "2nd XV", "", "", "", ""),
    ("Arthur Penrose", "Openside", "", "3", "2nd XV", "", "", "", ""),
    ("Luke Fenwick", "No. 8, Flanker", "", "2", "2nd XV", "", "", "", ""),
    ("Zach Amesbury", "Flanker", "", "3", "2nd XV", "", "", "", ""),
    ("Will Ashworth", "Lock", "", "4", "1st XV", "Ash", "", "", ""),
    ("James Okafor", "Lock, Blindside", "", "5", "1st XV", "", "", "", ""),
    ("Finn Galloway", "Second row", "", "3", "1st XV", "", "", "", ""),
    ("Hamish Byrne", "Lock", "", "3", "2nd XV", "", "", "", ""),
    ("Nathan Pryor", "Lock, No 8", "", "2", "2nd XV", "", "", "", ""),
    ("Charlie Vosper", "Scrum-half", "", "4", "1st XV", "", "", "", ""),
    ("Alfie Reddan", "Scrum-half, Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Danny Kirwan", "SH", "", "2", "2nd XV", "", "", "", ""),
    ("Henry Ashcombe", "Fly-half, Full-back", "", "5", "1st XV", "", "", "Yes", ""),
    ("Rory Quinlan", "Fly-half, Centre", "", "3", "2nd XV", "", "", "Yes", ""),
    ("Theo Barnard", "10 / 12", "", "3", "1st XV", "", "", "", ""),
    ("Jonny Akande", "12, 13", "", "4", "1st XV", "", "", "", ""),
    ("Max Delaney", "Outside centre", "", "4", "1st XV", "", "", "", ""),
    ("Ed Fairbairn", "Centre, Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Gus Hollins", "Inside centre", "", "3", "2nd XV", "", "", "", ""),
    ("Ryan Tolley", "Centre", "", "2", "2nd XV", "", "", "", ""),
    ("Sam Okoro", "Wing, Full-back", "", "5", "1st XV", "", "", "", ""),
    ("Archie Lindqvist", "Wing", "", "4", "1st XV", "", "", "", ""),
    ("Toby Marsh", "Full-back, Fly-half", "", "4", "1st XV", "", "", "Yes", ""),
    ("Lewis Penhaligon", "Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Dom Achterberg", "Back three", "", "3", "2nd XV", "", "", "", ""),
    ("Patrick Nolan", "Wing", "", "2", "2nd XV", "", "", "", ""),
    ("Will Dunmore", "Lock", "", "2", "2nd XV", "", "", "", ""),
    ("Tom Seddon", "Wing, Centre", "", "3", "2nd XV", "", "", "", ""),
    ("Joe Barrowman", "Flanker", "", "3", "2nd XV", "", "", "", ""),
    ("Isaac Mwale", "Number 8, Lock", "", "3", "2nd XV", "", "", "", ""),
    ("Cameron Frost", "Centre", "", "3", "2nd XV", "", "", "", ""),
    ("Noah Pemberton", "Full-back, Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Oscar Lund", "Fly-half", "", "2", "2nd XV", "", "", "", ""),
    ("Ibrahim Sesay", "Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Fraser Kilbride", "Lock, Blindside", "", "3", "2nd XV", "", "", "", ""),
    ("Liam Corrigan", "Scrum-half", "", "3", "2nd XV", "", "", "", ""),
    ("Ade Ogunleye", "Back row", "", "2", "2nd XV", "", "", "", ""),
    ("Harry Penfold", "Centre, Fly-half", "", "2", "2nd XV", "", "", "", ""),
    ("Mike Trelawny", "Lock", "", "2", "2nd XV", "", "", "", ""),
    ("Connor Blythe", "Flanker", "", "2", "2nd XV", "", "", "", ""),
    ("Elliot Varley", "Wing", "", "2", "2nd XV", "", "", "", ""),
    ("Dev Raman", "Centre, Wing", "", "3", "2nd XV", "", "", "", ""),
    ("Stuart Gillies", "Number 8", "", "2", "2nd XV", "", "", "", ""),
    ("Jake Summers", "", "", "", "", "", "", "", ""),
]

OPPONENTS_1 = ["Ashby Quay", "Stoke Ferris", "Kingsferry", "Elmswold", "Northcote Park", "Westbrook Vale", "Larchmont"]
OPPONENTS_2 = ["Stoke Ferris 2nds", "Brayfield", "Elmswold 2nds", "Kingsferry 2nds", "Ashby Quay 2nds", "Tollmere Vale 2nds", "Northcote Park 2nds"]
HISTORY_DATES = ["2026-10-17", "2026-10-24", "2026-10-31", "2026-11-07", "2026-11-14", "2026-11-21", "2026-11-28"]

FIXTURES = [
    {"date": "2026-12-05", "opponent": "Haddon Moor", "home": "away", "ko": "14:30", "meet": "11:45",
     "meetAt": "the clubhouse (coach leaves 12:00)", "venue": "Haddon Moor RFC, Moor Lane", "notes": "Black socks. Bring a packed lunch for the coach."},
    {"date": "2026-12-05", "opponent": "Tollmere Vale 2nds", "home": "home", "ko": "14:00", "meet": "12:45",
     "meetAt": "the clubhouse", "venue": "Corvid Park, pitch 1", "notes": "Kit and match balls in the shed. Teas after."},
]


def phones(rng):
    nums = rng.sample(range(100, 999), len(SQUAD))
    out = []
    for i, n in enumerate(nums):
        out.append(("+44 7700 900%03d" if i % 3 == 0 else "07700 900%03d") % n)
    return out


def write_csv(path, rows, bom=False, delimiter=","):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    text = ("﻿" if bom else "") + buf.getvalue()
    return path, text


def squad_csv(phone_list):
    rows = [["Name", "Positions", "Front row trained", "Rating", "Usual team", "Nickname", "Mobile", "Role", "Goal kicker", "Status"]]
    for (name, pos, fr, rating, team, nick, role, kick, status), ph in zip(SQUAD, phone_list):
        rows.append([name, pos, fr, rating, team, nick, ph, role, kick, status])
    return write_csv("samples/squad.csv", rows)


def ios_line(when, sender, text):
    d, t = when
    return "[%s, %s] %s: %s" % (d, t, sender, text)


def whatsapp_chat(rng, phone_list):
    """An iPhone export of the squad group: last weekend's chat, then this week's call and replies."""
    ph = {s[0]: p for s, p in zip(SQUAD, phone_list)}

    def tm(h, m):
        return "%02d:%02d:%02d" % (h, m, rng.randrange(60))

    L = []
    L.append("[28/11/2026, 17:41:09] Corvid Park RFC Squad: ‎Messages and calls are end-to-end encrypted. Only people in this chat can read, listen to, or share them.")
    L.append(ios_line(("28/11/2026", tm(17, 44)), "Josh Ellery", "Great shift today lads, 4 tries away from home. Recovery session Tuesday 7pm"))
    L.append(ios_line(("28/11/2026", tm(17, 52)), "Matt Okonjo", "‎image omitted"))
    L.append(ios_line(("28/11/2026", tm(18, 5)), "Kofi Mensah", "Who's got my boots? Left them in the away changing room"))
    L.append(ios_line(("28/11/2026", tm(18, 9)), "Ash", "in the kit bag mate"))
    L.append(ios_line(("29/11/2026", tm(10, 30)), "Danny K", "out tonight anyone?"))
    L.append(ios_line(("30/11/2026", "18:02:11"), "Josh Ellery",
                      "Availability for Saturday 5 Dec please lads \U0001F3C9\n1sts away at Haddon Moor (KO 2:30, coach at 12)\n"
                      "2nds home v Tollmere Vale (KO 2pm)\nReply in or out by Thursday 9pm please \U0001F64F"))
    replies = [
        ("Tom Hadley", "In \U0001F44D"),
        ("Kofi Mensah", "in"),
        ("Rhys Pengelly", "Yes mate"),
        ("Callum S", "in for sat"),
        ("Sione Vake", "\U0001F44D"),
        ("Matt Okonjo", "in"),
        ("Charlie Vosper", "Yes \U0001F44D"),
        ("Aled Rowlands", "Out sorry lads, brother's wedding"),
        ("Henry Ashcombe", "in"),
        ("Sam Okoro", "in"),
        ("Ollie Brennan", "In, can do flanker or hooker"),
        ("Whitty", "yep in"),
        ("Theo Barnard", "in"),
        ("James Okafor", "In \U0001F4AA"),
        ("Ash", "In"),
        ("Kieran Doherty", "Can't this week, working"),
        ("Arthur Penrose", "50/50, will confirm Thurs"),
        ("Jonny A", "In"),
        ("Max Delaney", "in"),
        ("Seb Lowther", "yes"),
        ("Rhys Pengelly", "Harvey's out, calf still bad"),
        ("Marcus Ilori", "Available"),
        (ph["George Tranter"], "In for 2nds"),
        ("Euan McAllister", "In. Can cover hooker too"),
        ("Luke Fenwick", "In"),
        ("Zach Amesbury", "In for the 2nds please"),
        ("Finn Galloway", "in, running late though, there by 1:45"),
        ("Hamish Byrne", "in"),
        ("Nathan Pryor", "Out, ankle still not right"),
        ("Alfie Reddan", "in"),
        ("Danny K", "In but late, can get there for 2:15"),
        ("Rory Quinlan", "Out, family thing"),
        ("Ed Fairbairn", "Yep"),
        ("Gus Hollins", "in, bench only please, shoulder's still a bit sore"),
        ("Ryan Tolley", "Can't wait \U0001F525 in"),
        ("Archie", "Out, away for the weekend"),
        ("Toby Marsh", "in"),
        ("Lewis P", "maybe, depends on work"),
        ("Patrick Nolan", "in, need a lift though"),
        ("Josh Ellery", "I'm in obviously \U0001F602"),
        ("Jake Summers", "Count me in, new lad, happy to play anywhere"),
        ("Will D", "in"),
        ("Tom Seddon", "Yeah in"),
        ("Joe B", "in for 2nds"),
        ("Isaac Mwale", "available"),
        ("Cam Frost", "In"),
        ("Noah Pemberton", "Out, uni exams"),
        ("Oscar", "in, can play 12 too"),
        ("Ibrahim Sesay", "Yes"),
        ("Fraser Kilbride", "in"),
        ("Liam C", "In"),
        ("Ade", "\U0001F44D\U0001F3FE"),
        ("Harry Penfold", "in"),
        ("Mike Trelawny", "In. Last season before my knees go \U0001F602"),
        ("Elliot V", "in"),
        ("Dev Raman", "in"),
        ("Stuart Gillies", "Can't, working"),
    ]
    chatter = [
        ("Matt Okonjo", "What time's the coach back?"),
        ("Josh Ellery", "Training Thursday 7pm as normal, selection after"),
        ("Toby Marsh", "Haha"),
        ("Kofi Mensah", "‎image omitted"),
        ("Ollie Brennan", "Who's on kit wash this week?"),
        ("Sione Vake", "This message was deleted"),
    ]
    order = replies[:]
    for c in chatter:
        order.insert(rng.randrange(4, len(order)), c)
    # Spread the replies from Monday evening to Thursday night.
    day_slots = [("30/11/2026", 18, 23), ("01/12/2026", 7, 23), ("02/12/2026", 7, 23), ("03/12/2026", 7, 21)]
    weights = [0.45, 0.25, 0.18, 0.12]
    cut = [int(len(order) * sum(weights[:i + 1])) for i in range(4)]
    stamp = []
    start = 0
    for (d, h0, h1), end in zip(day_slots, cut):
        n = end - start
        mins = sorted(rng.sample(range(h0 * 60 + (5 if h0 == 18 else 0), h1 * 60), max(n, 0)))
        for m in mins:
            stamp.append((d, "%02d:%02d:%02d" % (m // 60, m % 60, rng.randrange(60))))
        start = end
    while len(stamp) < len(order):
        stamp.append(("03/12/2026", "21:3%d:00" % (len(stamp) % 10)))
    for (sender, text), when in zip(order, stamp):
        L.append(ios_line(when, sender, text))
    # A change of mind after the first reply.
    L.append(ios_line(("03/12/2026", "18:47:20"), "Theo Barnard", "Sorry lads, have to pull out, called into work Saturday"))
    L.append(ios_line(("03/12/2026", "19:02:43"), "Josh Ellery", "No worries Theo. Still need to hear from a few"))
    return "samples/whatsapp-chat.txt", "\n".join(L) + "\n"


def form_csv():
    rows = [
        ["Timestamp", "Name", "Are you available for Sat 5 Dec?", "Anything else?"],
        ["01/12/2026 08:14:52", "Dom Achterberg", "No", "Stag do"],
        ["02/12/2026 12:40:03", "Max Delaney", "No", "Sorry, double booked. Ignore my message in the group"],
        ["02/12/2026 21:16:30", "Lewis Penhaligon", "Maybe", ""],
        ["03/12/2026 17:55:10", "Arthur Penrose", "Yes", "Can play 2nds or 1sts"],
        ["03/12/2026 20:09:41", "Jack Moorcroft", "", ""],
    ]
    return write_csv("samples/form-responses.csv", rows)


def history_csv(rng):
    names = [s[0] for s in SQUAD]
    info = {s[0]: s for s in SQUAD}
    reliability = {n: rng.uniform(0.62, 0.95) for n in names}
    for n in ("Ryan Tolley", "Patrick Nolan", "Ed Fairbairn", "Elliot Varley", "Mike Trelawny"):
        reliability[n] = 0.97
    reliability["Jake Summers"] = 0.0
    rows = [["Date", "Team", "Opponent", "Home or away", "Number", "Player", "Status"]]
    order15 = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]
    pos_words = {
        1: ("loose", "lh", "prop"), 2: ("hook",), 3: ("tight", "th", "prop"), 4: ("lock", "second row"), 5: ("lock", "second row"),
        6: ("blind", "flank", "back row"), 7: ("open", "flank", "back row"), 8: ("8", "back row"), 9: ("scrum", "sh"),
        10: ("fly", "10"), 11: ("wing", "back three"), 12: ("12", "inside", "centre"), 13: ("13", "outside", "centre"),
        14: ("wing", "back three"), 15: ("full", "back three"),
    }

    def can(name, n):
        p = info[name][1].lower()
        if n in (1, 2, 3) and info[name][2] != "Yes":
            return False
        if n == 1 and "lh" in p.replace("loosehead", "lh"):
            return True
        if n == 3 and ("th" in p.replace("tighthead", "th").replace("both", "") or "either" in p):
            return True
        if n in (1, 3) and "either" in p:
            return True
        return any(w in p for w in pos_words[n])

    for wi, date in enumerate(HISTORY_DATES):
        avail = [n for n in names if rng.random() < reliability[n]]
        if wi < 3 and "Harvey Linden" in avail:
            pass
        if wi >= 4 and "Harvey Linden" in avail:
            avail.remove("Harvey Linden")
        pool = sorted(avail, key=lambda n: (-int(info[n][3] or 2) - rng.random() * 1.5))
        picked = set()
        for ti, (team, opps) in enumerate((("1st XV", OPPONENTS_1), ("2nd XV", OPPONENTS_2))):
            home = "home" if (wi + ti) % 2 == 0 else "away"
            sheet = []
            for n in order15:
                cands = [p for p in pool if p not in picked and can(p, n)]
                if ti == 0:
                    cands = [p for p in cands if info[p][4] == "1st XV"] or cands
                if cands:
                    picked.add(cands[0])
                    sheet.append((n, cands[0], "Started"))
            bench_size = 8 if ti == 0 else 5
            fr = [p for p in pool if p not in picked and info[p][2] == "Yes"][: (3 if ti == 0 else 2)]
            rest = [p for p in pool if p not in picked and p not in fr and (ti == 1 or info[p][4] == "1st XV")]
            bench = (fr + rest)[:bench_size]
            for i, p in enumerate(bench):
                picked.add(p)
                sheet.append((16 + i, p, "Replacement"))
            for n, p, st in sheet:
                rows.append([date, team, opps[wi], home, str(n), p, st])
        for n in names:
            if n == "Jake Summers":
                continue
            if n in avail and n not in picked:
                rows.append([date, "", "", "", "", n, "Available, not picked"])
            elif n not in avail:
                rows.append([date, "", "", "", "", n, "Unavailable" if rng.random() < 0.8 else "No reply"])
    return write_csv("samples/season-so-far.csv", rows)


# ---------------------------------------------------------------------------
# Deliberately messy files: other layouts the import has to cope with
# ---------------------------------------------------------------------------

def messy_squad(phone_list):
    pos_messy = {
        "Tom Hadley": "Loose-head (can do TH)", "Kofi Mensah": "3", "Rhys Pengelly": "HK", "Callum Strachan": "1",
        "Sione Vake": "Prop", "Matt Okonjo": "No.8", "Will Ashworth": "2nd row", "Henry Ashcombe": "Stand-off; 15",
        "Theo Barnard": "Utility", "Sam Okoro": "W/FB", "Jake Summers": "?",
    }
    grade = {"5": "A", "4": "B", "3": "B", "2": "C", "": ""}
    rows = [["Corvid Park RFC - registered players", "", "", "", "", "", "", ""],
            ["First name", "Surname", "Pos.", "FR trained?", "Grade", "Usual side", "Mobile", "Notes"]]
    for (name, pos, fr, rating, team, nick, role, kick, status), ph in zip(SQUAD, phone_list):
        first, last = name.split(" ", 1)
        side = {"1st XV": "1s", "2nd XV": "2s"}.get(team, "")
        note = "Injured; back mid Dec" if status else ("Captain" if role == "C" else "")
        rows.append([first, last, pos_messy.get(name, pos), {"Yes": "Y", "": ""}[fr], grade[rating], side, ph.replace(" ", ""), note])
        if name == "Ryan Tolley":
            rows.append(["", "", "", "", "", "", "", ""])
    rows.append(["Ryan", "Tolley", "Centre", "", "C", "2s", "", "duplicate row"])
    rows.append(["TOTAL", "", "", "", "", "", "", "43 players"])
    return write_csv("samples/messy/squad-export-semicolons.csv", rows, bom=True, delimiter=";")


def messy_android():
    L = [
        "11/27/26, 9:12 PM - Messages and calls are end-to-end encrypted. Only people in this chat can read, listen to, or share them.",
        "11/27/26, 9:12 PM - Josh Ellery created group \"Corvid 2nds\"",
        "11/30/26, 6:15 PM - Josh Ellery: Who's available for Saturday? 2nds v Tollmere Vale, KO 2pm",
        "11/30/26, 6:16 PM - Josh Ellery: POLL:",
        "Available Sat?",
        "OPTION: Yes (9 votes)",
        "OPTION: No (3 votes)",
        "",
        "11/30/26, 6:20 PM - Marcus Ilori: in",
        "11/30/26, 6:31 PM - Danny K: in",
        "but might be late",
        "11/30/26, 7:02 PM - Luke Fenwick: <Media omitted>",
        "11/30/26, 7:03 PM - Luke Fenwick: yes",
        "11/30/26, 8:45 PM - Hamish: can't make it, sorry",
        "12/1/26, 7:15 AM - Kieran Doherty: out",
        "12/1/26, 12:01 PM - Ryan Tolley: This message was deleted",
        "12/1/26, 12:02 PM - Ryan Tolley: in",
        "12/1/26, 5:40 PM - Gus: Gus is in",
        "12/2/26, 9:30 PM - Zach Amesbury: In ✅",
        "12/2/26, 9:31 PM - Nathan Pryor: probably not, ankle",
        "12/3/26, 8:05 AM - Patrick Nolan: in for 2nds, can't do 1sts",
        "12/3/26, 8:07 AM - Josh Ellery: thanks all, team out tonight",
    ]
    return "samples/messy/android-chat-us-dates.txt", "\n".join(L) + "\n"


def messy_teamapp():
    rows = [["Member", "Response", "Responded", "Comment"],
            ["Tom Hadley", "Accepted", "2026-11-30 18:20", ""],
            ["Kofi Mensah", "Accepted", "2026-11-30 19:01", ""],
            ["Aled Rowlands", "Declined", "2026-12-01 08:44", "Wedding"],
            ["Arthur Penrose", "Tentative", "2026-12-01 10:02", "Depends on work"],
            ["Ollie Brennan", "Accepted", "2026-12-01 12:30", "Can cover hooker"],
            ["Jack Moorcroft", "Unanswered", "", ""],
            ["Dom Achterberg", "Declined", "2026-12-02 09:15", ""],
            ["Gus Hollins", "Accepted", "2026-12-02 13:00", "Bench only please"],
            ["Thomas Hadley", "Declined", "2026-12-03 21:40", "Sorry, now away"],
            ["Unknown Person", "Accepted", "2026-12-03 22:00", ""]]
    return write_csv("samples/messy/team-app-attendance.csv", rows)


def messy_list():
    text = ("IN (4): Tom, Kofi, Rhys P, Callum\n"
            "Sione ✅\n"
            "Matt - in\n"
            "OUT: Aled (wedding), Kieran\n"
            "Maybes: Arthur, Lewis\n"
            "Nathan - out (ankle)\n"
            "Not heard from: Jack, Dom\n")
    return "samples/messy/pasted-list.txt", text


def templates():
    squad = [["Name", "Positions", "Front row trained", "Rating", "Usual team", "Nickname", "Mobile", "Role", "Goal kicker", "Status"],
             ["Alex Example", "Hooker, Flanker", "Yes", "4", "1st XV", "Exy", "07700 900000", "C", "", ""],
             ["Sam Sample", "Fly-half / 12", "", "3", "2nd XV", "", "", "", "Yes", "Injured until 12/12/2026"]]
    replies = [["Timestamp", "Name", "Available?", "Notes"],
               ["01/12/2026 19:30", "Alex Example", "Yes", "Can do 2nds if needed"],
               ["02/12/2026 08:10", "Sam Sample", "No", "Away"]]
    history = [["Date", "Team", "Opponent", "Home or away", "Number", "Player", "Status"],
               ["28/11/2026", "1st XV", "Example Park", "home", "2", "Alex Example", "Started"],
               ["28/11/2026", "", "", "", "", "Sam Sample", "Available, not picked"]]
    fixtures = [["Date", "Team", "Opponent", "H/A", "KO", "Venue", "Competition"],
                ["05/12/2026", "1st XV", "Example Park", "H", "14:30", "Home ground", "League"],
                ["05/12/2026", "2nd XV", "Example Park 2nds", "A", "14:00", "Their ground", "League"]]
    ahead = [["Timestamp", "Name", "Which Saturdays can you play? [5 Dec]", "Which Saturdays can you play? [12 Dec]", "Anything else?"],
             ["01/12/2026 19:30", "Alex Example", "Yes", "Maybe", ""],
             ["02/12/2026 08:10", "Sam Sample", "No", "Yes", "Away first weekend"]]
    return [write_csv("samples/templates/squad-template.csv", squad),
            write_csv("samples/templates/replies-template.csv", replies),
            write_csv("samples/templates/history-template.csv", history),
            write_csv("samples/templates/fixtures-template.csv", fixtures),
            write_csv("samples/templates/weeks-ahead-template.csv", ahead),
            write_csv("samples/templates/training-template.csv", [["Name", "Tue 1 Dec", "Thu 3 Dec"], ["Alex Example", "Y", "Y"], ["Sam Sample", "", "Y"]])]


# ---------------------------------------------------------------------------
# Looking ahead: the season's fixture list and a form asking about the next four Saturdays
# ---------------------------------------------------------------------------

FIXTURE_LIST = [
    # date, team, opponent, home/away, KO, venue, competition
    ("2026-10-17", "1st XV", "Ashby Quay", "home", "14:30", "Corvid Park", "League"),
    ("2026-10-17", "2nd XV", "Stoke Ferris 2nds", "away", "14:00", "Ferris Road", "League"),
    ("2026-12-05", "1st XV", "Haddon Moor", "away", "14:30", "Haddon Moor RFC, Moor Lane", "League"),
    ("2026-12-05", "2nd XV", "Tollmere Vale 2nds", "home", "14:00", "Corvid Park, pitch 1", "League"),
    ("2026-12-12", "1st XV", "Brayfield", "home", "14:15", "Corvid Park", "League"),
    ("2026-12-12", "2nd XV", "Brayfield 2nds", "away", "14:00", "Brayfield Rec", "League"),
    ("2026-12-19", "1st XV", "Kingsferry", "away", "14:00", "Kingsferry Sports Ground", "Cup"),
    ("2026-12-19", "2nd XV", "Elmswold 2nds", "home", "14:00", "Corvid Park, pitch 1", "League"),
    ("2027-01-09", "1st XV", "Northcote Park", "home", "14:15", "Corvid Park", "League"),
    ("2027-01-09", "2nd XV", "Northcote Park 2nds", "away", "14:00", "Northcote Lane", "League"),
    ("2027-01-16", "1st XV", "Larchmont", "away", "14:15", "Larchmont Fields", "League"),
    ("2027-01-16", "2nd XV", "Westbrook Vale 2nds", "home", "14:00", "Corvid Park, pitch 1", "League"),
]
AHEAD_DATES = [("12 Dec", "2026-12-12"), ("19 Dec", "2026-12-19"), ("9 Jan", "2027-01-09"), ("16 Jan", "2027-01-16")]


def fixtures_csv():
    rows = [["Date", "Team", "Opponent", "H/A", "KO", "Venue", "Competition"]]
    for d, team, opp, ha, ko, venue, comp in FIXTURE_LIST:
        y, m, dd = d.split("-")
        rows.append(["%s/%s/%s" % (dd, m, y), team, opp, "H" if ha == "home" else "A", ko, venue, comp])
    return write_csv("samples/fixtures.csv", rows)


def ahead_csv(rng):
    """A Google Forms checkbox grid export: one column per Saturday, answers Yes / No / Maybe."""
    head = ["Timestamp", "Name"] + ["Which Saturdays can you play? [%s]" % lab for lab, _ in AHEAD_DATES] + ["Anything else?"]
    rows = [head]
    # Front-row players thin out over Christmas, which is the shortage the view should find.
    christmas_away = {"Kofi Mensah", "Sione Vake", "Marcus Ilori", "George Tranter", "Ollie Brennan", "Euan McAllister"}
    january_back = {"Harvey Linden"}
    for i, s in enumerate(SQUAD):
        name = s[0]
        if name in ("Jack Moorcroft", "Connor Blythe", "Jake Summers"):
            continue
        cells = []
        for lab, d in AHEAD_DATES:
            r = rng.random()
            if name == "Harvey Linden":
                v = "Yes" if d >= "2027-01-01" else "No"
            elif name in christmas_away and d == "2026-12-19":
                v = "No"
            elif name == "Aled Rowlands" and d == "2026-12-12":
                v = "Maybe"
            elif s[2] == "Yes":
                v = "Yes" if r < 0.93 else "Maybe"
            else:
                v = "Yes" if r < 0.82 else ("Maybe" if r < 0.9 else "No")
            cells.append(v)
        when = "%02d/12/2026 %02d:%02d:%02d" % (1 + i % 3, 8 + i % 12, (i * 7) % 60, (i * 13) % 60)
        note = "Back from injury in January" if name in january_back else ("Away for Christmas from the 18th" if name in christmas_away else "")
        rows.append([when, name] + cells + [note])
    return write_csv("samples/availability-ahead.csv", rows)


# ---------------------------------------------------------------------------
# The training register: a coach's spreadsheet, one column per session
# ---------------------------------------------------------------------------

SESSIONS = [("Tue 17 Nov", "2026-11-17"), ("Thu 19 Nov", "2026-11-19"), ("Tue 24 Nov", "2026-11-24"), ("Thu 26 Nov", "2026-11-26"),
            ("Tue 1 Dec", "2026-12-01"), ("Thu 3 Dec", "2026-12-03")]


def training_csv(rng):
    rows = [["Name"] + [lab for lab, _ in SESSIONS]]
    never = {"Jake Summers", "Connor Blythe", "Jack Moorcroft"}
    keen = {"Ryan Tolley", "Will Dunmore", "Elliot Varley", "Oscar Lund", "Gus Hollins", "Josh Ellery", "Rhys Pengelly"}
    lapsed = {"Sam Okoro", "Seb Lowther"}  # good players who have not trained this week
    for s in SQUAD:
        name = s[0]
        if name in never:
            continue
        cells = []
        for lab, d in SESSIONS:
            if name in lapsed and d >= "2026-11-29":
                v = ""
            elif name == "Harvey Linden":
                v = ""
            else:
                v = "Y" if rng.random() < (0.9 if name in keen else 0.62) else ""
            cells.append(v)
        rows.append([name] + cells)
    return write_csv("samples/training-register.csv", rows)


# ---------------------------------------------------------------------------
# Spreadsheet and zip versions: what people actually download from Excel,
# Microsoft Forms and an iPhone's "Export chat"
# ---------------------------------------------------------------------------

def col_letter(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx_bytes(sheets, date_cols=None):
    """A minimal but genuine .xlsx: shared strings, a date style, and any hidden sheets.

    sheets: list of (name, rows, hidden). Cells that are int/float are written as numbers;
    columns listed in date_cols (sheet name -> set of column indexes) get a date-time style."""
    date_cols = date_cols or {}
    strings, index = [], {}

    def sid(text):
        if text not in index:
            index[text] = len(strings)
            strings.append(text)
        return index[text]

    sheet_xml = []
    for name, rows, hidden in sheets:
        out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for r, row in enumerate(rows):
            cells = []
            for c, v in enumerate(row):
                ref = "%s%d" % (col_letter(c), r + 1)
                if v is None or v == "":
                    continue
                if isinstance(v, (int, float)):
                    style = ' s="1"' if c in date_cols.get(name, ()) else ""
                    cells.append('<c r="%s"%s><v>%s</v></c>' % (ref, style, repr(v) if isinstance(v, float) else str(v)))
                elif r == 0 and c == 0 and name == "Lookups":
                    cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, escape(v)))
                else:
                    cells.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sid(v)))
            out.append('<row r="%d">%s</row>' % (r + 1, "".join(cells)))
        out.append("</sheetData></worksheet>")
        sheet_xml.append("".join(out))
    sst = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">' % (len(strings), len(strings))]
    for t in strings:
        sp = ' xml:space="preserve"' if t != t.strip() else ""
        sst.append("<si><t%s>%s</t></si>" % (sp, escape(t)))
    sst.append("</sst>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
              '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs></styleSheet>')
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i, (name, rows, hidden) in enumerate(sheets):
        wb.append('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (escape(name), i + 1, ' state="hidden"' if hidden else "", i + 1))
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1))
    n = len(sheets)
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>' % (n + 1))
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 2))
    wb.append("</sheets></workbook>")
    rels.append("</Relationships>")
    ctypes = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
              '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
              '<Default Extension="xml" ContentType="application/xml"/>'
              '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
              + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(n))
              + '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
              '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    parts = [("[Content_Types].xml", ctypes), ("_rels/.rels", root_rels), ("xl/workbook.xml", "".join(wb)),
             ("xl/_rels/workbook.xml.rels", "".join(rels)), ("xl/sharedStrings.xml", "".join(sst)), ("xl/styles.xml", styles)]
    parts += [("xl/worksheets/sheet%d.xml" % (i + 1), x) for i, x in enumerate(sheet_xml)]
    return zip_bytes(parts)


def zip_bytes(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts:
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 30, 18, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode("utf-8"))
    return buf.getvalue()


def excel_serial(y, mo, d, h=0, mi=0, s=0):
    import datetime
    base = datetime.datetime(1899, 12, 30)
    delta = datetime.datetime(y, mo, d, h, mi, s) - base
    return round(delta.days + delta.seconds / 86400, 8)


def squad_register_xlsx(phone_list):
    """The club's registration spreadsheet: a title row, different headers, phones stored as numbers."""
    rows = [["Corvid Park RFC registrations 2026/27", "", "", "", "", ""],
            ["Player", "Playing position(s)", "Front row?", "Ability (1-5)", "Team", "Phone"]]
    for (name, pos, fr, rating, team, nick, role, kick, status), ph in zip(SQUAD, phone_list):
        digits = int(re.sub(r"\D", "", ph)[-10:])
        rows.append([name, pos, "Y" if fr == "Yes" else "", int(rating) if rating else "", team, digits])
    lookups = [["Teams"], ["1st XV"], ["2nd XV"]]
    return "samples/squad-register.xlsx", xlsx_bytes([("Registrations", rows, False), ("Lookups", lookups, True)])


def forms_xlsx():
    """A Microsoft Forms style export: Start and Completion times stored as Excel dates."""
    rows = [["ID", "Start time", "Completion time", "Email", "Name", "Are you available for Sat 5 Dec?", "Anything we should know?"],
            [1, excel_serial(2026, 12, 1, 8, 13, 10), excel_serial(2026, 12, 1, 8, 14, 52), "anonymous", "Dom Achterberg", "No", "Stag do"],
            [2, excel_serial(2026, 12, 2, 12, 39, 0), excel_serial(2026, 12, 2, 12, 40, 3), "anonymous", "Max Delaney", "No", "Double booked, sorry"],
            [3, excel_serial(2026, 12, 2, 21, 15, 2), excel_serial(2026, 12, 2, 21, 16, 30), "anonymous", "Lewis Penhaligon", "Maybe", ""],
            [4, excel_serial(2026, 12, 3, 17, 54, 0), excel_serial(2026, 12, 3, 17, 55, 10), "anonymous", "Arthur Penrose", "Yes", "Bench only please"]]
    return "samples/messy/forms-export.xlsx", xlsx_bytes([("Form1", rows, False)], {"Form1": {1, 2}})


def iphone_zip(chat_text):
    """What an iPhone's Export chat (Without media) actually produces: a .zip holding _chat.txt."""
    return "samples/messy/whatsapp-iphone-export.zip", zip_bytes([("_chat.txt", chat_text)])


def build():
    rng = random.Random(SEED)
    phone_list = phones(rng)
    files = [squad_csv(phone_list), whatsapp_chat(rng, phone_list), form_csv(), history_csv(rng),
             messy_squad(phone_list), messy_android(), messy_teamapp(), messy_list()]
    files += templates()
    files += [fixtures_csv(), ahead_csv(random.Random(SEED + 1)), training_csv(random.Random(SEED + 2))]
    texts = dict(files)
    files += [squad_register_xlsx(phone_list), forms_xlsx(), iphone_zip(texts["samples/whatsapp-chat.txt"])]
    return files


def sample_block(files):
    texts = dict(files)
    sample = {
        "club": "Corvid Park RFC",
        "squadText": texts["samples/squad.csv"],
        "sources": [
            {"label": "WhatsApp: Corvid Park RFC Squad", "kind": "whatsapp", "filename": "whatsapp-chat.txt", "text": texts["samples/whatsapp-chat.txt"]},
            {"label": "Form responses", "kind": "table", "filename": "form-responses.csv", "text": texts["samples/form-responses.csv"]},
        ],
        "historyText": texts["samples/season-so-far.csv"],
        "fixtureListText": texts["samples/fixtures.csv"],
        "aheadText": texts["samples/availability-ahead.csv"],
        "trainingText": texts["samples/training-register.csv"],
        "fixtures": FIXTURES,
    }
    body = json.dumps(sample, ensure_ascii=True, indent=None, separators=(",", ":"))
    return "/* SAMPLE START */\nvar SAMPLE = " + body + ";\n/* SAMPLE END */"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="only check that the files on disk match")
    args = ap.parse_args()
    files = build()
    app_path = os.path.join(ROOT, "app", "index.html")
    stale = []
    for rel, text in files:
        path = os.path.join(ROOT, rel)
        if isinstance(text, bytes):
            # Zipped files are compared by their contents, since compressors differ between machines.
            same = False
            if os.path.exists(path):
                try:
                    with zipfile.ZipFile(path) as old_z, zipfile.ZipFile(io.BytesIO(text)) as new_z:
                        same = old_z.namelist() == new_z.namelist() and all(old_z.read(n) == new_z.read(n) for n in new_z.namelist())
                except zipfile.BadZipFile:
                    same = False
            if not same:
                stale.append(rel)
                if not args.check:
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    with open(path, "wb") as f:
                        f.write(text)
            continue
        old = open(path, encoding="utf-8", newline="").read() if os.path.exists(path) else None
        if old != text:
            stale.append(rel)
            if not args.check:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path, "w", encoding="utf-8", newline="") as f:
                    f.write(text)
    if os.path.exists(app_path):
        html = open(app_path, encoding="utf-8").read()
        block = sample_block(files)
        new = re.sub(r"/\* SAMPLE START \*/.*?/\* SAMPLE END \*/", lambda m: block, html, flags=re.S)
        if new != html:
            stale.append("app/index.html (built-in sample)")
            if not args.check:
                with open(app_path, "w", encoding="utf-8") as f:
                    f.write(new)
    if args.check:
        if stale:
            print("Out of date: " + ", ".join(stale))
            sys.exit(1)
        print("Sample files are up to date.")
    else:
        print("Wrote %d files%s." % (len(files), "" if not stale else " (changed: " + ", ".join(stale) + ")"))


if __name__ == "__main__":
    main()
