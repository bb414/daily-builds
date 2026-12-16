"""Makes every sample file from scratch, the same way each time.

The lido, its staff, its sessions and all its links are invented, and every
address is on example.org, which is reserved for examples.

    python tools/make_samples.py
"""
import io
import math
import pathlib
import random
import sys
import zipfile

import numpy as np
import pypdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "companion"))

from quietzone import draw, encode, pdf, sheets  # noqa: E402

OUT = ROOT / "samples"
BASE = "https://example.org/wexcombe-lido/"
NAVY = (11, 46, 74)
RNG = np.random.default_rng(20261216)
random.seed(20261216)


def font(size, bold=True):
    return ImageFont.truetype(str(ROOT / "vendor" / "fonts" / ("Jost-700.ttf" if bold else "Jost-500.ttf")), size)


def code_picture(text, scale, level="M", quiet=4, ink="#0b2e4a", paper="#ffffff"):
    return draw.code_image(encode.make_code(text, level=level), scale, quiet=quiet, ink=ink, paper=paper).convert("RGB")


def centred(d, text, y, size, width, fill, bold=True):
    f = font(size, bold)
    d.text(((width - d.textlength(text, font=f)) / 2, y), text, font=f, fill=fill)


def poster(title, lines, text, ground, ink, accent, width=900, height=1270, code=420, quiet=4):
    """A plain printed notice with one code on it."""
    im = Image.new("RGB", (width, height), ground)
    d = ImageDraw.Draw(im)
    for k in range(5):
        pts = [(x, 150 + k * 22 + 11 * math.sin(x / 52 + k)) for x in range(0, width + 10, 10)]
        d.line(pts, fill=accent, width=7)
    centred(d, title, 290, 104, width, ink)
    for i, line in enumerate(lines):
        centred(d, line, 420 + i * 56, 46, width, ink, bold=False)
    made = encode.make_code(text)
    scale = max(1, code // (made.size + 2 * quiet))
    q = code_picture(text, scale, quiet=quiet, ink="#%02x%02x%02x" % ink)
    im.paste(q, ((width - q.width) // 2, height - q.height - 110))
    return im


def place(board, picture, corners, shadow=14):
    """Pins a flat picture to the board in perspective, with its shadow."""
    w, h = picture.size
    src = [(0, 0), (w, 0), (w, h), (0, h)]
    rows, vals = [], []
    for (x, y), (u, v) in zip(corners, src):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        vals += [u, v]
    coeffs = np.linalg.solve(np.array(rows, float), np.array(vals, float))
    layer = picture.convert("RGBA").transform(board.size, Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    mask = Image.new("L", (w, h), 255).transform(board.size, Image.PERSPECTIVE, coeffs, Image.BICUBIC)
    dark = Image.new("L", board.size, 0)
    dark.paste(mask.point(lambda v: v * 0.45), (shadow, shadow))
    board.paste((20, 26, 30), (0, 0), dark.filter(ImageFilter.GaussianBlur(shadow * 0.8)))
    board.paste(layer, (0, 0), mask)


def speckle(size, base, spread, grain):
    """A cork-like or plaster-like ground."""
    w, h = size
    fine = RNG.normal(0, spread, (h // grain + 1, w // grain + 1, 1))
    im = Image.fromarray(np.clip(np.array(base) + fine * np.array([1, 0.9, 0.75]), 0, 255).astype(np.uint8))
    return im.resize((im.width * grain, im.height * grain), Image.BILINEAR).crop((0, 0, w, h))


def camera(im, shade=0.35, noise=5.0, blur=0.8):
    """Uneven light, lens softness and grain."""
    a = np.asarray(im.filter(ImageFilter.GaussianBlur(blur)), float)
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    light = 1.04 - shade * (x / w * 0.75 + y / h * 0.25)
    a = a * light[..., None] + RNG.normal(0, noise, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def save_jpeg(im, path, quality, exif=None):
    im.save(path, "JPEG", quality=quality, optimize=True, **({"exif": exif} if exif else {}))


def noticeboard():
    """Three notices photographed at a slant: one sound, one that goes through
    a short link, one with no margin and a corner torn off."""
    board = speckle((1500, 1125), (176, 124, 78), 22, 3)
    lanes = poster("Lane swimming", ["Every morning, 6.30 to 9", "Bring a pound for the locker"], BASE + "lanes", (147, 219, 218), NAVY, (245, 252, 252))
    place(board, lanes, [(92, 120), (520, 78), (545, 700), (104, 762)])
    gala = poster("Summer gala", ["Saturday 12 June, from 2", "Races, cake, a brass band"], "https://bit.ly/wexcombe-gala-sample", (215, 38, 30), (255, 255, 255), (255, 214, 92), code=430)
    d = ImageDraw.Draw(gala)
    q = code_picture("https://bit.ly/wexcombe-gala-sample", 12, ink="#0b2e4a")
    d.rectangle([(900 - q.width) // 2 - 6, 1270 - q.height - 116, (900 + q.width) // 2 + 6, 1270 - 104], fill=(255, 255, 255))
    gala.paste(q, ((900 - q.width) // 2, 1270 - q.height - 110))
    place(board, gala, [(600, 70), (992, 96), (1004, 664), (596, 660)])
    lost = poster("Lost property", ["Goggles, one flipper,", "a very good umbrella"], BASE + "lost-property", (250, 250, 247), NAVY, (108, 202, 208), code=470, quiet=0)
    place(board, lost, [(1075, 128), (1440, 160), (1428, 704), (1066, 690)])
    d = ImageDraw.Draw(board)
    d.polygon([(1430, 708), (1262, 702), (1318, 668), (1326, 632), (1376, 612), (1390, 566), (1433, 548)], fill=(171, 120, 76))
    note = Image.new("RGB", (420, 240), (255, 236, 130))
    nd = ImageDraw.Draw(note)
    nd.text((30, 40), "Pool closed Tuesday.", font=font(34, False), fill=(40, 44, 60))
    nd.text((30, 100), "The heron is back.", font=font(34, False), fill=(40, 44, 60))
    place(board, note, [(640, 800), (1000, 780), (1010, 985), (652, 1004)], shadow=9)
    d = ImageDraw.Draw(board)
    for x, y, c in [(306, 112, (215, 38, 30)), (796, 96, (245, 250, 250)), (1258, 158, (11, 46, 74)), (820, 806, (215, 38, 30))]:
        d.ellipse([x - 5, y - 2, x + 19, y + 22], fill=(60, 44, 34))
        d.ellipse([x - 11, y - 11, x + 11, y + 11], fill=c)
        d.ellipse([x - 7, y - 8, x - 1, y - 2], fill=tuple(min(255, v + 70) for v in c))
    return camera(board)


def table_list():
    """A list of notices the way a real spreadsheet exports it: a title row,
    blank rows, a wrapped Outlook link, tracking, a slip of the mouse."""
    rows = [
        "Wexcombe Lido notices,,,,",
        ",,,,",
        "Where it goes,Sign-up link,Line under the code,Copies,Checked by",
        'Reception desk,https://example.org/wexcombe-lido/join,Scan to join,2,NH',
        '"Changing rooms, left",example.org/wexcombe-lido/lost-property,Lost something?,3,NH',
        "Lane 1 board,https://example.org/wexcombe-lido/lanes?utm_source=poster&utm_medium=print&utm_campaign=lanes-2027,Book your lane,1,",
        "Lane 2 board,https://example.org/wexcombe-lido/lanes?lane=2,Book your lane,1,",
        "Lane 3 board,https://example.org/wexcombe-lido/lanes?lane=2,Book your lane,1,",
        "Café counter,https://eur03.safelinks.protection.outlook.com/?url=https%3A%2F%2Fexample.org%2Fwexcombe-lido%2Fcafe-menu&data=05%7C02%7Csample,See today’s menu,4,DO",
        "Sauna door,https://example.org/wexcombe-lido/sauna,20 minutes each,1,DO",
        "Sundial lawn,,Yoga at seven,1,",
        ",,,,",
        "First aid room,07700 900482,Call the duty manager,1,NH",
        "Cycle racks,https://bit.ly/wexcombe-bikes-sample,Report a problem,1,",
        "Teacher’s locker,https://example.org/wexcombe-lido/lessons/register?group=tadpoles,Registers,1,DO",
        "Gala noticeboard,https://docs.google.com/forms/d/1sampleSAMPLEsample/edit,Enter a race,2,DO",
        "Boiler house,https://example.org/wexcombe-lido/readings,Log the readings,1,NH",
    ]
    return ("﻿" + "\r\n".join(rows) + "\r\n").encode("utf-8")


def workbook():
    """The same idea as an Excel file, with links hidden behind words."""
    sheet = [["Session", "Coach", "Register", "Copies"], ["Tadpoles", "Ivo", "Open register", 1], ["Frogs", "Ivo", "Open register", 1], ["Masters", "Priya", "Open register", 2], ["Aqua fit", "Lowri", "Open register", 1]]
    links = [(i + 2, BASE + "lessons/register?group=" + row[0].lower().replace(" ", "-")) for i, row in enumerate(sheet[1:])]
    cell = lambda r, c, v: '<c r="%s%d"%s>%s</c>' % ("ABCD"[c], r, "" if isinstance(v, int) else ' t="inlineStr"', "<v>%d</v>" % v if isinstance(v, int) else "<is><t>%s</t></is>" % v)
    body = "".join('<row r="%d">%s</row>' % (r, "".join(cell(r, c, v) for c, v in enumerate(row))) for r, row in enumerate(sheet, 1))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    rel = '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>'
    kind = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    parts = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
        "_rels/.rels": rel % ('<Relationship Id="rId1" Type="%sofficeDocument" Target="xl/workbook.xml"/>' % kind),
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8"?><workbook %s><sheets><sheet name="Registers" sheetId="1" r:id="rId1"/></sheets></workbook>' % ns,
        "xl/_rels/workbook.xml.rels": rel % ('<Relationship Id="rId1" Type="%sworksheet" Target="worksheets/sheet1.xml"/>' % kind),
        "xl/worksheets/sheet1.xml": '<?xml version="1.0" encoding="UTF-8"?><worksheet %s><sheetData>%s</sheetData><hyperlinks>%s</hyperlinks></worksheet>' % (ns, body, "".join('<hyperlink ref="C%d" r:id="rId%d"/>' % (r, i) for i, (r, _) in enumerate(links, 1))),
        "xl/worksheets/_rels/sheet1.xml.rels": rel % "".join('<Relationship Id="rId%d" Type="%shyperlink" Target="%s" TargetMode="External"/>' % (i, kind, u) for i, (_, u) in enumerate(links, 1)),
    }
    return zipped(parts)


def zipped(parts):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in parts.items():
            info = zipfile.ZipInfo(name, (2026, 12, 16, 9, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, content)
    return out.getvalue()


def window_sticker():
    """A light-on-dark sticker, photographed from inside the window (so back to
    front) with the phone held sideways."""
    pane = speckle((1200, 900), (118, 150, 160), 9, 5)
    sticker = Image.new("RGB", (520, 620), NAVY)
    d = ImageDraw.Draw(sticker)
    centred(d, "Book a lane", 26, 62, 520, (255, 255, 255))
    q = code_picture(BASE + "lanes", 12, ink="#f5fcfc", paper="#0b2e4a")
    sticker.paste(q, ((520 - q.width) // 2, 118))
    place(pane, sticker.transpose(Image.FLIP_LEFT_RIGHT), [(350, 130), (812, 168), (790, 742), (330, 690)], shadow=0)
    glare = Image.new("L", pane.size, 0)
    ImageDraw.Draw(glare).polygon([(300, 0), (520, 0), (960, 900), (740, 900)], fill=70)
    pane.paste((255, 255, 255), (0, 0), glare.filter(ImageFilter.GaussianBlur(30)))
    turned = camera(pane, shade=0.2, noise=4).rotate(90, expand=True)
    exif = Image.Exif()
    exif[0x0112] = 6
    return turned, exif


def low_quality():
    """The only copy left of an old code: tiny, squashed and saved too often."""
    im = Image.new("RGB", (200, 200), (255, 255, 255))
    q = code_picture(BASE + "history/1934-opening", 4)
    im.paste(q.resize((118, 118), Image.BICUBIC), (41, 34))
    for quality in (38, 30, 34):
        b = io.BytesIO()
        im.save(b, "JPEG", quality=quality)
        im = Image.open(io.BytesIO(b.getvalue())).convert("RGB")
    return im


def gala_poster():
    """An A3 poster as a designer would send it, with one good code, one far
    too small to read from where people stand, and a second page without any."""
    book = pdf.PdfWriter(pdf.load_fonts(), "Wexcombe Lido summer gala")
    page = book.add_page(297, 420)
    page.rect(0, 0, 297, 420, "#d7261e")
    for k in range(6):
        y = 196 + k * 9
        page.path([("M", 0, y)] + [("L", x, y + 4 * math.sin(x / 17 + k)) for x in range(0, 301, 3)]
                  + [("L", x, y + 3 + 4 * math.sin(x / 17 + k)) for x in range(300, -3, -3)] + [("Z",)], "#ffd65c", 0, 0, 1)
    for weight, size, words, y in ((700, 41, "Summer gala", 80), (500, 16, "Wexcombe Lido, Saturday 12 June", 112), (500, 16, "Races from 2. Brass band from 4.", 136)):
        page.text(weight, size, words, 24, y, "#ffffff")

    def put(words, x, y, mm):
        made = draw.draw_code(encode.make_code(words))
        sheets.put_code(page, made, x, y, mm / made.modules * made.span)

    put(BASE + "gala/enter", 24, 286, 88)
    page.text(700, 15, "Enter a race", 142, 320, "#ffffff")
    page.text(500, 10.5, "Entries close on Sunday 6 June", 142, 336, "#ffffff")
    page.text(500, 10.5, "or ask at the desk", 142, 350, "#ffffff")
    put("https://bit.ly/wexcombe-raffle-sample", 252, 384, 14)
    page.text(500, 7, "Raffle", 230, 396, "#ffffff")
    page = book.add_page(297, 420)
    page.rect(0, 0, 297, 420, "#ffffff")
    page.text(700, 34, "Order of the day", 24, 62, "#062b45")
    for i, words in enumerate(("2.00  Tadpoles, one width", "2.30  Masters, 400 metres", "3.15  Inflatable crocodile relay", "4.00  Band, cake, prizes")):
        page.text(500, 17, words, 24, 100 + i * 24, "#062b45")
    return book.finish()


def locked(raw):
    book = pypdf.PdfWriter(clone_from=io.BytesIO(raw))
    book.encrypt("heron", algorithm="RC4-128")
    out = io.BytesIO()
    book.write(out)
    return out.getvalue()


def letter_with_picture():
    """A Word file with the code pasted in as a picture."""
    b = io.BytesIO()
    code_picture("WIFI:T:WPA;S:Wexcombe Lido Guest;P:cold-water-2027;;", 8).save(b, "PNG")
    word = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    parts = {
        "[Content_Types].xml": b'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="png" ContentType="image/png"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>',
        "_rels/.rels": b'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>',
        "word/_rels/document.xml.rels": b'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/></Relationships>',
        "word/document.xml": ('<?xml version="1.0" encoding="UTF-8"?><w:document %s xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><w:body><w:p><w:r><w:t>Guest Wi-Fi for the upstairs room. Scan to join.</w:t></w:r></w:p><w:p><w:r><w:drawing><wp:inline><wp:extent cx="1620000" cy="1620000"/><wp:docPr id="1" name="Code"/><a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr><pic:cNvPr id="1" name="Code"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rId1"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="1620000" cy="1620000"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p></w:body></w:document>' % word).encode(),
        "word/media/image1.png": b.getvalue(),
    }
    return zipped(parts)


def main():
    awkward = OUT / "awkward"
    awkward.mkdir(parents=True, exist_ok=True)
    board = noticeboard()
    save_jpeg(board.resize((1200, 900), Image.LANCZOS), OUT / "noticeboard.jpg", 76)
    (OUT / "lido-notices.csv").write_bytes(table_list())
    (OUT / "class-registers.xlsx").write_bytes(workbook())
    poster_pdf = gala_poster()
    (OUT / "gala poster.pdf").write_bytes(poster_pdf)
    (awkward / "locked poster (password is heron).pdf").write_bytes(locked(poster_pdf))
    (awkward / "poster cut short.pdf").write_bytes(poster_pdf[: len(poster_pdf) // 3])
    (awkward / "wifi notice.docx").write_bytes(letter_with_picture())
    sticker, exif = window_sticker()
    save_jpeg(sticker, awkward / "window sticker from inside.jpg", 84, exif)
    save_jpeg(low_quality(), awkward / "only copy left.jpg", 60)
    for p in sorted(OUT.rglob("*")):
        if p.is_file():
            print(p.relative_to(ROOT), p.stat().st_size)


if __name__ == "__main__":
    main()
