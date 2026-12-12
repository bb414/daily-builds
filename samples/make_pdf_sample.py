"""Make samples/pdf/fernside-2026-11.pdf: the November Fernside payslip as a PDF.

Payroll software sends payslips as PDFs, and the Python companion reads them
(companion/paidright/pdftext.py). This script makes a small, valid PDF with the
same text as samples/payslips/fernside-2026-11.txt, laid out the way payroll
software lays out a payslip, so the PDF reader is tested on the same kind of
file people will give it:

- each line of the text file becomes a row on an A4 page, 13 points below the
  one before (a blank line in the text file leaves a bigger gap);
- the labels and figures on a row are separate text runs, each at its own x
  position (the column it starts at in the text file), and "Label: value" pairs
  are split after the colon, as real payslip PDFs do;
- the first run of each row is drawn top to bottom in one text block, moved
  with Tm, Td, TD, T* and the ' operator; every other run is drawn in its own
  block, in an order shuffled by a seeded random generator, so a reader has to
  sort runs into lines and columns rather than trust the drawing order;
- some figures are drawn with TJ arrays with small kerning adjustments, the
  whole page is drawn through a cm translation, and there are rules (lines)
  that are not text;
- the text uses the standard Helvetica font with a ToUnicode CMap (with bfrange
  and bfchar entries); the headings use Helvetica-Bold without one, so a reader
  also has to fall back to the font's encoding;
- the content stream and the CMap are compressed with Flate (zlib).

Run:  python samples/make_pdf_sample.py
The output is the same every time: the random generator is seeded, and the file
holds no dates or other changing values. Standard library only.

The PdfWriter class is also used by the companion's tests to make other small
PDFs (a scanned-looking one with only a picture, an encrypted one).
"""
import os
import random
import re
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'payslips', 'fernside-2026-11.txt')
TARGET = os.path.join(HERE, 'pdf', 'fernside-2026-11.pdf')
SEED = 20261125

FONT_SIZE = 8
PITCH = 6.2          # points for each character column of the text file
LEFT, TOP, LEADING = 32, 806, 13
SHIFT = (4, -6)      # the cm translation the page is drawn through
BOLD_CELLS = {'Payments', 'Deductions'}
RULE_ABOVE = ('Payments', 'Total Gross Pay')

TO_UNICODE = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /PaidRight-WinAnsi-UCS def
/CMapType 2 def
1 begincodespacerange
<00> <FF>
endcodespacerange
3 beginbfchar
<A3> <00A3>
<96> <2013>
<D7> <00D7>
endbfchar
1 beginbfrange
<20> <7E> <0020>
endbfrange
endcmap
CMapName currentdict /CMap defineresource pop
end
end
"""


class PdfWriter:
    """Builds a PDF file: numbered objects, a cross-reference table and a trailer."""

    def __init__(self):
        self.objects = []

    def add(self, body):
        """Add an object (bytes, or text) and return its number."""
        self.objects.append(body.encode('latin-1') if isinstance(body, str) else body)
        return len(self.objects)

    def stream(self, info, data, compress=True):
        """Add a stream object; compressed with Flate unless compress is False."""
        if compress:
            data = zlib.compress(data, 9)
            info += ' /Filter /FlateDecode'
        return self.add(b'<< ' + info.encode('latin-1') + b' /Length %d >>\nstream\n' % len(data) + data
                        + b'\nendstream')

    def write(self, root, info=None, file_id=None, extra_trailer=''):
        """The whole file as bytes, with root (and info) as the trailer's objects."""
        out = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
        offsets = []
        for num, body in enumerate(self.objects, 1):
            offsets.append(len(out))
            out += b'%d 0 obj\n' % num + body + b'\nendobj\n'
        xref = len(out)
        out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(self.objects) + 1)
        for off in offsets:
            out += b'%010d 00000 n \n' % off
        trailer = '/Size %d /Root %d 0 R' % (len(self.objects) + 1, root)
        if info:
            trailer += ' /Info %d 0 R' % info
        if file_id:
            trailer += ' /ID [<%s> <%s>]' % (file_id, file_id)
        out += ('trailer\n<< ' + trailer + extra_trailer + ' >>\nstartxref\n%d\n%%%%EOF\n' % xref).encode('latin-1')
        return bytes(out)


def pdf_string(text):
    """A PDF literal string in WinAnsiEncoding, with ( ) and \\ escaped."""
    raw = text.encode('cp1252')
    return b'(' + raw.replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)') + b')'


def cells(line):
    """The text runs on one line of the text file, as (column, text): pieces
    separated by two or more spaces, with "Label: value" split after the colon."""
    out = []
    for m in re.finditer(r'\S+(?: \S+)*', line):
        text, col = m.group(0), m.start()
        k = text.find(': ')
        if k > 0:
            out += [(col, text[:k + 1]), (col + k + 2, text[k + 2:])]
        else:
            out.append((col, text))
    return out


def is_figure(text):
    return re.fullmatch(r'[\d,]+\.\d\d', text) is not None


def content_stream(lines, rng):
    """The page's drawing instructions."""
    rows = [(i, cells(line)) for i, line in enumerate(lines) if line.strip()]
    out = [b'q 1 0 0 1 %d %d cm 0.6 w' % SHIFT]
    for i, line in enumerate(lines):  # rules in the gaps above the payments table and the totals
        if line.startswith(RULE_ABOVE):
            y = TOP - (i - 1) * LEADING + 3
            out.append(b'30 %d m 565 %d l S' % (y, y))

    # The first run of each row, top to bottom, in one text block.
    out.append(b'BT /F1 %d Tf %d TL' % (FONT_SIZE, LEADING))
    previous, font = None, None
    for i, row in rows:
        col, text = row[0]
        want = 'F2' if i < 2 or text in BOLD_CELLS else 'F1'
        if want != font:
            out.append(b'/%s %d Tf' % (want.encode(), FONT_SIZE))
            font = want
        y = TOP - i * LEADING
        if previous is None:
            out.append(b'1 0 0 1 %d %d Tm %s Tj' % (LEFT, y, pdf_string(text)))
        elif i - previous == 1 and i % 3 == 0:
            out.append(pdf_string(text) + b" '")
        elif i - previous == 1:
            out.append(b'T* ' + pdf_string(text) + b' Tj')
        elif i - previous == 2:
            out.append(b'0 %d Td %s Tj' % (-2 * LEADING, pdf_string(text)))
        else:
            out.append(b'0 %d TD %s Tj %d TL' % (-(i - previous) * LEADING, pdf_string(text), LEADING))
        previous = i
    out.append(b'ET')

    # Every other run on its own, in a shuffled order.
    rest = [(i, col, text) for i, row in rows for col, text in row[1:]]
    rng.shuffle(rest)
    for i, col, text in rest:
        x = LEFT + col * PITCH
        y = TOP - i * LEADING + rng.choice((-0.25, 0, 0, 0.25))
        font = 'F2' if text in BOLD_CELLS else 'F1'
        if is_figure(text) and len(text) > 4:
            shown = b'[%s %d %s] TJ' % (pdf_string(text[:-3]), rng.choice((-12, 8, 15)), pdf_string(text[-3:]))
        else:
            shown = pdf_string(text) + b' Tj'
        out.append(b'BT /%s %d Tf 1 0 0 1 %.2f %.2f Tm %s ET' % (font.encode(), FONT_SIZE, x, y, shown))
    out.append(b'Q')
    return b'\n'.join(out) + b'\n'


def build(text, seed=SEED):
    """The PDF (bytes) for a payslip's text."""
    rng = random.Random(seed)
    lines = text.splitlines()
    pdf = PdfWriter()
    catalog = pdf.add('<< /Type /Catalog /Pages 2 0 R >>')
    pdf.add('<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
    pdf.add('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] '
            '/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 7 0 R >>')
    pdf.add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding /ToUnicode 6 0 R >>')
    pdf.add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>')
    pdf.stream('', TO_UNICODE)
    pdf.stream('', content_stream(lines, rng))
    info = pdf.add('<< /Title (Payslip, November 2026) /Producer (Paid right sample maker) >>')
    return pdf.write(catalog, info, '%032x' % rng.getrandbits(128))


def main():
    with open(SOURCE, encoding='utf-8') as f:
        data = build(f.read())
    os.makedirs(os.path.dirname(TARGET), exist_ok=True)
    with open(TARGET, 'wb') as f:
        f.write(data)
    print('Wrote', os.path.relpath(TARGET, os.path.dirname(HERE)), '(%d bytes)' % len(data))


if __name__ == '__main__':
    main()
