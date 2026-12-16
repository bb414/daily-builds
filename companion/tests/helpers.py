"""What the tests share: a folder to work in, a way to run the commands, and
made-up posters, photos and workbooks."""

import contextlib
import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from quietzone.cli import main
from quietzone.draw import code_image
from quietzone.encode import make_code
from quietzone.files import open_pictures


class InFolder(unittest.TestCase):
    """Each test gets an empty folder and runs from inside it."""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        before = os.getcwd()
        self.addCleanup(os.chdir, before)
        os.chdir(held.name)
        self.folder = Path(held.name)

    def run_it(self, *words):
        """Runs a command and returns its exit code and everything it said."""
        said = io.StringIO()
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            try:
                code = main([str(w) for w in words])
            except SystemExit as e:
                code = e.code
        return code, said.getvalue()

    def expect(self, code, *words):
        """Runs a command that should end with this code, and returns its words."""
        got, said = self.run_it(*words)
        self.assertEqual(got, code, said)
        return said

    def put(self, name, content):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode("utf-8"))
        return path


def read_texts(path):
    return [c.text for picture in open_pictures(path) for c in picture.read().codes]


def poster(*codes, size=(1240, 1754), colour="white", **how):
    """A page with codes on it, each as (text, pixels to a module, x, y)."""
    page = Image.new("RGB", size, colour)
    for text, scale, x, y in codes:
        page.paste(code_image(make_code(text), scale, **how), (x, y))
    return page


def greys(picture):
    return np.asarray(picture.convert("L"))


def photograph(code, size, seed, angle=0.0, lean=0.1, blur=0.8, noise=6, dim=0.2):
    """A rough photo of a code: turned, leaning, blurred, grainy and shaded."""
    rng = np.random.default_rng(seed)
    flat = code_image(code, 10).convert("L")
    w, h = size
    half = min(size) * 0.36
    corners = []
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        dx, dy = dx + rng.uniform(-lean, lean), dy + rng.uniform(-lean, lean)
        corners.append((w / 2 + half * (dx * np.cos(angle) - dy * np.sin(angle)), h / 2 + half * (dx * np.sin(angle) + dy * np.cos(angle))))
    rows, values = [], []
    side = flat.width
    for (x, y), (u, v) in zip(corners, ((0, 0), (side, 0), (side, side), (0, side))):
        rows += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        values += [u, v]
    tilt = np.linalg.solve(np.array(rows, float), np.array(values, float)).tolist()
    page = Image.new("L", size, 190)
    page.paste(flat.transform(size, Image.Transform.PERSPECTIVE, tilt, Image.Resampling.BICUBIC),
               mask=Image.new("L", flat.size, 255).transform(size, Image.Transform.PERSPECTIVE, tilt))
    grey = np.asarray(page.filter(ImageFilter.GaussianBlur(blur)), float)
    grey = grey * np.linspace(1, 1 - dim, w) + rng.normal(0, noise, grey.shape)
    return np.clip(grey, 0, 255).astype(np.uint8)


def workbook(*sheets, shared=(), hyperlinks=None, styles=""):
    """The bytes of a small .xlsx. Each sheet is (name, rows as XML, extra)."""
    held = io.BytesIO()
    with zipfile.ZipFile(held, "w", zipfile.ZIP_DEFLATED) as z:
        names = "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"{extra}/>' for i, (n, _, extra) in enumerate(sheets, 1))
        z.writestr("xl/workbook.xml", f"<workbook><sheets>{names}</sheets></workbook>")
        links = "".join(f'<Relationship Id="rId{i}" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        z.writestr("xl/_rels/workbook.xml.rels", f"<Relationships>{links}</Relationships>")
        z.writestr("xl/styles.xml", styles)
        z.writestr("xl/sharedStrings.xml", "<sst>" + "".join(f"<si>{s}</si>" for s in shared) + "</sst>")
        for i, (_, rows, _) in enumerate(sheets, 1):
            tail = ""
            if i == 1 and hyperlinks:
                tail = "<hyperlinks>" + "".join(f'<hyperlink ref="{ref}" r:id="h{k}"/>' for k, ref in enumerate(hyperlinks)) + "</hyperlinks>"
                to = "".join(f'<Relationship Id="h{k}" Target="{v}"/>' for k, v in enumerate(hyperlinks.values()))
                z.writestr("xl/worksheets/_rels/sheet1.xml.rels", f"<Relationships>{to}</Relationships>")
            z.writestr(f"xl/worksheets/sheet{i}.xml", f"<worksheet><sheetData>{rows}</sheetData>{tail}</worksheet>")
    return held.getvalue()


def dated_workbook():
    """Dates, times, prices and percentages kept the way Excel keeps them, rows
    left out where they were blank, and a link from a formula never worked out."""
    formats = ['yyyy\\-mm\\-dd', 'h:mm AM/PM', '[$£-809]#,##0.00', '"Week "0', 'd mmm yyyy h:mm', '#,##0.00\\ "Kč"', '[Red]0.0%', 'mmm']
    styles = ("<styleSheet><numFmts>" + "".join(f'<numFmt numFmtId="{164 + i}" formatCode="{f.replace(chr(34), "&quot;")}"/>' for i, f in enumerate(formats))
              + '</numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="14"/>' + "".join(f'<xf numFmtId="{164 + i}" applyNumberFormat="1"><alignment/></xf>' for i in range(len(formats)))
              + '<xf numFmtId="22"/><xf numFmtId="9"/><xf numFmtId="20"/></cellXfs></styleSheet>')
    heads = "".join(f'<c r="{c}5" t="str"><v>{v}</v></c>' for c, v in zip("ABCDEFGHIJKLM", ("Item", "Link", "Date", "Start", "Price", "Week", "When", "Koruna", "Share", "Month", "Stamp", "Half", "Clock")))
    values = (("46396", 1), ("0.8125", 3), ("1234.5", 4), ("7", 5), ("46396.5", 6), ("99", 7), ("0.125", 8), ("46396", 9), ("46396.75", 10), ("0.5", 11), ("0.25", 12))
    cells = "".join(f'<c r="{c}9" s="{s}"><v>{v}</v></c>' for c, (v, s) in zip("CDEFGHIJKLM", values))
    rows = (f'<row r="5">{heads}</row><row r="9"><c r="A9" t="str"><v>One</v></c><c r="B9"><f>"https://"&amp;A9</f></c>{cells}</row>'
            '<row r="10"/><row r="12"><c r="A12" t="str"><v>Two</v></c><c r="B12" t="str"><v>https://example.org/2</v></c></row>')
    return workbook(("Dates", rows, ""), styles=styles)


def stall_workbook():
    """Four stalls: text kept apart from the cells, a hidden sheet, a cell that
    links somewhere it does not show, and a number with a stray tail."""
    rows = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1" t="inlineStr"><is><t>Link</t></is></c><c r="D1" t="str"><v>Copies</v></c></row>'
            '<row r="2"/>'
            '<row r="3"><c r="A3" t="s"><v>1</v></c><c r="C3" t="s"><v>2</v></c><c r="D3"><v>3</v></c></row>'
            '<row r="4"><c r="A4"><v>12.300000000000001</v></c><c r="C4" t="s"><v>3</v></c><c r="D4"/></row>')
    return workbook(("Stalls &amp; more", rows, ""), ("Old", '<row><c t="str"><v>x</v></c></row>' * 9, ' state="hidden"'),
                    ("Two", '<row><c t="str"><v>x</v></c></row>', ""),
                    shared=["<t>Stall</t>", '<r><t>Bees</t></r><r><t xml:space="preserve"> &amp; honey</t></r><rPh><t>zz</t></rPh>',
                            "<t>Sign up</t>", "<t>example.org/4</t>"],
                    hyperlinks={"C3": "https://example.org/bees?a=1&amp;b=2"})
