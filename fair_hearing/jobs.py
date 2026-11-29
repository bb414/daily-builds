"""The companion's jobs: one function per command.

Each function takes plain arguments, writes any files it was asked to write and
returns a dict that the command line prints (through fair_hearing.report) and
the tests check. All parsing and all the maths go through fair_hearing.model,
so the answers are the ones the app gives.
"""

import codecs
import copy
import functools
import json
import os
import re
import time

from . import model as M
from . import report as R
from . import stress as S


class JobError(Exception):
    """A problem with the inputs, explained for a person."""


LEVELS = ("error", "warn", "info")
SHEET_EXTENSIONS = (".csv", ".tsv", ".txt")
_REFUSED_RE = re.compile(r"\.(xlsx|xlsm|xls|numbers|ods|pdf|docx?)$", re.I)


# ----------------------------------------------------------------------
# Reading files the way the app does
# ----------------------------------------------------------------------
def _c1_controls(err):
    # Browsers' windows-1252 maps the five unused bytes to the C1 controls of the same value.
    return "".join(chr(b) for b in err.object[err.start:err.end]), err.end


codecs.register_error("fair-hearing-c1", _c1_controls)


def read_text(path):
    """Read a CSV or text file as the app reads a dropped file: UTF-16 with a byte
    order mark, else strict UTF-8 (a byte order mark is dropped), else Windows-1252.
    Workbooks and other binary files are refused with advice."""
    name = os.path.basename(path)
    if _REFUSED_RE.search(name):
        raise JobError("%s is a %s file. Save or export it as CSV first (in Excel or Sheets: File, then Save as or Download, then CSV), then try again."
                       % (name, name.rsplit(".", 1)[-1].upper()))
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        raise JobError("Could not read %s (%s)." % (path, e.strerror or e)) from None
    if data[:2] == b"\xff\xfe":
        text = data[2:].decode("utf-16-le", errors="replace")
    elif data[:2] == b"\xfe\xff":
        text = data[2:].decode("utf-16-be", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="fair-hearing-c1")
    if data[:2] == b"PK":
        raise JobError(name + " looks like a spreadsheet workbook, not a CSV. Save it as CSV first, then try again.")
    if text.count("\x00") > 10:
        raise JobError(name + " does not look like a text file. Export it as CSV first.")
    return text.replace("\x00", "")


def write_text(path, text):
    """Write a file. CSV files get a byte order mark so Excel reads accents and curly
    apostrophes correctly; the app and this companion read either way."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    encoding = "utf-8-sig" if path.lower().endswith(".csv") else "utf-8"
    with open(path, "w", encoding=encoding, newline="") as f:
        f.write(text)
    return path


def sheet_files(paths):
    """Files to read as score sheets: files as given, folders as every .csv, .tsv
    and .txt inside them, sorted by file name."""
    out = []
    for p in paths or []:
        if os.path.isdir(p):
            names = sorted(n for n in os.listdir(p) if n.lower().endswith(SHEET_EXTENSIONS) and os.path.isfile(os.path.join(p, n)))
            out.extend(os.path.join(p, n) for n in names)
        elif os.path.isfile(p):
            out.append(p)
        else:
            raise JobError("There is no file or folder called %s." % p)
    return out


def load_project_file(path):
    text = read_text(path)
    try:
        return M.load_project(text)
    except ValueError as e:
        raise JobError("%s: %s" % (os.path.basename(path), e)) from None


def parse_column_choices(pairs):
    """["team=Crew", "institution="] into {"team": "Crew", "institution": "(none)"}, as the app stores them."""
    out = {}
    for pair in pairs or []:
        if "=" not in pair:
            raise JobError('Column choices look like FIELD=HEADING, for example "team=Crew"; got "%s".' % pair)
        field, heading = pair.split("=", 1)
        out[field.strip()] = heading.strip() or "(none)"
    return out


def build_project(project=None, teams=None, judges=None, scores=None, team_columns=None, judge_columns=None):
    """A project from a saved project file, or from a teams and a judges CSV.
    Teams, judges or scores given alongside a project replace the project's own.
    Column choices (FIELD=HEADING) override the automatic reading of headings."""
    names = {"teams": "Teams", "judges": "Judges"}
    if project:
        p = load_project_file(project)
        names = {"teams": "Teams (in %s)" % os.path.basename(project), "judges": "Judges (in %s)" % os.path.basename(project)}
    elif not (teams and judges):
        raise JobError("Give either --project FILE.json (saved by the app), or both --teams and --judges.")
    else:
        p = M.empty_project()
    if teams:
        p["sources"]["teams"] = read_text(teams)
        names["teams"] = os.path.basename(teams)
    if judges:
        p["sources"]["judges"] = read_text(judges)
        names["judges"] = os.path.basename(judges)
    if scores:
        p["sources"]["scores"] = [{"name": os.path.basename(f), "text": read_text(f)} for f in sheet_files(scores)]
    if team_columns:
        p["sources"]["teamsColumns"] = dict(p["sources"].get("teamsColumns") or {}, **parse_column_choices(team_columns))
    if judge_columns:
        p["sources"]["judgesColumns"] = dict(p["sources"].get("judgesColumns") or {}, **parse_column_choices(judge_columns))
    return p, names


def slugs_for(people):
    """File names for people: model.key(name) with hyphens, unique."""
    taken, out = set(), {}
    for x in people:
        base = M.key(x["name"]).replace(" ", "-") or x["id"]
        slug, n = base, 2
        while slug in taken:
            slug, n = "%s-%d" % (base, n), n + 1
        taken.add(slug)
        out[x["id"]] = slug
    return out


def _count_levels(groups):
    counts = {"error": 0, "warn": 0, "info": 0}
    for g in groups:
        for i in g["issues"]:
            if i["level"] in counts:
                counts[i["level"]] += 1
    return counts


# ----------------------------------------------------------------------
# check
# ----------------------------------------------------------------------
def check(project=None, teams=None, judges=None, scores=None, team_columns=None, judge_columns=None):
    """Read everything and report every issue, grouped by file."""
    p, names = build_project(project, teams, judges, scores, team_columns, judge_columns)
    st = M.run_all(p)
    groups = [{"file": names["teams"], "issues": st["issues"]["teams"]},
              {"file": names["judges"], "issues": st["issues"]["judges"]},
              {"file": "Declared conflicts (as written in the sign-ups)", "issues": st["issues"]["conflicts"]}]
    for sf in st["scoreFiles"]:
        groups.append({"file": "%s (%s layout, %s)" % (sf["name"], sf["layout"], M.plural(sf["count"], "sheet")), "issues": sf["issues"]})
    if st["scoreFiles"]:
        groups.append({"file": "Score sheets checked together", "issues": st["issues"]["scores"]})
    if st["drawInfo"]:
        groups.append({"file": "The draw", "issues": [x for x in st["drawInfo"]["problems"] if x["level"] in LEVELS]})
    jn = {j["id"]: j["name"] for j in st["judges"]}
    tn = {t["id"]: t["name"] for t in st["teams"]}
    conflicts = [{"judge": jn[c["judgeId"]], "team": tn[c["teamId"]], "reasons": c["reasons"], "sources": c["sources"], "dismissed": c["dismissed"]}
                 for c in st["conflicts"]]
    counts = _count_levels(groups)
    live = sum(1 for c in conflicts if not c["dismissed"])
    summary = "%s and %s read; %s%s; %d to fix, %d to check, %s." % (
        M.plural(len(st["teams"]), "team"), M.plural(len(st["judges"]), "judge"), M.plural(live, "conflict") + " of interest",
        (" (and %d dismissed)" % (len(conflicts) - live)) if len(conflicts) > live else "", counts["error"], counts["warn"], M.plural(counts["info"], "note"))
    return {"state": st, "groups": groups, "conflicts": conflicts, "counts": counts, "summary": summary, "exit_code": 1 if counts["error"] else 0}


# ----------------------------------------------------------------------
# draw
# ----------------------------------------------------------------------
def _merge(base, over):
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def parse_breaks(values):
    """--break AFTER:MINUTES[:LABEL], such as 3:20:Tea (a 20-minute tea break after the third slot)."""
    out = []
    for v in values:
        parts = v.split(":", 2)
        try:
            after, minutes = int(parts[0]), int(parts[1])
        except (ValueError, IndexError):
            raise JobError('Could not read --break "%s". Write it as AFTER:MINUTES[:LABEL], such as 3:20:Tea for a 20-minute break after the third slot.' % v) from None
        if after < 1 or minutes < 1:
            raise JobError('--break "%s": the slot and the minutes must both be 1 or more.' % v)
        out.append({"afterSlot": after, "minutes": minutes, "label": M.clean(parts[2]) if len(parts) > 2 and M.clean(parts[2]) else "Break"})
    return out


def make_format(base, format_path=None, event=None, date=None, rooms=None, start=None, panel=None, seed=None, breaks=None):
    fmt = copy.deepcopy(base)
    if format_path:
        try:
            partial = json.loads(read_text(format_path))
        except ValueError:
            raise JobError("%s is not valid JSON." % os.path.basename(format_path)) from None
        if not isinstance(partial, dict):
            raise JobError("%s should hold a JSON object of format settings, such as {\"rooms\": [\"Room A\"]}." % os.path.basename(format_path))
        fmt = _merge(fmt, partial)
    if event is not None:
        fmt["eventName"] = event
    if date is not None:
        iso = M.parse_date(date)
        if not iso:
            raise JobError('Could not read the date "%s". Write it as 2026-12-05 or 5/12/2026.' % date)
        fmt["date"] = iso
    if rooms is not None:
        fmt["rooms"] = [r for r in (M.clean(x) for x in rooms.split(",")) if r]
        if not fmt["rooms"]:
            raise JobError("--rooms needs at least one room name, such as \"Room A,Room B\".")
    if start is not None:
        mins = M.parse_clock(start)
        if mins is None:
            raise JobError('Could not read the start time "%s". Write it as 13:00 or 1pm.' % start)
        fmt["heats"] = dict(fmt.get("heats") or {}, start=mins)
    if panel is not None:
        fmt["panelSize"] = panel
    if seed is not None:
        fmt["seed"] = seed
    if breaks is not None:
        fmt["heats"] = dict(fmt.get("heats") or {}, breaks=parse_breaks(breaks))
    return M.normalise_format(fmt)


def utc_stamp():
    return time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


def draw(project=None, teams=None, judges=None, scores=None, format_path=None, event=None, date=None, rooms=None, start=None,
         panel=None, seed=None, tries=1, out=None, stamp=None, team_columns=None, judge_columns=None, breaks=None, redraw=False):
    """Make the draw (trying several seeds if asked) and write everything the day needs.
    A project that already has a draw keeps it (so the files match what people were sent), unless
    --redraw is given or a setting that changes the draw is: teams, judges, --format, --rooms,
    --start, --panel, --break, --seed or --tries."""
    p, names = build_project(project, teams, judges, scores, team_columns, judge_columns)
    if tries is None or tries < 1:
        raise JobError("--tries must be 1 or more.")
    changes_draw = any(x is not None for x in (teams, judges, format_path, rooms, start, panel, seed, breaks)) or bool(team_columns or judge_columns) or tries > 1
    keep = bool(project and p.get("draw") and not redraw and not changes_draw)
    p["format"] = make_format(p["format"] if project else M.default_format(), format_path, event, date, rooms, start, panel, seed, breaks)
    tried = []
    if keep:
        st = M.run_all(p)
        if not st["teams"]:
            raise JobError("No teams were read, so there is nothing to draw. Run the check command to see why.")
        if not st["drawInfo"] or st["drawInfo"].get("stale") or not st["schedule"]:
            raise JobError("The draw saved in %s no longer fits its teams, judges or rooms. Add --redraw to make a new one." % os.path.basename(project))
        best = p["draw"]
    else:
        pins = (p.get("draw") or {}).get("pins")
        st0 = M.run_all(dict(p, draw=None))
        if not st0["teams"]:
            raise JobError("No teams were read, so there is nothing to draw. Run the check command to see why.")
        first = st0["format"]["seed"]
        for i in range(tries):
            s = (first + i) % 4294967296
            opts = {"seed": s}
            if pins:
                opts["pins"] = pins
            tried.append(M.make_draw(st0["teams"], st0["judges"], st0["conflicts"], st0["format"], opts))
        best = tried[0]
        for d in tried[1:]:
            if d["penalty"] < best["penalty"]:
                best = d
        p["format"]["seed"] = best["seed"]
        p["draw"] = best
        st = M.run_all(p)
    stamp = stamp or utc_stamp()
    written = []
    warnings = []
    if out:
        f = st["format"]
        written.append(write_text(os.path.join(out, "project.json"), M.save_project(p)))
        written.append(write_text(os.path.join(out, "order-of-play.csv"), M.order_of_play_csv(st)))
        written.append(write_text(os.path.join(out, "conflict-register.csv"), M.conflict_register_csv(st)))
        written.append(write_text(os.path.join(out, "score-template.csv"), M.score_template(st)))
        written.append(write_text(os.path.join(out, "mail-merge-teams.csv"), M.mail_merge(st, "teams")))
        written.append(write_text(os.path.join(out, "mail-merge-judges.csv"), M.mail_merge(st, "judges")))
        ics_opts = {"name": f["eventName"], "stamp": stamp}
        if f["date"]:
            written.append(write_text(os.path.join(out, "everything.ics"), M.make_ics(M.events_for_all(st), ics_opts)))
        else:
            warnings.append("No date is set, so no calendar (.ics) files were written. Add --date 2026-12-05 to make them.")
        for kind, people, itinerary, events in (("teams", st["teams"], M.team_itinerary, M.events_for_team),
                                                ("judges", st["judges"], M.judge_itinerary, M.events_for_judge)):
            slugs = slugs_for(people)
            for x in people:
                base = os.path.join(out, kind, slugs[x["id"]])
                written.append(write_text(base + ".txt", itinerary(st, x["id"]) + "\n"))
                if f["date"]:
                    written.append(write_text(base + ".ics", M.make_ics(events(st, x["id"]), ics_opts)))
    penalties = sorted(d["penalty"] for d in tried) or [best.get("penalty", 0)]
    return {"state": st, "project": p, "draw": best, "kept": keep, "tried": [{"seed": d["seed"], "penalty": d["penalty"], "iterations": d["iterations"]} for d in tried],
            "spread": {"lowest": penalties[0], "highest": penalties[-1], "median": penalties[len(penalties) // 2]},
            "written": written, "warnings": warnings, "stamp": stamp, "names": names}


# ----------------------------------------------------------------------
# repair (changes on the day)
# ----------------------------------------------------------------------
def _closest(name, people, key_fn, n=4):
    k = key_fn(name)
    ranked = sorted(people, key=lambda x: (M.levenshtein(k, key_fn(x["name"]), 99), x["name"]))
    return [x["name"] for x in ranked[:n]]


def find_person(name, people, key_fn, what):
    """Match a name the way score sheets are matched: an id or exact name, then the same
    key (Team Kestrel, Dr Ruth Calloway), then a unique close spelling. Refuse when unsure."""
    for x in people:
        if x["id"] == name or x["name"] == name:
            return x
    found = M.match_by_name(name, people, key_fn)
    if found:
        return found
    near = _closest(name, people, key_fn)
    if not near:
        raise JobError('There is no %s called "%s".' % (what, name))
    options = ", ".join('"%s"' % x for x in near[:-1]) + (" or " if len(near) > 1 else "") + '"%s"' % near[-1]
    raise JobError('Not sure which %s "%s" means. The nearest names are %s; use the name as it appears in the project.' % (what, name, options))


def _split_time(value, flag):
    if "=" not in value:
        raise JobError('%s needs a judge and a time, such as "Tom Okonjo=15:00".' % flag)
    name, _, when = value.rpartition("=")
    mins = M.parse_clock(when)
    if mins is None or not M.clean(name):
        raise JobError('Could not read %s "%s". Write it as "Tom Okonjo=15:00".' % (flag, value))
    return M.clean(name), mins


def _current_change(p, judge_id):
    for c in (p.get("dayOf") or {}).get("judges") or []:
        if isinstance(c, dict) and c.get("judgeId") == judge_id and not c.get("absent"):
            return c
    return {}


def repair(project, ops, out=None, stamp=None):
    """Apply changes on the day in the order given, then mend the draw with model.repair_draw.
    ops: a list of (kind, value) with kind withdraw, restore, absent, leaves, arrives or clear."""
    p = load_project_file(project)
    applied = []
    for kind, value in ops or []:
        st = M.run_all(p)
        if kind in ("withdraw", "restore"):
            t = find_person(value, st["teams"] + st["withdrawn"], M.team_key, "team")
            out_now = any(x["id"] == t["id"] for x in st["withdrawn"])
            if kind == "withdraw":
                applied.append(("%s had already withdrawn." if out_now else "%s withdrawn.") % t["name"])
                p = M.withdraw_team(p, t["id"])
            else:
                applied.append(("%s restored." if out_now else "%s had not withdrawn, so there was nothing to restore.") % t["name"])
                p = M.restore_team(p, t["id"])
            continue
        if kind in ("leaves", "arrives"):
            name, mins = _split_time(value, "--" + kind)
        else:
            name, mins = value, None
        j = find_person(name, st["judges"], M.person_key, "judge")
        if kind == "absent":
            p = M.set_judge_change(p, j["id"], {"absent": True})
            applied.append("%s cannot come." % j["name"])
        elif kind == "clear":
            p = M.set_judge_change(p, j["id"], None)
            applied.append("%s: changes cleared." % j["name"])
        else:
            c = dict(_current_change(p, j["id"]))
            c["until" if kind == "leaves" else "from"] = mins
            p = M.set_judge_change(p, j["id"], {"from": c.get("from"), "until": c.get("until")})
            applied.append("%s %s %s." % (j["name"], "leaves at" if kind == "leaves" else "arrives at", M.fmt_clock(mins)))
    result = M.repair_draw(p)
    # model.repair_draw hands back the project's own draw when it could not repair (no draw, no teams, too few slots)
    repaired = result.get("draw") is not p.get("draw")
    if repaired:
        p = dict(p, draw=result["draw"])
    st = M.run_all(p)
    names = {j["id"]: j["name"] for j in st["judges"]}
    names.update({t["id"]: t["name"] for t in st["teams"] + st["withdrawn"]})
    # one row per person to tell
    people, order = {}, []
    for t in result["tell"]:
        k = (t["kind"], t["id"])
        if k not in people:
            people[k] = dict(t)
            order.append(k)
        else:
            people[k]["message"] += "\n\n" + t["message"]
    messages = [people[k] for k in order]
    written = []
    if out and repaired:
        stamp = stamp or utc_stamp()
        f = st["format"]
        written.append(write_text(os.path.join(out, "project.json"), M.save_project(p)))
        written.append(write_text(os.path.join(out, "messages.csv"), M.to_csv([["Name", "Email", "Message"]] + [[m["name"], m["email"], m["message"]] for m in messages])))
        written.append(write_text(os.path.join(out, "order-of-play.csv"), M.order_of_play_csv(st)))
        judges_hit = set(m["id"] for m in messages if m["kind"] == "judge")
        for c in result["changes"]:
            judges_hit.update(x for x in (c["from"], c["to"]) if x)
        teams_hit = set(m["id"] for m in messages if m["kind"] == "team")
        ics_opts = {"name": f["eventName"], "stamp": stamp}
        for kind, people_list, hit, itinerary, events in (("judges", st["judges"], judges_hit, M.judge_itinerary, M.events_for_judge),
                                                          ("teams", st["teams"], teams_hit, M.team_itinerary, M.events_for_team)):
            slugs = slugs_for(people_list)
            for x in people_list:
                if x["id"] not in hit:
                    continue
                base = os.path.join(out, kind, slugs[x["id"]])
                written.append(write_text(base + ".txt", itinerary(st, x["id"]) + "\n"))
                if f["date"]:
                    written.append(write_text(base + ".ics", M.make_ics(events(st, x["id"]), ics_opts)))
    return {"state": st, "project": p, "applied": applied, "repair": result, "repaired": repaired, "messages": messages, "names": names,
            "problems": result["problems"], "written": written, "exit_code": 1 if result["problems"] else 0}


# ----------------------------------------------------------------------
# collect
# ----------------------------------------------------------------------
def _kept_index(entries, idxs):
    # the entry the model keeps when one judge sends several sheets for a team (checkScores)
    cur = idxs[0]
    for i in idxs[1:]:
        e, c = entries[i], entries[cur]
        newer = (e["stamp"] >= c["stamp"]) if (e["stamp"] is not None and c["stamp"] is not None) else True
        if newer:
            cur = i
    return cur


def collect(folder, project, out=None, chase=None, save_project=None):
    """Read a folder of score sheets in any layouts and merge them into one file the app reads."""
    p = load_project_file(project)
    st = M.run_all(p)
    if not os.path.isdir(folder):
        raise JobError("There is no folder called %s." % folder)
    files = sheet_files([folder])
    if not files:
        raise JobError("There are no .csv, .tsv or .txt files in %s." % folder)
    ctx = {"teams": st["teams"], "judges": st["judges"], "rubric": st["format"]["rubric"]}
    per_file, entries, sources = [], [], []
    for path in files:
        name = os.path.basename(path)
        try:
            text = read_text(path)
        except JobError as e:
            per_file.append({"file": name, "layout": "none", "sheets": 0, "issues": [{"level": "error", "message": str(e)}]})
            continue
        r = M.import_scores(text, ctx)
        per_file.append({"file": name, "layout": r["layout"], "sheets": len(r["entries"]), "issues": r["issues"]})
        for e in r["entries"]:
            entries.append(e)
            sources.append(name)
    jn = {j["id"]: j["name"] for j in st["judges"]}
    tn = {t["id"]: t["name"] for t in st["teams"]}
    groups = {}
    for i, e in enumerate(entries):
        groups.setdefault((e["judgeId"], e["teamId"], e["round"]), []).append(i)
    kept = {k: _kept_index(entries, idxs) for k, idxs in groups.items()}
    duplicates = []
    for k, idxs in groups.items():
        in_files = []
        for i in idxs:
            if sources[i] not in in_files:
                in_files.append(sources[i])
        if len(in_files) > 1:
            duplicates.append({"judge": jn[k[0]], "team": tn[k[1]], "round": k[2], "files": in_files, "kept": sources[kept[k]]})
    # Rows in reading order, except that the sheet the model would keep goes last in its group,
    # so the app (which keeps the last of several sheets) keeps the same one.
    order = []
    for i, e in enumerate(entries):
        k = (e["judgeId"], e["teamId"], e["round"])
        idxs = groups[k]
        if len(idxs) > 1 and i == kept[k] and i != idxs[-1]:
            continue
        order.append(i)
        if len(idxs) > 1 and i == idxs[-1] and kept[k] != i:
            order.append(kept[k])
    rubric = st["format"]["rubric"]
    max_total = 0
    for c in rubric:
        max_total += c["max"]
    rows = [["Judge", "Team", "Round"] + [c["name"] for c in rubric] + ["Total", "Out of", "Comments", "Source file"]]
    for i in order:
        e = entries[i]
        out_of = e.get("outOf")
        total = e["total"]
        if total is None:
            total_cell = ""
        elif out_of and out_of != max_total:
            # written as a fraction so the app reads it on its own scale
            total_cell = M.js_str(total) + "/" + M.js_str(out_of)
        else:
            total_cell = total
        rows.append([jn[e["judgeId"]], tn[e["teamId"]], "Final" if e["round"] == "final" else "Heats"]
                    + [e["scores"].get(c["id"], "") if e["scores"].get(c["id"]) is not None else "" for c in rubric]
                    + [total_cell, out_of if out_of else "", e["comment"], sources[i]])
    merged = M.to_csv(rows)
    merged_name = os.path.basename(out) if out else "merged-scores.csv"
    p2 = copy.deepcopy(p)
    p2["sources"]["scores"] = [{"name": merged_name, "text": merged}]
    st2 = M.run_all(p2)
    emails = {j["id"]: j["email"] for j in st2["judges"]}
    chase_rows = []
    for m in st2["missing"]:
        chase_rows.append({"judge": jn.get(m["judgeId"], m["judgeId"]), "email": emails.get(m["judgeId"], ""), "team": tn.get(m["teamId"], m["teamId"]),
                           "round": "Heats", "room": m["info"].get("room", ""), "time": M.fmt_clock(m["info"].get("start"))})
    final = st2.get("final")
    for m in st2.get("finalMissing") or []:
        k = final["order"].index(m["teamId"]) if final and m["teamId"] in final["order"] else -1
        chase_rows.append({"judge": jn.get(m["judgeId"], m["judgeId"]), "email": emails.get(m["judgeId"], ""), "team": tn.get(m["teamId"], m["teamId"]),
                           "round": "Final", "room": m["info"].get("room", ""), "time": M.fmt_clock(final["timing"]["slots"][k]["start"]) if k >= 0 else ""})
    chase_csv = M.to_csv([["Judge", "Email", "Team", "Round", "Room", "Time"]] + [[c["judge"], c["email"], c["team"], c["round"], c["room"], c["time"]] for c in chase_rows])
    written = []
    if out:
        written.append(write_text(out, merged))
    if chase:
        written.append(write_text(chase, chase_csv))
    if save_project:
        written.append(write_text(save_project, M.save_project(p2)))
    return {"files": per_file, "duplicates": duplicates, "merged": merged, "sheets": len(entries), "chase": chase_rows, "chase_csv": chase_csv,
            "state": st2, "project": p2, "written": written}


# ----------------------------------------------------------------------
# results and feedback
# ----------------------------------------------------------------------
def _with_chance_column(csv_text, ranked, counts, runs, heading):
    """The app's results CSV with a chance column (whole percentages) after its decision column."""
    rows = M.parse_delimited(csv_text)["rows"]
    at = 10  # Place, Team, Room, Judges, four scores, noise, then "Goes through" or "Result"
    out = [rows[0][:at] + [heading] + rows[0][at:]]
    for row, t in zip(rows[1:], ranked):
        out.append(row[:at] + [M.js_round(counts[t["teamId"]] / runs * 100)] + row[at:])
    return M.to_csv(out)


def results(project, method=None, csv=None, markdown=None, html=None, runs=200, scores=None):
    """Standings, the decision in words, judge tendencies, sheets to check and the final.
    runs: how many times to re-run the judging for the chances (0 skips them).
    scores: a sheet or folder of sheets to use instead of the project's own."""
    p, _ = build_project(project, scores=scores)
    if method:
        if method not in M.METHODS:
            raise JobError("--method must be one of: %s." % ", ".join(M.METHODS))
        p["format"]["method"] = method
    if runs is None or runs < 0:
        raise JobError("--runs must be 0 or more.")
    st = M.run_all(p)
    f = st["format"]
    chances = final_chances = None
    has_final = bool(st.get("finalResults") and st["finalResults"]["n"])
    if runs and st["heatResults"]["n"]:
        # as the app does: seed 1, and the final decided as "one winner"
        ctx = {"teams": st["teams"], "judges": st["judges"], "shrink": f["shrink"], "method": f["method"], "advance": f["advance"], "roomOf": st["roomOf"]}
        chances = M.advance_chances(st["heatResults"], ctx, runs, 1)
        if has_final:
            final_chances = M.advance_chances(st["finalResults"], dict(ctx, advance={"mode": "overall", "count": 1, "perRoom": 0}), runs, 1)
    doc = R.results_document(st, chances, final_chances)
    written = []
    if csv:
        heats_csv = M.results_csv(st, "heats")
        if chances:
            heats_csv = _with_chance_column(heats_csv, M.rank_by(st["heatResults"], f["method"], f["tieBreak"]), chances["through"], runs, "Chance through (%)")
        written.append(write_text(csv, heats_csv))
        if has_final:
            final_csv = M.results_csv(st, "final")
            if final_chances:
                final_csv = _with_chance_column(final_csv, M.rank_by(st["finalResults"], f["method"], f["tieBreak"]), final_chances["first"], runs, "Chance of winning (%)")
            stem, ext = os.path.splitext(csv)
            written.append(write_text(stem + "-final" + (ext or ".csv"), final_csv))
    if markdown:
        written.append(write_text(markdown, R.results_markdown(doc)))
    if html:
        written.append(write_text(html, R.results_html(doc)))
    return {"state": st, "doc": doc, "written": written, "chances": chances, "finalChances": final_chances}


def feedback(project, out, named=False, scores=None):
    """One printable page per team, an index and a mail-merge file."""
    p, _ = build_project(project, scores=scores)
    if named:
        p["format"]["anonymiseJudges"] = False
    st = M.run_all(p)
    slugs = slugs_for(st["teams"])
    pages = []
    for t in st["teams"]:
        fb = M.feedback_for(st, t["id"])
        path = os.path.join(out, slugs[t["id"]] + ".html")
        write_text(path, R.feedback_page(st, fb))
        pages.append({"teamId": t["id"], "name": t["name"], "file": slugs[t["id"]] + ".html", "path": path,
                      "place": fb["place"] if fb and fb.get("scored") else None, "scored": bool(fb and fb.get("scored"))})
    index = write_text(os.path.join(out, "index.html"), R.feedback_index(st, pages))
    csv_path = write_text(os.path.join(out, "feedback.csv"), M.mail_merge(st, "feedback"))
    return {"state": st, "pages": pages, "index": index, "csv": csv_path, "named": not st["format"]["anonymiseJudges"]}


# ----------------------------------------------------------------------
# series: several rounds together
# ----------------------------------------------------------------------
def plain_round_averages(projects):
    """For comparison with model.series_results: each team's plain average in each round
    (the same heat sheets the series uses, with no allowance for judges or for how hard
    the round was), and the average of those round averages, best first."""
    teams = {}
    order = []
    for r, p in enumerate(projects):
        st = M.run_all(p)
        names = {t["id"]: t["name"] for t in st["teams"]}
        for x in st.get("scored") or []:
            if M.js_truthy(x.get("excluded")) or x["round"] != "heats":
                continue
            key = M.team_key(names[x["teamId"]])
            if key not in teams:
                teams[key] = {"key": key, "name": names[x["teamId"]], "sums": {}, "counts": {}}
                order.append(key)
            t = teams[key]
            t["name"] = names[x["teamId"]]
            t["sums"][r] = t["sums"].get(r, 0) + x["pct"]
            t["counts"][r] = t["counts"].get(r, 0) + 1
    out = []
    for key in order:
        t = teams[key]
        by_round = [t["sums"][r] / t["counts"][r] if r in t["counts"] else None for r in range(len(projects))]
        played = [v for v in by_round if v is not None]
        total = 0
        for v in played:
            total += v
        out.append({"key": key, "name": t["name"], "byRound": by_round, "roundsPlayed": len(played), "average": total / len(played)})

    def best_first(p_, q):
        d = q["average"] - p_["average"]
        if abs(d) > 1e-9:
            return -1 if d < 0 else 1
        return -1 if p_["name"] < q["name"] else (1 if p_["name"] > q["name"] else 0)
    return sorted(out, key=functools.cmp_to_key(best_first))


def series(rounds, top=4, shrink=2.0, csv=None, markdown=None, html=None):
    """Rank teams across several rounds, allowing for each judge's tendency and for how
    hard each round was, as the app's Across rounds panel does."""
    if not rounds:
        raise JobError("Give at least one round: a project file saved by the app for each.")
    if top is None or top < 1:
        raise JobError("--top must be 1 or more.")
    if shrink is None or not shrink >= 0:
        raise JobError("--shrink must be 0 or more.")
    projects = [load_project_file(path) for path in rounds]
    sr = M.series_results(projects, {"top": top, "shrink": shrink})
    plain = plain_round_averages(projects)
    doc = R.series_document(sr, plain, top, shrink, [os.path.basename(path) for path in rounds])
    written = []
    if csv:
        written.append(write_text(csv, M.series_csv(sr)))
    if markdown:
        written.append(write_text(markdown, R.series_markdown(doc)))
    if html:
        written.append(write_text(html, R.series_html(doc)))
    return {"series": sr, "plain": plain, "doc": doc, "written": written}


# ----------------------------------------------------------------------
# stress
# ----------------------------------------------------------------------
def stress(project, runs=300, spread=4.0, noise=6.0, strength_sd=8.0, seed=1, csv=None):
    """Test the draw's design with invented competitions."""
    p = load_project_file(project)
    st = M.run_all(p)
    if not st["schedule"]:
        raise JobError("The project has no usable draw yet. Make one first (the draw command, or The draw in the app).")
    if runs < 1:
        raise JobError("--runs must be 1 or more.")
    result = S.run(st, runs=runs, spread=spread, noise=noise, strength_sd=strength_sd, seed=seed)
    if csv:
        result["written"] = [write_text(csv, S.to_csv(result))]
    return result
