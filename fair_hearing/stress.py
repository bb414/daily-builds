"""Stress-test a draw before the day.

Each run invents a competition: true team strengths, judges' tendencies and
noise on every sheet. It scores every judge and team pair the draw's heats
panels expect, ranks the teams with fair_hearing.model exactly as the app
would, and checks whether the teams that go through are the truly best ones.
The same is done for a "fixed panels" version of the draw (every room keeps
its first-session panel all day), so organisers can see what rotating panels
buys. Random numbers come from model.make_rng, so runs are reproducible.
"""

import copy
import math

from . import model as M

DESIGNS = ("rotating", "fixed")
DESIGN_NAMES = {"rotating": "Panels as drawn", "fixed": "Fixed panels (no rotation)"}


def normal(rng):
    """A standard normal draw from mulberry32 (Box-Muller)."""
    u1 = (rng() + 1) / 4294967296.0  # in (0, 1], so the log is finite
    u2 = rng() / 4294967296.0
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2.0 * math.pi * u2)


def fixed_panels(draw):
    """The same draw with every room keeping its first-session panel all day."""
    d = copy.deepcopy(draw)
    d["panels"] = [[list(room[0]) for _ in room] for room in d["panels"]]
    return d


def expected_pairs(state, draw):
    """Every (judge, team) pair the draw's heats panels expect, in schedule order."""
    sched = M.heat_schedule(draw, state["teams"], state["judges"], state["format"])
    pairs = []
    for row in sched["rows"]:
        if row["teamId"]:
            for jid in row["panel"]:
                pairs.append((jid, row["teamId"]))
    return pairs, sched


def run(state, runs=300, spread=4.0, noise=6.0, strength_sd=8.0, seed=1):
    f = state["format"]
    teams, judges = state["teams"], state["judges"]
    designs = {"rotating": state["draw"], "fixed": fixed_panels(state["draw"])}
    pairs, room_of = {}, {}
    for name, d in designs.items():
        pairs[name], sched = expected_pairs(state, d)
        room_of[name] = {tid: row["room"] for tid, row in sched["byTeam"].items()}
    rctx = {"teams": teams, "judges": judges, "rubric": f["rubric"], "shrink": f["shrink"], "round": "heats"}
    tally = {d: {m: {"exact": 0, "left_out": 0, "best_in": 0} for m in M.METHODS} for d in DESIGNS}
    rng = M.make_rng(seed)
    for _ in range(runs):
        strength = {t["id"]: 65.0 + strength_sd * normal(rng) for t in teams}
        tendency = {j["id"]: spread * normal(rng) for j in judges}
        by_strength = sorted(teams, key=lambda t: -strength[t["id"]])
        best_team = by_strength[0]["id"]
        for name in DESIGNS:
            scored = []
            for k, (jid, tid) in enumerate(pairs[name]):
                pct = min(100.0, max(0.0, strength[tid] + tendency[jid] + noise * normal(rng)))
                scored.append({"judgeId": jid, "teamId": tid, "round": "heats", "scores": {}, "total": None, "pct": pct,
                               "comment": "", "line": k + 2, "excluded": False})
            res = M.compute_results(scored, rctx)
            dec = M.decide_advance(res, {"method": "adjusted", "advance": f["advance"], "roomOf": room_of[name], "tieBreak": f["tieBreak"]})
            for m in M.METHODS:
                through = set(dec["under"][m])
                deserving = set(t["id"] for t in by_strength[:len(through)])
                t = tally[name][m]
                t["exact"] += 1 if through == deserving else 0
                t["left_out"] += len(deserving - through)
                t["best_in"] += 1 if best_team in through else 0
    rows = []
    for name in DESIGNS:
        for m in M.METHODS:
            t = tally[name][m]
            rows.append({"design": name, "method": m, "methodName": M.METHODS[m], "runs": runs, "exact": t["exact"] / runs,
                         "leftOut": t["left_out"] / runs, "bestThrough": t["best_in"] / runs})
    return {"runs": runs, "spread": spread, "noise": noise, "strengthSd": strength_sd, "seed": seed, "count": f["advance"]["count"],
            "mode": f["advance"]["mode"], "rows": rows, "pairs": {d: len(pairs[d]) for d in DESIGNS}, "reading": reading(rows, runs, f, spread, noise, strength_sd)}


def _row(rows, design, method):
    return next(r for r in rows if r["design"] == design and r["method"] == method)


def _pct(x):
    return "%d%%" % M.js_round(x * 100)


def reading(rows, runs, f, spread, noise, strength_sd):
    """One paragraph of plain English about what the table shows."""
    adj, raw = _row(rows, "rotating", "adjusted"), _row(rows, "rotating", "raw")
    fixed = _row(rows, "fixed", "adjusted")
    n = f["advance"]["count"] if f["advance"]["mode"] != "per-room" else None
    right = ("exactly the right %d teams" % n) if n else "exactly the right teams"
    s = ("In %d invented competitions on this draw (team strengths spread by %s points, judges' tendencies by %s and each sheet's noise by %s), "
         "allowing for tough and lenient judges picked %s %s of the time, against %s for the plain average, and left out %s deserving "
         "teams on average (plain average: %s). " % (runs, M.js_str(strength_sd), M.js_str(spread), M.js_str(noise), right, _pct(adj["exact"]),
                                                    _pct(raw["exact"]), M.fmt1(adj["leftOut"]), M.fmt1(raw["leftOut"])))
    if adj["exact"] + 1e-12 < raw["exact"]:
        s += "Here the adjustment did not help on its own, so look at how well the rooms are linked by judges who move. "
    s += "The truly best team went through in %s of runs. " % _pct(adj["bestThrough"])
    gain = adj["exact"] - fixed["exact"]
    if gain > 0.02:
        s += ("If every room kept its first panel all day, the same method would get it exactly right only %s of the time, so rotating "
              "panels is worth about %d points here." % (_pct(fixed["exact"]), M.js_round(gain * 100)))
    elif gain >= -0.02:
        s += ("Keeping every room's first panel all day does about as well here (%s): when judges' tendencies are small next to the noise "
              "on each sheet, rotating buys little, though it still lets the results show which judges mark toughly. Try a larger --spread "
              "to see when rotation pays off." % _pct(fixed["exact"]))
    else:
        s += ("Keeping every room's first panel all day does a little better here (%s). A shared panel shifts a whole room together, which "
              "leaves each room's order intact, and with judges this alike there is little for the rotation to correct. Try a larger "
              "--spread to see when rotation pays off." % _pct(fixed["exact"]))
    return s


def to_csv(result):
    rows = [["Design", "Method", "Method name", "Runs", "Exactly the right teams", "Deserving teams left out (average)", "Best team goes through"]]
    for r in result["rows"]:
        rows.append([DESIGN_NAMES[r["design"]], r["method"], r["methodName"], r["runs"], round(r["exact"], 4), round(r["leftOut"], 4), round(r["bestThrough"], 4)])
    return M.to_csv(rows)
