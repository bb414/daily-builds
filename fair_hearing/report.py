"""Plain text, Markdown and HTML for the companion's reports.

Everything here only presents numbers that fair_hearing.model has worked out.
HTML pages are self-contained and printable: inline CSS in the app's
risograph colours, system fonts, inline SVG, and no external requests.
"""

import html as _html
import textwrap

from . import model as M

LEVEL_LABEL = {"error": "Fix", "warn": "Check", "info": "Note", "ok": "OK"}
MINUS = "\u2212"
WIDTH = 92


def signed(x):
    digits = M.fmt1(abs(x))
    if digits == "0.0":
        return "0.0"  # not "\u22120.0" for a tiny negative
    return ("+" if x >= 0 else MINUS) + digits


def wrap(text, indent="", width=WIDTH):
    return "\n".join(textwrap.fill(p, width=width, initial_indent=indent, subsequent_indent=indent) if p else "" for p in text.split("\n"))


def text_table(headers, rows, right=()):
    cells = [[str(h) for h in headers]] + [["" if c is None else str(c) for c in r] for r in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(headers))]

    def line(r):
        return "  ".join((r[i].rjust(widths[i]) if i in right else r[i].ljust(widths[i])) for i in range(len(r))).rstrip()
    return "\n".join([line(cells[0]), "  ".join("-" * w for w in widths)] + [line(r) for r in cells[1:]])


def md_cell(v):
    return ("" if v is None else str(v)).replace("|", "\\|").replace("\n", " ")


def md_table(headers, rows, right=()):
    out = ["| " + " | ".join(md_cell(h) for h in headers) + " |",
           "|" + "|".join(("---:" if i in right else "---") for i in range(len(headers))) + "|"]
    out += ["| " + " | ".join(md_cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def method_phrase(m):
    """A method's name for the middle of a sentence (keeps Borda capitalised)."""
    name = M.METHODS.get(m, m)
    return name[:1].lower() + name[1:]


def esc(v):
    return _html.escape("" if v is None else str(v), quote=True)


# ----------------------------------------------------------------------
# HTML page shell
# ----------------------------------------------------------------------
CSS = """
:root { --paper: #f4efe4; --paper-2: #ebe3d1; --card: #fbf8f1; --ink: #1d1b33; --ink-2: #47445e; --muted: #6a6680;
  --blue: #2f4cd6; --blue-soft: #dfe4fb; --pink: #ff4f9e; --pink-ink: #c8105a; --pink-soft: #ffe0ee; --yellow: #ffd23f; --yellow-soft: #fff1bf;
  --green: #0a8f66; --green-soft: #d8f1e6;
  --text: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --display: "Arial Black", "Helvetica Neue", system-ui, sans-serif;
  --mono: ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; }
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--paper); color: var(--ink); font: 400 16px/1.55 var(--text); }
main { max-width: 980px; margin: 0 auto; padding: 28px 20px 48px; }
.masthead { border-bottom: 4px solid var(--ink); padding-bottom: 14px; margin-bottom: 8px; position: relative; }
.masthead::after { content: ""; position: absolute; left: 0; right: 0; bottom: -10px; height: 4px; background: var(--pink); }
.kicker { font: 600 .78rem/1.3 var(--mono); text-transform: uppercase; letter-spacing: .08em; color: var(--pink-ink); margin: 0 0 6px; }
h1 { font: 900 clamp(1.8rem, 4.2vw, 2.7rem)/1.05 var(--display); letter-spacing: -.01em; margin: 0 0 6px; }
h2 { font: 900 1.25rem/1.15 var(--display); margin: 0 0 12px; }
h3 { font-size: 1rem; margin: 16px 0 6px; }
p { margin: 0 0 .7em; }
.lede { font-size: 1.08rem; color: var(--ink-2); }
section { background: var(--card); border: 2px solid var(--ink); border-radius: 8px; box-shadow: 5px 5px 0 var(--blue); padding: 18px 20px; margin: 26px 0; }
section.pink { box-shadow: 5px 5px 0 var(--pink); }
section.yellow { box-shadow: 5px 5px 0 var(--yellow); }
table { border-collapse: collapse; width: 100%; font-variant-numeric: tabular-nums; }
th, td { padding: 6px 8px; border-bottom: 1px solid var(--paper-2); text-align: left; vertical-align: top; }
th { font: 600 .72rem/1.2 var(--mono); text-transform: uppercase; letter-spacing: .05em; color: var(--muted); border-bottom: 2px solid var(--ink); }
.num { text-align: right; white-space: nowrap; }
tr.through td { background: var(--yellow-soft); }
tr.cut td { border-bottom: 3px solid var(--pink); }
.explain { background: var(--paper); border-left: 4px solid var(--blue); border-radius: 0 6px 6px 0; padding: 10px 14px; }
.tag { display: inline-block; padding: 1px 9px; border-radius: 999px; font: 600 .72rem/1.6 var(--mono); text-transform: uppercase; letter-spacing: .04em;
  background: var(--blue); color: #fff; white-space: nowrap; }
.tag.pink { background: var(--pink); color: var(--ink); }
.tag.yellow { background: var(--yellow); color: var(--ink); }
.tag.green { background: var(--green); color: #fff; }
ul.plain { padding-left: 1.2em; margin: 0 0 .6em; }
ul.plain li { margin: .25em 0; }
.muted { color: var(--muted); }
.mono { font-family: var(--mono); }
.chart { width: 100%; height: auto; display: block; }
.bar { position: relative; height: 14px; background: var(--paper-2); border-radius: 7px; min-width: 120px; }
.bar .mine { position: absolute; left: 0; top: 0; bottom: 0; background: var(--blue); border-radius: 7px; }
.bar .median { position: absolute; top: -3px; bottom: -3px; width: 3px; margin-left: -1px; background: var(--pink); }
blockquote { margin: 10px 0; padding: 10px 14px; background: var(--paper); border-left: 4px solid var(--pink); border-radius: 0 6px 6px 0; }
blockquote cite { display: block; font: 600 .72rem/1.4 var(--mono); text-transform: uppercase; letter-spacing: .05em; color: var(--muted); font-style: normal; margin-bottom: 2px; }
a { color: var(--blue); }
footer { margin-top: 30px; color: var(--muted); font-size: .85rem; }
@media print {
  * { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
  @page { margin: 14mm; }
  body { background: #fff; font-size: 11pt; }
  main { max-width: none; padding: 0; }
  section { box-shadow: none; border-width: 1px; break-inside: avoid; page-break-inside: avoid; margin: 14px 0; }
  .masthead::after { display: none; }
  a { color: inherit; text-decoration: none; }
  tr { break-inside: avoid; }
}
"""


def page(title, body, kicker=""):
    return ("<!doctype html>\n<html lang=\"en-GB\">\n<head>\n<meta charset=\"utf-8\">\n"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n"
            "<title>%s</title>\n<style>%s</style>\n</head>\n<body>\n<main>\n"
            "<header class=\"masthead\">%s<h1>%s</h1></header>\n%s\n"
            "<footer>Made with the Fair hearing companion.</footer>\n</main>\n</body>\n</html>\n"
            % (esc(title), CSS, ("<p class=\"kicker\">%s</p>" % esc(kicker)) if kicker else "", esc(title), body))


def html_table(headers, rows, right=(), row_classes=None):
    head = "".join("<th%s>%s</th>" % (" class=\"num\"" if i in right else "", esc(h)) for i, h in enumerate(headers))
    body = []
    for n, r in enumerate(rows):
        cls = (row_classes or {}).get(n)
        cells = "".join("<td%s>%s</td>" % (" class=\"num\"" if i in right else "", c if isinstance(c, Raw) else esc(c)) for i, c in enumerate(r))
        body.append("<tr%s>%s</tr>" % (" class=\"%s\"" % cls if cls else "", cells))
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, "".join(body))


class Raw(str):
    """Markup that html_table should not escape."""


# ----------------------------------------------------------------------
# check, draw, collect: terminal text
# ----------------------------------------------------------------------
def issues_text(issues, indent="  "):
    if not issues:
        return indent + "Nothing to report."
    return "\n".join(textwrap.fill(i["message"], width=WIDTH, initial_indent=indent + "%-6s" % LEVEL_LABEL.get(i["level"], i["level"]),
                                   subsequent_indent=indent + " " * 6) for i in issues)


def check_text(result):
    out = []
    for g in result["groups"]:
        out.append(g["file"])
        out.append(issues_text(g["issues"]))
        out.append("")
    out.append("Conflicts of interest found")
    if result["conflicts"]:
        for c in result["conflicts"]:
            out.append(textwrap.fill("%s and %s: %s%s" % (c["judge"], c["team"], "; ".join(c["reasons"]), " (dismissed)" if c["dismissed"] else ""),
                                     width=WIDTH, initial_indent="  ", subsequent_indent="      "))
    else:
        out.append("  None.")
    out.append("")
    out.append(result["summary"])
    return "\n".join(out)


def order_of_play_rows(state):
    jn = {j["id"]: j["name"] for j in state["judges"]}
    tn = {t["id"]: t["name"] for t in state["teams"]}
    rows = []
    sched = state.get("schedule")
    if not sched:
        return rows
    for r in sched["rows"]:
        if r["teamId"]:
            rows.append([M.fmt_clock(r["start"]), r["room"], tn[r["teamId"]], ", ".join(jn[j] for j in r["panel"])])
    for b in sched["timing"]["breaks"]:
        rows.append([M.fmt_clock(b["start"]), "", b["label"] + " (to " + M.fmt_clock(b["end"]) + ")", ""])
    rows.sort(key=lambda r: r[0])
    return rows


def draw_text(result):
    st = result["state"]
    f = st["format"]
    tried = result["tried"]
    out = ["%s%s" % (f["eventName"], (", " + M.long_date(f["date"])) if f["date"] else "")]
    if result.get("kept"):
        out.append(wrap("Kept the draw saved in the project (seed %s, penalty %s), so these files match what people may already have. Add --redraw to make a new one."
                        % (result["draw"].get("seed"), "{:,}".format(result["draw"].get("penalty") or 0))))
    elif len(tried) == 1:
        out.append("Seed %d, penalty %s." % (result["draw"]["seed"], "{:,}".format(result["draw"]["penalty"])))
    else:
        sp = result["spread"]
        if sp["lowest"] == sp["highest"]:
            out.append(wrap("Tried seeds %d to %d: every one gave a penalty of %s, so the project keeps the first, seed %d."
                            % (tried[0]["seed"], tried[-1]["seed"], "{:,}".format(sp["lowest"]), result["draw"]["seed"])))
        else:
            out.append(wrap("Tried seeds %d to %d: penalties from %s to %s (median %s). Seed %d had the lowest, so the project uses it."
                            % (tried[0]["seed"], tried[-1]["seed"], "{:,}".format(sp["lowest"]), "{:,}".format(sp["highest"]), "{:,}".format(sp["median"]), result["draw"]["seed"])))
    out.append("")
    out.append("The draw")
    out.append(issues_text(st["drawInfo"]["problems"]))
    out.append("")
    out.append("Order of play")
    out.append(text_table(["Time", "Room", "Team", "Panel"], order_of_play_rows(st)))
    if f["final"]["enabled"]:
        end = st["schedule"]["timing"]["end"]
        out.append("")
        out.append("Final in %s from %s, once the heats results are in." % (f["final"]["room"], M.fmt_clock(end + f["final"]["gap"])))
    for w in result["warnings"]:
        out.append("")
        out.append(wrap(w))
    if result["written"]:
        out.append("")
        out.append("Wrote %s." % M.plural(len(result["written"]), "file"))
    return "\n".join(out)


def repair_text(result):
    r, names = result["repair"], result["names"]
    out = ["Changes on the day"]
    out += ["  " + a for a in result["applied"]] or ["  None given: checking the draw as it stands."]
    if not result["repaired"]:
        out += ["", "Problems"] + [wrap(x, "  ") for x in r["problems"]]
        return "\n".join(out)
    given = [c for c in r["changes"] if c["to"]]
    emptied = [c for c in r["changes"] if not c["to"] and c["why"] != M.NO_TEAMS_WHY]
    stood_down = {}
    for c in r["changes"]:
        if not c["to"] and c["why"] == M.NO_TEAMS_WHY:
            stood_down.setdefault((c["room"], c["start"], c["end"]), []).append(names.get(c["from"], c["from"]))
    out += ["", "Seats given"]
    out += [wrap("%s, %s to %s: %s%s." % (c["room"], M.fmt_clock(c["start"]), M.fmt_clock(c["end"]), names.get(c["to"], c["to"]),
                                          (" in place of %s (%s)" % (names.get(c["from"], c["from"]), c["why"] or "moved")) if c["from"] else " (a seat that was empty)"), "  ")
            for c in given] or ["  None."]
    out += ["", "Seats left empty"]
    out += [wrap("%s, %s to %s: %s %s, and nobody free could take the seat." % (c["room"], M.fmt_clock(c["start"]), M.fmt_clock(c["end"]),
                                                                              names.get(c["from"], c["from"]), c["why"] or "has gone"), "  ")
            for c in emptied] or ["  None."]
    if stood_down:
        out += ["", "Panels stood down (no teams left to hear)"]
        out += [wrap("%s, %s to %s: %s no longer needed." % (room, M.fmt_clock(start), M.fmt_clock(end), M.list_text(who) + (" is" if len(who) == 1 else " are")), "  ")
                for (room, start, end), who in stood_down.items()]
    out += ["", "Teams moved"]
    out += ["  %s now presents in %s at %s." % (names.get(m["teamId"], m["teamId"]), m["room"], M.fmt_clock(m["start"])) for m in r["moves"]] or ["  None."]
    out += ["", "Messages to send"]
    for m in result["messages"]:
        out.append("  To %s%s:" % (m["name"], (" <%s>" % m["email"]) if m["email"] else " (no email address)"))
        for para in m["message"].split("\n\n"):
            out.append(wrap(para, "    "))
    if not result["messages"]:
        out.append("  Nobody needs telling.")
    out += ["", "Problems remaining"]
    out += [wrap(x, "  ") for x in r["problems"]] or ["  None: no judge hears a team they have a conflict with, nobody is double-booked and everyone is inside their times."]
    if result["written"]:
        out += ["", "Wrote %s." % M.plural(len(result["written"]), "file")]
    return "\n".join(out)


def collect_text(result):
    out = ["Score sheets read"]
    out.append(text_table(["File", "Layout", "Sheets", "To fix", "To check"],
                          [[x["file"], x["layout"], x["sheets"], sum(1 for i in x["issues"] if i["level"] == "error"),
                            sum(1 for i in x["issues"] if i["level"] == "warn")] for x in result["files"]], right=(2, 3, 4)))
    for x in result["files"]:
        if x["issues"]:
            out.append("")
            out.append(x["file"])
            out.append(issues_text(x["issues"]))
    out.append("")
    if result["duplicates"]:
        out.append("The same judge and team in more than one file")
        for d in result["duplicates"]:
            out.append(wrap("%s for %s (%s): in %s. The app keeps the sheet from %s." % (d["judge"], d["team"], d["round"], M.list_text(d["files"]), d["kept"]), "  "))
    else:
        out.append("No judge and team appear in more than one file.")
    out.append("")
    out.append(chase_text(result["chase"]))
    out.append("")
    out.append("Merged %s from %s." % (M.plural(result["sheets"], "sheet"), M.plural(len(result["files"]), "file")))
    return "\n".join(out)


def chase_text(chase):
    if not chase:
        return "Chase list: every sheet the draw expects has come in."
    return "Chase list: %s still to come in\n" % M.plural(len(chase), "sheet") + text_table(
        ["Judge", "Email", "Team", "Round", "Room", "Time"], [[c["judge"], c["email"], c["team"], c["round"], c["room"], c["time"]] for c in chase])


# ----------------------------------------------------------------------
# results
# ----------------------------------------------------------------------
def _settled_by(cc, state, names):
    f = state["format"]
    if cc["resolvedBy"] == "tieBreak":
        crit = next((c["name"] for c in f["rubric"] if c["id"] == f["tieBreak"]), f["tieBreak"])
        how = "the tie-break criterion (%s)" % crit
    elif cc["resolvedBy"] == "raw":
        how = "the plain average"
    else:
        how = "the order of the team names, because nothing else separated them; a run-off would be fairer"
    return "%s and %s are tied, and the tie was settled by %s: %s goes through." % (names[cc["inId"]], names[cc["outId"]], how, names[cc["inId"]])


def _pct(n, runs):
    return "%d%%" % M.js_round(n / runs * 100)


def how_sure(dec, ranked, chances, names):
    """The app's "How sure" sentence, from model.advance_chances."""
    ch, runs = chances["through"], chances["runs"]
    last_in = sorted(dec["through"], key=lambda t: ch[t])[0] if dec["through"] else None
    out = [t for t in ranked if t["teamId"] not in dec["through"]]
    best_out = sorted(out, key=lambda t: -ch[t["teamId"]])[0] if out else None
    if not last_in or not best_out:
        return ""
    solid = [t for t in dec["through"] if ch[t] / runs >= 0.9]
    return ("How sure: if the same judges marked again, with their usual tendencies and the disagreement seen today, "
            + ((M.list_text([names[t] for t in solid]) + " would go through in at least 9 runs out of 10, but ") if solid else "")
            + names[last_in] + " only " + _pct(ch[last_in], runs) + " of the time, and " + best_out["name"] + " " + _pct(ch[best_out["teamId"]], runs) + ". "
            + ("Treat that place as open." if ch[last_in] / runs < 0.6 else "The result is fairly settled."))


def results_document(state, chances=None, final_chances=None):
    """Everything the results report says, as plain data. chances and final_chances come from
    model.advance_chances, as in the app (left out when not worked out)."""
    f = state["format"]
    method = f["method"]
    names = {t["id"]: t["name"] for t in state["teams"]}
    jnames = {j["id"]: j["name"] for j in state["judges"]}
    res = state["heatResults"]
    dec = state.get("decision")
    doc = {"event": f["eventName"], "date": M.long_date(f["date"]) if f["date"] else "", "method": method, "methodName": M.METHODS.get(method, method),
           "n": res["n"] if res else 0, "standings": [], "decision": [], "judges": [], "outliers": [], "missing": [], "final": [], "finalNote": "",
           "chances": bool(chances), "finalChances": bool(final_chances), "runs": (chances or final_chances or {}).get("runs", 0)}
    if not res or not res["n"]:
        doc["decision"].append("No heats scores yet, so nobody has gone through.")
    else:
        through = dec["through"] if dec else []
        ranked = M.rank_by(res, method, f["tieBreak"])
        for i, t in enumerate(ranked):
            doc["standings"].append({"place": i + 1, "team": t["name"], "teamId": t["teamId"], "room": state["roomOf"].get(t["teamId"], ""),
                                     "score": t[method] if method in t else t["adjusted"], "fair": t["adjusted"], "raw": t["raw"], "judges": t["n"],
                                     "through": t["teamId"] in through, "reason": dec["reasons"].get(t["teamId"], "") if dec else "",
                                     "chance": M.js_round(chances["through"][t["teamId"]] / chances["runs"] * 100) if chances else None})
        if dec:
            doc["decision"].append("Going through (%s): %s." % (method_phrase(method), M.list_text([names[x] for x in dec["through"]])))
            for cc in dec["closeCalls"]:
                if cc["tied"]:
                    doc["decision"].append(_settled_by(cc, state, names))
                else:
                    unit = "percentile points" if method == "ranks" else "points"
                    doc["decision"].append("Close call: only %s %s separate %s (last through) from %s (first left out), less than the typical judging noise of %s, so the order of those two is not certain."
                                           % (M.fmt1(cc["gap"]), unit, names[cc["inId"]], names[cc["outId"]], M.fmt1(cc["noise"])))
            sure = how_sure(dec, ranked, chances, names) if chances else ""
            if sure:
                doc["decision"].append(sure)
            for d in dec["disputed"]:
                yes = [method_phrase(m) for m in d["under"]]
                no = [method_phrase(m) for m in M.METHODS if m not in d["under"]]
                doc["decision"].append("%s goes through under %s, but not under %s." % (names[d["teamId"]], M.list_text(yes), M.list_text(no)))
            if not dec["closeCalls"] and not dec["disputed"]:
                doc["decision"].append("No close calls: every method sends the same teams through.")
        for j in sorted(res["judges"], key=lambda x: x["severity"]):
            reading = "tougher than the field" if j["hi"] < 0 else ("more generous than the field" if j["lo"] > 0 else "within the normal range")
            doc["judges"].append({"name": j["name"], "judgeId": j["judgeId"], "n": j["n"], "severity": j["severity"], "lo": j["lo"], "hi": j["hi"], "reading": reading})
        for o in res["outliers"]:
            doc["outliers"].append("%s for %s (row %s): %s%%, where the team's other judges and this judge's usual marking suggest %s%% (%s points %s; the limit is %s)."
                                   % (jnames[o["judgeId"]], names[o["teamId"]], M.js_str(o["line"]), M.fmt1(o["pct"]), M.fmt1(o["expected"]), M.fmt1(abs(o["resid"])),
                                      "below" if o["resid"] < 0 else "above", M.fmt1(o["limit"])))
    for m in (state.get("missing") or []) + (state.get("finalMissing") or []):
        when = (" (%s at %s)" % (m["info"].get("room", ""), M.fmt_clock(m["info"]["start"]))) if m["info"].get("start") is not None else (" (%s)" % m["info"].get("room", ""))
        doc["missing"].append("%s has not sent a sheet for %s in the %s%s." % (jnames.get(m["judgeId"], m["judgeId"]), names.get(m["teamId"], m["teamId"]),
                                                                              "final" if m["round"] == "final" else "heats", when))
    fr = state.get("finalResults")
    if fr and fr["n"]:
        for i, t in enumerate(M.rank_by(fr, method, f["tieBreak"])):
            place = "Winners" if i == 0 else M.ordinal(i + 1)[0].upper() + M.ordinal(i + 1)[1:] + " place"
            doc["final"].append({"place": place, "team": t["name"], "fair": t["adjusted"], "raw": t["raw"], "judges": t["n"],
                                 "chance": M.js_round(final_chances["first"][t["teamId"]] / final_chances["runs"] * 100) if final_chances else None})
    elif state.get("final"):
        doc["finalNote"] = "Finalists, in the order they present: %s. No final scores yet." % M.list_text([names[x] for x in state["final"]["order"]])
    return doc


def _standings_rows(doc):
    extra = doc["method"] not in ("adjusted", "raw")
    rows = []
    for s in doc["standings"]:
        r = [s["place"], s["team"], s["room"], M.fmt1(s["fair"]), M.fmt1(s["raw"])]
        if extra:
            r.append(M.fmt1(s["score"]))
        r.append(s["judges"])
        if doc["chances"]:
            r.append("%d%%" % s["chance"])
        r.append("Yes" if s["through"] else "")
        rows.append(r)
    head = ["Place", "Team", "Room", "Fair score", "Plain average"] + ([doc["methodName"]] if extra else []) + ["Judges"] + (["Chance through"] if doc["chances"] else []) + ["Through"]
    right = tuple([0] + list(range(3, len(head) - 1)))
    return head, rows, right


def _judge_rows(doc):
    return [[j["name"], j["n"], signed(j["severity"]), "%s to %s" % (signed(j["lo"]), signed(j["hi"])), j["reading"]] for j in doc["judges"]]


def _final_rows(doc):
    return [[x["place"], x["team"], M.fmt1(x["fair"]), M.fmt1(x["raw"]), x["judges"]] + (["%d%%" % x["chance"]] if doc["finalChances"] else []) for x in doc["final"]]


def _final_head(doc):
    head = ["Place", "Team", "Fair score", "Plain average", "Judges"] + (["Chance of winning"] if doc["finalChances"] else [])
    return head, tuple(range(2, len(head)))


def results_text(doc):
    title = doc["event"] + (", " + doc["date"] if doc["date"] else "")
    out = [title, "Ranked by: " + doc["methodName"], ""]
    if doc["standings"]:
        head, rows, right = _standings_rows(doc)
        out += ["Heats standings", text_table(head, rows, right), ""]
    out.append("The decision")
    out += [wrap(s, "  ") for s in doc["decision"]]
    if doc["judges"]:
        out += ["", "Judge tendencies (points above or below the field, with a 95% range)",
                text_table(["Judge", "Sheets", "Tendency", "Range", "Reading"], _judge_rows(doc), right=(1, 2))]
    out += ["", "Sheets to check"] + ([wrap(s, "  ") for s in doc["outliers"]] or ["  None stand out."])
    out += ["", "Missing sheets"] + ([wrap(s, "  ") for s in doc["missing"]] or ["  None."])
    if doc["final"]:
        out += ["", "The final", text_table(_final_head(doc)[0], _final_rows(doc), right=_final_head(doc)[1])]
    elif doc["finalNote"]:
        out += ["", "The final", wrap(doc["finalNote"], "  ")]
    return "\n".join(out)


def results_markdown(doc):
    title = doc["event"] + " results"
    out = ["# " + title, ""]
    if doc["date"]:
        out += [doc["date"], ""]
    out += ["Ranked by: **%s**" % doc["methodName"], ""]
    if doc["standings"]:
        head, rows, right = _standings_rows(doc)
        out += ["## Heats standings", "", md_table(head, rows, right), ""]
    out += ["## The decision", ""] + ["- " + s for s in doc["decision"]] + [""]
    if doc["judges"]:
        out += ["## Judge tendencies", "", "Points above or below the field, with a 95% range.", "",
                md_table(["Judge", "Sheets", "Tendency", "Range", "Reading"], _judge_rows(doc), right=(1, 2)), ""]
    out += ["## Sheets to check", ""] + (["- " + s for s in doc["outliers"]] or ["None stand out."]) + [""]
    out += ["## Missing sheets", ""] + (["- " + s for s in doc["missing"]] or ["None."]) + [""]
    if doc["final"]:
        out += ["## The final", "", md_table(_final_head(doc)[0], _final_rows(doc), right=_final_head(doc)[1]), ""]
    elif doc["finalNote"]:
        out += ["## The final", "", doc["finalNote"], ""]
    return "\n".join(out)


def judge_chart_svg(judges):
    """A dot-and-range chart of judge tendencies, as inline SVG."""
    if not judges:
        return ""
    row_h, left, right_pad, top, width = 28, 190, 24, 34, 720
    height = top + row_h * len(judges) + 24
    span = max([abs(j["lo"]) for j in judges] + [abs(j["hi"]) for j in judges] + [1.0])
    step = 1 if span <= 4 else 2 if span <= 8 else 5 if span <= 20 else 10
    span = step * (int(span / step) + 1)
    plot_w = width - left - right_pad

    def x(v):
        return left + (v + span) / (2 * span) * plot_w
    parts = ["<svg class=\"chart\" viewBox=\"0 0 %d %d\" role=\"img\" aria-labelledby=\"jt-title jt-desc\">" % (width, height),
             "<title id=\"jt-title\">Judge tendencies</title>",
             "<desc id=\"jt-desc\">Each judge's tendency in points against the field, with a 95%% range. Left of zero is tougher, right of zero more generous.</desc>"]
    tick = -span
    while tick <= span + 1e-9:
        tx = x(tick)
        parts.append("<line x1=\"%.1f\" y1=\"%d\" x2=\"%.1f\" y2=\"%d\" stroke=\"%s\" stroke-width=\"%s\"/>"
                     % (tx, top - 8, tx, height - 20, "#1d1b33" if abs(tick) < 1e-9 else "#ebe3d1", "2" if abs(tick) < 1e-9 else "1"))
        parts.append("<text x=\"%.1f\" y=\"%d\" font-size=\"11\" text-anchor=\"middle\" fill=\"#6a6680\" font-family=\"ui-monospace, Menlo, Consolas, monospace\">%s</text>"
                     % (tx, height - 6, esc(("+" if tick > 0 else MINUS if tick < 0 else "") + M.js_str(abs(tick)))))
        tick += step
    parts.append("<text x=\"%d\" y=\"16\" font-size=\"12\" fill=\"#2f4cd6\" font-family=\"system-ui, sans-serif\">\u2190 tougher</text>" % left)
    parts.append("<text x=\"%d\" y=\"16\" font-size=\"12\" fill=\"#c8105a\" text-anchor=\"end\" font-family=\"system-ui, sans-serif\">more generous \u2192</text>" % (width - right_pad))
    for n, j in enumerate(judges):
        cy = top + n * row_h + row_h / 2
        colour = "#2f4cd6" if j["hi"] < 0 else "#ff4f9e" if j["lo"] > 0 else "#1d1b33"
        parts.append("<text x=\"%d\" y=\"%.1f\" font-size=\"13\" text-anchor=\"end\" dominant-baseline=\"middle\" fill=\"#1d1b33\" font-family=\"system-ui, sans-serif\">%s</text>"
                     % (left - 12, cy, esc(j["name"])))
        parts.append("<line x1=\"%.1f\" y1=\"%.1f\" x2=\"%.1f\" y2=\"%.1f\" stroke=\"%s\" stroke-width=\"4\" stroke-linecap=\"round\" opacity=\"0.45\"/>"
                     % (x(j["lo"]), cy, x(j["hi"]), cy, colour))
        parts.append("<circle cx=\"%.1f\" cy=\"%.1f\" r=\"6\" fill=\"%s\" stroke=\"#1d1b33\" stroke-width=\"1.5\"><title>%s: %s (%s to %s)</title></circle>"
                     % (x(j["severity"]), cy, colour, esc(j["name"]), esc(signed(j["severity"])), esc(signed(j["lo"])), esc(signed(j["hi"]))))
    parts.append("</svg>")
    return "\n".join(parts)


def results_html(doc):
    body = []
    body.append("<p class=\"lede\">Ranked by <strong>%s</strong>%s.</p>" % (esc(method_phrase(doc["method"])), (", from %s" % M.plural(doc["n"], "score sheet")) if doc["n"] else ""))
    if doc["standings"]:
        head, rows, right = _standings_rows(doc)
        rows = [r[:-1] + [Raw("<span class=\"tag yellow\">Through</span>") if r[-1] else ""] for r in rows]
        classes = {i: "through" for i, s in enumerate(doc["standings"]) if s["through"]}
        body.append("<section><h2>Heats standings</h2>%s</section>" % html_table(head, rows, right, classes))
    body.append("<section class=\"pink\"><h2>The decision</h2><ul class=\"plain\">%s</ul></section>" % "".join("<li>%s</li>" % esc(s) for s in doc["decision"]))
    if doc["judges"]:
        body.append("<section><h2>Judge tendencies</h2><p class=\"muted\">Each judge's marking against the field, in points, with a 95%% range. "
                    "The fair score allows for these.</p>%s%s</section>"
                    % (judge_chart_svg(doc["judges"]), html_table(["Judge", "Sheets", "Tendency", "Range", "Reading"], _judge_rows(doc), right=(1, 2))))
    body.append("<section class=\"yellow\"><h2>Sheets to check</h2>%s<h3>Missing sheets</h3>%s</section>"
                % ("<ul class=\"plain\">%s</ul>" % "".join("<li>%s</li>" % esc(s) for s in doc["outliers"]) if doc["outliers"] else "<p>None stand out.</p>",
                   "<ul class=\"plain\">%s</ul>" % "".join("<li>%s</li>" % esc(s) for s in doc["missing"]) if doc["missing"] else "<p>None.</p>"))
    if doc["final"]:
        body.append("<section class=\"pink\"><h2>The final</h2>%s</section>" % html_table(_final_head(doc)[0], _final_rows(doc), right=_final_head(doc)[1]))
    elif doc["finalNote"]:
        body.append("<section class=\"pink\"><h2>The final</h2><p>%s</p></section>" % esc(doc["finalNote"]))
    return page(doc["event"] + " results", "\n".join(body), kicker=doc["date"] or "Results")


# ----------------------------------------------------------------------
# feedback pages
# ----------------------------------------------------------------------
def _number(x):
    return M.fmt1(x) if isinstance(x, float) and not x.is_integer() else M.js_str(x)


def feedback_page(state, fb):
    f = state["format"]
    kicker = f["eventName"] + ((", " + M.long_date(f["date"])) if f["date"] else "")
    team = fb["team"] if fb else None
    if not fb or not fb.get("scored"):
        return page(team["name"] if team else "Feedback", "<section><p>No scores were recorded for this team, so there is no feedback to show.</p></section>", kicker)
    body = []
    summary = "You presented in %s to %s. You placed %s of %s in the heats" % (esc(fb["room"] or "the heats"), M.plural(fb["judges"], "judge"), M.ordinal(fb["place"]), fb["of"])
    if fb["through"]:
        summary += " and went through to the final" + ((", finishing " + M.ordinal(fb["finalPlace"])) if fb["finalPlace"] else "")
    summary += "."
    body.append("<p class=\"lede\">%s</p>" % summary)
    body.append("<p>Your fair score was <strong>%s</strong> out of 100 (plain average of your judges' marks: %s). The fair score allows for judges who mark more toughly or more generously than the field.</p>"
                % (M.fmt1(fb["fair"]), M.fmt1(fb["raw"])))
    rows = []
    for c in fb["criteria"]:
        if c["mine"] is None:
            continue
        mine_w = max(0.0, min(100.0, c["mine"] / c["max"] * 100))
        med_w = max(0.0, min(100.0, (c["median"] or 0) / c["max"] * 100))
        bar = Raw("<div class=\"bar\" role=\"img\" aria-label=\"%s out of %s; median %s\"><div class=\"mine\" style=\"width:%.1f%%\"></div><div class=\"median\" style=\"left:%.1f%%\"></div></div>"
                  % (esc(M.fmt1(c["mine"])), esc(_number(c["max"])), esc(M.fmt1(c["median"])), mine_w, med_w))
        tag = Raw("<span class=\"tag green\">Strength</span>") if c["label"] == "strength" else Raw("<span class=\"tag pink\">To work on</span>") if c["label"] == "to work on" else ""
        rows.append([c["name"], "%s / %s" % (M.fmt1(c["mine"]), _number(c["max"])), M.fmt1(c["median"]), bar, tag])
    body.append("<section><h2>Your marks against the median team</h2><p class=\"muted\">Blue: your average mark on each criterion. Pink line: the median team.</p>%s</section>"
                % html_table(["Criterion", "Yours", "Median", "", ""], rows, right=(1, 2)))
    strengths = [c["name"] for c in fb["criteria"] if c["label"] == "strength"]
    work_on = [c["name"] for c in fb["criteria"] if c["label"] == "to work on"]
    if strengths or work_on:
        parts = []
        if strengths:
            parts.append("<h3>Strengths</h3><ul class=\"plain\">%s</ul>" % "".join("<li>%s</li>" % esc(s) for s in strengths))
        if work_on:
            parts.append("<h3>What to work on</h3><ul class=\"plain\">%s</ul>" % "".join("<li>%s</li>" % esc(s) for s in work_on))
        body.append("<section class=\"yellow\"><h2>Strengths and what to work on</h2>%s</section>" % "".join(parts))
    else:
        body.append("<section class=\"yellow\"><h2>Strengths and what to work on</h2><p>Nothing stood out either way: your marks were close to the median team's on every criterion.</p></section>")
    if fb["comments"]:
        body.append("<section class=\"pink\"><h2>What your judges wrote</h2>%s</section>"
                    % "".join("<blockquote><cite>%s</cite>%s</blockquote>" % (esc(c["who"]), esc(c["text"])) for c in fb["comments"]))
    return page(team["name"], "\n".join(body), kicker)


def feedback_index(state, pages):
    f = state["format"]
    kicker = f["eventName"] + ((", " + M.long_date(f["date"])) if f["date"] else "")
    rows = []
    for p in sorted(pages, key=lambda x: (x["place"] is None, x["place"] or 0, x["name"])):
        rows.append([p["place"] if p["place"] else "", Raw("<a href=\"%s\">%s</a>" % (esc(p["file"]), esc(p["name"])))])
    body = "<section><p>One page per team: print each one, or save it as a PDF to send.</p>%s</section>" % html_table(["Heats place", "Team"], rows, right=(0,))
    return page("Feedback for every team", body, kicker)


# ----------------------------------------------------------------------
# series: several rounds together
# ----------------------------------------------------------------------
DASH = "\u2013"  # a round the team missed, as in the app
PLUS_MINUS = "\u00b1"


def _reading(lo, hi):
    return "tougher than the field" if hi < 0 else ("more generous than the field" if lo > 0 else "within the normal range")


def series_cut_sentence(cut):
    """The app's sentence about the last place in the top, word for word."""
    if cut["close"]:
        return ("Too close to call for the last place: %s is %s points ahead of %s across the series, within the %s points of judging noise. "
                "A deciding round, or the judges\u2019 view, should settle it." % (cut["inName"], M.fmt1(cut["gap"]), cut["outName"], M.fmt1(cut["noise"])))
    return "The top %s are clear: %s is %s points ahead of %s, more than the %s points of judging noise." % (
        M.js_str(cut["top"]), cut["inName"], M.fmt1(cut["gap"]), cut["outName"], M.fmt1(cut["noise"]))


def series_document(sr, plain, top, shrink, files=None):
    """Everything the series report says, as plain data. sr comes from model.series_results
    and plain from jobs.plain_round_averages."""
    files = files or []
    marked = [r for r in sr["rounds"] if r.get("difficulty") is not None]  # left out when nothing is marked
    hardest_first = sorted(marked, key=lambda r: -r["difficulty"])  # as the app sorts them
    easiest = hardest_first[-1] if hardest_first else None
    doc = {"title": "Series results", "top": top, "shrink": shrink, "n": sr["n"], "sigma": sr["sigma"], "rounds": [], "hardest": "",
           "standings": [], "cut": "", "plain": [], "plainNote": "", "judges": [], "problems": list(sr["problems"]), "linkNote": ""}
    doc["kicker"] = "Across %s" % M.plural(len(sr["rounds"]), "round")
    doc["lede"] = ("%s and %s. Each team's strength across the rounds allows for each judge's tendency and for how hard each round was; "
                   "the top %s are selected." % (M.plural(len(sr["rounds"]), "round"), M.plural(sr["n"], "heat score sheet"), M.js_str(top)))
    if sr["n"]:
        doc["lede"] += " Typical judging noise on one sheet: %s points." % M.fmt1(sr["sigma"])
    for r in sr["rounds"]:
        if r.get("difficulty") is None:
            against = "no heat score sheets"
        elif r is easiest:
            against = "the easiest" if len(marked) > 1 else "the only round marked"
        else:
            against = "%s points harder" % M.fmt1(r["difficulty"] - easiest["difficulty"])
        doc["rounds"].append({"round": r["index"] + 1, "label": r["label"], "file": files[r["index"]] if r["index"] < len(files) else "",
                              "sheets": r["sheets"], "teams": r["teams"], "judges": r["judges"], "difficulty": r.get("difficulty"), "against": against})
    if len(hardest_first) > 1:
        h = hardest_first[0]
        doc["hardest"] = "Hardest round: %s (%s points harder than %s)." % (h["label"], M.fmt1(abs(h["difficulty"] - easiest["difficulty"])), easiest["label"])
    place_of = {}
    for i, t in enumerate(sr["teams"]):
        place_of[t["key"]] = i + 1
        doc["standings"].append({"place": i + 1, "team": t["name"], "byRound": [x["score"] if x else None for x in t["byRound"]], "strength": t["strength"],
                                 "se": t["se"], "n": t["n"], "roundsPlayed": t["roundsPlayed"], "selected": i < top})
    if sr.get("cut"):
        doc["cut"] = series_cut_sentence(sr["cut"])
    elif sr["teams"]:
        doc["cut"] = "There %s %s, so every team is in the top %s." % ("is" if len(sr["teams"]) == 1 else "are", M.plural(len(sr["teams"]), "team"), M.js_str(top))
    for i, t in enumerate(plain[:top]):
        doc["plain"].append({"place": i + 1, "team": t["name"], "average": t["average"], "roundsPlayed": t["roundsPlayed"], "seriesPlace": place_of.get(t["key"])})
    if sr["teams"]:
        series_top = [t["name"] for t in sr["teams"][:top]]
        plain_top = [t["name"] for t in plain[:top]]
        gained = [n for n in plain_top if n not in series_top]
        lost = [n for n in series_top if n not in plain_top]
        if len(sr["teams"]) <= top:
            doc["plainNote"] = "Every team is in the top %s either way." % M.js_str(top)
        elif gained:
            doc["plainNote"] = "Plain averaging would have selected %s instead of %s." % (M.list_text(gained), M.list_text(lost))
        elif plain_top != series_top:
            doc["plainNote"] = "Plain averaging selects the same top %s, in a different order." % M.js_str(top)
        else:
            doc["plainNote"] = "Plain averaging selects the same top %s, in the same order." % M.js_str(top)
    for j in sr["judges"]:
        doc["judges"].append({"name": j["name"], "tendency": j["tendency"], "severity": j["tendency"], "lo": j["lo"], "hi": j["hi"], "n": j["n"],
                              "rounds": j["rounds"], "reading": _reading(j["lo"], j["hi"])})
    if not doc["problems"]:
        doc["linkNote"] = ("None. The rounds are linked through shared teams and judges, so how hard each round was can be told apart from how strong its teams were."
                           if len(marked) > 1 else "None.")
    return doc


def _series_round_rows(doc):
    return [[r["round"], r["label"], r["sheets"], r["teams"], r["judges"], r["against"]] for r in doc["rounds"]]


SERIES_ROUND_HEAD = ["Round", "Event", "Sheets", "Teams", "Judges", "Against the easiest"]


def _series_rows(doc):
    rounds = len(doc["rounds"])
    head = ["Place", "Team"] + ["R%d" % (k + 1) for k in range(rounds)] + ["Across rounds", "Sheets", "Selected"]
    rows = []
    for s in doc["standings"]:
        rows.append([s["place"], s["team"]] + [M.fmt1(v) if v is not None else DASH for v in s["byRound"]] +
                    ["%s %s %s" % (M.fmt1(s["strength"]), PLUS_MINUS, M.fmt1(s["se"])), s["n"], "Yes" if s["selected"] else ""])
    return head, rows, tuple([0] + list(range(2, rounds + 4)))


PLAIN_HEAD = ["Place", "Team", "Average of round averages", "Rounds", "Series place"]


def _plain_rows(doc):
    return [[p["place"], p["team"], M.fmt1(p["average"]), p["roundsPlayed"], p["seriesPlace"]] for p in doc["plain"]]


def _plain_intro(doc):
    return ("Where the top %s would be if each team's plain round averages were simply averaged, with no allowance for "
            "judges or for how hard each round was:" % M.js_str(doc["top"]))


SERIES_JUDGE_HEAD = ["Judge", "Tendency", "Range", "Sheets", "Rounds sat", "Reading"]


def _series_judge_rows(doc):
    return [[j["name"], signed(j["tendency"]), "%s to %s" % (signed(j["lo"]), signed(j["hi"])), j["n"], j["rounds"], j["reading"]] for j in doc["judges"]]


def series_text(doc):
    out = [doc["title"] + " (" + doc["kicker"][0].lower() + doc["kicker"][1:] + ")", wrap(doc["lede"]), ""]
    out += ["Rounds", text_table(SERIES_ROUND_HEAD, _series_round_rows(doc), right=(0, 2, 3, 4))]
    if doc["hardest"]:
        out.append(wrap(doc["hardest"]))
    if doc["standings"]:
        head, rows, right = _series_rows(doc)
        out += ["", "Across the rounds (each round's score allows for its judges and how hard it was)", text_table(head, rows, right)]
        if doc["cut"]:
            out.append(wrap(doc["cut"]))
        out += ["", "Plain averaging, for comparison", wrap(_plain_intro(doc)), text_table(PLAIN_HEAD, _plain_rows(doc), right=(0, 2, 3, 4)), wrap(doc["plainNote"])]
    if doc["judges"]:
        out += ["", "Judges across the series, toughest first (points above or below the field, with a 95% range)",
                text_table(SERIES_JUDGE_HEAD, _series_judge_rows(doc), right=(1, 3, 4))]
    out += ["", "Problems"] + ([wrap(s, "  ") for s in doc["problems"]] or [wrap(doc["linkNote"], "  ")])
    return "\n".join(out)


def series_markdown(doc):
    out = ["# " + doc["title"], "", doc["kicker"], "", doc["lede"], ""]
    out += ["## Rounds", "", md_table(SERIES_ROUND_HEAD, _series_round_rows(doc), right=(0, 2, 3, 4)), ""]
    if doc["hardest"]:
        out += [doc["hardest"], ""]
    if doc["standings"]:
        head, rows, right = _series_rows(doc)
        out += ["## Across the rounds", "", "Each round's score allows for its judges and how hard the round was.", "", md_table(head, rows, right), ""]
        if doc["cut"]:
            out += [doc["cut"], ""]
        out += ["## Plain averaging, for comparison", "", _plain_intro(doc), "", md_table(PLAIN_HEAD, _plain_rows(doc), right=(0, 2, 3, 4)), "", doc["plainNote"], ""]
    if doc["judges"]:
        out += ["## Judges across the series", "", "Toughest first: points above or below the field, with a 95% range.", "",
                md_table(SERIES_JUDGE_HEAD, _series_judge_rows(doc), right=(1, 3, 4)), ""]
    out += ["## Problems", ""] + (["- " + s for s in doc["problems"]] or [doc["linkNote"]]) + [""]
    return "\n".join(out)


def series_html(doc):
    body = ["<p class=\"lede\">%s</p>" % esc(doc["lede"])]
    body.append("<section><h2>Rounds</h2>%s%s</section>" % (html_table(SERIES_ROUND_HEAD, _series_round_rows(doc), right=(0, 2, 3, 4)),
                                                           ("<p style=\"margin-top:10px\">%s</p>" % esc(doc["hardest"])) if doc["hardest"] else ""))
    if doc["standings"]:
        head, rows, right = _series_rows(doc)
        rows = [r[:-1] + [Raw("<span class=\"tag yellow\">Selected</span>") if r[-1] else ""] for r in rows]
        classes = {}
        for i, s in enumerate(doc["standings"]):
            if s["selected"]:
                classes[i] = "through cut" if i == doc["top"] - 1 else "through"
        body.append("<section><h2>Across the rounds</h2><p class=\"muted\">Each round's score allows for its judges and how hard the round was. "
                    "A dash is a round the team missed.</p>%s%s</section>"
                    % (("<p class=\"explain\">%s</p>" % esc(doc["cut"])) if doc["cut"] else "", html_table(head, rows, right, classes)))
        body.append("<section class=\"pink\"><h2>Plain averaging, for comparison</h2><p>%s</p>%s<p style=\"margin-top:10px\"><strong>%s</strong></p></section>"
                    % (esc(_plain_intro(doc)), html_table(PLAIN_HEAD, _plain_rows(doc), right=(0, 2, 3, 4)), esc(doc["plainNote"])))
    if doc["judges"]:
        body.append("<section><h2>Judges across the series</h2><p class=\"muted\">Toughest first: each judge's marking against the field, in points, "
                    "with a 95%% range. The series ranking allows for these.</p>%s%s</section>"
                    % (judge_chart_svg(doc["judges"]), html_table(SERIES_JUDGE_HEAD, _series_judge_rows(doc), right=(1, 3, 4))))
    if doc["problems"]:
        body.append("<section class=\"yellow\"><h2>Problems</h2><ul class=\"plain\">%s</ul></section>" % "".join("<li>%s</li>" % esc(s) for s in doc["problems"]))
    else:
        body.append("<section class=\"yellow\"><h2>Problems</h2><p>%s</p></section>" % esc(doc["linkNote"]))
    return page(doc["title"], "\n".join(body), kicker=doc["kicker"])


# ----------------------------------------------------------------------
# stress
# ----------------------------------------------------------------------
def stress_text(result):
    from .stress import DESIGNS
    head = ["Method", "Exactly right: drawn", "fixed", "Left out: drawn", "fixed", "Best through: drawn", "fixed"]
    rows = []
    for m in M.METHODS:
        r = {d: next(x for x in result["rows"] if x["design"] == d and x["method"] == m) for d in DESIGNS}
        rows.append([M.METHODS[m], "%d%%" % M.js_round(r["rotating"]["exact"] * 100), "%d%%" % M.js_round(r["fixed"]["exact"] * 100),
                     "%.2f" % r["rotating"]["leftOut"], "%.2f" % r["fixed"]["leftOut"],
                     "%d%%" % M.js_round(r["rotating"]["bestThrough"] * 100), "%d%%" % M.js_round(r["fixed"]["bestThrough"] * 100)])
    out = ["Stress test: %d invented competitions (seed %s); drawn = panels as drawn, fixed = every room keeps its first panel"
           % (result["runs"], M.js_str(result["seed"])), "",
           text_table(head, rows, right=(1, 2, 3, 4, 5, 6)), "",
           "Exactly right: share of runs where exactly the truly best teams go through. Left out: deserving teams left out, on average. "
           "Best through: share of runs where the truly best team goes through.", "", result["reading"]]
    return "\n".join(wrap(x) if len(x) > WIDTH and "\n" not in x else x for x in out)
