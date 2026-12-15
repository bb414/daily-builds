"""Make the sample files: an invented applicant's supporting documents, in the awkward shapes real
ones arrive in. Everything is drawn from scratch with a fixed seed, so running this again gives the
same pictures. Needs Pillow, numpy and reportlab (only for making samples, not for the tool).

    python tools/make_samples.py
"""
import io
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4, landscape, letter
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'samples'
FONTS = ROOT / 'vendor' / 'fonts'
RNG = np.random.default_rng(20261215)
NAME = 'Tereza Malinová'
UNI = 'University of Fernmoor'


def font(size, bold=False):
    return ImageFont.truetype(str(FONTS / ('HankenGrotesk-bold.ttf' if bold else 'HankenGrotesk-text.ttf')), size)


# ---- scans --------------------------------------------------------------------------------------

def paper(w, h, tint=(249, 248, 244), grain=4.0):
    """A sheet as a scanner sees it: a faint tint, grain, and a shadow down one edge."""
    base = np.ones((h, w, 3), np.float32) * np.array(tint, np.float32)
    coarse = RNG.normal(0, 1.6, (h // 24 + 2, w // 24 + 2, 1)).astype(np.float32)
    soft = np.asarray(Image.fromarray((coarse[:, :, 0] * 20 + 128).clip(0, 255).astype(np.uint8)).resize((w, h), Image.BICUBIC), np.float32)
    base += ((soft - 128) / 20)[:, :, None]
    base += RNG.normal(0, grain, (h, w, 1)).astype(np.float32)
    edge = np.linspace(0, 1, w, dtype=np.float32)
    base -= (np.exp(-edge * 60) * 46)[None, :, None]
    return base


def printed(base, draw_fn, blur=0.6):
    """Print ink onto the paper, slightly soft, the way a scan comes out."""
    h, w = base.shape[:2]
    ink = Image.new('RGB', (w, h), 'white')
    draw_fn(ImageDraw.Draw(ink), w, h)
    ink = np.asarray(ink.filter(ImageFilter.GaussianBlur(blur)), np.float32) / 255
    return Image.fromarray((base * ink).clip(0, 255).astype(np.uint8))


MODULES_1 = [('Introduction to Geography', 72), ('Statistics for Ecologists', 74), ('Soils and Landforms', 68), ('Rivers and Floodplains', 71), ('Cities and Migration', 66),
             ('Field Methods', 69), ('Climate Systems', 70), ('Mapping with Python', 78)]
MODULES_2 = [('River Restoration', 73), ('Remote Sensing and Satellites', 81), ('Woodland Ecology', 70), ('Flood Forecasting', 76), ('Dissertation', 79)]


def transcript_front(d, w, h):
    s = w / 1654
    f = lambda n, b=False: font(int(n * s), b)  # noqa: E731
    d.text((150 * s, 150 * s), UNI, font=f(54, True), fill=(38, 52, 92))
    d.text((150 * s, 224 * s), 'Academic Registry', font=f(30), fill=(60, 60, 70))
    d.line((150 * s, 290 * s, w - 150 * s, 290 * s), fill=(38, 52, 92), width=int(5 * s))
    d.text((150 * s, 340 * s), 'Transcript of academic record', font=f(44, True), fill=(20, 20, 24))
    rows = [('Student', NAME), ('Student number', '204417'), ('Programme', 'BSc Geography with Ecology'), ('Dates of study', 'September 2024 to June 2026'), ('Language of study', 'English')]
    for i, (a, b) in enumerate(rows):
        y = (430 + i * 50) * s
        d.text((150 * s, y), a, font=f(28), fill=(90, 90, 96))
        d.text((480 * s, y), b, font=f(28, True), fill=(20, 20, 24))
    y = 740
    d.rectangle((150 * s, y * s, w - 150 * s, (y + 56) * s), fill=(222, 228, 240))
    for x, t in ((170, 'Year 1 and 2 modules'), (1010, 'Credits'), (1230, 'Mark'), (1370, 'Grade')):
        d.text((x * s, (y + 12) * s), t, font=f(26, True), fill=(30, 36, 60))
    for i, (m, mark) in enumerate(MODULES_1 + [('Plant Identification', 67), ('Population Ecology', 64), ('Coasts and Estuaries', 69), ('Upland Field Course', 75)]):
        yy = (y + 76 + i * 54) * s
        d.text((170 * s, yy), m, font=f(27), fill=(24, 24, 28))
        d.text((1030 * s, yy), '15', font=f(27), fill=(24, 24, 28))
        d.text((1240 * s, yy), str(mark), font=f(27), fill=(24, 24, 28))
        d.text((1370 * s, yy), 'First' if mark >= 70 else '2:1', font=f(27), fill=(24, 24, 28))
        d.line((150 * s, yy + 44 * s, w - 150 * s, yy + 44 * s), fill=(196, 200, 210), width=max(1, int(1.5 * s)))
    d.text((150 * s, 1540 * s), 'Marks are out of 100. The pass mark is 40. First class is 70 and above.', font=f(25), fill=(70, 70, 76))
    d.text((150 * s, 1580 * s), 'This transcript is issued by the Academic Registry and continues overleaf.', font=f(25), fill=(70, 70, 76))
    d.ellipse((1120 * s, 1760 * s, 1400 * s, 2040 * s), outline=(150, 38, 60), width=int(7 * s))
    d.ellipse((1146 * s, 1786 * s, 1374 * s, 2014 * s), outline=(150, 38, 60), width=int(3 * s))
    d.text((1185 * s, 1858 * s), 'REGISTRY', font=f(32, True), fill=(150, 38, 60))
    d.text((1188 * s, 1904 * s), '26 JUN 2026', font=f(27), fill=(150, 38, 60))
    d.text((150 * s, 1880 * s), 'P. Aldous', font=f(46), fill=(30, 40, 110))
    d.line((150 * s, 1950 * s, 620 * s, 1950 * s), fill=(90, 90, 96), width=int(2 * s))
    d.text((150 * s, 1964 * s), 'Academic Registrar', font=f(25), fill=(70, 70, 76))


def transcript_table(d, w, h):
    """The final-year page is a wide table, printed landscape."""
    s = w / 2339
    f = lambda n, b=False: font(int(n * s), b)  # noqa: E731
    d.text((160 * s, 150 * s), 'Final year modules and classification', font=f(46, True), fill=(20, 20, 24))
    d.text((160 * s, 220 * s), f'{NAME}, student number 204417', font=f(30), fill=(70, 70, 76))
    heads = ((180, 'Module'), (900, 'Credits'), (1080, 'Coursework'), (1320, 'Exam'), (1500, 'Final mark'), (1740, 'Class average'), (2010, 'Grade'))
    d.rectangle((160 * s, 310 * s, w - 160 * s, 370 * s), fill=(222, 228, 240))
    for x, t in heads:
        d.text((x * s, 322 * s), t, font=f(27, True), fill=(30, 36, 60))
    for i, (m, mark) in enumerate(MODULES_2):
        y = (396 + i * 66) * s
        cells = (m, '30' if m == 'Dissertation' else '15', str(mark + 2), str(mark - 2) if m != 'Dissertation' else 'none', str(mark), str(mark - 11), 'First')
        for (x, _), c in zip(heads, cells):
            d.text((x * s, y), c, font=f(29), fill=(24, 24, 28))
        d.line((160 * s, y + 52 * s, w - 160 * s, y + 52 * s), fill=(196, 200, 210), width=max(1, int(1.5 * s)))
    notes = ['Average over the final year: 76.3. Average over the whole degree, weighted 40 to 60: 73.9.', 'Award: Bachelor of Science with First Class Honours, conferred on 14 July 2026.',
             'The class average is the mean mark of every student who took the module in the same year.', 'No marks have been adjusted for extenuating circumstances.']
    for i, t in enumerate(notes):
        d.text((160 * s, (800 + i * 52) * s), t, font=f(29), fill=(40, 40, 46))
    d.text((160 * s, 1130 * s), 'End of transcript', font=f(29, True), fill=(20, 20, 24))


def jpeg(img, quality, **kw):
    b = io.BytesIO()
    img.save(b, 'JPEG', quality=quality, **kw)
    return b.getvalue()


def pdf_of_jpegs(pages, title):
    """A PDF the way a flatbed scanner writes one: a picture per page, nothing else."""
    objs = ['<</Type/Catalog/Pages 2 0 R>>', None]
    streams = {}
    kids = []
    for data, w, h, dpi in pages:
        n = len(objs) + 1
        W, H = w * 72 / dpi, h * 72 / dpi
        objs.append(f'<</Type/Page/Parent 2 0 R/MediaBox[0 0 {W:.2f} {H:.2f}]/Resources<</XObject<</Im0 {n + 2} 0 R>>>>/Contents {n + 1} 0 R>>')
        streams[n + 1] = ('', f'q {W:.2f} 0 0 {H:.2f} 0 0 cm /Im0 Do Q'.encode())
        objs.append(None)
        streams[n + 2] = (f'/Type/XObject/Subtype/Image/Width {w}/Height {h}/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode', data)
        objs.append(None)
        kids.append(f'{n} 0 R')
    objs[1] = f'<</Type/Pages/Count {len(kids)}/Kids[{" ".join(kids)}]>>'
    objs.append(f'<</Title({title})/Producer(Desk scanner)>>')
    out, offs = b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n', []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        if i in streams:
            d, data = streams[i]
            out += f'{i} 0 obj\n<<{d}/Length {len(data)}>>\nstream\n'.encode() + data + b'\nendstream\nendobj\n'
        else:
            out += f'{i} 0 obj\n{o}\nendobj\n'.encode('latin-1')
    x = len(out)
    out += f'xref\n0 {len(objs) + 1}\n0000000000 65535 f \n'.encode() + b''.join(f'{o:010d} 00000 n \n'.encode() for o in offs)
    return out + f'trailer\n<</Size {len(objs) + 1}/Root 1 0 R/Info {len(objs)} 0 R>>\nstartxref\n{x}\n%%EOF\n'.encode()


def transcript():
    w, h = 1654, 2339                                     # A4 at 200 dpi
    front = printed(paper(w, h), transcript_front)
    back = Image.fromarray(paper(w, h, grain=2.4).clip(0, 255).astype(np.uint8))
    table = printed(paper(h, w), transcript_table).rotate(90, expand=True)      # fed in on its side
    return pdf_of_jpegs([(jpeg(front, 89), w, h, 200), (jpeg(back, 60), w, h, 200), (jpeg(table, 89), w, h, 200)], 'scan0047')


# ---- a phone photo of the certificate ------------------------------------------------------------

def certificate(w, h):
    img = Image.new('RGB', (w, h), (246, 243, 232))
    d = ImageDraw.Draw(img)
    s = w / 1500
    f = lambda n, b=False: font(int(n * s), b)  # noqa: E731
    for i, width in ((40, 10), (64, 3)):
        d.rectangle((i * s, i * s, w - i * s, h - i * s), outline=(38, 62, 110), width=int(width * s))
    mid = lambda y, t, n, b=False, c=(24, 26, 40): d.text((w / 2, y * s), t, font=f(n, b), fill=c, anchor='mm')  # noqa: E731
    cx, cy = w / 2, 210 * s
    d.polygon([(cx - 60 * s, cy - 74 * s), (cx + 60 * s, cy - 74 * s), (cx + 60 * s, cy + 16 * s), (cx, cy + 84 * s), (cx - 60 * s, cy + 16 * s)], fill=(38, 62, 110))
    d.polygon([(cx - 60 * s, cy - 30 * s), (cx + 60 * s, cy - 30 * s), (cx + 60 * s, cy), (cx - 60 * s, cy)], fill=(214, 178, 84))
    mid(360, UNI, 68, True, (38, 62, 110))
    mid(450, 'This is to certify that', 34)
    mid(540, NAME, 64, True)
    mid(630, 'having satisfied the examiners was admitted to the degree of', 34)
    mid(716, 'Bachelor of Science', 54, True)
    mid(790, 'with First Class Honours in Geography with Ecology', 38)
    mid(866, '14 July 2026', 34)
    d.text((170 * s, 940 * s), 'M. Harcastle', font=f(44), fill=(30, 40, 110))
    d.line((170 * s, 1000 * s, 520 * s, 1000 * s), fill=(80, 80, 90), width=int(2 * s))
    d.text((170 * s, 1008 * s), 'Vice-Chancellor', font=f(26), fill=(70, 70, 80))
    d.ellipse((w - 400 * s, 880 * s, w - 210 * s, 1070 * s), fill=(176, 40, 58))
    d.ellipse((w - 376 * s, 904 * s, w - 234 * s, 1046 * s), outline=(226, 150, 150), width=int(4 * s))
    return img


def photo():
    """The certificate on a green desk mat, a little crooked, held the way people hold a phone."""
    W, H = 2560, 1920
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    mat = np.stack([46 + 10 * np.sin(xx / 300), 96 + 12 * np.cos(yy / 260), 84 + 8 * np.sin((xx + yy) / 420)], -1)
    for g in range(0, W, 128):
        mat[:, g:g + 3] += 26
    for g in range(0, H, 128):
        mat[g:g + 3, :] += 26
    scene = Image.fromarray(mat.clip(0, 255).astype(np.uint8))
    cert = certificate(2150, 1612)
    corners = [(212, 150), (2388, 188), (2352, 1782), (176, 1738)]
    src = [(0, 0), (cert.width, 0), (cert.width, cert.height), (0, cert.height)]
    rows = []
    for (x, y), (u, v) in zip(corners, src):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    coef = np.linalg.solve(np.array(rows, float), np.array([c for p in src for c in p], float))
    warped = cert.transform((W, H), Image.PERSPECTIVE, coef, Image.BICUBIC)
    mask = Image.new('L', cert.size, 255).transform((W, H), Image.PERSPECTIVE, coef, Image.BICUBIC)
    shadow = Image.new('L', (W, H), 0)
    ImageDraw.Draw(shadow).polygon([(x + 16, y + 22) for x, y in corners], fill=120)
    scene = Image.composite(Image.new('RGB', (W, H), (12, 30, 28)), scene, shadow.filter(ImageFilter.GaussianBlur(16)))
    scene.paste(warped, (0, 0), mask)
    a = np.asarray(scene, np.float32)
    light = 1.06 - 0.26 * ((xx / W - 0.22) ** 2 + (yy / H - 0.2) ** 2)
    a = a * light[:, :, None] + RNG.normal(0, 4.2, a.shape).astype(np.float32)
    img = Image.fromarray(a.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.5)).rotate(90, expand=True)     # the sensor's way up
    exif = Image.Exif()
    exif[0x0112] = 6                                      # "turn me clockwise to view"
    exif[0x010F] = 'Invented Phones'
    exif[0x0110] = 'Model Nine'
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = 'N', (50.0, 51.0, 36.0), 'W', (0.0, 5.0, 12.0)
    return jpeg(img, 90, exif=exif, subsampling=2)


# ---- typed documents -----------------------------------------------------------------------------

def lines(c, x, y, items, size=10.5, lead=15, face='Helvetica'):
    for t in items:
        bold = t.startswith('#')
        c.setFont('Helvetica-Bold' if bold else face, size + (2 if bold else 0))
        c.drawString(x, y, t.lstrip('#'))
        y -= lead + (4 if bold else 0)
    return y


def wrap(c, text, width, size=10.5, face='Helvetica'):
    out, line = [], ''
    for w in text.split():
        t = f'{line} {w}'.strip()
        if c.stringWidth(t, face, size) > width:
            out.append(line)
            line = w
        else:
            line = t
    return out + [line]


def cv():
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=letter, invariant=1)    # somebody's template was set to US Letter
    W, H = letter
    c.setTitle('Curriculum vitae')
    c.setFont('Helvetica-Bold', 22)
    c.drawString(64, H - 72, NAME)
    c.setFont('Helvetica', 10)
    c.drawString(64, H - 90, 'tereza.malinova@example.org    07700 900 417    Fernmoor')
    c.line(64, H - 98, W - 64, H - 98)
    y = H - 124
    blocks = [('Education', ['BSc Geography with Ecology, First Class Honours, University of Fernmoor, 2024 to 2026', 'Dissertation: how hill farms decide which hedges are worth keeping (79)', 'Saltmarsh College, 2022 to 2024: Biology A, Geography A, German B']),
              ('Experience', ['Operations assistant, Pebble Lane Bakery, 2025 to 2026', '   Rebuilt the weekly order sheet so three shops could share one delivery', '   Cut unsold bread from 14% to 9% of the bake over two terms', 'Student caller, University of Fernmoor, 2024 to 2025', '   Spoke to 340 graduates and wrote the guide new callers are trained with']),
              ('Projects', ['Mapped 62 km of hedgerow with two other students and put the map online', 'Ran a weekend plant survey for 24 volunteers on four sites']),
              ('Languages', ['Czech (first language), English (C1), German (B1)'])]
    for head, items in blocks:
        y = lines(c, 64, y, ['#' + head] + items) - 12
    c.showPage()
    y = lines(c, 64, H - 72, ['#Volunteering', 'Treasurer, Fernmoor Hillwalking Society, 2025 to 2026', '   Kept the accounts for 90 members and closed the year 210 pounds ahead', 'Homework club volunteer, Saltmarsh Library, 2023 to 2024', '',
                              '#Skills', 'Excel and Google Sheets: pivot tables, lookups, charts people can read', 'Python: cleaning data with pandas, simple forecasts, tests', 'Writing: committee papers, two published articles in the student paper', '', '#Referees', 'Dr Ifeoma Okafor and Johan Lindqvist. Their letters are enclosed.'])
    c.showPage()
    c.showPage()                                          # the stray empty page every template seems to grow
    c.save()
    return b.getvalue()


def english():
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=landscape(A4), invariant=1)
    W, H = landscape(A4)
    c.setTitle('Result')
    c.setFillColorRGB(0.08, 0.36, 0.42)
    c.rect(0, H - 92, W, 92, stroke=0, fill=1)
    c.setFillColorRGB(1, 1, 1)
    c.setFont('Helvetica-Bold', 24)
    c.drawString(56, H - 56, 'English language certificate')
    c.setFont('Helvetica', 12)
    c.drawRightString(W - 56, H - 54, 'Harbour English Tests')
    c.setFillColorRGB(0.1, 0.1, 0.12)
    for i, (a, t) in enumerate((('Candidate', NAME), ('Test date', '9 May 2026'), ('Reference', 'HET-5530-182'))):
        c.setFont('Helvetica', 11)
        c.drawString(56, H - 132 - i * 20, a)
        c.setFont('Helvetica-Bold', 11)
        c.drawString(150, H - 132 - i * 20, t)
    for i, (a, n) in enumerate((('Listening', '7.5'), ('Reading', '8.0'), ('Writing', '7.0'), ('Speaking', '7.5'), ('Overall', '7.5'))):
        x = 56 + i * 148
        c.setStrokeColorRGB(0.08, 0.36, 0.42)
        c.setLineWidth(2 if a == 'Overall' else 0.8)
        c.rect(x, H - 320, 132, 92)
        c.setFont('Helvetica', 12)
        c.drawString(x + 12, H - 250, a)
        c.setFont('Helvetica-Bold', 30)
        c.drawString(x + 12, H - 300, n)
    lines(c, 56, H - 370, ['Scores run from 1 to 9. The overall score is the average of the four papers, rounded to the nearest half.', 'Results can be confirmed for two years after the test date by quoting the reference above.'])
    c.setFont('Helvetica', 9)
    c.drawString(56, 24, 'Harbour English Tests is an invented organisation.')
    c.save()
    r, w = PdfReader(io.BytesIO(b.getvalue())), PdfWriter()
    w.append(r)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


LETTER = ('I have taught Tereza since her first year and supervised her dissertation, which I marked at 79. She read more widely than the topic needed and then cut most of it, which is rarer than it sounds.',
          'Her project compared how eleven hill farms decided which of their old hedges to keep. She arranged the interviews herself, wrote up her notes the same evening and changed her mind twice when the evidence asked her to.',
          'In seminars she is the person who asks what would have to be true for a claim to hold. Other students found that useful, and so did I.',
          'I recommend her for postgraduate study without hesitation and would be glad to answer any questions.')


def reference_pdf(text, who, role, place, date):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4, invariant=1)
    W, H = A4
    c.setTitle(f'Reference from {who}')
    c.setFont('Helvetica-Bold', 14)
    c.drawString(72, H - 84, place)
    c.setFont('Helvetica', 10.5)
    c.drawRightString(W - 72, H - 84, date)
    c.setFont('Helvetica-Bold', 12)
    c.drawString(72, H - 136, f'Reference for {NAME}')
    y = H - 168
    for para in text:
        y = lines(c, 72, y, wrap(c, para, W - 144)) - 9
    c.setStrokeColorRGB(0.12, 0.16, 0.45)
    c.setLineWidth(1.4)
    p = c.beginPath()
    p.moveTo(74, y - 34)
    p.curveTo(84, y + 6, 96, y - 60, 108, y - 24)
    p.curveTo(118, y - 2, 126, y - 48, 140, y - 26)
    p.curveTo(156, y - 10, 170, y - 40, 206, y - 22)
    c.drawPath(p)
    lines(c, 72, y - 62, ['#' + who, role])
    c.save()
    return b.getvalue()


def reference_docx():
    """The second referee sends a Word file, as second referees do."""
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    esc = lambda s: s.replace('&', '&amp;')  # noqa: E731

    def p(text, style='', bold=False, extra=''):
        pr = (f'<w:pStyle w:val="{style}"/>' if style else '') + extra
        return f'<w:p><w:pPr>{pr}</w:pPr><w:r>{"<w:rPr><w:b/></w:rPr>" if bold else ""}<w:t xml:space="preserve">{esc(text)}</w:t></w:r></w:p>'
    bullet = '<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>'
    body = [p('Pebble Lane Bakery', 'Heading1'), p('24 November 2026', extra='<w:jc w:val="right"/>'), p(f'Reference for {NAME}', bold=True),
            p('Tereza worked with us for fourteen months, first at weekends and then running the order sheet for all three shops. I was her manager throughout.'),
            p('What she changed while she was here:'), p('One shared delivery instead of three, which saved us a van run every morning.', extra=bullet), p('Unsold bread down from 14% of the bake to 9%.', extra=bullet), p('A one-page guide to ordering that we still use, and that new staff actually read.', extra=bullet),
            p('She is careful with numbers and kind to people on a bad morning. We would have her back tomorrow.'), p('Johan Lindqvist', bold=True), p('Operations manager')]
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {W}><w:body>{"".join(body)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/></w:sectPr></w:body></w:document>'
    styles = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles {W}><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:pPr><w:spacing w:after="160" w:line="276" w:lineRule="auto"/></w:pPr><w:rPr><w:sz w:val="22"/></w:rPr></w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:after="120"/></w:pPr><w:rPr><w:b/><w:sz w:val="36"/></w:rPr></w:style></w:styles>'
    numbering = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering {W}><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>'
    types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    drels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/></Relationships>'
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in (('[Content_Types].xml', types), ('_rels/.rels', rels), ('word/document.xml', doc), ('word/_rels/document.xml.rels', drels), ('word/styles.xml', styles), ('word/numbering.xml', numbering)):
            z.writestr(zipfile.ZipInfo(name, (2026, 11, 24, 9, 0, 0)), text.encode('utf-8'), zipfile.ZIP_DEFLATED)
    return b.getvalue()


# ---- awkward ones, for trying the edges ------------------------------------------------------------

def locked():
    r = PdfReader(io.BytesIO(reference_pdf(LETTER[2:], 'Prof Anneke Visser', 'Head of Department', UNI, '2 December 2026')))
    w = PdfWriter()
    w.append(r)
    w.encrypt('sample', 'sample-owner', algorithm='AES-256')
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def damaged():
    """A three-page PDF whose download stopped before the end: no index, no page list."""
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=A4, invariant=1, pageCompression=0)
    for n in range(1, 4):
        c.setFont('Helvetica-Bold', 18)
        c.drawString(72, 760, f'Travel receipts, sheet {n} of 3')
        lines(c, 72, 720, [f'Receipt {i + (n - 1) * 8}: train fare, {12 + i * 3}.40' for i in range(1, 9)], size=12, lead=22)
        c.showPage()
    c.save()
    data = b.getvalue()
    return data[:int(len(data) * 0.87)]


def fax():
    """Two pages from an office scanner: black and white TIFF, fax compression."""
    pages = []
    for n in (1, 2):
        img = Image.new('L', (1728, 2444), 255)
        d = ImageDraw.Draw(img)
        d.text((160, 160), 'Expenses claim' if n == 1 else 'Expenses claim, continued', font=font(64, True), fill=0)
        for i in range(12):
            d.text((160, 320 + i * 90), f'{i + 1 + (n - 1) * 12:02d} November   Taxi to site visit', font=font(40), fill=0)
            d.text((1360, 320 + i * 90), f'{7 + i * 2}.50', font=font(40), fill=0)
            d.line((160, 384 + i * 90, 1568, 384 + i * 90), fill=0, width=2)
        pages.append(img.point(lambda v: 255 if v > 128 else 0).convert('1'))
    b = io.BytesIO()
    pages[0].save(b, 'TIFF', compression='group4', save_all=True, append_images=pages[1:], dpi=(204, 204))
    return b.getvalue()


BOOK = ('A river keeps two sets of time. There is the time on the surface, which anybody can watch from the bridge, and the time in the bed, which nobody sees and which decides everything: where the gravel settles, where the bank gives way, where the trout lay.',
        'Repairs are sold for the first kind. They promise a straighter channel, a tidier bank, a path that stays dry in March. The farmers I spoke to paid for that reason and kept them, when they kept them, for another. The work that lasted was the work that let the river move.',
        'One farmer put it plainly. The wall could go tomorrow, she said, but nobody was touching the willows. The willows had started as stakes to hold a fence. By the third spring they were a small wood, and the fence had been forgotten inside it.',
        'It would be easy to call that a failure. The fence leaned, the map went out of date, and the survey counted one more field that had been given up. Yet the lane stayed dry, the bank held through two winters, and the kingfishers came back by May.')


def open_book():
    """Two pages of a book laid open on the scanner: one landscape picture, two pages of reading."""
    w, h = 2000, 1414
    img = Image.new('L', (w, h), 250)
    d = ImageDraw.Draw(img)
    body, small = font(27), font(22)
    for side, (number, paras) in enumerate(((48, BOOK[:2] + BOOK[2:3]), (49, BOOK[3:] + BOOK[:2]))):
        x, y, width = 150 + side * 900, 190, 740
        d.text((x, 110), 'Small rivers, long winters' if side == 0 else 'The river bed', font=small, fill=70)
        for para in paras:
            line = ''
            for word in para.split():
                t = f'{line} {word}'.strip()
                if d.textlength(t, font=body) > width:
                    d.text((x, y), line, font=body, fill=30)
                    y, line = y + 40, word
                else:
                    line = t
            d.text((x, y), line, font=body, fill=30)
            y += 62
        d.text((x + (0 if side == 0 else width - 30), 1290), str(number), font=small, fill=70)
    a = np.asarray(img, np.float32) - (np.exp(-((np.arange(w) - w / 2) / 46) ** 2) * 60)[None, :] + RNG.normal(0, 2, (h, w))
    return jpeg(Image.fromarray(a.clip(0, 255).astype(np.uint8)), 62, dpi=(170, 170))


def all_in_one():
    """What an office scanner or a helpful relative sends: every document in a single file."""
    w = PdfWriter()
    for data in (cv(), english(), reference_pdf(LETTER, 'Dr Ifeoma Okafor', 'Senior Lecturer in Geography', UNI, '1 December 2026')):
        w.append(PdfReader(io.BytesIO(data)), import_outline=False)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


ASK = ('Thank you for applying. To complete your application, please upload your supporting documents as a single PDF, no larger than 1 MB, in this order: degree transcript, degree certificate, CV (two pages at most), '
       'English language certificate and two references. Every page should be A4 and numbered, and the file must not be password protected. Please name it Surname_Firstname_ApplicationNumber.pdf.\n')


def main():
    OUT.mkdir(exist_ok=True)
    files = {
        'what-they-asked-for.txt': ASK.encode('utf-8'),
        'Transcript scan 2026-12-03.pdf': transcript(),
        'IMG_5521.JPG': photo(),
        'Malinova_CV_final_v3.pdf': cv(),
        'english-test-result.pdf': english(),
        'Reference - Dr Okafor.pdf': reference_pdf(LETTER, 'Dr Ifeoma Okafor', 'Senior Lecturer in Geography', UNI, '1 December 2026'),
        'Reference - J Lindqvist.docx': reference_docx(),
        'awkward/Locked reference (password is sample).pdf': locked(),
        'awkward/Receipts download cut short.pdf': damaged(),
        'awkward/Office scanner claim.tif': fax(),
        'awkward/Open book.jpg': open_book(),
        'awkward/Everything in one file.pdf': all_in_one(),
    }
    (OUT / 'awkward').mkdir(exist_ok=True)
    for name, data in files.items():
        (OUT / name).write_bytes(data)
        print(f'{len(data):>9,}  {name}')


if __name__ == '__main__':
    main()
