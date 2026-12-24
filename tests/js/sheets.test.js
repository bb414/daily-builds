// Tables in (src/model/20-sheets.js): CSV quoting and delimiter sniffing, the
// choice between tab-separated, comma-separated, lined-up columns and plain
// lines for pasted text, the small XML reader, Excel number formats and serial
// dates, the sample rota workbook, workbooks written by the model itself and
// by hand (inline strings, 1904 dates, phonetic runs, hidden sheets), the
// OpenDocument timetable with its merged cells, Word documents (tables with
// merged cells, and paragraphs as lines), and tables in saved web pages.
'use strict';
const { describe, it } = require('node:test');
const assert = require('node:assert/strict');
const { M, U, D, plain, sample, text } = require('./helpers.js');

const S = M.sheets, Z = M.zip;
const texts = function (rows) { return Array.from(rows, function (r) { return Array.from(r, function (c) { return c.text; }); }); };
const kinds = function (row) { return Array.from(row, function (c) { return c.kind; }); };

describe('sheets: CSV', function () {
  it('splits quoted fields with commas, doubled quotes and line breaks', function () {
    const rows = S.splitCSV('a,"b,c","d ""q"" e","line1\nline2",\r\nx,,"",y\n', ',');
    assert.deepEqual(plain(rows), [['a', 'b,c', 'd "q" e', 'line1\nline2', ''], ['x', '', '', 'y']]);
  });

  it('handles line endings, a missing final newline and empty input', function () {
    assert.deepEqual(plain(S.splitCSV('a,b\r\nc,d', ',')), [['a', 'b'], ['c', 'd']]);
    assert.deepEqual(plain(S.splitCSV('a,b\rc,d\r', ',')), [['a', 'b'], ['c', 'd']]);
    assert.deepEqual(plain(S.splitCSV('a,b\n', ',')), [['a', 'b']]);
    assert.deepEqual(plain(S.splitCSV('', ',')), []);
    assert.deepEqual(plain(S.splitCSV('""', ',')), [['']]);
    assert.deepEqual(plain(S.splitCSV('a\n\nb', ',')), [['a'], [''], ['b']]);
  });

  it('keeps a stray quote inside an unquoted field', function () {
    assert.deepEqual(plain(S.splitCSV('5\'10",tall', ',')), [['5\'10"', 'tall']]);
    assert.deepEqual(plain(S.splitCSV('a,b"c', ',')), [['a', 'b"c']]);
  });

  it('uses whichever delimiter it is given', function () {
    assert.deepEqual(plain(S.splitCSV('a;"b;c";d', ';')), [['a', 'b;c', 'd']]);
    assert.deepEqual(plain(S.splitCSV('a\t"b\tc"\td', '\t')), [['a', 'b\tc', 'd']]);
  });

  it('sniffs comma, semicolon, tab and pipe', function () {
    assert.equal(S.sniffDelimiter('a,b,c\n1,2,3\n4,5,6'), ',');
    assert.equal(S.sniffDelimiter('a;b;c\n1;2;3\n4;5;6'), ';');
    assert.equal(S.sniffDelimiter('a\tb\tc\n1\t2\t3'), '\t');
    assert.equal(S.sniffDelimiter('a|b|c\n1|2|3'), '|');
  });

  it('is not fooled by decimal commas inside a semicolon file', function () {
    assert.equal(S.sniffDelimiter('Item;Price;Stock\nFudge;2,50;18\nSherbet;1,20;40\n'), ';');
    assert.equal(S.sniffDelimiter('Date;Event;Time\n14.01.2027;Quiz, with prizes;19:30\n21.01.2027;Ceilidh;20:00'), ';');
  });

  it('reads the Windows Excel term card as semicolon-separated', function () {
    const t = U.decodeText(sample('awkward/term-card-windows-excel.csv')).text;
    const r = S.parseCSVTable(t);
    assert.equal(r.delimiter, ';');
    assert.deepEqual(texts(r.rows)[0], ['Date', 'Event', 'Time', 'Where', 'Cost']);
    assert.deepEqual(texts(r.rows)[1], ['14.01.2027', 'Caf\u00e9 quiz night', '19:30-21:30', 'Students\' Union bar', '\u00a33']);
    assert.equal(r.rows.length, 5);
  });

  it('keeps the dashes and quotes people typed in cells', function () {
    const r = S.parseCSVTable('Event,Time,Note\nQuiz \u2013 final,9\u20135,\u201cbring a pen\u201d \u2014 or two\n');
    assert.deepEqual(texts(r.rows)[1], ['Quiz \u2013 final', '9\u20135', '\u201cbring a pen\u201d \u2014 or two']);
    assert.equal(S.textCell('  a\u00a0\u2013 b ').text, 'a \u2013 b');
  });

  it('drops a byte order mark and tidies cells', function () {
    const r = S.parseCSVTable('\ufeffName ,  Mon\u00a0\nPriya,  E  \n');
    assert.deepEqual(texts(r.rows), [['Name', 'Mon'], ['Priya', 'E']]);
    assert.deepEqual(kinds(r.rows[0]), ['text', 'text']);
    assert.equal(S.parseCSVTable('a,,b').rows[0][1].kind, 'blank');
  });
});

describe('sheets: pasted text', function () {
  it('takes tab-separated text as a table', function () {
    const r = S.readPastedText('Date\tEvent\n13 Jan\tQuiz\n20 Jan\tCeilidh');
    assert.equal(r.kind, 'table');
    assert.equal(r.how, 'tab-separated');
    assert.deepEqual(texts(r.rows), [['Date', 'Event'], ['13 Jan', 'Quiz'], ['20 Jan', 'Ceilidh']]);
  });

  it('takes comma- and pipe-separated text as a table', function () {
    const c = S.readPastedText('Date,Event,Time\n13 Jan,Quiz,19:30\n20 Jan,Ceilidh,20:00');
    assert.equal(c.kind, 'table');
    assert.equal(c.how, 'comma-separated');
    const p = S.readPastedText('Date|Event|Time\n13 Jan|Quiz|19:30\n20 Jan|Ceilidh|20:00');
    assert.equal(p.how, 'separated by "|"');
    assert.deepEqual(texts(p.rows)[2], ['20 Jan', 'Ceilidh', '20:00']);
  });

  it('splits columns lined up with spaces, as text copied out of a PDF', function () {
    const r = S.readPastedText('Date        Event             Time\n13 Jan      Quiz night        19:30\n20 Jan      Ceilidh           20:00\n');
    assert.equal(r.kind, 'table');
    assert.equal(r.how, 'columns lined up with spaces');
    assert.deepEqual(texts(r.rows).slice(0, 3), [['Date', 'Event', 'Time'], ['13 Jan', 'Quiz night', '19:30'], ['20 Jan', 'Ceilidh', '20:00']]);
  });

  it('keeps a fixture list written as sentences as lines', function () {
    const r = S.readPastedText('Sat 9 Jan v Hawks KO 2pm\nSat 16 Jan v Vikings KO 2pm\n');
    assert.equal(r.kind, 'lines');
    assert.equal(r.lines[0], 'Sat 9 Jan v Hawks KO 2pm');
  });

  it('reads the pasted rota from an email as tab-separated', function () {
    const r = S.readPastedText(text('awkward/rota-pasted-from-email.txt'));
    assert.equal(r.how, 'tab-separated');
    assert.deepEqual(texts(r.rows)[2], ['Day', 'Priya', 'Tom', 'Mei Lin', 'Callum', 'Ellie']);
    assert.deepEqual(texts(r.rows)[9], ['Sun', 'off', '10-4', 'off', '10-4', 'off']);
  });

  it('says when there is nothing there', function () {
    assert.equal(S.readPastedText('').kind, 'empty');
    assert.equal(S.readPastedText('\n \n\t\n').kind, 'empty');
    assert.equal(S.readPastedText('\ufeff').kind, 'empty');
  });
});

describe('sheets: XML', function () {
  const root = S.parseXML('<?xml version="1.0"?><!DOCTYPE x><root a="1 &amp; 2" b=\'&lt;q&gt;\'><!-- note --><item>&#163;5 &#x20AC;6 &pound; &rsquo; &unknown; &mdash; &ndash; &constructor;</item>' +
    '<![CDATA[<raw> & stuff]]><empty/><ns:tag ns:attr="v">t</ns:tag><item>two</item></root>');
  const top = root.children[0];

  it('builds a tree, skipping the declaration, doctype and comments', function () {
    assert.equal(root.name, '#root');
    assert.equal(root.children.length, 1);
    assert.equal(top.name, 'root');
    assert.deepEqual(Array.from(top.children, function (c) { return typeof c === 'string' ? '#text' : c.name; }), ['item', '#text', 'empty', 'ns:tag', 'item']);
  });

  it('decodes named, decimal and hex entities in text and attributes', function () {
    assert.equal(top.attrs.a, '1 & 2');
    assert.equal(top.attrs.b, '<q>');
    assert.equal(top.children[0].children[0], '\u00a35 \u20ac6 \u00a3 \u2019 &unknown; \u2014 \u2013 &constructor;');
  });

  it('keeps CDATA exactly as written', function () {
    assert.equal(top.children[1], '<raw> & stuff');
  });

  it('closes self-closing tags and keeps namespace prefixes', function () {
    assert.deepEqual(plain(top.children[2]), { name: 'empty', attrs: {}, children: [] });
    assert.equal(top.children[3].attrs['ns:attr'], 'v');
    assert.equal(top.children[4].children[0], 'two');
  });
});

describe('sheets: Excel number formats and serial dates', function () {
  it('classifies date, time and plain formats', function () {
    const want = { 'General': null, '0': null, '0.00': null, '@': null, '#,##0': null, '0%': null, '[Red]0.00': null, '"Week "0': null,
      'dd/mm/yyyy': 'date', 'd-mmm': 'date', 'mmm-yy': 'date', 'mmmm': 'date', 'ddd d mmm': 'date', 'm/d/yy': 'date', '[$-809]dd/mm/yyyy': 'date', 'yyyy-mm-dd': 'date',
      'hh:mm': 'time', 'h:mm AM/PM': 'time', 'mm:ss': 'time', 'h:mm:ss': 'time',
      'dd/mm/yyyy hh:mm': 'datetime', 'yyyy-mm-dd"T"hh:mm:ss': 'datetime', 'd/m/yy h:mm': 'datetime' };
    Object.keys(want).forEach(function (f) { assert.equal(S.classifyFormat(f), want[f], f); });
  });

  it('reads elapsed-hours formats as times', function () {
    assert.equal(S.classifyFormat('[h]:mm'), 'time');
    assert.equal(S.classifyFormat('[hh]:mm'), 'time');
  });

  it('turns serial numbers into days and minutes', function () {
    assert.deepEqual(plain(S.serialToCell(46391, 'date')), { text: '2027-01-04', kind: 'date', day: D(2027, 1, 4), num: 46391 });
    assert.deepEqual(plain(S.serialToCell(0.75, 'time')), { text: '18:00', kind: 'time', min: 1080, num: 0.75 });
    assert.deepEqual(plain(S.serialToCell(46391.5, 'datetime')), { text: '2027-01-04 12:00', kind: 'datetime', day: D(2027, 1, 4), min: 720, num: 46391.5 });
    assert.equal(S.serialToCell(1, 'date').day, D(1900, 1, 1));
    assert.equal(S.serialToCell(59, 'date').day, D(1900, 2, 28));
    assert.equal(S.serialToCell(61, 'date').day, D(1900, 3, 1), 'past Excel\u2019s imaginary 29 February 1900');
    assert.equal(S.serialToCell(0, 'date', true).day, D(1904, 1, 1));
    assert.equal(S.serialToCell(46391.99999, 'datetime').day, D(2027, 1, 5), 'a time that rounds to midnight moves to the next day');
    assert.equal(S.serialToCell(46391.25, 'date').kind, 'datetime', 'a date cell with a time keeps the time');
  });
});

describe('sheets: the sample rota workbook', function () {
  const sheets = S.readXLSX(Z.readZip(sample('rota-w-c-4-jan-2027.xlsx')));
  const rows = sheets[0].rows;

  it('has one sheet called Rota, 19 rows and 8 columns', function () {
    assert.equal(sheets.length, 1);
    assert.equal(sheets[0].name, 'Rota');
    assert.equal(sheets[0].hidden, false);
    assert.equal(rows.length, 19);
    assert.ok(rows.every(function (r) { return r.length === 8; }));
  });

  it('spreads the merged title cells across the row', function () {
    assert.deepEqual(plain(sheets[0].merges), [{ r1: 0, c1: 0, r2: 0, c2: 7 }, { r1: 1, c1: 0, r2: 1, c2: 7 }]);
    assert.equal(rows[0][0].text, 'Bramblewick Sweets: staff rota');
    assert.deepEqual(plain(rows[0][0].span), { rows: 1, cols: 8 });
    assert.ok(rows[0].slice(1).every(function (c) { return c.merged && c.text === 'Bramblewick Sweets: staff rota'; }));
    assert.equal(rows[1][7].text, 'Week commencing 4 January 2027');
    assert.ok(rows[2].every(function (c) { return c.kind === 'blank'; }));
  });

  it('reads the header cells as dates, Monday 4 to Sunday 10 January 2027', function () {
    assert.equal(rows[3][0].text, 'Name');
    for (let c = 1; c <= 7; c++) {
      assert.equal(rows[3][c].kind, 'date');
      assert.equal(rows[3][c].day, D(2027, 1, 3 + c));
      assert.equal(rows[3][c].num, 46390 + c);
    }
  });

  it('reads the nine people and their cells as text', function () {
    const names = Array.from(rows.slice(4, 13), function (r) { return r[0].text; });
    assert.deepEqual(names, ['Priya Shah', 'Tom Okafor', 'Mei Lin Tan', 'Callum Reid', 'Aisha Begum', 'Jakub Novak', 'Ellie Hart', 'Sam Wright', 'Ruth Adeyemi']);
    assert.deepEqual(texts(rows)[4], ['Priya Shah', 'E', 'E', 'OFF', 'M', 'L', 'E', 'OFF']);
    assert.deepEqual(texts(rows)[7], ['Callum Reid', 'OFF', 'M', 'L', 'L', 'OFF', '7-11, 4-8', 'M']);
    assert.equal(rows[6][6].text, 'M', 'the "M " with a trailing space is tidied');
    assert.equal(rows[9][4].text, 'L*');
  });

  it('reads the staff-on counts as numbers and the key as text', function () {
    assert.equal(rows[13][0].text, 'Staff on');
    assert.deepEqual(Array.from(rows[13].slice(1), function (c) { return c.num; }), [5, 6, 6, 6, 7, 6, 4]);
    assert.ok(rows[13].slice(1).every(function (c) { return c.kind === 'number'; }));
    assert.equal(rows[15][0].text, 'E = Early, 07:00-15:00');
    assert.equal(rows[17][0].text, 'L = Late, 14:00-22:00 (we close at 21:30 on Fri and Sat)');
    assert.equal(rows[18][0].text, 'H = holiday OFF = day off * = opens the shop');
  });

  it('says plainly when a zip is not a workbook', function () {
    assert.throws(function () { S.readXLSX(Z.readZip(Z.writeZip([{ name: 'a.txt', data: 'x' }]))); }, /not an Excel workbook/);
  });
});

describe('sheets: workbooks the model writes', function () {
  const sheet = { name: 'Week 1', rows: [['Name', 'Date', 'Start', 'Hours', 'Note'], ['Priya', D(2027, 1, 4), 420, 8, 'E & L <early>'], ['Tom', D(2028, 2, 29), 1410, 7.25, '\u201cquoted\u201d \u00a35']],
    types: ['text', 'date', 'time', 'number', 'text'] };
  const out = S.readXLSX(Z.readZip(M.output.toXLSX([sheet, { name: 'Bad/name:with*chars?', rows: [['A'], ['b']] }, { name: 'L'.repeat(40), rows: [['A'], ['b']] }])));

  it('reads its own dates, times and numbers back as the same values', function () {
    const r = out[0].rows;
    assert.deepEqual(texts(r)[0], ['Name', 'Date', 'Start', 'Hours', 'Note']);
    assert.equal(r[1][1].kind, 'date');
    assert.equal(r[1][1].day, D(2027, 1, 4));
    assert.equal(r[2][1].day, D(2028, 2, 29));
    assert.equal(r[1][2].kind, 'time');
    assert.equal(r[1][2].min, 420);
    assert.equal(r[2][2].min, 1410);
    assert.equal(r[1][3].kind, 'number');
    assert.equal(r[2][3].num, 7.25);
    assert.equal(r[1][4].text, 'E & L <early>');
    assert.equal(r[2][4].text, '\u201cquoted\u201d \u00a35');
  });

  it('keeps sheet names to what Excel allows', function () {
    assert.equal(out[0].name, 'Week 1');
    assert.equal(out[1].name.trim(), 'Bad name with chars');
    assert.doesNotMatch(out[1].name, /[\\/?*[\]:]/);
    assert.equal(out[2].name, 'L'.repeat(31));
  });
});

describe('sheets: workbooks written by other programs', function () {
  const files = [
    { name: '[Content_Types].xml', data: '<Types/>' },
    { name: 'xl/workbook.xml', data: '<workbook xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><workbookPr date1904="1"/><sheets>' +
      '<sheet name="One" sheetId="1" r:id="rId1"/><sheet name="Hidden" sheetId="2" r:id="rId2" state="hidden"/></sheets></workbook>' },
    { name: 'xl/_rels/workbook.xml.rels', data: '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>' },
    { name: 'xl/sharedStrings.xml', data: '<sst><si><t>plain</t></si><si><r><t>rich </t></r><r><rPr><b/></rPr><t>text</t></r></si><si><t>\u6771\u4eac</t><rPh><t>\u30c8\u30a6\u30ad\u30e7\u30a6</t></rPh></si></sst>' },
    { name: 'xl/styles.xml', data: '<styleSheet><numFmts><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/></numFmts><cellXfs><xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="20"/><xf numFmtId="22"/></cellXfs></styleSheet>' },
    { name: 'xl/worksheets/sheet1.xml', data: '<worksheet><sheetData>' +
      '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c><c r="E1" t="inlineStr"><is><t>inline &amp; more</t></is></c></row>' +
      '<row r="3"><c r="A3" s="1"><v>0</v></c><c r="B3" s="2"><v>0.5</v></c><c r="C3" s="3"><v>8766.75</v></c><c r="D3" t="b"><v>1</v></c>' +
      '<c r="E3" t="d"><v>2027-01-04T09:30:00</v></c><c r="F3" t="d"><v>2027-01-05</v></c><c r="G3"><v>42</v></c><c r="H3" t="str"><v>formula text</v></c><c r="I3" t="e"><v>#N/A</v></c></row>' +
      '</sheetData></worksheet>' },
    { name: 'xl/worksheets/sheet2.xml', data: '<worksheet><sheetData><row><c><v>7</v></c><c><v>8</v></c></row><row><c t="b"><v>0</v></c></row></sheetData></worksheet>' }
  ];
  const sheets = S.readXLSX(Z.readZip(Z.writeZip(files)));
  const one = sheets[0].rows;

  it('reads shared strings, rich text runs and inline strings, leaving out phonetic guides', function () {
    assert.equal(one[0][0].text, 'plain');
    assert.equal(one[0][1].text, 'rich text');
    assert.equal(one[0][2].text, '\u6771\u4eac');
    assert.equal(one[0][3].kind, 'blank');
    assert.equal(one[0][4].text, 'inline & more');
  });

  it('counts from 1904 when the workbook says so', function () {
    assert.equal(one[2][0].kind, 'date');
    assert.equal(one[2][0].day, D(1904, 1, 1));
    assert.equal(one[2][1].kind, 'time');
    assert.equal(one[2][1].min, 720);
    assert.equal(one[2][2].kind, 'datetime');
    assert.equal(one[2][2].day, D(1928, 1, 1));
    assert.equal(one[2][2].min, 1080);
  });

  it('reads booleans, ISO date cells, numbers, formula text and errors', function () {
    assert.deepEqual(kinds(one[2]).slice(3), ['bool', 'datetime', 'date', 'number', 'text', 'text']);
    assert.equal(one[2][3].text, 'TRUE');
    assert.equal(one[2][4].day, D(2027, 1, 4));
    assert.equal(one[2][4].min, 570);
    assert.equal(one[2][5].day, D(2027, 1, 5));
    assert.equal(one[2][6].num, 42);
    assert.equal(one[2][7].text, 'formula text');
    assert.equal(one[2][8].text, '#N/A');
    assert.ok(one[1].every(function (c) { return c.kind === 'blank'; }), 'the missing row 2 is blank');
  });

  it('follows absolute targets, reads rows without references and marks hidden sheets', function () {
    assert.equal(sheets[1].name, 'Hidden');
    assert.equal(sheets[1].hidden, true);
    assert.deepEqual(texts(sheets[1].rows), [['7', '8'], ['FALSE', '']]);
  });

  it('puts a row without a reference after the row before it', function () {
    const f = files.slice();
    f[5] = { name: 'xl/worksheets/sheet1.xml', data: '<worksheet><sheetData><row r="1"><c r="A1"><v>1</v></c></row><row r="3"><c r="A3"><v>3</v></c></row><row><c><v>4</v></c></row></sheetData></worksheet>' };
    const r = S.readXLSX(Z.readZip(Z.writeZip(f)))[0].rows;
    assert.equal(r[2][0].num, 3);
    assert.equal(r[3][0].num, 4);
  });
});

describe('sheets: OpenDocument spreadsheets', function () {
  it('reads the timetable grid with its two-row lab', function () {
    const sheets = S.readODS(Z.readZip(sample('awkward/timetable-grid.ods')));
    assert.equal(sheets.length, 1);
    assert.equal(sheets[0].name, 'Timetable');
    const rows = sheets[0].rows;
    assert.equal(rows.length, 9);
    assert.deepEqual(texts(rows)[1], ['', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday']);
    assert.deepEqual(Array.from(rows.slice(2), function (r) { return r[0].text; }), ['09:00', '10:00', '11:00', '12:00', '13:00', '14:00', '15:00']);
    assert.deepEqual(plain(sheets[0].merges), [{ r1: 7, c1: 5, r2: 8, c2: 5 }]);
    assert.equal(rows[7][5].text, 'Operations lab (weeks 3-5, 8-10)');
    assert.deepEqual(plain(rows[7][5].span), { rows: 2, cols: 1 });
    assert.equal(rows[8][5].merged, true);
    assert.equal(rows[8][5].text, 'Operations lab (weeks 3-5, 8-10)');
    assert.equal(rows[3][1].text, 'Marketing Analytics lecture (Arts A1)');
    assert.equal(rows[2][2].text, 'Company Law lecture');
    assert.equal(rows[3][2].text, 'Company Law lecture');
  });

  const content = '<?xml version="1.0"?><office:document-content xmlns:office="o" xmlns:table="t" xmlns:text="x"><office:body><office:spreadsheet>' +
    '<table:table table:name="Rota"><table:table-row><table:table-cell office:value-type="string"><text:p>Name</text:p></table:table-cell>' +
    '<table:table-cell office:value-type="date" office:date-value="2027-01-04"><text:p>Mon 4 Jan</text:p></table:table-cell>' +
    '<table:table-cell office:value-type="date" office:date-value="2027-01-05T00:00:00"><text:p>Tue 5 Jan</text:p></table:table-cell>' +
    '<table:table-cell office:value-type="date" office:date-value="2027-01-06T18:30:00"><text:p>x</text:p></table:table-cell></table:table-row>' +
    '<table:table-row table:number-rows-repeated="2"><table:table-cell office:value-type="string" table:number-columns-repeated="3"><text:p>9-5</text:p></table:table-cell>' +
    '<table:table-cell office:value-type="time" office:time-value="PT14H30M00S"><text:p>14:30</text:p></table:table-cell>' +
    '<table:table-cell office:value-type="float" office:value="2.5"><text:p>2.5</text:p></table:table-cell><table:table-cell table:number-columns-repeated="1000"/></table:table-row>' +
    '<table:table-row><table:table-cell table:number-columns-spanned="2" office:value-type="string"><text:p>a<text:s text:c="3"/>b<text:tab/>c<text:line-break/>d</text:p><text:p>second</text:p></table:table-cell>' +
    '<table:covered-table-cell/><table:table-cell office:value-type="boolean" office:boolean-value="true"><text:p>TRUE</text:p></table:table-cell></table:table-row>' +
    '<table:table-row table:number-rows-repeated="1048000"><table:table-cell table:number-columns-repeated="1024"/></table:table-row></table:table>' +
    '<table:table table:name="Second"><table:table-row><table:table-cell office:value-type="string"><text:p>only</text:p></table:table-cell></table:table-row></table:table>' +
    '</office:spreadsheet></office:body></office:document-content>';
  const sheets = S.readODS(Z.readZip(Z.writeZip([{ name: 'mimetype', data: 'application/vnd.oasis.opendocument.spreadsheet' }, { name: 'content.xml', data: content }])));

  it('repeats rows and columns, and drops the endless blank ones', function () {
    const r = sheets[0].rows;
    assert.equal(sheets.length, 2);
    assert.equal(r.length, 4);
    assert.ok(r.every(function (x) { return x.length === 5; }));
    assert.deepEqual(texts(r)[1], ['9-5', '9-5', '9-5', '14:30', '2.5']);
    assert.deepEqual(texts(r)[2], texts(r)[1]);
  });

  it('reads dates, date-times, times, numbers and booleans', function () {
    const r = sheets[0].rows;
    assert.equal(r[0][1].kind, 'date');
    assert.equal(r[0][1].day, D(2027, 1, 4));
    assert.equal(r[0][2].kind, 'date', 'midnight is still a plain date');
    assert.equal(r[0][3].kind, 'datetime');
    assert.equal(r[0][3].min, 1110);
    assert.equal(r[1][3].kind, 'time');
    assert.equal(r[1][3].min, 870);
    assert.equal(r[1][4].kind, 'number');
    assert.equal(r[1][4].num, 2.5);
    assert.equal(r[3][2].kind, 'bool');
  });

  it('joins paragraphs and spacing marks, and copies a spanned cell over the covered one', function () {
    const r = sheets[0].rows;
    assert.equal(r[3][0].text, 'a b c d second');
    assert.equal(r[3][1].merged, true);
    assert.equal(r[3][1].text, 'a b c d second');
    assert.deepEqual(plain(sheets[0].merges), [{ r1: 3, c1: 0, r2: 3, c2: 1 }]);
  });

  it('says plainly when a zip is not a spreadsheet', function () {
    assert.throws(function () { S.readODS(Z.readZip(Z.writeZip([{ name: 'a.txt', data: 'x' }]))); }, /not a spreadsheet/);
  });
});

describe('sheets: Word documents', function () {
  const W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"';
  const para = function (t) { return '<w:p><w:r><w:t xml:space="preserve">' + t + '</w:t></w:r></w:p>'; };
  const tc = function (t, pr) { return '<w:tc>' + (pr ? '<w:tcPr>' + pr + '</w:tcPr>' : '') + para(t) + '</w:tc>'; };
  function docx(body) {
    return Z.writeZip([{ name: '[Content_Types].xml', data: '<Types/>' }, { name: 'word/document.xml', data: '<?xml version="1.0"?><w:document ' + W + '><w:body>' + body + '<w:sectPr/></w:body></w:document>' }]);
  }
  function read(body) { return S.readDOCX(Z.readZip(docx(body))); }

  it('reads the open day rota: its paragraphs as lines and its table with dates merged down', function () {
    const doc = S.readDOCX(Z.readZip(sample('open-day-volunteers.docx')));
    assert.deepEqual(plain(doc.lines), ['Open day volunteers: Consulting Society stall', 'Thank you for helping! Please arrive ten minutes early.', 'Swaps: tell Hana by Thursday.', 'Lunch is provided on both days.']);
    assert.equal(doc.tables.length, 1);
    const t = doc.tables[0];
    assert.equal(t.name, 'Table 1');
    assert.deepEqual(plain(t.merges), [{ r1: 1, c1: 0, r2: 3, c2: 0 }, { r1: 4, c1: 0, r2: 5, c2: 0 }]);
    assert.deepEqual(texts(t.rows), [['Date', 'Time', 'Who', 'Where'], ['Sat 6 March 2027', '09:30-12:00', 'Hana, Olu', 'Stall A, main hall'],
      ['Sat 6 March 2027', '12:00-14:30', 'Marcus & Freya', 'Stall A, main hall'], ['Sat 6 March 2027', '14:30-17:00', 'Priya', 'Stall A, main hall'],
      ['Sun 7 March 2027', '10:00-13:00', 'Olu and Marcus', 'Campus tours, meet at reception'], ['Sun 7 March 2027', '13:00-16:00', 'Hana, Freya, Priya', 'Campus tours, meet at reception']]);
    assert.deepEqual(plain(t.rows[1][0].span), { rows: 3, cols: 1 });
    assert.equal(t.rows[2][0].merged, true);
    assert.equal(t.rows[1][0].merged, undefined);
  });

  it('joins runs, turns tabs and line breaks into spaces, and leaves out deleted text and field codes', function () {
    const doc = read('<w:p><w:r><w:t>Sat 9 Jan v Hawks (H) KO</w:t></w:r><w:r><w:tab/><w:t>2pm</w:t></w:r></w:p>' +
      '<w:p><w:r><w:t>Sat 16 Jan v Vikings (A)</w:t></w:r><w:del><w:r><w:delText>KO 1pm</w:delText></w:r></w:del><w:r><w:t xml:space="preserve"> KO 2.30pm</w:t></w:r></w:p>' +
      '<w:p><w:r><w:fldChar/></w:r><w:r><w:instrText>PAGE</w:instrText></w:r><w:r><w:t>Sat 23 Jan</w:t><w:br/><w:t>KO 3pm</w:t></w:r></w:p>');
    assert.deepEqual(plain(doc.lines), ['Sat 9 Jan v Hawks (H) KO 2pm', 'Sat 16 Jan v Vikings (A) KO 2.30pm', 'Sat 23 Jan KO 3pm']);
    assert.deepEqual(plain(doc.tables), []);
  });

  it('spreads a cell across the columns it spans, and keeps tables apart', function () {
    const doc = read(para('Rota') + '<w:tbl><w:tr>' + tc('Name') + tc('Mon') + tc('Tue') + tc('Wed') + '</w:tr><w:tr>' + tc('Annabel') + tc('Training', '<w:gridSpan w:val="2"/>') + tc('9-5') + '</w:tr></w:tbl>' +
      para('Between') + '<w:tbl><w:tr>' + tc('a') + tc('b') + '</w:tr><w:tr>' + tc('c') + tc('d') + '</w:tr></w:tbl>');
    assert.equal(doc.tables.length, 2);
    assert.deepEqual(Array.from(doc.tables, function (t) { return t.name; }), ['Table 1', 'Table 2']);
    assert.deepEqual(texts(doc.tables[0].rows), [['Name', 'Mon', 'Tue', 'Wed'], ['Annabel', 'Training', 'Training', '9-5']]);
    assert.equal(doc.tables[0].rows[1][2].merged, true);
    assert.deepEqual(plain(doc.tables[0].merges), [{ r1: 1, c1: 1, r2: 1, c2: 2 }]);
    assert.deepEqual(plain(doc.lines), ['Rota', 'Between']);
  });

  it('says plainly when a zip is not a Word document', function () {
    assert.throws(function () { S.readDOCX(Z.readZip(Z.writeZip([{ name: 'a.txt', data: 'x' }]))); }, /not a Word document/);
  });
});

describe('sheets: tables in saved web pages', function () {
  it('reads the saved fixtures page with its caption, rowspan and colspan', function () {
    const tables = S.readHTMLTables(text('awkward/fixtures-saved-web-page.html'));
    assert.equal(tables.length, 1);
    assert.equal(tables[0].name, 'Fenwick Vale Colts: spring fixtures');
    const t = texts(tables[0].rows);
    assert.equal(t.length, 7);
    assert.deepEqual(t[0], ['Date / Time', 'Competition', 'Opponents', 'H/A', 'Venue']);
    assert.deepEqual(t[2], ['Sun 17 January 2027 11:00', 'Colts League', 'Saltdean Vikings', 'A', 'Longhill Fields']);
    assert.equal(tables[0].rows[2][1].merged, true);
    assert.deepEqual(t[5], ['February', 'February', 'February', 'February', 'February']);
    assert.equal(t[4][2], 'Portslade Pirates (P-P, new date to follow)');
  });

  it('places cells around rowspans and colspans', function () {
    const t = S.readHTMLTables('<table><tr><th>A</th><th>B</th><th>C</th></tr><tr><td rowspan="3">x</td><td colspan="2">wide</td></tr>' +
      '<tr><td>1</td><td>2</td></tr><tr><td>3<br>4</td><td>&amp; &lt;5&gt; &#163;</td></tr><tr><td>end</td></tr></table>');
    assert.equal(t.length, 1);
    assert.equal(t[0].name, 'Table');
    assert.deepEqual(texts(t[0].rows), [['A', 'B', 'C'], ['x', 'wide', 'wide'], ['x', '1', '2'], ['x', '3 4', '& <5> \u00a3'], ['end', '', '']]);
    assert.equal(t[0].rows[1][2].merged, true);
    assert.equal(t[0].rows[3][0].merged, true);
  });

  it('ignores scripts, styles, comments and one-row tables', function () {
    const t = S.readHTMLTables('<style>td{x:1}</style><script>var t="<table><tr><td>no</td></tr><tr><td>no</td></tr></table>";</script>' +
      '<!-- <table><tr><td>gone</td></tr><tr><td>gone</td></tr></table> --><table><tr><td>lonely</td></tr></table>' +
      '<TABLE><TR><TD>Upper</TD></TR><TR><TD>case</TD></TR></TABLE>');
    assert.equal(t.length, 1);
    assert.deepEqual(texts(t[0].rows), [['Upper'], ['case']]);
  });

  it('keeps a table inside a table apart from its parent', function () {
    const t = S.readHTMLTables('<table><caption>Outer</caption><tr><td><table><tr><td>in1</td></tr><tr><td>in2</td></tr></table></td><td>o2</td></tr><tr><td>o3</td><td>o4</td></tr></table>');
    assert.deepEqual(Array.from(t, function (x) { return x.name; }), ['Table', 'Outer']);
    assert.deepEqual(texts(t[0].rows), [['in1'], ['in2']]);
    assert.deepEqual(texts(t[1].rows), [['', 'o2'], ['o3', 'o4']]);
  });
});
