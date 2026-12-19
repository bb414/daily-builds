"""The Python port gives exactly what the app's own model gives.

Every case is run twice: through the app's model (tests/js/dump.js loads it
from the built app/index.html with Node) and through the Python port, and
the two results must be identical: the same finds with the same positions,
the same CSV and XML bytes, the same rules. Texts with characters beyond
U+FFFF are given to Python in UTF-16 units (js.to_units), as the app sees
them, so even their positions agree.
"""

import base64
import copy
import io
import json
import os
import random
import shutil
import subprocess
import tempfile
import unittest

from underneath import docx as D
from underneath import finders as F
from underneath import js
from underneath import page as G
from underneath import pdf as P
from underneath import rules as R
from underneath import xlsx as X

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
NODE = shutil.which('node')
LETTER = 'samples/reference-letter.docx'
BUDGET = 'samples/affordability-budget.xlsx'


def fixture(name):
    with open(os.path.join(ROOT, 'tests', 'fixtures', name), encoding='utf-8') as f:
        return json.load(f)


def norm(v):
    """A Python result made comparable with JSON from JavaScript."""
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items() if x is not js.UNDEFINED}
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    if isinstance(v, str):
        return js.from_units(v)
    if isinstance(v, (bytes, bytearray)):
        return base64.b64encode(v).decode('ascii')
    if isinstance(v, float) and v != v:
        return None
    return v


def item(s, x, y, size=10, width=None):
    """A text item shaped like pdf.js output (as tests/js/load-model.js makes them)."""
    return {'str': s, 'transform': [size, 0, 0, size, x, y], 'width': width if width is not None else len(s) * size * 0.5,
            'height': size, 'fontName': 'f1', 'hasEOL': False}


def sample_items(name, pw=None):
    """The sample's pages as plain text items (no character boxes), so both
    sides lay them out from the same pieces."""
    with open(os.path.join(ROOT, name), 'rb') as f:
        doc = P.open_pdf(f.read(), pw)
    out = []
    for i in range(len(doc)):
        tp = doc[i].get_textpage()
        out.append([{k: v for k, v in it.items() if k != 'chars'} for it in P.page_items(tp)])
        tp.close()
    doc.close()
    return out


def coverage(items, start, end, pad=None, ink=None, units=False):
    """Boxes over characters start..end, what they cover and the words left."""
    pg = G.build_page_text(items, units=units)
    rects = G.boxes_for_range(pg, start, end, pad)
    covered = G.chars_covered(pg, rects)
    return {'rects': rects, 'covered': covered, 'runs': G.kept_runs(pg, covered, ink)}


def letter_entries():
    with open(os.path.join(ROOT, LETTER), 'rb') as f:
        return D.unzip(f.read())


def opts_of(rules):
    return {'kinds': rules['kinds'], 'words': rules['words'], 'keep': rules['keep']}


def budget_entries():
    with open(os.path.join(ROOT, BUDGET), 'rb') as f:
        return D.unzip(f.read())


def book_json(book):
    return {'shared': book['shared'], 'sheets': [dict(s, hiddenRows=list(s['hiddenRows'])) for s in book['sheets']]}


def parts_entries(parts):
    return [{'name': p['name'], 'data': js.utf8(p['xml'])} for p in parts]


def xlsx_result(res):
    return {'entries': [{'name': e['name'], 'data': e['data']} for e in res['entries']], 'log': res['log'], 'counts': res['counts'],
            'allText': X.xlsx_all_text_from(res['entries'])}


def docx_result(res):
    return {'entries': [{'name': e['name'], 'data': e['data']} for e in res['entries']], 'log': res['log'], 'counts': res['counts'],
            'allText': D.docx_all_text(res['entries'])}


SYNTHETIC = [
    {'name': '[Content_Types].xml', 'xml': '<?xml version="1.0"?><Types><Override PartName="/docProps/thumbnail.jpeg"/></Types>'},
    {'name': 'word/document.xml', 'xml': (
        '<?xml version="1.0" encoding="UTF-8"?>\n<w:document><w:body>'
        '<w:p><w:r><w:t>Account 3192</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>6604 here \U0001F600 and Ada Okafor</w:t></w:r></w:p>'
        '<w:p><w:pPr><w:rPr><w:vanish/></w:rPr></w:pPr><w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>Shown text</w:t></w:r>'
        '<w:r><w:rPr><w:vanish/></w:rPr><w:t xml:space="preserve"> secret 07700 900461</w:t></w:r></w:p>'
        '<w:p><w:r><w:rPr><w:highlight w:val="darkGray"/></w:rPr><w:t>Hidden by grey</w:t></w:r><w:r><w:tab/><w:t>gap</w:t><w:br/></w:r>'
        '<w:r><w:rPr><w:shd w:fill="000000"/></w:rPr><w:t>Shaded &amp; dark</w:t></w:r><w:r><w:rPr><w:color w:val="FFFFFF"/></w:rPr><w:t>white words</w:t></w:r></w:p>'
        '<w:p><w:r><w:instrText> HYPERLINK "mailto:ada@okafor.example" </w:instrText></w:r><w:r><w:t>mail &#x41;da</w:t></w:r></w:p>'
        '<w:p><w:del w:author="Harriet Lowe"><w:r><w:delText>deleted Harriet Lowe 31926604</w:delText></w:r></w:del>'
        '<w:moveFrom><w:r><w:t>moved away</w:t></w:r></w:moveFrom><w:ins w:author="B"><w:r><w:t>inserted</w:t></w:r></w:ins>'
        '<w:commentRangeStart w:id="1"/><w:r><w:t>noted</w:t></w:r><w:commentRangeEnd w:id="1"/></w:p>'
        '<w:p><w:r><w:drawing><wp:docPr id="1" name="Pic" descr="Photo of Ada Okafor" title="Ada"/><pic:cNvPr id="2" name="x" descr="plain"/></w:drawing></w:r></w:p>'
        '<w:p><w:r><w:t>Sort code: 52-41-08, account 31926604, card 4000 0012 3456 7899</w:t></w:r></w:p>'
        '<a:p><a:r><a:t>Text box: Flat 3, 27 Larch Row, Hove BN3 9ZX</a:t></a:r></a:p>'
        '</w:body></w:document>')},
    {'name': 'word/comments.xml', 'xml': '<w:comments><w:comment w:id="1" w:author="Ada Okafor" w:initials="AO"><w:p><w:r><w:t>Call me on 07700 900461</w:t></w:r></w:p></w:comment></w:comments>'},
    {'name': 'word/charts/chart1.xml', 'xml': '<c:chartSpace><c:v>Ada Okafor</c:v><c:v>12</c:v></c:chartSpace>'},
    {'name': 'word/_rels/document.xml.rels', 'xml': ('<Relationships><Relationship Id="r1" Type="http://x/hyperlink" Target="mailto:ada%40okafor.example" TargetMode="External"/>'
                                                     '<Relationship Id="r2" Type="http://x/hyperlink" Target="https://example.org/100%" TargetMode="External"/></Relationships>')},
    {'name': 'word/settings.xml', 'xml': '<w:settings><w:rsids><w:rsidRoot w:val="1"/><w:rsid w:val="2"/></w:rsids><w:docVars><w:docVar w:name="client" w:val="Ada"/></w:docVars></w:settings>'},
    {'name': 'docProps/core.xml', 'xml': ('<cp:coreProperties>\n  <dc:title>About Ada Okafor</dc:title>\n  <dc:creator>Ada Okafor</dc:creator>\n'
                                          '  <cp:revision>9</cp:revision>\n  <cp:lastPrinted>2026</cp:lastPrinted>\n</cp:coreProperties>')},
    {'name': 'docProps/app.xml', 'xml': '<Properties><Template>Letter.dotx</Template><TotalTime>12</TotalTime><Company>Okafor &amp; Co, call 07700 900461</Company></Properties>'},
    {'name': 'docProps/custom.xml', 'xml': '<Properties><property name="Client"><vt:lpwstr>Ada Okafor</vt:lpwstr></property></Properties>'},
    {'name': 'docProps/thumbnail.jpeg', 'xml': 'not really a picture'},
]


S_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _is(ref, text, extra=''):
    return '<c r="%s" t="inlineStr"%s><is><t>%s</t></is></c>' % (ref, extra, text)


MEMBERS = [
    {'name': '[Content_Types].xml', 'xml': '<Types><Default Extension="xml" ContentType="application/xml"/><Override PartName="/docProps/thumbnail.jpeg" ContentType="image/jpeg"/></Types>'},
    {'name': '_rels/.rels', 'xml': '<Relationships><Relationship Id="r1" Type="http://x/officeDocument" Target="xl/workbook.xml"/>'
                                   '<Relationship Id="r2" Type="http://x/metadata/thumbnail" Target="docProps/thumbnail.jpeg"/></Relationships>'},
    {'name': 'docProps/thumbnail.jpeg', 'xml': 'not really a picture'},
    {'name': 'xl/workbook.xml', 'xml': (
        '<?xml version="1.0"?>\n<workbook %s><mc:AlternateContent><mc:Choice Requires="x15"><x15ac:absPath url="C:\\Users\\ada.okafor\\Club\\" '
        'xmlns:x15ac="http://x/ac"/></mc:Choice></mc:AlternateContent><sheets><sheet name="Members" sheetId="1" r:id="rId1"/>'
        '<sheet name="Archive" sheetId="2" state="veryHidden" r:id="rId2"/><sheet name="Spare" sheetId="3" state="hidden" r:id="rId3"/>'
        '<sheet name="Lost" sheetId="4" r:id="rId9"/></sheets><calcPr calcId="191029"/></workbook>') % S_NS},
    {'name': 'xl/_rels/workbook.xml.rels', 'xml': (
        '<Relationships><Relationship Id="rId1" Type="http://x/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://x/worksheet" Target="/xl/worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" Type="http://x/worksheet" Target="worksheets/../worksheets/sheet3.xml"/>'
        '<Relationship Id="rId4" Type="http://x/sharedStrings" Target="sharedStrings.xml"/>'
        '<Relationship Id="rId5" Type="http://x/externalLink" Target="file:///C:/Users/ada/Other.xlsx" TargetMode="External"/></Relationships>')},
    {'name': 'xl/sharedStrings.xml', 'xml': (
        '<sst %s><si><t>Name</t></si><si><t>Email address</t></si><si><t>Mobile</t></si><si><t>Date of birth</t></si><si><t>Membership no</t></si>'
        '<si><t>Ada Okafor</t></si><si><r><t xml:space="preserve">Harriet </t></r><r><rPr><b/></rPr><t>Lowe</t></r><rPh sb="0" eb="7"><t>ハリエット</t></rPh></si>'
        '<si><t>harriet@lowe.example</t></si><si/><si><t>Unused secret 31926604</t></si><si><t>Notes &amp; extras</t></si></sst>') % S_NS},
    {'name': 'xl/worksheets/sheet1.xml', 'xml': (
        '<worksheet %s><cols><col min="6" max="6" width="9" hidden="true"/></cols><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="D1" t="s"><v>3</v></c><c r="E1" t="s"><v>4</v></c></row>'
        '<row r="2"><c r="A2" t="s" s="2"><v>5</v></c>' + _is('B2', 'ada@okafor.example') + '<c r="C2"><v>7700900461</v></c><c r="D2" s="3"><v>36526</v></c>'
        '<c r="E2" t="str"><f>"M-"&amp;"0042"</f><v>M-0042</v></c>' + _is('F2', 'Sort code 52-41-08 account 31926604') + '<c r="G2" s="1"/></row>'
        '<row r="3"><c r="A3" t="s"><v>6</v></c><c r="B3" t="s"><v>7</v></c><c r="C3" t="inlineStr"><is><r><t xml:space="preserve">07700 </t></r><r><t>900183</t></r>'
        '<rPh><t>ignored?</t></rPh></is></c>' + _is('D3', '14/07/2003') + '<c r="E3" t="s"><v>8</v></c></row>'
        '<row r="4" hidden="1">' + _is('A4', 'Hidden Person') + _is('B4', 'hidden@example.org') + '</row>'
        '<row r="5">' + _is('A5', 'Tom &amp; Jerry, call 01632 960 418') + '<c r="B5" t="s"><v>10</v></c><c r="C5" t="s"><v>x</v></c><c r="D5" t="s"><v>-1</v></c></row>'
        '</sheetData></worksheet>') % S_NS},
    {'name': 'xl/worksheets/sheet2.xml', 'xml': '<worksheet %s><sheetData><row r="1">%s</row></sheetData></worksheet>' % (S_NS, _is('A1', 'Secret note: NI PX 52 71 06 A'))},
    {'name': 'xl/worksheets/sheet3.xml', 'xml': '<worksheet %s><sheetData><row r="1"><c r="A1"/></row></sheetData></worksheet>' % S_NS},
    {'name': 'xl/comments1.xml', 'xml': ('<comments %s><authors><author>Ada Okafor</author><author>tc={1}</author></authors><commentList>'
                                         '<comment ref="A2" authorId="0"><text><r><t>Ada Okafor: </t></r><r><t>call 07700 900461</t></r></text></comment>'
                                         '<comment ref="B2" authorId="1"><text><t xml:space="preserve">  </t></text></comment></commentList></comments>') % S_NS},
    {'name': 'xl/threadedComments/threadedComment1.xml', 'xml': '<ThreadedComments><threadedComment ref="A2" personId="{1}"><text>Ring Ada Okafor on 07700 900461</text></threadedComment></ThreadedComments>'},
    {'name': 'xl/persons/person.xml', 'xml': '<personList><person displayName="Ada Okafor" id="{1}" userId="ada@okafor.example" providerId="AD"/></personList>'},
    {'name': 'xl/pivotCache/pivotCacheDefinition1.xml', 'xml': ('<pivotCacheDefinition><cacheFields><cacheField name="Email address"><sharedItems>'
                                                               '<s v="ada@okafor.example"/><s v="Plain value"/></sharedItems></cacheField></cacheFields></pivotCacheDefinition>')},
    {'name': 'xl/pivotCache/pivotCacheRecords1.xml', 'xml': '<pivotCacheRecords><r><s v="Ada Okafor"/><n v="7700900461"/><s v="M-0042"/><x v="0"/><s v="Nothing here"/></r></pivotCacheRecords>'},
    {'name': 'xl/externalLinks/_rels/externalLink1.xml.rels', 'xml': '<Relationships><Relationship Id="rId1" Type="http://x/externalLinkPath" Target="file:///C:/Users/ada/Other%20book.xlsx" TargetMode="External"/></Relationships>'},
    {'name': 'docProps/core.xml', 'xml': '<cp:coreProperties><dc:creator>Ada Okafor</dc:creator><cp:lastModifiedBy>Club secretary 07700 900461</cp:lastModifiedBy><dc:title>Members</dc:title></cp:coreProperties>'},
    {'name': 'docProps/app.xml', 'xml': '<Properties><Company>Okafor Rowing Club</Company><Manager>Harriet Lowe</Manager></Properties>'},
]

ODD_BOOK = [
    {'name': 'xl/workbook.xml', 'xml': '<workbook><sheets><sheet r:id="rId1"/><sheet name="Gone" r:id="rId7"/><sheet name="Odd" state="hidden" r:id="rId2"/></sheets></workbook>'},
    {'name': 'xl/_rels/workbook.xml.rels', 'xml': '<Relationships><Relationship Id="rId1" Target="sheet1.xml"/><Relationship Id="rId2" Target="sheet2.xml"></Relationship></Relationships>'},
    {'name': 'xl/sheet1.xml', 'xml': ('<worksheet><cols><col max="3" hidden="1"/><col min="2" max="2" hidden="false"/></cols><sheetData>'
                                      '<row hidden="true">' + _is('A1', 'Card ending 1234') + '</row><row r="x" hidden="1">' + _is('B2', 'a@b.example') + '</row>'
                                      '<row r="3">' + _is('C3', 'Two words') + _is('D3', 'Phone') + '</row><row r="4"><c r="D4"><v>07700900461</v></c><c r="AA4" t="b"><v>1</v></c></row>'
                                      '</sheetData></worksheet>')},
    {'name': 'xl/sheet2.xml', 'xml': '<worksheet><sheetData><row r="1">' + _is('A1', 'Kept out of sight') + '</row></sheetData></worksheet>'},
]

CHART_BOOK = [
    {'name': 'xl/workbook.xml', 'xml': '<workbook><sheets><sheet name="Club" r:id="rId1"/></sheets><calcPr fullCalcOnLoad="1"/></workbook>'},
    {'name': 'xl/_rels/workbook.xml.rels', 'xml': '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'},
    {'name': 'xl/worksheets/sheet1.xml', 'xml': (
        '<worksheet><sheetData><row r="1">' + _is('A1', 'Name') + _is('B1', 'Mobile') + _is('C1', 'Notes') + '</row>'
        '<row r="2">' + _is('A2', 'Ada Okafor') + '<c r="B2"><v>7700900461</v></c>' + _is('C2', 'Sort code 52-41-08') + '</row>'
        '<row r="3">' + _is('A3', 'Harriet Lowe') + _is('B3', '07700 900183') + _is('C3', 'Account 31926604 kept') + '</row>'
        '<row hidden="1">' + _is('A9', 'Row with no number') + '</row><row r="0" hidden="1"/><row r="7" hidden="true">' + _is('A7', 'Seventh') + '</row>'
        '<row r="8"><c r="A8" t="inlineStr"><is><t>Zoe</t><rPh sb="0" eb="3"><t>ゾーイ</t></rPh></is></c></row></sheetData></worksheet>')},
    {'name': 'xl/charts/chart1.xml', 'xml': (
        '<c:chartSpace><c:chart><c:title><c:tx><c:rich><a:p><a:r><a:t>Calls to 07700 900183</a:t></a:r></a:p></c:rich></c:tx></c:title>'
        '<c:cat><c:strRef><c:strCache><c:pt idx="0"><c:v>Ada Okafor</c:v></c:pt><c:pt idx="1"><c:v>Harriet Lowe</c:v></c:pt></c:strCache></c:strRef></c:cat>'
        '<c:val><c:numCache><c:pt idx="0"><c:v>7700900461</c:v></c:pt><c:pt idx="1"><c:v>12</c:v></c:pt></c:numCache></c:val>'
        '<c:tx><c:v>Sort code 52-41-08</c:v></c:tx></c:chart></c:chartSpace>')},
    {'name': 'xl/charts/chart2a.xml', 'xml': '<c:chartSpace><c:v>Ada Okafor</c:v></c:chartSpace>'},
    {'name': 'xl/pivotCache/pivotCacheRecords1.xml', 'xml': '<pivotCacheRecords><r><s v="Harriet Lowe"/><s v="Ada Okafor"/><n v="7700900461"/><s v="12"/></r></pivotCacheRecords>'},
]

# A membership list: the "Membership no" column ends in a "Paid members"
# total, dates of birth and phone numbers are saved as numbers, and some
# cells under a heading do not look like what the heading promises.
MEMBERSHIP = [
    {'name': 'xl/workbook.xml', 'xml': '<workbook %s><sheets><sheet name="Members 2026" sheetId="1" r:id="rId1"/></sheets></workbook>' % S_NS},
    {'name': 'xl/_rels/workbook.xml.rels', 'xml': '<Relationships><Relationship Id="rId1" Type="http://x/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'},
    {'name': 'xl/worksheets/sheet1.xml', 'xml': (
        '<worksheet %s><sheetData><row r="1">' % S_NS + ''.join(_is('%s1' % c, h) for c, h in zip(
            'ABCDEFGHIJKL', ['Name', 'Membership no', 'Date of birth', 'Mobile', 'Email', 'Sort code', 'Account no', 'NHS no', 'NI number',
                             'Post code', 'IBAN', 'Card number'])) + '</row>'
        '<row r="2">' + _is('A2', 'Ada Okafor') + _is('B2', 'M-0042') + '<c r="C2" s="3"><v>36526</v></c><c r="D2"><v>7700900461</v></c>'
        + _is('E2', 'ada@okafor.example') + '<c r="F2"><v>524108</v></c><c r="G2"><v>31926604</v></c><c r="H2"><v>9434765919</v></c>'
        + _is('I2', 'PX527106A') + _is('J2', 'BN3 9ZX') + _is('K2', 'GB11FENM52410831926604') + _is('L2', '4000 0012 3456 7899') + '</row>'
        '<row r="3">' + _is('A3', 'Harriet Lowe') + '<c r="B3"><v>1043</v></c>' + _is('C3', '14/07/2003') + _is('D3', '07700 900183')
        + _is('E3', 'harriet at lowe dot example') + _is('F3', '52-41-08') + '<c r="G3"><v>1234</v></c>' + _is('H3', '943 476 5919')
        + _is('I3', 'QQ 12 34 56 C') + _is('J3', 'Hove') + _is('K3', 'see the form') + _is('L3', 'ending 7899') + '</row>'
        '<row r="4">' + _is('A4', 'Zoe Brook') + _is('B4', 'none yet') + '<c r="C4"><v>36526.6</v></c><c r="D4"><v>0</v></c>'
        + _is('E4', 'none') + _is('F4', 'n/a') + '<c r="G4" t="str"><v>unknown</v></c><c r="H4"><v>12345</v></c>' + _is('I4', 'to follow')
        + _is('J4', '-') + _is('K4', '-') + _is('L4', '-') + '</row>'
        '<row r="5">' + _is('A5', 'Theo Marsh') + '<c r="B5" t="str"><v>M-0107</v></c><c r="C5"><v>0</v></c><c r="D5"><v>447700900461</v></c>'
        + '<c r="E5"><v>12</v></c><c r="F5"><v>52410</v></c><c r="G5"><v>12345678.5</v></c><c r="H5"><v>-9434765919</v></c></row>'
        '<row r="6">' + _is('A6', 'Paid members') + _is('B6', 'Paid members') + '<c r="C6"><v>90000</v></c><c r="D6"><v>07700900461</v></c></row>'
        '<row r="7">' + _is('A7', 'Total') + '<c r="B7"><f>COUNTA(B2:B5)</f><v>4</v></c><c r="C7"><v>1e5</v></c><c r="D7"><v>7.7009E9</v></c></row>'
        '</sheetData></worksheet>')},
]

# Comments by one set of people and tracked changes by another: the
# inventory names each separately.
COMMENTED = [
    {'name': 'word/document.xml', 'xml': (
        '<w:document><w:body><w:p><w:ins w:id="1" w:author="Tracked Person"><w:r><w:t>added words</w:t></w:r></w:ins>'
        '<w:del w:id="2" w:author="Tracked Person"><w:r><w:delText>old words</w:delText></w:r></w:del>'
        '<w:del w:id="3" w:author="Second Editor"><w:r><w:delText>more</w:delText></w:r></w:del><w:ins w:id="4"><w:r><w:t>no author</w:t></w:r></w:ins>'
        '<w:r><w:rPr><w:b/><w:rPrChange w:id="5" w:author="Format Person"><w:rPr/></w:rPrChange></w:rPr><w:t>formatted</w:t></w:r></w:p>'
        '<w:p><w:commentRangeStart w:id="1"/><w:r><w:t>Commented text</w:t></w:r><w:commentRangeEnd w:id="1"/></w:p></w:body></w:document>')},
    {'name': 'word/comments.xml', 'xml': (
        '<w:comments><w:comment w:id="1" w:author="Ada Okafor" w:initials="AO"><w:p><w:r><w:t>First</w:t></w:r></w:p></w:comment>'
        '<w:comment w:id="2" w:author="Harriet Lowe"><w:p><w:r><w:t>Second</w:t></w:r></w:p></w:comment>'
        '<w:comment w:id="3" w:author="Ada Okafor"><w:p><w:r><w:t>Third</w:t></w:r></w:p></w:comment>'
        '<w:comment w:id="4"><w:p><w:r><w:t>Nobody wrote this</w:t></w:r></w:p></w:comment></w:comments>')},
]
ONE_COMMENT = [
    {'name': 'word/document.xml', 'xml': '<w:document><w:body><w:p><w:r><w:t>Plain words</w:t></w:r></w:p></w:body></w:document>'},
    {'name': 'word/comments.xml', 'xml': '<w:comments><w:comment w:id="1" w:author="Tracked Person"><w:p><w:r><w:t>Only one</w:t></w:r></w:p></w:comment></w:comments>'},
]
NOBODY_COMMENTED = [
    {'name': 'word/document.xml', 'xml': '<w:document><w:body><w:p><w:del w:author="Editor"><w:r><w:delText>gone</w:delText></w:r></w:del></w:p></w:body></w:document>'},
    {'name': 'word/comments.xml', 'xml': '<w:comments><w:comment w:id="1"><w:p/></w:comment><w:comment w:id="2" w:author=""><w:p/></w:comment></w:comments>'},
]

# Statements whose descriptions run on to the next lines, some with the
# balance (or two amounts) at the end; a line that starts with a date, a
# long line, a line of amounts alone and the stop words all end the run.
STATEMENT_TEXTS = [
    'Date Description Paid out Paid in Balance\n'
    '01 Mar 2026 Card payment 12.50\nTESCO STORES HOVE 512.86\n'
    '02 Mar 2026 Transfer from J SMITH 250.00\nholiday money 762.86\n'
    '03 Mar 2026 Council tax 120.00 642.86\nBalance carried forward 642.86\n'
    '04 Mar 2026 Gym 29.99\nMonthly fee 1.00 2.00 3.00\n'
    '05 Mar 2026 Rent 895.00\nTotal 895.00\n'
    '06 Mar 2026 Coffee 3.10\nA very long continuation line that goes on and on well past sixty characters in all 3.10\n'
    '07 Mar 2026 Lunch 7.50\n9.99 10.00\n'
    '08 Mar 2026 Bus 2.40\n12/03 note written on a line that starts with a date\nmore words\n'
    '09 Mar 2026 Books 15.00\nPage 2 of 3\n'
    '10 Mar 2026 Salary COPPERLEAF 1,912.37\nSTUDIOS LTD\nPAYROLL REF 2,554.88\n'
    '11 Mar 2026 Fuel 40.00\nfirst line\n  second line, indented 1.00\nthird line',
    'Date Details Money out Money in Balance\nBalance brought forward 500.00\n'
    '01/03/2026 Card payment 12.50\nTESCO STORES 487.50\n'
    '02/03/2026 Transfer from savings 250.00\n737.50\n'
    '03/03/2026 Direct debit 100.00\nCOUNCIL TAX REF 1234 5678 637.50\n'
    '04/03/2026 Refund 5.00\n   \nNot joined after a blank line 642.50\n'
    '05/03/2026 Cash -20.00\ncontinued overleaf\n'
    '2026-03-06 Interest paid 0.12\ngross 642.62',
]

# References written with single spaces between digits, and dates of birth
# with "is" or "was" between the label and the date.
FINDER_TEXTS = [
    'Membership number 1234 5678 is active. Customer ref: AB12 3456 7890, call us. Policy no. 12 345 678 9 and nothing else. '
    'Reference 1234  5678 has two spaces. Member no 1234 5678 9012 3456 7890 1234 5678 9012 3456 is too long. '
    'Account ref 1234 then 5678. Our ref: 4521 / 2026. Ref 12 AB 34. Booking reference 77 12 and student id 2026 0001.\n'
    'Loan agreement number 1234 5678 9 ends here. Claim no: 2019 2020 2021',
    'Date of birth is 3 March 1999. DOB was 14/07/2003. date of birth: is 01/02/1990. Birth date   was   5 May 1990.\n'
    'D.O.B. is 12.12.2012 and born was 2001, born on is 4 April 1988, Date of birth was: 1 May 1970, dob  IS  02-03-2004.',
]

HEADERS = ['Email address', 'E-mail', 'Mobile', 'Contact number', 'Sort code', 'Account no', 'Bank account', 'National Insurance', 'NI number',
           'Date of birth', 'DOB', 'Birthday', 'Post code', 'Zip', 'Address', 'Address line 2', 'Town', 'Home address', 'Name', 'Surname', 'Player',
           'IBAN', 'Card number', 'NHS no', 'Student ID', 'Membership no', 'Passport', 'Payroll number', 'Amount', '', None, 'x' * 41, '  Name  ',
           'Names', 'Telephone bill', 'Teleworking']


def _b64(data):
    return base64.b64encode(data).decode('ascii')


def _rescue_inputs():
    """PDFs to rescue: the cut-short sample, one whose page tree names a page
    that is gone, one whose table of contents is wrong but whose pages are
    all there, a statement cut at several places, a text file and a PDF
    with no pages."""
    from .helpers import make_pdf, text_op
    with open(os.path.join(ROOT, 'samples', 'awkward', 'statement-cut-short.pdf'), 'rb') as f:
        cut = f.read()
    with open(os.path.join(ROOT, 'samples', 'statement-march.pdf'), 'rb') as f:
        march = f.read()
    two = make_pdf([{'content': text_op(40, 700, 'Page one')}, {'content': text_op(40, 700, 'Page two')}])
    missing = two.replace(b'/Kids [5 0 R 7 0 R]', b'/Kids [5 0 R 70 0 R]')
    assert missing != two
    wrong_xref = march.replace(b'startxref\n', b'startxref\n9', 1)
    return [cut, missing, wrong_xref, march[:len(march) // 3], march[:len(march) * 9 // 10], b'This is a text file, not a PDF\n',
            b'%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj', b'%PDF-1.4\n3 0 obj\n<< /Type /Page >>\nstream\nno end', two]


def _zip_inputs():
    """Zips to read: the letter cut at several places, a zip written as a
    stream (each part followed by a data descriptor), one with a locked part
    and some that are not zips at all."""
    import zipfile

    class Unseekable(io.RawIOBase):
        def __init__(self):
            self.buf = bytearray()

        def writable(self):
            return True

        def write(self, b):
            self.buf += b
            return len(b)
    with open(os.path.join(ROOT, LETTER), 'rb') as f:
        letter = f.read()
    stream = Unseekable()
    with zipfile.ZipFile(stream, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('a.txt', 'hello ' * 40)
        z.writestr('b.txt', 'world')
    locked = bytearray(D.zip_entries([{'name': 'x.txt', 'data': 'secret ' * 20}]))
    locked[6] |= 1
    return [letter[:2000], letter[:6000], letter[:len(letter) - 30], bytes(stream.buf[:-40]), bytes(locked[:60]),
            bytes([1, 2, 3, 4, 5]), b'PK\x03\x04' + b'\0' * 10, D.zip_entries([{'name': 'a.txt', 'data': 'hi ' * 30}])[:-22]]


def _unzip_result(data):
    try:
        entries = D.unzip(data)
    except D.DocxError as e:
        return {'error': str(e)}
    return {'rescued': bool(getattr(entries, 'rescued', False)), 'entries': [{'name': e['name'], 'data': e['data']} for e in entries]}


def build_cases():
    """(group, case for the app, Python function giving the same result)."""
    cases = []
    add = lambda group, case, fn: cases.append((group, case, fn))  # noqa: E731
    texts = [t['text'] for t in fixture('agreement-texts.json')['texts']] + STATEMENT_TEXTS + FINDER_TEXTS
    words = ['Ada Okafor', 'Harriet Lowe']
    for purpose in ('landlord', 'official', 'public', 'anonymise'):
        kinds = F.kinds_for_purpose(purpose)
        for t in texts:
            o = {'kinds': kinds, 'words': words}
            add('findAll', {'op': 'findAll', 'text': t, 'opts': o}, lambda t=t, o=o: F.find_all(js.to_units(t), copy.deepcopy(o)))
    every = {k['id']: True for k in F.KINDS}
    for t in texts:
        o = {'kinds': every, 'words': ['Mira Okafor', 'Zoë Brontë', '52-41-08', 'a.b'], 'keep': ['help@fenmoor.example', 'Hove', '  ']}
        add('findAll', {'op': 'findAll', 'text': t, 'opts': o}, lambda t=t, o=o: F.find_all(js.to_units(t), copy.deepcopy(o)))
    add('findAll', {'op': 'findAll', 'text': texts[0], 'opts': {'kinds': {}}}, lambda: F.find_all(texts[0], {'kinds': {}}))
    add('findAll', {'op': 'findAll', 'text': texts[0]}, lambda: F.find_all(texts[0]))
    for e in ['Mira Okafor', '  ada   okafor ', "Mary-Jane O'Neil Smith", 'One', 'A B C D', 5, None, 'Zoë Brontë']:
        add('words', {'op': 'wordVariants', 'entry': e}, lambda e=e: F.word_variants(e))
    values = ['4000 0012 3456 7899', '4000 0012 3456 7898', 'GB11 FENM 5241 0831 9266 04', 'gb11fenm52410831926604', 'DE89 3704 0044 0532 0130 00',
              '943 476 5919', '943 476 5918', 'PX 52 71 06 A', 'QQ 12 34 56 C', 'GB 12 34 56 A', 'AB 12 34 56 E', '', 'NO9386011117947']
    add('validators', {'op': 'validators', 'values': values}, lambda: [[F.luhn_valid(v), F.iban_valid(v), F.nhs_valid(v), F.ni_valid(v)] for v in values])
    statement_texts = [t['text'] for t in fixture('agreement-texts.json')['texts'] if 'statement' in t['source'] or 'Balance' in t['text']] + STATEMENT_TEXTS
    for t in statement_texts:
        add('statement', {'op': 'statementRows', 'text': t}, lambda t=t: F.find_statement_rows(t)['rows'])
        for rule, keep in (('spending', []), ('all', ['rent', 'Gym']), ('none', []), ('spending', ['  SALARY '])):
            add('statement', {'op': 'rowsToHide', 'text': t, 'rule': rule, 'keep': keep},
                lambda t=t, rule=rule, keep=keep: [r['line'] for r in F.statement_rows_to_hide(F.find_statement_rows(t)['rows'], rule, keep)])
    pages = [
        [item('Ms Mira Okafor', 40, 760), item('Statement period', 340, 760), item('Flat 3', 40, 746), item('1 March 2026 to 31 March 2026', 340, 748),
         item('27 Larch Row', 40, 733), item('Sort code: 52-41-08', 340, 728), item('Hove', 40, 720), item('Account number: 31926604', 340, 715), item('BN3 9ZX', 40, 707)],
        [item('Date', 40, 640), item('Description', 100, 640), item('Paid out', 350, 640, 10, 40), item('Paid in', 435, 640, 10, 35), item('Balance', 520, 640, 10, 35),
         item('01 Mar', 40, 620), item('Rent', 100, 620), item('895.00', 360, 620, 10, 30), item('525.36', 525, 620, 10, 30),
         item('15 Mar', 40, 605), item('Refund', 100, 605), item('46.20', 445, 605, 10, 25), item('571.56', 525, 605, 10, 30)],
        [item('World', 100, 700), item('Hello', 40, 700), item('Below', 40, 680), item(' spaced', 140, 700), item('', 10, 10)],
        # Descriptions running on to a second line, the balance at its end
        # landing in the balance column.
        [item('Date', 40, 640), item('Description', 100, 640), item('Paid out', 350, 640, 10, 40), item('Paid in', 435, 640, 10, 35), item('Balance', 520, 640, 10, 35),
         item('01 Mar', 40, 620), item('Card payment', 100, 620), item('12.50', 360, 620, 10, 25),
         item('TESCO STORES HOVE', 100, 607), item('512.86', 525, 607, 10, 30),
         item('02 Mar', 40, 594), item('Transfer from', 100, 594), item('250.00', 445, 594, 10, 30),
         item('J SMITH holiday', 100, 581), item('762.86', 525, 581, 10, 30),
         item('03 Mar', 40, 568), item('Council tax', 100, 568), item('120.00', 360, 568, 10, 30), item('642.86', 525, 568, 10, 30),
         item('Balance carried forward', 100, 555), item('642.86', 525, 555, 10, 30)],
        # Pieces that touch or overlap a little: a space only where a new word starts.
        [item('Our member', 40, 700, 10, 50), item('Tomasz', 89, 700, 10, 30), item('total:', 40, 680, 10, 30), item('(12', 70, 680, 10, 15),
         item('Mem', 40, 660, 10, 15), item('bership', 55, 660, 10, 35), item('far', 40, 640, 10, 15), item('Over', 50, 640, 10, 20),
         item('ref 12', 40, 620, 10, 30), item('34', 69, 620, 10, 10), item('Ends.', 40, 600, 10, 25), item('Next', 65, 600, 10, 20),
         item('x)', 40, 580, 10, 10), item('Y', 50.5, 580, 10, 5), item('ab', 40, 560, 10, 10), item('Cd', 46, 560, 10, 10)],
    ]
    for name in ('samples/statement-march.pdf', 'samples/statement-february-blacked-out.pdf', 'samples/payslip-march.pdf'):
        pages += sample_items(name)
    for k, items in enumerate(pages):
        for purpose in ('public', 'anonymise'):
            o = {'kinds': F.kinds_for_purpose(purpose), 'words': words}

            def on_page(items=items, o=o):
                pg = G.build_page_text(items)
                return {'page': pg, 'finds': F.find_all(pg['text'], dict(o, page=pg))}
            add('page', {'op': 'findAllOnPage', 'items': items, 'opts': o}, on_page)

        def columns(items=items):
            pg = G.build_page_text(items)
            cf = G.column_finder(pg)
            return {'columns': cf.columns, 'rows': F.find_statement_rows(pg['text'], cf)['rows']}
        add('page', {'op': 'statementOnPage', 'items': items}, columns)
    odd = [item('Flat', 40, 700), {'str': 'UP', 'transform': [0, 10, -10, 0, 50, 50], 'width': 12, 'height': 10, 'fontName': 'f', 'hasEOL': False},
           {'str': 'iiWW', 'transform': [10, 0, 0, 10, 0, 0], 'width': 24, 'height': 10, 'fontName': 'm', 'hasEOL': False},
           {'str': 'Tilted', 'transform': [7, 7, -7, 7, 200, 300], 'width': 0, 'height': 10, 'fontName': 'f', 'hasEOL': True},
           {'str': 'Upside', 'transform': [-9, 0, 0, -9, 400, 400], 'width': 30, 'height': 9, 'fontName': 'f', 'hasEOL': False}]
    for o in ({}, {'monoFonts': {'m': True}}):
        add('page', {'op': 'buildPageText', 'items': odd, 'opts': o}, lambda o=o: G.build_page_text(odd, o))
    astral = [item('Call \U0001F600 07700 900461', 40, 700), item('\U0001D400\U0001D401 after', 40, 680)]
    add('page', {'op': 'buildPageText', 'items': astral}, lambda: G.build_page_text(astral, units=True))
    add('page', {'op': 'coverage', 'items': astral, 'start': 8, 'end': 20, 'pad': None, 'inkOk': None}, lambda: coverage(astral, 8, 20, units=True))
    line = [item('Account 31926604 ok', 40, 700, 10, 95), item('Second line here', 40, 686)]
    for start, end, pad, ink in ((8, 16, None, None), (0, 7, 0, None), (8, 16, 2.5, [False] * 7 + [True] * 40), (0, 40, None, None)):
        add('page', {'op': 'coverage', 'items': line, 'start': start, 'end': end, 'pad': pad, 'inkOk': ink},
            lambda start=start, end=end, pad=pad, ink=ink: coverage(line, start, end, pad, ink))
    # Two columns on the same lines: the words left are written back one by one.
    columns = [item('Account holder: Jo Bloggs', 40, 700, 11), item('Sort code: 12-34-56', 330, 700, 11),
               item('Address: 4 Mill Lane', 40, 682, 11), item('Branch: High Street', 330, 682, 9), item('wide  gap', 40, 664, 10, 80)]
    for start, end in ((40, 48), (0, 0), (60, 75)):
        add('page', {'op': 'coverage', 'items': columns, 'start': start, 'end': end, 'pad': None, 'inkOk': None},
            lambda start=start, end=end: coverage(columns, start, end))
    ink_items = [item('Sort code 52-41-08', 340, 728), item('Ghost', 700, 728), item('tiny words here', 40, 500, 1.5), item('Under the box', 40, 480)]
    for classes in (['visible'], ['covered', 'visible', 'covered'], ['blank'], ['covered'], ['unknown', 'blank', 'blank']):
        def ink_page(classes=classes):
            pg = G.build_page_text(ink_items)
            words, chars = G.page_words(pg), G.page_chars(pg)
            wc = G.word_classes(pg, chars, [classes[k % len(classes)] for k in range(len(chars))])
            return {'words': words, 'classes': wc, 'groups': G.ink_findings(pg, words, wc, [0, 0, 595, 842])}
        add('ink', {'op': 'inkPage', 'items': ink_items, 'charClasses': classes, 'pageBox': [0, 0, 595, 842]}, ink_page)
    rng = random.Random(7)
    samples = [[0.02] * 50, [0.5] * 50, [1] * 50, [0.1 if i % 4 == 0 else 1 for i in range(50)], [], [0.86] * 3,
               [rng.random() for _ in range(400)], [0.9 + rng.random() * 0.05 for _ in range(397)], [0.3 + rng.random() * 0.1 for _ in range(123)]]
    add('ink', {'op': 'ink', 'samples': samples}, lambda: [{'st': G.ink_stats(s), 'cls': G.classify_ink(G.ink_stats(s))} for s in samples])
    for spec, count in (('all', 3), ('odd', 5), ('2-end', 4), ('1, 3-4, 9', 5), ('', 2), (None, 2), ('last', 0), ('first', 3), ('even', 1),
                        ('5-2', 6), ('x, 2;3 4', 5), (' ODD ', 4), (0, 3), ('0-2', 3), ('3-END', 5)):
        add('pages', {'op': 'pageList', 'spec': spec, 'count': count}, lambda spec=spec, count=count: G.parse_page_list(spec, count))
    with open(os.path.join(ROOT, 'samples', 'statement-february-blacked-out.pdf'), 'rb') as f:
        feb = f.read()
    for data in (feb, b'%PDF-1.4\n1 0 obj\n%%EOF\n', b'%PDF-1.4\nx\n%%EOF\nupdate\n%%EOF\n', b'%PDF-1.4\n1 0 obj <</Linearized 1>>\n%%EOF\nrest\n%%EOF\n',
                 b'%PDF-1.4\n%%EOF\r\n\r\nmore%%EOF', b'no markers at all', b'%%EOF%%EOF'):
        b64 = base64.b64encode(data).decode('ascii')
        add('versions', {'op': 'versions', 'data': b64}, lambda data=data: G.pdf_version_ends(data))
    pairs = [('Payday advance Swiftcash Loans 250.00', 'Transfer in 250.00 Student Loans'), ('Balance 1,233.20', 'Balance 1,233.20'),
             ('Email: A@B.example, Rent; £895.00 -- x ...a.b.c.', 'rent'), ('One two\nthree  four:', 'TWO'), ('', 'x')]
    for a, b in pairs:
        add('versions', {'op': 'wordsDropped', 'earlier': a, 'later': b}, lambda a=a, b=b: G.words_dropped(a, b))
    removed = [{'text': '52-41-08', 'kind': 'sortcode'}, {'text': 'Mira Okafor', 'kind': 'word'}, {'text': '31926604', 'kind': 'account'},
               {'text': '7899', 'kind': 'cardend'}, {'text': 'ab', 'kind': 'word'}, {'text': '52 41 08', 'kind': 'sortcode'}, {'text': '(0)', 'kind': 'phone'}]
    numbers = [{'text': '401277', 'kind': 'sortcode'}, {'text': '4000 0012 3456 7899', 'kind': 'card'}, {'text': '07700 900461', 'kind': 'phone'},
               {'text': 'GB11 FENM 5241 0831 9266 04', 'kind': 'iban'}, {'text': 'Flat 3', 'kind': 'address'}, {'text': 'CL-0417', 'kind': 'ref'},
               {'text': '120/CA48211', 'kind': 'ref'}, {'text': '£1,234.56', 'kind': 'money'}, {'text': '123', 'kind': 'word'}]
    proof_texts = ('Sort code: \u2588\u2588 Account', 'sort code 524108', 'MIRA  OKAFOR', '3192 6604', 'balances 12.50 300.00 41.20', '43.37 899.72',
                   '5-2-4-1-0-8 x', 'Card 4000001234567899 ends (7899).', 'ref 40-12-77; call 07700900461', 'x 1234.56 y and 0417',
                   'IBAN GB11FENM52410831926604', 'Flat 3, 27 Larch Row', 'cl0417 and 120 CA48211', 'a 12 34 56 78 90 b', '\u00a052\u00a041\u00a008\u00a0', '', '1123 and 1234')
    for t in proof_texts:
        for rm in (removed, numbers):
            add('proof', {'op': 'proveGone', 'removed': rm, 'text': t}, lambda t=t, rm=rm: G.prove_gone(rm, t))
    inputs = ['{not json', 'null', '5', '"str"', '[]', '{}', 'NaN', '{"purpose": "official", "words": ["x"]}',
              {'purpose': 'nope', 'kinds': {'email': False, 'wizard': True}, 'quality': {'dpi': 9000}, 'templates': [{'x': 3}]},
              {'purpose': 'public', 'words': [' Ada ', 5, None, True, '', [1, 2], 1.5], 'keep': 'notalist', 'statement': 'all',
               'templates': [{'x': 0, 'y': 0.5, 'w': 1, 'h': 0.0001, 'pages': 0, 'file': 'a.pdf', 'label': 7}, {'x': '0', 'y': 0, 'w': 0, 'h': 0},
                             {'x': True, 'y': 0, 'w': 0, 'h': 0}, None, 5, {'x': 1.0001, 'y': 1, 'w': 0.25, 'h': 0.5, 'pages': '2-end'}],
               'style': {'fill': 'white', 'label': 'yes'}, 'quality': {'dpi': '300', 'format': 'png', 'jpegQuality': '0.5'},
               'extras': {'forms': 'remove', 'links': 0, 'flattenAll': 'x', 'unknownExtra': True}},
              {'tool': 'other', 'purpose': ['official'], 'kinds': ['a', 'b'], 'quality': {'dpi': 72.5}, 'extras': {'forms': 'weird'}},
              {'style': 'black', 'quality': 5, 'extras': [1]}, {'purpose': 'anonymise', 'kinds': {'name': 0, 'date': 'yes'}, 'quality': {'dpi': [150], 'jpegQuality': 1}},
              {'quality': {'dpi': 600.5}}, {'quality': {'dpi': 599.5, 'jpegQuality': 0.29}}, {'purpose': 5, 'statement': 'some'}, {'tool': 'nothing-underneath', 'purpose': ''},
              {'purpose': 'constructor'}, {'purpose': 'toString', 'kinds': {'constructor': True, 'hasOwnProperty': False, 'email': False}},
              '{"purpose": "__proto__", "kinds": {"__proto__": true, "valueOf": true}}', {'extras': {'links': True}}]
    for x in inputs:
        add('rules', {'op': 'parseRules', 'input': x}, lambda x=x: R.parse_rules(copy.deepcopy(x)))
    custom = R.default_rules()
    custom.update(words=['Mira Okafor', 'Zoë'], purpose='public', templates=[{'x': 0.5, 'y': 0.1, 'w': 0.2, 'h': 0.05, 'pages': 'all', 'file': '', 'label': ''}])
    custom['quality']['jpegQuality'] = 1
    for r in (R.default_rules(), custom, R.parse_rules(inputs[9])['rules']):
        add('rules', {'op': 'rulesToJson', 'rules': r}, lambda r=r: R.rules_to_json(r))
    entries = [{'file': 'a.pdf', 'where': 'page 1', 'kind': 'account', 'why': 'Labelled', 'text': '31926604'},
               {'file': 'b, c.docx', 'where': 'Body paragraph 2', 'kind': 'box', 'why': 'A box on every page', 'text': ''},
               {'file': '=cmd.pdf', 'where': None, 'kind': 'word', 'why': 'Say "hi"\nthere', 'text': '+44 \U0001F600'},
               {'file': '@x', 'where': '-1', 'kind': 'nosuchkind', 'why': 'x\ry'}]
    for with_text in (False, True):
        add('csv', {'op': 'redactionLog', 'entries': entries, 'withText': with_text}, lambda w=with_text: R.redaction_log(entries, w))
    cols = [{'label': 'A', 'key': 'a'}, {'label': '=B', 'key': 'b'}]
    rows = [{'a': '=SUM(A1)', 'b': 3}, {'a': None, 'b': 'x,y'}, {'b': False}, {'a': 1.5, 'b': '-'}]
    add('csv', {'op': 'toCsv', 'rows': rows, 'cols': cols}, lambda: R.to_csv(rows, cols))
    for name, suffix in (('statement-march.pdf', None), ('a/b:c?.pdf', None), ('', None), (None, 'fixed'), ('.pdf', None), ('name.', None),
                         ('a.tar.gz', None), ('Résumé (final).docx', None), ('日本語.pdf', None), ('x.verylongext', None), ('émoji \U0001F600.pdf', None),
                         ('   .pdf', None), ('file.PDF', 'fixed'), ('a_b-c d.e.f', None), ('two\nlines.pdf', None), ('tab\there\r\n.pdf', None),
                         ('a\u2028b.pdf', None), ('end\n', 'fixed'), ('\n\n.docx', None)):
        add('names', {'op': 'outputName', 'name': name, 'suffix': suffix}, lambda n=name, s=suffix: R.output_name(n, s))
    heads = [('a.pdf', b'%PDF-1.7'), ('a.pdf', b'hello'), ('a.docx', b'PK\x03\x04'), ('A.XLSX', b'PK\x03\x04'), ('a.zip', b'PK'), ('a.dotx', b'PK'),
             ('x.png', b'\x89PNG\r\n'), ('x.jpg', b'\xff\xd8\xff'), ('x', b'RIFF\0\0\0\0WEBPVP8 '), ('x', b'GIF89a'), ('a.doc', b'\xd0\xcf\x11\xe0'),
             ('p.heic', b'\0\0\0\x18ftypheic'), ('x.txt', b'plain'), ('late.bin', b'junk' * 100 + b'%PDF-1.4'), ('e.pdf', b'')]
    for name, data in heads:
        add('names', {'op': 'fileKind', 'name': name, 'data': base64.b64encode(data).decode('ascii')}, lambda n=name, d=data: R.file_kind(n, d))
    for facts in fixture('agreement-facts.json')['facts']:
        add('inventory', {'op': 'inventory', 'facts': facts}, lambda f=facts: G.pdf_inventory_items(copy.deepcopy(f)))
    for xml in ('<a x="1 &amp; 2"><b>Tom &amp; Jerry &lt;3</b></a>', 'Tom &amp; Jerry &#x41;&#66;&#x1F600;&QUOT;&Amp;', '<!-- c --><![CDATA[<x>]]><?pi x?>a < b <c/>d',
                '<w:t xml:space="preserve"> x </w:t>< broken', ''):
        add('xml', {'op': 'xml', 'xml': xml}, lambda x=xml: {'tokens': D.xml_tokens(x), 'decoded': D.decode_xml(x)})
    add('docx', {'op': 'docxInventory', 'file': LETTER}, lambda: D.docx_inventory(letter_entries()))
    variants = []
    for change in ('default', 'labels', 'keep-changes', 'words', 'keep-metadata', 'keep-comments-hidden', 'public', 'remove-links'):
        rules = R.default_rules()
        if change == 'labels':
            rules['style']['label'] = True
        elif change == 'keep-changes':
            rules['extras']['changes'] = False
            rules['words'] = ['late payments']
        elif change == 'words':
            rules['words'] = ['Harriet Lowe']
        elif change == 'keep-metadata':
            rules['extras']['metadata'] = False
            rules['words'] = ['Harriet Lowe', 'Mira Okafor']
        elif change == 'keep-comments-hidden':
            rules['extras'].update(comments=False, hidden=False)
            rules['words'] = ['Mira']
        elif change == 'public':
            rules.update(kinds=F.kinds_for_purpose('public'), words=['Harriet Lowe'])
        elif change == 'remove-links':
            rules['extras']['links'] = True
        variants.append(rules)
    for rules in variants:
        add('docx', {'op': 'docxFindList', 'file': LETTER, 'rules': rules, 'opts': opts_of(rules)}, lambda r=rules: D.docx_find_list(letter_entries(), r, opts_of(r)))
        add('docx', {'op': 'docxReadParts', 'file': LETTER, 'rules': rules}, lambda r=rules: D.docx_read_parts(letter_entries(), r))
        add('docx', {'op': 'docxRedact', 'file': LETTER, 'rules': rules, 'opts': opts_of(rules)},
            lambda r=rules: docx_result(D.docx_redact(letter_entries(), r, opts_of(r), set())))
    skip_rules = variants[1]
    skip = [f['key'] for f in D.docx_find_list(letter_entries(), skip_rules, opts_of(skip_rules)) if f['kind'] == 'phone'][:1]
    add('docx', {'op': 'docxRedact', 'file': LETTER, 'rules': skip_rules, 'opts': opts_of(skip_rules), 'skip': skip},
        lambda skip=skip: docx_result(D.docx_redact(letter_entries(), skip_rules, opts_of(skip_rules), set(skip))))
    for data in _rescue_inputs():
        add('rescue', {'op': 'rescuePdf', 'data': _b64(data)}, lambda data=data: G.rescue_pdf(data))
    for data in _zip_inputs():
        add('rescue', {'op': 'unzip', 'data': _b64(data)}, lambda data=data: _unzip_result(data))
    logs = [[], [{'kind': 'phone'}, {'kind': 'txn'}, {'kind': 'phone'}, {'kind': 'box'}, {'kind': 'page'}, {'kind': 'email'}, {'kind': 'txn'}],
            [{'kind': 'covered', 'text': 'x'}, {'kind': 'word'}, {'kind': 'url'}, {'kind': 'money'}, {'kind': 'ip'}, {'kind': 'ni'}, {'kind': 'nosuch'}],
            [{'kind': 'ni'}, {'kind': 'ni'}, {'kind': 'nhs'}], [{'kind': 'ni'}]]
    for log in logs:
        add('handover', {'op': 'summariseLog', 'log': log}, lambda log=log: R.summarise_log(log))
    sets = [[{'outName': 'statement redacted.pdf', 'log': logs[1]}],
            [{'outName': 'a redacted.pdf', 'log': logs[1]}, {'outName': 'b redacted.docx', 'log': logs[2]}, {'outName': 'c redacted.xlsx', 'log': []}],
            [{'outName': 'plain redacted.pdf', 'log': []}], [], [{'outName': 'payslip redacted.pdf', 'log': logs[3]}],
            [{'outName': 'p60 redacted.pdf', 'log': logs[4]}, {'outName': 'members redacted.xlsx', 'log': logs[3]}]]
    for purpose in ('landlord', 'official', 'public', 'anonymise', 'nonsense'):
        for files in sets:
            add('handover', {'op': 'handoverNote', 'files': files, 'purpose': purpose}, lambda files=files, purpose=purpose: R.handover_note(files, purpose))
    add('xlsx', {'op': 'columnKind', 'headers': HEADERS}, lambda: [X.column_kind(h) for h in HEADERS])
    add('xlsx', {'op': 'xlsxRead', 'file': BUDGET}, lambda: book_json(X.xlsx_read(budget_entries())))
    add('xlsx', {'op': 'xlsxInventory', 'file': BUDGET}, lambda: X.xlsx_inventory(budget_entries())['items'])
    budgets = []
    for change in ('default', 'keep-hidden', 'labels', 'public'):
        rules = R.default_rules()
        if change == 'keep-hidden':
            rules['extras']['hidden'] = False
        elif change == 'labels':
            rules['style']['label'] = True
        elif change == 'public':
            rules.update(kinds=F.kinds_for_purpose('public'), words=['Mira Okafor'])
        budgets.append(rules)
    for rules in budgets:
        add('xlsx', {'op': 'xlsxFindList', 'file': BUDGET, 'rules': rules, 'opts': opts_of(rules)},
            lambda r=rules: (lambda res: {'list': res['list'], 'book': book_json(res['book'])})(X.xlsx_find_list(budget_entries(), r, opts_of(r))))
        add('xlsx', {'op': 'xlsxRedact', 'file': BUDGET, 'rules': rules, 'opts': opts_of(rules)},
            lambda r=rules: xlsx_result(X.xlsx_redact(budget_entries(), r, opts_of(r), set())))
    skip = [f['key'] for f in X.xlsx_find_list(budget_entries(), budgets[1], opts_of(budgets[1]))['list'] if f['text'] == 'CL-0417']
    add('xlsx', {'op': 'xlsxRedact', 'file': BUDGET, 'rules': budgets[1], 'opts': opts_of(budgets[1]), 'skip': skip},
        lambda skip=skip: xlsx_result(X.xlsx_redact(budget_entries(), budgets[1], opts_of(budgets[1]), set(skip))))
    chart_rules = R.default_rules()
    chart_rules.update(kinds=F.kinds_for_purpose('public'))
    harriet = [f['key'] for f in X.xlsx_find_list(parts_entries(CHART_BOOK), chart_rules, opts_of(chart_rules))['list'] if f['text'] == 'Harriet Lowe']
    for skipped in ([], harriet):
        add('xlsx', {'op': 'xlsxRedact', 'parts': CHART_BOOK, 'rules': chart_rules, 'opts': opts_of(chart_rules), 'skip': skipped},
            lambda skipped=skipped: xlsx_result(X.xlsx_redact(parts_entries(CHART_BOOK), chart_rules, opts_of(chart_rules), set(skipped))))
    for parts in (MEMBERS, ODD_BOOK, CHART_BOOK, MEMBERSHIP):
        add('xlsx', {'op': 'xlsxRead', 'parts': parts}, lambda p=parts: book_json(X.xlsx_read(parts_entries(p))))
        add('xlsx', {'op': 'xlsxInventory', 'parts': parts}, lambda p=parts: X.xlsx_inventory(parts_entries(p))['items'])
        for change in ('default', 'public', 'keep-everything', 'labels'):
            rules = R.default_rules()
            if change == 'public':
                rules.update(kinds=F.kinds_for_purpose('public'), words=['Ada Okafor'])
            elif change == 'keep-everything':
                rules['extras'].update(hidden=False, comments=False, metadata=False)
                rules['words'] = ['Harriet Lowe', 'Plain value']
            elif change == 'labels':
                rules.update(kinds=F.kinds_for_purpose('anonymise'))
                rules['style']['label'] = True
            add('xlsx', {'op': 'xlsxFindList', 'parts': parts, 'rules': rules, 'opts': opts_of(rules)},
                lambda p=parts, r=rules: (lambda res: {'list': res['list'], 'book': book_json(res['book'])})(X.xlsx_find_list(parts_entries(p), r, opts_of(r))))
            add('xlsx', {'op': 'xlsxRedact', 'parts': parts, 'rules': rules, 'opts': opts_of(rules)},
                lambda p=parts, r=rules: xlsx_result(X.xlsx_redact(parts_entries(p), r, opts_of(r), set())))
    for metadata, links in ((True, False), (False, False), (True, True)):
        rules = R.default_rules()
        rules.update(kinds=F.kinds_for_purpose('public'), words=['Ada Okafor', 'Harriet Lowe'])
        rules['extras'].update(metadata=metadata, links=links)

        add('docx', {'op': 'docxXml', 'parts': SYNTHETIC, 'rules': rules, 'opts': opts_of(rules)}, lambda r=rules: docx_xml(SYNTHETIC, r))
    for parts in (COMMENTED, ONE_COMMENT, NOBODY_COMMENTED):
        for change in ('default', 'keep-comments-changes'):
            rules = R.default_rules()
            if change == 'keep-comments-changes':
                rules['extras'].update(comments=False, changes=False)
            add('docx', {'op': 'docxXml', 'parts': parts, 'rules': rules, 'opts': opts_of(rules)}, lambda p=parts, r=rules: docx_xml(p, r))
    return cases


def docx_xml(parts, rules):
    """A Word file made of the parts given: what sealing leaves and what the
    file was found to carry before."""
    entries = parts_entries(parts)
    res = D.docx_redact(copy.deepcopy(entries), rules, opts_of(rules), set())
    return {'entries': [{'name': e['name'], 'data': e['data']} for e in res['entries']], 'log': res['log'], 'inventory': D.docx_inventory(entries)['items']}


@unittest.skipUnless(NODE, 'node is not on PATH, so the app\'s own model cannot be run to compare with; install Node.js to run these')
class Agreement(unittest.TestCase):
    """Python and the app give identical results."""

    @classmethod
    def setUpClass(cls):
        cls.cases = build_cases()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'cases.json')
            with open(path, 'w', encoding='utf-8') as f:
                json.dump([c for _, c, _ in cls.cases], f)
            run = subprocess.run([NODE, os.path.join(ROOT, 'tests', 'js', 'dump.js'), path], capture_output=True, text=True, encoding='utf-8')
        if run.returncode:
            raise RuntimeError('The app\'s model could not be run: ' + run.stderr)
        cls.js_results = json.loads(run.stdout)

    def compare(self, group, errors_allowed=False):
        checked = 0
        for k, (g, case, fn) in enumerate(self.cases):
            if g != group:
                continue
            with self.subTest(op=case['op'], case=k):
                want = self.js_results[k]
                if not errors_allowed:
                    self.assertNotIn('error', want if isinstance(want, dict) else {}, 'the app failed on this case')
                got = norm(json.loads(json.dumps(norm(fn()))))
                self.assertEqual(got, want, json.dumps(case, ensure_ascii=False)[:300])
            checked += 1
        self.assertGreater(checked, 0)
        return checked

    def test_find_all_over_the_corpus_under_every_purpose(self):
        self.assertGreaterEqual(self.compare('findAll'), 5 * 40)

    def test_word_variants_and_validators(self):
        self.compare('words')
        self.compare('validators')

    def test_statement_rows(self):
        self.compare('statement')

    def test_pages_columns_and_coverage(self):
        self.compare('page')

    def test_ink(self):
        self.compare('ink')

    def test_page_lists(self):
        self.compare('pages')

    def test_earlier_versions_and_dropped_words(self):
        self.compare('versions')

    def test_prove_gone(self):
        self.compare('proof')

    def test_rules_files(self):
        self.compare('rules')

    def test_record_csv_bytes(self):
        self.compare('csv')

    def test_names_and_file_kinds(self):
        self.compare('names')

    def test_pdf_inventory(self):
        self.compare('inventory')

    def test_xml_tokens(self):
        self.compare('xml')

    def test_word_documents_byte_for_byte(self):
        self.compare('docx')

    def test_rescuing_files_cut_short(self):
        self.compare('rescue', errors_allowed=True)

    def test_summary_and_note_to_send(self):
        self.compare('handover')

    def test_excel_workbooks_byte_for_byte(self):
        self.assertGreaterEqual(self.compare('xlsx'), 30)


if __name__ == '__main__':
    unittest.main()
