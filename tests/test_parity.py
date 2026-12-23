"""The companion must give the browser app's answers, character for character.

The same cases go through the model inside app/index.html (with node, by way
of parity_dump.js) and through the Python package, and the results are
compared. Needs node; skipped without it.
"""
import base64
import dataclasses
import datetime
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'companion'))

from yournamehere import fields, layout, lists, mail, run as model, slides, textio, values, word, xmltree  # noqa: E402
from yournamehere.job import open_source, plan_job, read_template  # noqa: E402
from yournamehere.output import make_files  # noqa: E402

SAMPLES = ROOT / 'samples'


# ---------------------------------------------------------------- the cases

DATES = ['2026-12-23', '23/12/2026', '3/4/26', '12/25/2026', '2026/1/5', '1.2.2026', '1-2-2026', '31/02/2026', '29/02/2024', '29/02/2023',
         '3 November 2026', '3rd Nov 2026', 'Tue 3 Nov 2026', 'Tuesday, 3rd of November 2026', 'November 3, 2026', 'Sept. 9th 2026', 'ma 3 2026',
         '23/12/2026 14:05', '2026-12-23T09:30:15Z', '2026-12-23 09:30:15.250 +01:00', '23/12/2026 12:15 am', '23/12/2026, 1:07 PM GMT',
         '', '   ', '12', '0999-01-01', 'yesterday', '\u00a05/6/2027\ufeff', '13/13/2026', '1/2/2026 25:61', '3 Foo 2026',
         '2026-12-23 ' + '0' * 40, '٣/٤/٢٠٢٦']
PICTURES = ['d MMMM yyyy', 'dd/MM/yy', 'dddd d MMM', 'ddd', 'yyyy-mm-dd', 'HH:mm', 'h:mm am/pm', 'hh:mm:ss AM/PM', "d 'of' MMMM", '"on" d.M.yyyy', "d ' M", 'mmmm d', 'H.m.s', 'DD MMMM YYYY', 'DD/MM/YY', 'D MMM', 'DDDD', "D 'Day' YYYY"]
NUMBERS = ['1250.5', '£1,250.50', '1.234,56', '12,5', '1,234', '(30)', '-£4.005', '£-4', '1 234 567', '0', '007', '.5', '5.', '1e3', '12%', 'Kč 1 200', '1200 KČ',
           'GBP 12', '€3,50', '--1', '1,2,3', '99999999999999999999999', '2.675', '1.005', '0.045', '-0.4', '', 'n/a', '１２', '123456789.987654321', '50%', ' 12.5 %', '(5%)', '%', '8.125', '1.234.567', '1.234,5', '12.345.678,90']
NUMBER_PICTURES = ['£#,##0.00', '#,##0', '0.0%', '000', '0.00', '#.##', '#', "0 'pts'", '"£"0.00', '#,##0.0# kg', '$0,000', '#.0', '0.000000']
FORMATS = ['upper', 'LOWER', 'caps', 'title', 'firstcap', 'first', 'last', 'initials', 'ordinal', 'nonsense', 'd MMM', '0.0']
NAMES = ['MARCUS ADEYEMI', 'callum mcallister', "siobhán o'neill", 'RHYS AP GWILYM', 'jean-luc de la tour', "ADA'S MUM", 'henry viii', 'Ian MacLeod', 'li wu', 'LI', 'łukasz wiśniewski',
         'ŽLUŤOUČKÝ KŮŇ', 'STRASSE ß', 'İSTANBUL', 'ΟΔΥΣΣΕΥΣ', 'dr. Priya Raman', 'Mr John Smith Jr.', 'Prof Dr Ada', 'Mei Lin Tan', '王小明', '', '  Hannah   Price ', "D’ARCY O’BRIEN", 'a\tb\nc', 'mcdonald', 'Ægir Þórsson', 'ægir þórsson', 'Đorđe Đukić', 'Иван Петров', 'हिन्दी नाम', '%', ' # ', 'x']
EMAILS = ['A@B.co', ' "Jo" <Jo.H@x.org> ', 'mailto:me@x.org', 'me@x', 'a b@x.org', 'a@x..org', 'a@x.org;', '<a@b>', 'é@x.org', 'a@x.org, b@x.org', 'x@y.c0m']
TYPED = ['Name', 'Name:upper', 'Name|friend', 'Date: d MMMM |soon', 'each row', 'A|b|c', 'A:b:c', ' Judges\' comment ', 'Team_name', 'Ünïcode  field', '|', ':']
HEADERS = ['Name', 'First name', 'first_name', 'Surname', 'E-mail address', 'Team', 'Team name', 'Name for your certificate (if different)', 'Date', 'Total Amount', 'Amount',
           'Post code', 'ZIP', 'Ref', 'Organisation', 'Company', 'Judges’ comment', 'Comment', 'Číslo', 'Имя', '', 'Year of study', 'Study', 'the', 'No.', 'Count', 'Last name', 'Full name', 'Player name', 'Player', 'Phone number', 'Фамилия', '%', '£', 'Constructor']
XML = ['<a b="1" c=\'x "y" &amp; z\' d=e f>t &lt; &#233;&#x1F600;<b/><!-- c --><![CDATA[<x>]]></a>', '\ufeff<?xml version="1.0"?><!DOCTYPE x><a><b>open<c></a>after',
       '<a x="1&#10;2&#9;">tail', '<a', '<a b', '<a b="unclosed', 'no tags &amp; &bogus;', '</stray><p/ >x<', '<a =x></a>', '<a:b c:d = "e"\n/>\n']
ADDRESSES = ['a@x.com; Name <b@y.com>, c@z.com', '"Last, First" <a@b.co>; d@e.co', ' ; ,', 'No Address', 'Žofie <z@x.cz>']
EXPORTS = ['a,b\n1,2\n', 'a;b;c\r\n1;"x;y";3\r\n', 'a\tb\n"line\nbreak"\t"say ""hi"""\n', 'a|b\n1|2', '="0012",x\ny,"z"tail\n', 'one\ntwo\nthree', ' "q" ,w\n1,2', '"never closed,1\n2,3', '\r\r\n\n', 'a,b,c\n1,2\n1,2,3\n']


def function_calls():
    calls = [['parseDate', d, o] for d in DATES for o in ('dmy', 'mdy')]
    calls += [['formatValue', '3/11/2026 09:05:07', p] for p in PICTURES] + [['formatValue', '23 December 2026', p] for p in PICTURES]
    calls += [['parseNumber', n] for n in NUMBERS]
    calls += [['formatNumber', n, p] for n in (0, 1, -1.5, 1234.5, 0.045, 1.005, 2.675, 999.995, -0.4, 1234567.891, 1e21, 0.1 + 0.2) for p in NUMBER_PICTURES]
    calls += [['formatValue', v, f] for v in ('ada lovelace', '21', '3/11/2026', '-1.5', 'ÉCOLE d’été', '', '85%', '12.5 % ') for f in FORMATS]
    calls += [['ordinal', n] for n in (0, 1, 2, 3, 4, 11, 12, 13, 21, 22, 101, 111, -1, 1e21)]
    calls += [[fn, n] for fn in ('titleCaseName', 'firstWord', 'lastWord', 'initials', 'isTestName', 'fieldKey', 'fileSafe', 'encodeWord') for n in NAMES]
    calls += [['isTestName', n] for n in ('Test Test', 'testing', 'Tess Test', 'ASDF', 'Foo Bar!', '123')]
    calls += [[fn, e] for fn in ('cleanEmail', 'validEmail') for e in EMAILS]
    calls += [['applyCase', n, how] for n in NAMES for how in ('upper', 'lower', 'caps', 'firstCap')]
    calls += [['parseTypedField', t, 'braces'] for t in TYPED]
    calls += [['matchScore', a, b] for a in HEADERS for b in HEADERS]
    calls += [['columnKind', h, v] for h in HEADERS for v in ([], ['£3', '4.50'], ['1/2/2026', '3/2/2026'], ['a@b.co', 'c@d.co', ''])]
    calls += [['fileSafe', s] for s in ('a/b\\c:d*e?', '..hidden. ', 'x' * 120, 'Žluťoučký kůň № 5', '😀 party', ('ab ' * 29) + 'abc😀😀')]
    calls += [['templateLabel', s] for s in ('results-letter.docx', 'a__b--c.d.pdf', '', '.pdf', 'No ending')]
    calls += [['xml', x] for x in XML]
    calls += [['sniffDelimiter', t] for t in EXPORTS] + [['csvRows', t, d] for t in EXPORTS for d in ',;\t|']
    calls += [['parseAddressList', s] for s in ADDRESSES]
    calls += [['qpEncode', s] for s in ('plain', 'ends with space \nand tab\t', 'é' * 40, 'a=b', '😀' * 20, 'x' * 200, '.dot\r\nline', '')]
    calls += [['decodeText', {'$b64': b64(b)}] for b in ENCODED]
    calls += [['colLetter', n] for n in (0, 25, 26, 51, 701, 702)]
    calls += [['toCsv', [['a', 'b,c', 'd"e', ' f', 'g\nh', '', '1']]]]
    calls += [['escHtml', '<a href="x">&</a>']]
    calls += [['charset', cs] for cs in ('iso-8859-1', 'ISO-8859-15', 'iso-8859-10', 'windows-1252', 'latin1', 'latin-1', 'windows-1250', 'iso-8859-2', 'us-ascii', 'nonsense')]
    calls += [['sumColumn', [{'A': a} for a in row], 'A'] for row in (['£1.10', '£2.20'], ['1', '2'], ['1.5', 'x', '2'], ['no'], ['€5', '(2)'], ['0.1', '0.2'], ['85%', '10.5 %'], ['85%', '2'], ['-5%'])]
    return calls


ENCODED = ['naïve £5'.encode('cp1252'), 'plain'.encode(), 'žluť'.encode(), b'\xef\xbb\xbf' + 'ž'.encode(), 'Name,Łódź\n'.encode('utf-16'), b'\xfe\xff' + 'Łódź'.encode('utf-16-be'),
           'Name,Town here'.encode('utf-16-le'), 'Name,Town here'.encode('utf-16-be'), b'\x81\x8d\x90', b'']


def b64(data):
    return base64.b64encode(data).decode('ascii')


def packed(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


VCF = ('BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Dvo=C5=99=C3=A1kov=C3=A1;Tereza;;Ing.\r\n'
       'EMAIL;HOME:old@x.org\r\nitem1.EMAIL;PREF:tereza@x.org\r\nTEL;WORK:1\r\nTEL;CELL:2\r\nEND:VCARD\r\n'
       'BEGIN:VCARD\r\nFN:Jo Harcastle\\, Treasurer\r\nORG:Club;Money\r\nADR;TYPE=home:;;1 High St\\nFlat 2;Town;Kent;TN1 1AA;UK\r\nNOTE:a\r\n folded\r\nEND:VCARD\r\n')

ODS = ('<office:document-content><table:table table:name="People"><table:table-row><table:table-cell><text:p>Name</text:p></table:table-cell>'
       '<table:table-cell><text:p>Joined</text:p></table:table-cell><table:table-cell><text:p>Fee</text:p></table:table-cell></table:table-row>'
       '<table:table-row table:number-rows-repeated="2"><table:table-cell><text:p>Ada<text:s text:c="2"/>L<text:tab/>x</text:p><text:p>two</text:p></table:table-cell>'
       '<table:table-cell office:value-type="date" office:date-value="2026-12-23T00:00:00"/><table:table-cell office:value-type="float" office:value="12.50"/></table:table-row>'
       '<table:table-row table:number-rows-repeated="100000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row></table:table></office:document-content>')


def xlsx(date1904=False):
    """A workbook with dates, shared and rich text, gaps, a hidden sheet and awkward numbers."""
    cells = ('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="D1" t="inlineStr"><is><t>Paid</t></is></c><c r="E1" t="str"><v>When</v></c></row>'
             '<row r="3"><c r="A3" t="s"><v>2</v></c><c r="B3" s="1"><v>46379</v></c><c r="D3" t="b"><v>1</v></c><c r="E3" s="2"><v>46379.75</v></c></row>'
             '<row r="4"><c r="A4" t="s"><v>9</v></c><c r="B4" s="1"><v>0.5</v></c><c r="C4"><v>0.30000000000000004</v></c><c r="D4" t="e"><v>#N/A</v></c><c r="E4"><v>1E+21</v></c></row>'
             '<row><c><v>12345678901234567890</v></c><c><v>x</v></c><c s="1"><v>-70000</v></c><c/><c s="3"><v>3.10</v></c></row>'
             '<row><c s="4"><v>0.15</v></c><c s="5"><v>0.123456789</v></c><c s="6"><v>1234.5</v></c><c s="7"><v>-1234.5</v></c><c s="8"><v>9.9995</v></c></row>'
             '<row><c s="9"><v>0.07</v></c><c s="10"><v>25</v></c><c s="11"><v>0.5</v></c><c s="11"><v>0.99999</v></c><c s="1"><v>0</v></c></row>')
    return packed({
        'xl/workbook.xml': f'<workbook><workbookPr date1904="{int(date1904)}"/><sheets><sheet name="Secret" r:id="r1" state="hidden"/><sheet name="People" r:id="r2"/><sheet name="More" r:id="r1"/></sheets></workbook>',
        'xl/_rels/workbook.xml.rels': '<Relationships><Relationship Id="r1" Target="worksheets/a.xml"/><Relationship Id="r2" Target="/xl/worksheets/b.xml"/></Relationships>',
        'xl/sharedStrings.xml': '<sst><si><t>Name</t></si><si><r><t>Jo</t></r><r><rPr/><t>ined</t></r><rPh><t>no</t></rPh></si><si><t xml:space="preserve"> Ada </t></si></sst>',
        'xl/styles.xml': '<styleSheet><numFmts><numFmt numFmtId="164" formatCode="[$-809]dd/mm/yyyy;@"/><numFmt numFmtId="165" formatCode="&quot;days&quot; 0.00"/>'
                         '<numFmt numFmtId="166" formatCode="[$€-407]#,##0.000;[Red]-0"/><numFmt numFmtId="167" formatCode="0.0%;[Red]-0.0%"/><numFmt numFmtId="168" formatCode="&quot;£&quot;#,##0"/></numFmts>'
                         '<cellXfs><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/>'
                         '<xf numFmtId="9"/><xf numFmtId="10"/><xf numFmtId="6"/><xf numFmtId="8"/><xf numFmtId="166"/><xf numFmtId="167"/><xf numFmtId="168"/><xf numFmtId="20"/></cellXfs></styleSheet>',
        'xl/worksheets/a.xml': '<worksheet><sheetData><row r="1"><c r="A1"><v>1</v></c></row></sheetData></worksheet>',
        'xl/worksheets/b.xml': f'<worksheet><sheetData>{cells}</sheetData></worksheet>'})


def list_cases():
    out = [(p.name, p.read_bytes(), {}) for p in sorted(SAMPLES.rglob('*')) if p.suffix in ('.csv', '.xlsx')]
    text = {
        'contacts.vcf': VCF, 'table.html': '<table><tr><th>Name<th>Team</tr><tr><td>Ada<br>Lovelace</td><td> A  1 </td></tr></table>',
        'titles.csv': 'Summer party\nMade by Jo\n\nName,Amount,Amount\nAda,3,4\n\nName,Amount,Amount\nBob,5,\nTotal,8\n',
        'players.csv': 'Who played,Side\nAda Lovelace,A\nBob Marley,B\nCy Twombly,A\n', 'empty.csv': ' \n', 'blank.csv': ',,\n,,\n', 'onecol.txt': 'Name\nAda\nBob\n',
        'bars.txt': 'Name|Order no|Email\nAda|A1|a@x.org\nBob|A1|\nCy|A2|c@x.org\n', 'numbers.csv': '2026,10,Name\nx,y,Ada\n1,,\n', 'gaps.csv': 'Name,,Email\nAda,x,a@b.co\n',
        'questions.csv': 'Name,Town\n?ukasz W,Lod?\nJos? P,"caf\u00e9"\n', 'dates.csv': 'Date,Fee,Postcode,Score\n1/2/2026,£3,AB1,5\n2/2/2026,£4,AB2,6\n',
    }
    out += [(n, t.encode('cp1252' if n == 'questions.csv' else 'utf-8'), {}) for n, t in text.items()]
    out += [('fix.csv', t.encode(), {}) for t in FIXED_LISTS]
    out += [('titles.csv', text['titles.csv'].encode(), {'headerRow': 5}), ('book.xlsx', xlsx(), {}), ('book.xlsx', xlsx(True), {'sheet': 'More'}),
            ('people.ods', packed({'content.xml': ODS}), {}), ('old.xls', b'\xd0\xcf\x11\xe0' + bytes(20), {}), ('a.pdf', b'%PDF-1.4', {}),
            ('letter.docx', (SAMPLES / 'results-letter.docx').read_bytes(), {}), ('empty.zip', packed({'a.txt': 'x'}), {}),
            ('list.csv', 'Name,Town\nŁukasz,Łódź\n'.encode('utf-16'), {})]
    return out


W = '<w:document><w:body>%s<w:sectPr/></w:body></w:document>'


def field_code(code, result='?'):
    return ('<w:r><w:rPr><w:b/></w:rPr><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>%s</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            '<w:r><w:rPr><w:i/></w:rPr><w:t>%s</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>') % (code, result)


def plain_letter(text, *codes):
    return packed({'[Content_Types].xml': '<Types/>', '_rels/.rels': '<Relationships/>',
                   'word/document.xml': W % (f'<w:p><w:r><w:t>{text}</w:t></w:r></w:p>' + ''.join(f'<w:p>{field_code(c)}</w:p>' for c in codes))})


def awkward_letter():
    """Word features the samples do not cover: notes, comments, bookmarks, controls, text boxes, tests, breaks."""
    def p(inner):
        return f'<w:p w14:paraId="1">{inner}</w:p>'

    def r(text):
        return f'<w:r><w:t>{text}</w:t></w:r>'
    ifs = ['IF "Ada" = "a*" "yes" "no"', 'IF 5 &gt;= 10 "yes" "no"', 'IF "é" &lt; "f" "yes" "no"', 'IF "b" &gt; "B" "yes" "no"', 'IF "x_y" &lt; "x1" "yes" "no"', 'IF "1,000" = 1000 yes no',
           'IF "a?c" &lt;&gt; "abc" "yes" "no"', 'IF "" "yes" "no"', 'IF "0" "yes"', 'IF', 'IF "É" = "é" "same" "different"', 'IF "a.b" = "a?b" "yes" "no"']
    body = ''.join(p(field_code(' ' + i + ' ')) for i in ifs)
    body += p(r('Dear {{Fi') + r('rst na') + '<w:proofErr/>' + r('me}} and  {{Nothing}}  friends')) + p(r('{{Address}}')) + p(field_code('MERGEFIELD Nothing') + r(', '))
    body += p(field_code('MERGEFIELD Amount \\# "£#,##0.00" \\b "(" \\f ")"') + field_code('MERGEFIELD Name \\* Upper \\* MERGEFORMAT') + field_code('DATE \\@ "dddd d MMMM"') + field_code('TIME') + field_code('PAGE', '7'))
    body += p(field_code('ADDRESSBLOCK \\f "&lt;&lt;_FIRST0_&gt;&gt;&lt;&lt; _LAST0_&gt;&gt;&lt;&lt;\n_STREET1_&gt;&gt;&lt;&lt;\n_COUNTRY_&gt;&gt;" \\c 0 \\e "UK"') + field_code('GREETINGLINE \\f "&lt;&lt;_BEFORE_ Hello &gt;&gt;&lt;&lt;_NICK0_&gt;&gt;" \\e "Hello all"'))
    body += p(field_code('ASK x "y"') + field_code('SKIPIF 1 = 1') + field_code('MERGEREC') + '<w:r><w:tab/><w:t>[Name] [Not a column] «Name:first»</w:t></w:r>')
    body += '<w:sdt><w:sdtPr><w:tag w:val="Name"/><w:showingPlcHdr/></w:sdtPr><w:sdtContent><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>Click</w:t></w:r><w:hyperlink><w:r><w:t>here</w:t></w:r></w:hyperlink></w:p><w:p/></w:sdtContent></w:sdt>'
    body += p('<w:bookmarkStart w:id="1" w:name="b"/>' + r('Note') + '<w:r><w:footnoteReference w:id="2"/></w:r><w:bookmarkEnd w:id="1"/><w:commentRangeStart w:id="0"/><w:r><w:commentReference w:id="0"/></w:r><w:commentRangeEnd w:id="0"/>')
    body += p('<w:r><w:drawing><wp:docPr id="9"/><w:txbxContent><w:p><w:r><w:t>{{Nothing}}</w:t></w:r></w:p></w:txbxContent></w:drawing></w:r>')
    body += '<w:tbl><w:tr><w:tc>' + p(r('{{each}} {{Amount:0.00}}')) + '</w:tc><w:tc>' + p(r('{{Nothing}}')) + '</w:tc></w:tr></w:tbl>'
    body += p(r('- {{each}} {{Name}}: {{Amount}}')) + p(r('{{Total Amount}} over {{Count}} rows, no. {{Number:000}}, {{Initials}}, {{Today:d MMM}}, {{Nothing|none}}'))
    body += p('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>MERGEFIELD Name</w:instrText></w:r>') + p('<w:r><w:fldChar w:fldCharType="end"/></w:r>' + r('{{Name}}'))
    body += p('<w:pPr><w:sectPr><w:headerReference r:id="h1"/></w:sectPr></w:pPr>' + r('{{Town}} &amp; {{Address}}'))
    rel = '<Relationship Id="%s" Type="http://x/%s" Target="%s"/>'
    return packed({
        '[Content_Types].xml': '<Types><Override PartName="/word/comments.xml" ContentType="c"/><Override PartName="/word/document.xml" ContentType="application/x.template.main+xml macroEnabled"/></Types>',
        '_rels/.rels': '<Relationships>' + rel % ('r1', 'officeDocument', '/word/document.xml') + '</Relationships>',
        'word/document.xml': W % body,
        'word/_rels/document.xml.rels': '<Relationships>' + rel % ('h1', 'header', 'header1.xml') + rel % ('n1', 'footnotes', '../word/footnotes.xml') + rel % ('c1', 'comments', 'comments.xml')
                                        + rel % ('s1', 'settings', 'settings.xml') + '</Relationships>',
        'word/header1.xml': '<w:hdr><w:p><w:r><w:t>{{Nothing}}</w:t></w:r></w:p><w:p><w:r><w:t>For {{Name}}</w:t></w:r></w:p></w:hdr>', 'word/_rels/header1.xml.rels': '<Relationships/>',
        'word/footnotes.xml': '<w:footnotes><w:footnote w:type="separator" w:id="0"/><w:footnote w:id="2"><w:p><w:r><w:t>About {{Name}}</w:t></w:r></w:p></w:footnote></w:footnotes>',
        'word/comments.xml': '<w:comments/>', 'word/settings.xml': '<w:settings><w:mailMerge/><w:zoom/></w:settings>', 'word/media/a.png': b'\x89PNG' + bytes(100)})


AWKWARD_LIST = ('Name,Email,Address,Town,Amount,Country\nada lovelace,ADA@X.ORG,"1 High St\nFlat 2",Town $& co,1250.5,UK\nBob $1 Marley,bob@x.org,,,3,France\n'
                'ada lovelace,ada@x.org,,,£2,\nTest,test@x.org,,,,\n王小明,,A & B <c>,,,UK\n李雷,,,,,\n"Zoë\nLong",zoe at x,,X,7,\n').encode()

# lists that once went wrong: headings that collide, a heading JavaScript objects already
# have, names outside a to z, and names typed over two lines
FIXED_LISTS = ['Email,Email,Email (2),email\na@x.org,b@x.org,c@x.org,d@x.org\ne@x.org,f@x.org,g@x.org,h@x.org\n',
               'Constructor,Name,__proto__,toString\nFerrari,Ada Low,1,x\nMcLaren,Bob Marley,2,y\n',
               'Имя,Город\nИван Петров,Омск\nМария Ли,Уфа\nИван Петров,Пермь\n', 'Name,Order\n王小明,7\n李雷,7\n王小明,8\n',
               'Name,Email\n"Jo\nHarcastle",jo@x.org\n"Ada \n  Low",\n', 'Æon,%,Name\n1,2,Æsa Þórsdóttir\n3,4,ægir jónsson\n']
FIXED_LISTS += [
    # no headings, or none that can be trusted
    'ada@x.org,Ada Low,5\nbob@x.org,Bob Marley,6\ncy@x.org,Cy Lee,7\n', 'Our people\n\nAda Low;a@x.org;\nBob Marley;b@x.org;x\n\nCy Lee;nobody;\n',
    # month-first dates, and a column that cannot make up its mind
    'Timestamp,Name,Born,Email\n12/1/2026 9:00,Ada Low,12/25/1990,a@x.org\n11/30/2026 9:00,Ada Low,1/2/1990,a@x.org\n1/2/2026,Bob Marley,3/4/1991,b@x.org\n', 'Name,Due\nAda Low,25/12/2026\nBob Marley,12/25/2026\nCy Lee,1/2/2026\n',
    # who bought it, and who it is for
    'Order date,Buyer first name,Buyer surname,Buyer email,Attendee first name,Attendee surname,Ticket holder email,OK to email you?\n1/12/2026,Pat,Low,pat@x.org,Ada,Low,ada@x.org,Yes\n2/12/2026,Pat,Low,pat@x.org,Bea,Low,,No\n',
    'Buyer email,Attendee name,Attendee email\npat@x.org,Ada Low,ada@x.org\npat@x.org,Bea Low,\npat@x.org,Cy Low,\n', 'Buyer email,Attendee name,Attendee email\npat@x.org,Ada Low,\n',
    'Buyer name,Buyer email,School name,Pet name,Ticket holder first name\nPat Low,pat@x.org,High School,Rex,Ada\nSam Lee,sam@x.org,Low School,Tiddles,Bob\n',
    # one address for two children, the same child twice, rows with only a number, and a vertical tab
    'Child,Parent email,Ref\nAda Low,p@x.org,1\nBea Low,p@x.org,2\nAda  low,p@x.org,3\nCy Lee,not an address,4\nCy Lee,,5\n', 'Ref,Amount\n1001,£5\n1002,£6\n1001,£7\n', 'Name,Email,Score\nAda Low,a@x.org,1\nBob Lee,,2\nAda Low,,3\nBob Lee,,4\nCy Fox,c@x.org,5\nCy Fox,d@x.org,6\nCy Fox,,7\nada low,,8\n',
    'Name,Address\nAda Low,"1 High St\x0bLeeds"\n\x01Bob\x02,x\n',
]
FIXED_LETTER = ('{{First name}} {{Last name}} / {{Constructor}} / {{Имя}} / {{Email}} {{Email (2)}} {{Email (3)}} / {{%}} / {{Æon}} / {{toString}} / {{When:DD MMMM YYYY}}')
FIXED_HTML = ('<!DOCTYPE html><title>For {{First name}}</title><body><table class="a"><tr><th>Item</th></tr><TR class="b"><td><p>{{each}} {{Item}}</p></td><td>{{Amount:£0.00}}</td></TR></table>'
              '<ul>\n<li>{{ each row }}{{Item}}</li><li>{{Name}}</li></ul><pre>{{each}}</pre><div>«each» <b>{{Item}}</b></div><p>{{each}}<br>{{Amount}}<p>{{Item}} open</body>')

BOXES = [{'id': 'a', 'x': 100, 'y': 200, 'w': 180, 'h': 30, 'text': '{{Name}}', 'font': 'archivo-bold', 'size': 28, 'minSize': 9, 'align': 'centre', 'colour': '#123456'},
         {'id': 'b', 'x': 10.5, 'y': 20.25, 'w': 90, 'h': 60, 'text': '{{Name}} of [Town], ref {{Number:000}} and more words', 'font': 'helvetica', 'size': 11, 'align': 'right', 'wrap': True},
         {'id': 'c', 'x': 0, 'y': 0, 'w': 60, 'h': 24, 'text': '{{each}} {{Amount}}\n{{Total Amount}}', 'font': 'archivo', 'multiline': True, 'lineHeight': 1.4, 'size': 10},
         {'id': 'd', 'x': 5, 'y': 5, 'w': 50, 'h': 10, 'text': '{{Address}} Łódź 王 \ufffd', 'font': 'helvetica-bold'}, {'id': 'e', 'x': 5, 'y': 5, 'w': 5, 'h': 10, 'text': '{{Nothing}}'}]
FORM = [{'name': n, 'type': t, 'maxLength': most} for n, t, most in (('Full_name', 'text', 9), ('Town', 'checkbox', None), ('Paid?', 'checkbox', None), ('Sign', 'other', None), ('Amount', 'other', None), ('Address', 'text', 3), ('Nobody knows', 'text', 1))]
FORM += [{'name': 'Country', 'type': 'dropdown', 'maxLength': None, 'options': ['U.K.', 'France ']}, {'name': 'Email', 'type': 'radio', 'maxLength': None, 'options': ['bob@x.org']}]

HTML_EMAIL = '<html><head><title>Hi &amp; bye {{First name}}</title><style>p{}</style></head><body><p>Dear {{Name}},<br>you owe {{Amount}}</p><ul><li>{{Address}}</li></ul></body></html>'
EML = ('From: "Club, The" <club@x.org>\r\nTo: =?utf-8?Q?{{Name}}?= <{{Email}}>\r\nCc: b@x.org;\r\n c@x.org\r\nBcc: hidden@x.org\r\nReply-To: Jo <jo@x.org>\r\nSubject: =?UTF-8?B?xb1sdcWl?= =?iso-8859-1?q?_caf=E9?= {{Name}}\r\n'
       'Content-Type: multipart/alternative; boundary="xx"\r\n\r\n--xx\r\nContent-Type: text/plain; charset=utf-8\r\nContent-Transfer-Encoding: quoted-printable\r\n\r\nDear {{Name}}, caf=C3=A9 =\r\nline\r\n--xx\r\n'
       'Content-Type: text/html; charset=windows-1250\r\nContent-Transfer-Encoding: base64\r\n\r\n' + base64.b64encode('<p>Žluť %7B%7BName%7D%7D</p>'.encode('cp1250')).decode() + '\r\n--xx--\r\n')
TEXT_EMAIL = 'To: \nSUBJECT: Your bill, {{Name}} – [Town]\nReply-To: Jo <jo@x.org>\n\nHi {{Name:first}},\n\n- {{each}} {{Amount}} for {{Address|nothing}}\n  {{each}}   {{Name}}\nTotal {{Total Amount}}\u00a0\n.\n'


def later_letter():
    """Tracked changes, numbered lists, sections, a field over two paragraphs, and prompts still showing."""
    def p(inner, props=''):
        return f'<w:p>{props}{inner}</w:p>'

    def r(text):
        return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'
    item = '<w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="%d"/></w:numPr></w:pPr>'
    body = p(r('Dear ') + '<w:del w:author="Jo"><w:r><w:delText>old </w:delText></w:r></w:del><w:ins w:author="Jo">' + r('{{Name}}') + '</w:ins><w:moveFrom>' + r('gone') + '</w:moveFrom><w:moveTo>' + r(' moved') + '</w:moveTo>',
             '<w:pPr><w:rPr><w:ins w:id="1"/></w:rPr><w:pPrChange w:id="2"><w:pPr/></w:pPrChange></w:pPr>')
    body += p('<w:del w:id="5"><w:r><w:delText>All of it</w:delText></w:r></w:del>', '<w:pPr><w:rPr><w:del w:id="5"/></w:rPr></w:pPr>') + p(r('Stays'), '<w:pPr><w:rPr><w:del w:id="6"/></w:rPr></w:pPr>')
    body += '<w:tbl><w:tr><w:trPr><w:del w:id="7"/></w:trPr><w:tc>' + p(r('Row')) + '</w:tc></w:tr><w:tr><w:tc>' + p(r('Left')) + '</w:tc></w:tr></w:tbl>'
    body += p(r('One'), item % 3) + p(r('Two {{Paid}}'), item % 3) + p(r('Other'), item % 7) + p(r('No such list'), item % 99)
    body += p('<w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText>IF 1 = 1 "a</w:instrText></w:r>') + p('<w:r><w:instrText>b" "c"</w:instrText></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>' + r('{{Name}}'))
    body += ('<w:sdt><w:sdtPr><w:alias w:val="Name"/><w:dataBinding w:xpath="x"/><w15:dataBinding/><w:showingPlcHdr/></w:sdtPr><w:sdtContent><w:tbl><w:tr><w:tc>'
             + p('<w:r><w:rPr><w:rStyle w:val="PlaceholderText"/><w:color w:val="808080"/><w:b/></w:rPr><w:t>Click</w:t></w:r>') + p(r('extra')) + '</w:tc></w:tr></w:tbl></w:sdtContent></w:sdt>')
    body += p('', '<w:pPr><w:sectPr><w:headerReference w:type="default" r:id="h1"/><w:footnotePr/><w:type w:val="continuous"/><w:pgSz/></w:sectPr></w:pPr>') + p(r('{{Total Paid}} {{When:d MMMM}}'))
    rel = '<Relationship Id="%s" Type="http://x/%s" Target="%s"/>'
    numbering = ('<w:numbering><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="4"/></w:lvl><w:lvl w:ilvl="1"/></w:abstractNum><w:num w:numId="3"><w:abstractNumId w:val="0"/></w:num>'
                 '<w:num w:numId="7"><w:abstractNumId w:val="5"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="6"/></w:lvlOverride><w:lvlOverride w:ilvl="1"/></w:num><w:numIdMacAtCleanup/></w:numbering>')
    return packed({'[Content_Types].xml': '<Types/>', '_rels/.rels': '<Relationships/>', 'word/document.xml': (W % body).replace('<w:sectPr/></w:body>', '<w:sectPr><w:type w:val="oddPage"/><w:pgMar/></w:sectPr></w:body>'),
                   'word/_rels/document.xml.rels': '<Relationships>' + rel % ('h1', 'header', 'header1.xml') + rel % ('n1', 'numbering', 'numbering.xml')
                                                   + rel % ('l1', 'hyperlink" TargetMode="External', 'https://x.org/?n=%7B%7BName%7D%7D%20x') + '</Relationships>',
                   'word/numbering.xml': numbering, 'word/header1.xml': '<w:hdr><w:p><w:ins>' + r('Header {{oops') + '</w:ins></w:p></w:hdr>'})


DRAFT = ('From: "Club, The" <club@x.org>\r\nTo: Jo <jo@x.org>\r\nSubject: Hi {{Name}}\r\nContent-Type: multipart/mixed; boundary="yy"\r\n\r\n--yy\r\nContent-Type: text/plain\r\n\r\nDear {{Name}}\r\n--yy\r\n'
         'Content-Type: application/pdf; name="=?utf-8?B?xb5sdcWlLnBkZg==?="\r\nContent-Transfer-Encoding: base64\r\n\r\nQUJD\r\n--yy\r\nContent-Type: text/csv\r\nContent-Disposition: attachment\r\n\r\na,b\r\n--yy--\r\n')
NAMESAKES = ('Name,Email,Invoice,Photo,Team\nIan Hall,ian.hall@x.org,INV-1042,,A\nBrian Halliday,b.halliday@x.org,INV-104,brian.JPG,A\nAnn Lee,ann.lee@x.org,77,,B\nAnn Lee Smith,als_99@x.org,INV-1050,,A\n'
             'Lee Ann,lee.ann@x.org,INV-1051,,A\nJo Low,jo@x.org,INV-1052,,A\nTest Test,t@x.org,INV-9,,A\n')
NAMESAKE_FILES = ['Ian Hall.pdf', 'Brian Halliday.pdf', 'Ann Lee.pdf', 'Ann Lee Smith.pdf', 'Smith Lee Ann.pdf', 'Hall Ian (final).docx', 'brian.jpg', 'inv 1042.pdf', 'INV-104.pdf', 'invoice INV-1050 Ian Hall.pdf',
                  'als_99.png', 'jo.png', 'Jo Lowe.pdf', 'b.halliday scan.png', 'briian halliday.pdf', 'x/y/Jo Low.pdf', 'Test Test.pdf', '77.pdf', 'Ann Lee and Ian Hall.pdf', 'IanHall.pdf']
OWED = ('Player,Email,Item,Amount,Paid,Due\nada LOW,ada@x.org,Subs,£65.00,no,1/10/2026\nAda Low,ada@x.org,Kit,TBC,no,2/10/2026\nada low,ada@x.org,Match,£8,yes,3/10/2026\nBob O\'Neill,bob@x.org,Subs,£65.00,yes,1/10/2026\n'
        '"Cy ""Bo"" Lee",bob@x.org,Subs,,no,\n???,q@x.org,Subs,15%,no,\n')


def later_runs(date, made):
    letter = made('docx', 'later.docx', later_letter())
    owed = {'list': ('owed.csv', OWED.encode())}
    card = plain_letter('{{Player}} owes {{Total Amount}} for {{Item}}, due {{Due:d MMM}}', 'MERGEFIELD Amount')
    return [
        {'list': ('pay.csv', 'Name,Total paid,When\nAda Low,£5,12/25/2026\nBob Lee,£6,3/4/2026\nCy Fox,,\n'.encode()), 'settings': date, 'templates': [letter]},
        {'list': ('names.csv', NAMESAKES.encode()), 'settings': {**date, 'filter': {'column': 'Team', 'values': ['A']}}, 'files': NAMESAKE_FILES, 'templates': [made('email', 'draft.eml', DRAFT)]},
        {'list': ('names.csv', NAMESAKES.encode()), 'settings': date, 'files': NAMESAKE_FILES, 'include': {'5': False}, 'templates': []},
        # unpaid rows only, put together; two templates with one name; a folder for each person
        {**owed, 'settings': {**date, 'groupBy': 'Player', 'filter': {'column': 'Paid', 'values': ['no']}, 'layout': 'by-person', 'pattern': '{{Name}}'},
         'templates': [made('docx', 'card.docx', card, label='card'), made('docx', 'card (2).docx', card, label='Card'), made('email', 'e.txt', 'Subject: x\n\n{{each}} {{Item}} {{Amount}}\n{{Total Amount}}')],
         'log': 'Name,Email,Result,Why\n???,q@x.org,left out,already in last time.csv\nBob O\'Neill,,left out,not in the chosen group\n'},
        # a value typed over is final; other words when a column is blank; an email edited as HTML
        {**owed, 'settings': date, 'edits': {'2': {'Player': 'ada LOW', 'Email': ' ADA@x.org'}}, 'overrides': {'item': {'column': 'Item', 'blank': 'nothing'}, 'due': {'column': 'Due', 'blank': 'soon'}, 'who': {'blank': 'you'}},
         'templates': [made('docx', 'card.docx', card), made('email', 'e.html', '<html><body><p>{{Who}} {{Due}} &amp; {{Player&#39;s name}} {{Item|x &amp; y}}</p></body></html>')]},
    ]


def run_cases():
    def template(path, **more):
        kind = {'.docx': 'docx', '.pptx': 'pptx', '.txt': 'email', '.pdf': 'pdf'}[path.suffix]
        return {'kind': kind, 'name': path.name, 'data': path.read_bytes(), **more}

    def made(kind, name, data, **more):
        return {'kind': kind, 'name': name, 'data': data.encode() if isinstance(data, str) else data, **more}
    spec = json.loads((SAMPLES / 'winter-case-cup-run.json').read_text(encoding='utf-8'))
    attachments = [{'name': 'Žluťoučký kůň, certificate for everyone in the very long list.pdf', 'data': bytes(range(256)) * 2}, {'name': 'a"b.txt', 'data': b'x'}]
    cup = {'list': SAMPLES / spec['list'], 'settings': spec['settings'], 'attachments': attachments, 'most': 40,
           'templates': [template(SAMPLES / t['file'], label=t['label'], **({'boxes': t['boxes']} if 'boxes' in t else {})) for t in spec['templates']],
           'files': ['priya raman.pdf', 'dir/Dvorakova_Tereza.pdf', 'kit.lam.png', 'Raman.pdf', 'zzz.pdf', 'Oliver-Grant (2).docx']}
    date = {'date': '2026-12-07'}
    sponsors = {'list': SAMPLES / 'awkward/sponsors-semicolons-windows-1252.csv', 'settings': date}
    subs = {'list': SAMPLES / 'more/rugby-subs-owed.csv', 'templates': [template(SAMPLES / 'more/subs-reminder.docx'), made('email', 'bill.txt', TEXT_EMAIL)]}
    awkward = {'list': ('awkward.csv', AWKWARD_LIST), 'attachments': attachments[1:], 'files': ['bob $1 marley.pdf', 'ada.pdf']}
    letter = made('docx', 'awkward.dotx', awkward_letter())
    fixed = []
    for text in FIXED_LISTS:
        rows = text.splitlines()
        if '"' not in text:     # a date column, so that capitals in its picture are tried as well
            text = '\n'.join([rows[0] + ',When'] + [f'{r},{n}/12/2026' for n, r in enumerate(rows[1:], 1)])
        mail_text = 'Subject: {{Name}}\n\n' + FIXED_LETTER
        fixed.append({'list': ('fix.csv', text.encode()), 'settings': date, 'files': ['Иван Петров.pdf', '王小明 王小明.pdf', 'ada low.pdf'], 'log': 'Name,Email,Result\n李雷,,made\nМария Ли,,sent\n',
                      'templates': [made('email', 'fix.txt', mail_text), made('docx', 'fix.docx', plain_letter(FIXED_LETTER, 'MERGEFIELD When \\@ "DD MMMM YYYY"', 'ADDRESSBLOCK'))]})
    fixed += later_runs(date, made)
    fixed.append({**subs, 'settings': {**date, 'groupBy': 'Player', 'layout': 'by-person'}, 'templates': [made('email', 'bill.html', FIXED_HTML)]})
    fixed.append({'list': ('fix.csv', FIXED_LISTS[3].encode()), 'settings': {**date, 'groupBy': 'Name'}, 'templates': [made('email', 'bill.txt', 'Subject: x\n\n{{each}} {{Order}}')]})
    return [
        *fixed,
        cup,
        {**cup, 'most': 2, 'log': '\ufeffTime,Name,Email,Subject,Result,Detail\r\nx,Priya Raman,PRIYA.RAMAN@students.fernhill.example,Hi,sent,\r\nx,Amara Okafor,,Hi,draft,\r\nx,Kit Lam,kit.lam@students.fernhill.example,Hi,failed,no\r\n',
         'settings': {'date': '2026-12-07', 'dropTests': False, 'dropDuplicates': False, 'tidyNames': False, 'pattern': '{{Number:00}} {{Team name:upper}}', 'emailFrom': 'Žofie <z@x.org>',
                      'filter': {'column': 'University', 'values': ['Fernhill University']}},
         'include': {'0': True, '4': False}, 'edits': {'3': {'Full name': 'Someone Else', 'Score': ''}}, 'overrides': {'score': {'fixed': '100'}, 'team name': {'column': 'University'}}},
        {**sponsors, 'templates': [template(SAMPLES / 'awkward/sponsor-thank-you-from-word-wizard.docx')], 'most': 20},
        {**sponsors, 'templates': [template(SAMPLES / 'awkward/envelope-labels-14-per-sheet.docx')]},
        {**sponsors, 'templates': [template(SAMPLES / 'awkward/results-letter-cut-short.docx')]},
        {**subs, 'settings': {**date, 'groupBy': 'Email'}}, {**subs, 'settings': date}, {**subs, 'settings': {**date, 'groupBy': 'Player', 'dateOrder': 'mdy'}},
        {'list': SAMPLES / spec['list'], 'settings': date, 'templates': [template(SAMPLES / 'more/name-badge.pptx')]},
        {'list': SAMPLES / 'awkward/case-cup-results-with-title-rows.xlsx', 'settings': date, 'templates': [template(SAMPLES / 'results-letter.docx')]},
        {**awkward, 'settings': date, 'templates': [letter, made('pdf', 'card.pdf', b'', boxes=BOXES, form=FORM), made('email', 'a.html', HTML_EMAIL)]},
        {**awkward, 'settings': {**date, 'groupBy': 'Email'}, 'templates': [letter, made('pdf', 'card.pdf', b'', boxes=BOXES, form=FORM), made('email', 'a.eml', EML)]},
        {**awkward, 'settings': date, 'templates': [made('email', 'bill.txt', TEXT_EMAIL)]},
        {**awkward, 'settings': date, 'templates': [made('email', 'plain.md', 'No subject here\n\nJust {{Unknown thing}}')]},
        {'list': ('none.csv', b'Colour,Size\nred,1\nblue,2\n'), 'settings': date, 'templates': [made('email', 'x.txt', 'Subject: {{Colour}}\nHello'), made('docx', 'l.docx', awkward_letter())]},
    ]


def damaged_zips():
    letter = (SAMPLES / 'results-letter.docx').read_bytes()
    stream = io.BytesIO()

    class NoSeek(io.RawIOBase):     # makes zipfile put the sizes after the data
        def writable(self):
            return True

        def write(self, b):
            return stream.write(b)
    with zipfile.ZipFile(io.BufferedWriter(NoSeek()), 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('one.xml', '<a>' + 'text ' * 50 + '</a>')
        z.writestr('two.xml', '<b/>')
    streamed = stream.getvalue()
    bad = bytearray(letter)
    bad[80:90] = b'\xff' * 10
    return [letter, letter[:len(letter) // 2], letter[:-30], bytes(bad), streamed, streamed[:-60], b'PK\x03\x04', b'', packed({'dir/': '', 'é.txt': 'x'})]


# ---------------------------------------------------------------- the companion's side

def attempt(fn):
    try:
        return fn()
    except textio.UserError as e:
        return {'error': str(e)}


def parsed_date(s, order=None):
    d = values.parse_date(s, order)
    return d and {k: getattr(d, k) for k in ('y', 'm', 'd', 'H', 'M', 'S')}


def ref_dict(inner, syntax):
    r = fields.parse_typed_field(inner, syntax)
    return {'name': r.name, 'key': r.key, 'format': r.format, 'fallback': r.fallback, 'syntax': r.syntax}


def decoded(data):
    text, encoding = textio.decode_text(base64.b64decode(data['$b64']))
    return {'text': text, 'encoding': encoding}


def project_case():
    """A run saved by the app with an email that carries the second document only."""
    def template(path, kind, **more):
        return {'kind': kind, 'name': Path(path).name, 'data': (SAMPLES / path).read_bytes(), **more}
    return {'list': {'name': 'winter-case-cup-signups.csv', 'data': (SAMPLES / 'winter-case-cup-signups.csv').read_bytes()}, 'settings': {'date': '2026-12-07'}, 'overrides': {'score': {'fixed': '100'}},
            'own': [{'name': 'Priya Raman.jpg', 'data': b'photo'}, {'name': 'nobody.jpg', 'data': b'x'}], 'shared': [{'name': 'terms.txt', 'data': b'terms'}],
            'templates': [template('results-letter.docx', 'docx', label='letter'), template('certificate-email.txt', 'email', attach=['t3', 'gone']), template('more/name-badge.pptx', 'pptx', label='badge')]}


FUNCTIONS = {
    'charset': lambda cs: textio.decode_charset(b'\xa4\xe8\xe9 5', cs),
    'parseDate': parsed_date, 'formatValue': fields.format_value, 'parseNumber': values.parse_number, 'formatNumber': values.format_number, 'ordinal': values.ordinal,
    'titleCaseName': lists.title_case_name, 'firstWord': fields.first_word, 'lastWord': fields.last_word, 'initials': fields.initials, 'isTestName': lists.is_test_name,
    'fieldKey': fields.field_key, 'fileSafe': model.file_safe, 'encodeWord': mail.encode_word, 'cleanEmail': lists.clean_email, 'validEmail': lists.valid_email, 'applyCase': fields.apply_case,
    'parseTypedField': ref_dict, 'matchScore': fields.match_score, 'columnKind': lists.column_kind, 'templateLabel': model.template_label,
    'xml': lambda s: xmltree.serialize_xml(xmltree.parse_xml(s)), 'sniffDelimiter': lists.sniff_delimiter, 'csvRows': lists.csv_rows,
    'parseAddressList': lambda s: [dataclasses.asdict(a) for a in mail.parse_address_list(s)], 'qpEncode': mail.qp_encode, 'decodeText': decoded, 'colLetter': lists.col_letter,
    'toCsv': lambda rows: '\ufeff' + ''.join(map(model.csv_line, rows)), 'escHtml': mail.esc_html, 'sumColumn': fields.sum_column,
}


def list_dict(l):
    return {'headerRow': l.header_row, 'columns': [{'name': c.name, 'kind': c.kind, 'dateOrder': c.date_order} for c in l.columns], 'records': [{'n': r.n, 'values': r.values} for r in l.records],
            'notes': l.notes, 'format': l.format, 'encoding': l.encoding, 'sheet': l.sheet}


def contents(data):
    return {n: textio.from_utf8(d) if re.search(r'\.(xml|rels)$', n, re.I) else zlib.crc32(d) for n, d in textio.read_zip(data).entries}


def field_dict(f):
    d = {'name': f.name, 'key': f.key, 'count': f.count, 'snippets': f.snippets, 'bare': f.bare, 'group': f.group}
    if isinstance(f, model.CollectedField):
        return {**d, 'templates': f.templates, 'optional': f.optional}
    return {**d, 'parts': f.parts}


def template_dict(t):
    d = {'notes': t.notes, 'warnings': t.warnings if t.kind == 'docx' else None, 'fields': [field_dict(f) for f in t.fields] if t.fields is not None else None, 'hasNext': t.has_next}
    return {**d, 'subject': t.subject, 'to': t.to, 'cc': t.cc, 'bcc': t.bcc, 'replyTo': t.reply_to, 'text': t.text, 'html': t.html} if t.kind == 'email' else d


def person_dict(p):
    return {'id': p.id, 'n': p.n, 'values': p.values, 'held': p.held, 'heldNote': p.held_note, 'label': p.label, 'rows': p.rows}


class Form:
    def __init__(self, name, type, maxLength, options=()):
        self.name, self.type, self.max_length, self.options = name, type, maxLength, options


def box_dicts(run, plan, t, e, fonts):
    value = model.PersonValue(run, plan, e.person, e.number)
    out = []
    for b in t.boxes:
        text = layout.box_text(b, value, run.columns)
        metrics = fonts.metrics(b.get('font'))
        lay = layout.layout_text(text, b, metrics)
        out.append({'text': text, 'lines': [dataclasses.asdict(l) for l in layout.place_lines(lay, b, metrics)],
                    'layout': {'size': lay.size, 'lines': [{'text': s, 'width': w} for s, w in lay.lines], 'fits': lay.fits, 'shrunk': lay.shrunk, 'missing': lay.missing}})
    return out


def dump_run(c):
    name, data = c['list'] if isinstance(c['list'], tuple) else (c['list'].name, c['list'].read_bytes())
    people = lists.load_list(name, data)
    templates = []
    for i, t in enumerate(c['templates']):
        if t['kind'] == 'pdf':
            tpl = model_template = word.Template('pdf', t['name'], boxes=t.get('boxes') or [], form=[Form(**f) for f in t.get('form') or []])
            model_template.label = t.get('label') or model.template_label(t['name'])
        else:
            tpl = read_template(t['name'], t['data'], {'label': t.get('label')})
        tpl.id = f't{i + 1}'
        templates.append(tpl)
    described = [template_dict(t) for t in templates]
    settings = dict(c.get('settings') or {})
    if c.get('log'):
        settings['skip'] = model.read_log('log.csv', c['log'])
    run = model.Run(people, templates, settings, c.get('overrides'), c.get('include'), c.get('edits'))
    plan = model.plan_run(run)
    before = plan.proof
    fonts = layout.FontShelf()
    model.check_pdf_fits(run, plan, fonts)
    inc = plan.included()
    out = {'list': list_dict(people), 'templates': described, 'roles': dataclasses.asdict(run.tidy.roles), 'changes': run.tidy.changes, 'before': before,
           'people': [person_dict(p) for p in run.tidy.people], 'office': {}, 'combined': {}, 'notes': {}, 'eml': [], 'boxes': [], 'form': []}
    out['plan'] = {'mapping': plan.mapping, 'fields': [field_dict(f) for f in plan.fields], 'issues': plan.issues, 'counts': plan.counts, 'proof': plan.proof,
                   'people': [{'id': e.id, 'included': e.included, 'reason': e.reason, 'number': e.number or None, 'issues': e.issues, 'values': e.values, 'files': e.files, 'email': e.email} for e in plan.people]}
    for t in templates:
        if t.kind in ('docx', 'pptx'):
            for e in [] if t.has_next else inc[:c.get('most') or 5]:
                made, notes = model.office_file_for(run, plan, t, e)
                out['office'][f'{t.id} {e.id}'] = contents(made)
                out['notes'][f'{t.id} {e.id}'] = {'notes': notes, 'left': model.leftovers((slides.pptx_paragraphs if t.kind == 'pptx' else word.docx_paragraphs)(made))}
            out['combined'][t.id] = contents(model.combined_office_file(run, plan, t)[0])
        elif t.kind == 'pdf':
            for e in inc:
                out['boxes'].append(box_dicts(run, plan, t, e, fonts))
                out['form'].append(model.form_values(run, plan, t, e))
        else:
            for e in inc:
                out['eml'].append(mail.build_eml(model.email_for(run, plan, e)))
                out['eml'].append(mail.build_eml(model.email_for(run, plan, e), [(a['name'], a['data']) for a in c.get('attachments') or []], False, ['Date: Wed, 23 Dec 2026 09:00:00 +0000']))
    out['log'] = model.merge_log_csv(plan, {inc[0].id: {'files': ['a.pdf', 'b, c.docx'], 'email': 'x.eml'}} if inc else {})
    out['tidied'] = model.tidied_list_csv(run, plan)
    out['matched'] = model.match_files(c.get('files') or [], plan, run)
    return out


# ---------------------------------------------------------------- comparing

# kept by the app for its own pages, or only there to say why a field is optional
APP_ONLY = {'_scannedFor', 'plain', 'conditional', 'fileName', 'sheets', 'syntaxes', 'formats', 'time'}


def plain(x):
    """Both sides in one shape: text keys, no missing values, whole numbers alike."""
    if isinstance(x, dict):
        return {str(k): plain(v) for k, v in x.items() if v is not None and k not in APP_ONLY}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if isinstance(x, float) and x.is_integer():
        return int(x)
    return x


def as_json(x):
    if isinstance(x, bytes):
        return {'$b64': b64(x)}
    raise TypeError(type(x))


@unittest.skipUnless(shutil.which('node'), 'node is not installed')
class Parity(unittest.TestCase):
    maxDiff = 4000

    @classmethod
    def setUpClass(cls):
        cls.calls, cls.lists, cls.zips, cls.runs = function_calls(), list_cases(), damaged_zips(), run_cases()
        cases = {'calls': cls.calls, 'lists': [{'name': n, 'data': d, **more} for n, d, more in cls.lists], 'zips': cls.zips,
                 'project': project_case(), 'runs': [{**c, 'list': {'name': c['list'][0], 'data': c['list'][1]} if isinstance(c['list'], tuple) else {'name': c['list'].name, 'data': c['list'].read_bytes()}} for c in cls.runs]}
        done = subprocess.run(['node', str(ROOT / 'tests' / 'parity_dump.js')], input=json.dumps(cases, default=as_json), capture_output=True, text=True, encoding='utf-8')
        if done.returncode:
            raise AssertionError(done.stderr[-2000:])
        cls.app = json.loads(done.stdout)

    def same(self, theirs, ours, where=''):
        """Compare piece by piece, so a failure names the place and not the whole run."""
        if isinstance(theirs, dict) and isinstance(ours, dict):
            self.assertEqual(sorted(theirs), sorted(ours), where)
            for k in theirs:
                self.same(theirs[k], ours[k], f'{where} / {k}')
        elif isinstance(theirs, list) and isinstance(ours, list) and len(theirs) == len(ours):
            for i, (a, b) in enumerate(zip(theirs, ours)):
                self.same(a, b, f'{where} / {i}')
        else:
            self.assertEqual(theirs, ours, where)

    def test_dates_numbers_names_and_formats(self):
        self.assertGreater(len(self.calls), 60)
        for call, theirs in zip(self.calls, self.app['calls']):
            with self.subTest(call=call):
                self.assertNotEqual(theirs, {'error': 'crash'})
                self.same(plain(theirs), plain(attempt(lambda: FUNCTIONS[call[0]](*call[1:]))))

    def test_lists(self):
        for (name, data, more), theirs in zip(self.lists, self.app['lists']):
            def ours():
                l = lists.load_list(name, data, more.get('sheet'), more.get('headerRow'))
                return {'groups': lists.group_choices(l), 'roles': dataclasses.asdict(lists.role_columns(l)), **list_dict(l)}
            with self.subTest(list=name):
                self.same(plain(theirs), plain(attempt(ours)))

    def test_damaged_zips(self):
        for i, (data, theirs) in enumerate(zip(self.zips, self.app['zips'])):
            z = textio.read_zip(data)
            with self.subTest(zip=i):
                self.same(plain(theirs), plain({'damaged': z.damaged, 'notes': z.notes, 'entries': [[n, zlib.crc32(d)] for n, d in z.entries]}))

    def test_runs(self):
        """Tidying, matching, the plan, Word, slides, emails, boxes, logs and file matching, for whole runs."""
        for i, (c, theirs) in enumerate(zip(self.runs, self.app['runs'])):
            ours = attempt(lambda: dump_run(c))
            self.assertNotIn('error', theirs, f'run {i}')
            for part in theirs:
                with self.subTest(run=i, templates=[t['name'] for t in c['templates']], part=part):
                    self.same(plain(theirs[part]), plain(ours[part]), part)


    def test_a_project_saved_by_the_app(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'saved.json'
            path.write_text(self.app['project'], encoding='utf-8')
            job = plan_job(open_source(str(path)))
        letter, email, badge = job.run.templates
        self.assertEqual((letter.label, badge.label, email.attach), ('letter', 'badge', [badge.id]))
        self.assertEqual((job.plan.counts['included'], job.plan.mapping['score']['fixed']), (40, '100'))
        first = make_files(job).files
        draft = next(data for name, data in first if name == 'Email drafts/Priya Raman.eml')
        self.assertIn(b'filename="Priya Raman - badge.pptx"', draft)
        self.assertNotIn(b'letter.docx', draft)
        self.assertEqual([re.findall(rb'filename="([^"]+)"', data) for name, data in first if name.startswith('Email drafts/')][:2],
                         [[b'Priya Raman - badge.pptx', b'Priya Raman.jpg', b'terms.txt'], [mail.encode_word('Tereza Dvořáková - badge.pptx').replace('\r\n ', '').encode(), b'terms.txt']])
        self.assertEqual(job.run.settings['date'], datetime.date.today().isoformat(), 'a project gets the day it is opened, not the day it was saved')


if __name__ == '__main__':
    unittest.main()
