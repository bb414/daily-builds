"""Make the invented sample files that Putting you through opens with.

Everything here is made up: the people, numbers, addresses and the rugby club.
UK numbers come from the ranges Ofcom keeps for drama (07700 900xxx,
0113 496 0xxx, 020 7946 0xxx and so on), so none of them rings a real phone.
Email addresses use the example.com, example.org and .example names that are
reserved for documentation.

Run from the branch folder:  python3 tools/make_samples.py
It is seeded, so it writes the same files every time.
"""

import base64
import io
import os
import random
import struct
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "samples")
AWK = os.path.join(OUT, "awkward")

rng = random.Random(20261220)

GIVEN_M = ["Oliver", "George", "Harry", "Jack", "Noah", "Leo", "Arthur", "Oscar", "Charlie", "Jacob",
           "Henry", "Freddie", "Alfie", "Theo", "Archie", "Joshua", "Isaac", "Lucas", "Max", "Ethan",
           "Adam", "Joseph", "Owen", "Rhys", "Callum", "Kieran", "Yusuf", "Hamza", "Ravi", "Chidi",
           "Tunde", "Kai", "Tomasz", "Piotr", "Marek", "Ewan", "Dylan", "Finlay", "Reuben", "Gethin"]
GIVEN_F = ["Amelia", "Olivia", "Isla", "Ava", "Mia", "Ivy", "Lily", "Rosie", "Sophia", "Grace",
           "Freya", "Evie", "Poppy", "Florence", "Willow", "Emily", "Hannah", "Chloe", "Megan", "Zara",
           "Aisha", "Niamh", "Siobhan", "Ffion", "Eilidh", "Kemi", "Anjali", "Mei", "Agnieszka", "Imogen",
           "Harriet", "Esme", "Maryam", "Ruth", "Beth", "Nadia", "Holly", "Jess", "Tilly", "Orla"]
FAMILY = ["Smith", "Jones", "Taylor", "Brown", "Williams", "Wilson", "Johnson", "Davies", "Robinson",
          "Wright", "Thompson", "Evans", "Walker", "White", "Roberts", "Green", "Hall", "Clarke",
          "Jackson", "Wood", "Harris", "Edwards", "Turner", "Cooper", "Hill", "Ward", "Hughes", "Moore",
          "King", "Harrison", "Lewis", "Baker", "Allen", "Morris", "Khan", "Scott", "Watson", "Parker",
          "Bennett", "Young", "Phillips", "Mitchell", "Bailey", "Carter", "Cook", "Singh", "Shaw", "Bell",
          "Collins", "Morgan", "Kelly", "Begum", "Miller", "Hussain", "Marshall", "Price", "Adams",
          "Foster", "Ellis", "Murphy", "Chapman", "Mason", "Gray", "Webb", "Griffiths", "Hunt", "Palmer",
          "Campbell", "Holmes", "Mills", "Barnes", "Knight", "Fisher", "Butler", "Dixon", "Russell",
          "Okafor", "Adeyemi", "Mensah", "Nowak", "MacLeod", "O'Brien", "McDonald", "Ahmed", "Kaur"]
TOWNS = [("Brighton", "BN1"), ("Hove", "BN3"), ("Lewes", "BN7"), ("Leeds", "LS6"), ("Worthing", "BN11"),
         ("Eastbourne", "BN21"), ("Seaford", "BN25"), ("Shoreham-by-Sea", "BN43")]
STREETS = ["Larkspur Road", "Quarry Lane", "Fenwick Street", "Saltings Way", "Mallow Close", "Old Rope Walk",
           "Kestrel Avenue", "Ferry Row", "Cobble Mews", "Hollyhock Gardens", "Signal Terrace", "Tidemill Road"]
COMPANIES = ["Harbourline Freight", "Larkspur Logistics", "Copperbeech Surveyors", "Tidewater Analytics",
             "Brackenford Council", "Wexley & Hale", "Northgate Lettings", "Pebblestone Dental"]
TITLES = ["Account Manager", "Analyst", "Office Manager", "Surveyor", "Project Lead", "Consultant",
          "Lettings Negotiator", "Practice Manager"]

used_mobiles = set()
used_lines = set()


def ukmobile():
    while True:
        n = "07700900" + "%03d" % rng.randrange(0, 1000)
        if n not in used_mobiles:
            used_mobiles.add(n)
            return n


def ukline():
    areas = ["0113496", "0114496", "0115496", "0116496", "0117496", "0118496", "0121496", "0131496",
             "0141496", "0151496", "0161496", "02079460"]
    while True:
        a = rng.choice(areas)
        n = a + "%0*d" % (11 - len(a), rng.randrange(0, 1000))
        if n not in used_lines:
            used_lines.add(n)
            return n


def slug(s):
    out = []
    for ch in s.lower():
        if ch.isalnum() and ch.isascii():
            out.append(ch)
        elif ch in "áä":
            out.append("a")
        elif ch in "čç":
            out.append("c")
        elif ch == "ď":
            out.append("d")
        elif ch in "éě":
            out.append("e")
        elif ch == "í":
            out.append("i")
        elif ch == "ň":
            out.append("n")
        elif ch == "ó":
            out.append("o")
        elif ch == "ř":
            out.append("r")
        elif ch == "š":
            out.append("s")
        elif ch == "ť":
            out.append("t")
        elif ch in "úů":
            out.append("u")
        elif ch == "ý":
            out.append("y")
        elif ch == "ž":
            out.append("z")
    return "".join(out)


def tiny_png(rgb):
    """A 24 by 24 one-colour PNG, standing in for a contact photo."""
    w = h = 24
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- the people

def person(given, family, **kw):
    p = {"given": given, "family": family, "mobile": None, "home": None, "work": None,
         "email": None, "work_email": None, "company": None, "title": None, "bday": None,
         "addr": None, "nick": None}
    p.update(kw)
    return p


def rand_bday():
    return (rng.randrange(1958, 2006), rng.randrange(1, 13), rng.randrange(1, 29))


def rand_addr():
    town, pc = rng.choice(TOWNS)
    return {"street": "%d %s" % (rng.randrange(2, 120), rng.choice(STREETS)), "city": town,
            "postcode": "%s %d%s%s" % (pc, rng.randrange(1, 10), rng.choice("ABDEFGHJLNPQRSTUWXY"),
                                       rng.choice("ABDEFGHJLNPQRSTUWXY")), "country": "United Kingdom"}


home_line = ukline()
dad = person("Robert", "Hartley", mobile=ukmobile(), home=home_line, email="rob.hartley@example.net",
             work_email="r.hartley@harbourline.example", company="Harbourline Freight", title="Operations Director",
             bday=(1966, 4, 12), addr={"street": "14 Saltings Way", "city": "Seaford", "postcode": "BN25 2QT",
                                       "country": "United Kingdom"})
mum = person("Helen", "Hartley", mobile=ukmobile(), home=home_line, email="helen.hartley@example.net",
             bday=(1968, 9, 3), addr=dict(dad["addr"]))
jiri = person("Jiří", "Novák", mobile="+420603" + "%06d" % rng.randrange(0, 10**6), email="jiri.novak@example.cz",
              bday=(1961, 1, 30))
zuzana = person("Zuzana", "Horváthová", mobile="+421905" + "%06d" % rng.randrange(0, 10**6),
                email="zuzka.h@example.sk")
weiling = person("Wei Ling", "Tan", mobile="+6591" + "%06d" % rng.randrange(0, 10**6),
                 work_email="weiling.tan@tidewater.example", company="Tidewater Analytics", title="Regional Lead")
matt = person("Matthew", "Oduya", mobile=ukmobile(), email="matt.oduya@example.com", bday=(2003, 6, 21))
sam_squad = person("Sam", "Patel", mobile=ukmobile(), email="sam.patel@example.org")
sam_work = person("Sam", "Patel", work=ukline(), work_email="s.patel@copperbeech.example",
                  company="Copperbeech Surveyors", title="Surveyor")
priya = person("Priya", "Sharma", mobile=ukmobile(), email="priya.sharma@example.com")
ella = person("Ella", "Brooks", mobile=ukmobile(), email="ella.brooks@example.org", bday=(2004, 11, 2))
renee = person("Renée", "Dubois", mobile=ukmobile(), work_email="renee.dubois@northgate.example",
               company="Northgate Lettings", title="Lettings Negotiator")
jonno = person("Jonathan", "Webb", mobile=ukmobile(), email="jon.webb@example.com", nick="Jonno")
dan_lost = person("Daniel", "Ashworth", mobile=ukmobile(), work_email="d.ashworth@larkspur.example",
                  company="Larkspur Logistics", title="Account Manager")
specials = [dad, mum, jiri, zuzana, weiling, matt, sam_squad, sam_work, priya, ella, renee, jonno, dan_lost]

people = []
seen_names = {(p["given"], p["family"]) for p in specials}
while len(people) < 175:
    g = rng.choice(GIVEN_M + GIVEN_F)
    f = rng.choice(FAMILY)
    if (g, f) in seen_names:
        continue
    seen_names.add((g, f))
    p = person(g, f, mobile=ukmobile())
    em = rng.choice(["example.com", "example.org", "example.net"])
    if rng.random() < 0.7:
        p["email"] = "%s.%s@%s" % (slug(g), slug(f), em) if rng.random() < 0.6 else "%s%s%d@%s" % (
            slug(g)[0], slug(f), rng.randrange(1, 99), em)
    if rng.random() < 0.25:
        p["home"] = ukline()
    if rng.random() < 0.3:
        c = rng.choice(COMPANIES)
        p["company"] = c
        p["title"] = rng.choice(TITLES)
        p["work_email"] = "%s.%s@%s.example" % (slug(g)[0], slug(f), slug(c.split()[0]))
        if rng.random() < 0.5:
            p["work"] = ukline()
    if rng.random() < 0.35:
        p["bday"] = rand_bday()
    if rng.random() < 0.2:
        p["addr"] = rand_addr()
    people.append(p)

# ----------------------------------------------------- formatting helpers

def spaced_uk(n):
    """Write a UK number the way people type it."""
    if n.startswith("07"):
        return n[:5] + " " + n[5:]
    if n.startswith("02"):
        return n[:3] + " " + n[3:7] + " " + n[7:]
    return n[:4] + " " + n[4:7] + " " + n[7:]


def intl_uk(n, spaced=True):
    rest = n[1:]
    if not spaced:
        return "+44" + rest
    s = spaced_uk(n)[1:]
    return "+44 " + s


def messy_uk(n):
    r = rng.random()
    if r < 0.4:
        return n
    if r < 0.7:
        return spaced_uk(n)
    if r < 0.85:
        return intl_uk(n, spaced=rng.random() < 0.5)
    return "0044 " + spaced_uk(n)[1:]


def qp_all(text):
    """Quoted-printable as old Samsung phones write it: every byte encoded, lines folded."""
    enc = "".join("=%02X" % b for b in text.encode("utf-8"))
    out, line = [], ""
    for i in range(0, len(enc), 3):
        piece = enc[i:i + 3]
        if len(line) + len(piece) > 73:
            out.append(line + "=")
            line = ""
        line += piece
    out.append(line)
    return "\r\n".join(out)


def needs_qp(*parts):
    return any(any(ord(c) > 127 for c in (p or "")) for p in parts)


# ------------------------------------------------ 1. the old Android phone

def vcard21(given, family, display, tels, emails=(), bday=None, nick=None, photo=None, note=None):
    lines = ["BEGIN:VCARD", "VERSION:2.1"]
    if given or family:
        if needs_qp(given, family):
            lines.append("N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:" + qp_all("%s;%s;;;" % (family or "", given or "")))
            lines.append("FN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:" + qp_all(display))
        else:
            lines.append("N:%s;%s;;;" % (family or "", given or ""))
            lines.append("FN:" + display)
    if nick:
        lines.append("X-ANDROID-CUSTOM:vnd.android.cursor.item/nickname;%s;1;;;;;;;;;;;;;" % nick)
    for i, (kind, num) in enumerate(tels):
        lines.append("TEL;%s%s:%s" % (kind, ";PREF" if i == 0 and len(tels) > 1 else "", num))
    for kind, em in emails:
        lines.append("EMAIL;%s:%s" % (kind, em))
    if bday:
        lines.append("BDAY:%04d-%02d-%02d" % bday)
    if note:
        lines.append("NOTE;ENCODING=QUOTED-PRINTABLE:" + qp_all(note))
    if photo:
        b64 = base64.b64encode(photo).decode()
        lines.append("PHOTO;ENCODING=BASE64;PNG:" + b64[:60])
        for i in range(60, len(b64), 76):
            lines.append(" " + b64[i:i + 76])
        lines.append("")
    lines.append("END:VCARD")
    return "\r\n".join(lines)


phone_cards = []
phone_cards.append(vcard21("Dad", "", "Dad", [("CELL", dad["mobile"]), ("HOME", dad["home"])]))
phone_cards.append(vcard21("Mum", "", "Mum", [("CELL", spaced_uk(mum["mobile"])), ("HOME", mum["home"])],
                           photo=tiny_png((172, 54, 74))))
phone_cards.append(vcard21("Jiří", "Novák", "Jiří Novák", [("CELL", jiri["mobile"])], bday=jiri["bday"]))
phone_cards.append(vcard21("Zuzana", "Horváthová", "Zuzana Horváthová",
                           [("CELL", "00421 905 " + zuzana["mobile"][7:10] + " " + zuzana["mobile"][10:])]))
phone_cards.append(vcard21("Matt", "Oduya", "Matt Oduya", [("CELL", spaced_uk(matt["mobile"]))]))
phone_cards.append(vcard21("Sam", "Rugby", "Sam Rugby", [("CELL", sam_squad["mobile"])]))
phone_cards.append(vcard21("Jonno", "", "Jonno", [("CELL", intl_uk(jonno["mobile"], False))]))
phone_cards.append(vcard21("Ella", "Brooks", "Ella Brooks", [("CELL", ella["mobile"])],
                           emails=[("HOME", ella["email"])], bday=ella["bday"]))
phone_cards.append(vcard21("Priya", "", "Priya", [("CELL", spaced_uk(priya["mobile"]))]))
# number-only entries, as people save a number "for later"
for _ in range(3):
    phone_cards.append(vcard21("", "", "", [("CELL", ukmobile())]))
# a plumber and a taxi saved by trade, not by name
phone_cards.append(vcard21("Kev", "Plumber", "Kev Plumber", [("CELL", spaced_uk(ukmobile()))]))
phone_cards.append(vcard21("Taxi", "Station", "Taxi Station", [("WORK", spaced_uk(ukline()))]))
phone_cards.append(vcard21("Voicemail", "", "Voicemail", [("VOICE", "901")]))
phone_cards.append(vcard21("Babička", "", "Babička", [("HOME", "+420 241 " + "%03d %03d" % (rng.randrange(1000), rng.randrange(1000)))],
                           note="Volat v neděli po obědě"))
phone_pool = rng.sample(people, 84)
for p in phone_pool:
    tels = [("CELL", messy_uk(p["mobile"]))]
    if p["home"] and rng.random() < 0.5:
        tels.append(("HOME", messy_uk(p["home"])))
    emails = [("HOME", p["email"])] if p["email"] and rng.random() < 0.5 else []
    display = "%s %s" % (p["given"], p["family"])
    photo = tiny_png((rng.randrange(40, 200), rng.randrange(40, 200), rng.randrange(40, 200))) if rng.random() < 0.08 else None
    phone_cards.append(vcard21(p["given"], p["family"], display, tels, emails,
                               bday=p["bday"] if rng.random() < 0.4 else None, photo=photo))
rng.shuffle(phone_cards)

# ------------------------------------------------ 2. Outlook, saved again by Excel

OUTLOOK_HEAD = ["Title", "First Name", "Middle Name", "Last Name", "Suffix", "Company", "Department", "Job Title",
                "Business Street", "Business Street 2", "Business Street 3", "Business City", "Business State",
                "Business Postal Code", "Business Country/Region", "Home Street", "Home Street 2", "Home Street 3",
                "Home City", "Home State", "Home Postal Code", "Home Country/Region", "Other Street",
                "Other Street 2", "Other Street 3", "Other City", "Other State", "Other Postal Code",
                "Other Country/Region", "Assistant's Phone", "Business Fax", "Business Phone", "Business Phone 2",
                "Callback", "Car Phone", "Company Main Phone", "Home Fax", "Home Phone", "Home Phone 2", "ISDN",
                "Mobile Phone", "Other Fax", "Other Phone", "Pager", "Primary Phone", "Radio Phone", "TTY/TDD Phone",
                "Telex", "Account", "Anniversary", "Assistant's Name", "Billing Information", "Birthday",
                "Business Address PO Box", "Categories", "Children", "Directory Server", "E-mail Address",
                "E-mail Type", "E-mail Display Name", "E-mail 2 Address", "E-mail 2 Type", "E-mail 2 Display Name",
                "E-mail 3 Address", "E-mail 3 Type", "E-mail 3 Display Name", "Gender", "Government ID Number",
                "Hobby", "Home Address PO Box", "Initials", "Internet Free Busy", "Keywords", "Language", "Location",
                "Manager's Name", "Mileage", "Notes", "Office Location", "Organizational ID Number",
                "Other Address PO Box", "Priority", "Private", "Profession", "Referred By", "Sensitivity", "Spouse",
                "User 1", "User 2", "User 3", "User 4", "Web Page"]


def excel_number(n):
    """What Excel does to a UK number typed without spaces: the leading 0 goes."""
    return n.lstrip("0")


def outlook_row(p, mobile_style="plain", notes=""):
    r = {h: "" for h in OUTLOOK_HEAD}
    r["First Name"], r["Last Name"] = p["given"], p["family"]
    r["Company"] = p["company"] or ""
    r["Job Title"] = p["title"] or ""
    if p["mobile"]:
        m = p["mobile"]
        if mobile_style == "excel":
            r["Mobile Phone"] = excel_number(m)
        elif mobile_style == "sci":
            r["Mobile Phone"] = "7.7009E+09"
        elif m.startswith("+"):
            r["Mobile Phone"] = m
        else:
            r["Mobile Phone"] = spaced_uk(m)
    if p["work"]:
        r["Business Phone"] = spaced_uk(p["work"]) if p["work"].startswith("0") else p["work"]
    if p["home"] and rng.random() < 0.5:
        r["Home Phone"] = excel_number(p["home"]) if mobile_style == "excel" else spaced_uk(p["home"])
    em = p["work_email"] or p["email"]
    if em:
        r["E-mail Address"], r["E-mail Type"] = em, "SMTP"
        r["E-mail Display Name"] = "%s %s (%s)" % (p["given"], p["family"], em)
    r["Birthday"] = "%02d/%02d/%04d" % (p["bday"][2], p["bday"][1], p["bday"][0]) if p["bday"] and rng.random() < 0.5 else "0/0/00"
    r["Anniversary"] = "0/0/00"
    r["Notes"] = notes
    r["Priority"], r["Private"], r["Sensitivity"] = "Normal", "False", "Normal"
    r["Initials"] = (p["given"][:1] + "." + p["family"][:1] + ".") if p["family"] else ""
    if p["addr"] and rng.random() < 0.6:
        r["Home Street"], r["Home City"] = p["addr"]["street"], p["addr"]["city"]
        r["Home Postal Code"], r["Home Country/Region"] = p["addr"]["postcode"], p["addr"]["country"]
    return r


outlook_rows = []
outlook_rows.append(outlook_row(dad, "excel", notes="Prefers a call after 6pm.\nWork mobile is the same number."))
outlook_rows.append(outlook_row(weiling, "plain", notes="Met at the Singapore trade fair, March"))
outlook_rows.append(outlook_row(sam_work, "plain"))
outlook_rows.append(outlook_row(priya, "plain"))
outlook_rows.append(outlook_row(renee, "plain", notes="Flat viewing: keys from the office, 2nd floor"))
outlook_rows.append(outlook_row(dan_lost, "sci"))
work_pool = [p for p in people if p["company"]]
others = [p for p in people if not p["company"]]
for p in work_pool + rng.sample(others, 20):
    style = "excel" if rng.random() < 0.35 else "plain"
    outlook_rows.append(outlook_row(p, style))
rng.shuffle(outlook_rows)

# ------------------------------------------------ 3. the rugby squad spreadsheet

POSITIONS = ["Loosehead prop", "Hooker", "Tighthead prop", "Lock", "Lock", "Blindside flanker", "Openside flanker",
             "Number 8", "Scrum-half", "Fly-half", "Left wing", "Inside centre", "Outside centre", "Right wing",
             "Full-back"]
squad = [matt, sam_squad, jonno] + rng.sample([p for p in people if p["given"] in GIVEN_M], 25)
squad_rows = []
for i, p in enumerate(squad):
    if i % 7 == 3:
        name = "%s, %s" % (p["family"].upper(), p["given"])
    elif i % 5 == 1:
        name = "%s %s" % (p["given"].upper(), p["family"].upper())
    else:
        name = "%s %s" % (p["given"], p["family"])
    if p is jonno:
        name = "Jon Webb"
    mob = p["mobile"]
    mob_cell = int(mob) if (i % 3 != 0) else spaced_uk(mob).replace(" 900", " 900 ")
    parent = "%s %s" % (rng.choice(GIVEN_F), p["family"])
    squad_rows.append([name, POSITIONS[i % len(POSITIONS)], mob_cell, p["email"] or "", parent,
                       spaced_uk(ukmobile()), rng.choice(["Yes", "Yes", "Yes", "No", ""])])


def xlsx_bytes(sheet_name, rows):
    """A small but proper .xlsx: shared strings for text, numbers as numbers (as Excel keeps them)."""
    strings, index = [], {}

    def sidx(s):
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]

    def col(i):
        s = ""
        i += 1
        while i:
            i, r = divmod(i - 1, 26)
            s = chr(65 + r) + s
        return s

    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    xml_rows = []
    for ri, row in enumerate(rows, start=1):
        cells = []
        for ci, v in enumerate(row):
            ref = "%s%d" % (col(ci), ri)
            if v is None or v == "":
                continue
            if isinstance(v, (int, float)):
                cells.append('<c r="%s"><v>%s</v></c>' % (ref, v))
            else:
                cells.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sidx(str(v))))
        xml_rows.append('<row r="%d">%s</row>' % (ri, "".join(cells)))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData>%s</sheetData></worksheet>' % "".join(xml_rows))
    sst = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">%s</sst>'
           % (len(strings), len(strings), "".join("<si><t xml:space=\"preserve\">%s</t></si>" % esc(s) for s in strings)))
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="%s" sheetId="1" r:id="rId1"/></sheets></workbook>' % esc(sheet_name),
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet,
        "xl/sharedStrings.xml": sst,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 1, 19, 30, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return buf.getvalue()


squad_sheet = [["Saltmarsh Wanderers RFC: 2nd XV squad 2026/27"], [],
               ["Player", "Position", "Mobile", "Email", "Emergency contact", "Emergency number", "Paid subs?"]]
squad_sheet += squad_rows

# ------------------------------------------------ 4. Google Contacts export

GOOGLE_HEAD = ["First Name", "Middle Name", "Last Name", "Phonetic First Name", "Phonetic Middle Name",
               "Phonetic Last Name", "Name Prefix", "Name Suffix", "Nickname", "File As", "Organization Name",
               "Organization Title", "Organization Department", "Birthday", "Notes", "Photo", "Labels",
               "E-mail 1 - Label", "E-mail 1 - Value", "E-mail 2 - Label", "E-mail 2 - Value",
               "Phone 1 - Label", "Phone 1 - Value", "Phone 2 - Label", "Phone 2 - Value",
               "Address 1 - Label", "Address 1 - Formatted", "Address 1 - Street", "Address 1 - City",
               "Address 1 - PO Box", "Address 1 - Region", "Address 1 - Postal Code", "Address 1 - Country",
               "Address 1 - Extended Address", "Website 1 - Label", "Website 1 - Value"]


def google_row(p, given=None, family=None, labels="* myContacts", phones=None, nick=None):
    r = {h: "" for h in GOOGLE_HEAD}
    r["First Name"] = p["given"] if given is None else given
    r["Last Name"] = p["family"] if family is None else family
    r["Nickname"] = nick or ""
    r["Organization Name"] = p["company"] or ""
    r["Organization Title"] = p["title"] or ""
    if p["bday"]:
        r["Birthday"] = "%04d-%02d-%02d" % p["bday"]
    r["Labels"] = labels
    if p["email"]:
        r["E-mail 1 - Label"], r["E-mail 1 - Value"] = "* Home", p["email"]
    if p["work_email"]:
        r["E-mail 2 - Label"], r["E-mail 2 - Value"] = "Work", p["work_email"]
    ph = phones if phones is not None else [("Mobile", p["mobile"] and intl_uk(p["mobile"]) if p["mobile"] and p["mobile"].startswith("0") else p["mobile"])]
    ph = [x for x in ph if x[1]]
    if p["home"] and phones is None:
        ph.append(("Home", spaced_uk(p["home"]) if p["home"].startswith("0") else p["home"]))
    for i, (lab, val) in enumerate(ph[:2], start=1):
        r["Phone %d - Label" % i], r["Phone %d - Value" % i] = lab, val
    if p["addr"]:
        a = p["addr"]
        r["Address 1 - Label"] = "Home"
        r["Address 1 - Formatted"] = "%s\n%s\n%s\n%s" % (a["street"], a["city"], a["postcode"], a["country"])
        r["Address 1 - Street"], r["Address 1 - City"] = a["street"], a["city"]
        r["Address 1 - Postal Code"], r["Address 1 - Country"] = a["postcode"], a["country"]
    return r


g_rows = []
g_rows.append(google_row(dad, given="Rob", labels="* myContacts ::: Family",
                         phones=[("Mobile", intl_uk(dad["mobile"])), ("Home", spaced_uk(dad["home"]))]))
g_rows.append(google_row(mum, labels="* myContacts ::: Family",
                         phones=[("Mobile", intl_uk(mum["mobile"])), ("Home", spaced_uk(mum["home"]))]))
g_rows.append(google_row(jiri, given="Jiri", family="Novak", labels="* myContacts ::: Family",
                         phones=[("Mobile", "00420 " + jiri["mobile"][4:7] + " " + jiri["mobile"][7:10] + " " + jiri["mobile"][10:])]))
g_rows.append(google_row(weiling, given="Tan", family="Wei Ling", labels="* myContacts ::: Work",
                         phones=[("Work", weiling["mobile"])]))
g_rows.append(google_row(priya, given="Priya", family="S.", labels="* myContacts",
                         phones=[]))
g_rows.append(google_row(ella, labels="* myContacts ::: Uni"))
g_rows.append(google_row(ella, labels="* myContacts ::: Uni"))  # Google keeps exact twins too
g_rows.append(google_row(sam_squad, labels="* myContacts ::: Rugby",
                         phones=[("Mobile", spaced_uk(sam_squad["mobile"]))]))
g_rows.append(google_row(person("Sam", "Patel", mobile=ukmobile(), email="sampatel.design@example.com"),
                         labels="* myContacts ::: Uni"))
g_rows.append(google_row(zuzana, labels="* myContacts ::: Family",
                         phones=[("Mobile", "+421 " + zuzana["mobile"][4:7] + " " + zuzana["mobile"][7:10] + " " + zuzana["mobile"][10:])]))
g_pool = rng.sample(people, 70)
for p in g_pool:
    g_rows.append(google_row(p, labels=rng.choice(["* myContacts", "* myContacts", "* myContacts ::: Uni",
                                                   "* myContacts ::: Rugby", "* myContacts ::: Work"])))
# One address typed in a hurry: example.com spelt exmaple.com.
for r in g_rows[10:]:
    if r["E-mail 1 - Value"].endswith("@example.com"):
        r["E-mail 1 - Value"] = r["E-mail 1 - Value"].replace("@example.com", "@exmaple.com")
        break
rng.shuffle(g_rows)

# ------------------------------------------------ writing

def csv_text(head, rows, sep=","):
    def q(v):
        v = "" if v is None else str(v)
        if any(c in v for c in [sep, '"', "\n", "\r"]) or v != v.strip():
            return '"' + v.replace('"', '""') + '"'
        return v
    lines = [sep.join(q(h) for h in head)]
    for r in rows:
        lines.append(sep.join(q(r[h]) for h in head))
    return "\r\n".join(lines) + "\r\n"


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)


def main():
    write(os.path.join(OUT, "old-android-contacts.vcf"), ("\r\n".join(phone_cards) + "\r\n").encode("utf-8"))
    write(os.path.join(OUT, "outlook-contacts.csv"), csv_text(OUTLOOK_HEAD, outlook_rows).encode("cp1252"))
    write(os.path.join(OUT, "rugby-squad-2026.xlsx"), xlsx_bytes("Squad", squad_sheet))
    write(os.path.join(OUT, "google-contacts.csv"), csv_text(GOOGLE_HEAD, g_rows).encode("utf-8"))
    write(os.path.join(OUT, "template.csv"), (
        "First name,Last name,Mobile,Home phone,Work phone,Email,Company,Job title,Birthday,Notes,Label\r\n"
        "Ada,Example,07700 900001,,,ada@example.com,,,1999-04-01,Met at freshers' fair,Society\r\n").encode("utf-8"))
    make_awkward()
    print("Wrote the samples to", OUT)


# ------------------------------------------------ the awkward ones

def make_awkward():
    # An iPhone export: vCard 3.0 with Apple's item labels, a photo and a birthday with no year.
    a = people[0]
    iphone = "\r\n".join([
        "BEGIN:VCARD", "VERSION:3.0", "PRODID:-//Apple Inc.//iPhone OS 18.1//EN",
        "N:Fairbairn;Morag;;;", "FN:Morag Fairbairn", "ORG:Copperbeech Surveyors;Valuations;",
        "TITLE:Senior Surveyor", "item1.EMAIL;type=INTERNET;type=pref:morag.f@example.org",
        "item1.X-ABLabel:_$!<Other>!$_", "TEL;type=CELL;type=VOICE;type=pref:+44 7700 900917",
        "item2.TEL:01632 960481", "item2.X-ABLabel:Allotment shed",
        "item3.ADR;type=HOME;type=pref:;;12 Ferry Row;Lewes;;BN7 2XX;United Kingdom",
        "item3.X-ABADR:gb", "BDAY;X-APPLE-OMIT-YEAR=1604:1604-07-22",
        "NOTE:Plot 14\\, by the gate.\\nBrings eggs on Saturdays.",
        "X-SOCIALPROFILE;type=x-ln:https://example.org/in/morag",
        "PHOTO;ENCODING=b;TYPE=JPEG:" + base64.b64encode(tiny_png((60, 110, 90))).decode()[:40],
        " " + base64.b64encode(tiny_png((60, 110, 90))).decode()[40:],
        "END:VCARD",
        "BEGIN:VCARD", "VERSION:3.0", "N:%s;%s;;;" % (a["family"], a["given"]),
        "FN:%s %s" % (a["given"], a["family"]),
        "TEL;type=CELL;type=VOICE;type=pref:%s" % intl_uk(a["mobile"]),
        "END:VCARD", ""])
    write(os.path.join(AWK, "iphone-export.vcf"), iphone.encode("utf-8"))

    # Cut short: the phone ran out of space part way through the last card.
    cut = "\r\n".join(phone_cards[:4]) + "\r\nBEGIN:VCARD\r\nVERSION:2.1\r\nN:Greaves;Tamsin;;;\r\nFN:Tamsin Greaves\r\nTEL;CELL:07700 9009"
    write(os.path.join(AWK, "cut-short.vcf"), cut.encode("utf-8"))

    # Outlook for Mac and some older tools write UTF-16 with a byte order mark.
    u16 = "BEGIN:VCARD\r\nVERSION:3.0\r\nN:Ó Súilleabháin;Aoife;;;\r\nFN:Aoife Ó Súilleabháin\r\nTEL;TYPE=CELL:+353 85 555 0142\r\nEMAIL;TYPE=WORK:aoife@example.ie\r\nEND:VCARD\r\n"
    write(os.path.join(AWK, "outlook-mac-utf16.vcf"), b"\xff\xfe" + u16.encode("utf-16-le"))

    # Excel in a European setting saves with semicolons and in Windows-1252.
    semi = ("Surname;First name;Mobile;E-mail;Notes\r\n"
            "Dvořák;Ondřej;603 555 214;ondra@example.cz;\"Kuchař; restaurace U Lípy\"\r\n"
            "Müller;Jürgen;+49 151 5550 1234;j.mueller@example.de;\r\n"
            "Lefebvre;Céline;06 12 34 56 78;celine@example.fr;Voisine\r\n")
    write(os.path.join(AWK, "excel-semicolons.csv"), semi.encode("cp1250", errors="replace"))

    # A list pasted out of a group chat or a notes app.
    pasted = ("Committee 2026/27\n"
              "President - Kemi Adeyemi 07700 900341\n"
              "Treasurer: Callum Ward, 07700900342, callum.ward@example.org\n"
              "Socials   Freya Hunt   +44 7700 900343\n"
              "Kit person (ask Freya)\n"
              "Welfare - Yusuf Ahmed 07700 900 344 / 0113 496 0911\n")
    write(os.path.join(AWK, "committee-pasted.txt"), pasted.encode("utf-8"))

    # Google Takeout puts the contacts inside a zip, inside folders.
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in (("Takeout/archive_browser.html", "<html><body>Takeout</body></html>"),
                           ("Takeout/Contacts/My Contacts/My Contacts.vcf", "\r\n".join(phone_cards[4:9]) + "\r\n")):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 1, 19, 30, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    write(os.path.join(AWK, "takeout.zip"), buf.getvalue())

    # A picture saved with a contacts name, as happens with email attachments.
    write(os.path.join(AWK, "not-really-contacts.vcf"), tiny_png((10, 10, 10)))

    # Thunderbird's address book export.
    ldif = ("dn: cn=Imogen Price,mail=imogen.price@example.com\n"
            "objectclass: top\nobjectclass: person\nobjectclass: organizationalPerson\n"
            "objectclass: inetOrgPerson\nobjectclass: mozillaAbPersonAlpha\n"
            "givenName: Imogen\nsn: Price\ncn: Imogen Price\nmail: imogen.price@example.com\n"
            "mobile: 07700 900512\ntelephoneNumber: 0117 496 0201\n"
            "description:: " + base64.b64encode("Café on Tuesdays,\nbring the forms".encode()).decode() + "\n"
            "modifytimestamp: 0Z\n\n"
            "dn: cn=Aleš Krejčí,mail=ales@example.cz\n"
            "objectclass: top\nobjectclass: person\n"
            "givenName:: " + base64.b64encode("Aleš".encode()).decode() + "\n"
            "sn:: " + base64.b64encode("Krejčí".encode()).decode() + "\n"
            "cn:: " + base64.b64encode("Aleš Krejčí".encode()).decode() + "\n"
            "mail: ales@example.cz\nmobile: +420 777 555 01\n 2\n\n")
    write(os.path.join(AWK, "thunderbird.ldif"), ldif.encode("utf-8"))

    # Empty.
    write(os.path.join(AWK, "empty.csv"), b"")

    # Excel saves a workbook with a password as an older kind of container;
    # this is only the start of one, which is all that is needed to recognise it.
    write(os.path.join(AWK, "password-locked.xlsx"), bytes([0xD0, 0xCF, 0x11, 0xE0, 0xA1, 0xB1, 0x1A, 0xE1]) + bytes(504))

    # A zip sent on inside another zip, as happens when a backup is emailed.
    inner = io.BytesIO()
    with zipfile.ZipFile(inner, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo("contacts/old-phone.vcf", date_time=(2026, 9, 1, 19, 30, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, "\r\n".join(phone_cards[9:12]) + "\r\n")
    outer = io.BytesIO()
    with zipfile.ZipFile(outer, "w", zipfile.ZIP_STORED) as z:
        info = zipfile.ZipInfo("backup-from-email.zip", date_time=(2026, 9, 1, 19, 31, 0))
        z.writestr(info, inner.getvalue())
    write(os.path.join(AWK, "zip-in-a-zip.zip"), outer.getvalue())

    # LinkedIn's connections export starts with a note above the headings, and
    # most people's emails are hidden.
    linked = ('Notes:\r\n"When exporting your connection data, you may notice that some of the email addresses are missing. '
              'You will only see email addresses for connections who have allowed their connections to see or download it."\r\n\r\n'
              'First Name,Last Name,URL,Email Address,Company,Position,Connected On\r\n'
              'Priya,Sharma,https://www.example.com/in/priya-sharma,,Tidewater Analytics,Graduate Analyst,03 Nov 2026\r\n'
              'Kemi,Adeyemi,https://www.example.com/in/kemi-adeyemi,kemi.adeyemi@example.org,"Wexley & Hale","Associate, Strategy",12 Oct 2026\r\n'
              'Tomasz,Nowak,https://www.example.com/in/tomasz-nowak,,Brackenford Council,Policy Officer,28 Sep 2026\r\n')
    write(os.path.join(AWK, "linkedin-connections.csv"), linked.encode("utf-8"))

    # Contacts copied out of a Mac or iCloud with their groups, which arrive as
    # extra cards listing their members.
    icloud = "\r\n".join([
        "BEGIN:VCARD", "VERSION:3.0", "N:Ward;Callum;;;", "FN:Callum Ward", "UID:3F2A1C00-1111-4A4A-9C9C-000000000001",
        "TEL;type=CELL:07700 900342", "END:VCARD",
        "BEGIN:VCARD", "VERSION:3.0", "N:Hunt;Freya;;;", "FN:Freya Hunt", "UID:3F2A1C00-1111-4A4A-9C9C-000000000002",
        "TEL;type=CELL:07700 900343", "CATEGORIES:myContacts", "END:VCARD",
        "BEGIN:VCARD", "VERSION:3.0", "N:Committee 2026;;;;", "FN:Committee 2026", "X-ADDRESSBOOKSERVER-KIND:group",
        "X-ADDRESSBOOKSERVER-MEMBER:urn:uuid:3F2A1C00-1111-4A4A-9C9C-000000000001",
        "X-ADDRESSBOOKSERVER-MEMBER:urn:uuid:3F2A1C00-1111-4A4A-9C9C-000000000002", "END:VCARD",
        "BEGIN:VCARD", "VERSION:3.0", "N:Socials;;;;", "FN:Socials", "X-ADDRESSBOOKSERVER-KIND:group",
        "X-ADDRESSBOOKSERVER-MEMBER:urn:uuid:3f2a1c00-1111-4a4a-9c9c-000000000002", "END:VCARD", ""])
    write(os.path.join(AWK, "icloud-with-groups.vcf"), icloud.encode("utf-8"))

    # A LibreOffice sheet: repeated cells and rows, a number that lost its 0,
    # a date cell and spaces kept as text:s.
    def cell(v, kind="string"):
        if kind == "float":
            return '<table:table-cell office:value-type="float" office:value="%s"><text:p>%s</text:p></table:table-cell>' % (v, v)
        if kind == "date":
            return '<table:table-cell office:value-type="date" office:date-value="%s"><text:p>%s</text:p></table:table-cell>' % (v, v)
        if kind == "empty":
            return '<table:table-cell table:number-columns-repeated="%d"/>' % v
        return '<table:table-cell office:value-type="string"><text:p>%s</text:p></table:table-cell>' % v
    rows = [
        [cell("Society committee 2026/27")],
        [cell(1, "empty")],
        [cell("Role"), cell("Name"), cell("Mobile"), cell("Email"), cell("Birthday")],
        [cell("President"), cell("Kemi Adeyemi"), cell("7700900341", "float"), cell("kemi.adeyemi@example.org"), cell("2004-05-14", "date")],
        [cell("Treasurer"), cell("Callum<text:s/>Ward"), cell("07700 900342"), cell("callum.ward@example.org"), cell(1, "empty")],
        [cell("Welfare"), cell("Yusuf Ahmed"), cell("+44<text:s text:c=\"2\"/>7700 900344"), cell(2, "empty")],
    ]
    body = "".join("<table:table-row>%s%s</table:table-row>" % ("".join(r), '<table:table-cell table:number-columns-repeated="1019"/>') for r in rows)
    body += '<table:table-row table:number-rows-repeated="1048570"><table:table-cell table:number-columns-repeated="1024"/></table:table-row>'
    content = ('<?xml version="1.0" encoding="UTF-8"?>\n<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.3">'
               '<office:body><office:spreadsheet><table:table table:name="Committee">%s</table:table></office:spreadsheet></office:body></office:document-content>' % body)
    manifest = ('<?xml version="1.0" encoding="UTF-8"?>\n<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">'
                '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("mimetype", date_time=(2026, 9, 1, 19, 30, 0))
        info.compress_type = zipfile.ZIP_STORED
        z.writestr(info, "application/vnd.oasis.opendocument.spreadsheet")
        for name, data in (("content.xml", content), ("META-INF/manifest.xml", manifest)):
            info = zipfile.ZipInfo(name, date_time=(2026, 9, 1, 19, 30, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    write(os.path.join(AWK, "libreoffice-committee.ods"), buf.getvalue())


if __name__ == "__main__":
    main()
