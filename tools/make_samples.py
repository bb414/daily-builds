"""Make the sample files: one invented investor's exports, 2022 to December 2026.

Every holding, price, rate and account here is invented. The files are laid out
the way common UK brokers, a share plan administrator and a crypto exchange lay
out their exports, so the readers are tested on realistic shapes. The run is
seeded, so it writes the same files every time.

    python tools/make_samples.py
"""
import csv
import zipfile
import io
import json
import math
import os
import random
from datetime import date, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(ROOT, "data", "sample")
MESSY = os.path.join(ROOT, "data", "messy")
TEMPLATES = os.path.join(ROOT, "data", "templates")

rng = random.Random(104)
START, END = date(2021, 12, 1), date(2026, 12, 4)


def isin(base):
    """Add the check digit to an 11-character ISIN stem (Luhn on the digit string)."""
    digits = "".join(str(int(c, 36)) for c in base)
    total, double = 0, True
    for ch in reversed(digits):
        d = int(ch)
        if double:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        double = not double
    return base + str((10 - total % 10) % 10)


def business_days(a, b):
    d = a
    while d <= b:
        if d.weekday() < 5:
            yield d
        d += timedelta(days=1)


DAYS = list(business_days(START, END))


def walk(start, end, vol, jumps=()):
    """A seeded random walk of prices, one per business day, bent gently so it
    finishes at a plausible price (a pure random walk can wander anywhere)."""
    out, p = {}, start
    for d in DAYS:
        for jd, factor in jumps:
            if d == jd:
                p *= factor
        p *= math.exp(vol / math.sqrt(252) * rng.gauss(0, 1))
        out[d] = p
    k = math.log(end / out[DAYS[-1]])
    n = len(DAYS) - 1
    return {d: v * math.exp(k * i / n) for i, (d, v) in enumerate(out.items())}


def on_or_after(d):
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def on_or_before(d):
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


SPLIT_DAY = date(2025, 6, 16)
usd = walk(1.22, 1.33, 0.07)                 # US dollars to one pound
hbrl = walk(3.90, 5.35, 0.22)                # Harbour Rail plc, pounds
ksmi = walk(150.0, 58.0, 0.36, [(SPLIT_DAY, 0.25)])   # Kestrel Semiconductor, dollars, 4-for-1 split
mgei = walk(2.18, 3.02, 0.12)                # Meridian Global Equity Index fund, pounds
lrks = walk(58.0, 84.0, 0.28)                # Larkspur Systems, dollars
ostr = walk(31.0, 9.5, 0.45)                 # Ostler Robotics, dollars
fnwk = walk(5.40, 6.60, 0.18)                # Fenwick Water plc, pounds
btc = walk(31000.0, 71000.0, 0.50)           # bitcoin, pounds
eth = walk(2600.0, 2450.0, 0.60)             # ether, pounds

ISIN = {
    "HBRL": isin("GB00BHRBR10"), "KSMI": isin("US498573104"), "MGEI": isin("GB00B4MGEI2"),
    "LRKS": isin("US519740301"), "OSTR": isin("US688440108"), "FNWK": isin("GB00B0FNWK5"),
}
NAMES = {
    "HBRL": "Harbour Rail plc", "KSMI": "Kestrel Semiconductor Inc", "MGEI": "Meridian Global Equity Index Fund Acc",
    "LRKS": "Larkspur Systems Inc", "OSTR": "Ostler Robotics Corp", "FNWK": "Fenwick Water plc",
}


def px(series, d):
    return series[on_or_before(d)]


def r2(x):
    return math.floor(abs(x) * 100 + 0.5 + 1e-7) / 100 * (1 if x >= 0 else -1)


def write(path, text, bom=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(text)


def csv_text(header, rows, delim=",", quote_all=False):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=delim, lineterminator="\r\n", quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL)
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def stamp(d, hh=None):
    hh = hh if hh is not None else rng.randint(8, 15)
    return "%s %02d:%02d:%02d" % (d.isoformat(), hh, rng.randint(0, 59), rng.randint(0, 59))


# --------------------------------------------------------------------------
# 1. Trading 212-style general account: UK shares in pence, US shares with an
#    exchange rate and pound totals, a monthly fund purchase, dividends, a split.
# --------------------------------------------------------------------------
T212_HEAD = ["Action", "Time", "ISIN", "Ticker", "Name", "No. of shares", "Price / share", "Currency (Price / share)",
             "Exchange rate", "Result", "Currency (Result)", "Total", "Currency (Total)", "Withholding tax",
             "Currency (Withholding tax)", "Stamp duty reserve tax", "Currency (Stamp duty reserve tax)", "Notes", "ID",
             "Currency conversion fee", "Currency (Currency conversion fee)"]
t212 = []
oid = [400100]


def t212_trade(d, tk, side, qty, hh=None):
    oid[0] += rng.randint(3, 40)
    if tk in ("HBRL",):
        price_gbp = px(hbrl, d)
        price, pccy, fx = round(price_gbp * 100, 2), "GBX", "100.00"
        gross = qty * price / 100
        sdrt = r2(gross * 0.005) if side == "buy" else 0.0
        conv = 0.0
    elif tk == "MGEI":
        price = round(px(mgei, d), 4)
        pccy, fx = "GBP", "1.00"
        gross = qty * price
        sdrt, conv = 0.0, 0.0
    else:  # KSMI in dollars
        rate = round(px(usd, d), 4)
        price = round(px(ksmi, d), 2)
        pccy, fx = "USD", "%.4f" % rate
        gross = qty * price / rate
        sdrt = 0.0
        conv = r2(gross * 0.0015)
    fees = sdrt + conv
    total = r2(gross + fees) if side == "buy" else r2(gross - fees)
    t212.append({"Action": "Market buy" if side == "buy" else "Market sell", "Time": stamp(d, hh), "ISIN": ISIN[tk], "Ticker": tk,
                 "Name": NAMES[tk], "No. of shares": ("%.10f" % qty).rstrip("0").rstrip("."), "Price / share": "%.2f" % price if pccy != "GBP" else "%.4f" % price,
                 "Currency (Price / share)": pccy, "Exchange rate": fx, "Total": "%.2f" % total, "Currency (Total)": "GBP",
                 "Stamp duty reserve tax": "%.2f" % sdrt if sdrt else "", "Currency (Stamp duty reserve tax)": "GBP" if sdrt else "",
                 "ID": "EOF%d" % oid[0], "Currency conversion fee": "%.2f" % conv if conv else "", "Currency (Currency conversion fee)": "GBP" if conv else "",
                 "_d": d})


def t212_cash(d, action, amount, tk=None, notes=""):
    oid[0] += 7
    row = {"Action": action, "Time": stamp(d, 7), "Total": "%.2f" % amount, "Currency (Total)": "GBP", "ID": "CSH%d" % oid[0], "Notes": notes, "_d": d}
    if tk:
        row.update({"ISIN": ISIN[tk], "Ticker": tk, "Name": NAMES[tk]})
    t212.append(row)


# Monthly fund purchases on the 15th (or the next working day) of £250 from May 2023.
d = date(2023, 5, 15)
while d <= date(2026, 11, 30):
    dd = on_or_after(d)
    t212_cash(dd - timedelta(days=1), "Deposit", 250.00, notes="Bank transfer")
    units = round(250.0 / px(mgei, dd), 6)
    t212_trade(dd, "MGEI", "buy", units, 10)
    m = d.month + 1
    d = date(d.year + (m > 12), (m - 1) % 12 + 1, 15)

t212_trade(date(2023, 5, 10), "HBRL", "buy", 300)
t212_trade(date(2023, 8, 22), "KSMI", "buy", 12)
t212_trade(date(2023, 11, 7), "HBRL", "buy", 150)
t212_trade(date(2024, 2, 20), "KSMI", "buy", 8)
t212_trade(date(2024, 2, 27), "HBRL", "sell", 60)                 # 2023-24: small gain
t212_trade(date(2024, 9, 12), "HBRL", "sell", 120)                # 2024-25, before 30 October
t212_trade(date(2024, 9, 26), "HBRL", "buy", 50)                  # 14 days later: 30-day rule
t212_trade(date(2025, 3, 4), "KSMI", "buy", 6)
# The split: 4 new shares for each old one (Trading 212 shows it as a close and an open line).
pre = 12 + 8 + 6
t212.append({"Action": "Stock split close", "Time": stamp(SPLIT_DAY, 6), "ISIN": ISIN["KSMI"], "Ticker": "KSMI", "Name": NAMES["KSMI"], "No. of shares": str(pre), "ID": "SPL%d" % 1, "_d": SPLIT_DAY})
t212.append({"Action": "Stock split open", "Time": stamp(SPLIT_DAY, 6), "ISIN": ISIN["KSMI"], "Ticker": "KSMI", "Name": NAMES["KSMI"], "No. of shares": str(pre * 4), "ID": "SPL%d" % 2, "_d": SPLIT_DAY})
t212_trade(date(2025, 11, 18), "KSMI", "sell", 90)                # 2025-26: post-split shares, pool spans two brokers
t212_trade(date(2026, 1, 8), "MGEI", "sell", 420)                 # 2025-26: the monthly purchase a week later is matched first
t212_trade(date(2026, 2, 10), "HBRL", "sell", 180)                # 2025-26: sold here, bought back in the ISA (bed and ISA)
t212_trade(date(2026, 5, 19), "KSMI", "sell", 10)                 # 2026-27 so far
for q, (y, m, dd_) in [(1.85, (2024, 6, 3)), (2.10, (2024, 12, 2)), (2.40, (2025, 6, 2)), (2.65, (2025, 12, 1)), (2.20, (2026, 6, 1))]:
    t212_cash(date(y, m, dd_), "Dividend (Dividend)", round(q * 3.9, 2), "HBRL")
t212_cash(date(2025, 3, 31), "Interest on cash", 3.12)
t212.sort(key=lambda r: (r["_d"], r["Time"]))

# The broker's own "Result" on each sale: its average purchase price in this account
# (before fees) against the sale value. It knows nothing of other accounts or the 30-day rule.
avg = {}
for r in t212:
    tk, act = r.get("Ticker"), r["Action"]
    if not tk:
        continue
    q, val = float(r.get("No. of shares") or 0), 0.0
    held, cost = avg.get(tk, (0.0, 0.0))
    fees = float(r.get("Stamp duty reserve tax") or 0) + float(r.get("Currency conversion fee") or 0)
    if act == "Market buy":
        avg[tk] = (held + q, cost + float(r["Total"]) - fees)
    elif act == "Market sell":
        gross = float(r["Total"]) + fees
        r["Result"] = "%.2f" % (gross - cost / held * q)
        r["Currency (Result)"] = "GBP"
        avg[tk] = (held - q, cost - cost / held * q)
    elif act == "Stock split open":
        avg[tk] = (q, cost)


def t212_rows(rows):
    return [[r.get(h, "") for h in T212_HEAD] for r in rows]


cut_a = [r for r in t212 if r["_d"] <= date(2025, 6, 30)]
cut_b = [r for r in t212 if r["_d"] >= date(2025, 4, 1)]   # overlaps April to June 2025
write(os.path.join(SAMPLE, "gia-main-2023-2025.csv"), csv_text(T212_HEAD, t212_rows(cut_a)))
write(os.path.join(SAMPLE, "gia-main-2025-2026.csv"), csv_text(T212_HEAD, t212_rows(cut_b)))

# What the account holds at the end of November 2026, for the check against the files.
hold = {}
for r in t212:
    if r["_d"] > date(2026, 11, 30) or not r.get("Ticker"):
        continue
    q = float(r.get("No. of shares") or 0)
    if r["Action"] == "Market buy":
        hold[r["Ticker"]] = hold.get(r["Ticker"], 0) + q
    elif r["Action"] == "Market sell":
        hold[r["Ticker"]] = hold.get(r["Ticker"], 0) - q
    elif r["Action"] == "Stock split close":
        hold[r["Ticker"]] = hold.get(r["Ticker"], 0) - q
    elif r["Action"] == "Stock split open":
        hold[r["Ticker"]] = hold.get(r["Ticker"], 0) + q
pos_rows = []
for tk in ("HBRL", "KSMI", "MGEI"):
    q = round(hold[tk], 6)
    last = date(2026, 11, 30)
    price = px(hbrl, last) if tk == "HBRL" else px(mgei, last) if tk == "MGEI" else px(ksmi, last) / px(usd, last)
    pos_rows.append([tk, ISIN[tk], NAMES[tk], ("%.6f" % q).rstrip("0").rstrip("."), "%.2f" % (q * price)])
write(os.path.join(SAMPLE, "gia-main-positions-2026-11-30.csv"), csv_text(["Ticker", "ISIN", "Name", "Quantity", "Value (GBP)"], pos_rows))

# --------------------------------------------------------------------------
# 2. Interactive Brokers activity statement: US shares in dollars only, a split
#    in the corporate actions section, and instrument details with ISINs.
# --------------------------------------------------------------------------
ib_trades = [(date(2024, 1, 16), "KSMI", 10), (date(2024, 10, 8), "KSMI", 5), (date(2024, 5, 14), "OSTR", 60),
             (date(2025, 1, 21), "OSTR", -60), (date(2025, 5, 6), "OSTR", 80), (date(2025, 12, 9), "OSTR", -80),
             (date(2025, 9, 2), "KSMI", 16)]
ib_trades.sort()
# The broker's "Realized P/L" on each sale: first in, first out, in dollars, with
# commissions, within this account only. (Only Ostler Robotics is sold here.)
lots, ib_rows = {}, []
for d, tk, q in ib_trades:
    price = round(px(ksmi if tk == "KSMI" else ostr, d), 2)
    fee = -round(max(1.0, abs(q) * 0.005), 2)
    proceeds = round(-q * price, 2)
    book = lots.setdefault(tk, [])
    realised = 0.0
    if q > 0:
        book.append([q, -proceeds - fee])
    else:
        left, basis = -q, 0.0
        while left > 1e-9 and book:
            n, b = book[0]
            take = min(n, left)
            basis += b * take / n
            book[0] = [n - take, b - b * take / n]
            if book[0][0] <= 1e-9:
                book.pop(0)
            left -= take
        realised = round(proceeds + fee - basis, 2)
    ib_rows.append((d, tk, q, price, fee, proceeds, realised))
lines = []
w = lambda *cells: lines.append(",".join('"%s"' % c if ("," in str(c)) else str(c) for c in cells))
w("Statement", "Header", "Field Name", "Field Value")
w("Statement", "Data", "BrokerName", "Sample Broker")
w("Statement", "Data", "Title", "Activity Statement")
w("Statement", "Data", "Period", "January 1, 2024 - November 28, 2026")
w("Account Information", "Header", "Field Name", "Field Value")
w("Account Information", "Data", "Name", "Sample Investor")
w("Account Information", "Data", "Account Type", "Individual")
w("Account Information", "Data", "Base Currency", "GBP")
w("Trades", "Header", "DataDiscriminator", "Asset Category", "Currency", "Symbol", "Date/Time", "Quantity", "T. Price", "C. Price", "Proceeds", "Comm/Fee", "Basis", "Realized P/L", "MTM P/L", "Code")
for d, tk, q, price, fee, proceeds, realised in ib_rows:
    w("Trades", "Data", "Order", "Stocks", "USD", tk, "%s, %02d:%02d:%02d" % (d.isoformat(), rng.randint(14, 20), rng.randint(0, 59), rng.randint(0, 59)),
      q, "%.2f" % price, "%.2f" % (price * 1.003), "%.2f" % proceeds, "%.2f" % fee, "%.2f" % (-proceeds - fee), "%.2f" % realised, "0", "O" if q > 0 else "C")
w("Trades", "SubTotal", "", "Stocks", "USD", "KSMI", "", "", "", "", "", "", "", "", "", "")
w("Trades", "Total", "", "Stocks", "USD", "", "", "", "", "", "", "", "", "", "", "")
w("Trades", "Data", "Order", "Forex", "GBP", "GBP.USD", "2024-01-15, 09:30:00", "-2000", "1.2702", "", "2540.40", "-1.60", "", "", "", "")
w("Corporate Actions", "Header", "Asset Category", "Currency", "Report Date", "Date/Time", "Description", "Quantity", "Proceeds", "Value", "Realized P/L", "Code")
w("Corporate Actions", "Data", "Stocks", "USD", "2025-06-16", "2025-06-13, 20:25:00", "KSMI(%s) Split 4 for 1 (KSMI, Kestrel Semiconductor Inc, %s)" % (ISIN["KSMI"], ISIN["KSMI"]), "45", "0", "0", "0", "")
w("Financial Instrument Information", "Header", "Asset Category", "Symbol", "Description", "Conid", "Security ID", "Listing Exch", "Multiplier", "Type")
w("Financial Instrument Information", "Data", "Stocks", "KSMI", "KESTREL SEMICONDUCTOR INC", "41230011", ISIN["KSMI"], "NASDAQ", "1", "COMMON")
w("Financial Instrument Information", "Data", "Stocks", "OSTR", "OSTLER ROBOTICS CORP", "41230077", ISIN["OSTR"], "NYSE", "1", "COMMON")
write(os.path.join(SAMPLE, "ibkr-activity-2024-2026.csv"), "\r\n".join(lines) + "\r\n")

# --------------------------------------------------------------------------
# 3. Share plan: quarterly RSU releases with shares sold to cover tax the same
#    day, ESPP purchases at a discount, and sales. Dollars only.
# --------------------------------------------------------------------------
EQ_HEAD = ["Date", "Action", "Symbol", "Description", "Quantity", "Price", "Fair Market Value", "Fees & Commissions", "Currency", "Award ID"]
eq = []
vest_qty = 60
for y in (2024, 2025, 2026):
    for m in (3, 6, 9, 12):
        vd = on_or_after(date(y, m, 15))
        if vd < date(2024, 3, 1) or vd > END:
            continue
        fmv = round(px(lrks, vd), 2)
        eq.append([vd.strftime("%m/%d/%Y"), "Release", "LRKS", "Restricted stock units released", vest_qty, "", "$%.2f" % fmv, "", "USD", "RS-%d%02d" % (y, m)])
        cover = 27
        eq.append([vd.strftime("%m/%d/%Y"), "Sale", "LRKS", "Shares sold to cover tax", cover, "$%.2f" % round(fmv * 0.998, 2), "", "$%.2f" % 0.11, "USD", "RS-%d%02d" % (y, m)])
for y in (2024, 2025, 2026):
    for m, dd_ in ((2, 28), (8, 31)):
        pdx = on_or_before(date(y, m, dd_))
        if pdx > END:
            continue
        fmv = round(px(lrks, pdx), 2)
        start_fmv = round(px(lrks, pdx - timedelta(days=182)), 2)
        paid = round(min(fmv, start_fmv) * 0.85, 2)
        eq.append([pdx.strftime("%m/%d/%Y"), "Purchase", "LRKS", "Employee stock purchase plan", 25, "$%.2f" % paid, "$%.2f" % fmv, "", "USD", "ESPP-%d%02d" % (y, m)])
for sd, q in ((date(2025, 8, 20), 120), (date(2026, 7, 21), 40)):
    eq.append([sd.strftime("%m/%d/%Y"), "Sale", "LRKS", "Shares sold", q, "$%.2f" % round(px(lrks, sd), 2), "", "$%.2f" % 4.95, "USD", ""])
eq.sort(key=lambda r: (r[0][6:] + r[0][:2] + r[0][3:5], 0 if r[1] in ("Release", "Purchase") else 1))
write(os.path.join(SAMPLE, "share-plan-history.csv"), csv_text(EQ_HEAD, eq))

# --------------------------------------------------------------------------
# 4. Coinbase-style crypto history: lines above the header, pound signs,
#    a conversion between coins, staking rewards and a send to a wallet.
# --------------------------------------------------------------------------
CB_HEAD = ["ID", "Timestamp", "Transaction Type", "Asset", "Quantity Transacted", "Price Currency", "Price at Transaction",
           "Subtotal", "Total (inclusive of fees and/or spread)", "Fees and/or Spread", "Notes"]
cb = []
cid = [7700]


def cb_row(d, typ, asset, qty, notes="", fee_rate=0.0149):
    cid[0] += rng.randint(5, 60)
    price = (btc if asset == "BTC" else eth)[on_or_before(d)]
    sub = r2(qty * price)
    fee = r2(sub * fee_rate) if typ in ("Buy", "Sell", "Convert") else 0.0
    total = sub + fee if typ == "Buy" else sub - fee
    q = -qty if typ in ("Sell", "Convert", "Send") else qty
    cb.append([("%x" % (cid[0] * 2654435761))[-12:], "%sT%02d:%02d:%02dZ" % (d.isoformat(), rng.randint(8, 22), rng.randint(0, 59), rng.randint(0, 59)), typ, asset,
               ("%.8f" % q), "GBP", "£{:,.2f}".format(price), "£{:,.2f}".format(sub), "£{:,.2f}".format(total), "£{:,.2f}".format(fee), notes])
    return sub


cb_row(date(2023, 3, 6), "Buy", "BTC", 0.05)
cb_row(date(2023, 6, 12), "Buy", "ETH", 1.2)
cb_row(date(2023, 11, 20), "Buy", "BTC", 0.10)
cb_row(date(2024, 4, 2), "Buy", "ETH", 0.8)
cb_row(date(2024, 12, 3), "Sell", "BTC", 0.06)                  # 2024-25, after 30 October
for i, d in enumerate([date(2025, 2, 10), date(2025, 5, 12), date(2025, 8, 11)]):
    cb_row(d, "Staking Income", "ETH", 0.012 + i * 0.001, "Earned staking rewards")
cv_d = date(2025, 10, 6)
eth_q = 0.9
val = eth_q * eth[on_or_before(cv_d)]
btc_q = round(val / btc[on_or_before(cv_d)], 8)
cb_row(cv_d, "Convert", "ETH", eth_q, "Converted %.8f ETH to %.8f BTC" % (eth_q, btc_q))
cb_row(date(2026, 1, 27), "Sell", "BTC", 0.09)                 # 2025-26
cb_row(date(2026, 3, 2), "Send", "BTC", 0.01, "Sent to own hardware wallet")
cb_row(date(2026, 9, 14), "Buy", "BTC", 0.01)
pre = '"Transactions"\r\n"User","Sample Investor","0c1d2e3f"\r\n\r\n'
write(os.path.join(SAMPLE, "crypto-exchange-transactions.csv"), pre + csv_text(CB_HEAD, cb))

# --------------------------------------------------------------------------
# 5. Hargreaves Lansdown-style statement: the trade is in the description and
#    prices are in pence. The shares bought before 2024 are not in it.
# --------------------------------------------------------------------------
HL_HEAD = ["Trade date", "Settle date", "Reference", "Description", "Unit cost (p)", "Quantity", "Value (£)"]
hl = []
for d, side, q in ((date(2024, 3, 14), "Bought", 150), (date(2025, 7, 22), "Sold", 400)):
    p = round(px(fnwk, d) * 100, 2)
    val = q * p / 100 + (11.95 + (q * p / 100 * 0.005 if side == "Bought" else 0)) * (1 if side == "Bought" else -1)
    hl.append([d.strftime("%d/%m/%Y"), (d + timedelta(days=2)).strftime("%d/%m/%Y"), "B%06d" % rng.randint(100000, 999999) if side == "Bought" else "S%06d" % rng.randint(100000, 999999),
               "%s %d Fenwick Water plc Ordinary 50p" % (side, q), "%.2f" % p, str(q), "{:,.2f}".format(-val if side == "Bought" else val)])
hl.insert(0, ["05/01/2024", "05/01/2024", "FPC", "Card web deposit", "", "", "2,000.00"])
hl.append(["01/08/2024", "01/08/2024", "DIV", "Dividend Fenwick Water plc", "", "", "48.75"])
hl.sort(key=lambda r: r[0][6:] + r[0][3:5] + r[0][:2])
write(os.path.join(SAMPLE, "older-broker-statement.csv"), csv_text(HL_HEAD, hl))

# --------------------------------------------------------------------------
# 6. Freetrade-style ISA: tax-free, so left out of the gains (shown for context).
# --------------------------------------------------------------------------
FT_HEAD = ["Title", "Type", "Timestamp", "Account Currency", "Total Amount", "Buy / Sell", "Ticker", "ISIN", "Price per Share in Account Currency",
           "Stamp Duty", "Quantity", "Venue", "Order ID", "Order Type", "Instrument Currency", "Total Shares Amount", "Price per Share", "FX Rate",
           "Base FX Rate", "FX Fee (BPS)", "FX Fee Amount", "Dividend Ex Date", "Dividend Pay Date", "Dividend Eligible Quantity",
           "Dividend Amount Per Share", "Dividend Gross Distribution Amount", "Dividend Net Distribution Amount", "Dividend Withheld Tax Percentage", "Dividend Withheld Tax Amount"]
ft = []
for d, tk, side, q in ((date(2024, 4, 9), "MGEI", "BUY", 900.0), (date(2026, 2, 10), "HBRL", "BUY", 180.0), (date(2026, 6, 3), "MGEI", "BUY", 300.0)):
    p = round(px(hbrl if tk == "HBRL" else mgei, d), 4)
    sd = r2(q * p * 0.005) if tk == "HBRL" else 0.0
    row = {"Title": NAMES[tk], "Type": "ORDER", "Timestamp": "%sT%02d:%02d:%02d.000Z" % (d.isoformat(), rng.randint(8, 15), rng.randint(0, 59), rng.randint(0, 59)),
           "Account Currency": "GBP", "Total Amount": "%.2f" % (q * p + sd), "Buy / Sell": side, "Ticker": tk, "ISIN": ISIN[tk],
           "Price per Share in Account Currency": "%.4f" % p, "Stamp Duty": "%.2f" % sd, "Quantity": "%.6f" % q, "Venue": "XLON",
           "Order ID": "ft-%d" % rng.randint(10 ** 7, 10 ** 8), "Order Type": "BASIC", "Instrument Currency": "GBP", "Total Shares Amount": "%.2f" % (q * p),
           "Price per Share": "%.4f" % p, "FX Rate": "1", "Base FX Rate": "1", "FX Fee (BPS)": "0", "FX Fee Amount": "0"}
    ft.append([row.get(h, "") for h in FT_HEAD])
ft.insert(0, [""] * 1 + ["TOP_UP", "2024-04-08T09:00:00.000Z", "GBP", "2000.00"] + [""] * (len(FT_HEAD) - 5))
write(os.path.join(SAMPLE, "isa-2024-2026.csv"), csv_text(FT_HEAD, ft))

# --------------------------------------------------------------------------
# 6b. The index fund's distribution history (accumulation units): the income
#     stays in the fund and is added to the cost of the units held.
# --------------------------------------------------------------------------
dist = []
for i, (y, m) in enumerate([(2023, 8), (2024, 2), (2024, 8), (2025, 2), (2025, 8), (2026, 2), (2026, 8)]):
    xd = on_or_after(date(y, m, 1))
    dist.append([NAMES["MGEI"], ISIN["MGEI"], "Accumulation", xd.strftime("%d/%m/%Y"), (xd + timedelta(days=59)).strftime("%d/%m/%Y"), "%.4f" % (2.05 + 0.21 * i + (0.35 if m == 8 else 0))])
write(os.path.join(SAMPLE, "meridian-fund-distributions.csv"), csv_text(["Fund", "ISIN", "Share class", "XD date", "Pay date", "Distribution (pence per unit)"], dist))

# --------------------------------------------------------------------------
# 7. Daily exchange rates laid out like a Bank of England database download.
# --------------------------------------------------------------------------
rate_rows = [[d.strftime("%d %b %Y"), "%.4f" % usd[d]] for d in DAYS if d >= date(2023, 1, 3)]
write(os.path.join(SAMPLE, "boe-usd-daily-rates.csv"), csv_text(["DATE", "XUDLUSS"], rate_rows))

# --------------------------------------------------------------------------
# 8. A messy hand-kept log: a title line, a byte order mark, blank rows, UK
#    dates, pound signs, commas inside quoted notes, an unreadable date, a total
#    line, columns in its own order, and one trade also in the exchange file.
# --------------------------------------------------------------------------
mess = []
for d, coin, q in ((date(2022, 2, 3), "BTC", 0.02), (date(2022, 6, 20), "ETH", 0.5), (date(2022, 11, 14), "BTC", 0.015)):
    price = (btc if coin == "BTC" else eth)[on_or_before(d)]
    mess.append(["bought on the old exchange, fee in pounds", d.strftime("%d/%m/%Y"), coin, "bought", "£{:,.2f}".format(q * price + 2.5), "£2.50", "%.4f" % q])
dup = cb[0]
mess.append(["also in the exchange download, oops", "%s/%s/%s" % (dup[1][8:10], dup[1][5:7], dup[1][:4]), "BTC", "Bought", dup[8], dup[9], dup[4]])
mess.insert(1, ["", "", "", "", "", "", ""])
mess.append(["forgot the date, check bank statement", "sometime in March", "ETH", "bought", "£150.00", "£1.00", "0.05"])
mess.append(["", "", "", "", "", "", ""])
mess.append(["TOTAL", "", "", "", "", "", ""])
log = "My crypto purchases (kept by hand)\r\n\r\n" + csv_text(["Notes", "Date", "Coin", "Action", "Amount (£)", "Fee (£)", "Quantity"], mess)
write(os.path.join(SAMPLE, "my-crypto-log.csv"), log, bom=True)

# --------------------------------------------------------------------------
# Messy files kept out of the sample project, for the import tests.
# --------------------------------------------------------------------------
# A European-style export: semicolons, decimal commas, day.month.year dates,
# signed quantities and the currency in an unnamed column after the price.
eu = ["Date;Time;Product;ISIN;Quantity;Price;;Local value;;Value;;Exchange rate;Transaction and/or third party fees;;Total;;Order ID"]
for d, q in ((date(2025, 2, 3), 40), (date(2025, 10, 14), -15)):
    p = round(px(ksmi, d), 2)
    rate = px(usd, d)
    val = -q * p / rate
    eu.append("%s;%s;KESTREL SEMICONDUCTOR INC;%s;%d;%s;USD;%s;USD;%s;GBP;%s;-2,00;GBP;%s;GBP;%s" % (
        d.strftime("%d-%m-%Y"), "15:32", ISIN["KSMI"], q, ("%.2f" % p).replace(".", ","), ("%.2f" % (-q * p)).replace(".", ","),
        ("%.2f" % val).replace(".", ","), ("%.4f" % rate).replace(".", ","), ("%.2f" % (val - 2)).replace(".", ","), "a%07d" % rng.randint(0, 10 ** 7)))
write(os.path.join(MESSY, "european-broker-semicolons.csv"), "\r\n".join(eu) + "\r\n")

# US-style month-first dates in a simple layout, with a buy/sell signed by quantity.
us = [["Trade Date", "Symbol", "Qty", "Price (USD)", "Commission"]]
for d, q in ((date(2025, 1, 6), 20), (date(2025, 3, 14), 10), (date(2025, 9, 23), -25)):
    us.append([d.strftime("%m/%d/%Y"), "OSTR", str(q), "%.2f" % px(ostr, d), "1.00"])
write(os.path.join(MESSY, "us-dates-signed-quantities.csv"), csv_text(us[0], us[1:]))

# Columns this tool cannot recognise: needs choosing by hand.
write(os.path.join(MESSY, "unknown-columns.csv"), csv_text(["When", "What", "Thing", "How many", "Each"],
      [["02/04/2025", "B", "HBRL", "10", "4.10"], ["09/05/2025", "S", "HBRL", "10", "4.40"]]))
# A spreadsheet saved without converting to CSV, and an empty file.
write(os.path.join(MESSY, "saved-as-xlsx-by-mistake.csv"), "PK\x03\x04\x14\x00\x06\x00\x08\x00\x00\x00!\x00binary")
write(os.path.join(MESSY, "empty.csv"), "")
# A broker's Excel download: a title row, dates stored as Excel serial numbers
# (one column in a built-in date format, one in a custom one), prices in pence,
# names in capitals with the share class, a holdings sheet and a hidden sheet.
def xl_col(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx(path, sheets):
    strings, index = [], {}

    def sidx(t):
        if t not in index:
            index[t] = len(strings)
            strings.append(t)
        return index[t]

    def esc(t):
        return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    sheet_xml = []
    for name, rows, hidden in sheets:
        out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for ri, row in enumerate(rows):
            cells = []
            for ci, v in enumerate(row):
                ref = "%s%d" % (xl_col(ci), ri + 1)
                if v is None or v == "":
                    continue
                if isinstance(v, tuple):          # (excel serial, style index): a date
                    cells.append('<c r="%s" s="%d"><v>%s</v></c>' % (ref, v[1], v[0]))
                elif isinstance(v, (int, float)):
                    cells.append('<c r="%s"><v>%s</v></c>' % (ref, repr(v)))
                elif ri == 0 and ci == 0:
                    cells.append('<c r="%s" t="inlineStr"><is><t>%s</t></is></c>' % (ref, esc(v)))
                else:
                    cells.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sidx(v)))
            out.append('<row r="%d">%s</row>' % (ri + 1, "".join(cells)))
        out.append("</sheetData></worksheet>")
        sheet_xml.append("".join(out))
    class FixedZip(zipfile.ZipFile):
        """Same bytes on every run: a fixed timestamp on every part."""
        def writestr(self, name, data, **kw):
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 30, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            return super().writestr(info, data)

    with FixedZip(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1) for i in range(len(sheets)))
                   + '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (esc(n), i + 1, ' state="hidden"' if h else "", i + 1) for i, (n, _, h) in enumerate(sheets)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1) for i in range(len(sheets)))
                   + '<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/><Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>' % (len(sheets) + 1, len(sheets) + 2))
        for i, x in enumerate(sheet_xml):
            z.writestr("xl/worksheets/sheet%d.xml" % (i + 1), x)
        z.writestr("xl/sharedStrings.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">' % (len(strings), len(strings))
                   + "".join("<si><t>%s</t></si>" % esc(t) if " &" not in t else "<si><r><t>%s</t></r><r><t>%s</t></r></si>" % tuple(esc(p) for p in t.split(" &", 1)) for t in strings) + "</sst>")
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy;@"/></numFmts><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="4"/></cellXfs></styleSheet>')


def serial(d):
    return (d - date(1899, 12, 30)).days


xl_rows = [["Dealing account: transactions (exported 30/11/2026)"], [],
           ["Trade date", "Settlement date", "Type", "Investment", "Quantity", "Price (p)", "Consideration (£)", "Charges (£)"]]
for d, side, q in ((date(2024, 7, 2), "Purchase", 200), (date(2025, 1, 14), "Purchase", 100), (date(2025, 11, 4), "Sale", 120)):
    p = round(px(hbrl, d) * 100, 2)
    cons = round(q * p / 100, 2)
    chg = round(9.95 + (cons * 0.005 if side == "Purchase" else 0), 2)
    xl_rows.append([(serial(d), 1), (serial(d + timedelta(days=2)), 2), side, "HARBOUR RAIL PLC ORD 10P", q, p, cons + chg if side == "Purchase" else cons - chg, chg])
xl_rows.append(["Total", "", "", "", "", "", "", 3])
hold_rows = [["Investment", "Quantity", "Value (£)"], ["HARBOUR RAIL PLC ORD 10P", 180, round(180 * px(hbrl, date(2026, 11, 30)), 2)]]
xlsx(os.path.join(MESSY, "broker-download.xlsx"), [("Transactions", xl_rows, False), ("Holdings", hold_rows, False), ("Lookup", [["internal"], ["x"]], True)])

# HMRC-style monthly rates, a second rates layout.
hm = [["Country/Territories", "Currency", "Currency Code", "Currency Units per £1", "Start date", "End date"]]
for y, m in ((2025, 1), (2025, 2), (2025, 3)):
    first = date(y, m, 1)
    last = date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)
    hm.append(["USA", "Dollar", "USD", "%.4f" % usd[on_or_before(first)], first.strftime("%d/%m/%Y"), last.strftime("%d/%m/%Y")])
    hm.append(["Eurozone", "Euro", "EUR", "%.4f" % (usd[on_or_before(first)] * 0.86), first.strftime("%d/%m/%Y"), last.strftime("%d/%m/%Y")])
write(os.path.join(MESSY, "hmrc-monthly-rates.csv"), csv_text(hm[0], hm[1:]))

# Prices on 4 December 2026, for the companion's harvest command (not an export).
pr = [["Ticker", "ISIN", "Name", "Price (GBP)"]]
for tk, p_ in (("HBRL", px(hbrl, END)), ("MGEI", px(mgei, END)), ("KSMI", px(ksmi, END) / px(usd, END)), ("LRKS", px(lrks, END) / px(usd, END))):
    pr.append([tk, ISIN[tk], NAMES[tk], "%.2f" % p_])
pr.append(["BTC", "", "Bitcoin", "%.2f" % btc[END]])
pr.append(["ETH", "", "Ether", "%.2f" % eth[END]])
write(os.path.join(SAMPLE, "prices-2026-12-04.csv"), csv_text(pr[0], pr[1:]))

# --------------------------------------------------------------------------
# The sample project: which files, the hand-entered correction and the
# investor's details that the app opens with.
# --------------------------------------------------------------------------
fn_cost = r2(250 * 4.62 + 11.95 + 250 * 4.62 * 0.005)
manifest = {
    "files": ["gia-main-2023-2025.csv", "gia-main-2025-2026.csv", "ibkr-activity-2024-2026.csv", "share-plan-history.csv",
              "crypto-exchange-transactions.csv", "my-crypto-log.csv", "older-broker-statement.csv", "isa-2024-2026.csv", "meridian-fund-distributions.csv",
              "boe-usd-daily-rates.csv", "gia-main-positions-2026-11-30.csv"],
    "manual": {"openings": [{"id": "fenwick-2019", "name": "Fenwick Water plc", "date": "2019-09-16", "qty": 250, "cost": fn_cost,
                             "note": "Bought before the statement starts: from the old contract note"}],
               "splits": [], "merges": [], "separate": [], "ignore": {}, "fx": {}, "names": {"T:LRKS": "Larkspur Systems Inc"}},
    "person": {"income": 34000, "bandExtension": 0, "lossesBefore": 0},
    "plan": {"sales": [{"asset": "T:LRKS", "date": "2026-12-08", "qty": 30, "price": round(px(lrks, END) / px(usd, END), 2), "fee": 0}],
             "prices": {}},
    "asOf": "2026-12-04",
    "note": "Invented investor. Prices, rates and holdings are made up by tools/make_samples.py (seed 104).",
}
write(os.path.join(SAMPLE, "manifest.json"), json.dumps(manifest, indent=1) + "\n")
print("Sample files written to", os.path.relpath(SAMPLE, ROOT), "and", os.path.relpath(MESSY, ROOT))
