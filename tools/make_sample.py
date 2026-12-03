"""Make the sample and messy input files for Order day.

Everything here is invented: the shops, suppliers, products and sales.
The generator is seeded, so running it again gives byte-identical files.

    python tools/make_sample.py

It writes:

  data/sample/   the worked example the app opens with (three shops and a
                 stockroom, four suppliers, nine weeks of sales in three
                 different export layouts, a stock count, product and
                 supplier lists and two calendar adjustments)
  data/messy/    awkward versions of the same kinds of file, used to prove
                 the import copes (semicolons, a byte order mark, title rows,
                 a total row, misspelt names, pasted notes, a wide count)
  data/templates/ empty templates with the expected columns
  data/deliveries/ a supplier's delivery note for the sample's first order, with a few
                 things wrong, for the Delivery page and the goods-in command
"""

import csv
import datetime as dt
import io
import json
import math
import os
import random
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data", "sample")
MESSY = os.path.join(ROOT, "data", "messy")
TEMPLATES = os.path.join(ROOT, "data", "templates")
DELIVERIES = os.path.join(ROOT, "data", "deliveries")

SEED = 20261203
FIRST_DAY = dt.date(2026, 10, 1)
LAST_DAY = dt.date(2026, 12, 2)  # sales run to Wednesday; the order is planned on Thursday 3 December
COUNT_DAY = LAST_DAY

SHOPS = ["High Street", "Station", "Market Hall"]
STOCKROOM = "Stockroom"

SUPPLIERS = [
    # name, email, order days, lead time, minimum order, delivers to, notes
    ("Tollgate Fudge Kitchen", "orders@tollgate-fudge.example", "Mon, Thu", 2, 120, "Each shop", "Order by 4pm"),
    ("Fernhill Wholesale", "sales@fernhill-wholesale.example", "Tue, Fri", 3, 250, "Stockroom", "Pallet slots on the next working day"),
    ("Larkspur Bakehouse", "bakes@larkspur-bakehouse.example", "Mon-Sat", 1, 30, "Each shop", "Baked overnight"),
    ("Quarry Lane Sweets", "trade@quarrylane-sweets.example", "Wed", 4, 150, "Stockroom", "Weekly van"),
]

# sku, name, category, supplier, case size, cost, price, shelf life (days), min on shelf, status,
# base units per day at High Street, season profile
PRODUCTS = [
    ("TF-SC150", "Salted caramel fudge 150g", "Fudge", "Tollgate Fudge Kitchen", 12, 2.10, 4.50, 35, 4, "Active", 6.0, "fudge"),
    ("TF-VA150", "Vanilla fudge 150g", "Fudge", "Tollgate Fudge Kitchen", 12, 1.95, 4.25, 35, 4, "Active", 3.5, "fudge"),
    ("TF-RR150", "Rum and raisin fudge 150g", "Fudge", "Tollgate Fudge Kitchen", 12, 2.10, 4.50, 35, 3, "Active", 1.5, "fudge"),
    ("TF-CO150", "Chocolate orange fudge 150g", "Fudge", "Tollgate Fudge Kitchen", 12, 2.10, 4.50, 35, 3, "Active", 2.8, "fudge"),
    ("TF-CC150", "Clotted cream fudge 150g", "Fudge", "Tollgate Fudge Kitchen", 12, 2.20, 4.75, 35, 3, "Active", 3.2, "fudge"),
    ("TF-GT300", "Fudge gift tin 300g", "Gifts", "Tollgate Fudge Kitchen", 6, 5.20, 11.00, 60, 2, "Active", 1.6, "gift-new"),
    ("FW-MC100", "Milk chocolate bar 100g", "Chocolate", "Fernhill Wholesale", 24, 0.85, 2.20, 240, 6, "Active", 5.0, "flat"),
    ("FW-DC100", "Dark chocolate 70% bar 100g", "Chocolate", "Fernhill Wholesale", 24, 0.95, 2.40, 300, 4, "Active", 2.5, "flat"),
    ("FW-HP100", "Hazelnut praline bar 100g", "Chocolate", "Fernhill Wholesale", 24, 1.05, 2.60, 240, 4, "Active", 2.0, "flat"),
    ("FW-SS100", "Sea salt caramel bar 100g", "Chocolate", "Fernhill Wholesale", 24, 1.05, 2.60, 240, 4, "Active", 2.4, "flat"),
    ("FW-CN050", "Chocolate coins net 50g", "Chocolate", "Fernhill Wholesale", 48, 0.35, 1.20, 300, 6, "Active", 3.5, "coins"),
    ("FW-HC250", "Hot chocolate tin 250g", "Gifts", "Fernhill Wholesale", 6, 3.40, 7.50, 365, 2, "Active", 1.2, "gift"),
    ("FW-TB200", "Truffle selection box 200g", "Gifts", "Fernhill Wholesale", 8, 6.20, 14.00, 180, 2, "Active", 0.9, "gift"),
    ("FW-AC001", "Chocolate advent calendar", "Gifts", "Fernhill Wholesale", 10, 4.10, 9.00, 300, 0, "End of season", 2.4, "advent"),
    ("FW-EF330", "Sparkling elderflower 330ml", "Drinks", "Fernhill Wholesale", 24, 0.62, 1.80, 270, 6, "Active", 2.6, "drinks"),
    ("FW-CS275", "Cream soda 275ml", "Drinks", "Fernhill Wholesale", 24, 0.70, 1.90, 270, 6, "Active", 2.0, "drinks"),
    ("FW-TA001", "Toffee apple lolly", "Seasonal", "Fernhill Wholesale", 30, 0.45, 1.50, 120, 0, "Discontinued", 0.0, "none"),
    ("LB-BR001", "Chocolate brownie", "Fresh", "Larkspur Bakehouse", 12, 0.95, 2.80, 4, 4, "Active", 6.5, "fresh"),
    ("LB-RM006", "Raspberry macarons (6)", "Fresh", "Larkspur Bakehouse", 6, 3.10, 7.00, 5, 2, "Active", 2.2, "fresh"),
    ("LB-PM006", "Pistachio macarons (6)", "Fresh", "Larkspur Bakehouse", 6, 3.10, 7.00, 5, 2, "Active", 1.7, "fresh"),
    ("LB-GB001", "Gingerbread biscuit", "Fresh", "Larkspur Bakehouse", 20, 0.55, 1.80, 10, 5, "Active", 3.0, "ginger"),
    ("LB-MS001", "Millionaire's shortbread slice", "Fresh", "Larkspur Bakehouse", 12, 0.90, 2.60, 5, 4, "Active", 4.0, "fresh"),
    ("QL-SL200", "Sherbet lemons 200g", "Sweets", "Quarry Lane Sweets", 12, 1.15, 2.75, 365, 4, "Active", 4.0, "sweets"),
    ("QL-RC200", "Rhubarb and custard 200g", "Sweets", "Quarry Lane Sweets", 12, 1.15, 2.75, 365, 4, "Active", 3.4, "sweets"),
    ("QL-CC200", "Cola cubes 200g", "Sweets", "Quarry Lane Sweets", 12, 1.15, 2.75, 365, 4, "Active", 3.0, "sweets"),
    ("QL-PD200", "Pear drops 200g", "Sweets", "Quarry Lane Sweets", 12, 1.10, 2.75, 365, 3, "Active", 1.6, "sweets"),
    ("QL-MH200", "Mint humbugs 200g", "Sweets", "Quarry Lane Sweets", 12, 1.10, 2.75, 365, 3, "Active", 2.2, "sweets"),
    ("QL-SB200", "Strawberry bonbons 200g", "Sweets", "Quarry Lane Sweets", 12, 1.20, 2.75, 365, 3, "Active", 2.6, "sweets"),
    ("QL-LA200", "Liquorice allsorts 200g", "Sweets", "Quarry Lane Sweets", 12, 1.25, 2.95, 365, 3, "Active", 1.4, "sweets"),
    ("QL-PB150", "Peanut brittle 150g", "Sweets", "Quarry Lane Sweets", 12, 1.40, 3.25, 270, 2, "Active", 1.3, "sweets"),
    ("QL-FC150", "Fizzy cola bottles 150g", "Sweets", "Quarry Lane Sweets", 24, 0.95, 2.25, 365, 4, "Active", 3.1, "sweets"),
    ("QL-CN006", "Candy canes (6)", "Seasonal", "Quarry Lane Sweets", 24, 0.80, 2.00, 365, 4, "Active", 2.8, "canes"),
]

# How much each shop sells relative to High Street, by category.
SHOP_SCALE = {
    "High Street": {"default": 1.0},
    "Station": {"default": 0.7, "Fresh": 1.15, "Drinks": 1.3, "Gifts": 0.6},
    "Market Hall": {"default": 0.6, "Fudge": 1.0, "Gifts": 0.9, "Fresh": 0.5},
}

# Weekday pattern (Monday first). Market Hall is closed on Sundays.
WEEKDAY = {
    "High Street": [0.8, 0.8, 0.9, 1.0, 1.2, 1.6, 0.9],
    "Station": [1.15, 1.1, 1.1, 1.15, 1.3, 0.6, 0.5],
    "Market Hall": [0.7, 0.8, 0.9, 1.0, 1.2, 1.9, 0.0],
}


def season(profile, day):
    """Multiplier for a product's season on a given day."""
    nov1 = dt.date(2026, 11, 1)
    t_nov = (day - nov1).days  # negative in October
    if profile == "fudge":
        return 1.0 + 0.35 * max(0, min(1, t_nov / 32))
    if profile == "gift":
        return 1.0 + 1.2 * max(0, min(1, t_nov / 32))
    if profile == "gift-new":
        if day < dt.date(2026, 11, 9):
            return 0.0
        return 0.8 + 1.0 * min(1, (day - dt.date(2026, 11, 9)).days / 24)
    if profile == "coins":
        if t_nov < 0:
            return 0.15
        return 0.4 + 0.9 * min(1, t_nov / 32)
    if profile == "advent":
        if day >= dt.date(2026, 12, 2):
            return 0.0
        if day == dt.date(2026, 12, 1):
            return 0.4
        return 0.5 + 1.0 * max(0, min(1, (t_nov + 31) / 60))
    if profile == "canes":
        if day < dt.date(2026, 11, 16):
            return 0.0
        return 0.7 + 0.6 * min(1, (day - dt.date(2026, 11, 16)).days / 16)
    if profile == "sweets":
        if dt.date(2026, 10, 24) <= day <= dt.date(2026, 10, 30):
            return 1.6
        if day == dt.date(2026, 10, 31):
            return 2.8
        return 1.0
    if profile == "drinks":
        return 1.0 - 0.15 * max(0, min(1, (t_nov + 31) / 62))
    if profile == "ginger":
        return 1.0 + 0.4 * max(0, min(1, t_nov / 32))
    if profile == "none":
        return 0.0
    return 1.0


def poisson(rng, lam):
    if lam <= 0:
        return 0
    if lam > 30:
        return max(0, int(round(rng.gauss(lam, math.sqrt(lam)))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def days():
    d = FIRST_DAY
    while d <= LAST_DAY:
        yield d
        d += dt.timedelta(days=1)


def simulate(rng):
    """Daily units for every shop, product and day, before export formatting."""
    sales = {}  # (shop, sku, date) -> units
    for shop in SHOPS:
        for p in PRODUCTS:
            sku, name, cat = p[0], p[1], p[2]
            base = p[10] * SHOP_SCALE[shop].get(cat, SHOP_SCALE[shop]["default"])
            for d in days():
                wd = WEEKDAY[shop][d.weekday()]
                if wd == 0:
                    continue
                mean = base * wd * season(p[11], d)
                # a little extra day-to-day variation (gamma mixing)
                if mean > 0:
                    mean *= rng.gammavariate(6.0, 1 / 6.0)
                sales[(shop, sku, d)] = poisson(rng, mean)
    # Station ran out of salted caramel fudge from Saturday 21 to Tuesday 24 November.
    for i in range(4):
        sales[("Station", "TF-SC150", dt.date(2026, 11, 21) + dt.timedelta(days=i))] = 0
    # A party order at High Street on Saturday 14 November.
    sales[("High Street", "QL-SL200", dt.date(2026, 11, 14))] += 30
    # High Street ran out of pistachio macarons on two days.
    sales[("High Street", "LB-PM006", dt.date(2026, 11, 27))] = 0
    sales[("High Street", "LB-PM006", dt.date(2026, 11, 28))] = 0
    return sales


def money(x):
    return "%.2f" % x


def write_csv(path, rows, delimiter=",", bom=False, line_end="\r\n"):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delimiter, lineterminator=line_end)
    for r in rows:
        w.writerow(r)
    text = buf.getvalue()
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(text)


def high_street_till(rng, sales):
    """Item-level till export: one row per item line on a receipt."""
    by_sku = {p[0]: p for p in PRODUCTS}
    header = ["Date", "Time", "Receipt number", "Receipt type", "Store", "Category", "SKU", "Item",
              "Variant", "Quantity", "Gross sales", "Discounts", "Net sales"]
    rows = [header]
    receipt = 1000
    for d in days():
        lines = []
        for p in PRODUCTS:
            n = sales.get(("High Street", p[0], d), 0)
            while n > 0:
                q = 1 if n == 1 else rng.choice([1, 1, 1, 2, 2, 3])
                q = min(q, n)
                lines.append((p[0], q))
                n -= q
        rng.shuffle(lines)
        i = 0
        stamped = []
        while i < len(lines):
            size = rng.choice([1, 1, 2, 2, 3, 4])
            receipt += 1
            minute = rng.randint(9 * 60, 17 * 60 + 29)
            for sku, q in lines[i:i + size]:
                stamped.append((minute, receipt, sku, q))
            i += size
        stamped.sort()
        for minute, rec, sku, q in stamped:
            p = by_sku[sku]
            item, variant = split_variant(p[1])
            gross = p[6] * q
            disc = 0.0
            if rng.random() < 0.04:
                disc = round(gross * 0.1, 2)
            rows.append([d.strftime("%d/%m/%Y"), "%02d:%02d" % (minute // 60, minute % 60), "1-%05d" % rec,
                         "Sale", "High Street", p[2], sku, item, variant, str(q), money(gross),
                         money(disc), money(gross - disc)])
        # the odd refund
        if rng.random() < 0.12 and stamped:
            minute, rec, sku, q = stamped[rng.randrange(len(stamped))]
            p = by_sku[sku]
            item, variant = split_variant(p[1])
            receipt += 1
            rows.append([d.strftime("%d/%m/%Y"), "17:4%d" % rng.randint(0, 9), "1-%05d" % receipt, "Refund",
                         "High Street", p[2], sku, item, variant, "1", money(-p[6]), "0.00", money(-p[6])])
    return rows


def split_variant(name):
    parts = name.rsplit(" ", 1)
    if len(parts) == 2 and (parts[1].endswith("g") or parts[1].endswith("ml")) and parts[1][0].isdigit():
        return parts[0], parts[1]
    return name, ""


def station_summary(sales):
    """Daily summary export: one row per product sold per day, no rows for zero sales."""
    rows = [["Date", "Location", "SKU", "Product", "Units sold", "Net sales"]]
    for d in days():
        for p in PRODUCTS:
            n = sales.get(("Station", p[0], d), 0)
            if n:
                rows.append([d.isoformat(), "Station Rd", p[0], p[1], str(n), "£" + money(n * p[6])])
    return rows


# How the Market Hall manager spells things in their own sheet.
MARKET_NAMES = {
    "TF-SC150": "Salted Caramel Fudge",
    "TF-VA150": "Vanilla Fudge",
    "TF-RR150": "Rum & Raisin Fudge",
    "TF-CO150": "Choc Orange Fudge",
    "TF-CC150": "Clotted Cream Fudge",
    "TF-GT300": "Fudge Gift Tin",
    "FW-MC100": "Milk Choc Bar",
    "FW-DC100": "Dark Choc 70%",
    "FW-HP100": "Hazelnut Praline Bar",
    "FW-SS100": "Sea Salt Caramel Bar",
    "FW-CN050": "Choc Coins",
    "FW-HC250": "Hot Chocolate Tin",
    "FW-TB200": "Truffle Box",
    "FW-AC001": "Advent Calendar",
    "FW-EF330": "Elderflower Can",
    "FW-CS275": "Cream Soda",
    "LB-BR001": "Brownie",
    "LB-RM006": "Raspberry Macarons",
    "LB-PM006": "Pistachio Macarons",
    "LB-GB001": "Gingerbread",
    "LB-MS001": "Millionaires Shortbread",
    "QL-SL200": "Sherbet Lemons",
    "QL-RC200": "Rhubarb & Custard",
    "QL-CC200": "Cola Cubes",
    "QL-PD200": "Pear Drops",
    "QL-MH200": "Mint Humbugs",
    "QL-SB200": "Strawberry Bonbons",
    "QL-LA200": "Liquorice Allsorts",
    "QL-PB150": "Peanut Brittle",
    "QL-FC150": "Fizzy Cola Bottles",
    "QL-CN006": "Candy Canes",
}


def market_sheet(sales):
    """A hand-kept sheet: one row per product, one column per day, no SKUs."""
    ds = list(days())
    header = ["Product"] + [d.strftime("%a ") + d.strftime("%d/%m/%Y") for d in ds] + ["Total"]
    rows = [["Market Hall daily sales"], header]
    for p in PRODUCTS:
        if p[0] not in MARKET_NAMES:
            continue
        line = [MARKET_NAMES[p[0]]]
        total = 0
        for d in ds:
            if d.weekday() == 6:
                line.append("")  # closed on Sundays
            else:
                n = sales.get(("Market Hall", p[0], d), 0)
                total += n
                line.append(str(n))
        line.append(str(total))
        rows.append(line)
    return rows


def stock_count(rng, sales):
    """Stock count taken after close on Wednesday 2 December, with batches for dated lines."""
    rows = [["Location", "SKU", "Product", "On hand", "Best before", "On order", "Counted"]]
    count = COUNT_DAY.isoformat()
    special = {
        ("High Street", "TF-SC150"): [(7, 27)],
        ("Station", "TF-SC150"): [(15, 30)],
        ("Market Hall", "TF-SC150"): [(19, 25), (12, 33)],
        ("Market Hall", "TF-RR150"): [(26, 21)],
        ("High Street", "TF-RR150"): [(2, 29)],
        ("Station", "LB-RM006"): [(13, 2)],
        ("High Street", "LB-RM006"): [(2, 2)],
        ("Market Hall", "LB-RM006"): [(1, 1)],
        ("High Street", "TF-GT300"): [(3, 52)],
        ("Market Hall", "TF-GT300"): [(10, 50)],
        ("Station", "TF-GT300"): [(5, 55)],
        ("High Street", "LB-BR001"): [(6, 2)],
        ("Station", "LB-BR001"): [(4, 1), (6, 3)],
        ("Market Hall", "LB-BR001"): [(9, 2)],
        # a slip of the finger: 24 typed as 240, which the checks should catch
        ("Station", "FW-DC100"): [(240, 200)],
    }
    # a line missed off the Market Hall count, which the checks should also catch
    missed = {("Market Hall", "QL-PB150")}
    by_shop_sku = {}
    for shop in SHOPS:
        for p in PRODUCTS:
            sku = p[0]
            if p[9] == "Discontinued" or (shop, sku) in missed:
                continue
            if (shop, sku) in special:
                batches = special[(shop, sku)]
            else:
                recent = [sales.get((shop, sku, LAST_DAY - dt.timedelta(days=i)), 0) for i in range(14)]
                rate = sum(recent) / 14.0
                life = p[7]
                if p[9] == "End of season":
                    on_hand = rng.randint(2, 6)
                elif life <= 10:
                    # fresh bakes: about a day's worth left at close
                    on_hand = int(round(rate * rng.uniform(0.4, 1.4)))
                else:
                    on_hand = int(round(rate * rng.uniform(2.0, 8.0)))
                if life <= 5:
                    bb = rng.randint(1, 3)
                elif life <= 10:
                    bb = rng.randint(3, 7)
                else:
                    bb = rng.randint(min(20, life - 5), life - 2)
                batches = [(on_hand, bb)]
            by_shop_sku[(shop, sku)] = batches
    # Larkspur delivers Thursday morning: Wednesday's order is still on its way at count time.
    on_order = {("High Street", "LB-BR001"): 12, ("Station", "LB-BR001"): 12, ("High Street", "LB-MS001"): 12}
    for shop in SHOPS:
        for p in PRODUCTS:
            key = (shop, p[0])
            if key not in by_shop_sku:
                continue
            first = True
            for qty, bb in by_shop_sku[key]:
                life = p[7]
                best = (COUNT_DAY + dt.timedelta(days=bb)).strftime("%d/%m/%Y") if life <= 90 else ""
                oo = on_order.get(key, "") if first else ""
                rows.append([shop, p[0], p[1], str(qty), best, str(oo) if oo != "" else "", count])
                first = False
    # The stockroom holds the bulk lines.
    stockroom = {
        "FW-MC100": 70, "FW-DC100": 30, "FW-HP100": 18, "FW-SS100": 10, "FW-CN050": 40,
        "FW-HC250": 8, "FW-TB200": 6, "FW-AC001": 14, "FW-EF330": 48, "FW-CS275": 20, "FW-TA001": 36,
        "QL-SL200": 30, "QL-RC200": 18, "QL-CC200": 26, "QL-PD200": 22, "QL-MH200": 8,
        "QL-SB200": 20, "QL-LA200": 14, "QL-PB150": 12, "QL-FC150": 30, "QL-CN006": 20,
    }
    for p in PRODUCTS:
        if p[0] in stockroom:
            rows.append([STOCKROOM, p[0], p[1], str(stockroom[p[0]]), "", "", count])
    return rows


def products_file():
    rows = [["SKU", "Product", "Category", "Supplier", "Case size", "Cost price", "Sell price",
             "Shelf life (days)", "Min on shelf", "Status"]]
    for p in PRODUCTS:
        rows.append([p[0], p[1], p[2], p[3], str(p[4]), money(p[5]), money(p[6]), str(p[7]), str(p[8]), p[9]])
    return rows


def suppliers_file():
    rows = [["Supplier", "Email", "Order days", "Lead time (days)", "Minimum order", "Delivers to", "Notes"]]
    for s in SUPPLIERS:
        rows.append([s[0], s[1], s[2], str(s[3]), "£%d" % s[4], s[5], s[6]])
    return rows


def adjustments_file():
    return [
        ["From", "To", "Shop", "Applies to", "Change", "Note"],
        ["12/12/2026", "24/12/2026", "All", "All", "+30%", "Christmas rush"],
        ["12/12/2026", "24/12/2026", "All", "Gifts", "+40%", "Gift buying peaks"],
        ["07/12/2026", "07/12/2026", "Market Hall", "All", "Closed", "Hall closed for a private event"],
    ]


def messy_files(rng, sales):
    """Awkward versions of the same kinds of file."""
    # 1. A Station export saved by a spreadsheet set to semicolons, with a title, totals and typos.
    rows = [["Sales by item"], ["Period: 01/11/2026 - 30/11/2026"], [],
            ["Date", "Store", "Item name", "Qty", "Net sales"]]
    names = {
        "TF-SC150": "Fudge, salted caramel 150 g",
        "TF-VA150": "Vanila fudge 150g",
        "LB-BR001": "Choc brownie",
        "QL-RC200": "Rhubarb & custard 200g",
        "FW-EF330": "Sparkling Elderflower 330 ml",
    }
    total = 0.0
    d = dt.date(2026, 11, 1)
    while d <= dt.date(2026, 11, 30):
        for sku, nm in names.items():
            n = sales.get(("Station", sku, d), 0)
            if n:
                price = next(p[6] for p in PRODUCTS if p[0] == sku)
                total += n * price
                rows.append([d.strftime("%d/%m/%Y"), "Station Road", nm, str(n), "£" + ("%.2f" % (n * price)).replace(".", ",")])
        if d.day == 10:
            rows.append([])
        d += dt.timedelta(days=1)
    rows.append(["15/11/2026", "Station Road", "Gift voucher £10", "1", "£10,00"])
    rows.append(["32/11/2026", "Station Road", "Choc brownie", "2", "£5,60"])
    rows.append(["18/11/2026", "Station Road", "Choc brownie", "two", "£5,60"])
    rows.append(["Total", "", "", "", "£" + ("%.2f" % total).replace(".", ",")])
    write_csv(os.path.join(MESSY, "station-semicolons-with-totals.csv"), rows, delimiter=";", bom=True)

    # 2. A stock count typed into a phone's notes app, then pasted.
    lines = [
        "High St count Wed night",
        "",
        "salted caramel fudge - 7",
        "Vanilla fudge: 11",
        "rum n raisin fudge 2",
        "Brownies x6",
        "Milk choc bar 100g  14",
        "sherbet lemons 9",
        "mystery jar of buttons 3",
        "pear drops",
    ]
    with open(os.path.join(MESSY, "stock-count-pasted-from-phone.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # 3. A wide stock sheet: one column per shop.
    rows = [["Product", "High St", "Station Rd", "Market Hall", "Stockroom"]]
    for p in PRODUCTS[:12]:
        rows.append([p[1], str(rng.randint(0, 20)), str(rng.randint(0, 20)), "", str(rng.randint(0, 40))])
    rows.append(["", "", "", "", ""])
    rows.append(["Total", "", "", "", ""])
    write_csv(os.path.join(MESSY, "stock-wide-one-column-per-shop.csv"), rows)

    # 4. An online shop's order export: order-level fields only on the first line of each order.
    rows = [["Name", "Email", "Financial Status", "Created at", "Lineitem quantity", "Lineitem name",
             "Lineitem price", "Lineitem sku", "Cancelled at"]]
    order = 2001
    d = dt.date(2026, 11, 20)
    while d <= dt.date(2026, 12, 2):
        for _ in range(rng.randint(1, 3)):
            order += 1
            items = rng.sample(PRODUCTS[:16], rng.randint(1, 3))
            status = rng.choice(["paid", "paid", "paid", "refunded"])
            cancelled = ""
            for j, p in enumerate(items):
                first = j == 0
                rows.append(["#%d" % order, "customer%d@example.com" % order if first else "",
                             status if first else "",
                             (d.isoformat() + " 1%d:2%d:05 +0000" % (rng.randint(0, 9), rng.randint(0, 9))),
                             str(rng.randint(1, 2)), p[1], money(p[6]), p[0], cancelled])
        d += dt.timedelta(days=1)
    write_csv(os.path.join(MESSY, "online-shop-orders-export.csv"), rows)

    # 5. A product list with different column names, currency symbols and a missing case size.
    rows = [["Item code", "Description", "Supplier name", "Pack qty", "Unit cost", "Best before (days)"]]
    for p in PRODUCTS[:8]:
        rows.append([p[0], p[1], p[3], "" if p[0] == "TF-RR150" else "%d x 1" % p[4], "£" + money(p[5]), str(p[7])])
    write_csv(os.path.join(MESSY, "products-other-columns.csv"), rows, line_end="\n")

    # 6. Not a spreadsheet at all.
    with open(os.path.join(MESSY, "not-a-spreadsheet.bin"), "wb") as f:
        f.write(bytes(rng.randrange(256) for _ in range(600)))


def excel_serial(d):
    return (d - dt.date(1899, 12, 30)).days


def write_xlsx(path, sheets):
    """A minimal Excel workbook: shared strings, numbers, and dates stored as serial
    numbers with a date format, the way spreadsheet programs save them."""
    strings = []
    index = {}

    def sid(s):
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]

    def col(n):
        out = ''
        n += 1
        while n:
            n, r = divmod(n - 1, 26)
            out = chr(65 + r) + out
        return out

    sheet_xml = []
    for name, rows in sheets:
        body = []
        for ri, row in enumerate(rows):
            cells = []
            for ci, v in enumerate(row):
                ref = col(ci) + str(ri + 1)
                if v is None or v == '':
                    continue
                if isinstance(v, dt.date):
                    cells.append('<c r="%s" s="1"><v>%d</v></c>' % (ref, excel_serial(v)))
                elif isinstance(v, (int, float)):
                    cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                else:
                    cells.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sid(str(v))))
            body.append('<row r="%d">%s</row>' % (ri + 1, ''.join(cells)))
        sheet_xml.append('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                         '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                         '<sheetData>%s</sheetData></worksheet>' % ''.join(body))
    ns = 'http://schemas.openxmlformats.org'
    files = {
        '[Content_Types].xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="%s/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        % ns + ''.join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1)
                       for i in range(len(sheets))) + '</Types>',
        '_rels/.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s/package/2006/relationships">'
        '<Relationship Id="rId1" Type="%s/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>' % (ns, ns),
        'xl/workbook.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="%s/spreadsheetml/2006/main" '
        'xmlns:r="%s/officeDocument/2006/relationships"><sheets>' % (ns, ns) + ''.join(
            '<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (escape(n), i + 1, i + 1) for i, (n, _) in enumerate(sheets)) + '</sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="%s/package/2006/relationships">' % ns + ''.join(
            '<Relationship Id="rId%d" Type="%s/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, ns, i + 1)
            for i in range(len(sheets))) +
        '<Relationship Id="rId90" Type="%s/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '<Relationship Id="rId91" Type="%s/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>' % (ns, ns),
        'xl/styles.xml': '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="%s/spreadsheetml/2006/main">'
        '<numFmts count="1"><numFmt numFmtId="164" formatCode="ddd dd/mm/yyyy"/></numFmts>'
        '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="1"><fill><patternFill patternType="none"/></fill></fills>'
        '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0"/></cellStyleXfs>'
        '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" applyNumberFormat="1"/></cellXfs>'
        '</styleSheet>' % ns,
    }
    for i, x in enumerate(sheet_xml):
        files['xl/worksheets/sheet%d.xml' % (i + 1)] = x
    files['xl/sharedStrings.xml'] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<sst xmlns="%s/spreadsheetml/2006/main" count="%d" uniqueCount="%d">' % (ns, len(strings), len(strings)) +
                                     ''.join('<si><t xml:space="preserve">%s</t></si>' % escape(s) for s in strings) + '</sst>')
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 2, 18, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])


def market_sheet_xlsx(sales):
    """The Market Hall sheet as the manager's spreadsheet saves it: real dates in the header."""
    ds = list(days())
    rows = [['Market Hall daily sales'], ['Product'] + ds + ['Total']]
    for p in PRODUCTS:
        if p[0] not in MARKET_NAMES:
            continue
        line = [MARKET_NAMES[p[0]]]
        total = 0
        for d in ds:
            if d.weekday() == 6:
                line.append('')
            else:
                n = sales.get(("Market Hall", p[0], d), 0)
                total += n
                line.append(n)
        line.append(total)
        rows.append(line)
    return rows


def delivery_note():
    """The Tollgate delivery as the supplier's note lists it, made from the sample plan's own
    order with a few things wrong: a case short, a line missing with a swap sent instead,
    and a price rise. The app opens its Delivery page with this note loaded."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, 'companion'))
    from order_day import model as M
    names = ["high-street-till-items.csv", "station-daily-summary.csv", "market-hall-sheet.csv", "stock-count.csv",
             "products.csv", "suppliers.csv", "adjustments.csv"]
    files = [{'name': n, 'text': open(os.path.join(SAMPLE, n), encoding='utf-8').read()} for n in names]
    result = M.run(files, {'planDate': '2026-12-03'})
    order = next(o for o in result['orders'] if o['name'] == 'Tollgate Fudge Kitchen')
    by_sku = {p[0]: p for p in PRODUCTS}
    rows = [['Tollgate Fudge Kitchen: delivery note DN-4471'], ['Delivered ' + M.long_day(order['sched']['delivery'])], [],
            ['Item code', 'Description', 'Deliver to', 'Cases', 'Case price', 'Best before']]
    missing = None
    for line in order['lines']:
        cases = line['cases']
        price = by_sku[line['sku']][5]
        if line['sku'] == 'TF-SC150' and line['shopName'] == 'High Street':
            cases -= 1  # a case short
            price = 2.25  # and a price rise
        if missing is None and line['shopName'] == 'Station' and line['sku'] == 'TF-CC150':
            missing = line  # not sent: vanilla came instead
            continue
        best = (dt.date(2026, 12, 5) + dt.timedelta(days=33)).strftime('%d/%m/%Y')
        rows.append([line['sku'], line['name'], line['shopName'], str(cases), '%.2f' % (price * line['caseSize']), best])
    if missing is not None:
        rows.append(['TF-VA150', 'Vanilla fudge 150g', 'Station', str(missing['cases']), '%.2f' % (1.95 * 12), ''])
    rows.append(['', 'Carriage', '', '', '0.00', ''])
    rows.append(['', 'Total', '', '', '', ''])
    os.makedirs(DELIVERIES, exist_ok=True)
    write_csv(os.path.join(DELIVERIES, 'delivery-note-tollgate.csv'), rows)


def templates():
    write_csv(os.path.join(TEMPLATES, "template-sales.csv"),
              [["Date", "Shop", "SKU", "Product", "Units sold"],
               ["02/12/2026", "High Street", "TF-SC150", "Salted caramel fudge 150g", "6"]])
    write_csv(os.path.join(TEMPLATES, "template-stock-count.csv"),
              [["Shop", "SKU", "Product", "On hand", "Best before", "On order"],
               ["High Street", "TF-SC150", "Salted caramel fudge 150g", "7", "29/12/2026", ""]])
    write_csv(os.path.join(TEMPLATES, "template-products.csv"),
              [["SKU", "Product", "Category", "Supplier", "Case size", "Cost price", "Shelf life (days)",
                "Min on shelf", "Status"],
               ["TF-SC150", "Salted caramel fudge 150g", "Fudge", "Tollgate Fudge Kitchen", "12", "2.10", "35", "4",
                "Active"]])
    write_csv(os.path.join(TEMPLATES, "template-suppliers.csv"),
              [["Supplier", "Email", "Order days", "Lead time (days)", "Minimum order", "Delivers to"],
               ["Tollgate Fudge Kitchen", "orders@example.com", "Mon, Thu", "2", "120", "Each shop"]])
    write_csv(os.path.join(TEMPLATES, "template-adjustments.csv"),
              [["From", "To", "Shop", "Applies to", "Change", "Note"],
               ["12/12/2026", "24/12/2026", "All", "All", "+30%", "Christmas rush"]])


def main():
    for d in (SAMPLE, MESSY, TEMPLATES):
        os.makedirs(d, exist_ok=True)
    rng = random.Random(SEED)
    sales = simulate(rng)
    write_csv(os.path.join(SAMPLE, "high-street-till-items.csv"), high_street_till(rng, sales))
    write_csv(os.path.join(SAMPLE, "station-daily-summary.csv"), station_summary(sales), bom=True)
    write_csv(os.path.join(SAMPLE, "market-hall-sheet.csv"), market_sheet(sales))
    write_csv(os.path.join(SAMPLE, "stock-count.csv"), stock_count(rng, sales))
    write_csv(os.path.join(SAMPLE, "products.csv"), products_file())
    write_csv(os.path.join(SAMPLE, "suppliers.csv"), suppliers_file())
    write_csv(os.path.join(SAMPLE, "adjustments.csv"), adjustments_file())
    delivery_note()
    manifest = {
        "about": "An invented three-shop sweet shop with a stockroom. Every name and number is made up.",
        "planDate": "2026-12-03",
        "files": ["high-street-till-items.csv", "station-daily-summary.csv", "market-hall-sheet.csv",
                  "stock-count.csv", "products.csv", "suppliers.csv", "adjustments.csv"],
        "deliveryNote": "delivery-note-tollgate.csv",
        "seed": SEED,
    }
    with open(os.path.join(SAMPLE, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
        f.write("\n")
    messy_files(rng, sales)
    write_xlsx(os.path.join(MESSY, 'market-hall-sheet.xlsx'), [('Daily sales', market_sheet_xlsx(sales)), ('Notes', [])])
    templates()


if __name__ == "__main__":
    main()
