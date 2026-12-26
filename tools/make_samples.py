#!/usr/bin/env python3
"""Make the invented sample files in samples/ (standard library only).

Every book, author, society and publication here is invented. The files are
built to look like the ones people really have, including the broken and
awkward kinds:

  kindle-said-no.epub     an EPUB of the sort Send to Kindle and Apple Books
                          turn away (mimetype not first, HTML entities in
                          XHTML, unclosed tags, a missing chapter, backslash
                          paths, a cover that is not declared, wrong media
                          types, no contents, CSS that forces tiny type)
  old-favourite.mobi      an old Mobipocket book (PalmDOC compression, EXTH
                          details, a cover image, filepos links, trailing
                          bytes on every record)
  lecture-notes.docx      Word notes from a Czech copy of Word (Nadpis 1
                          styles), lists, a table, a footnote, a picture and
                          tracked changes
  povidka-cp1250.txt      a Czech short story saved in Windows-1250 with hard
                          line breaks and straight quotes
  saved-article.html      a web page saved from a browser, with menus, a
                          cookie banner, share buttons, comments and pictures
                          on a server that cannot be reached offline
  ridge-notes.fb2         a FictionBook file with a series, a cover, an
                          epigraph, a poem and footnotes
  shop-locked.epub        a shop-bought EPUB locked with Adobe DRM
  cut-short.epub          a download that stopped part way through
  seminar-questions.md    Markdown notes

Run:  python tools/make_samples.py            (writes into samples/)
"""

import base64
import io
import os
import random
import struct
import sys
import zipfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "samples")
RNG = random.Random(20261226)
FIXED_DATE = (2026, 12, 1, 9, 30, 0)


# ---------------------------------------------------------------- pictures

def png(width, height, painter):
    """A truecolour PNG; painter(x, y) returns (r, g, b)."""
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            rows.extend(painter(x, y))
    def chunk(kind, data):
        c = struct.pack(">I", len(data)) + kind + data
        return c + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
            + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b""))


def cover_tide(w=300, h=450):
    """Sea, sand and a causeway post: the cover of Low Tide at Saltmarsh."""
    def p(x, y):
        if y < h * 0.42:
            t = y / (h * 0.42)
            return (int(180 - 60 * t), int(196 - 50 * t), int(205 - 30 * t))
        if y < h * 0.58:
            wave = 6 * ((x // 18) % 2)
            return (52, 86, 104) if (y + wave) % 14 < 9 else (70, 108, 124)
        if 140 < x < 152 and y < h * 0.80:
            return (44, 40, 36)
        return (196, 178, 140) if (x * 7 + y * 3) % 23 else (176, 160, 124)
    return png(w, h, p)


def cover_plot(w=300, h=450):
    """Rows of beds on an allotment, seen from above."""
    def p(x, y):
        band = (y // 40) % 3
        if y < 70:
            return (232, 226, 200)
        if band == 0:
            return (92, 120, 60) if (x // 12) % 2 else (80, 108, 52)
        if band == 1:
            return (110, 82, 58)
        return (146, 120, 84)
    return png(w, h, p)


def cover_ridge(w=300, h=450):
    """A ridge line against a cold sky."""
    def p(x, y):
        ridge = h * 0.55 - abs(((x * 3) % 160) - 80) * 0.9 - (x % 37) * 0.4
        if y < ridge:
            return (150 + y // 6, 170 + y // 8, 196)
        if y < ridge + 10:
            return (236, 240, 242)
        return (58, 70, 82) if (x + y) % 9 else (70, 82, 94)
    return png(w, h, p)


def chart_png(w=480, h=240):
    """A small bar chart picture for the lecture notes."""
    bars = [0.35, 0.62, 0.48, 0.81, 0.57]
    def p(x, y):
        if y > h - 30 or x < 30:
            return (255, 255, 255) if not (y == h - 30 or x == 30) else (60, 60, 60)
        i = (x - 40) // 85
        if 0 <= i < len(bars) and (x - 40) % 85 < 55:
            top = (h - 30) - bars[i] * (h - 60)
            if y >= top:
                return (60, 90, 140)
        return (255, 255, 255)
    return png(w, h, p)


# ---------------------------------------------------------------- zip helper

def zwrite(z, name, data, compress=True):
    info = zipfile.ZipInfo(name, date_time=FIXED_DATE)
    info.compress_type = zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED
    info.external_attr = 0o644 << 16
    z.writestr(info, data)


# ---------------------------------------------------------------- 1. the EPUB Kindle said no to

TIDE_CHAPTERS = [
    ("The Causeway", [
        "The causeway to Saltmarsh opens twice a day, and Nell had timed it wrong. She stood at the mainland end with her bag against her shins and watched the last of the water slide off the stones.",
        "&ldquo;You&rsquo;ll want to walk quickly,&rdquo; said the man who sold bait from the back of a van. &ldquo;It comes back faster than it goes.&rdquo;",
        "She thanked him and set off. The posts that marked the way were painted white on the side facing the land and black on the side facing the island, so that a walker could always tell which way was home.",
        "Halfway across she stopped to look back.&nbsp;The van had gone. The mainland was a grey line with a church on it, and the island ahead was nearer than she had thought, a low hump of grass with one long house and a chimney.",
        "Her aunt had left her the house, the boat shed and a ledger. The letter from the solicitor had mentioned the ledger twice, which was once more than seemed necessary.",
    ]),
    ("The Ledger", [
        "The ledger was on the kitchen table, as if someone had put it there for her. It was bound in green cloth gone pale along the spine, and every page was ruled into four columns: the date, the time of low water, the weather and a column with no heading at all.",
        "In that last column her aunt had written things like <i>two at the post</i>, <i>none</i>, and once, in capitals, <i>THE BELL</i>.",
        "Nell made tea and read until the light went. The entries ran back forty years. The handwriting grew smaller and more careful as the years went on, the way a person&rsquo;s does when they expect to be checked.",
        "There was no bell on the island that she had seen.",
        "<p>She closed the book and went to the window. The causeway had gone under, and the posts stood up out of the water in two lines, white and black, white and black, leading nowhere.",
    ]),
    ("Weather Coming In", [
        "By the third morning she had found the bell. It hung in the boat shed from a beam, wrapped in sacking and tied with blue twine, and when she unwrapped it a smell of tar and old rope came out with it.",
        "&ldquo;It was off a lightship,&rdquo; said Mr Penhale, who delivered the post on Tuesdays and Fridays and had known her aunt for thirty years. &ldquo;She rang it when somebody was caught on the causeway. Saved a few, over the years.&rdquo;<br>",
        "&ldquo;And the column in the ledger?&rdquo;",
        "He looked at the sky before he answered, the way island people did. &ldquo;Those were the ones she rang it for. Two at the post means two people. None means she watched and nobody came.&rdquo;",
        "Nell wrote the date in the ledger that evening, and the time of low water, and the weather, which was coming in from the west. In the last column she wrote <i>none</i>, and found that her hand was steady.",
    ]),
]


def tide_xhtml(n, title, paras, broken):
    body = []
    for para in paras:
        if para.startswith("<p>"):
            body.append(para)  # an unclosed paragraph, as some converters leave them
        else:
            body.append("<p>" + para + "</p>")
    img = ""
    if n == 1:
        img = '<div class="pic"><img src="../Images/causeway-map.png" alt="Map of the causeway"></div>'
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<html xmlns="http://www.w3.org/1999/xhtml">\n<head>\n<title>' + title + '</title>\n'
        '<link href="../Styles/style.css" rel="stylesheet" type="text/css"/>\n</head>\n<body>\n'
        '<div class="chapter">\n<h2 class="ch">Chapter ' + str(n) + '<br>' + title + '</h2>\n'
        + "\n".join(body) + "\n" + img + "\n</div>\n</body>\n</html>\n"
    )


def make_kindle_said_no():
    css = (
        "body { font-family: 'Comic Sans MS', cursive; font-size: 9pt; color: #555555; "
        "line-height: 11pt; margin: 40px 60px; text-align: justify; }\n"
        "h2.ch { font-size: 22px; text-align: center; position: absolute; top: 20px; }\n"
        "p { text-indent: 0; margin: 0 0 0 0; }\n"
        ".pic img { width: 1200px; }\n"
    )
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<package xmlns="http://www.idpf.org/2007/opf" unique-identifier="BookId" version="2.0">\n'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">\n'
        '  <dc:title>low_tide_FINAL_v3</dc:title>\n'
        '  <dc:creator opf:role="aut">Hester Quayle</dc:creator>\n'
        '  <dc:identifier id="BookId">urn:uuid:5f0e2a4c-1111-4c1e-9b1a-2c6a0e6d9a10</dc:identifier>\n'
        '</metadata>\n<manifest>\n'
        '  <item id="css" href="Styles/style.css" media-type="text/css"/>\n'
        '  <item id="tp" href="Text/titlepage.xhtml" media-type="application/xhtml+xml"/>\n'
        '  <item id="c1" href="Text/chapter1.xhtml" media-type="application/xhtml+xml"/>\n'
        '  <item id="c2" href="Text/chapter2.xhtml" media-type="text/html"/>\n'
        '  <item id="c3" href="Text/Chapter3.xhtml" media-type="application/xhtml+xml"/>\n'
        '  <item id="notes" href="Text/notes.xhtml" media-type="application/xhtml+xml"/>\n'
        '  <item id="img1" href="Images/cover.png" media-type="image/jpeg"/>\n'
        '  <item id="img2" href="Images/causeway-map.png" media-type="image/png"/>\n'
        '</manifest>\n<spine>\n'
        '  <itemref idref="tp"/>\n  <itemref idref="c1"/>\n  <itemref idref="c2"/>\n  <itemref idref="c3"/>\n  <itemref idref="notes"/>\n'
        '</spine>\n</package>\n'
    )
    container = (
        '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">\n'
        '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>\n'
        '</container>\n'
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zwrite(z, "META-INF/container.xml", container)
        zwrite(z, "mimetype", "application/epub+zip", compress=True)   # should be first and stored
        zwrite(z, "OEBPS/content.opf", opf)
        zwrite(z, "OEBPS/Styles/style.css", css)
        zwrite(z, "OEBPS/Text/titlepage.xhtml",
               '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><head><title>Title page</title>'
               '<link href="../Styles/style.css" rel="stylesheet" type="text/css"/></head><body>'
               '<h1 class="title">Low&nbsp;Tide at&nbsp;Saltmarsh</h1><p class="by">Hester Quayle</p>'
               '<p class="by">&copy; Hester Quayle 2026. A story written for this sample.</p></body></html>')
        for i, (title, paras) in enumerate(TIDE_CHAPTERS, 1):
            zwrite(z, "OEBPS/Text/chapter%d.xhtml" % i, tide_xhtml(i, title, paras, True))
        zwrite(z, "OEBPS\\Images\\cover.png", cover_tide())                  # made on Windows
        # the map picture named in chapter 1 was never put in the zip
    return buf.getvalue()


# ---------------------------------------------------------------- 2. the old Mobipocket book

PLOT_CHAPTERS = [
    ("January", [
        "Plot 19 came to me in January, which is the worst month to take on an allotment and therefore the cheapest. The previous tenant had left a shed with a door that opened outwards in the wind, a water butt full of leaves and a note pinned inside the shed that said only <i>good luck with the bindweed</i>.",
        "I spent the first Saturday measuring. The plot is ten rods, which the committee secretary explained is about two hundred and fifty square metres, and which I explained to my sister is about the size of a tennis court that has given up.",
        "Advice from the man on Plot 18: do nothing until March except think. I wrote that down. It is the best advice I have had all year.",
    ]),
    ("April", [
        "The potatoes went in on Good Friday because that is what everyone on the site does, and I did not yet have the confidence to be different. First earlies in the bed nearest the gate, second earlies behind them, maincrop at the back where the soil is heavier.",
        "Broad beans, sown in November by the man on Plot 18 and given to me in a margarine tub, are already a hand high. He says they are a variety his father grew. He does not know its name. I have decided it is called <i>Margarine</i>.",
        "The café by the gate opens again on Sundays from April. A bacon roll and a mug of tea costs less than a packet of seed, which is either a reason to grow food or a reason not to.",
    ]),
    ("July", [
        "Everything is ready at once. This is the thing nobody tells you: an allotment does not give you a steady supply of vegetables, it gives you nothing for months and then forty courgettes in a fortnight.",
        "I have started leaving bags on the bench by the gate with a sign that says <i>please take</i>. By Sunday evening they have always gone, and once a jar of gooseberry jam appeared in their place with no name on it.",
        "Watering takes an hour each evening. I have learned to stand still with the can and look at the plot while I do it, which is the thinking the man on Plot 18 meant.",
    ]),
    ("October", [
        "The last job of the year is the leaves. The site gets them from the plane trees along the road, and every tenant fills a wire cage with them to rot down into leaf mould, which takes two years and is worth waiting for.",
        "I counted up what the plot gave me: sixty kilos of potatoes, more courgettes than I want to think about, eleven pumpkins, beans every week from June, and a shelf of jam that was not all mine.",
        "The note about the bindweed is still pinned in the shed. I have added a line underneath it for whoever comes after me: <i>it wins, but slowly, and you get the summer anyway</i>.",
    ]),
    ("What I would tell myself in January", [
        "Grow less of everything than the packet suggests. A packet of courgette seed is written for a family of twelve, or for a person who wants to become very popular in July.",
        "Put the shed key on a ring with something large and bright attached to it. I lost mine in the compost twice, and the second time I found it in March, which was the time the man on Plot 18 had meant for thinking, not digging.",
        "Write things down. The site has its own weather, a frost pocket by the gate and a sun trap against the back fence, and you will forget which bed was which by the following spring unless you draw a map. Mine is pinned next to the note about the bindweed.",
        "Learn the names of the people on the plots either side of you before you need to borrow a hose from them. The woman on Plot 20 has grown the same row of sweet peas for thirty-one years and will tell you, if you ask, exactly why the ones on the end are always the best.",
        "Go on the bad days as well as the good ones. Half an hour in the rain, doing nothing but looking, tells you more about where the water sits than a whole dry summer.",
        "Bring a flask. The café is not always open, and tea tastes better sitting on an upturned bucket than it does anywhere else I know.",
        "And when the bindweed comes back, which it will, pull it up without getting cross about it. It was there first. It will be there after. You are only borrowing the plot, and so is it.",
    ]),
]


def palmdoc_compress(data):
    out = bytearray()
    i = 0
    n = len(data)
    while i < n:
        # try a back reference of 3 to 10 bytes within 2047 bytes
        best_len, best_dist = 0, 0
        if i + 3 <= n:
            start = max(0, i - 2047)
            window = data[start:i]
            for length in range(min(10, n - i), 2, -1):
                pos = window.rfind(data[i:i + length])
                if pos != -1:
                    best_len, best_dist = length, i - (start + pos)
                    break
        if best_len >= 3 and best_dist > 0:
            m = 0x8000 | (best_dist << 3) | (best_len - 3)
            out += struct.pack(">H", m)
            i += best_len
            continue
        c = data[i]
        if c == 0x20 and i + 1 < n and 0x40 <= data[i + 1] <= 0x7F:
            out.append(data[i + 1] ^ 0x80)
            i += 2
            continue
        if c == 0 or 0x09 <= c <= 0x7F:
            out.append(c)
            i += 1
            continue
        # literal run of bytes that would otherwise be read as codes
        run = bytearray()
        while i < n and len(run) < 8 and (data[i] >= 0x80 or 1 <= data[i] <= 8):
            run.append(data[i])
            i += 1
        out.append(len(run))
        out += run
    return bytes(out)


def make_old_favourite():
    title = "A Year on Plot 19"
    # link targets are written as 10-character placeholders, then filled with 10-digit byte positions
    parts = ['<html><head><guide><reference type="toc" title="Contents" filepos=@@TOC@@@@@ /></guide></head><body>']
    parts.append('<p height="3em" align="center"><img recindex="00001" /></p><mbp:pagebreak />')
    parts.append('@@TOCMARK@@<h2 align="center">Contents</h2>')
    for i, (name, _) in enumerate(PLOT_CHAPTERS):
        parts.append('<p><a filepos=@@C%d@@@@@@>%s</a></p>' % (i, name))
    for i, (name, paras) in enumerate(PLOT_CHAPTERS):
        parts.append('@@MARK%d@@<mbp:pagebreak /><h2>%s</h2>' % (i, name))
        for k, para in enumerate(paras):
            parts.append(('<p width="0">%s</p>' if k else '<p>%s</p>') % para)
    parts.append('<mbp:pagebreak /><p>Back to the <a filepos=@@TOC@@@@@>contents</a>.</p></body></html>')
    html = "".join(parts).encode("utf-8")
    # replace the target markers with nothing and fill the 10-digit positions
    targets = {}
    for key in [b"@@TOCMARK@@"] + [b"@@MARK%d@@" % i for i in range(len(PLOT_CHAPTERS))]:
        pos = html.index(key)
        html = html[:pos] + html[pos + len(key):]
        targets[key] = pos
    html = html.replace(b"@@TOC@@@@@", b"%010d" % targets[b"@@TOCMARK@@"])
    for i in range(len(PLOT_CHAPTERS)):
        html = html.replace(b"@@C%d@@@@@@" % i, b"%010d" % targets[b"@@MARK%d@@" % i])
    # text records of 4096 bytes, each with a multibyte entry and one extra trailing entry
    records = []
    for start in range(0, len(html), 4096):
        chunk = html[start:start + 4096]
        follow = html[start + 4096:start + 4100]
        extra = 0
        if start + 4096 < len(html):
            # count continuation bytes of a character broken at the boundary
            for b in follow[:3]:
                if 0x80 <= b <= 0xBF:
                    extra += 1
                else:
                    break
        rec = palmdoc_compress(chunk)
        rec += follow[:extra] + bytes([extra])          # multibyte entry
        rec += bytes([0x11, 0x22, 0x83])                 # a three-byte indexing entry
        records.append(rec)
    images = [cover_plot()]
    first_image = 1 + len(records)
    exth_recs = [
        (100, "Rowan Pell".encode()), (101, "Hedgerow Small Press".encode()),
        (103, "A first year on an allotment, month by month.".encode()),
        (106, b"2011-03-04"), (503, title.encode()), (524, b"en-GB"),
        (201, struct.pack(">I", 0)), (202, struct.pack(">I", 0)),
    ]
    exth_body = b"".join(struct.pack(">II", t, len(d) + 8) + d for t, d in exth_recs)
    exth = b"EXTH" + struct.pack(">II", 12 + len(exth_body), len(exth_recs)) + exth_body
    exth += b"\0" * ((4 - len(exth) % 4) % 4)
    mobi_len = 232
    full_name = title.encode()
    name_off = 16 + mobi_len + len(exth)
    rec0 = bytearray(16 + mobi_len)
    struct.pack_into(">HHIHHHH", rec0, 0, 2, 0, len(html), len(records), 4096, 0, 0)
    rec0[16:20] = b"MOBI"
    struct.pack_into(">IIII", rec0, 20, mobi_len, 2, 65001, 0x51C0FFEE)
    struct.pack_into(">I", rec0, 36, 6)
    for off in range(40, 80, 4):
        struct.pack_into(">I", rec0, off, 0xFFFFFFFF)
    struct.pack_into(">III", rec0, 80, first_image, name_off, len(full_name))
    struct.pack_into(">IIII", rec0, 92, 0x0809, 0, 0, 6)
    struct.pack_into(">I", rec0, 108, first_image)
    struct.pack_into(">I", rec0, 128, 0x50)
    struct.pack_into(">I", rec0, 168, 0xFFFFFFFF)
    struct.pack_into(">HH", rec0, 192, 1, len(records))
    struct.pack_into(">H", rec0, 242, 0b11)
    struct.pack_into(">I", rec0, 244, 0xFFFFFFFF)
    rec0 = bytes(rec0) + exth + full_name + b"\0\0"
    rec0 += b"\0" * ((4 - len(rec0) % 4) % 4)
    all_recs = [rec0] + records + images + [b"\xe9\x8e\r\n"]
    header = bytearray(78)
    header[0:len("A_Year_on_Plot_19")] = b"A_Year_on_Plot_19"
    struct.pack_into(">HH", header, 32, 0, 0)
    struct.pack_into(">III", header, 36, 0x7C0A3B00, 0x7C0A3B00, 0)
    header[60:68] = b"BOOKMOBI"
    struct.pack_into(">I", header, 68, 2 * len(all_recs))
    struct.pack_into(">H", header, 76, len(all_recs))
    offset = 78 + 8 * len(all_recs) + 2
    table = bytearray()
    for i, r in enumerate(all_recs):
        table += struct.pack(">IB", offset, 0) + struct.pack(">I", 2 * i)[1:]
        offset += len(r)
    return bytes(header) + bytes(table) + b"\0\0" + b"".join(all_recs)


# ---------------------------------------------------------------- 3. Word notes from a Czech copy of Word

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'


def w_run(text, bold=False, italic=False):
    props = ""
    if bold or italic:
        props = "<w:rPr>" + ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "") + "</w:rPr>"
    return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (props, text)


def w_para(content, style=None, num=None):
    ppr = ""
    if style or num:
        ppr = "<w:pPr>"
        if style:
            ppr += '<w:pStyle w:val="%s"/>' % style
        if num:
            ppr += '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="%d"/></w:numPr>' % num
        ppr += "</w:pPr>"
    return "<w:p>%s%s</w:p>" % (ppr, content)


def make_lecture_notes():
    body = []
    body.append(w_para(w_run("Pricing under uncertainty"), "Nzev"))
    body.append(w_para(w_run("Managerial Economics, week 7. Notes from the lecture and the seminar reading.", italic=True)))
    body.append(w_para(w_run("1 Why prices are sticky"), "Nadpis1"))
    body.append(w_para(
        w_run("Firms do not change prices every time costs move. The lecture gave three reasons, and the seminar asked us to rank them for a small shop rather than a supermarket.")
        + '<w:r><w:footnoteReference w:id="1"/></w:r>'))
    body.append(w_para(w_run("Menu costs: ", bold=True) + w_run("reprinting labels, updating the till and telling staff all take time."), None, 1))
    body.append(w_para(w_run("Customer anger: ", bold=True) + w_run("a rise that looks unfair loses more goodwill than it earns."), None, 1))
    body.append(w_para(w_run("Uncertainty: ", bold=True) + w_run("if a cost rise may reverse, waiting is cheaper than changing twice."), None, 1))
    body.append(w_para(w_run("1.1 What the evidence says"), "Nadpis2"))
    body.append(w_para(
        w_run("Surveys of firms find that most review prices on a fixed timetable, often once a year, and change them less often than they review them. ")
        + '<w:del w:id="9" w:author="Owner"><w:r><w:delText>This is irrational.</w:delText></w:r></w:del>'
        + '<w:ins w:id="10" w:author="Owner"><w:r><w:t xml:space="preserve">That is a choice, not a mistake.</w:t></w:r></w:ins>'))
    body.append(w_para(w_run("2 A worked example"), "Nadpis1"))
    body.append(w_para(w_run("A sweet shop pays 12 per cent more for chocolate from March. Follow the steps from the seminar sheet:")))
    for step in ["Find the share of chocolate in the cost of each product.",
                 "Work out the price rise that would keep the margin, product by product.",
                 "Round to prices customers are used to, and check what that does to the margin.",
                 "Decide which products carry the rise and which hold their price."]:
        body.append(w_para(w_run(step), None, 2))
    rows = [("Product", "Chocolate share", "Rise needed"),
            ("Fudge bar", "20%", "2.4%"), ("Truffle box", "55%", "6.6%"), ("Mint tin", "0%", "0%")]
    tbl = ['<w:tbl><w:tblPr><w:tblStyle w:val="Mkatabulky"/></w:tblPr>']
    for r_i, row in enumerate(rows):
        tbl.append("<w:tr>" + "".join(
            "<w:tc><w:p>%s</w:p></w:tc>" % w_run(cell, bold=(r_i == 0)) for cell in row) + "</w:tr>")
    tbl.append("</w:tbl>")
    body.append("".join(tbl))
    body.append(w_para(
        '<w:r><w:drawing><wp:inline><wp:extent cx="4572000" cy="2286000"/><wp:docPr id="1" name="Chart"/>'
        '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic>'
        '<pic:nvPicPr><pic:cNvPr id="1" name="chart.png" descr="Bar chart of the rise needed for five products"/><pic:cNvPicPr/></pic:nvPicPr>'
        '<pic:blipFill><a:blip r:embed="rIdImg1"/></pic:blipFill></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'))
    body.append(w_para('<w:r><w:br w:type="page"/></w:r>'))
    body.append(w_para(w_run("3 Questions for the seminar"), "Nadpis1"))
    body.append(w_para(w_run("Would you rather raise every price a little or a few prices a lot? Which would your regular customers notice first? See the ")
                       + '<w:hyperlink r:id="rIdLink1">' + w_run("module page") + "</w:hyperlink>" + w_run(" for the reading.")))
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document %s><w:body>%s'
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>') % (W, "".join(body))
    styles = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles %s>'
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normln"><w:name w:val="Normal"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Nzev"><w:name w:val="Title"/></w:style>'
        '<w:style w:type="paragraph" w:styleId="Nadpis1"><w:name w:val="heading 1"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr></w:style>'
        '<w:style w:type="paragraph" w:styleId="Nadpis2"><w:name w:val="heading 2"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr></w:style>'
        '<w:style w:type="table" w:styleId="Mkatabulky"><w:name w:val="Table Grid"/></w:style>'
        '</w:styles>') % W
    numbering = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:numbering %s>'
        '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="&#8226;"/></w:lvl></w:abstractNum>'
        '<w:abstractNum w:abstractNumId="1"><w:lvl w:ilvl="0"><w:numFmt w:val="decimal"/><w:lvlText w:val="%%1."/></w:lvl></w:abstractNum>'
        '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num><w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>'
        '</w:numbering>') % W
    footnotes = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:footnotes %s>'
        '<w:footnote w:type="separator" w:id="-1"><w:p><w:r><w:separator/></w:r></w:p></w:footnote>'
        '<w:footnote w:id="1"><w:p><w:r><w:footnoteRef/></w:r>%s</w:p></w:footnote>'
        '</w:footnotes>') % (W, w_run(" The seminar sheet calls this the small-firm case, where one person sets every price."))
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        '<Relationship Id="rIdNum" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
        '<Relationship Id="rIdFoot" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes" Target="footnotes.xml"/>'
        '<Relationship Id="rIdImg1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>'
        '<Relationship Id="rIdLink1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://modules.example.ac.uk/econ207" TargetMode="External"/>'
        '</Relationships>')
    core = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        '<dc:title></dc:title><dc:creator>Owner</dc:creator><dc:language>cs-CZ</dc:language>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">2026-11-12T10:04:00Z</dcterms:created></cp:coreProperties>')
    ctypes = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        '</Types>')
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '</Relationships>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zwrite(z, "[Content_Types].xml", ctypes)
        zwrite(z, "_rels/.rels", root_rels)
        zwrite(z, "docProps/core.xml", core)
        zwrite(z, "word/document.xml", document)
        zwrite(z, "word/styles.xml", styles)
        zwrite(z, "word/numbering.xml", numbering)
        zwrite(z, "word/footnotes.xml", footnotes)
        zwrite(z, "word/_rels/document.xml.rels", rels)
        zwrite(z, "word/media/image1.png", chart_png())
    return buf.getvalue()


# ---------------------------------------------------------------- 4. a Czech story in Windows-1250

POVIDKA = [
    ("Kapitola 1", [
        "Poslední vlak do Lipové odjížděl ve 22:41 a Tereza ho stihla jen proto, že se průvodčí zrovna dívala jinam. Ve vagonu seděli jen dva lidé: starý pán s krabicí od bot na klíně a holka se sluchátky, která spala s otevřenou pusou.",
        "\"Lipová?\" zeptala se průvodčí, když přišla k Tereze. \"To je konečná. Vystupuje se tam jen v létě.\"",
        "Tereza přikývla. Bylo jí jedno, že je prosinec. Babička jí v dopise napsala, ať přijede, a babička nikdy nepsala dopisy.",
    ]),
    ("Kapitola 2", [
        "Na nádraží v Lipové svítila jediná lampa. Pod ní stála babička v zeleném kabátě a držela v ruce baterku, přestože světla bylo dost.",
        "\"Přijela jsi,\" řekla. Nebyla to otázka.",
        "Cestou k domu šly kolem rybníka, který už zamrzal od břehů. Babička se u něj zastavila a dlouho se dívala na led. Pak řekla, že v krabici od bot, kterou vezl ten starý pán ve vlaku, je její kočka, a že ji zítra ráno přinese zpátky.",
    ]),
    ("Kapitola 3", [
        "Ráno u dveří opravdu stála krabice od bot. Uvnitř spala zrzavá kočka a vedle ní ležel lístek: \"Děkuji za hlídání. Příští zimu zase.\"",
        "Tereza se na babičku podívala a babička se poprvé za celý večer i ráno usmála. \"Každý rok si ji někdo půjčí,\" řekla. \"Tenhle rok jsem chtěla, abys to viděla.\"",
        "Tereza si sedla ke stolu a začala psát. Psala dlouho, až do odpoledne, kdy jí jel vlak zpátky.",
    ]),
]


def wrap(text, width=68):
    words, lines, cur = text.split(), [], ""
    for w_ in words:
        if cur and len(cur) + 1 + len(w_) > width:
            lines.append(cur)
            cur = w_
        else:
            cur = (cur + " " + w_) if cur else w_
    if cur:
        lines.append(cur)
    return lines


def make_povidka():
    lines = ["POSLEDNÍ VLAK DO LIPOVÉ", "", "Marie Horáková", "", ""]
    for head, paras in POVIDKA:
        lines += [head, ""]
        for para in paras:
            lines += wrap(para) + [""]
        lines.append("")
    return "\r\n".join(lines).encode("cp1250")


# ---------------------------------------------------------------- 5. a saved web page

def make_saved_article():
    tiny = base64.b64encode(png(160, 90, lambda x, y: (40 + x // 2, 70 + y, 120))).decode()
    return """<!DOCTYPE html>
<html lang="en-GB"><head><meta charset="utf-8">
<title>Why your phone battery dies faster in the cold | The Weekend Gazette</title>
<meta name="author" content="Priya Lund">
<meta property="og:title" content="Why your phone battery dies faster in the cold">
<meta property="og:site_name" content="The Weekend Gazette">
<meta property="article:published_time" content="2026-12-05T07:00:00Z">
<link rel="stylesheet" href="https://static.weekendgazette.example/site.css">
<script src="https://ads.weekendgazette.example/load.js"></script>
<script>window.dataLayer = window.dataLayer || []; dataLayer.push({page: 'article'});</script>
</head><body>
<div id="cookie-banner" class="cookie-consent"><p>We use cookies to improve your experience.</p><button>Accept all</button><button>Manage</button></div>
<header class="site-header"><a href="/">The Weekend Gazette</a>
<nav class="main-menu"><ul><li><a href="/news">News</a></li><li><a href="/money">Money</a></li><li><a href="/tech">Tech</a></li><li><a href="/subscribe">Subscribe</a></li></ul></nav></header>
<main>
<article class="story">
<h1>Why your phone battery dies faster in the cold</h1>
<p class="byline">By Priya Lund, 5 December 2026</p>
<div class="share-bar"><a href="#">Share on social</a> <a href="#">Email</a> <a href="#">Copy link</a></div>
<figure><img src="data:image/png;base64,%s" alt="A phone showing 3 per cent battery on a frosty bench"><figcaption>Cold slows the chemistry inside a battery.</figcaption></figure>
<p>If your phone has ever dropped from forty per cent to nothing on a cold walk home, the battery was not lying to you before, and it has probably not broken. Lithium-ion batteries simply deliver less when they are cold.</p>
<p>Inside the battery, lithium ions move through a liquid between two layers. As the temperature falls, that liquid thickens and the ions move more slowly. The battery can still hold its charge, but it cannot hand it over fast enough when the phone asks for a burst of power, and the phone shuts down to protect itself.</p>
<h2>It comes back when it warms up</h2>
<p>The good news is that most of the lost charge returns once the phone warms up. A phone that switched itself off at the bus stop will often show a sensible percentage again after twenty minutes in a warm pocket.</p>
<div class="advert"><p>Advertisement</p><img src="https://ads.weekendgazette.example/banner.gif" alt=""></div>
<h2>What actually helps</h2>
<ul>
<li>Keep the phone in an inside pocket rather than a bag or an outside pocket.</li>
<li>Do not charge a very cold phone straight away; let it warm to room temperature first.</li>
<li>A thin case helps a little. A thick one helps more.</li>
</ul>
<p>Charging a battery while it is below freezing is the one thing that can do lasting harm, because lithium can build up on the surface of the layer instead of moving into it. Most phones now refuse to charge when they are that cold, which is why a phone left in a car overnight may sit at the same percentage for a while after you plug it in.</p>
<p><img src="https://images.weekendgazette.example/chart-temperature.png" alt="Chart of battery capacity against temperature"></p>
<p>None of this is a fault, and none of it needs an app. It is chemistry, and a warm pocket is the fix.</p>
<div class="newsletter-signup"><h3>Get the Saturday tech briefing</h3><input type="email" placeholder="Your email"><button>Sign up</button></div>
</article>
<aside class="related"><h3>Related</h3><ul><li><a href="/tech/1">Ten apps you can delete today</a></li><li><a href="/tech/2">Is fast charging bad for your battery?</a></li></ul></aside>
<section id="comments" class="comments"><h3>42 comments</h3><div class="comment"><p>Mine dies at 30 per cent every winter!</p></div></section>
</main>
<footer class="site-footer"><p>&copy; 2026 The Weekend Gazette. All rights reserved.</p><nav><a href="/privacy">Privacy</a> <a href="/terms">Terms</a></nav></footer>
</body></html>
""" % tiny


# ---------------------------------------------------------------- 6. a FictionBook file

def make_ridge_notes():
    cover = base64.b64encode(cover_ridge()).decode()
    return """<?xml version="1.0" encoding="UTF-8"?>
<FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0" xmlns:l="http://www.w3.org/1999/xlink">
<description>
 <title-info>
  <genre>travel</genre>
  <author><first-name>Zuzana</first-name><last-name>Hrabovská</last-name></author>
  <book-title>Ridge Notes</book-title>
  <annotation><p>Three days on a mountain ridge, written up from a notebook kept in a jacket pocket.</p></annotation>
  <date>2024</date>
  <coverpage><image l:href="#cover.png"/></coverpage>
  <lang>en</lang>
  <sequence name="Walking Slovakia" number="2"/>
 </title-info>
 <document-info><author><nickname>scanner</nickname></author><program-used>FB Editor</program-used><id>ridge-notes-0002</id><version>1.1</version></document-info>
</description>
<body>
 <title><p>Ridge Notes</p></title>
 <epigraph><p>The map is folded; the walk is not.</p><text-author>written inside the cover of the notebook</text-author></epigraph>
 <section>
  <title><p>Day one</p><p>Up from the valley</p></title>
  <p>We left the car park at seven, when the cloud was still sitting on the pines like a lid. The path climbs through forest for the first two hours, and the only sound is your own breathing and, now and then, a woodpecker somewhere above.</p>
  <p>At the hut we drank tea from a pot that had clearly been on the stove since dawn. The warden wrote our names in a book and the time we left, <emphasis>in case</emphasis>, she said, and did not finish the sentence.<a l:href="#n1" type="note">[1]</a></p>
  <empty-line/>
  <p>Above the hut the trees give up and the ridge begins.</p>
 </section>
 <section>
  <title><p>Day two</p><p>Along the top</p></title>
  <p>The ridge is narrow enough in places that you can see both valleys at once, one still in shadow and one already in sun. Chains are fixed to the rock on the steepest parts. You do not need them until you do.</p>
  <poem>
   <title><p>Written at the saddle</p></title>
   <stanza><v>Two valleys, one in shadow,</v><v>one already warm,</v><v>and a path the width of a boot</v><v>between the cold and the sun.</v></stanza>
  </poem>
  <p>We reached the second hut at four, with the weather coming in behind us, and slept in a room of twelve bunks with <strong>eleven</strong> other people and their boots.</p>
 </section>
 <section>
  <title><p>Day three</p><p>Down</p></title>
  <subtitle>Notes made on the train home</subtitle>
  <p>Coming down is harder than going up, which nobody believes until the second day of a walk. Knees, mostly. The forest at the bottom smelt of resin and rain.</p>
  <p>The warden at the first hut had crossed our names out. Underneath she had written the time we came back, and a small tick.<a l:href="#n2" type="note">[2]</a></p>
 </section>
</body>
<body name="notes">
 <title><p>Notes</p></title>
 <section id="n1"><title><p>1</p></title><p>Every hut keeps a book like this. Sign it, and sign it again when you come back.</p></section>
 <section id="n2"><title><p>2</p></title><p>The tick is the best part of the walk.</p></section>
</body>
<binary id="cover.png" content-type="image/png">%s</binary>
</FictionBook>
""" % cover


# ---------------------------------------------------------------- 7. a shop-bought, locked EPUB

def make_shop_locked():
    container = (
        '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="OPS/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>The Quiet Shareholder</dc:title>'
        '<dc:creator>Imogen Fairlie</dc:creator><dc:language>en</dc:language><dc:identifier id="id">urn:isbn:9780000000002</dc:identifier>'
        '<meta property="dcterms:modified">2025-05-01T00:00:00Z</meta></metadata>'
        '<manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/>'
        '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest>'
        '<spine><itemref idref="c1"/></spine></package>')
    encryption = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<encryption xmlns="urn:oasis:names:tc:opendocument:xmlns:container" '
        'xmlns:enc="http://www.w3.org/2001/04/xmlenc#"><enc:EncryptedData><enc:EncryptionMethod Algorithm="http://www.w3.org/2001/04/xmlenc#aes128-cbc"/>'
        '<enc:CipherData><enc:CipherReference URI="OPS/ch1.xhtml"/></enc:CipherData></enc:EncryptedData></encryption>')
    rights = (
        '<?xml version="1.0"?>\n<adept:rights xmlns:adept="http://ns.adobe.com/adept"><adept:licenseToken>'
        '<adept:user>urn:uuid:00000000-0000-0000-0000-000000000000</adept:user></adept:licenseToken></adept:rights>')
    noise = bytes(RNG.randrange(256) for _ in range(3000))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zwrite(z, "mimetype", "application/epub+zip", compress=False)
        zwrite(z, "META-INF/container.xml", container)
        zwrite(z, "META-INF/encryption.xml", encryption)
        zwrite(z, "META-INF/rights.xml", rights)
        zwrite(z, "OPS/package.opf", opf)
        zwrite(z, "OPS/ch1.xhtml", noise, compress=False)
        zwrite(z, "OPS/nav.xhtml", noise[:600], compress=False)
    return buf.getvalue()


# ---------------------------------------------------------------- 8. a download that stopped part way

HANDBOOK = [
    ("Welcome", "This handbook is for everyone on the committee of the Westbrook Debating Union this year. Read it once now and keep it on your phone. Most of what goes wrong in a society goes wrong because somebody did not know a thing that was written down somewhere."),
    ("Booking rooms", "Rooms are booked through the students' union at least ten working days ahead. Ask for a room with a lectern for competitions and a flat room with movable chairs for training nights. Always book fifteen minutes either side of the event."),
    ("Money", "Every payment needs a receipt and a second signature. The treasurer pays people back within a fortnight of a claim. Prizes are bought in advance and never from your own pocket on the day, however tempting."),
    ("Running a competition", "Publish the motions a week before for prepared rounds and an hour before for impromptu rounds. Brief judges together before the first round. Keep a printed copy of the draw in case the projector fails, because it will."),
    ("Handing over", "In May, write down what you wish you had been told in September and give it to whoever takes your role. Then add it to this handbook."),
]


def make_cut_short():
    container = (
        '<?xml version="1.0"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
        '<rootfiles><rootfile full-path="EPUB/package.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
    items, refs, navlis = [], [], []
    for i, (title, _) in enumerate(HANDBOOK, 1):
        items.append('<item id="s%d" href="section%d.xhtml" media-type="application/xhtml+xml"/>' % (i, i))
        refs.append('<itemref idref="s%d"/>' % i)
        navlis.append('<li><a href="section%d.xhtml">%s</a></li>' % (i, title))
    opf = (
        '<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
        '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Committee Handbook</dc:title>'
        '<dc:creator>Westbrook Debating Union</dc:creator><dc:language>en-GB</dc:language>'
        '<dc:identifier id="id">urn:uuid:9d9d1c2e-2222-4a4a-8c8c-0b0b0b0b0b0b</dc:identifier>'
        '<meta property="dcterms:modified">2026-09-20T12:00:00Z</meta></metadata>'
        '<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
        + "".join(items) + '</manifest><spine>' + "".join(refs) + '</spine></package>')
    nav = ('<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">'
           '<head><title>Contents</title></head><body><nav epub:type="toc"><ol>' + "".join(navlis) + '</ol></nav></body></html>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        zwrite(z, "mimetype", "application/epub+zip", compress=False)
        zwrite(z, "META-INF/container.xml", container)
        zwrite(z, "EPUB/package.opf", opf)
        zwrite(z, "EPUB/nav.xhtml", nav)
        for i, (title, text) in enumerate(HANDBOOK, 1):
            filler = " ".join(text for _ in range(3))
            zwrite(z, "EPUB/section%d.xhtml" % i,
                   '<?xml version="1.0" encoding="utf-8"?>\n<html xmlns="http://www.w3.org/1999/xhtml"><head><title>%s</title></head>'
                   '<body><h1>%s</h1><p>%s</p><p>%s</p></body></html>' % (title, title, text, filler))
    data = buf.getvalue()
    # the download stopped inside the fourth section: no central directory survives
    cut = data.index(b"EPUB/section4.xhtml") + 330
    return data[:cut]


# ---------------------------------------------------------------- 9. Markdown notes

def make_seminar_md():
    return """# Seminar questions, week 7

These are the questions to prepare before Thursday. Bring a one-page answer to **one** of them.

## Prices and fairness

1. Why do customers accept a price rise blamed on costs but not one blamed on demand?
2. Is a smaller bar at the same price a price rise? Would *you* notice?

## The small shop case

A shop that sets every price itself can move faster than a chain, but it also has more to lose from one angry regular.

> "Customers forgive a price. They do not forgive a surprise."

- Read the lecture notes, section 2.
- Try the worked example with your own numbers.

---

See the reading pack for the article on cold batteries, which is there as an example of clear writing rather than economics.
"""


def main():
    os.makedirs(OUT, exist_ok=True)
    files = {
        "kindle-said-no.epub": make_kindle_said_no(),
        "old-favourite.mobi": make_old_favourite(),
        "lecture-notes.docx": make_lecture_notes(),
        "povidka-cp1250.txt": make_povidka(),
        "saved-article.html": make_saved_article().encode("utf-8"),
        "ridge-notes.fb2": make_ridge_notes().encode("utf-8"),
        "shop-locked.epub": make_shop_locked(),
        "cut-short.epub": make_cut_short(),
        "seminar-questions.md": make_seminar_md().encode("utf-8"),
    }
    for name, data in files.items():
        with open(os.path.join(OUT, name), "wb") as f:
            f.write(data)
        print("%-24s %7d bytes" % (name, len(data)))


if __name__ == "__main__":
    sys.exit(main())
