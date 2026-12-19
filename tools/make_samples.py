"""Make the sample documents for Nothing underneath.

Everything here is invented: the person, the building society, the employer,
the landlord, every number and every address. Phone numbers are from Ofcom's
ranges kept for drama (07700 900xxx and 01632 960xxx), email addresses use the
reserved .example domain, and account, card and National Insurance numbers are
made up to pass their check formulas without belonging to anyone.

Run from the repository root:

    python tools/make_samples.py

It writes the files in samples/ and samples/awkward/. The output is the same
every time (seeded random numbers, fixed dates), so tests can rely on it.
Needs Pillow (for the scanned letter and the phone screenshot) and pypdf (to
lock one payslip with a password), both in requirements.txt.
"""

import io
import os
import random
import zipfile
from datetime import date, timedelta

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "samples")
AWK = os.path.join(OUT, "awkward")

PERSON = "Mira Okafor"
ADDRESS = ["Flat 3", "27 Larch Row", "Hove", "BN3 9ZX"]
SORT = "52-41-08"
ACCOUNT = "31926604"
NI = "PX 52 71 06 A"
BIC = "FENMGB21"

# Helvetica widths (thousandths of an em) for right-aligning figures.
HELV = {c: w for c, w in zip(
    " !\"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~",
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
     556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015,
     667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
     278, 278, 278, 469, 556, 333,
     556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
     334, 260, 334, 584])}


def text_width(s, size):
    return sum(HELV.get(c, 556) for c in s) * size / 1000.0


def luhn_complete(partial):
    digits = [int(d) for d in partial]
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 0:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return partial + str((10 - total % 10) % 10)


def iban_gb(bank, sort, account):
    bban = bank + sort.replace("-", "") + account
    moved = bban + "GB00"
    num = "".join(str(ord(c) - 55) if c.isalpha() else c for c in moved)
    check = 98 - int(num) % 97
    raw = "GB%02d%s" % (check, bban)
    return " ".join(raw[i:i + 4] for i in range(0, len(raw), 4))


IBAN = iban_gb("FENM", SORT, ACCOUNT)
CARD = luhn_complete("400001234567890")


# ---------------------------------------------------------------- PDF writing

def pdf_str(s):
    b = s.encode("cp1252")
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


class Canvas:
    """A page's content stream, built with the few operators the samples need."""

    def __init__(self, w=595.0, h=842.0):
        self.w, self.h = w, h
        self.ops = []

    def text(self, x, y, s, size=9.0, bold=False, grey=0.0):
        font = b"/F2" if bold else b"/F1"
        self.ops.append(b"BT %s %.2f Tf %.3f g 1 0 0 1 %.2f %.2f Tm %s Tj ET" % (font, size, grey, x, y, pdf_str(s)))

    def rtext(self, x, y, s, size=9.0, bold=False):
        self.text(x - text_width(s, size), y, s, size, bold)

    def rect(self, x, y, w, h, grey=0.0):
        self.ops.append(b"%.3f g %.2f %.2f %.2f %.2f re f" % (grey, x, y, w, h))

    def colour_rect(self, x, y, w, h, rgb):
        self.ops.append(b"%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (rgb[0], rgb[1], rgb[2], x, y, w, h))

    def line(self, x0, y0, x1, y1, width=0.5, grey=0.6):
        self.ops.append(b"%.3f G %.2f w %.2f %.2f m %.2f %.2f l S" % (grey, width, x0, y0, x1, y1))

    def image(self, name, x, y, w, h):
        self.ops.append(b"q %.2f 0 0 %.2f %.2f %.2f cm /%s Do Q" % (w, h, x, y, name.encode()))

    def data(self):
        return b"\n".join(self.ops) + b"\n"


def pdf_date(d):
    return "D:%04d%02d%02d090000Z" % (d.year, d.month, d.day)


def build_pdf(pages, info=None, annots=None, images=None):
    """Write a PDF. pages: list of Canvas. info: dict for the Info dictionary.
    annots: {page_index: [annotation dict source bytes]}. images: {name: (jpeg bytes, w, h)}.
    Returns (bytes, layout) where layout gives object numbers for later updates."""
    objs = {}
    n = [0]

    def new(body=None):
        n[0] += 1
        objs[n[0]] = body
        return n[0]

    catalog = new()
    pages_obj = new()
    f1 = new(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = new(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    xobjs = {}
    for name, (jpg, iw, ih) in (images or {}).items():
        xobjs[name] = new(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n" % (iw, ih, len(jpg)) + jpg + b"\nendstream")
    xres = b" /XObject << " + b" ".join(b"/%s %d 0 R" % (k.encode(), v) for k, v in xobjs.items()) + b" >>" if xobjs else b""
    kids, contents = [], []
    for i, pg in enumerate(pages):
        data = pg.data()
        c = new(b"<< /Length %d >>\nstream\n" % len(data) + data + b"endstream")
        contents.append(c)
        annot_refs = b""
        if annots and i in annots:
            refs = []
            for a in annots[i]:
                refs.append(new(a))
            annot_refs = b" /Annots [" + b" ".join(b"%d 0 R" % r for r in refs) + b"]"
        p = new(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.0f %.0f] /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >>%s >> /Contents %d 0 R%s >>" % (pages_obj, pg.w, pg.h, f1, f2, xres, c, annot_refs))
        kids.append(p)
    objs[catalog] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj
    objs[pages_obj] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids) + b"] /Count %d >>" % len(kids)
    info_obj = None
    if info:
        info_obj = new(b"<< " + b" ".join(b"/%s %s" % (k.encode(), pdf_str(v)) for k, v in info.items()) + b" >>")
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for num in range(1, n[0] + 1):
        offsets[num] = out.tell()
        out.write(b"%d 0 obj\n" % num + objs[num] + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (n[0] + 1))
    for num in range(1, n[0] + 1):
        out.write(b"%010d 00000 n \n" % offsets[num])
    trailer = b"<< /Size %d /Root %d 0 R" % (n[0] + 1, catalog)
    if info_obj:
        trailer += b" /Info %d 0 R" % info_obj
    out.write(b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue(), {"size": n[0] + 1, "root": catalog, "info": info_obj, "contents": contents, "xref": xref}


def incremental_update(pdf, layout, replacements):
    """Append a saved edit: new versions of some objects, as a PDF editor does
    when it saves changes on top of the original instead of rewriting it."""
    out = io.BytesIO()
    out.write(pdf)
    offsets = {}
    for num, body in replacements.items():
        offsets[num] = out.tell()
        out.write(b"%d 0 obj\n" % num + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n")
    for num in sorted(offsets):
        out.write(b"%d 1\n%010d 00000 n \n" % (num, offsets[num]))
    trailer = b"<< /Size %d /Root %d 0 R /Prev %d" % (layout["size"], layout["root"], layout["xref"])
    if layout["info"]:
        trailer += b" /Info %d 0 R" % layout["info"]
    out.write(b"trailer\n" + trailer + b" >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue()


# ------------------------------------------------------------ the statements

MERCHANTS_OUT = [
    ("Greengate Grocers", 18, 64), ("Northline Rail", 9, 42), ("Quickbite Delivery", 14, 31),
    ("Brightside Gym", 29.99, 29.99), ("Corner Cafe Hove", 3.2, 8.9), ("Spoke and Pedal Repairs", 12, 55),
    ("Stream Plus subscription", 10.99, 10.99), ("Harbour Pharmacy", 4.5, 19), ("Book Barn Lewes", 7, 24),
    ("Lanes Laundrette", 6, 12), ("Moonrise Cinema", 9.5, 22),
]


def money(v):
    return "{:,.2f}".format(v)


def statement_rows(seed, start, opening, extra_fixed=None):
    rng = random.Random(seed)
    rows = []
    bal = opening
    d = start
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    fixed = {
        1: ("Rent: Larch Row Properties", -895.00),
        3: ("Transfer to A Okafor", -400.00),
        6: ("Card ending 7899 Brightside Gym", -29.99),
        28: ("Salary Copperleaf Studios Ltd", 1912.37),
        15: ("Student Loans Co refund", 46.20),
    }
    fixed.update(extra_fixed or {})
    while d <= end:
        if d.day in fixed:
            desc, amt = fixed[d.day]
            bal += amt
            rows.append((d, desc, amt, bal))
        if rng.random() < 0.55:
            name, lo, hi = rng.choice(MERCHANTS_OUT)
            amt = -round(rng.uniform(lo, hi), 2)
            bal += amt
            rows.append((d, "Card payment " + name, amt, bal))
        d += timedelta(days=1)
    return rows


def draw_statement(month_start, opening, seed, extra_note=None, extra_fixed=None):
    rows = statement_rows(seed, month_start, opening, extra_fixed)
    month_end = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    pages = []
    per_page = [17, 40]
    chunks = [rows[:per_page[0]], rows[per_page[0]:]]
    layout = {"account_boxes": [], "rows": rows}
    for pi, chunk in enumerate(chunks):
        c = Canvas()
        c.colour_rect(0, 800, 595, 42, (0.11, 0.27, 0.24))
        c.text(40, 815, "Fenmoor Building Society", 15, True, grey=1.0)
        c.text(400, 815, "Current account statement", 10, False, grey=1.0)
        if pi == 0:
            c.text(40, 760, "Ms " + PERSON, 10)
            for i, ln in enumerate(ADDRESS):
                c.text(40, 746 - i * 13, ln, 10)
            c.text(340, 760, "Statement period", 8.5, True)
            c.text(340, 748, "%s to %s" % (month_start.strftime("%-d %B %Y"), month_end.strftime("%-d %B %Y")), 9)
            c.text(340, 728, "Sort code: " + SORT, 9)
            c.text(340, 715, "Account number: " + ACCOUNT, 9)
            c.text(340, 702, "IBAN: " + IBAN, 9)
            c.text(340, 689, "BIC: " + BIC, 9)
            layout["account_boxes"] = [(392, 725, 48, 11), (418, 712, 44, 11), (366, 699, 150, 11)]
            c.text(40, 668, "Opening balance %s     Money in %s     Money out %s     Closing balance %s" % (
                money(opening), money(sum(r[2] for r in rows if r[2] > 0)), money(-sum(r[2] for r in rows if r[2] < 0)), money(rows[-1][3])), 8.5)
            top = 640
        else:
            c.text(40, 770, "Ms " + PERSON + "   Account " + ACCOUNT + "   continued", 8.5, grey=0.3)
            top = 745
        c.line(40, top + 14, 555, top + 14, 0.8, 0.2)
        c.text(40, top + 3, "Date", 8.5, True)
        c.text(100, top + 3, "Description", 8.5, True)
        c.rtext(390, top + 3, "Paid out", 8.5, True)
        c.rtext(470, top + 3, "Paid in", 8.5, True)
        c.rtext(555, top + 3, "Balance", 8.5, True)
        c.line(40, top - 2, 555, top - 2, 0.5, 0.5)
        y = top - 16
        for (d, desc, amt, bal) in chunk:
            c.text(40, y, d.strftime("%d %b"), 9)
            c.text(100, y, desc, 9)
            if amt < 0:
                c.rtext(390, y, money(-amt), 9)
            else:
                c.rtext(470, y, money(amt), 9)
            c.rtext(555, y, money(bal), 9)
            y -= 15
        if pi == len(chunks) - 1:
            y -= 10
            c.text(40, y, "Closing balance on %s: %s" % (month_end.strftime("%-d %B %Y"), money(rows[-1][3])), 9, True)
            c.text(40, y - 16, "Your arranged overdraft limit is 500.00. Your new debit card ending 7899 was sent on 12 March.", 8.5)
            if extra_note:
                c.text(40, y - 30, extra_note, 8.5)
            c.text(40, y - 44, "Questions? Call 01632 960 418 or write to help@fenmoor.example", 8.5)
        c.text(40, 40, "Sample document made for Nothing underneath. The society, the person and every number are invented.", 7, grey=0.45)
        c.rtext(555, 40, "Page %d of %d" % (pi + 1, len(chunks)), 7)
        pages.append(c)
    return pages, layout


def statement_march():
    pages, layout = draw_statement(date(2026, 3, 1), 1420.36, 11)
    note = (b"<< /Type /Annot /Subtype /Text /Rect [520 640 540 660] /Open false /Name /Comment "
            b"/T (Mira) /Contents (Ask Dad about the 400 transfer before sending this) /M (D:20260402181500Z) >>")
    data, _ = build_pdf(pages, info={"Title": "March statement", "Author": PERSON, "Creator": "Fenmoor online banking", "Producer": "Statement printer 4.1"}, annots={0: [note]})
    return data


def statement_february_blacked_out():
    pages, layout = draw_statement(date(2026, 2, 1), 1233.20, 7, extra_fixed={10: ("Payday advance Swiftcash Loans", 250.00)})
    first = pages[0]
    original = first.data()
    data, lay = build_pdf(pages, info={"Title": "February statement", "Author": PERSON, "Creator": "Fenmoor online banking"})
    # Someone "redacted" it by drawing black boxes on top in a PDF editor,
    # saved as an edit on top of the original. They also retyped one payment
    # they did not want seen; the original wording is still in the file.
    def over(prefix, value, y):
        x = 340 + text_width(prefix, 9)
        return (x - 1.5, y - 2.6, text_width(value, 9) + 3, 11.2)
    boxes = [over("Sort code: ", SORT, 728), over("Account number: ", ACCOUNT, 715), over("IBAN: ", IBAN, 702),
             (37, 704, 75, 70)]
    extra = b"\n".join(b"0 g %.1f %.1f %.1f %.1f re f" % b for b in boxes) + b"\n"
    edited = original.replace(pdf_str("Payday advance Swiftcash Loans"), pdf_str("Transfer in"))
    body = edited + extra
    update = incremental_update(data, lay, {lay["contents"][0]: b"<< /Length %d >>\nstream\n" % len(body) + body + b"endstream"})
    return update


def payslip(month, pay_date, gross, locked=False):
    c = Canvas()
    c.colour_rect(40, 770, 515, 34, (0.93, 0.92, 0.86))
    c.text(52, 782, "Copperleaf Studios Ltd", 13, True)
    c.rtext(543, 782, "Payslip", 13, True)
    c.text(40, 740, "Employee: " + PERSON, 9.5)
    c.text(40, 726, "Employee number: CL-0417", 9.5)
    c.text(40, 712, "National Insurance number: " + NI, 9.5)
    c.text(40, 698, "Tax code: 1257L", 9.5)
    c.text(330, 740, "Pay date: " + pay_date, 9.5)
    c.text(330, 726, "Tax period: " + month, 9.5)
    c.text(330, 712, "Employer PAYE reference: 120/CA48211", 9.5)
    c.text(330, 698, "Department: Animation", 9.5)
    c.line(40, 680, 555, 680, 0.8, 0.2)
    tax = round((gross - 1047.5) * 0.2, 2)
    ni = round((gross - 1048) * 0.08, 2)
    loan = round(max(0, gross - 2372.5) * 0.09, 2)
    pension = round(gross * 0.05, 2)
    net = round(gross - tax - ni - loan - pension, 2)
    lines = [("Basic pay", gross, True), ("Income tax (PAYE)", tax, False), ("National Insurance", ni, False),
             ("Student loan plan 2", loan, False), ("Pension (5%)", pension, False)]
    y = 660
    c.text(40, y, "Payments and deductions", 9.5, True)
    y -= 18
    for name, amt, plus in lines:
        c.text(40, y, name, 9.5)
        c.rtext(555, y, ("" if plus else "-") + money(amt), 9.5)
        y -= 15
    c.line(40, y + 6, 555, y + 6, 0.5, 0.5)
    c.text(40, y - 8, "Net pay", 10.5, True)
    c.rtext(555, y - 8, money(net), 10.5, True)
    c.text(40, y - 40, "Paid to: Fenmoor Building Society, sort code " + SORT + ", account ending 6604", 9)
    c.text(40, y - 70, "Home address", 9, True)
    for i, ln in enumerate(ADDRESS):
        c.text(40, y - 84 - i * 12, ln, 9)
    c.text(40, 40, "Sample document made for Nothing underneath. The employer, the person and every number are invented.", 7, grey=0.45)
    data, _ = build_pdf([c], info={"Title": "Payslip " + month, "Author": "Payroll", "Creator": "PayGrid 7"})
    if locked:
        from pypdf import PdfReader, PdfWriter
        w = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
        w.encrypt(user_password="sample", owner_password="payroll-owner", algorithm="AES-128")
        buf = io.BytesIO()
        w.write(buf)
        data = buf.getvalue()
    return data


# ------------------------------------------------------------ pictures

def font(size):
    return ImageFont.load_default(size=size)


def scanned_letter():
    """A council tax letter photographed slightly crooked: a picture, no words."""
    W, H = 1240, 1754
    img = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(img)
    y = 140
    d.text((120, y), "Hollingbury District Council", fill=30, font=font(46))
    d.text((120, y + 70), "Council Tax bill 2026 to 2027", fill=40, font=font(32))
    y = 340
    for ln in ["Ms " + PERSON] + ADDRESS:
        d.text((120, y), ln, fill=35, font=font(30))
        y += 42
    d.text((760, 340), "Account reference: 77120934", fill=35, font=font(26))
    d.text((760, 380), "Band B", fill=35, font=font(26))
    y = 700
    for ln in ["Your bill for 1 April 2026 to 31 March 2027 is 1,604.22.",
               "You get a single person discount of 25%.",
               "Ten monthly payments of 160.42 will be taken by Direct Debit",
               "from the account ending 6604 on the 1st of each month.",
               "",
               "This is a sample made for Nothing underneath. The council",
               "and everything in it are invented."]:
        d.text((120, y), ln, fill=45, font=font(28))
        y += 44
    rng = random.Random(5)
    for _ in range(9000):
        x, yy = rng.randrange(W), rng.randrange(H)
        v = rng.randrange(150, 240)
        img.putpixel((x, yy), v)
    img = img.rotate(1.3, resample=Image.BICUBIC, expand=False, fillcolor=210).filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=70)
    jpg = buf.getvalue()
    c = Canvas()
    c.image("Scan", 0, 0, 595, 842)
    data, _ = build_pdf([c], info={"Producer": "Office scanner"}, images={"Scan": (jpg, W, H)})
    return data


def phone_screenshot():
    W, H = 1080, 2160
    img = Image.new("RGB", (W, H), (244, 246, 243))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 120], fill=(28, 69, 61))
    d.text((60, 38), "09:41", fill=(255, 255, 255), font=font(40))
    d.rectangle([0, 120, W, 640], fill=(28, 69, 61))
    d.text((60, 190), "Fenmoor", fill=(220, 236, 230), font=font(44))
    d.text((60, 290), "Current account", fill=(220, 236, 230), font=font(40))
    d.text((60, 350), SORT + "   " + ACCOUNT, fill=(255, 255, 255), font=font(46))
    d.text((60, 450), "1,204.18", fill=(255, 255, 255), font=font(110))
    d.text((60, 580), "Available balance", fill=(200, 222, 214), font=font(34))
    y = 720
    d.text((60, y), "Recent", fill=(60, 60, 60), font=font(40))
    y += 90
    for name, amt in [("Transfer to A Okafor", "-400.00"), ("Quickbite Delivery", "-23.40"),
                      ("Salary Copperleaf Studios Ltd", "+1,912.37"), ("Brightside Gym", "-29.99"),
                      ("Greengate Grocers", "-41.18"), ("Harbour Pharmacy", "-8.75")]:
        d.text((60, y), name, fill=(30, 30, 30), font=font(42))
        d.text((W - 60 - d.textlength(amt, font=font(42)), y), amt, fill=(30, 30, 30), font=font(42))
        d.line([60, y + 80, W - 60, y + 80], fill=(210, 214, 210), width=2)
        y += 120
    d.text((60, H - 120), "Sample screenshot made for Nothing underneath. Invented bank and numbers.", fill=(120, 120, 120), font=font(28))
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def letter_thumbnail():
    img = Image.new("RGB", (256, 362), (255, 255, 255))
    d = ImageDraw.Draw(img)
    d.text((18, 20), "Larch Row Properties", fill=(0, 0, 0), font=font(14))
    y = 70
    for ln in ["To whom it may concern", "", "Mira Okafor rented Flat 3, 27 Larch", "Row from 2023 to 2026. There were", "two late payments in 2025, both", "settled within a week."]:
        d.text((18, y), ln, fill=(40, 40, 40), font=font(11))
        y += 16
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=80)
    return buf.getvalue()


# ------------------------------------------------------------ the Word letter

W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" '
        'xmlns:w15="http://schemas.microsoft.com/office/word/2012/wordml"')


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def run(text, rsid="00A1B2C3", bold=False, extra=""):
    props = ("<w:b/>" if bold else "") + extra
    rpr = "<w:rPr>%s</w:rPr>" % props if props else ""
    return '<w:r w:rsidRPr="%s">%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rsid, rpr, esc(text))


def para(*runs, style=None):
    ppr = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else ""
    return '<w:p w:rsidR="00A1B2C3" w:rsidRDefault="00A1B2C3">%s%s</w:p>' % (ppr, "".join(runs))


def reference_letter():
    body = []
    body.append(para(run("Larch Row Properties", bold=True)))
    body.append(para(run("Harriet Lowe, 2 Quayside Mews, Hove BN3 9ZY")))
    body.append(para(run("Telephone 07700 900461, email "),
                     '<w:hyperlink r:id="rIdMail" w:history="1"><w:r><w:rPr><w:rStyle w:val="Hyperlink"/></w:rPr><w:t>harriet@larchrow.example</w:t></w:r></w:hyperlink>'))
    body.append(para(run("12 March 2026")))
    body.append(para(run("To whom it may concern")))
    body.append(para(run("Reference for Ms Mira Okafor, date of birth 14/07/2003")))
    body.append(para(
        run("Mira Okafor has rented Flat 3, 27 Larch Row, Hove BN3 9ZX from me since September 2023. "),
        run("Before that she lived at "),
        run("9 Cobb Lane, Lewes BN7 2QQ", extra='<w:highlight w:val="black"/>'),
        run(". She pays 895.00 a month by standing order. ", rsid="00D4E5F6"),
        '<w:commentRangeStart w:id="0"/>',
        '<w:del w:id="1" w:author="Harriet Lowe" w:date="2026-03-12T10:02:00Z"><w:r><w:delText xml:space="preserve">There were two late payments in 2025, both settled within a week. </w:delText></w:r></w:del>',
        '<w:commentRangeEnd w:id="0"/><w:r><w:rPr><w:rStyle w:val="CommentReference"/></w:rPr><w:commentReference w:id="0"/></w:r>',
        '<w:ins w:id="2" w:author="Harriet Lowe" w:date="2026-03-12T10:03:00Z"><w:r><w:t xml:space="preserve">She has always paid in full. </w:t></w:r></w:ins>',
        run("She has kept the flat clean and tidy and has been a considerate neighbour.")))
    body.append(para(run("I would happily rent to her again. If you would like to talk, my mobile is 07700 900461."),
                     run(" (Her tenancy deposit is protected under scheme reference DPS 4471902.)", extra="<w:vanish/>")))
    body.append(para(run("Yours faithfully,")))
    body.append(para(run("Harriet Lowe")))
    body.append(para(run("Sample document made for Nothing underneath. Everyone and everything in it is invented.", extra='<w:sz w:val="16"/>')))
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document %s><w:body>%s'
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
                '</w:body></w:document>') % (W_NS, "".join(body))
    comments = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:comments %s>'
                '<w:comment w:id="0" w:author="Harriet Lowe" w:date="2026-03-12T10:04:00Z" w:initials="HL">'
                '<w:p><w:r><w:t>Not sure I should mention the late payments? Mira asked me not to.</w:t></w:r></w:p></w:comment></w:comments>') % W_NS
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles %s>'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault></w:docDefaults>'
              '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="160"/></w:pPr></w:style>'
              '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/></w:rPr></w:style>'
              '<w:style w:type="character" w:styleId="CommentReference"><w:name w:val="annotation reference"/><w:rPr><w:sz w:val="16"/></w:rPr></w:style>'
              '</w:styles>') % W_NS
    settings = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:settings %s>'
                '<w:attachedTemplate r:id="rIdTpl"/><w:trackRevisions/><w:defaultTabStop w:val="720"/>'
                '<w:rsids><w:rsidRoot w:val="00A1B2C3"/><w:rsid w:val="00A1B2C3"/><w:rsid w:val="00D4E5F6"/><w:rsid w:val="0077AB12"/></w:rsids>'
                '</w:settings>') % W_NS
    people = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w15:people %s>'
              '<w15:person w15:author="Harriet Lowe"><w15:presenceInfo w15:providerId="None" w15:userId="Harriet Lowe"/></w15:person></w15:people>') % W_NS
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Default Extension="jpeg" ContentType="image/jpeg"/>'
                     '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                     '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                     '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
                     '<Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>'
                     '<Override PartName="/word/people.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.people+xml"/>'
                     '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                     '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>'
                     '<Override PartName="/docProps/thumbnail.jpeg" ContentType="image/jpeg"/>'
                     '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
            '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/thumbnail" Target="docProps/thumbnail.jpeg"/>'
            '</Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                '<Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>'
                '<Relationship Id="rIdComments" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/>'
                '<Relationship Id="rIdPeople" Type="http://schemas.microsoft.com/office/2011/relationships/people" Target="people.xml"/>'
                '<Relationship Id="rIdMail" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="mailto:harriet@larchrow.example" TargetMode="External"/>'
                '</Relationships>')
    settings_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rIdTpl" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate" '
                     'Target="file:///C:\\Users\\hlowe\\AppData\\Roaming\\Microsoft\\Templates\\Letterhead.dotx" TargetMode="External"/>'
                     '</Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" '
            'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>Reference for Mira Okafor</dc:title><dc:creator>Harriet Lowe</dc:creator>'
            '<cp:lastModifiedBy>Mira Okafor</cp:lastModifiedBy><cp:revision>7</cp:revision>'
            '<cp:lastPrinted>2026-03-12T10:10:00Z</cp:lastPrinted>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-03-12T09:40:00Z</dcterms:created>'
            '<dcterms:modified xsi:type="dcterms:W3CDTF">2026-03-14T19:22:00Z</dcterms:modified>'
            '</cp:coreProperties>')
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Template>Letterhead.dotx</Template><TotalTime>38</TotalTime><Application>Microsoft Office Word</Application>'
           '<Company>Larch Row Properties</Company></Properties>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [("[Content_Types].xml", content_types), ("_rels/.rels", rels),
                           ("word/document.xml", document), ("word/_rels/document.xml.rels", doc_rels),
                           ("word/styles.xml", styles), ("word/settings.xml", settings),
                           ("word/_rels/settings.xml.rels", settings_rels), ("word/comments.xml", comments),
                           ("word/people.xml", people), ("docProps/core.xml", core), ("docProps/app.xml", app)]:
            zi = zipfile.ZipInfo(name, date_time=(2026, 3, 14, 19, 22, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
        zi = zipfile.ZipInfo("docProps/thumbnail.jpeg", date_time=(2026, 3, 14, 19, 22, 0))
        z.writestr(zi, letter_thumbnail())
    return buf.getvalue()


# ------------------------------------------------------------ the Excel budget

def affordability_workbook():
    """The budget a letting agent asked for, as Mira keeps it: a hidden card
    column, a hidden sheet of notes to herself, a comment and the folder it
    was saved in."""
    S_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    strings = []

    def si(text):
        if text not in strings:
            strings.append(text)
        return strings.index(text)

    def cell(ref, value, style=0):
        if isinstance(value, str) and value.startswith('='):
            return '<c r="%s"><f>%s</f><v>0</v></c>' % (ref, esc(value[1:]))
        if isinstance(value, (int, float)):
            return '<c r="%s" s="%d"><v>%s</v></c>' % (ref, style, value)
        return '<c r="%s" t="s"><v>%d</v></c>' % (ref, si(value))

    rows1 = [
        ("What", "Amount", "Paid from", "Card number", "Notes"),
        ("Rent", 895.00, "Fenmoor current account 31926604, sort code " + SORT, "", "Standing order on the 1st"),
        ("Council tax", 160.42, "Direct Debit from the account ending 6604", "", "Ten months a year"),
        ("Phone", 18.00, "Card", "4000 0012 3456 7899", ""),
        ("Gym", 29.99, "Card", "4000 0012 3456 7899", "Could cancel"),
        ("Food", 220.00, "Card", "4000 0012 3456 7899", ""),
        ("Travel", 64.00, "Card", "4000 0012 3456 7899", ""),
        ("Total out", "=SUM(B2:B7)", "", "", ""),
        ("Salary after tax", 1912.37, "Copperleaf Studios Ltd, employee number CL-0417", "", "Paid on the 28th"),
        ("Left over", "=B9-B8", "", "", ""),
    ]
    xml_rows = []
    for r, row in enumerate(rows1, start=1):
        cells = "".join(cell("%s%d" % ("ABCDE"[k], r), v, 1 if isinstance(v, float) else 0) for k, v in enumerate(row) if v != "")
        xml_rows.append('<row r="%d">%s</row>' % (r, cells))
    sheet1 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet %s><dimension ref="A1:E10"/>'
              '<cols><col min="1" max="1" width="18" customWidth="1"/><col min="3" max="3" width="48" customWidth="1"/>'
              '<col min="4" max="4" width="22" hidden="1" customWidth="1"/><col min="5" max="5" width="26" customWidth="1"/></cols>'
              '<sheetData>%s</sheetData><legacyDrawing r:id="rIdVml"/></worksheet>') % (S_NS, "".join(xml_rows))
    rows2 = [("Notes to self",), ("Swiftcash advance of 250, to repay by 30 April. Their number is 07700 900183.",),
             ("Ada sends 100 when I am short. Her account: sort code 52-41-77, account 66120458.",)]
    sheet2 = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet %s><sheetData>%s</sheetData></worksheet>') % (
        S_NS, "".join('<row r="%d">%s</row>' % (r, cell("A%d" % r, row[0])) for r, row in enumerate(rows2, start=1)))
    shared = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>'
              % (len(strings), len(strings), "".join('<si><t xml:space="preserve">%s</t></si>' % esc(t) for t in strings)))
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
                'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" mc:Ignorable="x15" xmlns:x15="http://schemas.microsoft.com/office/spreadsheetml/2010/11/main">'
                '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice Requires="x15">'
                '<x15ac:absPath url="C:\\Users\\mira.okafor\\Documents\\Flat hunting\\" xmlns:x15ac="http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"/>'
                '</mc:Choice></mc:AlternateContent>'
                '<bookViews><workbookView/></bookViews><sheets>'
                '<sheet name="Monthly budget" sheetId="1" r:id="rId1"/><sheet name="Notes to self" sheetId="2" state="hidden" r:id="rId2"/>'
                '</sheets><calcPr calcId="191029"/></workbook>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
               '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
               '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
               '</Relationships>')
    sheet1_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rIdComments" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="../comments1.xml"/>'
                   '<Relationship Id="rIdVml" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/vmlDrawing" Target="../drawings/vmlDrawing1.vml"/>'
                   '</Relationships>')
    comments = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<authors><author>Mira Okafor</author></authors><commentList><comment ref="B2" authorId="0"><text><r><t>Dad pays half the rent if I am short this month.</t></r></text></comment></commentList></comments>')
    vml = ('<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:x="urn:schemas-microsoft-com:office:excel">'
           '<v:shape type="#_x0000_t202" style="position:absolute;margin-left:120pt;margin-top:10pt;width:150pt;height:50pt;visibility:hidden" fillcolor="#ffffe1">'
           '<v:textbox/><x:ClientData ObjectType="Note"><x:MoveWithCells/><x:SizeWithCells/><x:Row>1</x:Row><x:Column>1</x:Column></x:ClientData></v:shape></xml>')
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                     '<Default Extension="vml" ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                     '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                     '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                     '<Override PartName="/xl/comments1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"/>'
                     '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
                     '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>')
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:creator>Mira Okafor</dc:creator><cp:lastModifiedBy>Mira Okafor</cp:lastModifiedBy>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-03-02T20:10:00Z</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">2026-03-30T21:45:00Z</dcterms:modified></cp:coreProperties>')
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>Microsoft Excel</Application></Properties>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [("[Content_Types].xml", content_types), ("_rels/.rels", rels), ("xl/workbook.xml", workbook),
                           ("xl/_rels/workbook.xml.rels", wb_rels), ("xl/worksheets/sheet1.xml", sheet1), ("xl/worksheets/sheet2.xml", sheet2),
                           ("xl/worksheets/_rels/sheet1.xml.rels", sheet1_rels), ("xl/sharedStrings.xml", shared), ("xl/styles.xml", styles),
                           ("xl/comments1.xml", comments), ("xl/drawings/vmlDrawing1.vml", vml), ("docProps/core.xml", core), ("docProps/app.xml", app)]:
            zi = zipfile.ZipInfo(name, date_time=(2026, 3, 30, 21, 45, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return buf.getvalue()


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    print("wrote", os.path.relpath(path, ROOT), len(data), "bytes")


def main():
    write(os.path.join(OUT, "statement-march.pdf"), statement_march())
    write(os.path.join(OUT, "payslip-march.pdf"), payslip("Month 12 (March 2026)", "27/03/2026", 2450.00))
    write(os.path.join(OUT, "reference-letter.docx"), reference_letter())
    write(os.path.join(OUT, "banking-app-screenshot.png"), phone_screenshot())
    write(os.path.join(OUT, "affordability-budget.xlsx"), affordability_workbook())
    write(os.path.join(OUT, "statement-february-blacked-out.pdf"), statement_february_blacked_out())
    write(os.path.join(AWK, "payslip-february-locked.pdf"), payslip("Month 11 (February 2026)", "27/02/2026", 2450.00, locked=True))
    write(os.path.join(AWK, "council-tax-letter-scan.pdf"), scanned_letter())
    full = statement_march()
    write(os.path.join(AWK, "statement-cut-short.pdf"), full[: int(len(full) * 0.62)])
    write(os.path.join(AWK, "not-really-a.pdf"), b"This is a text file that someone renamed to .pdf\n")


if __name__ == "__main__":
    main()
