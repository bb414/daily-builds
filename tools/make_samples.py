"""Make the invented sample statements that ship with Carried forward.

Everything here is made up: the banks, the trader, the account numbers and
every payment. The output is seeded, so running this again gives the same
transactions and, with reportlab's invariant mode and qpdf's static IDs, the
same files, except the AES-256 locked one, whose password salts qpdf always
picks at random.

    python3 tools/make_samples.py

Needs reportlab and Pillow (see tools/requirements.txt), qpdf for the
password-locked sample, and the Liberation Sans fonts (SIL Open Font
License 1.1), which most Linux systems have and which are used to typeset
the statements, not shipped separately.

Each statement layout is written once as a list of drawing items in
millimetres from the top left of the page. Renderers then turn the same
items into a normal text PDF (reportlab), a picture-only "scan" (Pillow),
a scan with an invisible text layer (as phone scanning apps make), or a
PDF written by hand with a composite Identity-H font, compressed object
streams and an xref stream, which is how many banking systems' PDFs look
inside.
"""

import datetime as dt
import io
import os
import random
import struct
import subprocess
import zipfile
import zlib

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "samples")
AWK = os.path.join(OUT, "awkward")
FONT_DIR = "/usr/share/fonts/truetype/liberation"
REG = os.path.join(FONT_DIR, "LiberationSans-Regular.ttf")
BOLD = os.path.join(FONT_DIR, "LiberationSans-Bold.ttf")

PAGE_W, PAGE_H = 210.0, 297.0

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]


def money(pence, sep=True):
    s = f"{abs(pence) // 100:,}" if sep else f"{abs(pence) // 100}"
    return f"{s}.{abs(pence) % 100:02d}"


def long_date(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def short_date(d):
    return f"{d.day:02d} {MONTHS[d.month - 1][:3]}"


# ---------------------------------------------------------------- drawing

class Page:
    def __init__(self, w=PAGE_W, h=PAGE_H):
        self.w, self.h = w, h
        self.items = []

    def text(self, x, y, s, size=9.0, bold=False, align="l", grey=0.0):
        self.items.append(("text", x, y, s, size, bold, align, grey))

    def line(self, x1, y1, x2, y2, width=0.3, grey=0.0):
        self.items.append(("line", x1, y1, x2, y2, width, grey))

    def rect(self, x, y, w, h, grey=0.9):
        self.items.append(("rect", x, y, w, h, grey))


def register_fonts():
    pdfmetrics.registerFont(TTFont("LibSans", REG))
    pdfmetrics.registerFont(TTFont("LibSans-Bold", BOLD))


def render_reportlab(pages, path, fonts=("LibSans", "LibSans-Bold"),
                     invisible_over=None, rotate=0, title=""):
    """Draw pages as a normal text PDF.

    invisible_over: list of PNG bytes, one per page, drawn as a full-page
    picture with the text over it in render mode 3 (a scan's text layer).
    rotate: 90 makes a page stored portrait but shown landscape, with the
    drawing turned so it reads the right way up when shown.
    """
    first = pages[0]
    # reportlab takes the size as shown; with a page rotation it stores the
    # page the other way round, as the PDF format expects.
    size = (first.w * mm, first.h * mm)
    c = canvas.Canvas(path, pagesize=size, invariant=1)
    c.setTitle(title)
    c.setAuthor("")
    c.setProducer("statement printer")
    for n, page in enumerate(pages):
        c.saveState()
        if rotate == 90:
            c.setPageRotation(90)
            # Stored page is portrait (h by w). Shown turned 90 degrees
            # clockwise, so draw everything turned 90 degrees anticlockwise.
            c.translate(first.h * mm, 0)
            c.rotate(90)
        H = page.h * mm
        if invisible_over is not None:
            from reportlab.lib.utils import ImageReader
            c.drawImage(ImageReader(io.BytesIO(invisible_over[n])), 0, 0,
                        page.w * mm, H)
        for it in page.items:
            kind = it[0]
            if kind == "rect" and invisible_over is None:
                _, x, y, w, h, grey = it
                c.setFillGray(grey)
                c.rect(x * mm, H - (y + h) * mm, w * mm, h * mm, stroke=0, fill=1)
            elif kind == "line" and invisible_over is None:
                _, x1, y1, x2, y2, width, grey = it
                c.setStrokeGray(grey)
                c.setLineWidth(width * mm)
                c.line(x1 * mm, H - y1 * mm, x2 * mm, H - y2 * mm)
            elif kind == "text":
                _, x, y, s, sz, bold, align, grey = it
                font = fonts[1] if bold else fonts[0]
                t = c.beginText()
                t.setFont(font, sz)
                if invisible_over is not None:
                    t.setTextRenderMode(3)
                w = pdfmetrics.stringWidth(s, font, sz)
                xx = x * mm
                if align == "r":
                    xx -= w
                elif align == "c":
                    xx -= w / 2
                t.setTextOrigin(xx, H - y * mm)
                c.setFillGray(grey)
                t.textLine(s)
                c.drawText(t)
        c.restoreState()
        c.showPage()
    c.save()


def render_png(page, dpi=110, skew=0.0, seed=1):
    """A picture of the page, as a flatbed scan would give."""
    rnd = random.Random(seed)
    px = lambda v: int(round(v / 25.4 * dpi))
    img = Image.new("L", (px(page.w), px(page.h)), 246)
    d = ImageDraw.Draw(img)
    cache = {}

    def font(sz, bold):
        key = (sz, bold)
        if key not in cache:
            cache[key] = ImageFont.truetype(BOLD if bold else REG, max(6, int(round(sz / 72 * dpi))))
        return cache[key]

    for it in page.items:
        if it[0] == "rect":
            _, x, y, w, h, grey = it
            d.rectangle([px(x), px(y), px(x + w), px(y + h)], fill=int(grey * 246))
        elif it[0] == "line":
            _, x1, y1, x2, y2, width, grey = it
            d.line([px(x1), px(y1), px(x2), px(y2)], fill=int(grey * 255), width=max(1, px(width)))
        else:
            _, x, y, s, sz, bold, align, grey = it
            f = font(sz, bold)
            w = d.textlength(s, font=f)
            xx = px(x)
            if align == "r":
                xx -= w
            elif align == "c":
                xx -= w / 2
            asc = f.getmetrics()[0]
            d.text((xx, px(y) - asc), s, font=f, fill=int(grey * 255) + 20)
    # paper speckle, a slight turn
    for _ in range(900):
        x, y = rnd.randrange(img.width), rnd.randrange(img.height)
        img.putpixel((x, y), rnd.choice([200, 215, 230]))
    if skew:
        img = img.rotate(skew, resample=Image.BICUBIC, fillcolor=246)
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=70)
    return buf.getvalue()


def render_scan_pdf(pages, path, with_text_layer, seed):
    shots = [render_png(p, skew=0.35 if i % 2 == 0 else -0.25, seed=seed + i)
             for i, p in enumerate(pages)]
    if with_text_layer:
        render_reportlab(pages, path, invisible_over=shots,
                         title="Scanned document")
        return
    c = canvas.Canvas(path, pagesize=A4, invariant=1)
    c.setProducer("Scanner")
    from reportlab.lib.utils import ImageReader
    for shot in shots:
        c.drawImage(ImageReader(io.BytesIO(shot)), 0, 0, A4[0], A4[1])
        c.showPage()
    c.save()


# ------------------------------------------------- the trader's bank account

KV_PAYEES_OUT = [
    ("DEB", ["SUGARHOUSE WHOLESALE", "ON {d} BCC"], (9000, 38000)),
    ("DEB", ["COPPERPAN SUPPLIES"], (2500, 9800)),
    ("DEB", ["WEXCOMBE FUEL STATION"], (3800, 7400)),
    ("FPO", ["BRAMBLE PACKAGING LTD", "REF INV {n}"], (6000, 21000)),
    ("DEB", ["HILLTOP CASH AND CARRY"], (1800, 12600)),
]


def kestrel_vale_transactions(start, end, opening, rnd):
    """Daily payments for an invented fudge stall between two dates."""
    rows = []
    bal = opening
    d = start
    inv = rnd.randint(4100, 4400)
    while d <= end:
        day = []
        wd = d.weekday()
        if wd in (0, 1) and rnd.random() < 0.9:
            day.append(("FPI", ["TILLPOINT PAYOUT", f"BATCH {rnd.randint(10000, 99999)}"],
                        rnd.randint(18000, 64000), True))
        if wd == 2 and rnd.random() < 0.6:
            day.append(("FPI", ["CRAFTSTALL ONLINE", "PAYOUT"], rnd.randint(4000, 23000), True))
        if wd == 4 and rnd.random() < 0.35:
            day.append(("CR", ["CASH PAID IN", "WEXCOMBE BRANCH"], rnd.randint(5000, 30000), True))
        if d.day == 1:
            day.append(("SO", ["WEXCOMBE MARKET TRUST", "PITCH RENT"], 8500, False))
        if d.day == 3:
            day.append(("DD", ["HEDGEROW INSURANCE"], 4817, False))
        if d.day == 8:
            day.append(("DD", ["LANTERN MOBILE"], 2200, False))
        if d.day == 15:
            day.append(("FPO", ["J WHITLOCK", "REF DRAWINGS"], rnd.choice([160000, 180000, 200000]), False))
            day.append(("FPO", ["J WHITLOCK TAX POT", "REF NORTHGATE SAVER"], 30000, False))
        if d.day == 28:
            day.append(("CHG", ["MONTHLY ACCOUNT FEE"], 650, False))
        if d == dt.date(2026, 10, 12):
            day.append(("FPO", ["COPPERPAN SUPPLIES", "REF NEW STOVE"], 389900, False))
        if wd < 5 and rnd.random() < 0.45:
            code, desc, (lo, hi) = rnd.choice(KV_PAYEES_OUT)
            amount = rnd.randint(lo, hi)
            buy = d - dt.timedelta(days=rnd.randint(1, 2))
            if any("{n}" in x for x in desc):
                inv += 1
            desc = [x.format(d=short_date(buy).upper(), n=inv) for x in desc]
            day.append((code, desc, amount, False))
        for code, desc, amount, inflow in day:
            bal += amount if inflow else -amount
            rows.append({"date": d, "code": code, "desc": desc,
                         "out": 0 if inflow else amount, "in": amount if inflow else 0,
                         "bal": bal})
        d += dt.timedelta(days=1)
    return rows, bal


def kestrel_vale_pages(period_start, period_end, opening, rows, sheet):
    pages = []
    per_page = 30
    lines = []
    for r in rows:
        lines.append(r)
    chunks = []
    i = 0
    first_cap = 19
    while i < len(lines) or not chunks:
        cap = first_cap if not chunks else per_page
        chunks.append(lines[i:i + cap])
        i += cap
    total_in = sum(r["in"] for r in rows)
    total_out = sum(r["out"] for r in rows)
    closing = opening + total_in - total_out
    bal = opening
    for pn, chunk in enumerate(chunks):
        p = Page()
        p.text(15, 18, "Kestrel & Vale", 17, bold=True)
        p.text(15, 23.5, "Bank", 9, grey=0.35)
        p.text(195, 18, "Business Current Account", 11, bold=True, align="r")
        p.text(195, 23.5, f"Statement sheet {sheet + pn}", 8.5, align="r", grey=0.3)
        p.line(15, 27, 195, 27, 0.5)
        y = 34
        if pn == 0:
            p.text(15, y, "Little Bramble Fudge", 9.5, bold=True)
            p.text(15, y + 4.6, "J Whitlock", 9)
            p.text(15, y + 9.2, "Stall 14, Market Row", 9)
            p.text(15, y + 13.8, "Wexcombe WX4 9ZZ", 9)
            p.text(118, y, "Your account", 9.5, bold=True)
            p.text(118, y + 4.6, "Sort code", 9)
            p.text(150, y + 4.6, "09-01-26", 9)
            p.text(118, y + 9.2, "Account number", 9)
            p.text(150, y + 9.2, "31415926", 9)
            p.text(118, y + 13.8, "Statement period", 9)
            p.text(150, y + 13.8, f"{period_start.day} {MONTHS[period_start.month-1][:3]} to {long_date(period_end)}", 9)
            y += 24
            p.rect(15, y, 180, 27, 0.93)
            p.text(19, y + 6, "Your account summary", 9.5, bold=True)
            p.text(19, y + 11.5, f"Balance on {long_date(period_start)}", 9)
            p.text(110, y + 11.5, money(opening) + (" D" if opening < 0 else ""), 9, align="r")
            p.text(19, y + 16, "Total paid in", 9)
            p.text(110, y + 16, money(total_in), 9, align="r")
            p.text(19, y + 20.5, "Total paid out", 9)
            p.text(110, y + 20.5, money(total_out), 9, align="r")
            p.text(19, y + 25, f"Balance on {long_date(period_end)}", 9, bold=True)
            p.text(110, y + 25, money(closing) + (" D" if closing < 0 else ""), 9, bold=True, align="r")
            p.text(122, y + 11.5, "Arranged overdraft limit 500.00", 8, grey=0.3)
            p.text(122, y + 16, "D after a balance means overdrawn", 8, grey=0.3)
            y += 35
        p.text(15, y, "Date", 8.5, bold=True)
        p.text(33, y, "Payment type and details", 8.5, bold=True)
        p.text(150, y, "Paid out", 8.5, bold=True, align="r")
        p.text(172, y, "Paid in", 8.5, bold=True, align="r")
        p.text(195, y, "Balance", 8.5, bold=True, align="r")
        p.line(15, y + 1.8, 195, y + 1.8, 0.3)
        y += 6.4
        label = "BALANCE BROUGHT FORWARD"
        p.text(15, y, short_date(period_start if pn == 0 else chunk[0]["date"]), 8.5)
        p.text(33, y, label, 8.5)
        p.text(195, y, money(bal) + (" D" if bal < 0 else ""), 8.5, align="r")
        y += 4.6
        last_date = None
        for k, r in enumerate(chunk):
            show_date = r["date"] != last_date
            last_date = r["date"]
            end_of_day = (k == len(chunk) - 1) or chunk[k + 1]["date"] != r["date"]
            if show_date:
                p.text(15, y, short_date(r["date"]), 8.5)
            p.text(33, y, r["code"], 8.5)
            p.text(45, y, r["desc"][0], 8.5)
            if r["out"]:
                p.text(150, y, money(r["out"]), 8.5, align="r")
            if r["in"]:
                p.text(172, y, money(r["in"]), 8.5, align="r")
            bal = r["bal"]
            if end_of_day:
                p.text(195, y, money(bal) + (" D" if bal < 0 else ""), 8.5, align="r")
            y += 4.6
            for extra in r["desc"][1:]:
                p.text(45, y, extra, 8.5)
                y += 4.6
        if pn < len(chunks) - 1:
            p.text(33, y, "BALANCE CARRIED FORWARD", 8.5)
            p.text(195, y, money(bal) + (" D" if bal < 0 else ""), 8.5, align="r")
        p.line(15, 276, 195, 276, 0.2, 0.5)
        p.text(15, 281, "Kestrel & Vale Bank is an invented bank used for sample statements only.", 7, grey=0.4)
        p.text(15, 284.5, "Please check this statement and tell us about anything you do not recognise.", 7, grey=0.4)
        p.text(195, 284.5, f"Page {pn + 1} of {len(chunks)}", 7.5, align="r", grey=0.3)
        pages.append(p)
    return pages, closing


# ---------------------------------------------------------- the credit card

def larkspur_card(rnd):
    start, end = dt.date(2026, 10, 18), dt.date(2026, 11, 17)
    previous = 41260
    rows = [(dt.date(2026, 10, 24), dt.date(2026, 10, 24), ["PAYMENT RECEIVED - THANK YOU"], -41260)]
    shops = ["WEXCOMBE BAKERS SUPPLY", "TRAINLINE-ISH TICKETS", "BLUEWING AIR",
             "HOLLY & HOB KITCHENWARE", "PRINTSMITH LABELS", "OAKSHED HARDWARE",
             "SEASIDE PARKING", "CORNER CAFE WEXCOMBE"]
    d = start
    while d <= end:
        if rnd.random() < 0.33:
            amt = rnd.randint(450, 9800)
            rows.append((d, d + dt.timedelta(days=rnd.choice([0, 1, 1, 2])), [rnd.choice(shops)], amt))
        d += dt.timedelta(days=1)
    rows.append((dt.date(2026, 10, 30), dt.date(2026, 11, 2), ["CANDYLINE SOFTWARE", "USD 15.00 RATE 1.2738"], 1178))
    rows.append((dt.date(2026, 11, 2), dt.date(2026, 11, 2), ["NON-STERLING TRANSACTION FEE"], 32))
    rows.append((dt.date(2026, 11, 6), dt.date(2026, 11, 7), ["HOLLY & HOB KITCHENWARE", "REFUND"], -2499))
    rows.sort(key=lambda r: (r[1], r[0]))
    spend = sum(r[3] for r in rows if r[3] > 0)
    credits = -sum(r[3] for r in rows if r[3] < 0)
    new = previous + spend - credits
    p = Page()
    p.text(15, 20, "LARKSPUR", 20, bold=True)
    p.text(15, 26, "card", 10, grey=0.4)
    p.text(195, 20, "Your statement", 12, bold=True, align="r")
    p.text(195, 26, "Statement date 17 November 2026", 9, align="r")
    p.text(15, 38, "MR J WHITLOCK", 9)
    p.text(15, 42.5, "STALL 14 MARKET ROW", 9)
    p.text(15, 47, "WEXCOMBE WX4 9ZZ", 9)
    p.text(120, 38, "Card number ending 7392", 9)
    p.text(120, 42.5, "Credit limit 2,500.00", 9)
    p.text(120, 47, "Available credit " + money(250000 - new), 9)
    p.rect(15, 54, 180, 34, 0.92)
    p.text(19, 60, "Summary", 10, bold=True)
    labels = [("Previous balance", previous, ""), ("Payments and credits", credits, " CR"),
              ("New spending", spend, ""), ("Interest", 0, ""), ("Fees and charges", 0, ""),
              ("New balance", new, "")]
    for k, (lab, val, suf) in enumerate(labels):
        p.text(19, 65 + k * 4.2, lab, 8.8, bold=lab == "New balance")
        p.text(95, 65 + k * 4.2, money(val) + suf, 8.8, align="r", bold=lab == "New balance")
    p.text(110, 65, "Minimum payment", 8.8)
    p.text(190, 65, money(max(2500, new // 40)), 8.8, align="r")
    p.text(110, 69.2, "Pay by", 8.8)
    p.text(190, 69.2, "12 December 2026", 8.8, align="r")
    p.text(110, 77.6, "Pay in full by the date above to avoid", 8, grey=0.35)
    p.text(110, 81.4, "interest on purchases.", 8, grey=0.35)
    y = 100
    p.text(15, y, "Transaction", 8.5, bold=True)
    p.text(15, y + 3.8, "date", 8.5, bold=True)
    p.text(40, y, "Date", 8.5, bold=True)
    p.text(40, y + 3.8, "posted", 8.5, bold=True)
    p.text(65, y + 3.8, "Description", 8.5, bold=True)
    p.text(195, y + 3.8, "Amount", 8.5, bold=True, align="r")
    p.line(15, y + 5.8, 195, y + 5.8, 0.3)
    y += 11
    for td, pd, desc, amt in rows:
        p.text(15, y, f"{td.day:02d}/{td.month:02d}/{td.year % 100:02d}", 8.5)
        p.text(40, y, f"{pd.day:02d}/{pd.month:02d}/{pd.year % 100:02d}", 8.5)
        p.text(65, y, desc[0], 8.5)
        p.text(195, y, money(amt) + (" CR" if amt < 0 else ""), 8.5, align="r")
        y += 4.5
        for extra in desc[1:]:
            p.text(65, y, extra, 8.0, grey=0.3)
            y += 4.2
    p.line(15, 280, 195, 280, 0.2, 0.5)
    p.text(15, 285, "Larkspur Card is invented for these samples. Page 1 of 1", 7, grey=0.4)
    return [p], {"previous": previous, "new": new, "rows": rows}


# ------------------------------------------------ the savings pot (landscape)

def northgate_saver(rnd):
    rows = []
    bal = 118000
    opening = bal
    for m in range(1, 12):
        d = dt.date(2026, m, 15)
        bal += 30000
        rows.append((d, "FROM J WHITLOCK TAX POT", 30000, bal))
        if m in (1, 7):
            amt = -rnd.randint(90000, 130000) if m == 1 else -rnd.randint(70000, 90000)
            bal += amt
            rows.append((dt.date(2026, m, 28), "TRANSFER TO KESTREL VALE 31415926", amt, bal))
        if m in (3, 6, 9):
            interest = bal * 375 // 120000
            bal += interest
            rows.append((dt.date(2026, m, 30), "GROSS INTEREST", interest, bal))
    W, H = PAGE_H, PAGE_W
    p = Page(W, H)
    p.text(15, 16, "Northgate Building Society", 15, bold=True)
    p.text(282, 16, "Rainy Day Saver statement", 11, bold=True, align="r")
    p.text(15, 24, "Account holder: J Whitlock", 9)
    p.text(15, 28.5, "Roll number NG-2210-5501", 9)
    p.text(282, 24, "From 01/01/2026 to 30/11/2026", 9, align="r")
    p.text(282, 28.5, "Interest rate 3.75% gross a year, variable", 9, align="r")
    p.line(15, 32, 282, 32, 0.4)
    y = 41
    cols = [(15, "Date", "l"), (45, "Description", "l"), (225, "Amount", "r"), (282, "Balance", "r")]
    for x, h, a in cols:
        p.text(x, y, h, 9, bold=True, align=a)
    p.line(15, y + 2, 282, y + 2, 0.25)
    y += 7
    p.text(15, y, "01/01/2026", 9)
    p.text(45, y, "Opening balance", 9)
    p.text(282, y, money(opening), 9, align="r")
    y += 5.2
    for d, desc, amt, b in rows:
        p.text(15, y, f"{d.day:02d}/{d.month:02d}/{d.year}", 9)
        p.text(45, y, desc, 9)
        p.text(225, y, ("-" if amt < 0 else "") + money(amt), 9, align="r")
        p.text(282, y, money(b), 9, align="r")
        y += 5.2
    p.text(15, y + 2, "30/11/2026", 9)
    p.text(45, y + 2, "Closing balance", 9, bold=True)
    p.text(282, y + 2, money(bal), 9, bold=True, align="r")
    p.text(15, 200, "Northgate Building Society is invented for these samples.", 7, grey=0.4)
    return [p]


# ---------------------------------- a hand-written PDF with an Identity-H font

def pennyroyal_pages(rnd, start=dt.date(2025, 12, 1), end=dt.date(2026, 1, 31), opening=6233):
    rows = []
    bal = opening
    d = start
    while d <= end:
        if d.day in (1,) :
            bal += 42000
            rows.append((d, "SALARY WEXCOMBE LEISURE", 0, 42000, bal))
        if d.day == 2:
            bal -= 39500
            rows.append((d, "STANDING ORDER RENT", 39500, 0, bal))
        if rnd.random() < 0.18:
            amt = rnd.randint(300, 4200)
            bal -= amt
            rows.append((d, rnd.choice(["CARD GROCER WEXCOMBE", "CARD BUS PASS TOP UP", "CARD PHARMACY"]), amt, 0, bal))
        d += dt.timedelta(days=1)
    p = Page()
    p.text(15, 20, "Pennyroyal Credit Union", 16, bold=True)
    p.text(15, 26, "Everyday account statement", 10)
    p.text(195, 20, "Member 004417", 9, align="r")
    p.text(195, 25, f"{long_date(start)} to {long_date(end)}", 9, align="r")
    y = 40
    for x, h, a in [(15, "Date", "l"), (36, "Details", "l"), (140, "Withdrawals", "r"),
                    (168, "Deposits", "r"), (195, "Balance", "r")]:
        p.text(x, y, h, 9, bold=True, align=a)
    y += 6
    p.text(15, y, short_date(start), 9)
    p.text(36, y, "Opening balance", 9)
    p.text(195, y, ("-" if opening < 0 else "") + money(opening), 9, align="r")
    y += 5
    for d, desc, w, dep, b in rows:
        p.text(15, y, short_date(d), 9)
        p.text(36, y, desc, 9)
        if w:
            p.text(140, y, money(w), 9, align="r")
        if dep:
            p.text(168, y, money(dep), 9, align="r")
        p.text(195, y, ("-" if b < 0 else "") + money(b), 9, align="r")
        y += 5
    p.text(15, 285, "Pennyroyal Credit Union is invented for these samples. Page 1 of 1", 7)
    return [p], bal


def write_identity_h_pdf(pages, path, to_unicode=True):
    """A PDF with a composite (Type0, Identity-H) font, TJ kerning, the page
    header in a form XObject, objects packed in an object stream and an xref
    stream with a PNG predictor: the insides of many real bank statements."""
    from fontTools.ttLib import TTFont as FTFont
    from fontTools import subset

    text = "".join(it[3] for p in pages for it in p.items if it[0] == "text")
    fonts = {}
    for key, path_ttf in (("R", REG), ("B", BOLD)):
        ft = FTFont(path_ttf, recalcTimestamp=False)
        cmap = ft.getBestCmap()
        order = ft.getGlyphOrder()
        gid_of = {ch: order.index(cmap[ord(ch)]) for ch in set(text) if ord(ch) in cmap}
        opts = subset.Options()
        opts.retain_gids = True
        opts.notdef_outline = True
        opts.name_IDs = ["*"]
        sub = subset.Subsetter(opts)
        sub.populate(unicodes=[ord(c) for c in set(text)])
        sub.subset(ft)
        buf = io.BytesIO()
        ft.save(buf)
        upem = ft["head"].unitsPerEm
        adv = {g: ft["hmtx"][order[g]][0] * 1000 // upem for g in gid_of.values()}
        fonts[key] = {"data": buf.getvalue(), "gid": gid_of, "adv": adv,
                      "name": "AAAAAB+LiberationSans" + ("-Bold" if key == "B" else "")}

    objs = {}  # num -> bytes (dict text) ; streams stored separately
    streams = {}

    def width_of(s, f, size):
        return sum(fonts[f]["adv"][fonts[f]["gid"][c]] for c in s) * size / 1000

    def tj(s, f):
        parts = []
        run = ""
        for i, ch in enumerate(s):
            run += "%04X" % fonts[f]["gid"][ch]
            # kern after capital A and V like a typesetter would
            if ch in "AV" and i < len(s) - 1:
                parts.append("<" + run + ">")
                parts.append("-18")
                run = ""
        if run:
            parts.append("<" + run + ">")
        return "[" + " ".join(parts) + "] TJ"

    def kern_w(s, f, size):
        k = sum(1 for i, ch in enumerate(s) if ch in "AV" and i < len(s) - 1)
        return width_of(s, f, size) - k * 18 * size / 1000

    num = [0]

    def new():
        num[0] += 1
        return num[0]

    catalog, pages_obj = new(), new()
    font_objs = {}
    for key in ("R", "B"):
        f = fonts[key]
        t0, cid, desc, ff, tu = new(), new(), new(), new(), new()
        font_objs[key] = t0
        gids = sorted(set(f["gid"].values()))
        w_arr = " ".join(f"{g} [{f['adv'][g]}]" for g in gids)
        tu_ref = f" /ToUnicode {tu} 0 R" if to_unicode else ""
        objs[t0] = f"<< /Type /Font /Subtype /Type0 /BaseFont /{f['name']} /Encoding /Identity-H /DescendantFonts [{cid} 0 R]{tu_ref} >>"
        objs[cid] = f"<< /Type /Font /Subtype /CIDFontType2 /BaseFont /{f['name']} /CIDSystemInfo << /Registry (Adobe) /Ordering (Identity) /Supplement 0 >> /FontDescriptor {desc} 0 R /DW 556 /W [{w_arr}] /CIDToGIDMap /Identity >>"
        objs[desc] = f"<< /Type /FontDescriptor /FontName /{f['name']} /Flags 32 /FontBBox [-543 -303 1301 979] /ItalicAngle 0 /Ascent 905 /Descent -212 /CapHeight 716 /StemV 80 /FontFile2 {ff} 0 R >>"
        streams[ff] = ("<< /Length1 %d" % len(f["data"]), f["data"])
        cm = ["/CIDInit /ProcSet findresource begin", "12 dict begin", "begincmap",
              "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
              "/CMapName /Adobe-Identity-UCS def", "/CMapType 2 def",
              "1 begincodespacerange", "<0000> <FFFF>", "endcodespacerange"]
        pairs = sorted((g, ch) for ch, g in f["gid"].items())
        for i in range(0, len(pairs), 100):
            chunk = pairs[i:i + 100]
            cm.append(f"{len(chunk)} beginbfchar")
            cm += [f"<{g:04X}> <{ord(ch):04X}>" for g, ch in chunk]
            cm.append("endbfchar")
        cm += ["endcmap", "CMapName currentdict /CMap defineresource pop", "end", "end"]
        streams[tu] = ("<<", "\n".join(cm).encode())
    page_nums = []
    for p in pages:
        pg, content, form = new(), new(), new()
        page_nums.append(pg)
        H = p.h * mm
        head, body = [], []
        for it in p.items:
            if it[0] != "text":
                continue
            _, x, y, s, sz, bold, align, grey = it
            f = "B" if bold else "R"
            w = kern_w(s, f, sz)
            xx = x * mm - (w if align == "r" else w / 2 if align == "c" else 0)
            op = f"BT /F{f} {sz:g} Tf 1 0 0 1 {xx:.2f} {H - y * mm:.2f} Tm {tj(s, f)} ET"
            (head if y < 32 else body).append(op)
        streams[form] = (f"<< /Type /XObject /Subtype /Form /BBox [0 0 {p.w * mm:.2f} {H:.2f}] /Resources << /Font << /FR {font_objs['R']} 0 R /FB {font_objs['B']} 0 R >> >>",
                         zlib.compress("\n".join(head).encode()), True)
        streams[content] = ("<<", zlib.compress(("q 1 0 0 1 0 0 cm /Hd Do Q\n" + "\n".join(body)).encode()), True)
        objs[pg] = (f"<< /Type /Page /Parent {pages_obj} 0 R /Contents {content} 0 R "
                    f"/Resources << /Font << /FR {font_objs['R']} 0 R /FB {font_objs['B']} 0 R >> /XObject << /Hd {form} 0 R >> >> >>")
    objs[catalog] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>"
    objs[pages_obj] = (f"<< /Type /Pages /Kids [{' '.join(f'{n} 0 R' for n in page_nums)}] /Count {len(page_nums)} "
                       f"/MediaBox [0 0 {pages[0].w * mm:.2f} {pages[0].h * mm:.2f}] >>")

    out = bytearray(b"%PDF-1.5\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    # streams written as ordinary objects
    for n in sorted(streams):
        st = streams[n]
        head, data = st[0], st[1]
        if not (len(st) > 2 and st[2]):
            data = zlib.compress(data)
        offsets[n] = len(out)
        out += (f"{n} 0 obj\n{head} /Filter /FlateDecode /Length {len(data)} >>\nstream\n").encode()
        out += data + b"\nendstream\nendobj\n"
    # dictionaries packed into one object stream
    packed = sorted(objs)
    objstm = new()
    header, body = [], b""
    for n in packed:
        header.append(f"{n} {len(body)}")
        body += objs[n].encode() + b"\n"
    hdr = (" ".join(header) + "\n").encode()
    data = zlib.compress(hdr + body)
    offsets[objstm] = len(out)
    out += (f"{objstm} 0 obj\n<< /Type /ObjStm /N {len(packed)} /First {len(hdr)} /Filter /FlateDecode /Length {len(data)} >>\nstream\n").encode() + data + b"\nendstream\nendobj\n"
    xref = new()
    size = xref + 1
    rows = []
    for n in range(size):
        if n == 0:
            rows.append((0, 0, 255))
        elif n in offsets:
            rows.append((1, offsets[n], 0))
        elif n == xref:
            rows.append((1, len(out), 0))
        else:
            rows.append((2, objstm, packed.index(n)))
    raw = b"".join(struct.pack(">BIB", a, b, c)[0:1] + struct.pack(">I", b)[1:] + bytes([c]) for a, b, c in rows)
    # PNG "Up" predictor, 5 bytes per row
    cols = 5
    pred = bytearray()
    prev = bytes(cols)
    for i in range(0, len(raw), cols):
        row = raw[i:i + cols]
        pred.append(2)
        pred += bytes((row[j] - prev[j]) & 255 for j in range(cols))
        prev = row
    data = zlib.compress(bytes(pred))
    xref_at = len(out)
    out += (f"{xref} 0 obj\n<< /Type /XRef /Size {size} /W [1 3 1] /Root {catalog} 0 R "
            f"/ID [<4361727269656446776431> <4361727269656446776431>] "
            f"/Filter /FlateDecode /DecodeParms << /Predictor 12 /Columns 5 >> /Length {len(data)} >>\nstream\n").encode()
    out += data + b"\nendstream\nendobj\n"
    out += f"startxref\n{xref_at}\n%%EOF\n".encode()
    with open(path, "wb") as fh:
        fh.write(bytes(out))


# ------------------------------- amounts on the last line, CR and DR balances

def thistle_pages(rnd):
    """A building society current account that prints long details over two
    lines with the date on the first and the figures on the last, Debit and
    Credit headings, and balances marked CR (in credit) or DR (overdrawn)."""
    rows = []
    bal = 21544
    opening = bal
    d = dt.date(2026, 10, 1)
    while d <= dt.date(2026, 10, 31):
        if d.day == 1:
            bal += 160000
            rows.append((d, ["BANK GIRO CREDIT", "WEXCOMBE LEISURE TRUST SALARY OCT"], 0, 160000, bal))
        if d.day == 2:
            bal -= 92500
            rows.append((d, ["STANDING ORDER", "ROOM RENT 14 HARBOUR STEPS"], 92500, 0, bal))
        if d.day in (6, 13, 20, 27):
            amt = rnd.randint(2400, 6800)
            bal -= amt
            rows.append((d, ["CARD PURCHASE", "WEXCOMBE GROCERS"], amt, 0, bal))
        if d.day == 18:
            bal -= 74000
            rows.append((d, ["TRANSFER TO SAVINGS"], 74000, 0, bal))
        if d.day == 24:
            bal -= 38200
            rows.append((d, ["DIRECT DEBIT", "WEXCOMBE COUNCIL TAX", "REF 88412207"], 38200, 0, bal))
        d += dt.timedelta(days=1)
    p = Page()
    p.text(15, 20, "Thistle Mutual", 16, bold=True)
    p.text(195, 20, "Current account statement", 11, bold=True, align="r")
    p.text(195, 26, "Statement date 31/10/2026", 9, align="r")
    p.text(15, 30, "Account 7730 0451 8862", 9)
    y = 44
    for x, hd, a in [(15, "Date", "l"), (38, "Description", "l"), (145, "Debit", "r"), (170, "Credit", "r"), (195, "Balance", "r")]:
        p.text(x, y, hd, 9, bold=True, align=a)
    p.line(15, y + 1.8, 195, y + 1.8, 0.3)
    y += 6.5
    mark = lambda b: money(b) + (" DR" if b < 0 else " CR")
    p.text(15, y, "01/10/2026", 9)
    p.text(38, y, "Opening balance", 9)
    p.text(195, y, mark(opening), 9, align="r")
    y += 5
    for d, desc, out, inn, b in rows:
        p.text(15, y, f"{d.day:02d}/{d.month:02d}/{d.year}", 9)
        for k, part in enumerate(desc):
            p.text(38, y, part, 9)
            if k < len(desc) - 1:
                y += 4.4
        if out:
            p.text(145, y, money(out), 9, align="r")
        if inn:
            p.text(170, y, money(inn), 9, align="r")
        p.text(195, y, mark(b), 9, align="r")
        y += 5.6
    p.text(38, y, "Closing balance", 9, bold=True)
    p.text(195, y, mark(bal), 9, bold=True, align="r")
    p.text(15, 285, "Thistle Mutual is invented for these samples.", 7, grey=0.4)
    return [p]


# ------------------------------------------- a Czech statement, 1 234,56 style

def lipova_pages(rnd):
    """A Czech bank's statement in Czech: dates as 01.09.2026, amounts with a
    space between thousands and a decimal comma, one signed amount column."""
    rows = []
    bal = 1843050
    opening = bal
    d = dt.date(2026, 9, 1)
    while d <= dt.date(2026, 9, 30):
        if d.day == 5:
            bal += 2850000
            rows.append((d, "Mzda září", 2850000, bal))
        if d.day == 8:
            bal -= 1450000
            rows.append((d, "Nájem byt Brno", -1450000, bal))
        if d.weekday() == 4:
            amt = rnd.randint(25000, 189000)
            bal -= amt
            rows.append((d, "Platba kartou Potraviny U Lípy", -amt, bal))
        if d.day == 21:
            bal -= 69900
            rows.append((d, "Inkaso Telefon Modrá síť", -69900, bal))
        d += dt.timedelta(days=1)
    czk = lambda v: ("-" if v < 0 else "") + f"{abs(v) // 100:,}".replace(",", " ") + "," + f"{abs(v) % 100:02d}"
    total_in = sum(r[2] for r in rows if r[2] > 0)
    total_out = -sum(r[2] for r in rows if r[2] < 0)
    p = Page()
    p.text(15, 20, "Banka Lipová", 16, bold=True)
    p.text(195, 20, "Výpis z účtu č. 9", 11, bold=True, align="r")
    p.text(15, 28, "Číslo účtu: 2400417730/7999", 9)
    p.text(15, 33, "Měna: CZK", 9)
    p.text(195, 28, "Období: 01.09.2026 - 30.09.2026", 9, align="r")
    p.rect(15, 38, 180, 22, 0.93)
    for k, (lab, v) in enumerate([("Počáteční zůstatek", opening), ("Příjmy", total_in), ("Výdaje", total_out), ("Konečný zůstatek", bal)]):
        p.text(19, 44 + k * 4.6, lab, 9, bold=k == 3)
        p.text(100, 44 + k * 4.6, czk(v), 9, align="r", bold=k == 3)
    y = 70
    for x, hd, a in [(15, "Datum", "l"), (40, "Popis transakce", "l"), (160, "Částka", "r"), (195, "Zůstatek", "r")]:
        p.text(x, y, hd, 9, bold=True, align=a)
    p.line(15, y + 1.8, 195, y + 1.8, 0.3)
    y += 6.5
    for d, desc, v, b in rows:
        p.text(15, y, f"{d.day:02d}.{d.month:02d}.{d.year}", 9)
        p.text(40, y, desc, 9)
        p.text(160, y, czk(v), 9, align="r")
        p.text(195, y, czk(b), 9, align="r")
        y += 5
    p.text(15, 285, "Banka Lipová je vymyšlená banka pro ukázkové výpisy. Banka Lipova is invented for these samples.", 7, grey=0.4)
    return [p]


# ------------------------------- headings nobody else uses, money in first

def quayside_pages(rnd, start, end, opening):
    """A small bank whose headings match no one else's ("When", "What
    happened", "Into account", "Out of account", "Left after") and which
    prints money in to the left of money out."""
    rows = []
    bal = opening
    d = start
    while d <= end:
        if d.day == 1:
            bal += 31250
            rows.append((d, "ALLOWANCE FROM PARENTS", 31250, 0, bal))
        if d.weekday() in (1, 4) and rnd.random() < 0.8:
            amt = rnd.randint(350, 2400)
            bal -= amt
            rows.append((d, rnd.choice(["STUDENT UNION SHOP", "CAMPUS COFFEE", "BUS FARE", "BOOKSHOP"]), 0, amt, bal))
        if d.day == 12:
            bal -= 1199
            rows.append((d, "PHONE CONTRACT", 0, 1199, bal))
        if d.day == 20:
            bal += 8000
            rows.append((d, "TUTORING PAYMENT", 8000, 0, bal))
        d += dt.timedelta(days=1)
    p = Page()
    p.text(15, 20, "Quayside Bank", 16, bold=True)
    p.text(195, 20, "Student account", 11, bold=True, align="r")
    p.text(195, 26, f"{long_date(start)} to {long_date(end)}", 9, align="r")
    p.text(15, 27, "Account number 55120934", 9)
    y = 42
    for x, hd, a in [(15, "When", "l"), (40, "What happened", "l"), (140, "Into account", "r"), (168, "Out of account", "r"), (195, "Left after", "r")]:
        p.text(x, y, hd, 9, bold=True, align=a)
    p.line(15, y + 1.8, 195, y + 1.8, 0.3)
    y += 6.5
    p.text(15, y, short_date(start), 9)
    p.text(40, y, "Brought forward", 9)
    p.text(195, y, money(opening), 9, align="r")
    y += 5
    for d, desc, inn, out, b in rows:
        p.text(15, y, short_date(d), 9)
        p.text(40, y, desc, 9)
        if inn:
            p.text(140, y, money(inn), 9, align="r")
        if out:
            p.text(168, y, money(out), 9, align="r")
        p.text(195, y, money(b), 9, align="r")
        y += 5
    p.text(15, 285, "Quayside Bank is invented for these samples.", 7, grey=0.4)
    return [p], bal


# ------------------------------------------------------------------ others

def letter_pages():
    p = Page()
    p.text(15, 20, "Wexcombe District Council", 14, bold=True)
    p.text(15, 40, "Dear J Whitlock,", 10)
    lines = ["Thank you for renewing your street trading consent for Market Row.",
             "Your consent runs from 1 January 2027 to 31 December 2027.",
             "The fee of 240.00 was received on 3 November 2026.",
             "Please keep this letter with your consent card.",
             "", "Yours sincerely,", "Licensing team"]
    for i, s in enumerate(lines):
        p.text(15, 50 + i * 6, s, 10)
    p.text(15, 285, "This letter is invented for the Carried forward samples.", 7)
    return [p]


def main():
    rnd = random.Random(20261221)
    register_fonts()
    os.makedirs(AWK, exist_ok=True)
    opening = 18463
    sheet = 108
    months = [(2026, 6), (2026, 7), (2026, 8), (2026, 9), (2026, 10), (2026, 11)]
    for y, m in months:
        start = dt.date(y, m, 1)
        end = (dt.date(y, m + 1, 1) if m < 12 else dt.date(y + 1, 1, 1)) - dt.timedelta(days=1)
        rows, closing = kestrel_vale_transactions(start, end, opening, rnd)
        pages, closing2 = kestrel_vale_pages(start, end, opening, rows, sheet)
        assert closing == closing2
        sheet += len(pages)
        name = f"kestrel-vale-{y}-{m:02d}.pdf"
        if m >= 9:
            render_reportlab(pages, os.path.join(OUT, name), title=f"Statement {MONTHS[m-1]} {y}")
        elif m == 8:
            # Online banking often serves "fast web view" (linearised) files,
            # with the first page's objects at the front. A download that
            # stops part way keeps page 1 and loses the rest.
            tmp = os.path.join(AWK, "_full.pdf")
            lin = os.path.join(AWK, "_lin.pdf")
            render_reportlab(pages, tmp, title=f"Statement {MONTHS[m-1]} {y}")
            subprocess.run(["qpdf", "--static-id", "--linearize", tmp, lin], check=True)
            data = open(lin, "rb").read()
            os.remove(tmp)
            os.remove(lin)
            with open(os.path.join(AWK, "kestrel-vale-2026-08 (download cut short).pdf"), "wb") as fh:
                fh.write(data[: int(len(data) * 0.55)])
        elif m == 7:
            render_scan_pdf(pages, os.path.join(AWK, "kestrel-vale-2026-07 (scanned with text layer).pdf"), True, 70)
        elif m == 6:
            render_scan_pdf(pages, os.path.join(AWK, "kestrel-vale-2026-06 (scanned picture only).pdf"), False, 60)
        if m == 11:
            nov_rows, nov_closing = rows, closing
        opening = closing

    pages, info = larkspur_card(rnd)
    tmp = os.path.join(OUT, "_card.pdf")
    render_reportlab(pages, tmp, fonts=("Helvetica", "Helvetica-Bold"), title="Card statement")
    # Locked against editing only, as many card statements are: opens without a password.
    subprocess.run(["qpdf", "--static-id", "--allow-weak-crypto", "--encrypt", "", "larkspur-owner", "128", "--use-aes=n",
                    "--modify=none", "--", tmp, os.path.join(OUT, "larkspur-card-2026-11.pdf")], check=True)
    os.remove(tmp)

    tmp = os.path.join(AWK, "_saver.pdf")
    render_reportlab(northgate_saver(rnd), tmp, rotate=90, title="Saver statement")
    subprocess.run(["qpdf", "--static-id", "--static-aes-iv", "--encrypt", "fudge", "northgate-owner", "256",
                    "--", tmp, os.path.join(AWK, "northgate-saver-2026 (password is fudge).pdf")], check=True)
    os.remove(tmp)

    pages, closing = pennyroyal_pages(rnd)
    write_identity_h_pdf(pages, os.path.join(AWK, "pennyroyal-2025-12-to-2026-01.pdf"))
    render_reportlab(letter_pages(), os.path.join(AWK, "council-letter (not a statement).pdf"), title="Letter")
    # the same credit union statement from a system that leaves out the map
    # from its font's glyphs to letters, so the letters must come from the font
    pages, _ = pennyroyal_pages(random.Random(7), dt.date(2026, 2, 1), dt.date(2026, 3, 31), closing)
    write_identity_h_pdf(pages, os.path.join(AWK, "pennyroyal-2026-02-to-03 (font without a letter map).pdf"), to_unicode=False)
    render_reportlab(thistle_pages(rnd), os.path.join(AWK, "thistle-mutual-2026-10.pdf"), title="Statement")
    render_reportlab(lipova_pages(rnd), os.path.join(AWK, "banka-lipova-2026-09.pdf"), title="Vypis")
    qrnd = random.Random(1102)
    pages, qbal = quayside_pages(qrnd, dt.date(2026, 10, 1), dt.date(2026, 10, 31), 4810)
    render_reportlab(pages, os.path.join(AWK, "quayside-2026-10 (headings nobody else uses).pdf"), title="Statement")
    pages, qbal = quayside_pages(qrnd, dt.date(2026, 11, 1), dt.date(2026, 11, 30), qbal)
    render_reportlab(pages, os.path.join(AWK, "quayside-2026-11 (headings nobody else uses).pdf"), title="Statement")

    # What the online bank offers for recent months: a CSV download, newest
    # first, overlapping the November PDF and running on into December.
    drnd = random.Random(1218)
    dec_rows, _ = kestrel_vale_transactions(dt.date(2026, 12, 1), dt.date(2026, 12, 18), nov_closing, drnd)
    recent = [r for r in nov_rows if r["date"].day >= 16] + dec_rows
    lines = ["Transaction Date,Transaction Type,Sort Code,Account Number,Transaction Description,Debit Amount,Credit Amount,Balance"]
    for r in reversed(recent):
        lines.append(",".join([
            f"{r['date'].day:02d}/{r['date'].month:02d}/{r['date'].year}", r["code"], "'09-01-26", "31415926",
            " ".join(r["desc"]), money(r["out"], sep=False) if r["out"] else "", money(r["in"], sep=False) if r["in"] else "",
            ("-" if r["bal"] < 0 else "") + money(r["bal"], sep=False)]))
    with open(os.path.join(AWK, "kestrel-vale-export-2026-11-16-to-12-18.csv"), "w", newline="") as fh:
        fh.write("\r\n".join(lines) + "\r\n")

    # The card's recent payments as an OFX download, carrying on from the
    # November statement.
    crnd = random.Random(1217)
    owed = info["new"]
    tx = []
    d = dt.date(2026, 11, 18)
    while d <= dt.date(2026, 12, 17):
        if crnd.random() < 0.3:
            amt = crnd.randint(450, 7800)
            tx.append((d, crnd.choice(["WEXCOMBE BAKERS SUPPLY", "OAKSHED HARDWARE", "CORNER CAFE WEXCOMBE", "PRINTSMITH LABELS"]), -amt))
        if d == dt.date(2026, 12, 9):
            tx.append((d, "PAYMENT RECEIVED - THANK YOU", owed))
        d += dt.timedelta(days=1)
    owed_after = owed - sum(t[2] for t in tx)
    ofx = ["OFXHEADER:100", "DATA:OFXSGML", "VERSION:102", "SECURITY:NONE", "ENCODING:USASCII", "CHARSET:1252", "COMPRESSION:NONE", "OLDFILEUID:NONE", "NEWFILEUID:NONE", "",
           "<OFX><SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>20261218090000<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>",
           "<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS><CURDEF>GBP<CCACCTFROM><ACCTID>XXXXXXXXXXXX7392</CCACCTFROM>",
           "<BANKTRANLIST><DTSTART>20261118<DTEND>20261217"]
    for k, (d, name, v) in enumerate(tx):
        ofx.append(f"<STMTTRN><TRNTYPE>{'CREDIT' if v > 0 else 'DEBIT'}<DTPOSTED>{d.year}{d.month:02d}{d.day:02d}000000<TRNAMT>{'-' if v < 0 else ''}{money(v, sep=False)}<FITID>LK{k + 1:05d}<NAME>{name.replace('&', '&amp;')}</STMTTRN>")
    ofx.append(f"</BANKTRANLIST><LEDGERBAL><BALAMT>-{money(owed_after, sep=False)}<DTASOF>20261217</LEDGERBAL></CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>")
    with open(os.path.join(AWK, "larkspur-card-recent.ofx"), "w", newline="") as fh:
        fh.write("\r\n".join(ofx) + "\r\n")

    # A whole year in one file, as banks send when asked for "a statement for
    # the tax year": the same layout running on for page after page.
    yrnd = random.Random(2025)
    yrows, yclose = kestrel_vale_transactions(dt.date(2025, 1, 1), dt.date(2025, 12, 31), 52210, yrnd)
    ypages, _ = kestrel_vale_pages(dt.date(2025, 1, 1), dt.date(2025, 12, 31), 52210, yrows, 41)
    render_reportlab(ypages, os.path.join(AWK, "kestrel-vale-2025 (a whole year, %d pages).pdf" % len(ypages)), title="Statement 2025")

    # The autumn statements again, zipped the way an online bank's
    # "download all" button gives them.
    zpath = os.path.join(AWK, "statements-download.zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for m in (9, 10):
            name = f"kestrel-vale-2026-{m:02d}.pdf"
            info = zipfile.ZipInfo("Statements/" + name, date_time=(2026, 12, 1, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, open(os.path.join(OUT, name), "rb").read())
    print("samples written to", OUT)


if __name__ == "__main__":
    main()
