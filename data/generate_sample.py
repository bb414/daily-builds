"""Seeded generator for What moved's sample data.

Everything here is invented: the company (Northlight Training, a small firm
selling AI fluency workshops to other businesses), its four salespeople, its
customers and every deal. Nothing is taken from a real CRM.

It plays out 28 weeks of a sales pipeline week by week and writes what a
person would really have on disk:

* data/sample/weekly/deals-YYYY-MM-DD.csv
      one HubSpot-style deals export every Monday morning (open deals plus
      deals closed in the last 90 days), 1 June to 7 December 2026
* data/sample/messy/report-YYYY-MM-DD.csv
      the last two Mondays again, laid out like a grouped Salesforce-style
      report: title rows, an "as of" line, subtotal rows per owner, grand
      totals, a footer, a byte order mark, UK dates and "GBP 12,500.00"
* data/sample/messy/pipedrive-eu-YYYY-MM-DD.csv
      the last two Mondays again as a European-locale Pipedrive-style export:
      semicolons, "Deal - " prefixes, a status column, decimal commas and
      dotted dates
* data/sample/history/opportunity-history.csv
      one row per change to any deal, the kind of field-history report a CRM
      can give you when nobody saved the weekly exports
* data/sample/targets-2026-q4.csv
      each salesperson's quarterly target
* data/sample/agreed-2026-11-30.json
      what last Monday's review agreed for four deals (new close dates and
      next steps), so the app can check whether they reached the CRM
* data/sample/sponsors/sponsor-tracker-YYYY-MM-DD.csv
      a student society's sponsorship tracker kept in a shared spreadsheet

Run from the repository root:  python data/generate_sample.py
The same seed always gives the same files. tools/build_app.py embeds the
last six weekly exports and the targets in app/index.html as the app's sample.
"""

import csv
import io
import json
import os
import random
from datetime import date, datetime, timedelta

SEED = 20261420
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "data", "sample")

FIRST_MONDAY = date(2026, 6, 1)
WEEKS = 28  # 1 June to 7 December 2026

OWNERS = ["Priya Natarajan", "Tom Whitlock", "Aisha Kamara", "Callum Reid"]
TARGETS_Q4 = {"Priya Natarajan": 60000, "Tom Whitlock": 75000, "Aisha Kamara": 70000, "Callum Reid": 55000}

STAGES = [
    # label, chance of moving on each week, chance of being lost each week
    ("Appointment scheduled", 0.24, 0.05),
    ("Qualified to buy", 0.21, 0.05),
    ("Presentation scheduled", 0.19, 0.04),
    ("Decision maker bought-in", 0.21, 0.03),
    ("Contract sent", 0.30, 0.03),
]
WON, LOST = "Closed won", "Closed lost"

PRODUCTS = [
    ("AI fluency programme", 9000, 42000),
    ("Prompt clinic", 1500, 6000),
    ("Leadership AI briefing", 3000, 9500),
    ("Train the trainer", 12000, 28000),
    ("AI coaching retainer", 18000, 55000),
    ("Team workshop day", 2500, 7500),
]

ACCOUNTS = [
    "Harbourside Foods", "Kestrel Logistics", "Marlow and Finch Legal", "Pennant Housing", "Quayside Dental Group",
    "Ridgeway Schools Trust", "Ashdown Insurance Brokers", "Bellhaven Hotels", "Copperleaf Studios", "Dunmore Engineering",
    "Greystone Accountants", "Holloway Print", "Ivybridge Veterinary", "Juniper Care Homes", "Larchfield Estates",
    "Millbrook Brewing", "Oakhurst Recruitment", "Pebble Bay Leisure", "Redfern Architects", "Saltmarsh Media",
    "Thistle Freight", "Upland Outdoor", "Vantage Point Surveys", "Wrenfield Academy", "Yarrow Health Partners",
    "Alder Street Bakery", "Blackthorn Security", "Cobalt Wharf Lettings", "Delphine Opticians", "Eastgate Motors",
    "Foxglove Florists", "Gannet Marine", "Heronsgate Clinics", "Inkwell Publishing", "Jetty Lane Cafes",
    "Kingfisher Plumbing", "Lantern House Charity", "Moorland Water Sports", "Nettlebed Farms", "Orchard Row Surgeries",
    "Puffin Payroll", "Quill and Ledger", "Rookery Games", "Starling Couriers", "Tidewater Solar",
    "Umber Interiors", "Violet Hill Nurseries", "Willowbrook Garden Centre", "Yewtree Funeral Care", "Zephyr Cycles",
    "Amberley Cleaning", "Briar Patch Nurseries", "Cinder Lane Studios", "Driftwood Holidays", "Elder Court Housing",
    "Fallow Deer Distillery", "Gorse Hill Golf Club", "Hawthorn Physio", "Ironbridge Fabrication", "Jasmine Tea Rooms",
]

NEXT_STEPS = [
    "Send revised proposal", "Book discovery call with HR lead", "Follow up on budget sign-off",
    "Chase signed contract", "Run pilot session with the ops team", "Share case study and references",
    "Agree dates for the first workshop", "Meet the finance director", "Send pricing for two cohorts",
    "Wait for procurement form", "Call after their board meeting", "Draft the training plan",
]
LOST_REASONS = ["Budget cut", "No decision", "Chose another provider", "Timing: revisit next year", "Doing it in-house"]


def mondays():
    return [FIRST_MONDAY + timedelta(weeks=i) for i in range(WEEKS)]


def month_end(d):
    nxt = date(d.year + (d.month // 12), d.month % 12 + 1, 1)
    last = nxt - timedelta(days=1)
    while last.weekday() >= 5:
        last -= timedelta(days=1)
    return last


class Deal:
    def __init__(self, rid, name, account, owner, amount, created, close, stage_i):
        self.id = rid
        self.name = name
        self.account = account
        self.owner = owner
        self.amount = amount
        self.created = created  # datetime
        self.close = close  # date
        self.stage_i = stage_i
        self.status = "open"
        self.last_activity = created
        self.next_step = ""
        self.lost_reason = ""
        self.quiet = False
        self.deleted = False
        self.closed_on = None

    @property
    def stage(self):
        if self.status == "won":
            return WON
        if self.status == "lost":
            return LOST
        return STAGES[self.stage_i][0]

    def state(self):
        return (self.stage, self.amount, self.close, self.owner)


def round_amount(rng, lo, hi):
    step = 500 if hi > 10000 else 250
    return int(rng.uniform(lo, hi) // step * step)


def simulate():
    rng = random.Random(SEED)
    accounts = ACCOUNTS[:]
    rng.shuffle(accounts)
    deals = []
    history = []  # (when, deal snapshot dict)
    next_id = [18240031000]

    def log(d, when):
        history.append((when, {
            "Opportunity ID": "OPP-%d" % (d.id - 18240030000), "Opportunity Name": d.name, "Account Name": d.account,
            "Opportunity Owner": d.owner, "Stage": d.stage, "Amount": d.amount, "Close Date": d.close,
            "Created Date": d.created, "deleted": d.deleted,
        }))

    def new_deal(created, stage_i=None, owner=None, account=None):
        next_id[0] += rng.randint(7, 911)
        for _ in range(8):
            product, lo, hi = rng.choice(PRODUCTS)
            acc = account or rng.choice(accounts)
            if account or not any(d.account == acc and d.name.endswith(product) and d.status == "open" and not d.deleted for d in deals):
                break
        own = owner or rng.choice(OWNERS)
        st = stage_i if stage_i is not None else (0 if rng.random() < 0.7 else 1)
        close = (created + timedelta(days=rng.randint(35, 140))).date()
        if rng.random() < 0.5:
            close = month_end(close)
        d = Deal(next_id[0], "%s - %s" % (acc, product), acc, own, round_amount(rng, lo, hi), created, close, st)
        d.next_step = rng.choice(NEXT_STEPS) if rng.random() < 0.8 else ""
        deals.append(d)
        log(d, created)
        return d

    start = datetime.combine(FIRST_MONDAY, datetime.min.time()) + timedelta(hours=8, minutes=30)
    # Pipeline already in flight on the first Monday.
    for _ in range(58):
        created = (start - timedelta(days=rng.randint(3, 120))).replace(hour=9) + timedelta(minutes=rng.randint(0, 9 * 60 - 1))
        d = new_deal(created, stage_i=rng.choice([0, 0, 1, 1, 1, 2, 2, 3, 3, 4]))
        d.close = max(d.close, FIRST_MONDAY + timedelta(days=rng.randint(5, 90)))
        d.last_activity = max(created, (start - timedelta(days=rng.randint(3, 25))).replace(hour=10, minute=rng.randint(0, 59)))
        history[-1][1]["Close Date"] = d.close

    snapshots = {}
    for wi, monday in enumerate(mondays()):
        snap_time = datetime.combine(monday, datetime.min.time()) + timedelta(hours=8, minutes=30)
        if wi > 0:
            week_start = snap_time - timedelta(days=7)
            # The week's events happen between the previous Monday 09:00 and Friday 18:00.
            def when():
                day = week_start.replace(hour=9, minute=0) + timedelta(days=rng.randint(0, 4))
                return day + timedelta(minutes=rng.randint(0, 9 * 60 - 1))
            december = monday >= date(2026, 11, 23)
            for d in list(deals):
                if d.status != "open" or d.deleted:
                    continue
                t = when()
                changed = False
                if rng.random() < 0.006:
                    d.deleted = True
                    log(d, t)
                    continue
                adv, lost_p = STAGES[d.stage_i][1], STAGES[d.stage_i][2]
                overdue = d.close < monday
                soon = d.close < monday + timedelta(days=14)
                if overdue:
                    lost_p += 0.08
                r = rng.random()
                if r < lost_p:
                    d.status = "lost"
                    d.close = t.date()
                    d.lost_reason = rng.choice(LOST_REASONS) if rng.random() < 0.75 else ""
                    changed = True
                elif r < lost_p + adv and not d.quiet:
                    if d.stage_i == len(STAGES) - 1:
                        if not (december and d.close.month == 12 and rng.random() < 0.35):
                            d.status = "won"
                            d.close = t.date()
                            if rng.random() < 0.25:
                                d.amount = int(d.amount * rng.choice([0.85, 0.9, 1.1]) // 250 * 250)
                            changed = True
                    else:
                        d.stage_i += 1
                        if rng.random() < 0.08 and d.stage_i < len(STAGES) - 1:
                            d.stage_i += 1  # skipped a stage
                        changed = True
                elif d.stage_i > 0 and rng.random() < 0.025:
                    d.stage_i -= 1  # went backwards
                    changed = True
                if d.status == "open":
                    push_p = 0.0
                    if overdue:
                        push_p = 0.55
                    elif soon and d.stage_i < 4:
                        push_p = 0.33
                    if december and d.close.month == 12 and d.close.year == 2026:
                        push_p = max(push_p, 0.30 if d.stage_i < 4 else 0.22)
                    if rng.random() < push_p:
                        if december and d.close.month == 12:
                            d.close = month_end(date(2027, rng.choice([1, 1, 2, 3]), 10))
                        else:
                            d.close = d.close + timedelta(weeks=rng.randint(2, 7))
                            if rng.random() < 0.5:
                                d.close = month_end(d.close)
                        changed = True
                    elif not overdue and rng.random() < 0.025:
                        d.close = max(monday + timedelta(days=7), d.close - timedelta(weeks=rng.randint(1, 4)))
                        changed = True  # pulled in
                    if rng.random() < 0.07:
                        d.amount = int(d.amount * rng.uniform(0.6, 1.45) // 250 * 250)
                        changed = True
                    if rng.random() < 0.01:
                        d.owner = rng.choice([o for o in OWNERS if o != d.owner])
                        changed = True
                    if not d.quiet and rng.random() < 0.05:
                        d.quiet = True
                    elif d.quiet and rng.random() < 0.15:
                        d.quiet = False
                    if not d.quiet and rng.random() < 0.65:
                        d.last_activity = when()
                    if rng.random() < 0.18:
                        d.next_step = rng.choice(NEXT_STEPS) if rng.random() < 0.85 else ""
                if changed:
                    d.last_activity = max(d.last_activity, t)
                    if d.status != "open":
                        d.closed_on = t
                    log(d, t)
            for _ in range(rng.choices([1, 2, 3, 4, 5], [1, 3, 4, 3, 1])[0]):
                nd = new_deal(when())
                if monday >= date(2026, 10, 5) and rng.random() < 0.35:
                    nd.close = month_end(date(2026, 12, 1))
                    history[-1][1]["Close Date"] = nd.close
            if wi == WEEKS - 2:
                # A duplicate: someone logged the same opportunity twice.
                src = next(d for d in deals if d.status == "open" and d.stage_i >= 1 and not d.deleted)
                dup = new_deal(when(), stage_i=0, owner=src.owner, account=src.account)
                dup.name = src.name
                dup.amount = src.amount
                history[-1][1]["Opportunity Name"] = dup.name
                history[-1][1]["Amount"] = dup.amount
            if wi == WEEKS - 1 and not any(
                    a is not b and a.account == b.account and a.name == b.name and a.status == b.status == "open"
                    for a in deals for b in deals if not a.deleted and not b.deleted):
                # Another duplicate, added without touching the random stream: a second
                # salesperson logs a deal that already exists for next year.
                src = min((d for d in deals if d.status == "open" and not d.deleted and d.stage_i >= 2
                           and d.close.year == 2027), key=lambda d: d.id)
                made = datetime.combine(monday - timedelta(days=4), datetime.min.time()) + timedelta(hours=11, minutes=20)
                dup = Deal(next_id[0] + 137, src.name, src.account, OWNERS[(OWNERS.index(src.owner) + 1) % len(OWNERS)],
                           src.amount, made, src.close, 0)
                dup.last_activity = made
                deals.append(dup)
                log(dup, made)
        rows = []
        for d in deals:
            if d.deleted or d.created > snap_time:
                continue
            if d.status != "open" and d.closed_on and (snap_time - d.closed_on).days > 90:
                continue
            rows.append({
                "id": d.id, "name": d.name, "account": d.account, "owner": d.owner, "stage": d.stage,
                "amount": d.amount, "close": d.close, "created": d.created, "activity": d.last_activity,
                "next": d.next_step if d.status == "open" else "", "lost": d.lost_reason if d.status == "lost" else "",
                "stage_i": d.stage_i, "status": d.status,
            })
        snapshots[monday] = rows
    return snapshots, history


def fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M")


def write_csv(path, header, rows, bom=False, delimiter=","):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator="\r\n")
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    text = buf.getvalue()
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(text)
    return text


HUBSPOT_HEADER = ["Record ID", "Deal Name", "Deal Stage", "Amount", "Close Date", "Create Date", "Deal owner",
                  "Associated Company", "Pipeline", "Last Activity Date", "Next Step", "Closed Lost Reason"]


def hubspot_rows(rows):
    out = []
    for r in sorted(rows, key=lambda r: r["id"]):
        out.append([r["id"], r["name"], r["stage"], r["amount"], r["close"].isoformat(), fmt_dt(r["created"]),
                    r["owner"], r["account"], "Renewals" if r["name"].endswith("AI coaching retainer") else "New business",
                    fmt_dt(r["activity"]), r["next"], r["lost"]])
    return out


SF_STAGE = {
    "Appointment scheduled": "Discovery", "Qualified to buy": "Qualification", "Presentation scheduled": "Proposal/Price Quote",
    "Decision maker bought-in": "Negotiation/Review", "Contract sent": "Contract Sent", WON: "Closed Won", LOST: "Closed Lost",
}
SF_PROB = {"Discovery": 20, "Qualification": 40, "Proposal/Price Quote": 60, "Negotiation/Review": 80,
           "Contract Sent": 90, "Closed Won": 100, "Closed Lost": 0}


def salesforce_report(rows, monday, rng):
    """A grouped report: messy on purpose, same deals as the clean export."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(["Northlight Training: Open and recent opportunities"])
    w.writerow(["As of %s 08:30" % monday.strftime("%d/%m/%Y")])
    w.writerow([])
    header = ["Opportunity Owner", "Opportunity ID", "Account Name", "Opportunity Name", "Stage", "Amount",
              "Probability (%)", "Close Date", "Created Date", "Last Activity", "Next Step", "Loss Reason"]
    w.writerow(header)
    by_owner = {}
    for r in rows:
        by_owner.setdefault(r["owner"], []).append(r)
    grand = 0
    for owner in sorted(by_owner):
        sub = 0
        for r in sorted(by_owner[owner], key=lambda r: (r["close"], r["id"])):
            st = SF_STAGE[r["stage"]]
            amount = "GBP %s" % format(r["amount"], ",.2f") if rng.random() < 0.8 else "£%s" % format(r["amount"], ",")
            nxt = r["next"]
            if nxt and rng.random() < 0.06:
                nxt = nxt + "\n(see email thread)"
            w.writerow([owner, "OPP-%d" % (r["id"] - 18240030000), r["account"], r["name"], st, amount, SF_PROB[st],
                        r["close"].strftime("%d/%m/%Y"), r["created"].strftime("%d/%m/%Y"),
                        r["activity"].strftime("%d/%m/%Y"), nxt, r["lost"]])
            sub += r["amount"]
        w.writerow(["Subtotal", "", "", "", "", "GBP %s" % format(sub, ",.2f"), "", "", "", "", "", ""])
        w.writerow([])
        grand += sub
    w.writerow(["Grand Totals (%d records)" % len(rows), "", "", "", "", "GBP %s" % format(grand, ",.2f")])
    w.writerow([])
    w.writerow(["Confidential Information - Do Not Distribute"])
    return out.getvalue()


def pipedrive_eu(rows):
    header = ["Deal - ID", "Deal - Title", "Deal - Organization", "Deal - Owner", "Deal - Stage", "Deal - Status",
              "Deal - Value", "Deal - Currency", "Deal - Expected close date", "Deal - Deal created",
              "Deal - Last activity date", "Deal - Next activity subject", "Deal - Lost reason"]
    out = io.StringIO()
    w = csv.writer(out, delimiter=";", lineterminator="\r\n")
    w.writerow(header)
    for r in sorted(rows, key=lambda r: r["name"]):
        stage = SF_STAGE[r["stage"]] if r["status"] == "open" else "Contract Sent"
        value = format(r["amount"], ",.2f").replace(",", "X").replace(".", ",").replace("X", ".")
        w.writerow([r["id"] - 18240030000, r["name"], r["account"], r["owner"], stage, r["status"], value, "GBP",
                    r["close"].strftime("%d.%m.%Y"), r["created"].strftime("%d.%m.%Y %H:%M"),
                    r["activity"].strftime("%d.%m.%Y"), r["next"], r["lost"]])
    return out.getvalue()


def sponsor_tracker():
    """A student society's sponsorship tracker, two Mondays a week apart."""
    rng = random.Random(SEED + 1)
    companies = ["Arden Lane Partners", "Brookmere Bank", "Castlegate Advisory", "Driftline Analytics", "Everton Hale LLP",
                 "Flintworth Capital", "Glasshouse Strategy", "Harlow Reed Consulting", "Ingleby Insurance", "Junction Data",
                 "Kittiwake Software", "Lockhart Audit", "Meridian Row Recruitment", "Northcliff Energy", "Oriel Brand Studio",
                 "Petrel Ventures", "Quarry Hill Law", "Rushmere Retail Group", "Seaforth Logistics", "Tanager Health Tech",
                 "Underhill Asset Management", "Verity Lane Research", "Westbrook Engineering", "Yardley Foods"]
    leads = ["Sam (sponsorship)", "Ella (president)", "Jonah (events)", "Mei (treasurer)"]
    packages = [("Headline", 2500), ("Gold", 1500), ("Silver", 750), ("Bronze", 300), ("Case competition", 1200)]
    status_order = ["To contact", "Contacted", "Meeting booked", "Proposal sent", "Agreed"]
    state = []
    for c in companies:
        pkg, val = rng.choice(packages)
        st = rng.choice([0, 0, 1, 1, 1, 2, 2, 3, 3, 4])
        exp = date(2026, 12, 1) + timedelta(days=rng.randint(0, 75))
        state.append({"Company": c, "Contact": rng.choice(["Head of early careers", "Graduate recruitment", "Partner", "Marketing lead", "HR manager"]),
                      "Package": pkg, "Value": val, "st": st, "Lead": rng.choice(leads),
                      "Last contact": date(2026, 11, 30) - timedelta(days=rng.randint(0, 40)),
                      "Next action": rng.choice(["Send sponsorship pack", "Chase reply", "Book call", "Send invoice", "Confirm logo and copy", ""]),
                      "Expected by": exp, "declined": False})
    files = {}
    for wk, monday in enumerate([date(2026, 11, 30), date(2026, 12, 7)]):
        if wk == 1:
            for s in state:
                r = rng.random()
                if s["declined"] or s["st"] == 4:
                    continue
                if r < 0.08:
                    s["declined"] = True
                elif r < 0.38:
                    s["st"] += 1
                    s["Last contact"] = monday - timedelta(days=rng.randint(1, 5))
                if rng.random() < 0.2:
                    s["Expected by"] = s["Expected by"] + timedelta(days=rng.choice([14, 21, 35]))
        rows = []
        for s in state:
            status = "Declined" if s["declined"] else status_order[s["st"]]
            value = "£%s" % format(s["Value"], ",") if rng.random() < 0.7 else str(s["Value"])
            rows.append([s["Company"], s["Contact"], s["Package"], value, status, s["Lead"],
                         s["Last contact"].strftime("%d/%m/%Y"), s["Next action"], s["Expected by"].strftime("%d %b %Y")])
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\r\n")
        w.writerow(["Company", "Contact", "Package", "Value", "Status", "Lead", "Last contact", "Next action", "Expected by"])
        for r in rows:
            w.writerow(r)
        files[monday] = buf.getvalue()
    return files


def history_rows(history):
    rows = []
    for when, h in sorted(history, key=lambda x: (x[0], x[1]["Opportunity ID"])):
        rows.append([h["Opportunity ID"], h["Opportunity Name"], h["Account Name"], h["Opportunity Owner"],
                     when.strftime("%d/%m/%Y %H:%M"), "Deleted" if h["deleted"] else h["Stage"], h["Amount"],
                     h["Close Date"].strftime("%d/%m/%Y"), h["Created Date"].strftime("%d/%m/%Y %H:%M")])
    return rows


def last_review(rows):
    """What last Monday's review agreed for four deals, as the app saves it."""
    by_name = {r["name"]: r for r in rows}
    plan = [
        ("Kestrel Logistics - AI fluency programme", {"close": "2027-01-29", "note": "Budget moves to January"}),
        ("Millbrook Brewing - AI coaching retainer", {"close": "2027-01-29", "nextStep": "Call with their finance director"}),
        ("Oakhurst Recruitment - AI fluency programme", {"close": "2027-01-29"}),
        ("Rookery Games - Prompt clinic", {"nextStep": "Send a revised quote"}),
    ]
    agreed = {}
    for name, entry in plan:
        r = by_name[name]
        agreed["id:%d" % r["id"]] = dict(entry, on="2026-11-30", name=name, owner=r["owner"])
    return {"app": "what-moved", "kind": "agreed", "on": "2026-11-30", "agreed": agreed}


def main():
    snapshots, history = simulate()
    weekly = os.path.join(OUT, "weekly")
    days = sorted(snapshots)
    for monday in days:
        write_csv(os.path.join(weekly, "deals-%s.csv" % monday.isoformat()), HUBSPOT_HEADER, hubspot_rows(snapshots[monday]))
    rng = random.Random(SEED + 2)
    messy = os.path.join(OUT, "messy")
    os.makedirs(messy, exist_ok=True)
    for monday in days[-2:]:
        with open(os.path.join(messy, "report-%s.csv" % monday.isoformat()), "w", encoding="utf-8-sig", newline="") as f:
            f.write(salesforce_report(snapshots[monday], monday, rng))
        with open(os.path.join(messy, "pipedrive-eu-%s.csv" % monday.isoformat()), "w", encoding="utf-8", newline="") as f:
            f.write(pipedrive_eu(snapshots[monday]))
    write_csv(os.path.join(OUT, "history", "opportunity-history.csv"),
              ["Opportunity ID", "Opportunity Name", "Account Name", "Opportunity Owner", "Edit Date", "Stage", "Amount",
               "Close Date", "Created Date"], history_rows(history))
    with open(os.path.join(OUT, "agreed-2026-11-30.json"), "w", encoding="utf-8") as f:
        json.dump(last_review(snapshots[days[-1]]), f, indent=2)
        f.write("\n")
    write_csv(os.path.join(OUT, "targets-2026-q4.csv"), ["Owner", "Target"],
                        [[o, TARGETS_Q4[o]] for o in OWNERS])
    for monday, text in sponsor_tracker().items():
        path = os.path.join(OUT, "sponsors", "sponsor-tracker-%s.csv" % monday.isoformat())
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    print("wrote %d weekly exports and %d history rows; run python tools/build_app.py to refresh the app's sample" % (
        len(days), len(history)))


if __name__ == "__main__":
    main()
