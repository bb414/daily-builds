"""Excel workbooks built in memory for the tests: one odd but valid workbook that
reaches every path of the reader, and zips that are not workbooks at all."""

import io
import zipfile

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
RNS = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def build(parts, stored=()):
    """A zip of the given {name: text or bytes}; names in `stored` are not compressed."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data, compress_type=zipfile.ZIP_STORED if name in stored else zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def odd_workbook():
    """Shared and inline strings, rich text, entities, booleans, errors, formulas,
    built-in and custom date formats, a time format, cells with no reference, a
    self-closing row, hidden, very hidden and empty sheets, stored and deflated
    parts, a byte order mark and a byte that is not UTF-8."""
    shared = [
        '<si><t>Date</t></si>', '<si><t>Type</t></si>', '<si><t>Ticker</t></si>', '<si><t>Quantity</t></si>', '<si><t>Price</t></si>',
        '<si><t>Buy</t></si>', '<si><r><t>Sell</t></r><r><t xml:space="preserve"> all</t></r></si>', '<si/>',
        '<si><t>a "quoted", value</t></si>', '<si><t>two\nlines</t></si>', '<si><t>caf&#233; &amp; bar &#x1F600;</t></si>',
    ]
    sst = (HEAD + '<sst %s count="%d">' % (NS, len(shared)) + ''.join(shared) + '</sst>').encode('utf-8')
    sst = b'\xef\xbb\xbf' + sst.replace(b'caf', b'c\xffaf', 1)
    styles = (HEAD + '<styleSheet %s><numFmts count="4"><numFmt numFmtId="165" formatCode="yyyy-mm-dd"/>'
              '<numFmt numFmtId="166" formatCode="h:mm"/><numFmt numFmtId="167" formatCode="&quot;Day &quot;0"/>'
              '<numFmt numFmtId="168" formatCode="[$-809]dd mmm"/></numFmts>'
              '<cellXfs count="6"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="165"/><xf numFmtId="166"/><xf numFmtId="167"/>'
              '<xf numFmtId="168" applyNumberFormat="1"><alignment/></xf></cellXfs></styleSheet>')
    rows = [
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>',
        '<row r="2"><c r="A2" s="1"><v>45383</v></c><c r="B2" t="s"><v>5</v></c><c r="C2" t="inlineStr"><is><t>AB&amp;C</t></is></c><c r="D2"><v>100</v></c><c r="E2"><v>4.125</v></c></row>',
        '<row r="3"/>',
        '<row r="4"><c r="A4" s="2"><v>45444.75</v></c><c t="s"><v>6</v></c><c><v>ABC</v></c><c r="D4"><v>1.5E-7</v></c><c r="E4"><v>123456789012</v></c></row>',
        '<row r="5"><c r="A5" s="3"><v>0.5</v></c><c r="B5" s="4"><v>12</v></c><c r="C5" s="5"><v>45000</v></c><c r="D5" t="b"><v>1</v></c><c r="E5" t="b"><v>0</v></c></row>',
        '<row r="6"><c r="A6" t="e"><v>#DIV/0!</v></c><c r="B6" t="str"><v>=1+1</v></c><c r="C6" t="s"><v>8</v></c><c r="D6" t="s"><v>9</v></c><c r="E6" t="s"><v>10</v></c></row>',
        '<row r="7"><c r="A7" s="1"><v>0</v></c><c r="B7" s="1"><v>90000</v></c><c r="C7"><v>  12abc</v></c><c r="D7" t="s"><v>7</v></c><c r="E7" t="s"><v>99</v></c><c r="H7"><v>-0.5</v></c></row>',
        '<row r="8"><c r="A8"><v>0.1</v></c><c r="A8"><v>0.2</v></c><c r="C8" t="inlineStr"><is><r><t>x</t></r><r><t/></r><r><t>y</t></r></is></c><c r="F8" t="s"><v>7</v></c></row>',
    ]
    sheet1 = HEAD + '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (NS, ''.join(rows))
    sheet2 = HEAD + '<worksheet %s><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>secret</t></is></c></row></sheetData></worksheet>' % NS
    sheet4 = HEAD + '<worksheet %s><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>   </t></is></c></row></sheetData></worksheet>' % NS
    sheet5 = HEAD + '<worksheet %s><sheetData><row r="1"><c r="B1"><v>7</v></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>only</t></is></c></row></sheetData></worksheet>' % NS
    wb = (HEAD + '<workbook %s %s><sheets><sheet name="Trades &amp; more" sheetId="1" r:id="rId1"/><sheet name="Secret" sheetId="2" state="hidden" r:id="rId2"/>'
          '<sheet name="Very" sheetId="3" state="veryHidden" r:id="rId3"/><sheet name="Blank" sheetId="4" r:id="rId4"/><sheet name="Last" sheetId="5" r:id="rId5"/>'
          '<sheet name="Missing" sheetId="6" r:id="rId9"/></sheets></workbook>') % (NS, RNS)
    rels = (HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="worksheet" Target="/xl/worksheets/sheet2.xml"/>'
            '<Relationship Id="rId3" Type="worksheet" Target="./worksheets/sheet2.xml"/><Relationship Id="rId4" Type="worksheet" Target="worksheets/sheet4.xml"/>'
            '<Relationship Id="rId5" Type="worksheet" Target="worksheets/sheet5.xml"/></Relationships>')
    return build({'[Content_Types].xml': HEAD + '<Types/>', 'xl/workbook.xml': wb, 'xl/_rels/workbook.xml.rels': rels, 'xl/sharedStrings.xml': sst,
                  'xl/styles.xml': styles, 'xl/worksheets/sheet1.xml': sheet1, 'xl/worksheets/sheet2.xml': sheet2, 'xl/worksheets/sheet4.xml': sheet4,
                  'xl/worksheets/sheet5.xml': sheet5}, stored=('xl/worksheets/sheet1.xml', 'xl/styles.xml'))


def word_document():
    return build({'[Content_Types].xml': HEAD + '<Types/>', 'word/document.xml': HEAD + '<w:document/>'})


def plain_zip():
    return build({'notes.txt': 'not a workbook'})


def damaged(data):
    """The first half of a zip: the directory at the end is missing."""
    return data[:len(data) // 2]


def cases():
    """[(label, bytes)] for the agreement test."""
    odd = odd_workbook()
    return [('odd', odd), ('word', word_document()), ('plain-zip', plain_zip()), ('damaged', damaged(odd)), ('tiny', b'PK\x03\x04\x00')]
