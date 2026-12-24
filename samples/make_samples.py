"""Make the invented sample files that ship with Pencilled in.

Everything here is made up: the sweet shop, its staff, the rugby club and its
opponents, the society, the modules and the clients. Run it again and you get
byte-for-byte the same files (the random parts use a fixed seed), so the tests
and the README's worked example always see the same thing.

    python samples/make_samples.py
"""

import io
import os
import random
import zipfile
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
AWK = os.path.join(HERE, "awkward")
RNG = random.Random(2027)
FIXED_TIME = (2027, 1, 1, 12, 0, 0)


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    kwargs = {} if isinstance(data, bytes) else {"encoding": "utf-8", "newline": ""}
    with open(path, mode, **kwargs) as f:
        f.write(data)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def col_name(i):
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def zip_bytes(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)
    return buf.getvalue()


def xlsx(sheets):
    """A small but real Excel writer: shared strings, dates as serial numbers
    with a date format, merged cells. sheets: [(name, rows, merges)] where a
    cell is a str, a number, a date, ('time', minutes) or None."""
    shared, index = [], {}

    def sid(s):
        if s not in index:
            index[s] = len(shared)
            shared.append(s)
        return index[s]

    epoch = date(1899, 12, 30)
    files = []
    sheet_xml = []
    for name, rows, merges in sheets:
        x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for r, row in enumerate(rows):
            x.append('<row r="%d">' % (r + 1))
            for c, v in enumerate(row):
                ref = "%s%d" % (col_name(c), r + 1)
                if v is None or v == "":
                    continue
                if isinstance(v, date):
                    x.append('<c r="%s" s="1"><v>%d</v></c>' % (ref, (v - epoch).days))
                elif isinstance(v, tuple) and v[0] == "time":
                    x.append('<c r="%s" s="2"><v>%s</v></c>' % (ref, repr(v[1] / 1440)))
                elif isinstance(v, (int, float)):
                    x.append('<c r="%s"><v>%s</v></c>' % (ref, v))
                else:
                    x.append('<c r="%s" t="s"><v>%d</v></c>' % (ref, sid(v)))
            x.append("</row>")
        x.append("</sheetData>")
        if merges:
            x.append('<mergeCells count="%d">' % len(merges))
            x.extend('<mergeCell ref="%s"/>' % m for m in merges)
            x.append("</mergeCells>")
        x.append("</worksheet>")
        sheet_xml.append((name, "".join(x)))
    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
          '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
          '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>']
    for i in range(len(sheet_xml)):
        ct.append('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' % (i + 1))
    ct.append("</Types>")
    files.append(("[Content_Types].xml", "".join(ct)))
    files.append(("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'))
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i, (name, _) in enumerate(sheet_xml):
        wb.append('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (esc(name), i + 1, i + 1))
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1))
    n = len(sheet_xml)
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 1))
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>' % (n + 2))
    wb.append("</sheets></workbook>")
    rels.append("</Relationships>")
    files.append(("xl/workbook.xml", "".join(wb)))
    files.append(("xl/_rels/workbook.xml.rels", "".join(rels)))
    files.append(("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><numFmts count="2"><numFmt numFmtId="164" formatCode="ddd d mmm"/><numFmt numFmtId="165" formatCode="hh:mm"/></numFmts><fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>'))
    for i, (name, data) in enumerate(sheet_xml):
        files.append(("xl/worksheets/sheet%d.xml" % (i + 1), data))
    ss = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="%d" uniqueCount="%d">' % (len(shared), len(shared))]
    ss.extend("<si><t xml:space=\"preserve\">%s</t></si>" % esc(s) for s in shared)
    ss.append("</sst>")
    files.append(("xl/sharedStrings.xml", "".join(ss)))
    return zip_bytes(files)


# --- the shop rota ----------------------------------------------------------------
PEOPLE = ["Priya Shah", "Tom Okafor", "Mei Lin Tan", "Callum Reid", "Aisha Begum",
          "Jakub Novak", "Ellie Hart", "Sam Wright", "Ruth Adeyemi"]

FINAL = {
    "Priya Shah":   ["E", "E", "OFF", "M", "L", "E", "OFF"],
    "Tom Okafor":   ["L", "L", "M", "OFF", "E", "L", "10-4"],
    "Mei Lin Tan":  ["M", "OFF", "E", "E", "12-8", "M ", "OFF"],
    "Callum Reid":  ["OFF", "M", "L", "L", "OFF", "7-11, 4-8", "M"],
    "Aisha Begum":  ["H", "H", "H", "H", "H", "OFF", "OFF"],
    "Jakub Novak":  ["E", "M", "9-5", "L*", "L", "OFF", "10-4"],
    "Ellie Hart":   ["OFF", "L", "L", "ST", "M", "L", "OFF"],
    "Sam Wright":   ["OFF", "OFF", "OFF", "OFF", "4-9", "9-5", "10-4"],
    "Ruth Adeyemi": ["8-4", "8-4", "8-4", "ST", "8-4", "OFF", "OFF"],
}

DRAFT = {k: list(v) for k, v in FINAL.items()}
DRAFT["Tom Okafor"][2] = "L"
DRAFT["Mei Lin Tan"][4] = "M"
DRAFT["Callum Reid"][5] = "L"
DRAFT["Jakub Novak"][6] = "OFF"
DRAFT["Sam Wright"][4] = "OFF"
DRAFT["Ellie Hart"][2] = "M"


def rota_rows(plan, title_note):
    monday = date(2027, 1, 4)
    rows = [["Bramblewick Sweets: staff rota"] + [None] * 7,
            ["Week commencing 4 January 2027" + title_note] + [None] * 7,
            [None] * 8,
            ["Name"] + [monday + timedelta(days=i) for i in range(7)]]
    for p in PEOPLE:
        rows.append([p] + plan[p])
    on = []
    for i in range(7):
        on.append(sum(1 for p in PEOPLE if plan[p][i].strip() not in ("OFF", "H")))
    rows.append(["Staff on"] + on)
    rows.append([None] * 8)
    rows.append(["E = Early, 07:00-15:00"] + [None] * 7)
    rows.append(["M = Middle, 10:00-18:00"] + [None] * 7)
    rows.append(["L = Late, 14:00-22:00 (we close at 21:30 on Fri and Sat)"] + [None] * 7)
    rows.append(["H = holiday   OFF = day off   * = opens the shop"] + [None] * 7)
    return rows


def make_rota():
    merges = ["A1:H1", "A2:H2"]
    write(os.path.join(HERE, "rota-w-c-4-jan-2027.xlsx"), xlsx([("Rota", rota_rows(FINAL, ""), merges)]))
    write(os.path.join(HERE, "rota-w-c-4-jan-2027-draft.xlsx"), xlsx([("Rota", rota_rows(DRAFT, " (draft)"), merges)]))


# --- the rugby fixtures, as pasted from a league website ---------------------------
FIXTURES = """Fenwick Vale RFC 2nd XV: fixtures for the second half of the 2026/27 season

JANUARY
Sat 9 Jan     v Hollingbury Hawks II (H)      KO 2.30pm
Sat 16 Jan    v Saltdean Vikings (A)      KO 2pm    meet 12.45 @ Longhill Fields
Sat 23 Jan    Cup round 3 v Ditchling Rovers (A)      KO TBC
Sat 30 Jan    v Portslade Pirates (H)      KO 2.30pm

FEBRUARY
Sat 6 Feb     v Kemptown Wanderers (A)      KO 2pm
Sat 14 Feb    v Hollingbury Hawks II (A)      KO 2.30pm
Sat 20 Feb    No fixture (half term)
Sat 27 Feb    v Saltdean Vikings (H)      KO 2.30pm

MARCH
Sat 6 Mar     v Ditchling Rovers (H)      KO 2.30pm
Sat 13 Mar    v Portslade Pirates (A)      KO 3pm
Sat 20 Mar    v Kemptown Wanderers (H)      KO 2.30pm
Sun 28 Mar    Sevens festival @ Withdean      10am-4pm
Sat 3 Apr     End of season dinner @ the clubhouse      7.30pm
"""


def make_fixtures():
    write(os.path.join(HERE, "fixtures-2nd-xv-pasted.txt"), FIXTURES)


# --- the society's term card -----------------------------------------------------------
def make_term_card():
    rows = [["Date", "Day", "Event", "Start", "End", "Venue", "Lead", "Notes", "Ticket link"]]
    rows.append(["13/01/2027", "Wed", "Welcome back social", "19:00", "22:00", "The Old Boat House, Marine Parade", "Hana", "First drink on us", ""])
    case_days = [date(2027, 1, 12) + timedelta(weeks=i) for i in range(10)]
    for d in case_days:
        if d == date(2027, 2, 16):
            continue  # reading week
        rows.append([d.strftime("%d/%m/%Y"), d.strftime("%a"), "Case practice", "18:30", "20:00", "Room 2B, Jubilee Building", "Marcus", "", ""])
    rows.append(["27/01/2027", "Wed", "Speaker: scaling AI beyond the pilot", "18:00", "19:30", "Lecture Theatre 3", "Freya", "Doors 17:45, questions welcome", "tickets.example/speaker"])
    rows.append(["", "", "", "", "", "", "", "", ""])
    rows.append(["03/02/2027", "Wed", "Mock case interviews", "17:00", "20:00", "Room 2B, Jubilee Building", "Olu", "Sign up for a 30-minute slot", ""])
    rows.append(["10/02/2027", "Wed", "Networking evening", "18:30", "late", "The Old Boat House, Marine Parade", "Hana", "Smart casual", ""])
    rows.append(["20/02/2027", "Sat", "Case competition: heats", "09:00", "17:00", "Jubilee Building", "Olu", "Teams of four", ""])
    rows.append(["03/03/2027", "Thu", "Committee elections", "18:00", "19:00", "Room 2B, Jubilee Building", "Freya", "Bring your membership card", ""])
    rows.append(["10/03/2027", "Wed", "Alumni panel", "TBC", "", "Lecture Theatre 3", "Marcus", "Date fixed, time to follow", ""])
    rows.append(["27/03/2027", "Sat", "24-hour case marathon (charity)", "18:00", "10:00", "Jubilee Building", "Olu", "Overnight, sleeping bags welcome", ""])
    out = io.StringIO()
    import csv
    w = csv.writer(out, lineterminator="\r\n")
    for r in rows:
        w.writerow(r)
    write(os.path.join(HERE, "consulting-society-term-card.csv"), b"\xef\xbb\xbf" + out.getvalue().encode("utf-8"))


# --- a module timetable export ---------------------------------------------------------------
def make_timetable():
    lines = ["Spring term 2027 timetable: Week 1 begins Monday 11 January 2027",
             "Module,Activity,Day,Start,End,Weeks,Room,Staff",
             "BMN204 Marketing Analytics,Lecture,Monday,10:00,11:00,1-11,Arts A1,Dr Rowe",
             "BMN204 Marketing Analytics,Seminar,Thursday,14:00,15:00,2-11,Jubilee 118,Dr Rowe",
             "LAW215 Company Law,Lecture,Tuesday,09:00,11:00,1-5 7-11,Fulton 104,Prof Ilori",
             "LAW215 Company Law,Workshop,Wednesday,13:00,14:00,\"2, 4, 8, 10\",Fulton 202,Ms Grant",
             "BMN230 Operations and Supply Chains,Lecture,Friday,11:00,13:00,1-11,Chichester 1,Dr Varga",
             "BMN230 Operations and Supply Chains,Lab,Friday,14:00,16:00,\"3-5, 8-10\",Shawcross Lab 2,Dr Varga"]
    write(os.path.join(HERE, "module-timetable.csv"), "\r\n".join(lines) + "\r\n")


# --- an Outlook calendar export, for counting hours ------------------------------------------
VTZ = """BEGIN:VTIMEZONE
TZID:GMT Standard Time
BEGIN:STANDARD
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0000
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T010000
TZOFFSETFROM:+0000
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE"""


def fold(line):
    out, cur, n = [], "", 0
    for ch in line:
        k = len(ch.encode("utf-8"))
        if n + k > 75:
            out.append(cur)
            cur, n = " ", 1
        cur += ch
        n += k
    out.append(cur)
    return "\r\n".join(out)


def make_outlook():
    ev = []

    def add(lines):
        ev.append(["BEGIN:VEVENT"] + lines + ["END:VEVENT"])

    add(["UID:040000008200E00074C5B7101A82E0080000000010A5D1B4C2E3DA01000000000000000010000000A1B2C3D4E5F60718293A4B5C6D7E8F90",
         "SUMMARY:Coombe Cycles: weekly check-in", "CATEGORIES:Coombe Cycles",
         "DTSTART;TZID=GMT Standard Time:20270105T100000", "DTEND;TZID=GMT Standard Time:20270105T103000",
         "RRULE:FREQ=WEEKLY;BYDAY=TU;COUNT=12", "EXDATE;TZID=GMT Standard Time:20270216T100000",
         "LOCATION:Microsoft Teams Meeting", "SEQUENCE:2",
         "DESCRIPTION:Weekly progress call. Agenda: stock levels\\, the spring range\\, delivery dates and anything the shop floor has raised since last week. Notes go in the shared folder."])
    add(["UID:040000008200E00074C5B7101A82E0080000000010A5D1B4C2E3DA01000000000000000010000000A1B2C3D4E5F60718293A4B5C6D7E8F90",
         "RECURRENCE-ID;TZID=GMT Standard Time:20270126T100000", "SUMMARY:Coombe Cycles: weekly check-in (moved)",
         "CATEGORIES:Coombe Cycles", "DTSTART;TZID=GMT Standard Time:20270128T150000", "DTEND;TZID=GMT Standard Time:20270128T160000",
         "LOCATION:Coombe Cycles\\, Station Road", "SEQUENCE:3"])
    workshops = [(date(2027, 1, 7), 9, 30, 180), (date(2027, 1, 21), 13, 0, 150), (date(2027, 2, 4), 9, 30, 210), (date(2027, 2, 25), 10, 0, 120)]
    for i, (d, h, m, mins) in enumerate(workshops):
        end = h * 60 + m + mins
        add(["UID:fernside-%d@example.invalid" % i, "SUMMARY:Fernside Café: menu costing workshop", "CATEGORIES:Fernside Café",
             "DTSTART;TZID=GMT Standard Time:%s" % (d.strftime("%Y%m%d") + "T%02d%02d00" % (h, m)),
             "DTEND;TZID=GMT Standard Time:%s" % (d.strftime("%Y%m%d") + "T%02d%02d00" % divmod(end, 60)),
             "LOCATION:Fernside Café\\, 12 Mill Lane"])
    # internal time, in UTC, with a duration instead of an end
    d0 = date(2027, 1, 4)
    for wk in range(8):
        d = d0 + timedelta(weeks=wk)
        mins = RNG.choice([45, 60, 60, 90])
        add(["UID:admin-%d@example.invalid" % wk, "SUMMARY:Invoicing and admin", "CATEGORIES:Internal",
             "DTSTART:%sT160000Z" % d.strftime("%Y%m%d"), "DURATION:PT%dM" % mins])
    add(["UID:proposal@example.invalid", "SUMMARY:RE: Proposal review with Coombe Cycles", "CATEGORIES:Coombe Cycles",
         "DTSTART;TZID=GMT Standard Time:20270211T140000", "DTEND;TZID=GMT Standard Time:20270211T153000"])
    add(["UID:cancelled@example.invalid", "SUMMARY:Fernside Café: supplier visit", "STATUS:CANCELLED", "CATEGORIES:Fernside Café",
         "DTSTART;TZID=GMT Standard Time:20270218T110000", "DTEND;TZID=GMT Standard Time:20270218T123000"])
    add(["UID:allday@example.invalid", "SUMMARY:Out of office", "X-MICROSOFT-CDO-ALLDAYEVENT:TRUE",
         "DTSTART;TZID=GMT Standard Time:20270215T000000", "DTEND;TZID=GMT Standard Time:20270217T000000", "TRANSP:TRANSPARENT"])
    lines = ["BEGIN:VCALENDAR", "PRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN", "VERSION:2.0", "METHOD:PUBLISH",
             "X-WR-CALNAME:Work calendar"] + VTZ.split("\n")
    for e in ev:
        lines.extend(e)
    lines.append("END:VCALENDAR")
    text = "\r\n".join(fold(l) for l in lines) + "\r\n"
    write(os.path.join(HERE, "outlook-calendar-export.ics"), text.encode("utf-8"))


# --- awkward files --------------------------------------------------------------------------------
def make_awkward():
    # a rota pasted out of an email: days down the side, people across, weekday names only
    rota = ["Rota for w/c 11/01/27 - shout if you can't do yours!", "",
            "\t".join(["Day", "Priya", "Tom", "Mei Lin", "Callum", "Ellie"]),
            "\t".join(["Mon", "7am-3pm", "2-10", "off", "10-6", "off"]),
            "\t".join(["Tue", "7am-3pm", "off", "10-6", "2-10", "10-6"]),
            "\t".join(["Wed", "off", "7am-3pm", "2-10", "off", "10-6"]),
            "\t".join(["Thu", "2-10", "7am-3pm", "off", "10-6", "2-10"]),
            "\t".join(["Fri", "2-10", "off", "7am-3pm", "2-10", "10-6"]),
            "\t".join(["Sat", "7am-3pm", "10-6", "2-10", "off", "7am-3pm"]),
            "\t".join(["Sun", "off", "10-4", "off", "10-4", "off"])]
    write(os.path.join(AWK, "rota-pasted-from-email.txt"), "\n".join(rota) + "\n")

    # fixtures saved from a league website: a date-and-time column, rowspans, a postponed game
    html = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Fixtures | Sussex Junior Rugby (sample)</title>
<script>window.tracking = true;</script></head><body><nav>Home | Fixtures | Results</nav>
<table class="fixtures"><caption>Fenwick Vale Colts: spring fixtures</caption>
<thead><tr><th>Date / Time</th><th>Competition</th><th>Opponents</th><th>H/A</th><th>Venue</th></tr></thead>
<tbody>
<tr><td>Sun 10 January 2027 10:30</td><td rowspan="2">Colts League</td><td>Hollingbury Hawks</td><td>H</td><td>Fenwick Vale, Pitch 2</td></tr>
<tr><td>Sun 17 January 2027 11:00</td><td>Saltdean Vikings</td><td>A</td><td>Longhill Fields</td></tr>
<tr><td>Sun 24 January 2027 10:30</td><td>Cup</td><td>Ditchling Rovers</td><td>H</td><td>Fenwick Vale, Pitch 2</td></tr>
<tr><td>Sun 31 January 2027 TBC</td><td>Colts League</td><td>Portslade Pirates (P-P, new date to follow)</td><td>A</td><td>Mile Oak</td></tr>
<tr><td colspan="5">February</td></tr>
<tr><td>Sun 7 February 2027 10:30</td><td>Colts League</td><td>Kemptown Wanderers</td><td>H</td><td>Fenwick Vale, Pitch 2</td></tr>
</tbody></table><footer>&copy; 2027 an invented league website</footer></body></html>"""
    write(os.path.join(AWK, "fixtures-saved-web-page.html"), html)

    # a term card saved by a European copy of Excel: semicolons, dd.mm.yyyy and Windows-1252
    tc = ["Date;Event;Time;Where;Cost",
          "14.01.2027;Café quiz night;19:30-21:30;Students' Union bar;£3",
          "21.01.2027;Ceilidh;20:00-23:00;Old Market;£8",
          "28.01.2027;Crêpe social;18:00-20:00;Room 2B;free",
          "04.02.2027;Pub golf;19:00-late;Meet at the clock tower;£5"]
    write(os.path.join(AWK, "term-card-windows-excel.csv"), ("\r\n".join(tc) + "\r\n").encode("cp1252"))

    # an old phone's vCalendar 1.0 export with quoted-printable text and a vCalendar repeat rule
    vcs = ["BEGIN:VCALENDAR", "VERSION:1.0", "BEGIN:VEVENT",
           "SUMMARY;ENCODING=QUOTED-PRINTABLE;CHARSET=UTF-8:Dentist =E2=80=93 check-up",
           "DTSTART:20270119T091500Z", "DTEND:20270119T094500Z", "END:VEVENT",
           "BEGIN:VEVENT", "SUMMARY:Five-a-side", "DTSTART:20270105T190000Z", "DTEND:20270105T200000Z",
           "RRULE:W1 TU #4", "LOCATION;ENCODING=QUOTED-PRINTABLE:Goldstone Sports Centre, court =",
           "3", "END:VEVENT", "END:VCALENDAR"]
    write(os.path.join(AWK, "old-phone-export.vcs"), "\r\n".join(vcs) + "\r\n")

    # a timetable grid: times down the side, weekdays across, a two-hour lab merged over two rows
    times = ["09:00", "10:00", "11:00", "12:00", "13:00", "14:00", "15:00"]
    grid = [["Spring 2027. Week 1 begins 11 January 2027", "", "", "", "", ""],
            ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]]
    cells = {("10:00", "Monday"): "Marketing Analytics lecture (Arts A1)",
             ("09:00", "Tuesday"): "Company Law lecture",
             ("10:00", "Tuesday"): "Company Law lecture",
             ("13:00", "Wednesday"): "Company Law workshop (weeks 2, 4, 8, 10)",
             ("14:00", "Thursday"): "Marketing Analytics seminar",
             ("11:00", "Friday"): "Operations lecture",
             ("14:00", "Friday"): "Operations lab (weeks 3-5, 8-10)"}
    days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]
    for t in times:
        grid.append([t] + [cells.get((t, d), "") for d in days])
    write(os.path.join(AWK, "timetable-grid.ods"), ods("Timetable", grid, times, days))

    write(os.path.join(AWK, "not-a-schedule.csv"), "Item,Price,Stock\r\nSherbet lemons (100g),1.20,40\r\nFudge (bar),2.50,18\r\nRhubarb and custard (100g),1.20,35\r\n")

    week = ["Name,Mon,Tue,Wed,Thu,Fri,Sat,Sun",
            "Priya,E,E,OFF,M,L,E,OFF",
            "Tom,L,L,M,OFF,E,L,OFF",
            "Mei Lin,M,OFF,E,E,M,M,OFF",
            "",
            "E = 07:00-15:00, M = 10:00-18:00, L = 14:00-22:00"]
    write(os.path.join(AWK, "rota-no-dates.csv"), "\r\n".join(week) + "\r\n")


def ods(name, grid, times, days):
    """A small OpenDocument spreadsheet with the Friday lab merged over two rows."""
    def cell(v, span=1):
        if v == "":
            return "<table:table-cell/>"
        attrs = ' table:number-rows-spanned="%d"' % span if span > 1 else ""
        return '<table:table-cell office:value-type="string"%s><text:p>%s</text:p></table:table-cell>' % (attrs, esc(v))
    rows_xml = []
    covered = set()
    for r, row in enumerate(grid):
        cells_xml = []
        for c, v in enumerate(row):
            if (r, c) in covered:
                cells_xml.append("<table:covered-table-cell/>")
                continue
            span = 1
            if r >= 2 and c >= 1:
                t = times[r - 2]
                d = days[c - 1]
                if (t, d) == ("14:00", "Friday"):
                    span = 2
                    covered.add((r + 1, c))
            cells_xml.append(cell(v, span))
        rows_xml.append("<table:table-row>%s</table:table-row>" % "".join(cells_xml))
    content = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
               'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.2">'
               '<office:body><office:spreadsheet><table:table table:name="%s">%s</table:table></office:spreadsheet></office:body></office:document-content>'
               % (esc(name), "".join(rows_xml)))
    manifest = ('<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.2">'
                '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>'
                '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo("mimetype", FIXED_TIME)
        info.compress_type = zipfile.ZIP_STORED
        z.writestr(info, "application/vnd.oasis.opendocument.spreadsheet")
        for n, d in (("content.xml", content), ("META-INF/manifest.xml", manifest)):
            info = zipfile.ZipInfo(n, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, d)
    return buf.getvalue()


# --- a volunteer rota typed into Word ----------------------------------------------------------
def docx(paragraphs_before, table, paragraphs_after):
    """A small Word document: paragraphs, one table (with a date cell merged down over its
    slots, as people do in Word), more paragraphs."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def para(text, bold=False):
        rpr = "<w:rPr><w:b/></w:rPr>" if bold else ""
        return '<w:p><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (rpr, esc(text))

    rows_xml = []
    for r, row in enumerate(table):
        cells = []
        for v in row:
            pr = ""
            text = v
            if isinstance(v, tuple):
                kind, text = v
                pr = '<w:tcPr><w:vMerge w:val="restart"/></w:tcPr>' if kind == "restart" else '<w:tcPr><w:vMerge/></w:tcPr>'
            cells.append("<w:tc>%s%s</w:tc>" % (pr, para(text, bold=(r == 0))))
        rows_xml.append("<w:tr>%s</w:tr>" % "".join(cells))
    body = "".join(para(t, bold=(i == 0)) for i, t in enumerate(paragraphs_before))
    body += "<w:tbl><w:tblPr><w:tblStyle w:val=\"TableGrid\"/></w:tblPr>%s</w:tbl>" % "".join(rows_xml)
    body += "".join(para(t) for t in paragraphs_after)
    doc = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s<w:sectPr/></w:body></w:document>' % (W, body)
    files = [("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'),
             ("_rels/.rels", '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'),
             ("word/document.xml", doc)]
    return zip_bytes(files)


def make_word_rota():
    table = [["Date", "Time", "Who", "Where"],
             [("restart", "Sat 6 March 2027"), "09:30-12:00", "Hana, Olu", "Stall A, main hall"],
             [("cont", ""), "12:00-14:30", "Marcus & Freya", "Stall A, main hall"],
             [("cont", ""), "14:30-17:00", "Priya", "Stall A, main hall"],
             [("restart", "Sun 7 March 2027"), "10:00-13:00", "Olu and Marcus", "Campus tours, meet at reception"],
             [("cont", ""), "13:00-16:00", "Hana, Freya, Priya", "Campus tours, meet at reception"]]
    before = ["Open day volunteers: Consulting Society stall", "Thank you for helping! Please arrive ten minutes early."]
    after = ["Swaps: tell Hana by Thursday.", "Lunch is provided on both days."]
    write(os.path.join(HERE, "open-day-volunteers.docx"), docx(before, table, after))


def main():
    make_rota()
    make_word_rota()
    make_fixtures()
    make_term_card()
    make_timetable()
    make_outlook()
    make_awkward()
    print("Sample files written to", HERE)


if __name__ == "__main__":
    main()
