"""Make the invented sample files in samples/.

Everything here is made up: the club, the lecture, the shop and the society do not exist.
The same seed always gives the same files.

    python tools/make_samples.py

Needs reportlab, pypdf and Pillow (see requirements.txt).
"""

import io
import os
import random

from PIL import Image, ImageDraw
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import RectangleObject
from reportlab.lib.colors import Color, HexColor, white
from reportlab.lib.pagesizes import A4, A5, landscape
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab import rl_config

rl_config.invariant = 1  # same bytes every run

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "samples")
AWK = os.path.join(OUT, "awkward")
rng = random.Random(20261225)

NAVY = HexColor("#1d2a44")
RED = HexColor("#b3262e")
GREY = HexColor("#6b7078")
PALE = HexColor("#eef1f5")

FIRST = ["Tom", "Josh", "Ollie", "Sam", "Ben", "Harry", "Jack", "Ethan", "Luke", "Callum", "Ryan", "Dan", "Alfie", "Kieran",
         "Max", "Ted", "Rhys", "Owen", "Finn", "Leo", "Jamie", "Adam", "Will", "Nathan", "Joe", "Toby", "Matt"]
LAST = ["Avery", "Brook", "Carver", "Dunmore", "Ellery", "Fenwick", "Garside", "Holt", "Ingram", "Jessop", "Kettle", "Lowry",
        "Marsh", "Nuttall", "Orme", "Pargeter", "Quill", "Rendle", "Stobart", "Tamsett", "Upton", "Varley", "Whitlock", "Yeo"]
WORDS = ("the club season squad training pitch supporters kick-off clubhouse volunteers juniors league coach match half "
         "second team bar raffle tickets weekend away trip sponsors thanks members committee fixture result tries "
         "scrum line-out tackle defence attack cup round evening social youth section minis families welcome").split()


def sentence(n=None):
    n = n or rng.randint(9, 17)
    words = [rng.choice(WORDS) for _ in range(n)]
    return " ".join(words).capitalize() + "."


def paragraph(n=None):
    return " ".join(sentence() for _ in range(n or rng.randint(3, 5)))


def wrap(c, text, x, y, width, size=10.5, leading=None, font="Helvetica", colour=NAVY):
    leading = leading or size * 1.38
    c.setFont(font, size)
    c.setFillColor(colour)
    words = text.split()
    line = ""
    for w in words:
        trial = (line + " " + w).strip()
        if c.stringWidth(trial, font, size) > width:
            c.drawString(x, y, line)
            y -= leading
            line = w
        else:
            line = trial
    if line:
        c.drawString(x, y, line)
        y -= leading
    return y


def heading(c, text, x, y, size=20, colour=NAVY):
    c.setFont("Helvetica-Bold", size)
    c.setFillColor(colour)
    c.drawString(x, y, text)
    return y - size * 1.5


def folio(c, n, w):
    c.setFont("Helvetica", 7)
    c.setFillColor(GREY)
    c.drawCentredString(w / 2, 12 * mm, "Brackenford RFC matchday programme  |  %d" % n)


def name():
    return rng.choice(FIRST) + " " + rng.choice(LAST)


# ------------------------------------------------------------------ the match programme
def programme(path):
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle("Brackenford RFC matchday programme")
    c.setAuthor("Brackenford RFC (invented sample)")
    w, h = A4
    m = 20 * mm
    # 1 cover
    c.setFillColor(NAVY)
    c.rect(0, 0, w, h, fill=1, stroke=0)
    c.setFillColor(RED)
    for i in range(7):
        c.rect(0, h * 0.42 + i * 22, w, 9, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 54)
    c.drawString(m, h - 60 * mm, "BRACKENFORD")
    c.setFont("Helvetica-Bold", 30)
    c.drawString(m, h - 75 * mm, "RFC  |  Matchday")
    c.setFont("Helvetica", 18)
    c.drawString(m, 70 * mm, "Brackenford v Hollin Moor")
    c.setFont("Helvetica", 13)
    c.drawString(m, 60 * mm, "Saturday 9 January 2027  |  kick-off 2.30pm  |  Mill Lane")
    c.setFont("Helvetica-Bold", 13)
    c.drawString(m, 40 * mm, "Programme  |  free to members")
    c.showPage()
    pages = [
        ("Welcome from the captain", "welcome"),
        ("Today's squads", "squads"),
        ("Club news", "news"),
        ("Results so far", "results"),
        ("Minis and juniors", "juniors"),
        ("With thanks to our sponsors", "sponsors"),
        ("Getting to Mill Lane", "map"),
        ("Season fixtures", "fixtures"),
        ("The half-time quiz", "quiz"),
        ("A short history", "history"),
        ("In the clubhouse", "menu"),
        ("Your notes", "notes"),
    ]
    for i, (title, kind) in enumerate(pages, start=2):
        if kind == "fixtures":
            c.setPageSize(landscape(A4))
            lw, lh = landscape(A4)
            y = heading(c, title, m, lh - m - 10, 22)
            c.setFont("Helvetica-Bold", 9.5)
            cols = [m, m + 40 * mm, m + 70 * mm, m + 150 * mm, m + 190 * mm]
            for x, label in zip(cols, ["Date", "Kick-off", "Opponent", "Home or away", "Result"]):
                c.drawString(x, y, label)
            y -= 16
            c.setFont("Helvetica", 9.5)
            opponents = ["Hollin Moor", "Ashby Vale", "Corrie Bank", "Thornfield", "Lydden Park", "Saltmarsh", "Penrose", "Old Quarrymen",
                         "Elm Cross", "Westry", "Hartwell", "Drayford"]
            DATES = ["9 Jan 2027", "16 Jan 2027", "23 Jan 2027", "30 Jan 2027", "6 Feb 2027", "13 Feb 2027", "20 Feb 2027",
                     "27 Feb 2027", "6 Mar 2027", "13 Mar 2027", "20 Mar 2027", "27 Mar 2027"]
            for k, opp in enumerate(opponents):
                if k % 2 == 0:
                    c.setFillColor(PALE)
                    c.rect(m - 4, y - 4, lw - 2 * m + 8, 15, fill=1, stroke=0)
                c.setFillColor(NAVY)
                c.drawString(cols[0], y, DATES[k])
                c.drawString(cols[1], y, "2.30pm" if k % 3 else "3.00pm")
                c.drawString(cols[2], y, opp)
                c.drawString(cols[3], y, "Home" if k % 2 == 0 else "Away")
                c.drawString(cols[4], y, "" if k else "today")
                y -= 17
            c.setFont("Helvetica", 7)
            c.setFillColor(GREY)
            c.drawString(m, 18 * mm, "* Kick-off times can move for cup weekends; the club page has the latest. Minibus seats for away games go on the clubhouse board.")
            c.setFont("Helvetica", 7)
            c.drawCentredString(lw / 2, 12 * mm, "Brackenford RFC matchday programme  |  %d" % i)
            c.showPage()
            c.setPageSize(A4)
            continue
        y = heading(c, title, m, h - m - 14, 22)
        if kind == "squads":
            for side, x in (("Brackenford", m), ("Hollin Moor", w / 2 + 5 * mm)):
                yy = heading(c, side, x, y, 13, RED)
                c.setFont("Helvetica", 10.5)
                c.setFillColor(NAVY)
                for k in range(1, 24):
                    c.drawString(x, yy, "%2d  %s" % (k, name()))
                    yy -= 15.5
                    if k == 15:
                        yy -= 6
        elif kind == "sponsors":
            bw, bh = (w - 2 * m - 10 * mm) / 2, 52 * mm
            sponsors = ["Mill Lane Motors", "The Weir Bakery", "Fenwick & Holt Joinery", "Quay Street Pick & Mix", "Brackenford Physio Rooms", "Corn Exchange Print Shop"]
            for k, sp in enumerate(sponsors):
                x = m + (k % 2) * (bw + 10 * mm)
                yy = y - 10 - (k // 2) * (bh + 8 * mm) - bh
                c.setFillColor(PALE)
                c.rect(x, yy, bw, bh, fill=1, stroke=0)
                c.setFillColor(NAVY)
                c.setFont("Helvetica-Bold", 14)
                c.drawString(x + 8 * mm, yy + bh - 14 * mm, sp)
                c.setFont("Helvetica", 9.5)
                c.drawString(x + 8 * mm, yy + bh - 21 * mm, "Proud to support the club this season.")
            c.setFont("Helvetica", 7)
            c.setFillColor(GREY)
            c.drawString(m, 24 * mm, "Sponsors are invented for this sample.")
        elif kind == "map":
            c.setStrokeColor(NAVY)
            c.setLineWidth(6)
            c.setStrokeColor(HexColor("#c9ced6"))
            c.line(m, y - 60 * mm, w - m, y - 30 * mm)
            c.line(w / 2, y - 5, w / 2 - 20 * mm, y - 120 * mm)
            c.setFillColor(RED)
            c.circle(w / 2 + 10 * mm, y - 70 * mm, 5 * mm, fill=1, stroke=0)
            c.setFillColor(NAVY)
            c.setFont("Helvetica-Bold", 11)
            c.drawString(w / 2 + 18 * mm, y - 72 * mm, "Mill Lane ground")
            wrap(c, paragraph(4), m, y - 135 * mm, w - 2 * m)
        elif kind == "notes":
            c.setStrokeColor(HexColor("#d5d9df"))
            c.setLineWidth(0.6)
            yy = y - 10
            while yy > 30 * mm:
                c.line(m, yy, w - m, yy)
                yy -= 9 * mm
        elif kind == "quiz":
            yy = y
            for k in range(1, 11):
                yy = wrap(c, "%d.  %s?" % (k, sentence(rng.randint(6, 11))[:-1]), m, yy, w - 2 * m, 10.5)
                yy -= 8
            c.setFont("Helvetica", 7)
            c.setFillColor(GREY)
            c.drawString(m, 24 * mm, "Answers on the clubhouse board after the final whistle.")
        else:
            yy = y
            for _ in range(rng.randint(4, 6)):
                yy = wrap(c, paragraph(), m, yy, w - 2 * m, 10.5)
                yy -= 9
            if kind == "results":
                c.setFont("Helvetica", 7)
                c.setFillColor(GREY)
                c.drawString(m, 24 * mm, "League table correct up to Sunday; points deductions are still under appeal.")
        folio(c, i, w)
        c.showPage()
    # 14 back cover
    c.setFillColor(RED)
    c.rect(0, 0, w, h, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 30)
    c.drawString(m, h / 2 + 20 * mm, "See you at Mill Lane")
    c.setFont("Helvetica", 14)
    c.drawString(m, h / 2, "Next home game: Saturday 23 January 2027 v Corrie Bank")
    c.setFont("Helvetica", 9)
    c.drawString(m, 25 * mm, "Brackenford RFC is an invented club, made up for this sample.")
    c.showPage()
    c.save()


# ------------------------------------------------------------------ lecture slides
def slides(path):
    W, H = 720, 405
    c = canvas.Canvas(path, pagesize=(W, H))
    c.setTitle("Operations Management, week 6: queues and capacity")
    titles = ["Queues and capacity", "Why queues form", "Arrivals are lumpy", "Service is lumpy too", "Utilisation",
              "The waiting-time curve", "Little's Law", "A worked example", "Adding a server", "Pooling queues",
              "Priority rules", "", "Measuring a real queue", "Case: the campus print shop", "What the data showed",
              "Three changes they tried", "What worked", "Common mistakes", "Seminar questions", "Reading for next week"]
    for i, t in enumerate(titles, start=1):
        if not t:
            c.showPage()  # an accidentally blank slide, as exports sometimes have
            continue
        c.setFillColor(HexColor("#0f3b47"))
        c.rect(0, H - 70, W, 70, fill=1, stroke=0)
        c.setFillColor(white)
        c.setFont("Helvetica-Bold", 30)
        c.drawString(40, H - 48, t)
        if i == 1:
            c.setFillColor(HexColor("#0f3b47"))
            c.setFont("Helvetica", 22)
            c.drawString(40, 200, "Operations Management, week 6")
            c.setFont("Helvetica", 16)
            c.drawString(40, 170, "Invented lecture slides for the Fold here sample")
        elif i in (6, 15):
            c.setStrokeColor(HexColor("#0f3b47"))
            c.setLineWidth(1.5)
            c.line(80, 60, 80, 290)
            c.line(80, 60, 640, 60)
            c.setStrokeColor(HexColor("#d9541e") if i == 6 else HexColor("#2a7f62"))
            c.setLineWidth(3)
            pts = []
            for k in range(0, 56):
                u = k / 60.0
                pts.append((80 + u * 560, 60 + min(225, 12 * u / max(0.02, 1 - u))))
            for a, b in zip(pts, pts[1:]):
                c.line(a[0], a[1], b[0], b[1])
            c.setFillColor(HexColor("#0f3b47"))
            c.setFont("Helvetica", 18)
            c.drawString(90, 300, "Waiting time" if i == 6 else "Minutes in the queue")
            c.drawString(470, 36, "Utilisation" if i == 6 else "Time of day")
        else:
            y = 290
            c.setFillColor(HexColor("#0f3b47"))
            for _ in range(rng.randint(3, 4)):
                words = [rng.choice("arrivals service capacity queue waiting rate time demand servers utilisation variability staff customers".split()) for _ in range(rng.randint(4, 7))]
                c.setFont("Helvetica", 22)
                c.drawString(60, y, "-  " + " ".join(words).capitalize())
                y -= 46
        c.setFont("Helvetica", 9)
        c.setFillColor(HexColor("#6b7078"))
        c.drawRightString(W - 20, 14, str(i))
        c.showPage()
    c.save()


# ------------------------------------------------------------------ shop window poster
def poster(path):
    w, h = A4
    c = canvas.Canvas(path, pagesize=A4)
    c.setTitle("Quay Street Pick & Mix: Christmas opening hours")
    c.setFillColor(HexColor("#fbe9f1"))
    c.rect(0, 0, w, h, fill=1, stroke=0)
    stripes = [HexColor("#e0457b"), HexColor("#ffffff"), HexColor("#2f9c95")]
    for i in range(14):
        c.setFillColor(stripes[i % 3])
        p = c.beginPath()
        x = -80 + i * 55
        p.moveTo(x, h)
        p.lineTo(x + 45, h)
        p.lineTo(x + 45 + 120, h - 120)
        p.lineTo(x + 120, h - 120)
        p.close()
        c.drawPath(p, fill=1, stroke=0)
    c.setFillColor(HexColor("#3b1f2b"))
    c.setFont("Helvetica-Bold", 46)
    c.drawString(20 * mm, h - 80 * mm, "Open over")
    c.drawString(20 * mm, h - 98 * mm, "Christmas")
    c.setFont("Helvetica", 16)
    c.drawString(20 * mm, h - 112 * mm, "Quay Street Pick & Mix")
    rows = [("Mon 21 to Wed 23 Dec", "9am to 8pm"), ("Christmas Eve", "9am to 3pm"), ("Christmas Day and Boxing Day", "closed"),
            ("Sun 27 to Wed 30 Dec", "10am to 5pm"), ("New Year's Eve", "10am to 2pm"), ("New Year's Day", "closed")]
    y = h - 140 * mm
    for label, hours in rows:
        c.setFillColor(HexColor("#3b1f2b"))
        c.setFont("Helvetica-Bold", 15)
        c.drawString(20 * mm, y, label)
        c.setFont("Helvetica", 15)
        c.drawRightString(w - 20 * mm, y, hours)
        c.setStrokeColor(HexColor("#e0457b"))
        c.setLineWidth(1)
        c.setDash(2, 3)
        c.line(20 * mm, y - 6, w - 20 * mm, y - 6)
        c.setDash()
        y -= 14 * mm
    for k in range(9):
        c.setFillColor(stripes[k % 3] if k % 3 != 1 else HexColor("#f2b134"))
        c.circle(25 * mm + k * 20 * mm, 30 * mm + (k % 2) * 8 * mm, 6 * mm, fill=1, stroke=0)
    c.setFont("Helvetica", 7)
    c.setFillColor(HexColor("#3b1f2b"))
    c.drawString(20 * mm, 12 * mm, "An invented shop, made up for the Fold here sample.")
    c.showPage()
    c.save()


# ------------------------------------------------------------------ society cards, front and back
def cards(path):
    W, H = 85 * mm, 55 * mm
    c = canvas.Canvas(path, pagesize=(W, H))
    c.setTitle("Harbourside Case Club membership card")
    c.setFillColor(HexColor("#123b5c"))
    c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(HexColor("#f4c542"))
    c.rect(0, 0, 6 * mm, H, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 13)
    c.drawString(11 * mm, H - 14 * mm, "Harbourside Case Club")
    c.setFont("Helvetica", 8)
    c.drawString(11 * mm, H - 20 * mm, "Member 2026 to 2027")
    c.setFont("Helvetica", 7)
    c.drawString(11 * mm, 12 * mm, "Name ..........................................")
    c.drawString(11 * mm, 7 * mm, "An invented society, made up for the sample.")
    c.showPage()
    c.setFillColor(white)
    c.rect(0, 0, W, H, fill=1, stroke=0)
    c.setFillColor(HexColor("#123b5c"))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(6 * mm, H - 9 * mm, "Spring term")
    c.setFont("Helvetica", 7.5)
    for k, (d, what) in enumerate([("Thu 14 Jan", "Case cracking night"), ("Thu 28 Jan", "Market sizing workshop"),
                                    ("Thu 11 Feb", "Mock interviews"), ("Sat 6 Mar", "Spring Case Cup")]):
        c.drawString(6 * mm, H - 16 * mm - k * 9.5, d)
        c.drawString(24 * mm, H - 16 * mm - k * 9.5, what)
    c.setFont("Helvetica", 6.5)
    c.setFillColor(HexColor("#6b7078"))
    c.drawString(6 * mm, 6 * mm, "Thursdays 6pm, Room 2.14 unless we say otherwise")
    c.showPage()
    c.save()


# ------------------------------------------------------------------ awkward files
def spreads(src, path):
    r = PdfReader(src)
    w = float(r.pages[0].mediabox.width)
    h = float(r.pages[0].mediabox.height)
    out = PdfWriter()
    out.add_page(r.pages[0])
    pages = list(r.pages)
    for i in range(1, len(pages) - 1, 2):
        spread = out.add_blank_page(width=2 * w, height=h)
        for k, p in enumerate((pages[i], pages[i + 1])):
            pw = float(p.mediabox.width)
            ph = float(p.mediabox.height)
            if pw > ph:  # a landscape page in a spread is shrunk to fit its half
                s = min(w / pw, h / ph)
                t = Transformation().scale(s).translate(k * w + (w - pw * s) / 2, (h - ph * s) / 2)
            else:
                t = Transformation().translate(k * w, 0)
            spread.merge_transformed_page(p, t)
    out.add_page(pages[-1])
    out.add_metadata({"/Title": "Brackenford programme (saved as spreads)"})
    with open(path, "wb") as f:
        out.write(f)


def handbook(path):
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    w, h = A5
    for i in range(1, 9):
        y = heading(c, "Volunteer handbook" if i == 1 else "Section %d" % (i - 1), 15 * mm, h - 25 * mm, 16)
        for _ in range(3):
            y = wrap(c, paragraph(3), 15 * mm, y, w - 30 * mm, 9.5)
            y -= 8
        c.setFont("Helvetica", 7)
        c.drawCentredString(w / 2, 10 * mm, str(i))
        c.showPage()
    c.save()
    r = PdfReader(io.BytesIO(buf.getvalue()))
    out = PdfWriter(clone_from=r)
    out.encrypt(user_password="", owner_password="committee-only", algorithm="AES-128", permissions_flag=0b0100)
    with open(path, "wb") as f:
        out.write(f)


def flyer_with_bleed(path):
    bleed = 3 * mm
    marks = 10 * mm
    w, h = A5
    W, H = w + 2 * (bleed + marks), h + 2 * (bleed + marks)
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(W, H))
    ox, oy = marks + bleed, marks + bleed
    c.setFillColor(HexColor("#2f9c95"))
    c.rect(marks, marks, w + 2 * bleed, h + 2 * bleed, fill=1, stroke=0)
    c.setFillColor(white)
    c.setFont("Helvetica-Bold", 30)
    c.drawString(ox + 12 * mm, oy + h - 40 * mm, "Quiz night")
    c.setFont("Helvetica", 14)
    c.drawString(ox + 12 * mm, oy + h - 52 * mm, "Friday 29 January, 7.30pm")
    c.drawString(ox + 12 * mm, oy + h - 60 * mm, "Teams of up to six")
    c.setFont("Helvetica", 7)
    c.drawString(ox + 12 * mm, oy + 12 * mm, "An invented event, made up for the Fold here sample.")
    c.setStrokeColor(Color(0, 0, 0))
    c.setLineWidth(0.25)
    for x in (ox, ox + w):
        c.line(x, 0, x, marks - 2)
        c.line(x, H, x, H - marks + 2)
    for y in (oy, oy + h):
        c.line(0, y, marks - 2, y)
        c.line(W, y, W - marks + 2, y)
    c.showPage()
    c.save()
    r = PdfReader(io.BytesIO(buf.getvalue()))
    out = PdfWriter(clone_from=r)
    page = out.pages[0]
    page.trimbox = RectangleObject([ox, oy, ox + w, oy + h])
    page.bleedbox = RectangleObject([ox - bleed, oy - bleed, ox + w + bleed, oy + h + bleed])
    with open(path, "wb") as f:
        out.write(f)


def scanned_sideways(path):
    # a scanner that stored an upright letter as landscape and set /Rotate to turn it back
    img = Image.new("L", (1240, 1754), 250)
    d = ImageDraw.Draw(img)
    for row in range(40):
        y = 180 + row * 36
        x = 140
        while x < 1080:
            wlen = rng.randint(30, 120)
            d.rectangle([x, y, x + wlen, y + 14], fill=rng.randint(30, 80))
            x += wlen + rng.randint(14, 24)
    d.rectangle([140, 80, 700, 120], fill=40)
    img = img.rotate(90, expand=True)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=60)
    w, h = 841.89, 595.28
    pbuf = io.BytesIO()
    c = canvas.Canvas(pbuf, pagesize=(w, h))
    from reportlab.lib.utils import ImageReader
    c.drawImage(ImageReader(io.BytesIO(buf.getvalue())), 0, 0, w, h)
    c.showPage()
    c.save()
    r = PdfReader(io.BytesIO(pbuf.getvalue()))
    out = PdfWriter(clone_from=r)
    out.pages[0].rotate(270)
    with open(path, "wb") as f:
        out.write(f)


def phone_photo(path):
    img = Image.new("RGB", (1600, 1200), (205, 215, 222))
    d = ImageDraw.Draw(img)
    for y in range(1200):
        shade = int(170 + 60 * y / 1200)
        d.line([(0, y), (1600, y)], fill=(shade - 30, shade - 20, shade))
    d.rectangle([380, 180, 1220, 1020], fill=(250, 248, 244))
    d.rectangle([440, 240, 1160, 420], fill=(224, 69, 123))
    for k in range(6):
        d.rectangle([440, 470 + k * 80, 440 + rng.randint(380, 700), 500 + k * 80], fill=(59, 31, 43))
    # stored on its side, with a note saying "turn me a quarter turn clockwise"
    img = img.rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6
    img.save(path, "JPEG", quality=72, exif=exif.tobytes(), dpi=(72, 72))


def cut_short(src, path):
    data = open(src, "rb").read()
    with open(path, "wb") as f:
        f.write(data[: int(len(data) * 0.6)])


def not_a_pdf(path):
    with open(path, "w", encoding="utf-8") as f:
        f.write("<!DOCTYPE html>\n<html><head><title>Session expired</title></head>\n<body><h1>Your session has expired</h1>"
                "<p>Please sign in again to download this file.</p></body></html>\n")


def main():
    os.makedirs(AWK, exist_ok=True)
    prog = os.path.join(OUT, "brackenford-programme.pdf")
    programme(prog)
    slides(os.path.join(OUT, "operations-lecture-slides.pdf"))
    poster(os.path.join(OUT, "window-poster.pdf"))
    cards(os.path.join(OUT, "case-club-card.pdf"))
    spreads(prog, os.path.join(AWK, "programme-saved-as-spreads.pdf"))
    handbook(os.path.join(AWK, "handbook-locked.pdf"))
    flyer_with_bleed(os.path.join(AWK, "quiz-flyer-with-bleed.pdf"))
    scanned_sideways(os.path.join(AWK, "scanned-letter-sideways.pdf"))
    phone_photo(os.path.join(AWK, "phone-photo-sideways.jpg"))
    cut_short(prog, os.path.join(AWK, "programme-cut-short.pdf"))
    not_a_pdf(os.path.join(AWK, "not-really-a.pdf"))
    for folder in (OUT, AWK):
        for name in sorted(os.listdir(folder)):
            p = os.path.join(folder, name)
            if os.path.isfile(p):
                print("%-60s %8d bytes" % (os.path.relpath(p, ROOT), os.path.getsize(p)))


if __name__ == "__main__":
    main()
