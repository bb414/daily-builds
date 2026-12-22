"""Build Carbon copy's sample mail, seeded so every run gives the same bytes.

Everyone and everything in these files is invented: the people, the
society, the lettings agent, the sponsor and every address (all on the
reserved .example domains). Run from the repository root:

    python samples/make_samples.py

It writes the everyday samples into samples/ and the deliberately awkward
ones into samples/awkward/.
"""

import datetime as dt
import email.utils
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from writers import (  # noqa: E402
    PT_BINARY, PT_BOOLEAN, PT_LONG, PT_OBJECT, PT_STRING8, PT_SYSTIME, PT_UNICODE,
    b64_lines, cfb_build, enc_word, lzfu_compress, make_docx, make_pdf, make_png,
    make_zip, msg_storage, qp, tnef_build, uuencode,
)

HERE = os.path.dirname(os.path.abspath(__file__))
AWK = os.path.join(HERE, "awkward")
R = random.Random(20261222)
UTC = dt.timezone.utc
BST = dt.timezone(dt.timedelta(hours=1))

ME = ("Ellis Moran", "e.moran@student.harbourside.example")
SASKIA = ("Saskia Lindqvist", "s.lindqvist@student.harbourside.example")
AMA = ("Ama Boateng", "a.boateng@student.harbourside.example")
JONAH = ("Jonah Pryce", "j.pryce@student.harbourside.example")
RAVI = ("Ravi Kapoor", "r.kapoor@student.harbourside.example")
HOLLIE = ("Hollie Tran", "h.tran@student.harbourside.example")
COMMITTEE = [SASKIA, AMA, JONAH, RAVI, HOLLIE]
LIST = ("Harbourside Consulting committee", "committee@harbourside-consulting.example")
TOM = ("Tom Ashdown", "t.ashdown@haldenrook.example")
ACCOUNTS = ("Accounts, Halden & Rook", "accounts@haldenrook.example")
PRIYA = ("Priya Nair", "priya.nair@marlowestreet.example")
TEREZA = ("Tereza Dvořáková", "tereza.dvorakova@mail.example.net")
LAN = ("王兰", "lan.wang@tutor.example.com")
TICKETS = ("Box office", "tickets@boxoffice.example")
SU = ("Harbourside Students' Union", "news@hsu.example")
IT = ("IT Service Desk", "servicedesk@harbourside.example")


def when(month, day, hour, minute):
    d = dt.datetime(2026, month, day, hour, minute, R.randint(0, 59))
    return d.replace(tzinfo=BST if d < dt.datetime(2026, 10, 25, 1) else UTC)


def addr(p):
    name, mail = p
    if any(ord(c) > 127 for c in name):
        return "%s <%s>" % (enc_word(name), mail)
    if any(c in name for c in ",&'.()"):
        return '"%s" <%s>' % (name, mail)
    return "%s <%s>" % (name, mail)


def new_id(domain):
    return "<%016x.%04d@%s>" % (R.getrandbits(64), R.randint(1000, 9999), domain)


# ---------------------------------------------------------------------------
# A tiny MIME writer, so every encoding choice is deliberate

class Part:
    def __init__(self, ctype, body=b"", params=None, headers=None, children=None, cte=None):
        self.ctype, self.body, self.params = ctype, body, dict(params or {})
        self.headers, self.children, self.cte = list(headers or []), children, cte

    def render(self, nl="\r\n"):
        params = "".join('; %s="%s"' % (k, v) if not k.endswith("*") else "; %s=%s" % (k, v)
                         for k, v in self.params.items())
        lines = ["Content-Type: %s%s" % (self.ctype, params)]
        if self.cte:
            lines.append("Content-Transfer-Encoding: %s" % self.cte)
        lines += ["%s: %s" % h for h in self.headers]
        head = nl.join(lines).encode("utf-8") + (nl * 2).encode()
        if self.children is not None:
            b = self.params["boundary"]
            out = bytearray(head + ("This is a multi-part message in MIME format." + nl).encode())
            for c in self.children:
                out += ("%s--%s%s" % (nl, b, nl)).encode() + c.render(nl)
            out += ("%s--%s--%s" % (nl, b, nl)).encode()
            return bytes(out)
        return head + self.body


def boundary():
    return "----=_Part_%d_%d" % (R.randint(100000, 999999), R.randint(1000000, 9999999))


def text(t, charset="utf-8", html=False, cte="quoted-printable", nl="\r\n"):
    raw = t.replace("\n", nl).encode(charset)
    if cte == "quoted-printable":
        body = qp(raw).encode("ascii")
        if nl == "\n":
            body = body.replace(b"\r\n", b"\n")
    elif cte == "base64":
        body = b64_lines(raw).encode("ascii")
    else:
        body = raw
    return Part("text/html" if html else "text/plain", body, {"charset": charset}, cte=cte)


def attachment(name, ctype, data, style="plain", inline_cid=None, nl="\r\n"):
    params, headers = {}, []
    if style == "2231":
        from urllib.parse import quote
        params["name*"] = "utf-8''" + quote(name)
        disp = "attachment; filename*=utf-8''%s" % quote(name)
    elif style == "word":
        params["name"] = enc_word(name)
        disp = 'attachment; filename="%s"' % enc_word(name)
    else:
        params["name"] = name
        disp = '%s; filename="%s"' % ("inline" if inline_cid else "attachment", name)
    headers.append(("Content-Disposition", disp))
    if inline_cid:
        headers.append(("Content-ID", "<%s>" % inline_cid))
    body = b64_lines(data).encode("ascii")
    if nl == "\n":
        body = body.replace(b"\r\n", b"\n")
    return Part(ctype, body, params, headers, cte="base64")


def multi(subtype, parts, **extra):
    params = {"boundary": boundary()}
    params.update(extra)
    return Part("multipart/" + subtype, params=params, children=parts)


def message(frm, to, subject, date, body, cc=(), mid=None, reply_to_msg=None, extra=(), nl="\r\n"):
    mid = mid or new_id(frm[1].split("@")[1])
    hs = [("From", addr(frm)), ("To", ", ".join(addr(t) for t in to))]
    if cc:
        hs.append(("Cc", ", ".join(addr(c) for c in cc)))
    subj = subject if all(ord(c) < 128 for c in subject) else enc_word(subject)
    hs += [("Subject", subj), ("Date", email.utils.format_datetime(date)), ("Message-ID", mid)]
    if reply_to_msg:
        hs.append(("In-Reply-To", reply_to_msg["mid"]))
        refs = (reply_to_msg.get("refs", "") + " " + reply_to_msg["mid"]).strip()
        hs.append(("References", refs))
    hs.append(("MIME-Version", "1.0"))
    hs += list(extra)
    raw = (nl.join("%s: %s" % h for h in hs) + nl).encode("utf-8") + body.render(nl)
    refs = ""
    if reply_to_msg:
        refs = (reply_to_msg.get("refs", "") + " " + reply_to_msg["mid"]).strip()
    return {"raw": raw, "mid": mid, "refs": refs, "date": date, "from": frm, "subject": subject}


# ---------------------------------------------------------------------------
# Attachments

def logo_png():
    def paint(x, y):
        if 6 <= y <= 33 and (x - 8) % 22 < 14 and x < 96:
            return (27, 54, 93) if (x // 22) % 2 == 0 else (182, 42, 63)
        return (255, 255, 255)
    return make_png(104, 40, paint)


INVENTORY_PDF = make_pdf("Check-out inventory, 14B Marlowe Street", [
    "Inspection date: 30 November 2026", "Tenant: Ellis Moran",
    "Kitchen: clean, oven cleaned, one cupboard hinge loose (fair wear)",
    "Living room: carpet clean, one picture hook left in wall",
    "Bedroom: clean, curtains present", "Bathroom: clean, sealant discoloured (fair wear)",
    "Keys returned: 2 front door, 1 window", "Agreed deductions: none",
])
DEPOSIT_PDF = make_pdf("Deposit protection certificate", [
    "Scheme reference: DPS-EXAMPLE-48213", "Property: 14B Marlowe Street",
    "Deposit held: GBP 950.00", "Protected on: 2 September 2025",
    "This is an invented sample document.",
])
METERS_CSV = ("Meter,Reading on 30 November 2026,Photo taken\r\nElectricity day,18422,yes\r\n"
              "Electricity night,9031,yes\r\nGas,04417,yes\r\nWater,00312,no\r\n").encode("utf-8")
AGREEMENT_PDF = make_pdf("Sponsorship agreement (draft v3)", [
    "Between Halden & Rook Advisory and Harbourside Consulting Society", "Term: January to December 2027",
    "Contribution: GBP 1,500 in two instalments", "Society provides: logo on case night materials,",
    "two skills workshops, one CV book", "Either party may end the agreement with 30 days notice",
    "Draft for discussion only. Invented sample document.",
])
INVOICE_PDF = make_pdf("Invoice HR-2026-114", [
    "Halden & Rook Advisory (invented)", "To: Harbourside Consulting Society",
    "Workshop room hire refund adjustment", "Amount: GBP 120.00", "Due: 31 December 2026",
])
FAKTURA_PDF = make_pdf("Faktura 2611", [
    "Cukrarna U Mostu (invented)", "Odberatel: Harbourside Consulting Society",
    "Medovnik 2 ks, Vanocni cukrovi 3 kg", "Celkem: 2 450 CZK",
])


def minutes_docx(day):
    return make_docx("Committee minutes, %s" % day, [
        "Present: Saskia, Ama, Jonah, Ravi, Hollie, Ellis.",
        "1. Case night: room booked, speakers confirmed, ticket sales on track.",
        "2. Sponsorship: Ravi to send the draft agreement to the committee.",
        "3. Budget: Ama to circulate the updated spreadsheet.",
        "Actions are listed in the shared tracker.",
    ])


def budget_csv(week):
    rows = [("Line", "Budget", "Spent so far"), ("Room hire", "320", str(80 + week * 20)),
            ("Printing", "150", str(30 + week * 7)), ("Refreshments", "400", str(55 + week * 25)),
            ("Speaker travel", "200", str(40 + week * 10)), ("Sponsorship income", "-1500", "-750")]
    return ("\r\n".join(",".join(r) for r in rows) + "\r\n").encode("utf-8")


def invite_ics(uid, summary, start, end, where):
    lines = ["BEGIN:VCALENDAR", "PRODID:-//Invented//Sample//EN", "VERSION:2.0", "METHOD:REQUEST",
             "BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:20261101T090000Z",
             "DTSTART:" + start.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"),
             "DTEND:" + end.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ"),
             "SUMMARY:" + summary, "LOCATION:" + where,
             "ORGANIZER;CN=Jonah Pryce:mailto:" + JONAH[1],
             "ATTENDEE;CN=Ellis Moran;RSVP=TRUE:mailto:" + ME[1],
             "END:VEVENT", "END:VCALENDAR"]
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


# ---------------------------------------------------------------------------
# The letting agent's winmail.dat (plain RTF body inside TNEF)

CHECKOUT_DATE = dt.datetime(2026, 12, 1, 16, 5, 12, tzinfo=UTC)
CHECKOUT_RTF = (
    "{\\rtf1\\ansi\\ansicpg1252\\deff0{\\fonttbl{\\f0\\fswiss Calibri;}}\r\n"
    "{\\colortbl;\\red31\\green56\\blue100;}\r\n"
    "\\pard\\f0\\fs22 Dear Ellis,\\par\\par\r\n"
    "Thank you for meeting us at 14B Marlowe Street for the check-out on 30 November. "
    "I attach the check-out inventory, your deposit protection certificate and the meter readings we took together.\\par\\par\r\n"
    "{\\b There are no deductions.} We will ask the scheme to return the full deposit of \\'a3950.00 to you. "
    "Please reply with your forwarding address and the account you would like it paid into.\\par\\par\r\n"
    "Kind regards,\\par\r\n{\\cf1 Priya Nair}\\par\r\nLettings negotiator, Marlowe Street Lettings\\par\r\n}"
).encode("cp1252")
WINMAIL = tnef_build(
    "Check-out inventory and deposit, 14B Marlowe Street", PRIYA, CHECKOUT_DATE, CHECKOUT_RTF,
    [("Check-out inventory 14B.pdf", "CHECKO~1.PDF", "application/pdf", INVENTORY_PDF),
     ("Deposit protection certificate.pdf", "DEPOSI~1.PDF", "application/pdf", DEPOSIT_PDF),
     ("Meter readings 30 November.csv", "METERR~1.CSV", "text/csv", METERS_CSV)])

# ---------------------------------------------------------------------------
# The sponsor's email, both as Outlook saved it and as Gmail received it

SPONSOR_DATE = dt.datetime(2026, 11, 12, 10, 42, 7, tzinfo=UTC)
SPONSOR_ID = "<a3f29c1e7d.20261112104207@haldenrook.example>"
SPONSOR_TEXT = (
    "Hi Ravi,\n\nAs promised, here is the draft agreement for next year. The headline terms are "
    "£1,500 in two instalments, our logo on case night materials, and two skills workshops run by "
    "our analysts.\n\nCould your committee look at clause 4 (the CV book) before we meet on the 26th? "
    "We are flexible on the workshop dates.\n\nBest wishes,\nTom\n\nTom Ashdown\n"
    "Graduate recruitment, Halden & Rook Advisory\n"
)
SPONSOR_HTML = (
    "<html><head><style>p{margin:0 0 10px}</style></head><body style=\"font-family:Arial,sans-serif;font-size:14px\">"
    "<p>Hi Ravi,</p><p>As promised, here is the draft agreement for next year. The headline terms are "
    "<b>&pound;1,500 in two instalments</b>, our logo on case night materials, and two skills workshops run by our analysts.</p>"
    "<p>Could your committee look at <u>clause 4</u> (the CV book) before we meet on the 26th? We are flexible on the workshop dates.</p>"
    "<p>Best wishes,<br>Tom</p><p style=\"color:#555\">Tom Ashdown<br>Graduate recruitment, Halden &amp; Rook Advisory<br>"
    "<img src=\"cid:hrlogo@haldenrook.example\" alt=\"Halden and Rook\" width=\"104\" height=\"40\"></p></body></html>"
)
LOGO = logo_png()


def sponsor_mime():
    alt = multi("alternative", [text(SPONSOR_TEXT), text(SPONSOR_HTML, html=True)])
    rel = multi("related", [alt, attachment("image001.png", "image/png", LOGO, inline_cid="hrlogo@haldenrook.example")],
                type="multipart/alternative")
    body = multi("mixed", [rel, attachment("Sponsorship agreement draft v3.pdf", "application/pdf", AGREEMENT_PDF)])
    return message(TOM, [RAVI], "Sponsorship terms for 2027 - draft for your committee", SPONSOR_DATE, body,
                   cc=[ME], mid=SPONSOR_ID, extra=[("X-Mailer", "Microsoft Outlook 16.0")])


def sponsor_msg():
    headers = (
        "Received: from mx.haldenrook.example by mx.harbourside.example; Thu, 12 Nov 2026 10:42:09 +0000\r\n"
        "From: Tom Ashdown <t.ashdown@haldenrook.example>\r\nTo: Ravi Kapoor <r.kapoor@student.harbourside.example>\r\n"
        "Cc: Ellis Moran <e.moran@student.harbourside.example>\r\n"
        "Subject: Sponsorship terms for 2027 - draft for your committee\r\n"
        "Date: Thu, 12 Nov 2026 10:42:07 +0000\r\nMessage-ID: %s\r\nMIME-Version: 1.0\r\n"
        "X-Mailer: Microsoft Outlook 16.0\r\n" % SPONSOR_ID)
    props = [
        (PT_UNICODE, 0x001A, "IPM.Note"),
        (PT_UNICODE, 0x0037, "Sponsorship terms for 2027 - draft for your committee"),
        (PT_UNICODE, 0x0C1A, TOM[0]), (PT_UNICODE, 0x0C1F, TOM[1]), (PT_UNICODE, 0x0C1E, "SMTP"),
        (PT_UNICODE, 0x5D01, TOM[1]),
        (PT_UNICODE, 0x0E04, RAVI[0]), (PT_UNICODE, 0x0E03, ME[0]), (PT_UNICODE, 0x0E02, ""),
        (PT_SYSTIME, 0x0039, SPONSOR_DATE), (PT_SYSTIME, 0x0E06, SPONSOR_DATE + dt.timedelta(seconds=2)),
        (PT_LONG, 0x0E07, 1), (PT_BOOLEAN, 0x0E1B, True), (PT_LONG, 0x3FDE, 65001),
        (PT_UNICODE, 0x1000, SPONSOR_TEXT.replace("\n", "\r\n")),
        (PT_BINARY, 0x1013, SPONSOR_HTML.encode("utf-8")),
        (PT_UNICODE, 0x1035, SPONSOR_ID),
        (PT_UNICODE, 0x007D, headers),
    ]
    recips = [
        [(PT_UNICODE, 0x3001, RAVI[0]), (PT_UNICODE, 0x3003, RAVI[1]), (PT_UNICODE, 0x39FE, RAVI[1]),
         (PT_UNICODE, 0x3002, "SMTP"), (PT_LONG, 0x0C15, 1)],
        [(PT_UNICODE, 0x3001, ME[0]), (PT_UNICODE, 0x3003, ME[1]), (PT_UNICODE, 0x39FE, ME[1]),
         (PT_UNICODE, 0x3002, "SMTP"), (PT_LONG, 0x0C15, 2)],
    ]
    atts = [
        [(PT_UNICODE, 0x3707, "Sponsorship agreement draft v3.pdf"), (PT_UNICODE, 0x3704, "SPONSO~1.PDF"),
         (PT_UNICODE, 0x370E, "application/pdf"), (PT_LONG, 0x3705, 1), (PT_LONG, 0x0E20, len(AGREEMENT_PDF)),
         (PT_BINARY, 0x3701, AGREEMENT_PDF)],
        [(PT_UNICODE, 0x3707, "image001.png"), (PT_UNICODE, 0x3704, "image001.png"),
         (PT_UNICODE, 0x370E, "image/png"), (PT_UNICODE, 0x3712, "hrlogo@haldenrook.example"),
         (PT_LONG, 0x3705, 1), (PT_LONG, 0x0E20, len(LOGO)), (PT_BOOLEAN, 0x7FFE, True), (PT_BINARY, 0x3701, LOGO)],
    ]
    return cfb_build(msg_storage(props, "top", recipients=recips, attachments=atts))


# ---------------------------------------------------------------------------
# The treasurer's forward: RTF-only body with HTML inside, and the original as an embedded item

FWD_DATE = dt.datetime(2026, 12, 3, 14, 20, 31, tzinfo=UTC)
INVOICE_DATE = dt.datetime(2026, 12, 2, 9, 2, 44, tzinfo=UTC)


def fwd_rtf():
    def tag(n, html):
        return "{\\*\\htmltag%d %s}" % (n, html.replace("{", "\\{").replace("}", "\\}"))
    paras = [
        "Hi Ellis,",
        "Halden \\'26 Rook have sent us an invoice for \\'a3120 that I think is meant to be a refund. "
        "The original is attached. Could you raise it with Tom when you see him on Thursday?",
        "Thanks,",
        "Ama",
    ]
    body = []
    for p in paras:
        body.append(tag(64, "<p>") + "\\htmlrtf {\\htmlrtf0 " + p + "\\htmlrtf \\par\r\n}\\htmlrtf0 " + tag(72, "</p>"))
    rtf = ("{\\rtf1\\ansi\\ansicpg1252\\fromhtml1 \\fbidis \\deff0{\\fonttbl\r\n{\\f0\\fswiss Arial;}\r\n"
           "{\\f1\\fmodern Courier New;}}\r\n{\\colortbl\\red0\\green0\\blue0;\\red5\\green99\\blue193;}\r\n"
           "\\uc1\\pard\\plain\\deftab360 \\f0\\fs24 \r\n"
           + tag(19, "<html>") + "\r\n" + tag(34, "<head>") + "\r\n"
           + tag(41, "<style>p{margin:0 0 8px;font-family:Arial}</style>") + "\r\n" + tag(1, "</head>") + "\r\n"
           + tag(50, "<body lang=\"EN-GB\">") + "\\htmlrtf \\lang2057 \\htmlrtf0 \r\n"
           + "\r\n".join(body) + "\r\n" + tag(58, "</body>") + "\r\n" + tag(27, "</html>") + "\r\n}")
    return rtf.encode("cp1252")


def invoice_item():
    """The supplier's original message, as Outlook keeps it inside the forward."""
    props = [
        (PT_UNICODE, 0x001A, "IPM.Note"), (PT_UNICODE, 0x0037, "Invoice HR-2026-114"),
        (PT_UNICODE, 0x0C1A, ACCOUNTS[0]), (PT_UNICODE, 0x0C1F, ACCOUNTS[1]), (PT_UNICODE, 0x0C1E, "SMTP"),
        (PT_UNICODE, 0x0E04, AMA[0]), (PT_SYSTIME, 0x0039, INVOICE_DATE),
        (PT_UNICODE, 0x1000, "Please find attached invoice HR-2026-114 for GBP 120.00, due 31 December 2026.\r\n\r\nAccounts team\r\n"),
        (PT_UNICODE, 0x1035, "<inv114.20261202090244@haldenrook.example>"),
    ]
    recips = [[(PT_UNICODE, 0x3001, AMA[0]), (PT_UNICODE, 0x39FE, AMA[1]), (PT_LONG, 0x0C15, 1)]]
    atts = [[(PT_UNICODE, 0x3707, "Invoice HR-2026-114.pdf"), (PT_UNICODE, 0x370E, "application/pdf"),
             (PT_LONG, 0x3705, 1), (PT_BINARY, 0x3701, INVOICE_PDF)]]
    return msg_storage(props, "embedded", recipients=recips, attachments=atts)


def forward_msg():
    props = [
        (PT_UNICODE, 0x001A, "IPM.Note"), (PT_UNICODE, 0x0037, "FW: Invoice HR-2026-114"),
        (PT_UNICODE, 0x0C1A, AMA[0]), (PT_UNICODE, 0x0C1F, AMA[1]), (PT_UNICODE, 0x0C1E, "SMTP"),
        (PT_UNICODE, 0x0E04, ME[0]), (PT_SYSTIME, 0x0039, FWD_DATE), (PT_LONG, 0x3FDE, 1252),
        (PT_BINARY, 0x1009, lzfu_compress(fwd_rtf())),
        (PT_UNICODE, 0x1035, "<fwd114.20261203142031@student.harbourside.example>"),
    ]
    recips = [[(PT_UNICODE, 0x3001, ME[0]), (PT_UNICODE, 0x39FE, ME[1]), (PT_LONG, 0x0C15, 1)]]
    atts = [([(PT_UNICODE, 0x3707, "Invoice HR-2026-114"), (PT_LONG, 0x3705, 5), (PT_OBJECT, 0x3701, None)],
             invoice_item())]
    return cfb_build(msg_storage(props, "top", recipients=recips, attachments=atts))


def czech_msg():
    """An older Outlook item with 8-bit strings in the Central European code page."""
    d = dt.datetime(2026, 12, 4, 8, 31, 2, tzinfo=UTC)
    body = ("Dobrý den,\r\n\r\nděkujeme za objednávku vánočního cukroví pro váš spolek. Zboží odešleme ve čtvrtek "
            "10. prosince, fakturu přikládáme.\r\n\r\nS pozdravem\r\nJana Horáková\r\nCukrárna U Mostu\r\n")
    props = [
        (PT_STRING8, 0x001A, "IPM.Note"), (PT_STRING8, 0x0037, "Potvrzení objednávky č. 2611"),
        (PT_STRING8, 0x0C1A, "Jana Horáková"), (PT_STRING8, 0x0C1F, "objednavky@cukrarna-u-mostu.example"),
        (PT_STRING8, 0x0C1E, "SMTP"), (PT_STRING8, 0x0E04, "Ellis Moran"),
        (PT_SYSTIME, 0x0039, d), (PT_LONG, 0x3FFD, 1250), (PT_STRING8, 0x1000, body),
        (PT_STRING8, 0x1035, "<obj2611.20261204083102@cukrarna-u-mostu.example>"),
    ]
    recips = [[(PT_STRING8, 0x3001, "Ellis Moran"), (PT_STRING8, 0x39FE, ME[1]), (PT_LONG, 0x0C15, 1)]]
    atts = [[(PT_STRING8, 0x3707, "Faktura 2611.pdf"), (PT_STRING8, 0x370E, "application/pdf"),
             (PT_LONG, 0x3705, 1), (PT_BINARY, 0x3701, FAKTURA_PDF)]]
    return cfb_build(msg_storage(props, "top", codepage="cp1250", recipients=recips, attachments=atts))


# ---------------------------------------------------------------------------
# Ellis's university mailbox, laid out like a Google Takeout download

REPLIES = [
    "Thanks Saskia, Thursday works for me. I might be ten minutes late from the library.",
    "Can we add the speaker list for case night to the agenda?",
    "Fine by me. I will bring the printed sign-up sheets.",
    "I can't make this one, the lab overran. Ama has my update.",
    "Could we keep it under an hour? Training starts at 8.",
    "I will book the third floor room again if nobody minds.",
    "Agreed. Let's also decide who meets the sponsor on the 26th.",
    "Sounds good. I will post the poster drafts in the group chat first.",
    "Happy with that. One more item: the handover document for next year.",
]
DEPOSIT_ID = "<dep7719.20261208113015@marlowestreet.example>"
DEPOSIT_DATE = dt.datetime(2026, 12, 8, 11, 30, 15, tzinfo=UTC)


def deposit_message():
    t = ("Dear Ellis,\n\nA reminder that we still need your forwarding address and bank details before we can ask "
         "the scheme to release your deposit of £950.00.\n\nYou can reply to this email. If we do not hear back "
         "by 22 December the release will wait until the new year.\n\nKind regards,\nPriya Nair\n"
         "Marlowe Street Lettings\n")
    return message(PRIYA, [ME], "Deposit return: please confirm your forwarding address", DEPOSIT_DATE, text(t),
                   mid=DEPOSIT_ID, extra=[("X-Mailer", "Microsoft Outlook 16.0")])


def newsletter(n, d):
    events = ["Winter market on the plaza", "Volunteering fair", "Sports night", "Careers drop-in",
              "Open mic in the bar", "Exam season study spaces", "Charity quiz", "Late library hours"]
    pick = [events[(n + k) % len(events)] for k in range(3)]
    items = "".join("<tr><td style=\"padding:12px 0\"><img src=\"https://cdn.hsu.example/img/week%d-%d.jpg\" "
                    "width=\"120\" height=\"80\" alt=\"\"><h3 style=\"margin:6px 0\">%s</h3><p>Details on the union "
                    "website.</p></td></tr>" % (n, k, e) for k, e in enumerate(pick))
    html = ("<html><body style=\"margin:0;background:#eef\"><table width=\"600\" align=\"center\" "
            "style=\"background:#fff;font-family:Helvetica,Arial\"><tr><td><img src=\"https://cdn.hsu.example/img/masthead.png\" "
            "width=\"600\" height=\"90\" alt=\"Harbourside Students' Union\"></td></tr>"
            "<tr><td><h1 style=\"font-size:22px\">This week at the union</h1></td></tr>%s"
            "<tr><td style=\"font-size:11px;color:#777\">You get this because you are a member. "
            "<a href=\"https://hsu.example/unsubscribe?u=58213\">Unsubscribe</a></td></tr></table>"
            "<img src=\"https://t.hsu.example/open?u=58213&amp;n=%d\" width=\"1\" height=\"1\" alt=\"\"></body></html>"
            % (items, n))
    plain = "This week at the union\n\n" + "\n".join("- " + e for e in pick) + "\n\nUnsubscribe: https://hsu.example/unsubscribe?u=58213\n"
    body = multi("alternative", [text(plain), text(html, html=True)])
    return message(SU, [ME], "This week at the union: %s and more" % pick[0], d, body,
                   extra=[("List-Unsubscribe", "<https://hsu.example/unsubscribe?u=58213>")])


def build_takeout():
    mails = []  # (record, labels, thread id)
    thread_ids = {}

    def add(rec, labels, thread_key):
        if thread_key not in thread_ids:
            thread_ids[thread_key] = 1784000000000000000 + R.randint(0, 999999999999999)
        mails.append((rec, labels, thread_ids[thread_key]))
        return rec

    # Weekly committee threads
    week_start = dt.date(2026, 9, 21)
    for w in range(13):
        monday = week_start + dt.timedelta(days=7 * w)
        d = when(monday.month, monday.day, 9, R.randint(5, 50))
        agenda = ("Hi all,\n\nAgenda for Thursday's committee meeting (6pm, the usual room):\n\n"
                  "1. Case night update\n2. Sponsorship\n3. Budget\n4. Any other business\n\n"
                  "Reply here if you want to add anything.\n\nSaskia\n")
        first = add(message(SASKIA, [LIST], "Agenda for Thursday's committee meeting (week %d)" % (w + 1), d, text(agenda),
                            extra=[("List-Id", "<committee.harbourside-consulting.example>")]),
                    ["Committee", "Inbox", "Opened"], ("agenda", w))
        prev = first
        for k in range(R.randint(1, 4)):
            who = R.choice([AMA, JONAH, RAVI, HOLLIE, ME])
            rd = d + dt.timedelta(hours=R.randint(1, 30), minutes=R.randint(0, 59))
            rec = message(who, [LIST], "Re: " + first["subject"], rd,
                          text(R.choice(REPLIES) + "\n\n" + who[0].split()[0] + "\n\nOn earlier, Saskia wrote:\n> Agenda for Thursday's committee meeting\n"),
                          reply_to_msg=prev)
            add(rec, ["Sent"] if who == ME else ["Committee", "Inbox", "Opened"], ("agenda", w))
            prev = rec
        if w % 2 == 1:
            thu = monday + dt.timedelta(days=4)
            md = when(thu.month, thu.day, 21, R.randint(0, 50))
            add(message(SASKIA, [LIST], "Minutes %s" % thu.strftime("%-d %B"), md,
                        multi("mixed", [text("Minutes from tonight attached. Actions are in the tracker.\n\nSaskia\n"),
                                        attachment("Minutes %s.docx" % thu.strftime("%-d %B %Y"),
                                                   "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                                                   minutes_docx(thu.strftime("%-d %B %Y")))])),
                ["Committee", "Inbox", "Opened"], ("minutes", w))
        if w % 3 == 0:
            bd = d + dt.timedelta(days=2, hours=3)
            name = "Rozpočet akce %d.csv" % (w + 1) if w == 6 else "Budget week %d.csv" % (w + 1)
            add(message(AMA, [LIST], "Budget update, week %d" % (w + 1), bd,
                        multi("mixed", [text("Updated budget attached. Refreshments are running ahead of plan.\n\nAma\n"),
                                        attachment(name, "text/csv", budget_csv(w), style="2231" if w == 6 else "plain")])),
                ["Committee", "Inbox", "Opened"], ("budget", w))

    # Ticket sales notifications
    for k in range(12):
        d = when(11, 2 + k, R.randint(8, 22), R.randint(0, 59))
        t = ("New ticket sale for Case Night 2026.\n\nTicket type: Student\nQuantity: %d\nTickets sold so far: %d of 120\n"
             % (R.randint(1, 3), 20 + k * 7))
        add(message(TICKETS, [ME], "New ticket sale: Case Night 2026 (%d sold)" % (20 + k * 7), d, text(t)),
            ["Events", "Inbox", "Category Updates"], ("tickets", k))

    # Newsletters with remote pictures and a tracking pixel
    for k in range(8):
        d = when(9 if k < 2 else 10 if k < 5 else 11, 7 + (k % 3) * 7, 7, 30)
        add(newsletter(k, d), ["Inbox", "Category Updates", "Unread"], ("news", k))

    # Sponsor thread
    sp = add(sponsor_mime(), ["Sponsors", "Inbox", "Important", "Opened"], "sponsor")
    rd = SPONSOR_DATE + dt.timedelta(hours=5)
    reply = add(message(RAVI, [TOM], "Re: Sponsorship terms for 2027 - draft for your committee", rd,
                        text("Thanks Tom, we will look at clause 4 on Thursday and come back to you.\n\nRavi\n"),
                        cc=[ME], reply_to_msg=sp), ["Sponsors", "Inbox", "Opened"], "sponsor")
    add(message(ME, [AMA], "Fwd: Sponsorship terms for 2027", rd + dt.timedelta(days=1),
                multi("mixed", [text("Ama, the sponsor's email is attached as it came in, in case you need it for the "
                                     "budget.\n\nEllis\n"),
                                Part("message/rfc822", sp["raw"], headers=[("Content-Disposition", 'attachment; filename="Sponsorship terms.eml"')])])),
        ["Sent"], "sponsor-fwd")
    add(message(TOM, [RAVI], "Re: Sponsorship terms for 2027 - draft for your committee",
                rd + dt.timedelta(days=2), text("Great, speak on the 26th.\n\nTom\n"), cc=[ME], reply_to_msg=reply),
        ["Sponsors", "Inbox", "Opened"], "sponsor")

    # Room booking with a calendar invitation
    start = dt.datetime(2026, 11, 26, 18, 0, tzinfo=UTC)
    ics = invite_ics("case-night-briefing-2026@harbourside-consulting.example", "Case night briefing",
                     start, start + dt.timedelta(hours=1), "Library, room 3.12")
    add(message(JONAH, [ME], "Invitation: Case night briefing, Thu 26 Nov 18:00", dt.datetime(2026, 11, 19, 12, 4, 8, tzinfo=UTC),
                multi("mixed", [multi("alternative", [text("Case night briefing, Thursday 26 November, 18:00 to 19:00, Library room 3.12.\n"),
                                                      Part("text/calendar", ics, {"charset": "utf-8", "method": "REQUEST"}, cte="7bit")]),
                                attachment("invite.ics", "application/ics", ics)])),
        ["Events", "Inbox", "Opened"], "invite")

    # The letting agent: winmail.dat inside, then a reminder
    add(message(PRIYA, [ME], "Check-out inventory and deposit, 14B Marlowe Street", CHECKOUT_DATE,
                multi("mixed", [text("Dear Ellis,\n\nPlease see the attached.\n\nPriya\n"),
                                attachment("winmail.dat", "application/ms-tnef", WINMAIL)]),
                extra=[("X-MS-TNEF-Correlator", "<00000000A1B2C3D4@marlowestreet.example>"), ("X-Mailer", "Microsoft Outlook 16.0")]),
        ["Inbox", "Important", "Opened"], "checkout")
    add(deposit_message(), ["Inbox", "Important", "Unread"], "deposit")

    # People writing in other languages and character sets
    cz = ("Ahoj Ellisi,\n\nposílám fotky z výletu do Krkonoš a děkuji za pozvání na váš večer. Přijedu v pátek "
          "vlakem, budu tam kolem šesté.\n\nMěj se hezky,\nTereza\n")
    add(message(TEREZA, [ME], "Fotky z výletu a pátek", when(10, 14, 19, 22), text(cz, charset="iso-8859-2")),
        ["Inbox", "Opened"], "tereza")
    zh = "Ellis你好，\n\n下周三的中文课改到下午四点。请复习第五课的生词。\n\n王老师\n"
    add(message(LAN, [ME], "下周的中文课", when(11, 4, 16, 2), text(zh, charset="gb2312", cte="base64")),
        ["Inbox", "Opened"], "lan")

    # The account closure notice, signed
    notice = ("Dear student,\n\nYour university email account will close on 31 July 2027, three months after your course "
              "ends. Download anything you want to keep before then, for example with Google Takeout.\n\nIT Service Desk\n")
    signed = multi("signed", [text(notice), Part("application/pkcs7-signature", b64_lines(bytes(R.getrandbits(8) for _ in range(480))).encode(),
                                                {"name": "smime.p7s"}, [("Content-Disposition", 'attachment; filename="smime.p7s"')], cte="base64")],
                   protocol="application/pkcs7-signature", micalg="sha-256")
    add(message(IT, [ME], "Your student email account: what happens after you graduate", when(10, 1, 9, 0), signed),
        ["Inbox", "Important", "Opened"], "it")

    # A bounce
    bounce_text = ("This is the mail system at host mx.harbourside.example.\n\nI'm sorry to have to inform you that your "
                   "message could not be delivered to one or more recipients.\n\n<sponsorship@cobalt-line.example>: host "
                   "not found\n")
    status = b"Reporting-MTA: dns; mx.harbourside.example\r\n\r\nFinal-Recipient: rfc822; sponsorship@cobalt-line.example\r\nAction: failed\r\nStatus: 5.1.2\r\n"
    add(message(("Mail Delivery System", "MAILER-DAEMON@harbourside.example"), [ME], "Undelivered Mail Returned to Sender",
                when(10, 20, 15, 31), multi("report", [text(bounce_text), Part("message/delivery-status", status)], **{"report-type": "delivery-status"})),
        ["Inbox", "Opened"], "bounce")

    # Ellis's own sent messages
    sent_lines = [
        ("Ravi Kapoor", RAVI, "Speakers for case night", "Ravi, can you confirm the two speakers by Friday so Hollie can finish the poster?"),
        ("Jonah Pryce", JONAH, "Room 3.12", "Jonah, room 3.12 is booked for the briefing. Can you send the invite?"),
        ("Hollie Tran", HOLLIE, "Poster drafts", "Hollie, the second poster draft is great. Could the date be bigger?"),
        ("Priya Nair", PRIYA, "Re: Check-out inventory and deposit", "Dear Priya, thank you. I will send my forwarding address this week."),
    ]
    for k, (_, who, subj, line) in enumerate(sent_lines):
        add(message(ME, [who], subj, when(11, 9 + k * 5, 20, 15), text(line + "\n\nEllis\n")), ["Sent"], ("sent", k))

    # What Takeout calls "All mail Including Spam and Trash" really does include them
    junk = [
        (("Prize desk", "winner@prize-desk.example"), "You have been selected!!!", ["Spam", "Category Promotions"]),
        (("Cheap print deals", "offers@print-deals.example"), "50% off flyers this week only", ["Spam", "Category Promotions"]),
        (("Box office", "tickets@boxoffice.example"), "Your basket is waiting", ["Trash", "Opened"]),
    ]
    for k, (who, subj, labels) in enumerate(junk):
        add(message(who, [ME], subj, when(12, 2 + k * 3, 3, 33), text("Click here to find out more.\n")), labels, ("junk", k))

    mails.sort(key=lambda m: m[0]["date"])
    out = bytearray()
    for rec, labels, thrid in mails:
        d = rec["date"].astimezone(UTC)
        out += ("From %d@xxx %s\r\n" % (thrid, d.strftime("%a %b %d %H:%M:%S +0000 %Y"))).encode()
        out += ("X-GM-THRID: %d\r\nX-Gmail-Labels: %s\r\n" % (thrid, ",".join(labels))).encode()
        body = rec["raw"]
        # mboxrd: quote lines that begin with any number of ">" then "From "
        lines = body.split(b"\r\n")
        lines = [b">" + ln if ln.lstrip(b">").startswith(b"From ") else ln for ln in lines]
        out += b"\r\n".join(lines)
        if not out.endswith(b"\r\n"):
            out += b"\r\n"
        out += b"\r\n"
    return bytes(out), len(mails)


# ---------------------------------------------------------------------------
# Awkward files

def thunderbird_mbox():
    nl = "\n"
    msgs = []

    def tb(frm, subject, body_bytes, date_header=True, status="0001", extra_headers=""):
        d = dt.datetime(2020, 3, 2 + len(msgs), 10, 11, 12, tzinfo=UTC)
        hs = "From - %s\n" % d.strftime("%a %b %d %H:%M:%S %Y")
        hs += "X-Mozilla-Status: %s\nX-Mozilla-Status2: 00000000\n" % status
        hs += "From: %s\nTo: Ellis Moran <ellis.m@oldmail.example>\nSubject: %s\n" % (addr(frm), subject)
        if date_header:
            hs += "Date: %s\n" % email.utils.format_datetime(d)
        hs += "Message-ID: <tb%d.2020@oldmail.example>\n%s" % (len(msgs), extra_headers)
        msgs.append(hs.encode() + b"\n" + body_bytes + b"\n\n")

    tb(("Hall office", "hall.office@oldmail.example"), "Welcome to Seaview Hall",
       b"Welcome! Keys are at reception.\n>From Monday the kitchen rota starts.\n",
       extra_headers="Content-Type: text/plain; charset=utf-8\n")
    tb(("Sam Okafor", "sam.okafor@oldmail.example"), "Notes from the first meeting",
       b"Hi,\n\nFrom the minutes: we agreed to meet on Tuesdays.\n\nSam\n",
       extra_headers="Content-Type: text/plain; charset=us-ascii\n")
    tb(("Cafe Corner", "orders@cafecorner.example"), "Your order receipt",
       "Thanks for your order.\n\nTwo coffees: £5.20\nCafé latte upgrade: £0.40\n".encode("cp1252"),
       extra_headers="Content-Type: text/plain\nContent-Transfer-Encoding: 8bit\n")
    tb(("Old friend", "friend@oldmail.example"), "Spam I meant to delete", b"Win a prize!\n", status="0009",
       extra_headers="Content-Type: text/plain\n")
    tb(("Sam Okafor", "sam.okafor@oldmail.example"), "Timetable", ("Here is the timetable the old way.\n\n"
       + uuencode("timetable.txt", b"Mon 9-11 Accounting\nTue 14-16 Law\nWed 10-12 Statistics\n") + "\n").encode(),
       extra_headers="Content-Type: text/plain\n")
    tb(("No date", "nodate@oldmail.example"), "Message with no date", b"This one never had a date.\n", date_header=False,
       extra_headers="Content-Type: text/plain\n")
    broken = b64_lines(make_pdf("Reading list", ["Week 1: chapters 1 and 2", "Week 2: chapter 3"])).replace("\r\n", "\n")
    broken = broken[:200] + "!!@@##" + broken[206:]
    tb(("Library", "library@oldmail.example"), "Reading list attached",
       ("--b1\nContent-Type: text/plain\n\nReading list attached.\n--b1\nContent-Type: application/pdf; name=\"Reading list.pdf\"\n"
        "Content-Transfer-Encoding: base64\nContent-Disposition: attachment; filename=\"Reading list.pdf\"\n\n" + broken + "\n--b1--\n").encode(),
       extra_headers="MIME-Version: 1.0\nContent-Type: multipart/mixed; boundary=\"b1\"\n")
    tb(("Old friend", "friend@oldmail.example"), "Another one to delete", b"Unsubscribe me\n", status="0009",
       extra_headers="Content-Type: text/plain\n")
    return b"".join(msgs)


def receipts_zip():
    shops = [
        (("Paper and Ink Co", "receipts@paperandink.example"), "Your receipt for order PI-20931", "Notebooks and pens", "18.40"),
        (("Brightline Rail", "tickets@brightline-rail.example"), "Your e-ticket receipt", "Return ticket, off-peak", "23.10"),
        (("Hilltop Sports", "orders@hilltop-sports.example"), "Order confirmed: rugby boots", "Rugby boots, size 9", "64.99"),
        (("Paper and Ink Co", "receipts@paperandink.example"), "Your receipt for order PI-21456", "Printer paper, 2 reams", "9.80"),
        (("Corner Books", "shop@cornerbooks.example"), "Thanks for your order", "Two second-hand textbooks", "31.00"),
    ]
    out = bytearray()
    for k, (shop, subj, item, amount) in enumerate(shops):
        d = dt.datetime(2026, 9 + k // 2, 3 + k * 4, 12, 30, 0, tzinfo=BST)
        pdf = make_pdf("Receipt", [item, "Amount: GBP " + amount, "Paid by card", "Invented sample receipt"])
        rec = message(shop, [ME], subj, d, multi("mixed", [text("Thank you for shopping with us. Your receipt is attached.\n", nl="\n"),
                                                          attachment("Receipt %d.pdf" % (k + 1), "application/pdf", pdf, nl="\n")]), nl="\n")
        out += ("From %s %s\n" % (shop[1], d.astimezone(UTC).strftime("%a %b %d %H:%M:%S %Y"))).encode() + rec["raw"] + b"\n"
    plist = (b'<?xml version="1.0" encoding="UTF-8"?>\n<plist version="1.0"><dict><key>Version</key><integer>3</integer>'
             b'</dict></plist>\n')
    return make_zip([("Receipts.mbox/Info.plist", plist), ("Receipts.mbox/mbox", bytes(out))])


def emlx_file():
    d = dt.datetime(2026, 12, 10, 18, 2, 0, tzinfo=UTC)
    rec = message(("Harbourside RFC fixtures", "fixtures@harbourside-rfc.example"), [ME],
                  "Training moves to Wednesday from January", d,
                  text("Hi all,\n\nFrom 6 January training moves to Wednesday at 7pm on the back pitch.\n\nCoach\n", nl="\n"),
                  nl="\n")
    raw = rec["raw"]
    plist = (b'<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
             b'"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0">\n<dict>\n'
             b'\t<key>date-received</key>\n\t<integer>1797012120</integer>\n\t<key>flags</key>\n\t<integer>8590195713</integer>\n'
             b'</dict>\n</plist>\n')
    return str(len(raw)).encode() + b"\n" + raw + plist


def no_end_boundary():
    body = ("--zz\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: 8bit\r\n\r\n").encode()
    body += "Hi Ellis,\r\n\r\nThe café booking for the social is confirmed for 18 December. Menu attached.\r\n\r\nNoor\r\n".encode("latin-1")
    body += ("--zz\r\nContent-Type: text/plain; name=\"menu.txt\"\r\nContent-Disposition: attachment; filename=\"menu.txt\"\r\n\r\n"
             "Starters\r\nSoup of the day\r\nMains\r\nRisotto\r\n").encode()
    head = ("From: Noor Haddad <noor@cafe-booking.example>\r\nTo: Ellis Moran <%s>\r\nSubject: Social booking confirmed\r\n"
            "Date: Mon, 14 Dec 2026 10:00:00 +0000\r\nMessage-ID: <noend@cafe-booking.example>\r\nMIME-Version: 1.0\r\n"
            "Content-Type: multipart/mixed; boundary=\"zz\"\r\n\r\n" % ME[1]).encode()
    return head + body


def encrypted_eml():
    head = ("From: Saskia Lindqvist <%s>\r\nTo: Ellis Moran <%s>\r\nSubject: Handover passwords\r\n"
            "Date: Tue, 15 Dec 2026 09:12:00 +0000\r\nMessage-ID: <enc1@student.harbourside.example>\r\nMIME-Version: 1.0\r\n"
            "Content-Type: application/pkcs7-mime; smime-type=enveloped-data; name=\"smime.p7m\"\r\n"
            "Content-Transfer-Encoding: base64\r\nContent-Disposition: attachment; filename=\"smime.p7m\"\r\n\r\n" % (SASKIA[1], ME[1])).encode()
    return head + b64_lines(bytes(R.getrandbits(8) for _ in range(600))).encode() + b"\r\n"


def main():
    os.makedirs(AWK, exist_ok=True)
    takeout, count = build_takeout()
    files = {
        "winmail.dat": WINMAIL,
        "Sponsorship terms 2027.msg": sponsor_msg(),
        "FW Invoice HR-2026-114.msg": forward_msg(),
        "Potvrzeni objednavky 2611.msg": czech_msg(),
        "deposit-reminder.eml": deposit_message()["raw"],
        "society-inbox.mbox": takeout,
        "awkward/old-laptop-thunderbird.mbox": thunderbird_mbox(),
        "awkward/cut-short.mbox": takeout[:len(takeout) * 2 // 5 + 37],
        "awkward/no-end-boundary.eml": no_end_boundary(),
        "awkward/Receipts export.zip": receipts_zip(),
        "awkward/48213.emlx": emlx_file(),
        "awkward/secure-message.eml": encrypted_eml(),
        "awkward/scan.eml": make_pdf("Scanned letter", ["This is a PDF that was given an .eml name."]),
        "awkward/Outlook backup.pst": b"!BDN" + bytes(R.getrandbits(8) for _ in range(2044)),
        "awkward/damaged.msg": sponsor_msg()[:3000],
    }
    for name, data in files.items():
        with open(os.path.join(HERE, name), "wb") as fh:
            fh.write(data)
    print("Wrote %d files; the Takeout mailbox holds %d messages." % (len(files), count))


if __name__ == "__main__":
    main()
