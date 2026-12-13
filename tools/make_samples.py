"""Make the sample files that ship with Dotted line.

Everything here is invented: the people, the society, the club, the
university and the addresses. The script is seeded, so running it again
gives the same files byte for byte (apart from the encrypted sample,
whose file ID pypdf picks at random).

    python tools/make_samples.py            # writes into samples/

What it makes, and why each one is there:

  tenancy-agreement.pdf        7 pages of text with initials boxes on every
                               page, a body sentence that mentions signing
                               (which must not be mistaken for a place to
                               sign) and a landscape inventory page stored
                               the awkward way: portrait with /Rotate 90 and
                               a CropBox that does not start at 0,0.
  returned-tenancy-agreement.pdf  The landlord's copy that comes back:
                               initialled, signed and dated by both sides,
                               with the rent quietly changed on page 1.
  sponsorship-agreement.pdf    3 pages with real form fields: text fields
                               with a coloured background, and empty
                               signature fields.
  kit-loan-form-scan.pdf       A phone scan: one picture of a page, slightly
                               skewed and noisy, with no text layer at all.
  returned-kit-loan-form-scan.pdf  The kit form filled in by hand and scanned
                               again, turned the other way and a little smaller,
                               on the club's newer form that charges full price
                               for lost kit: a scan to check against a scan.
  offer-acceptance.pdf         Already carries a certificate-based digital
                               signature from the (invented) university, so
                               signing it again needs a warning.
  locked-agreement.pdf         Needs a password to open ("sample").
  membership-form.pdf          A club form with labels under its lines, an "X" to
                               sign by, a __/__/____ date, tick boxes, a witness,
                               and a date of birth and emergency contact that
                               must not be filled with your date or name.
  damaged-letter.pdf           Cut off part-way, like a failed download.
  signature-photo.jpg          A phone photo of a signature on paper, with
                               uneven light, a shadow and EXIF orientation 6.
  sample-kit.json              A drawn signature and initials for the
                               invented signer, Alex Morgan.
"""
import io
import json
import math
import os
import random
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "samples")

A4 = (595.28, 841.89)
BLUE = (0.12, 0.2, 0.62)


# ---------------------------------------------------------------------------
# A small PDF writer: just enough for text pages, lines, images and fields.
# ---------------------------------------------------------------------------

def pdf_string(s):
    """A literal string in WinAnsi, escaped for a content stream."""
    out = []
    for ch in s:
        if ch in "()\\":
            out.append("\\" + ch)
        elif ch == "£":
            out.append("\\243")
        elif ord(ch) < 128:
            out.append(ch)
        else:
            raise ValueError("character not in the sample font: %r" % ch)
    return "(" + "".join(out) + ")"


def num(v):
    s = ("%.3f" % v).rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


class PDF:
    def __init__(self):
        self.objs = []

    def reserve(self):
        self.objs.append(None)
        return len(self.objs)

    def add(self, body, n=None):
        if isinstance(body, str):
            body = body.encode("latin-1")
        if n is None:
            self.objs.append(body)
            return len(self.objs)
        self.objs[n - 1] = body
        return n

    def stream(self, dict_entries, data, n=None, compress=True):
        if compress:
            data = zlib.compress(data, 9)
            dict_entries += " /Filter /FlateDecode"
        head = ("<< %s /Length %d >>\nstream\n" % (dict_entries, len(data))).encode("latin-1")
        return self.add(head + data + b"\nendstream", n)

    def build(self, root, info=None, file_id="00"):
        out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objs, 1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % i + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(self.objs) + 1)
        for off in offsets:
            out += b"%010d 00000 n \n" % off
        trailer = "<< /Size %d /Root %d 0 R" % (len(self.objs) + 1, root)
        if info:
            trailer += " /Info %d 0 R" % info
        trailer += " /ID [<%s> <%s>] >>" % (file_id, file_id)
        out += b"trailer\n" + trailer.encode() + b"\nstartxref\n%d\n%%%%EOF\n" % xref
        return bytes(out)


class Canvas:
    """Content stream operators in page coordinates (origin bottom-left)."""

    def __init__(self):
        self.ops = []

    def text(self, x, y, s, size=10.5, font="F1", grey=0.1):
        self.ops.append("BT /%s %s Tf %s g %s %s Td %s Tj ET" % (font, num(size), num(grey), num(x), num(y), pdf_string(s)))

    def rule(self, x1, y1, x2, y2, width=0.6, grey=0.2):
        self.ops.append("%s w %s G %s %s m %s %s l S" % (num(width), num(grey), num(x1), num(y1), num(x2), num(y2)))

    def rect(self, x, y, w, h, grey=0.95):
        self.ops.append("%s g %s %s %s %s re f" % (num(grey), num(x), num(y), num(w), num(h)))

    def strokes(self, strokes, box, colour=BLUE, width=1.1):
        """Draw signature strokes (from a 600 by 200 box) into box=(x, y, w, h)."""
        x, y, w, h = box
        sx, sy = w / 600.0, h / 200.0
        self.ops.append("q %s %s %s RG %s w 1 J 1 j" % (num(colour[0]), num(colour[1]), num(colour[2]), num(width)))
        for stroke in strokes:
            pts = [(x + p[0] * sx, y + (200 - p[1]) * sy) for p in stroke]
            path = ["%s %s m" % (num(pts[0][0]), num(pts[0][1]))]
            path += ["%s %s l" % (num(px), num(py)) for px, py in pts[1:]]
            self.ops.append(" ".join(path) + " S")
        self.ops.append("Q")

    def wrap(self, x, y, text, width_chars=92, leading=14.2, size=10.5):
        """Very simple word wrap by character count (Helvetica is near enough)."""
        words, line = text.split(), ""
        for word in words:
            if len(line) + len(word) + 1 > width_chars:
                self.text(x, y, line, size)
                y -= leading
                line = word
            else:
                line = (line + " " + word).strip()
        if line:
            self.text(x, y, line, size)
            y -= leading
        return y

    def data(self):
        return "\n".join(self.ops).encode("latin-1")


FONTS = ("<< /F1 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >> "
         "/F2 << /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >> >>")


def add_page(pdf, pages_ref, canvas, media=A4, rotate=0, crop=None, extra="", resources_extra=""):
    content = pdf.stream("", canvas.data())
    entries = "/Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R /Resources << /Font %s %s >>" % (
        pages_ref, num(media[0]), num(media[1]), content, FONTS, resources_extra)
    if rotate:
        entries += " /Rotate %d" % rotate
    if crop:
        entries += " /CropBox [%s]" % " ".join(num(v) for v in crop)
    return pdf.add("<< %s %s >>" % (entries, extra))


def finish(pdf, pages_ref, page_refs, title, extra_catalog="", file_id="0"):
    pdf.add("<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join("%d 0 R" % r for r in page_refs), len(page_refs)), pages_ref)
    info = pdf.add("<< /Title %s /Producer (Dotted line sample generator) /CreationDate (D:20261130120000Z) >>" % pdf_string(title))
    root = pdf.add("<< /Type /Catalog /Pages %d 0 R %s >>" % (pages_ref, extra_catalog))
    return pdf.build(root, info, file_id)


# ---------------------------------------------------------------------------
# Signatures: deterministic scribbles that look like handwriting.
# ---------------------------------------------------------------------------

def scribble(seed, letters=9, loops=(1, 4, 6), width=560):
    """A cursive-looking signature as a list of strokes in a 600 by 200 box."""
    rnd = random.Random(seed)
    strokes = []
    # The first stroke: a tall capital with a loop.
    cap = []
    for i in range(40):
        t = i / 39.0
        cap.append((40 + 30 * math.sin(t * math.pi * 1.6) + t * 25, 170 - t * 130 + 18 * math.sin(t * math.pi * 3)))
    strokes.append(cap)
    # The running hand: a baseline wave with loops at chosen letters.
    run, x = [], 70.0
    step = (width - 90) / float(letters * 12)
    for i in range(letters * 12):
        letter, phase = divmod(i, 12)
        amp = 34 if letter in loops else 18 + rnd.random() * 10
        y = 110 - amp * math.sin(phase / 12.0 * 2 * math.pi) - (letter in loops) * 25 * max(0, math.sin(phase / 12.0 * math.pi)) ** 3
        run.append((x, y + rnd.uniform(-1.5, 1.5)))
        x += step * (0.7 if 3 < phase < 9 else 1.3)
    strokes.append(run)
    # A flourish underneath.
    tail = [(120 + i * 9.5, 150 + 10 * math.sin(i / 6.0) + i * 0.4) for i in range(48)]
    strokes.append(tail)
    return [[(round(px, 1), round(py, 1)) for px, py in s] for s in strokes]


def initials_scribble(seed):
    rnd = random.Random(seed)
    a = [(30 + i * 3.2, 170 - abs(i - 20) * 7 + rnd.uniform(-1, 1)) for i in range(41)]
    a2 = [(70, 120), (130, 118)]
    m = [(190 + i * 6, 160 - 60 * abs(math.sin(i / 12.0 * math.pi)) + rnd.uniform(-1, 1)) for i in range(49)]
    return [[(round(x, 1), round(y, 1)) for x, y in s] for s in (a, a2, m)]


# ---------------------------------------------------------------------------
# The documents.
# ---------------------------------------------------------------------------

CLAUSES = [
    ("1. The tenancy", "The Landlord lets and the Tenant takes the Property for the Term, starting on 1 February 2027 and ending on 31 January 2028, as an assured shorthold tenancy under the Housing Act 1988."),
    ("2. Rent", "The Tenant will pay the Rent of {rent} per calendar month in advance on the first day of each month by standing order to the account the Landlord names in writing. The first payment is due on or before the start of the Term."),
    ("3. Deposit", "The Tenant has paid a Deposit of {deposit}, equal to five weeks' rent. The Landlord will protect it in a government-approved tenancy deposit scheme within 30 days and give the Tenant the prescribed information."),
    ("4. Bills", "The Tenant is responsible for council tax (unless exempt as a full-time student), gas, electricity, water, broadband and the television licence for the Term."),
    ("5. Use of the Property", "The Tenant will use the Property as a private home only, will not sublet or take in lodgers without written consent, and will not keep pets without written consent, which will not be unreasonably refused."),
    ("6. Repairs", "The Landlord will keep the structure, exterior and installations for water, gas, electricity, heating and sanitation in repair. The Tenant will report any fault promptly and keep the inside clean and in good order."),
    ("7. Access", "The Landlord or their agent may enter at reasonable times to inspect or carry out repairs after giving at least 24 hours' written notice, except in an emergency."),
    ("8. Decoration", "The Tenant will not redecorate or make alterations without written consent. Small picture hooks are permitted; the Tenant will fill and touch up any holes at the end of the Term."),
    ("9. Smoke and carbon monoxide alarms", "The Landlord has fitted alarms that worked on the first day of the tenancy. The Tenant will test them monthly and replace batteries where needed."),
    ("10. Ending the tenancy", "Either party may end the tenancy at the end of the Term by giving notice as the law requires. The Tenant will return all keys and leave the Property clean, with the contents listed in the Schedule."),
    ("11. Break clause", "After six (6) months either party may end the tenancy early by giving the other at least two months' notice in writing."),
    ("12. Notices", "Notices may be served by email to the addresses on page 1, or by hand or first-class post to the Property (for the Tenant) or to the Landlord's address below."),
    ("13. Data", "The Landlord will hold the Tenant's details only to manage the tenancy and will share them only with the deposit scheme, utility suppliers and the council as the law requires."),
    ("14. Whole agreement", "This agreement and its Schedule make up the whole agreement between the parties. Any change must be in writing and agreed by both parties."),
]

INVENTORY = [
    ("Living room", "Two-seater sofa (grey)", "1", "Good, light wear on arms"),
    ("Living room", "Coffee table (oak effect)", "1", "Good"),
    ("Living room", "Curtains and pole", "1 pair", "Good"),
    ("Kitchen", "Fridge freezer", "1", "Working, clean"),
    ("Kitchen", "Washing machine", "1", "Working"),
    ("Kitchen", "Dining table and chairs", "1 + 4", "One chair wobbly"),
    ("Bedroom", "Double bed and mattress", "1", "Mattress protector fitted"),
    ("Bedroom", "Wardrobe (two door)", "1", "Good"),
    ("Bedroom", "Desk and chair", "1 + 1", "Scuff on desk top"),
    ("Bathroom", "Mirrored cabinet", "1", "Good"),
    ("Hall", "Keys: front door, flat door, window", "2 + 2 + 1", "All tested"),
]


def footer(c, page_no, pages, landlord_initials=None, tenant_initials=None, box=None):
    """Initials boxes at the foot of every page. box = (x0, width) for wide pages."""
    x0, w = box or (56, 483)
    c.rule(x0, 64, x0 + w, 64, 0.4, 0.6)
    c.text(x0, 44, "Tenant initials", 9, grey=0.35)
    c.text(x0 + 66, 44, "__________", 9, grey=0.35)
    c.text(x0 + 150, 44, "Landlord initials", 9, grey=0.35)
    c.text(x0 + 225, 44, "__________", 9, grey=0.35)
    c.text(x0 + w - 62, 44, "Page %d of %d" % (page_no, pages), 9, grey=0.35)
    if tenant_initials:
        c.strokes(tenant_initials, (x0 + 68, 42, 40, 14), width=0.9)
    if landlord_initials:
        c.strokes(landlord_initials, (x0 + 227, 42, 40, 14), colour=(0.08, 0.08, 0.1), width=0.9)


def tenancy(returned=False):
    rent = "£775" if returned else "£725"
    pdf = PDF()
    pages_ref = pdf.reserve()
    refs = []
    total = 7
    t_init = initials_scribble(11) if returned else None
    l_init = initials_scribble(29) if returned else None

    # Page 1: parties and the key terms.
    c = Canvas()
    c.text(56, 770, "Assured Shorthold Tenancy Agreement", 19, "F2")
    c.text(56, 748, "For letting a furnished flat", 11, grey=0.35)
    y = 708
    for label, value in [
        ("Landlord", "Dana Whitcombe, 9 Orchard Mews, Larchfield"),
        ("Landlord's email", "dana.whitcombe@example.com"),
        ("Tenant", "Alex Morgan"),
        ("Tenant's email", "alex.morgan@example.com"),
        ("Property", "Flat 2, 41 Larch Road, Larchfield"),
        ("Term", "12 months from 1 February 2027"),
        ("Rent", rent + " per calendar month, due on the 1st"),
        ("Deposit", "£836.54 (five weeks' rent)"),
    ]:
        c.text(56, y, label, 10.5, "F2")
        c.text(186, y, value, 10.5)
        y -= 22
    y -= 10
    y = c.wrap(56, y, "This agreement is made on the date it is signed by both parties below. The Landlord and the Tenant agree to the terms on the following pages and to the Schedule of contents.")
    y -= 10
    for title, body in CLAUSES[:2]:
        c.text(56, y, title, 11, "F2")
        y = c.wrap(56, y - 16, body.format(rent=rent, deposit="£836.54")) - 8
    footer(c, 1, total, l_init, t_init)
    refs.append(add_page(pdf, pages_ref, c))

    # Pages 2 to 4: clauses.
    chunks = [CLAUSES[2:6], CLAUSES[6:10], CLAUSES[10:14]]
    for i, chunk in enumerate(chunks):
        c = Canvas()
        y = 770
        for title, body in chunk:
            c.text(56, y, title, 11, "F2")
            y = c.wrap(56, y - 16, body.format(rent=rent, deposit="£836.54")) - 12
        if i == 2:
            y -= 6
            y = c.wrap(56, y, "Both parties should read this agreement carefully before it is signed. The Tenant may ask for a copy of the How to rent guide and the energy performance certificate at any time.")
        footer(c, i + 2, total, l_init, t_init)
        refs.append(add_page(pdf, pages_ref, c))

    # Page 5: the Schedule of contents, landscape, stored as a rotated portrait
    # page with a CropBox that is offset from the MediaBox.
    crop = (20, 30, 575, 812)          # display is 782 wide and 555 tall
    cw, ch = crop[2] - crop[0], crop[3] - crop[1]
    c = Canvas()
    c.ops.append("q 0 1 -1 0 %s %s cm" % (num(cw + crop[0]), num(crop[1])))
    W, H = ch, cw                       # display width and height
    c.text(50, H - 60, "Schedule of contents", 17, "F2")
    c.text(50, H - 80, "Check each item on the day you move in and note anything that is missing or damaged.", 10, grey=0.35)
    cols = [50, 170, 430, 520]
    yy = H - 116
    for x, head in zip(cols, ("Room", "Item", "Quantity", "Condition")):
        c.text(x, yy, head, 10, "F2")
    c.rule(50, yy - 6, W - 50, yy - 6, 0.6, 0.3)
    yy -= 24
    for row in INVENTORY:
        for x, cell in zip(cols, row):
            c.text(x, yy, cell, 10)
        yy -= 19
    footer(c, 5, total, l_init, t_init, box=(50, W - 100))
    c.ops.append("Q")
    refs.append(add_page(pdf, pages_ref, c, rotate=90, crop=crop))

    # Page 6: special terms, with sentences that mention signing.
    c = Canvas()
    c.text(56, 770, "15. Special terms", 11, "F2")
    y = c.wrap(56, 754, "The Landlord will have the bathroom extractor fan replaced before the start of the Term. The Tenant may keep a bicycle in the shared hall provided it does not block the fire exit.")
    y -= 10
    c.text(56, y, "16. Signing", 11, "F2")
    y = c.wrap(56, y - 16, "Each party signs and dates this agreement on page 7 and initials every page. A copy signed by both parties will be sent to the Tenant within seven days. Electronic signatures are accepted by both parties.")
    footer(c, 6, total, l_init, t_init)
    refs.append(add_page(pdf, pages_ref, c))

    # Page 7: the signature blocks.
    c = Canvas()
    c.text(56, 770, "Signatures", 15, "F2")
    c.text(56, 748, "Sign below to agree to this tenancy on the terms above.", 10.5, grey=0.35)
    blocks = [("Tenant", 690), ("Landlord", 560)]
    for who, top in blocks:
        c.text(56, top, "Signed by the %s" % who, 10.5, "F2")
        c.text(56, top - 34, "Signature:", 10.5)
        c.text(118, top - 34, "_______________________________", 10.5)
        c.text(330, top - 34, "Date:", 10.5)
        c.text(362, top - 34, "_______________", 10.5)
        c.text(56, top - 68, "Print name:", 10.5)
        c.text(124, top - 68, "_______________________________", 10.5)
    if returned:
        c.strokes(scribble(7), (122, 650, 150, 44))
        c.text(366, 658, "18/01/2027", 11, grey=0.1)
        c.text(130, 624, "Alex Morgan", 11)
        c.strokes(scribble(23, letters=7, loops=(2, 5)), (122, 520, 140, 42), colour=(0.08, 0.08, 0.1))
        c.text(366, 528, "20/01/2027", 11)
        c.text(130, 494, "Dana Whitcombe", 11)
    footer(c, 7, total, l_init, t_init)
    refs.append(add_page(pdf, pages_ref, c))

    title = "Tenancy agreement, Flat 2, 41 Larch Road"
    return finish(pdf, pages_ref, refs, title, file_id="4c41524348" + ("52" if returned else "4f"))


def sponsorship():
    pdf = PDF()
    pages_ref = pdf.reserve()
    refs, fields = [], []
    page_refs = [pdf.reserve() for _ in range(3)]
    helv = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    empty_ap = pdf.stream("/Type /XObject /Subtype /Form /BBox [0 0 1 1]", b"", compress=False)

    body = [
        ("1. Parties", "This agreement is between Kestrel Analytics Ltd (the Sponsor) and the Larchfield Student Consulting Society (the Society), a student society run by an elected committee."),
        ("2. Term", "The sponsorship runs for the 2026-27 academic year, from 1 January 2027 to 31 July 2027."),
        ("3. Sponsorship", "The Sponsor will pay the Society £1,500 in two instalments: £1,000 within 30 days of signing and £500 on 1 April 2027, against invoices from the Society's treasurer."),
        ("4. What the Society provides", "The Society will name the Sponsor as headline sponsor of its spring case competition, show the Sponsor's logo on event slides and the competition brief, offer one judging place on the final panel and send an email about the Sponsor's graduate scheme to members once per term."),
        ("5. Data", "The Society will not share members' personal data with the Sponsor. Members who want to hear from the Sponsor will sign up directly."),
        ("6. Cancellation", "If the case competition is cancelled, the Society will return the second instalment or agree another event of similar value with the Sponsor in writing."),
        ("7. Logos", "Each party may use the other's name and logo only as this agreement describes and only for the Term."),
    ]
    contents = []
    c = Canvas()
    c.text(56, 770, "Sponsorship agreement", 19, "F2")
    c.text(56, 748, "Larchfield Student Consulting Society and Kestrel Analytics Ltd", 11, grey=0.35)
    y = 712
    for title, text in body[:4]:
        c.text(56, y, title, 11, "F2")
        y = c.wrap(56, y - 16, text) - 10
    c.text(56, 50, "Page 1 of 3", 9, grey=0.4)
    contents.append(c)
    c = Canvas()
    y = 770
    for title, text in body[4:]:
        c.text(56, y, title, 11, "F2")
        y = c.wrap(56, y - 16, text) - 10
    c.text(56, 50, "Page 2 of 3", 9, grey=0.4)
    contents.append(c)

    c = Canvas()
    c.text(56, 770, "Signed for each party", 15, "F2")
    annots = []
    rows = [("For the Society", 700, "society"), ("For the Sponsor", 520, "sponsor")]
    for label, top, key in rows:
        c.text(56, top, label, 11, "F2")
        c.text(56, top - 30, "Name", 10.5)
        c.text(56, top - 62, "Position", 10.5)
        c.text(56, top - 98, "Signature", 10.5)
        c.text(330, top - 98, "Date", 10.5)
        c.rule(130, top - 102, 310, top - 102, 0.6, 0.3)
        for name, rect, kind in [
            ("%s_name" % key, (130, top - 36, 310, top - 18), "Tx"),
            ("%s_position" % key, (130, top - 68, 310, top - 50), "Tx"),
            ("%s_signature" % key, (130, top - 100, 310, top - 70), "Sig"),
            ("%s_date" % key, (362, top - 104, 470, top - 86), "Tx"),
        ]:
            rect_s = " ".join(num(v) for v in rect)
            if kind == "Tx":
                ref = pdf.add("<< /Type /Annot /Subtype /Widget /FT /Tx /T (%s) /Rect [%s] /P %d 0 R /F 4 /DA (/Helv 10 Tf 0 g) /MK << /BG [0.9 0.93 1] /BC [0.6 0.65 0.8] >> >>"
                              % (name, rect_s, page_refs[2]))
            else:
                ref = pdf.add("<< /Type /Annot /Subtype /Widget /FT /Sig /T (%s) /Rect [%s] /P %d 0 R /F 4 /AP << /N %d 0 R >> >>"
                              % (name, rect_s, page_refs[2], empty_ap))
            annots.append(ref)
            fields.append(ref)
    c.text(56, 50, "Page 3 of 3", 9, grey=0.4)
    contents.append(c)

    for i, cv in enumerate(contents):
        stream = pdf.stream("", cv.data())
        extra = " /Annots [%s]" % " ".join("%d 0 R" % a for a in annots) if i == 2 else ""
        pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R /Resources << /Font %s >>%s >>"
                % (pages_ref, num(A4[0]), num(A4[1]), stream, FONTS, extra), page_refs[i])
    acro = "/AcroForm << /Fields [%s] /DA (/Helv 0 Tf 0 g) /DR << /Font << /Helv %d 0 R >> >> /SigFlags 1 >>" % (
        " ".join("%d 0 R" % f for f in fields), helv)
    return finish(pdf, pages_ref, page_refs, "Sponsorship agreement 2026-27", acro, file_id="53504f4e")


def offer_acceptance():
    """A one-page form that the (invented) university has already signed with a certificate."""
    pdf = PDF()
    pages_ref = pdf.reserve()
    page_ref = pdf.reserve()
    c = Canvas()
    c.text(56, 770, "Offer acceptance form", 19, "F2")
    c.text(56, 748, "University of Kestrel Vale, MSc Artificial Intelligence and Society, entry September 2027", 10.5, grey=0.35)
    y = c.wrap(56, 712, "We are pleased to confirm your conditional offer. To accept it, sign and date this form and return it by 15 January 2027. The offer is conditional on a first-class or upper second-class degree. This form was signed for the University by the Admissions Office on 1 December 2026.")
    y -= 20
    c.text(56, y, "Applicant declaration", 11, "F2")
    y = c.wrap(56, y - 16, "I accept the offer above and confirm that the information in my application is complete and true.")
    y -= 30
    c.text(56, y, "Applicant signature:", 10.5)
    c.text(160, y, "______________________________", 10.5)
    c.text(56, y - 34, "Date:", 10.5)
    c.text(90, y - 34, "_______________", 10.5)
    c.text(56, 120, "Signed for the University (digital signature)", 9.5, grey=0.35)
    c.strokes(scribble(41, letters=6, loops=(1, 3)), (56, 60, 130, 40), colour=(0.1, 0.1, 0.1))
    contents = pdf.stream("", c.data())
    sig_v = pdf.reserve()
    widget = pdf.add("<< /Type /Annot /Subtype /Widget /FT /Sig /T (university_signature) /Rect [56 60 260 110] /P %d 0 R /F 132 /V %d 0 R >>"
                     % (page_ref, sig_v))
    pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R /Resources << /Font %s >> /Annots [%d 0 R] >>"
            % (pages_ref, num(A4[0]), num(A4[1]), contents, FONTS, widget), page_ref)
    # The signature value: a placeholder byte range and an all-zero signature.
    # The structure is what real signing tools write; the signature itself is
    # not a real certificate signature.
    placeholder = "/ByteRange [0 0000000000 0000000000 0000000000]"
    pdf.add("<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached %s /Contents <%s> "
            "/Name (Admissions Office, University of Kestrel Vale) /M (D:20261201093000Z) /Reason (Offer issued) >>"
            % (placeholder, "0" * 512), sig_v)
    data = finish(pdf, pages_ref, [page_ref], "Offer acceptance form", "/AcroForm << /Fields [%d 0 R] /SigFlags 3 >>" % widget, file_id="4f46464552")
    # Fill in the byte range around the /Contents hex string.
    start = data.index(b"/Contents <" + b"0" * 8) + len(b"/Contents ")
    end = data.index(b">", start) + 1
    br = "/ByteRange [0 %010d %010d %010d]" % (start, end, len(data) - end)
    data = data.replace(placeholder.encode(), br.encode())
    return data


def membership_form():
    """A club form laid out the usual way: labels under the lines, an "X" to sign
    by, a date written as __/__/____, tick boxes, a witness, and fields such as
    "Date of birth" and "Emergency contact name" that are not yours to date or name."""
    pdf = PDF()
    pages_ref = pdf.reserve()
    c = Canvas()
    c.text(56, 770, "Larchfield RFC membership form 2026-27", 17, "F2")
    c.text(56, 748, "Senior section. Return to the club secretary with your first subscription.", 10, grey=0.35)
    c.text(56, 714, "Member details", 11, "F2")
    c.text(56, 690, "Full name", 10.5)
    c.text(176, 690, "______________________________", 10.5)
    c.text(56, 666, "Date of birth", 10.5)
    c.text(176, 666, "__/__/____", 10.5)
    c.text(56, 642, "Emergency contact name", 10.5)
    c.text(186, 642, "____________________________", 10.5)
    c.text(56, 618, "Emergency contact phone", 10.5)
    c.text(186, 618, "____________________", 10.5)
    c.text(56, 580, "Consent", 11, "F2")
    c.text(56, 558, "[  ]  I agree to follow the club's code of conduct and anti-doping rules.", 10.5)
    c.text(56, 538, "[  ]  I am happy for photos of me at club events to be used on the club's website.", 10.5)
    c.text(56, 500, "Declaration", 11, "F2")
    c.wrap(56, 480, "I confirm the details above are correct and that I have read the club's safeguarding policy.")
    c.text(56, 430, "X", 12, "F2")
    c.text(70, 430, "________________________________", 10.5)
    c.text(330, 430, "__/__/____", 10.5)
    c.text(72, 416, "Member's signature", 9, grey=0.35)
    c.text(332, 416, "Date", 9, grey=0.35)
    c.text(56, 372, "Signed in the presence of", 10.5, "F2")
    c.text(56, 344, "Witness signature", 10.5)
    c.text(160, 344, "____________________________", 10.5)
    c.text(56, 318, "Witness name", 10.5)
    c.text(160, 318, "____________________________", 10.5)
    c.text(56, 60, "Larchfield RFC is a community amateur sports club. This form is kept for the season and then destroyed.", 8.5, grey=0.45)
    ref = add_page(pdf, pages_ref, c)
    return finish(pdf, pages_ref, [ref], "Membership form 2026-27", file_id="4d454d42")


def letter_damaged():
    pdf = PDF()
    pages_ref = pdf.reserve()
    c = Canvas()
    c.text(56, 770, "Letter of agreement: volunteer coaching", 17, "F2")
    y = c.wrap(56, 736, "Dear Alex, thank you for agreeing to coach the under-14s on Saturday mornings this season. This letter sets out what we agreed: sessions run from 9.30 to 11.00, you will hold a valid safeguarding certificate, and the club will cover the cost of your coaching course.")
    y = c.wrap(56, y - 12, "Please sign below to confirm and return a copy to the club secretary.")
    c.text(56, y - 40, "Signed:", 10.5)
    c.text(100, y - 40, "____________________________", 10.5)
    c.text(330, y - 40, "Date:", 10.5)
    c.text(362, y - 40, "______________", 10.5)
    ref = add_page(pdf, pages_ref, c)
    data = finish(pdf, pages_ref, [ref], "Volunteer coaching letter", file_id="44414d41")
    # Cut the file off part-way through its cross-reference table, as a
    # failed download would.
    return data[: data.index(b"xref") + 40]


def kit_form_drawing(changed=False):
    """The club's paper kit form, as a 150 dpi greyscale picture. changed=True
    is the club's later version, which charges full price for lost kit."""
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1240, 1754                   # A4 at 150 dpi
    img = Image.new("L", (W, H), 246)
    d = ImageDraw.Draw(img)
    big = ImageFont.load_default(size=44)
    mid = ImageFont.load_default(size=27)
    small = ImageFont.load_default(size=24)
    d.text((110, 120), "Larchfield RFC", font=mid, fill=60)
    d.text((110, 160), "Kit loan and consent form", font=big, fill=25)
    lines = [
        "The club lends each registered player a home shirt, shorts and socks for the season.",
        "Kit must be returned washed at the last home game. Lost kit is charged at " + ("full price." if changed else "cost."),
        "By signing below you agree to look after the kit and to the club's code of conduct.",
    ]
    y = 260
    for line in lines:
        d.text((110, y), line, font=small, fill=40)
        y += 40
    y += 50
    for label, x2 in [("Player name", 900), ("Squad number", 520)]:
        d.text((110, y), label, font=mid, fill=30)
        d.line((380, y + 30, x2, y + 30), fill=40, width=3)
        y += 90
    y += 30
    d.text((110, y), "Player signature", font=mid, fill=30)
    d.line((380, y + 30, 820, y + 30), fill=40, width=3)
    d.text((860, y), "Date", font=mid, fill=30)
    d.line((930, y + 30, 1130, y + 30), fill=40, width=3)
    y += 120
    d.text((110, y), "If the player is under 18, a parent or guardian signs here", font=small, fill=40)
    y += 60
    d.text((110, y), "Signature", font=mid, fill=30)
    d.line((380, y + 30, 820, y + 30), fill=40, width=3)
    d.text((860, y), "Date", font=mid, fill=30)
    d.line((930, y + 30, 1130, y + 30), fill=40, width=3)
    d.text((110, 1620), "Office use: kit issued ______  returned ______", font=small, fill=90)
    return img


def scan_look(img, angle, seed, scale=1.0, shift=(0, 0)):
    """Make a clean page picture look photographed: uneven light, a turn, grain. Returns JPEG bytes."""
    from PIL import Image, ImageFilter
    rnd = random.Random(seed)
    W, H = img.size
    if scale != 1.0 or shift != (0, 0):
        small = img.resize((round(W * scale), round(H * scale)), Image.LANCZOS)
        img = Image.new("L", (W, H), 244)
        img.paste(small, (round((W - small.width) / 2 + shift[0]), round((H - small.height) / 2 + shift[1])))
    light = Image.linear_gradient("L").resize((W, H)).point(lambda v: 255 - v // 7)
    img = Image.composite(img, Image.new("L", (W, H), 200), light)
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=210)
    px = img.load()
    for _ in range(26000):
        x, yy = rnd.randrange(W), rnd.randrange(H)
        px[x, yy] = max(0, min(255, px[x, yy] + rnd.randint(-38, 30)))
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=62, optimize=True)
    return buf.getvalue()


def scan_pdf(jpeg, size=(1240, 1754)):
    W, H = size
    pdf = PDF()
    pages_ref = pdf.reserve()
    image = pdf.stream("/Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 8 /Filter /DCTDecode" % (W, H), jpeg, compress=False)
    content = pdf.stream("", ("q %s 0 0 %s 0 0 cm /Scan Do Q" % (num(A4[0]), num(A4[1]))).encode())
    page = pdf.add("<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %s %s] /Contents %d 0 R /Resources << /XObject << /Scan %d 0 R >> >> >>"
                   % (pages_ref, num(A4[0]), num(A4[1]), content, image))
    return finish(pdf, pages_ref, [page], "Scan", file_id="5343414e")


def kit_form_scan():
    """A phone scan of a paper form: a picture of a page and nothing else."""
    return scan_pdf(scan_look(kit_form_drawing(), 0.6, 5))


def returned_kit_form_scan():
    """The same form after it was printed, filled in by hand, and scanned again:
    turned the other way, a little smaller and off-centre. The club's newer
    form also charges "full price" for lost kit instead of "cost"."""
    from PIL import ImageDraw
    img = kit_form_drawing(changed=True)
    d = ImageDraw.Draw(img)

    def hand(strokes, box, width=4):
        x, y, w, h = box
        for stroke in strokes:
            d.line([(x + px * w / 600.0, y + py * h / 200.0) for px, py in stroke], fill=35, width=width, joint="curve")
    hand(scribble(31, letters=8, loops=(2, 5)), (392, 410, 320, 56), 3)      # the name, written by hand
    hand(scribble(7), (392, 602, 330, 80))                                    # the signature
    hand(scribble(53, letters=5, loops=()), (944, 622, 170, 50), 3)          # the date
    return scan_pdf(scan_look(img, -0.9, 9, scale=0.97, shift=(18, -12)))


def signature_photo():
    """A phone photo of a signature on paper: shadow, uneven light, EXIF orientation 6."""
    from PIL import Image, ImageDraw, ImageFilter
    rnd = random.Random(17)
    W, H = 1600, 1000
    img = Image.new("RGB", (W, H), (236, 236, 230))
    # Uneven light from the top left and a phone shadow at the bottom right.
    shade = Image.new("L", (W, H), 0)
    sd = ImageDraw.Draw(shade)
    for i in range(0, 60):
        sd.ellipse((W * 0.55 + i * 6, H * 0.5 + i * 5, W * 1.6, H * 1.7), fill=int(i * 1.6))
    shade = shade.filter(ImageFilter.GaussianBlur(60))
    dark = Image.new("RGB", (W, H), (150, 150, 152))
    img = Image.composite(dark, img, shade)
    grad = Image.linear_gradient("L").rotate(-35, expand=False).resize((W, H)).point(lambda v: v // 5)
    img = Image.composite(Image.new("RGB", (W, H), (205, 206, 204)), img, grad)
    d = ImageDraw.Draw(img)
    # A ruled line, as on a notepad.
    d.line((120, 760, 1480, 768), fill=(170, 190, 215), width=3)
    ink = (28, 38, 92)
    for stroke in scribble(7):
        pts = [(150 + x * 2.1, 330 + y * 2.0) for x, y in stroke]
        d.line(pts, fill=ink, width=7, joint="curve")
    px = img.load()
    for _ in range(60000):
        x, y = rnd.randrange(W), rnd.randrange(H)
        r, g, b = px[x, y]
        n = rnd.randint(-14, 14)
        px[x, y] = (max(0, min(255, r + n)), max(0, min(255, g + n)), max(0, min(255, b + n)))
    img = img.filter(ImageFilter.GaussianBlur(1.1))
    # Store it as a phone does: pixels turned on their side, with a tag
    # (orientation 6) telling viewers to turn it back.
    stored = img.transpose(Image.ROTATE_90)
    exif = Image.Exif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    stored.save(buf, "JPEG", quality=80, exif=exif.tobytes())
    return buf.getvalue()


def sample_kit():
    def to_strokes(strokes):
        out = []
        for s in strokes:
            out.append([[x, y, round(i * 12.0, 1)] for i, (x, y) in enumerate(s)])
        return out
    return {
        "format": "dotted-line-kit",
        "version": 1,
        "name": "Alex Morgan",
        "initials": "AM",
        "position": "Treasurer",
        "dateFormat": "dd/mm/yyyy",
        "ink": "#1f2f9e",
        "signature": {"type": "drawn", "box": [600, 200], "strokes": to_strokes(scribble(7))},
        "initialsMark": {"type": "drawn", "box": [600, 200], "strokes": to_strokes(initials_scribble(11))},
        # Someone who signs on Alex's laptop now and then: the club's welfare
        # officer, who witnesses membership forms.
        "others": [{
            "id": "p-sam", "name": "Sam Patel", "initials": "SP", "position": "Welfare officer",
            "signature": {"type": "drawn", "box": [600, 200], "strokes": to_strokes(scribble(61, letters=6, loops=(1, 4)))},
        }],
        # A form Alex has signed before: the club's kit form, which is a scan,
        # so nothing on it can be found from words. The positions are where
        # the app finds the drawn lines on kit-loan-form-scan.pdf.
        "templates": [{
            "id": "t-kit-form", "label": "Larchfield RFC kit form", "role": None, "created": "2026-09-14",
            "fp": {"pages": 1, "sizes": [[595, 842]], "words": [], "lines": [[221, 265, 320, 322, 406, 408]],
                   "stem": "kit loan form scan"},
            "marks": [
                {"kind": "name", "page": 0, "x": 184, "y": 208, "w": 170, "h": 14},
                {"kind": "signature", "page": 0, "x": 184, "y": 288, "w": 150, "h": 36},
                {"kind": "date", "page": 0, "x": 449, "y": 307, "w": 90, "h": 14},
            ],
        }],
    }


def main(out=OUT):
    os.makedirs(out, exist_ok=True)

    def save(name, data):
        with open(os.path.join(out, name), "wb") as f:
            f.write(data)
        print("%-34s %8d bytes" % (name, len(data)))

    save("tenancy-agreement.pdf", tenancy())
    save("returned-tenancy-agreement.pdf", tenancy(returned=True))
    save("sponsorship-agreement.pdf", sponsorship())
    save("offer-acceptance.pdf", offer_acceptance())
    save("membership-form.pdf", membership_form())
    save("damaged-letter.pdf", letter_damaged())
    save("kit-loan-form-scan.pdf", kit_form_scan())
    save("returned-kit-loan-form-scan.pdf", returned_kit_form_scan())
    save("signature-photo.jpg", signature_photo())
    save("sample-kit.json", (json.dumps(sample_kit(), indent=1) + "\n").encode())
    try:
        from pypdf import PdfReader, PdfWriter
        writer = PdfWriter(clone_from=PdfReader(io.BytesIO(letter_like_locked())))
        writer.encrypt(user_password="sample", owner_password="owner-sample", algorithm="RC4-128")
        buf = io.BytesIO()
        writer.write(buf)
        save("locked-agreement.pdf", buf.getvalue())
    except ImportError:
        print("pypdf is not installed, so locked-agreement.pdf was not made", file=sys.stderr)


def letter_like_locked():
    pdf = PDF()
    pages_ref = pdf.reserve()
    c = Canvas()
    c.text(56, 770, "Equipment loan agreement", 17, "F2")
    y = c.wrap(56, 736, "The Larchfield Student Consulting Society lends the borrower one portable projector and screen for the spring case competition, to be returned in working order by 5 March 2027.")
    c.text(56, y - 40, "Borrower signature:", 10.5)
    c.text(160, y - 40, "____________________________", 10.5)
    c.text(56, y - 74, "Date:", 10.5)
    c.text(90, y - 74, "______________", 10.5)
    ref = add_page(pdf, pages_ref, c)
    return finish(pdf, pages_ref, [ref], "Equipment loan agreement", file_id="4c4f434b")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else OUT)
