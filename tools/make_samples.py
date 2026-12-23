"""Make the sample files in samples/ from a fixed seed.

Everything here is invented: the society, the competition, the sponsors and
every person. Run it again and you get byte-for-byte the same files.

    python3 tools/make_samples.py

Standard library only. The Word files are written as raw Office Open XML and
the PDFs as raw PDF objects, so the samples have the same awkward details real
files have: fields split across several runs, Word's own merge fields, a data
source left in the settings, a cut-short download and so on.
"""

import io
import os
import random
import zipfile
from xml.sax.saxutils import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "samples")
AWK = os.path.join(OUT, "awkward")
MORE = os.path.join(OUT, "more")
SEED = 20261223

# ---------------------------------------------------------------- people

TEAMS = [
    ("Ledger Lines", "Final", "Winners"),
    ("Margin Call", "Final", "Runners-up"),
    ("Blue Ocean", "Semi-final", ""),
    ("Fourth Quartile", "Semi-final", ""),
    ("Hypothesis Tree", "First round", ""),
    ("Pareto Pals", "First round", ""),
    ("Sunk Cost", "First round", ""),
    ("The Synergists", "First round", ""),
    ("Base Case", "First round", ""),
    ("Long Tail", "First round", ""),
]

# (full name as typed, certificate name if different, university, year)
PEOPLE = [
    ("Priya Raman", "", "Fernhill", "Third year"),
    ("Tereza Dvořáková", "", "Fernhill", "Second year"),
    ("MARCUS ADEYEMI", "", "Fernhill", "Third year"),
    ("Hannah  Price ", "", "Fernhill", "First year"),
    ("Siobhán O'Neill", "", "Fernhill", "Postgraduate"),
    ("callum mcallister", "", "Fernhill", "Second year"),
    ("Kit Lam", "Christopher Lam", "Fernhill", "Third year"),
    ("Łukasz Wiśniewski", "", "Fernhill", "Postgraduate"),
    ("Zoë Castellanos", "", "Fernhill", "First year"),
    ("Oliver Grant", "", "Fernhill", "Second year"),
    ("Amara Okafor", "", "Fernhill", "Third year"),
    ("Anastasia Konstantinopoulou-Whitfield", "", "Fernhill", "Second year"),
    ("Mateo Núñez", "", "Fernhill", "First year"),
    ("lucy fenwick", "", "Fernhill", "First year"),
    ("Arjun Mehta", "", "Fernhill", "Third year"),
    ("Grace Whitlock", "", "Fernhill", "Second year"),
    ("Dev Chaudhry", "", "Fernhill", "Postgraduate"),
    ("Isla MacLeod", "", "Fernhill", "First year"),
    ("Femi Adebayo", "", "Fernhill", "Second year"),
    ("Rosa Lindgren", "", "Fernhill", "Third year"),
    ("Noah Feldman", "", "Fernhill", "First year"),
    ("Yasmin El-Amin", "", "Fernhill", "Second year"),
    ("Jakub Novák", "", "Fernhill", "Postgraduate"),
    ("Chloe Barrington", "", "Fernhill", "Third year"),
    ("Sam Okoro", "Samuel Okoro", "Fernhill", "First year"),
    ("Beatrice Holm", "", "Fernhill", "Second year"),
    ("Ethan Clarke", "", "Fernhill", "Third year"),
    ("Mei Lin Tan", "", "Fernhill", "Postgraduate"),
    ("Rhys ap Gwilym", "", "Fernhill", "First year"),
    ("Leah Goldberg", "", "Fernhill", "Second year"),
    ("Tom Ashby", "", "Fernhill", "Third year"),
    ("Nadia Rahman", "", "Fernhill", "First year"),
    ("Felix Hartmann", "", "Fernhill", "Second year"),
    ("Ines Ferreira", "", "Fernhill", "Postgraduate"),
    ("George Mensah", "", "Fernhill", "Third year"),
    ("Ella Sørensen", "", "Fernhill", "First year"),
    ("Kieran Doyle", "", "Fernhill", "Second year"),
    ("Aisha Siddiqui", "", "Fernhill", "Third year"),
    ("Will Chen", "", "Fernhill", "First year"),
    ("Martina Kováčová", "", "Fernhill", "Second year"),
]

COMMENTS_GOOD = [
    "A clear recommendation backed by numbers the panel could follow.",
    "Strong structure and a confident close under questioning.",
    "Excellent use of the market data; the pricing slide was the best we saw.",
    "Calm, well timed and genuinely persuasive on the risks.",
]
COMMENTS_MID = [
    "Good analysis; the recommendation came a little late in the talk.",
    "Sound numbers, but the slides tried to say too much at once.",
    "A promising structure; push the so-what higher up next time.",
    "Strong teamwork; spend more time on the implementation plan.",
    "Thoughtful answers in the questions; tighten the opening minute.",
]


def ascii_fold(text):
    import unicodedata
    text = text.replace("Ł", "L").replace("ł", "l").replace("ø", "o").replace("æ", "ae")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def email_for(name):
    parts = ascii_fold(" ".join(name.split())).lower().replace("'", "").split(" ")
    return f"{parts[0]}.{parts[-1].replace('-', '')}@students.fernhill.example"


def signups():
    rng = random.Random(SEED)
    rows = []
    t = 9 * 60 + 15
    for i, (name, cert, uni, year) in enumerate(PEOPLE):
        team, rnd, result = TEAMS[i // 4]
        if rnd == "First round":
            score = rng.randint(52, 71)
            comment = rng.choice(COMMENTS_MID)
        elif rnd == "Semi-final":
            score = rng.randint(70, 79)
            comment = rng.choice(COMMENTS_MID + COMMENTS_GOOD)
        else:
            score = rng.randint(80, 92)
            comment = rng.choice(COMMENTS_GOOD)
        t += rng.randint(9, 140)
        day = 3 + t // 1440
        hh, mm = (t % 1440) // 60, t % 60
        stamp = f"{day:02d}/11/2026 {hh:02d}:{mm:02d}:{rng.randint(0, 59):02d}"
        email = email_for(name)
        if name == "Amara Okafor":
            email = ""          # a walk-in, added by hand on the day
            stamp = ""
        diet = rng.choice(["", "", "", "Vegetarian", "Vegan", "No nuts", "Halal"])
        rows.append([stamp, email, name, cert, uni + " University", team, year, diet,
                     rnd, result, str(score), comment])
    # Oliver Grant filled the form twice: his first answer named the team
    # wrongly, and a later one (the last row) put it right.
    first = next(r for r in rows if r[2] == "Oliver Grant")
    later = list(first)
    later[0] = "09/11/2026 21:17:02"
    first[5] = "The Blue Ocean"
    rows.append(later)
    # Whoever set up the form tested it first.
    rows.insert(0, ["02/11/2026 22:41:10", "test@fernhill.example", "Test Test", "", "Test",
                    "test", "", "", "", "", "", ""])
    header = ["Timestamp", "Email address", "Full name",
              "Name for your certificate (if different)", "University", "Team name",
              "Year of study", "Dietary requirements", "Round reached", "Result", "Score",
              "Judges' comment"]
    return header, rows


def csv_text(header, rows, sep=","):
    def cell(v):
        v = str(v)
        if any(c in v for c in (sep, '"', "\n", "\r")):
            return '"' + v.replace('"', '""') + '"'
        return v
    lines = [sep.join(cell(c) for c in header)]
    lines += [sep.join(cell(c) for c in r) for r in rows]
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- zip helper

def write_zip(path, files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files:
            info = zipfile.ZipInfo(name, date_time=(2026, 11, 20, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data.encode("utf-8") if isinstance(data, str) else data)
    with open(path, "wb") as f:
        f.write(buf.getvalue())
    return buf.getvalue()


# ---------------------------------------------------------------- Word helpers

W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')


def rpr(bold=False, size=None, colour=None, italic=False, font=None):
    out = ""
    if font:
        out += f'<w:rFonts w:ascii="{font}" w:hAnsi="{font}" w:cs="{font}"/>'
    if bold:
        out += "<w:b/>"
    if italic:
        out += "<w:i/>"
    if colour:
        out += f'<w:color w:val="{colour}"/>'
    if size:
        out += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
    return f"<w:rPr>{out}</w:rPr>" if out else ""


def run(text, **kw):
    sp = ' xml:space="preserve"' if text != text.strip() or "  " in text else ""
    import zlib
    return f'<w:r w:rsidR="00A1{zlib.crc32(text.encode()) % 9999:04d}">{rpr(**kw)}<w:t{sp}>{escape(text)}</w:t></w:r>'


def para(*runs, style=None, align=None, after=None, before=None, keep=False):
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if keep:
        ppr += "<w:keepNext/>"
    if after is not None or before is not None:
        ppr += f'<w:spacing w:before="{before or 0}" w:after="{after if after is not None else 160}"/>'
    if align:
        ppr += f'<w:jc w:val="{align}"/>'
    return f'<w:p>{"<w:pPr>" + ppr + "</w:pPr>" if ppr else ""}{"".join(runs)}</w:p>'


def complex_field(instr_parts, result, **kw):
    """A Word field written the long way: begin, instruction runs, separate,
    a result run and end. instr_parts may hold nested field XML."""
    out = f'<w:r>{rpr(**kw)}<w:fldChar w:fldCharType="begin"/></w:r>'
    for part in instr_parts:
        if part.startswith("<w:r"):
            out += part
        else:
            out += f'<w:r>{rpr(**kw)}<w:instrText xml:space="preserve">{escape(part)}</w:instrText></w:r>'
    out += f'<w:r>{rpr(**kw)}<w:fldChar w:fldCharType="separate"/></w:r>'
    out += f'<w:r>{rpr(**kw)}<w:t xml:space="preserve">{escape(result)}</w:t></w:r>'
    out += f'<w:r>{rpr(**kw)}<w:fldChar w:fldCharType="end"/></w:r>'
    return out


def simple_field(instr, result, **kw):
    return (f'<w:fldSimple w:instr="{escape(instr, {chr(34): "&quot;"})}">'
            f'<w:r>{rpr(**kw)}<w:t>{escape(result)}</w:t></w:r></w:fldSimple>')


STYLES = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles {W_NS}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial" w:cs="Arial" w:eastAsia="Arial"/><w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="120"/><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1B3A6B"/><w:sz w:val="32"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Header"><w:name w:val="header"/><w:basedOn w:val="Normal"/><w:pPr><w:tabs><w:tab w:val="right" w:pos="9026"/></w:tabs><w:spacing w:after="0"/></w:pPr><w:rPr><w:sz w:val="18"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Footer"><w:name w:val="footer"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="0"/></w:pPr><w:rPr><w:color w:val="666666"/><w:sz w:val="16"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>
</w:styles>"""


def docx(path, body, settings_extra="", header=None, footer=None, title="Letter",
         sect=None, settings_rels=None):
    parts_rels = []
    sect_refs = ""
    files = []
    if header:
        files.append(("word/header1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr {W_NS}>{header}</w:hdr>'))
        parts_rels.append('<Relationship Id="rIdH1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>')
        sect_refs += '<w:headerReference w:type="default" r:id="rIdH1"/>'
    if footer:
        files.append(("word/footer1.xml", f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:ftr {W_NS}>{footer}</w:ftr>'))
        parts_rels.append('<Relationship Id="rIdF1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>')
        sect_refs += '<w:footerReference w:type="default" r:id="rIdF1"/>'
    sect = sect or ('<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" '
                    'w:bottom="1440" w:left="1440" w:header="708" w:footer="708" w:gutter="0"/>')
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                f'<w:document {W_NS}><w:body>{body}<w:sectPr>{sect_refs}{sect}</w:sectPr></w:body></w:document>')
    overrides = "".join(
        f'<Override PartName="/word/{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.{t}+xml"/>'
        for n, t in (("header1", "header"), ("footer1", "footer")) if any(f[0] == f"word/{n}.xml" for f in files))
    content_types = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>{overrides}<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/><Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/></Relationships>"""
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
                '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>'
                + "".join(parts_rels) + "</Relationships>")
    settings = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:settings {W_NS}>'
                f'<w:zoom w:percent="100"/>{settings_extra}<w:defaultTabStop w:val="720"/>'
                '<w:characterSpacingControl w:val="doNotCompress"/><w:compat><w:compatSetting w:name="compatibilityMode" '
                'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>')
    core = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(title)}</dc:title><dc:creator>Fernhill Consulting Society</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">2026-11-20T09:00:00Z</dcterms:created></cp:coreProperties>"""
    app = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>Microsoft Office Word</Application></Properties>"""
    all_files = [("[Content_Types].xml", content_types), ("_rels/.rels", rels),
                 ("word/document.xml", document), ("word/styles.xml", STYLES),
                 ("word/settings.xml", settings), ("word/_rels/document.xml.rels", doc_rels)]
    if settings_rels:
        all_files.append(("word/_rels/settings.xml.rels", settings_rels))
    all_files += files + [("docProps/core.xml", core), ("docProps/app.xml", app)]
    return write_zip(path, all_files)


def results_letter(path):
    blue = "1B3A6B"
    header = para(run("Fernhill Consulting Society", bold=True, colour=blue),
                  run("\tWinter Case Cup 2026 · team "), run("{{Team", italic=True),
                  run(" name}}", italic=True), style="Header")
    footer = para(run("Fernhill Consulting Society, Students’ Union Building, Fernhill. "
                      "Reply to cases@fernhill.example"), style="Footer")
    body = ""
    body += para(complex_field([' DATE \\@ "d MMMM yyyy" '], "6 December 2026"), after=360)
    # «First name» typed with guillemets, split over three runs the way Word saves it
    body += para(run("Dear "), run("«First"), run(" name"), run("»,"))
    body += para(run("Thank you for competing in the Winter Case Cup with "),
                 run("{{Team name}}", bold=True), run(". Your team’s score in the "),
                 run("{{Round reached:lower}}"), run(" was "),
                 complex_field([" MERGEFIELD Score "], "«Score»"), run(" out of 100."))
    nested = complex_field([" MERGEFIELD Result "], "«Result»")
    body += para(complex_field([" IF ", nested, ' = "Winners" "Congratulations: your team won the cup, '
                                'and your names go on the board in the society room." "" '], ""))
    body += para(run("The judges’ comment on your presentation was: “"),
                 simple_field(" MERGEFIELD \"Judges' comment\" ", "«Judges' comment»"), run("”"))
    body += para(run("Your certificate is attached. If the name on it is wrong, reply to this "
                     "letter and we will send a corrected one."))
    body += para(run("Applications for the spring case competition open in January. We hope to "
                     "see you there."))
    body += para(run("Yours sincerely,"), before=240)
    body += para(run("Ada Lindqvist", bold=True), after=0)
    body += para(run("President, Fernhill Consulting Society"))
    return docx(path, body, header=header, footer=footer, title="Winter Case Cup results letter")


def wizard_letter(path):
    """A sponsor thank-you letter as Word's mail merge wizard leaves it: an
    address block, a greeting line, a formatted amount, and the data source
    still named in the settings."""
    def mf(name, shown, instr=None):
        return complex_field([instr or f" MERGEFIELD {name} "], shown)
    body = ""
    body += para(run("Fernhill Consulting Society", bold=True, colour="1B3A6B", size=28), after=0)
    body += para(run("Students’ Union Building, Fernhill"), after=480)
    body += para(complex_field([' ADDRESSBLOCK \\f "<<_TITLE0_ >><<_FIRST0_>><< _LAST0_>>\n<<_COMPANY_\n>><<_STREET1_\n>><<_STREET2_\n>><<_CITY_>><<\n_STATE_>><<\n_POSTAL_>><<\n_COUNTRY_>>" \\l 2057 \\c 2 \\e "United Kingdom" \\d '], "«AddressBlock»"), after=360)
    body += para(complex_field([" DATE \\@ \"d MMMM yyyy\" "], "1 December 2026"), after=360)
    body += para(complex_field([' GREETINGLINE \\f "<<_BEFORE_ Dear >><<_TITLE0_>><< _LAST0_>><< _AFTER_ ,>>" \\l 2057 \\e "Dear Sir or Madam," '], "«GreetingLine»"))
    body += para(run("Thank you for supporting the Winter Case Cup. Your gift of "),
                 mf("Amount", "«Amount»", ' MERGEFIELD Amount \\# "£#,##0" '),
                 run(", pledged on "), mf("Pledged_on", "«Pledged_on»", ' MERGEFIELD Pledged_on \\@ "d MMMM" '),
                 run(", paid for the venue and the prizes, and "),
                 mf("Organisation", "«Organisation»", ' MERGEFIELD Organisation \\b "everyone at " '),
                 run(" was thanked at the final."))
    body += para(run("We would be delighted to welcome you as a judge in the spring."))
    body += para(run("Yours sincerely,"), before=240)
    body += para(run("Jonah Petrakis", bold=True), after=0)
    body += para(run("Treasurer"))
    settings = ('<w:mailMerge><w:mainDocumentType w:val="formLetters"/><w:linkToQuery/>'
                '<w:dataType w:val="native"/><w:connectString w:val="Provider=Microsoft.ACE.OLEDB.12.0;'
                'User ID=Admin;Data Source=C:\\Users\\Treasurer\\Documents\\Sponsors 2026.xlsx;Mode=Read"/>'
                '<w:query w:val="SELECT * FROM `Sponsors$`"/><w:dataSource r:id="rId1"/>'
                '<w:viewMergedData/><w:odso/></w:mailMerge>')
    settings_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                     '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                     '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/mailMergeSource" '
                     'Target="file:///C:\\Users\\Treasurer\\Documents\\Sponsors%202026.xlsx" TargetMode="External"/></Relationships>')
    return docx(path, body, settings_extra=settings, settings_rels=settings_rels,
                title="Sponsor thank-you")


def label_sheet(path):
    """14 address labels a sheet (2 across, 7 down, 99.1 x 38.1 mm), each cell
    after the first starting with Word's Next Record field."""
    def cell(first):
        inner = ""
        if not first:
            inner += complex_field([" NEXT "], "«Next Record»")
        inner += complex_field([" MERGEFIELD Title "], "«Title»") + run(" ")
        inner += complex_field([" MERGEFIELD First_name "], "«First_name»") + run(" ")
        inner += complex_field([" MERGEFIELD Surname "], "«Surname»")
        lines = [para(inner, after=0)]
        for f in ("Organisation", "Address_1", "Address_2", "Town", "Postcode"):
            lines.append(para(complex_field([f" MERGEFIELD {f} "], f"«{f}»"), after=0))
        return (f'<w:tc><w:tcPr><w:tcW w:w="5617" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>'
                f'{"".join(lines)}</w:tc>')
    rows = ""
    for r in range(7):
        rows += ('<w:tr><w:trPr><w:trHeight w:val="2160" w:hRule="exact"/></w:trPr>'
                 + cell(r == 0) + '<w:tc><w:tcPr><w:tcW w:w="170" w:type="dxa"/></w:tcPr><w:p/></w:tc>'
                 + cell(False) + "</w:tr>")
    table = ('<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/><w:tblLayout w:type="fixed"/>'
             '<w:tblCellMar><w:left w:w="170" w:type="dxa"/><w:right w:w="170" w:type="dxa"/></w:tblCellMar>'
             '</w:tblPr><w:tblGrid><w:gridCol w:w="5617"/><w:gridCol w:w="170"/><w:gridCol w:w="5617"/></w:tblGrid>'
             + rows + "</w:tbl>")
    sect = ('<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="862" w:right="261" w:bottom="0" '
            'w:left="261" w:header="0" w:footer="0" w:gutter="0"/>')
    settings = '<w:mailMerge><w:mainDocumentType w:val="mailingLabels"/><w:dataType w:val="native"/></w:mailMerge>'
    return docx(path, table + para(""), settings_extra=settings, sect=sect, title="Envelope labels")


# ---------------------------------------------------------------- PDF helpers

class Pdf:
    def __init__(self):
        self.objects = []

    def add(self, body):
        self.objects.append(body)
        return len(self.objects)

    def write(self, root):
        out = io.BytesIO()
        out.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for i, body in enumerate(self.objects, 1):
            offsets.append(out.tell())
            data = body if isinstance(body, bytes) else body.encode("latin-1")
            out.write(f"{i} 0 obj\n".encode() + data + b"\nendobj\n")
        xref = out.tell()
        out.write(f"xref\n0 {len(self.objects) + 1}\n0000000000 65535 f \n".encode())
        for off in offsets:
            out.write(f"{off:010d} 00000 n \n".encode())
        out.write(f"trailer\n<< /Size {len(self.objects) + 1} /Root {root} 0 R "
                  f"/Info << /Title (Certificate of participation) /Producer (make_samples.py) >> >>\n"
                  f"startxref\n{xref}\n%%EOF\n".encode())
        return out.getvalue()


def pdf_text(s):
    return "(" + s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def stream(content):
    data = content.encode("latin-1")
    return f"<< /Length {len(data)} >>\nstream\n".encode() + data + b"\nendstream"


def certificate(path, with_fields=False):
    W, H = 841.89, 595.28
    ink = "0.106 0.227 0.420"
    c = []
    c.append(f"0.93 0.95 0.98 rg 0 0 {W} {H} re f")
    c.append(f"{ink} RG 3 w 28 28 {W - 56} {H - 56} re S")
    c.append(f"{ink} RG 0.8 w 38 38 {W - 76} {H - 76} re S")
    # a band of short diagonal rules along the top, like a ribbon
    for i in range(0, int(W - 120), 9):
        c.append(f"{ink} RG 0.6 w {60 + i} {H - 70} m {66 + i} {H - 62} l S")

    def text(x, y, size, s, font="F1", centre=True, colour=ink):
        width_guess = 0.5 * size * len(s)
        if centre:
            x = W / 2 - width_guess / 2
        c.append(f"BT /{font} {size} Tf {colour} rg {x:.2f} {y:.2f} Td {pdf_text(s)} Tj ET")
    # centre text properly with Helvetica widths (approximate per-char table)
    widths = helvetica_widths()

    def ctext(y, size, s, font="F1", colour=ink):
        table = widths["bold" if font == "F2" else "regular"]
        w = sum(table.get(ch, 556) for ch in s) * size / 1000
        c.append(f"BT /{font} {size} Tf {colour} rg {(W - w) / 2:.2f} {y:.2f} Td {pdf_text(s)} Tj ET")
    ctext(H - 120, 15, "FERNHILL CONSULTING SOCIETY", "F2")
    ctext(H - 170, 38, "Certificate of participation", "F2")
    ctext(H - 215, 14, "This is to certify that")
    c.append(f"{ink} RG 0.6 w {W / 2 - 230} {H - 300} m {W / 2 + 230} {H - 300} l S")
    ctext(H - 335, 14, "competed in the Winter Case Cup 2026 as a member of the team")
    c.append(f"{ink} RG 0.6 w {W / 2 - 150} {H - 380} m {W / 2 + 150} {H - 380} l S")
    ctext(H - 410, 14, "and reached the")
    c.append(f"{ink} RG 0.6 w {W / 2 - 110} {H - 450} m {W / 2 + 110} {H - 450} l S")
    # signature and date
    c.append(f"{ink} RG 0.6 w 110 95 m 300 95 l S")
    text(110, 78, 11, "Ada Lindqvist, President", centre=False)
    c.append(f"{ink} RG 0.6 w {W - 300} 95 m {W - 110} 95 l S")
    text(W - 300, 78, 11, "Saturday 6 December 2026", centre=False)
    text(W - 300, 50, 8, "Certificate no.", centre=False)
    # a seal: concentric circles
    for r, wd in ((34, 2), (28, 0.6)):
        c.append(f"{ink} RG {wd} w")
        k = 0.5523 * r
        cx, cy = W / 2, 92
        c.append(f"{cx + r} {cy} m {cx + r} {cy + k} {cx + k} {cy + r} {cx} {cy + r} c "
                 f"{cx - k} {cy + r} {cx - r} {cy + k} {cx - r} {cy} c "
                 f"{cx - r} {cy - k} {cx - k} {cy - r} {cx} {cy - r} c "
                 f"{cx + k} {cy - r} {cx + r} {cy - k} {cx + r} {cy} c S")
    ctext(88, 9, "WCC 2026", "F2")
    content = "\n".join(c)

    pdf = Pdf()
    f1 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    f2 = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    cs = pdf.add(stream(content))
    page_num = len(pdf.objects) + 1
    pages_num = page_num + 1
    annots = ""
    field_ids = []
    if with_fields:
        # field objects come after page and pages
        base = pages_num + 1
        boxes = [("Full name", W / 2 - 230, H - 298, 460, 34, 26),
                 ("Team name", W / 2 - 150, H - 378, 300, 24, 16),
                 ("Round reached", W / 2 - 110, H - 448, 220, 24, 16),
                 ("Certificate no", W - 238, 44, 120, 16, 9)]
        for i, (name, x, y, w, h, size) in enumerate(boxes):
            field_ids.append((base + i, name, x, y, w, h, size))
        annots = " /Annots [" + " ".join(f"{fid} 0 R" for fid, *_ in field_ids) + "]"
    pdf.add(f"<< /Type /Page /Parent {pages_num} 0 R /MediaBox [0 0 {W} {H}] "
            f"/Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {cs} 0 R{annots} >>")
    pdf.add(f"<< /Type /Pages /Kids [{page_num} 0 R] /Count 1 >>")
    acro = ""
    if with_fields:
        for fid, name, x, y, w, h, size in field_ids:
            pdf.add(f"<< /Type /Annot /Subtype /Widget /FT /Tx /T {pdf_text(name)} /Rect [{x:.2f} {y:.2f} {x + w:.2f} {y + h:.2f}] "
                    f"/F 4 /P {page_num} 0 R /Q 1 /DA (/Helv {size} Tf 0.106 0.227 0.420 rg) /MK << >> >>")
        helv = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
        acro = (f" /AcroForm << /Fields [{' '.join(f'{fid} 0 R' for fid, *_ in field_ids)}] "
                f"/DR << /Font << /Helv {helv} 0 R >> >> /DA (/Helv 0 Tf 0 g) >>")
    root = pdf.add(f"<< /Type /Catalog /Pages {pages_num} 0 R{acro} >>")
    data = pdf.write(root)
    with open(path, "wb") as f:
        f.write(data)


def helvetica_widths():
    # Adobe's published Helvetica and Helvetica-Bold advance widths for printable ASCII
    reg = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
           556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667,
           556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556,
           556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722,
           500, 500, 500, 334, 260, 334, 584]
    bold = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278, 556, 556, 556, 556, 556, 556,
            556, 556, 556, 556, 333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722,
            611, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556,
            611, 556, 611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778,
            556, 556, 500, 389, 280, 389, 584]
    return {"regular": {chr(32 + i): w for i, w in enumerate(reg)},
            "bold": {chr(32 + i): w for i, w in enumerate(bold)}}


# ---------------------------------------------------------------- spreadsheets

def xlsx(path, title_rows, header, rows, date_cols=()):
    """A minimal .xlsx: shared strings, numbers as numbers, dates as serial
    numbers with a date style, the way Excel saves them."""
    strings, index = [], {}

    def sidx(s):
        if s not in index:
            index[s] = len(strings)
            strings.append(s)
        return index[s]

    def col(n):
        s = ""
        n += 1
        while n:
            n, r = divmod(n - 1, 26)
            s = chr(65 + r) + s
        return s
    sheet_rows = []
    all_rows = [[t] for t in title_rows] + [[]] + [header] + rows
    for r, values in enumerate(all_rows, 1):
        cells = []
        for c, v in enumerate(values):
            ref = f"{col(c)}{r}"
            if v is None or v == "":
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                style = ' s="1"' if (r > len(title_rows) + 2 and c in date_cols) else ""
                cells.append(f'<c r="{ref}"{style}><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="s"><v>{sidx(str(v))}</v></c>')
        sheet_rows.append(f'<row r="{r}">{"".join(cells)}</row>')
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             f'<sheetData>{"".join(sheet_rows)}</sheetData></worksheet>')
    sst = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
           f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
           + "".join(f'<si><t xml:space="preserve">{escape(s)}</t></si>' for s in strings) + "</sst>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy\\ hh:mm"/></numFmts>'
              '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
              '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
              '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
              '<cellXfs count="2"><xf numFmtId="0"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs></styleSheet>')
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets><sheet name="Results" sheetId="1" r:id="rId1"/></sheets></workbook>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
               '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
               '</Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
             '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
             '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
             '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
             '</Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
    write_zip(path, [("[Content_Types].xml", types), ("_rels/.rels", rels), ("xl/workbook.xml", workbook),
                     ("xl/_rels/workbook.xml.rels", wb_rels), ("xl/worksheets/sheet1.xml", sheet),
                     ("xl/sharedStrings.xml", sst), ("xl/styles.xml", styles)])


def excel_serial(stamp):
    # "dd/mm/yyyy hh:mm:ss" to an Excel serial number (1900 date system)
    import datetime as dt
    d = dt.datetime.strptime(stamp, "%d/%m/%Y %H:%M:%S")
    delta = d - dt.datetime(1899, 12, 30)
    return round(delta.days + delta.seconds / 86400, 6)


SPONSORS = [
    ("Harrow & Pike Advisory", "Ms", "Joanna", "Pike", "Partner", "14 Quayside", "Unit 3", "Fernhill", "East Sussex", "FN1 4QA", "United Kingdom", "£1,500", "03/10/2026"),
    ("Café Lumière", "Mr", "Étienne", "Rousseau", "Owner", "2 Market Row", "", "Fernhill", "", "FN2 7BB", "United Kingdom", "£250", "17/10/2026"),
    ("Northgate Analytics", "Dr", "Hamid", "Karimi", "Head of Data", "Northgate House", "88 Station Road", "Brackley Cross", "West Sussex", "BX4 9PL", "", "£1,000", "21/10/2026"),
    ("Old Mill Print Co.", "", "Bethan", "Lloyd", "", "The Old Mill", "Mill Lane", "Fernhill", "East Sussex", "FN3 2LM", "United Kingdom", "£400", "02/11/2026"),
    ("Kestrel & Vane LLP", "Mr", "Daniel", "Osei", "Graduate Recruitment Lead", "40 Fenwick Street", "Floor 6", "Brackley Cross", "", "BX1 1AA", "United Kingdom", "£2,000", "09/11/2026"),
    ("", "Prof", "Margaret", "Ellison", "Alumna", "7 Orchard Close", "", "Lower Wenham", "East Sussex", "FN9 8RT", "United Kingdom", "£150", "12/11/2026"),
    ("Brightwater Studios", "", "", "", "", "Unit 12, Canal Works", "", "Fernhill", "", "FN2 1CW", "United Kingdom", "£300", "20/11/2026"),
    ("Vltava Trading s.r.o.", "Ing.", "Pavel", "Horák", "Director", "Na Příkopě 18", "", "Praha 1", "", "110 00", "Czech Republic", "£600", "24/11/2026"),
]


SUBS = [
    ("Jo Harcastle", "jo.harcastle@players.example", "Annual subscription", "£65.00", "01/10/2026"),
    ("Ravi Sandhu", "ravi.sandhu@players.example", "Annual subscription", "£65.00", "01/10/2026"),
    ("Jo Harcastle", "jo.harcastle@players.example", "Match fee, away at Brackley Cross", "£8.00", "17/10/2026"),
    ("Dan Whitcombe", "dan.whitcombe@players.example", "Match fee, away at Brackley Cross", "£8.00", "17/10/2026"),
    ("Gareth Pryce", "", "Club shorts", "£18.50", "24/10/2026"),
    ("Ravi Sandhu", "ravi.sandhu@players.example", "Match fee, home to Lower Wenham", "£8.00", "31/10/2026"),
    ("Jo Harcastle", "jo.harcastle@players.example", "Tour deposit", "£120.00", "15/11/2026"),
    ("Gareth Pryce", "", "Tour deposit", "£120.00", "15/11/2026"),
    ("Gareth Pryce", "", "Match fee, home to Lower Wenham", "£8.00", "31/10/2026"),
    ("Ifor Beynon", "ifor.beynon@players.example", "Match fee, home to Lower Wenham", "£8.00", "31/10/2026"),
]


def subs_letter(path):
    """One letter per player, with a table row repeated for each thing they owe."""
    def cell(width, *runs, align=None, shade=None):
        tcpr = f'<w:tcW w:w="{width}" w:type="dxa"/>' + (f'<w:shd w:val="clear" w:color="auto" w:fill="{shade}"/>' if shade else "")
        return f"<w:tc><w:tcPr>{tcpr}</w:tcPr>{para(*runs, after=60, before=60, align=align)}</w:tc>"
    border = '<w:{0} w:val="single" w:sz="4" w:space="0" w:color="9DB2CF"/>'
    borders = "".join(border.format(b) for b in ("top", "bottom", "insideH"))
    head = "<w:tr>" + cell(4800, run("What for", bold=True), shade="E6EEF9") + cell(2100, run("Due", bold=True), shade="E6EEF9") + cell(2100, run("Amount", bold=True), align="right", shade="E6EEF9") + "</w:tr>"
    line = "<w:tr>" + cell(4800, run("{{each}} {{Item}}")) + cell(2100, run("{{Due:d MMM"), run("M}}")) + cell(2100, run("{{Amount}}"), align="right") + "</w:tr>"
    total = "<w:tr>" + cell(4800, run("Total", bold=True)) + cell(2100, run("")) + cell(2100, run("{{Total Amount}}", bold=True), align="right") + "</w:tr>"
    table = f'<w:tbl><w:tblPr><w:tblW w:w="9000" w:type="dxa"/><w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/></w:tblPr><w:tblGrid><w:gridCol w:w="4800"/><w:gridCol w:w="2100"/><w:gridCol w:w="2100"/></w:tblGrid>{head}{line}{total}</w:tbl>'
    body = para(run("Fernhill Rugby Club", bold=True, colour="1B3A6B", size=30), after=300)
    body += para(run("Hi {{First name}},"))
    body += para(run("Here is what is still to pay on your account. Please settle it before the next home game."))
    body += table + para(run("")) + para(run("Pay by bank transfer with your surname as the reference. If something here looks wrong, tell me at training."))
    body += para(run("Huw Merrick", bold=True), after=0) + para(run("Club treasurer"))
    return docx(path, body, title="Subs reminder")


def badge_pptx(path):
    """A one-slide name badge (90 x 55 mm) with the fields typed into the slide."""
    ns = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
    w, h = 3240000, 1980000

    def box(i, name, x, y, cx, cy, runs, algn="l", fill=None):
        r = "".join(f'<a:r><a:rPr lang="en-GB" sz="{sz}" b="{int(b)}" dirty="0"><a:solidFill><a:srgbClr val="{c}"/></a:solidFill></a:rPr><a:t>{escape(t)}</a:t></a:r>' for t, sz, b, c in runs)
        f = f'<a:solidFill><a:srgbClr val="{fill}"/></a:solidFill>' if fill else "<a:noFill/>"
        text = f'<a:p><a:pPr algn="{algn}"/>{r}</a:p>' if runs else '<a:p><a:endParaRPr lang="en-GB"/></a:p>'
        return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="{name}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                f'<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>{f}</p:spPr><p:txBody><a:bodyPr wrap="square" anchor="ctr"><a:normAutofit/></a:bodyPr><a:lstStyle/>{text}</p:txBody></p:sp>')
    tree = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
    shapes = (box(2, "Band", 0, 0, w, 360000, [("Winter Case Cup 2026", 1000, True, "FFFFFF")], "ctr", "1B3A6B")
              + box(3, "First", 90000, 420000, w - 180000, 700000, [("{{First", 3200, True, "1B3A6B"), (" name}}", 3200, True, "1B3A6B")], "ctr")
              + box(4, "Full", 90000, 1080000, w - 180000, 340000, [("{{Full name}}", 1200, False, "333333")], "ctr")
              + box(5, "Team", 90000, 1450000, w - 180000, 380000, [("{{Team name}}", 1400, True, "2A6F5A")], "ctr"))
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    slide = f'{head}<p:sld {ns}><p:cSld><p:spTree>{tree}{shapes}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
    layout = f'{head}<p:sldLayout {ns} type="blank" preserve="1"><p:cSld name="Blank"><p:spTree>{tree}</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
    master = (f'{head}<p:sldMaster {ns}><p:cSld><p:bg><p:bgPr><a:solidFill><a:srgbClr val="FFFFFF"/></a:solidFill><a:effectLst/></p:bgPr></p:bg><p:spTree>{tree}</p:spTree></p:cSld>'
              '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
              '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst><p:txStyles><p:titleStyle/><p:bodyStyle/><p:otherStyle/></p:txStyles></p:sldMaster>')
    clr = "".join(f'<a:{n}><a:srgbClr val="{v}"/></a:{n}>' for n, v in (("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "1B3A6B"), ("lt2", "E6EEF9"), ("accent1", "1B3A6B"), ("accent2", "2A6F5A"), ("accent3", "8A5AA8"), ("accent4", "B03A5B"), ("accent5", "3F7FB5"), ("accent6", "5B6B7F"), ("hlink", "1B3A6B"), ("folHlink", "5B6B7F")))
    font = '<a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/>'
    fills = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3
    lines = '<a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln>' * 3
    effects = "<a:effectStyle><a:effectLst/></a:effectStyle>" * 3
    theme = (f'{head}<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="Badge"><a:themeElements><a:clrScheme name="Badge">{clr}</a:clrScheme>'
             f'<a:fontScheme name="Badge"><a:majorFont>{font}</a:majorFont><a:minorFont>{font}</a:minorFont></a:fontScheme>'
             f'<a:fmtScheme name="Badge"><a:fillStyleLst>{fills}</a:fillStyleLst><a:lnStyleLst>{lines}</a:lnStyleLst><a:effectStyleLst>{effects}</a:effectStyleLst><a:bgFillStyleLst>{fills}</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')
    pres = f'{head}<p:presentation {ns}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst><p:sldId id="256" r:id="rId2"/></p:sldIdLst><p:sldSz cx="{w}" cy="{h}"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    rt = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"

    def rels(*items):
        return (f'{head}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + "".join(f'<Relationship Id="rId{i}" Type="{rt}{t}" Target="{target}"/>' for i, (t, target) in enumerate(items, 1)) + "</Relationships>")
    ct = "application/vnd.openxmlformats-officedocument.presentationml."
    types = (f'{head}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             f'<Override PartName="/ppt/presentation.xml" ContentType="{ct}presentation.main+xml"/><Override PartName="/ppt/slides/slide1.xml" ContentType="{ct}slide+xml"/>'
             f'<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="{ct}slideLayout+xml"/><Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="{ct}slideMaster+xml"/>'
             '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/></Types>')
    write_zip(path, [("[Content_Types].xml", types), ("_rels/.rels", rels(("officeDocument", "ppt/presentation.xml"))),
                     ("ppt/presentation.xml", pres), ("ppt/_rels/presentation.xml.rels", rels(("slideMaster", "slideMasters/slideMaster1.xml"), ("slide", "slides/slide1.xml"), ("theme", "theme/theme1.xml"))),
                     ("ppt/slides/slide1.xml", slide), ("ppt/slides/_rels/slide1.xml.rels", rels(("slideLayout", "../slideLayouts/slideLayout1.xml"))),
                     ("ppt/slideLayouts/slideLayout1.xml", layout), ("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels(("slideMaster", "../slideMasters/slideMaster1.xml"))),
                     ("ppt/slideMasters/slideMaster1.xml", master), ("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels(("slideLayout", "../slideLayouts/slideLayout1.xml"), ("theme", "../theme/theme1.xml"))),
                     ("ppt/theme/theme1.xml", theme)])


def main():
    os.makedirs(AWK, exist_ok=True)
    os.makedirs(MORE, exist_ok=True)
    with open(os.path.join(MORE, "rugby-subs-owed.csv"), "w", encoding="utf-8-sig", newline="") as f:
        f.write(csv_text(["Player", "Email", "Item", "Amount", "Due"], SUBS))
    subs_letter(os.path.join(MORE, "subs-reminder.docx"))
    badge_pptx(os.path.join(MORE, "name-badge.pptx"))
    header, rows = signups()
    with open(os.path.join(OUT, "winter-case-cup-signups.csv"), "w", encoding="utf-8-sig", newline="") as f:
        f.write(csv_text(header, rows))
    results_letter(os.path.join(OUT, "results-letter.docx"))
    certificate(os.path.join(OUT, "certificate.pdf"))
    with open(os.path.join(OUT, "certificate-email.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write("Subject: Your Winter Case Cup certificate, {{First name}}\n\n"
                "Hi {{First name}},\n\n"
                "Thank you for competing with {{Team name}} on Saturday. Your certificate and a short "
                "letter with the judges' feedback are attached.\n\n"
                "If anything on the certificate is wrong, just reply and we will send a new one.\n\n"
                "See you in the spring,\n"
                "Ada Lindqvist\n"
                "President, Fernhill Consulting Society\n")
    # awkward files
    certificate(os.path.join(AWK, "certificate-with-form-fields.pdf"), with_fields=True)
    wizard_letter(os.path.join(AWK, "sponsor-thank-you-from-word-wizard.docx"))
    label_sheet(os.path.join(AWK, "envelope-labels-14-per-sheet.docx"))
    sp_header = ["Organisation", "Title", "First name", "Surname", "Job title", "Address 1", "Address 2",
                 "Town", "County", "Postcode", "Country", "Amount", "Pledged on"]
    text = csv_text(sp_header, SPONSORS, sep=";")
    with open(os.path.join(AWK, "sponsors-semicolons-windows-1252.csv"), "wb") as f:
        # Vltava Trading's Czech letters cannot be written in Windows-1252, the
        # way a real export would mangle them: they come out as question marks.
        f.write(text.encode("cp1252", errors="replace"))
    # the sign-ups again as an Excel export with title rows, serial dates and a totals row
    x_rows = []
    for r in rows:
        stamp = excel_serial(r[0]) if r[0] else ""
        score = int(r[10]) if r[10].isdigit() else r[10]
        x_rows.append([stamp] + r[1:10] + [score, r[11]])
    x_rows.append(["", "", "Total entries: %d" % len(rows)])
    xlsx(os.path.join(AWK, "case-cup-results-with-title-rows.xlsx"),
         ["Winter Case Cup 2026: results", "Exported 7 December 2026"], header, x_rows, date_cols=(0,))
    # a Word file cut short mid-download
    full = results_letter(os.path.join(AWK, "_tmp.docx"))
    os.remove(os.path.join(AWK, "_tmp.docx"))
    with open(os.path.join(AWK, "results-letter-cut-short.docx"), "wb") as f:
        f.write(full[: int(len(full) * 0.62)])
    print("samples written to", OUT)


if __name__ == "__main__":
    main()
