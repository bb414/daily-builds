// Text basics: CSV, times and dates, sentences, zip and Word files, saving projects.
'use strict';
const { describe, test } = require('node:test');
const assert = require('node:assert/strict');
const zlib = require('node:zlib');
const { execFileSync } = require('node:child_process');
const { ITW, sampleProject } = require('./model_helpers');

describe('CSV reading', () => {
  test('quotes, doubled quotes, commas and newlines inside fields', () => {
    assert.deepEqual(ITW.parseCsv('a,b,c\n1,"two, 2","say ""hi"""\n"line1\nline2",x,\n'),
      [['a', 'b', 'c'], ['1', 'two, 2', 'say "hi"'], ['line1\nline2', 'x', '']]);
  });
  test('byte order mark, CRLF and lone CR line endings', () => {
    assert.deepEqual(ITW.parseCsv('\ufeffCode,Theme\r\nA,B\r\n'), [['Code', 'Theme'], ['A', 'B']]);
    assert.deepEqual(ITW.parseCsv('a,b\r1,2\r'), [['a', 'b'], ['1', '2']]);
  });
  test('semicolon and tab delimiters are sniffed from the first non-blank line', () => {
    assert.deepEqual(ITW.parseCsv('Code;Value\nA;1,5\nB;2,5\n'), [['Code', 'Value'], ['A', '1,5'], ['B', '2,5']]);
    assert.deepEqual(ITW.parseCsv('Code\tTheme\nA\tB, C\n'), [['Code', 'Theme'], ['A', 'B, C']]);
    assert.deepEqual(ITW.parseCsv('\n\n"a,b";c;d\n1;2;3\n'), [['a,b', 'c', 'd'], ['1', '2', '3']]);
    assert.deepEqual(ITW.parseCsv('a;b,c', ','), [['a;b', 'c']], 'an explicit delimiter wins');
  });
  test('blank rows are dropped and ragged rows kept as they are', () => {
    assert.deepEqual(ITW.parseCsv('a,b\n\n , \n1\n1,2,3\n\n'), [['a', 'b'], ['1'], ['1', '2', '3']]);
  });
  test('spaces before an opening quote and a stray quote mid-field', () => {
    assert.deepEqual(ITW.parseCsv('a, "b, c",d\n5" screen,x\n'), [['a', 'b, c', 'd'], ['5" screen', 'x']]);
  });
  test('empty input gives no rows', () => {
    assert.deepEqual(ITW.parseCsv(''), []);
    assert.deepEqual(ITW.parseCsv('\ufeff\n\n'), []);
  });
});

describe('CSV writing', () => {
  test('starts with a byte order mark, ends rows with CRLF and escapes cells', () => {
    assert.equal(ITW.toCsv([['a', 'b,c', 'say "hi"', 'x\ny', null, undefined, 3], ['r\rs']]),
      '\ufeffa,"b,c","say ""hi""","x\ny",,,3\r\n"r\rs"\r\n');
  });
  test('round trip through parseCsv', () => {
    const rows = [['Theme', 'Code'], ['People, trust', 'He said "no"\nthen left'], ['', 'plain']];
    assert.deepEqual(ITW.parseCsv(ITW.toCsv(rows)), rows);
  });
  test('formula guard on cells starting =, +, - or @, but not on plain numbers', () => {
    const out = ITW.toCsv([['=SUM(A1)', '+44 7700 900412', '@cmd', '-', '-5', '-0.5', '=HYPERLINK("x")']]);
    assert.equal(out, "\ufeff'=SUM(A1),'+44 7700 900412,'@cmd,'-,-5,-0.5,\"'=HYPERLINK(\"\"x\"\")\"\r\n");
  });
  test('formula guard on a minus followed by a digit that is not a plain number', () => {
    assert.equal(ITW.toCsv([['-1+1']]), "\ufeff'-1+1\r\n");
    assert.equal(ITW.toCsv([["-2+3+cmd|' /C calc'!A0"]]), "\ufeff'-2+3+cmd|' /C calc'!A0\r\n");
    assert.equal(ITW.toCsv([['+5', '-.5', '12', '-12.25']]), "\ufeff'+5,'-.5,12,-12.25\r\n");
  });
  test('guessColumns matches exact names before names that contain the alias', () => {
    const cols = ITW.guessColumns(['Participant', 'Code name', 'Supporting quote', 'Notes'],
      [['quote', ['quote', 'text']], ['code', ['code', 'code name']], ['memo', ['memo', 'note', 'notes']], ['theme', ['theme']]]);
    assert.deepEqual(cols, { quote: 2, code: 1, memo: 3, theme: -1 });
  });
});

describe('times and dates', () => {
  test('parseTime reads the usual caption and transcript forms', () => {
    const cases = { '0:03': 3, '00:01:23.456': 83.456, '01:02:03,5': 3723.5, '[00:04:12]': 252, '(1:23)': 83, ' 0:03 ': 3, '00:01.000': 1, '12:34:56.7': 45296.7, '25:00': 1500 };
    Object.entries(cases).forEach(([s, v]) => assert.equal(ITW.parseTime(s), v, s));
  });
  test('parseTime refuses bad input', () => {
    ['abc', '1:75', '0:60', '', '1:2:3', '12:3', '1:23:45:67', 'twelve'].forEach((s) => assert.equal(ITW.parseTime(s), null, s));
    assert.equal(ITW.parseTime(null), null);
    assert.equal(ITW.parseTime(undefined), null);
  });
  test('parseTime refuses minutes over 59 in hours:minutes:seconds but not in minutes:seconds', () => {
    assert.equal(ITW.parseTime('1:75:00'), null);
    assert.equal(ITW.parseTime('75:00'), 4500);
  });
  test('fmtTime', () => {
    assert.equal(ITW.fmtTime(0), '0:00');
    assert.equal(ITW.fmtTime(59.999), '0:59');
    assert.equal(ITW.fmtTime(61), '1:01');
    assert.equal(ITW.fmtTime(3723.5), '1:02:03');
    assert.equal(ITW.fmtTime(36000), '10:00:00');
    [null, undefined, NaN].forEach((v) => assert.equal(ITW.fmtTime(v), ''));
    ['0:07', '12:34', '1:02:03'].forEach((s) => assert.equal(ITW.fmtTime(ITW.parseTime(s)), s));
  });
  test('parseDate reads UK day-first, ISO and written dates', () => {
    const cases = { '06/10/2026': '2026-10-06', '6.10.26': '2026-10-06', '14-10-2026': '2026-10-14', '2026-10-14': '2026-10-14', '2026-10-14T10:00:00Z': '2026-10-14',
      '2026-1-5': '2026-01-05', '14 Oct 2026': '2026-10-14', '14 October 2026': '2026-10-14', '14 Sept 2026': '2026-09-14', '3 Jan. 2027': '2027-01-03', 'October 14, 2026': '2026-10-14' };
    Object.entries(cases).forEach(([s, v]) => assert.equal(ITW.parseDate(s), v, s));
    ['', 'soon', '14 Okt 2026', null].forEach((s) => assert.equal(ITW.parseDate(s), null, String(s)));
  });
  test('parseDate reads ordinal days', () => {
    const cases = { '14th October 2026': '2026-10-14', '1st Nov 2026': '2026-11-01', '2ND MAY 2026': '2026-05-02', '23rd Oct. 2026': '2026-10-23', 'Oct 14th, 2026': '2026-10-14' };
    Object.entries(cases).forEach(([s, v]) => assert.equal(ITW.parseDate(s), v, s));
  });
  test('parseDate falls back to month first only when day first is impossible', () => {
    assert.equal(ITW.parseDate('10/14/2026'), '2026-10-14');
    assert.equal(ITW.parseDate('06/10/2026'), '2026-10-06', 'an ambiguous date stays day first');
  });
  test('parseDate refuses impossible dates', () => {
    ['31/02/2026', '29/02/2025', '13/13/2026', '0/5/2026', '2026-02-30', '2026-13-01', '32 Oct 2026'].forEach((s) => assert.equal(ITW.parseDate(s), null, s));
    assert.equal(ITW.parseDate('29/02/2024'), '2024-02-29', 'a leap day is real');
  });
});

describe('sentence splitting', () => {
  const ss = ITW.splitSentences;
  test('abbreviations do not end sentences', () => {
    assert.deepEqual(ss('Mr. Smith came. He left.'), ['Mr. Smith came.', 'He left.']);
    assert.deepEqual(ss('We used e.g. Excel. Then i.e. Word.'), ['We used e.g. Excel.', 'Then i.e. Word.']);
    assert.deepEqual(ss('Dr. Patel agreed. So did Mrs. Lund.'), ['Dr. Patel agreed.', 'So did Mrs. Lund.']);
  });
  test('"No. 5" stays whole but "no. We" splits', () => {
    assert.deepEqual(ss('It was No. 5 on the list. Then no. We stopped.'), ['It was No. 5 on the list.', 'Then no.', 'We stopped.']);
  });
  test('decimals, initials and sums of money', () => {
    assert.deepEqual(ss('Growth was 3.5 per cent. Fine.'), ['Growth was 3.5 per cent.', 'Fine.']);
    assert.deepEqual(ss('J. K. Rowling wrote it. Then stop.'), ['J. K. Rowling wrote it.', 'Then stop.']);
    assert.deepEqual(ss('It cost \u00a35. It was 2019. 2020 was worse.'), ['It cost \u00a35.', 'It was 2019.', '2020 was worse.']);
  });
  test('ellipses, question marks and lower case after a question', () => {
    assert.deepEqual(ss('Well... I think so. Yes.'), ['Well...', 'I think so.', 'Yes.']);
    assert.deepEqual(ss('Done\u2026 Next one.'), ['Done\u2026', 'Next one.']);
    assert.deepEqual(ss('Really? Yes! OK.'), ['Really?', 'Yes!', 'OK.']);
    assert.deepEqual(ss('Really? yes.'), ['Really? yes.']);
  });
  test('closing quotes and brackets stay with the sentence they end', () => {
    assert.deepEqual(ss('He said "no." Then left.'), ['He said "no."', 'Then left.']);
    assert.deepEqual(ss('He said \u201cyes.\u201d Then left.'), ['He said \u201cyes.\u201d', 'Then left.']);
    assert.deepEqual(ss('Is it? (Pause.) Yes.'), ['Is it?', '(Pause.)', 'Yes.']);
  });
  test('empty input', () => {
    assert.deepEqual(ss(''), []);
    assert.deepEqual(ss('   '), []);
    assert.deepEqual(ss(null), []);
  });
  test('very long sentences split at the comma nearest the middle', () => {
    const text = Array.from({ length: 100 }, (_, i) => 'w' + i + (i % 10 === 9 ? ',' : '')).join(' ') + '.';
    const out = ss(text);
    assert.equal(out.length, 2);
    assert.equal(out[0].split(' ').length, 50);
    assert.match(out[0], /w49,$/);
    assert.equal(out.join(' '), text);
  });
  test('very long sentences with no commas split into pieces of at most 60 words', () => {
    const text = Array.from({ length: 130 }, (_, i) => 'w' + i).join(' ');
    const out = ss(text);
    out.forEach((s) => assert.ok(s.split(' ').length <= 60));
    assert.equal(out.join(' '), text);
  });
  test('a sentence ending in "I." is still a sentence end, but other single capitals are initials', () => {
    assert.deepEqual(ss('Neither did I. We went home.'), ['Neither did I.', 'We went home.']);
    assert.deepEqual(ss('Ask A. Patel. She knows.'), ['Ask A. Patel.', 'She knows.']);
  });
  test('a sentence may start with a capital outside Latin-1, such as \u0141', () => {
    assert.deepEqual(ss('I asked him. \u0141ukasz said no.'), ['I asked him.', '\u0141ukasz said no.']);
  });
  test('"etc." at the end of a sentence', () => {
    assert.deepEqual(ss('Spreadsheets, emails, etc. Then the tool came.'), ['Spreadsheets, emails, etc.', 'Then the tool came.']);
  });
  test('line breaks inside a paragraph count as spaces', () => {
    assert.deepEqual(ss('First line.\nSecond line.'), ['First line.', 'Second line.']);
    assert.equal(ITW.wordCount('answer.\nSecond'), 2);
    assert.equal(ITW.squash(' a\r\n\tb\f c '), 'a b c');
  });
});

describe('zip and Word files', () => {
  test('makeZip then readZip round trip, with a UTF-8 name and binary data', () => {
    const zip = ITW.makeZip([{ name: 'a.txt', data: 'hello' }, { name: 'b/caf\u00e9.bin', data: new Uint8Array([0, 1, 2, 255]) }, { name: 'empty.txt', data: '' }]);
    const z = ITW.readZip(zip);
    assert.deepEqual(z.names, ['a.txt', 'b/caf\u00e9.bin', 'empty.txt']);
    assert.equal(Buffer.from(z.read('a.txt')).toString(), 'hello');
    assert.deepEqual(Array.from(z.read('b/caf\u00e9.bin')), [0, 1, 2, 255]);
    assert.equal(z.read('empty.txt').length, 0);
    assert.equal(z.read('missing.txt'), null);
  });
  test('crc32 matches the published value', () => {
    assert.equal(ITW.crc32(ITW.utf8Encode('hello')), 0x3610a686);
    assert.equal(ITW.crc32(new Uint8Array(0)), 0);
  });
  test('inflateRaw reads stored, fixed and dynamic blocks made by zlib', () => {
    const text = Buffer.from(Array.from({ length: 4000 }, (_, i) => 'word' + (i * 7919 % 251) + (i % 13 ? ' ' : '.\n')).join(''));
    const variants = [zlib.deflateRawSync(text, { level: 0 }), zlib.deflateRawSync(text, { level: 1 }), zlib.deflateRawSync(text, { level: 9 }),
      zlib.deflateRawSync(text, { strategy: zlib.constants.Z_FIXED }), zlib.deflateRawSync(Buffer.alloc(0))];
    variants.forEach((d, i) => assert.equal(Buffer.from(ITW.inflateRaw(new Uint8Array(d))).toString(), i === 4 ? '' : text.toString(), 'variant ' + i));
  });
  test('inflateRaw stops with an error on truncated data', () => {
    const d = zlib.deflateRawSync(Buffer.from('some text that compresses '.repeat(50)));
    assert.throws(() => ITW.inflateRaw(new Uint8Array(d.subarray(0, 10))), /ended early|Bad compressed/);
  });
  test('reads a deflated zip written by Python, including a streamed one with data descriptors', (t) => {
    const py = 'import zipfile,io,sys,base64\n' +
      'class U(io.RawIOBase):\n def __init__(s): s.b=bytearray()\n def writable(s): return True\n def write(s,d): s.b+=d; return len(d)\n' +
      'b=io.BytesIO()\nwith zipfile.ZipFile(b,"w",zipfile.ZIP_DEFLATED,compresslevel=9) as z:\n z.comment=b"a comment"\n' +
      ' z.writestr("hello.txt","Hello, world! "*50)\n z.writestr("folder/caf\\u00e9.txt",("Caf\\u00e9 "+"".join(chr(65+(i*7919)%26) for i in range(5000))).encode())\n' +
      ' z.writestr("empty.txt","")\n z.writestr("stored.txt","stored data",compress_type=zipfile.ZIP_STORED)\n' +
      'u=U()\nwith zipfile.ZipFile(u,"w",zipfile.ZIP_DEFLATED) as z:\n z.writestr("s.txt","streamed "*40)\n' +
      'sys.stdout.write(base64.b64encode(b.getvalue()).decode()+" "+base64.b64encode(bytes(u.b)).decode())\n';
    let out;
    try { out = execFileSync('python3', ['-I', '-c', py]).toString().split(' '); } catch (e) { t.skip('python3 is not available'); return; }
    const z = ITW.readZip(new Uint8Array(Buffer.from(out[0], 'base64')));
    assert.deepEqual(z.names, ['hello.txt', 'folder/caf\u00e9.txt', 'empty.txt', 'stored.txt']);
    assert.equal(Buffer.from(z.read('hello.txt')).toString(), 'Hello, world! '.repeat(50));
    const cafe = Buffer.from(z.read('folder/caf\u00e9.txt')).toString();
    assert.equal(cafe.length, 5005);
    assert.ok(cafe.startsWith('Caf\u00e9 A'));
    assert.equal(z.read('empty.txt').length, 0);
    assert.equal(Buffer.from(z.read('stored.txt')).toString(), 'stored data');
    const s = ITW.readZip(new Uint8Array(Buffer.from(out[1], 'base64')));
    assert.equal(Buffer.from(s.read('s.txt')).toString(), 'streamed '.repeat(40));
  });
  test('readZip and docxText refuse files that are not zips or have no document', () => {
    assert.throws(() => ITW.readZip(new Uint8Array([1, 2, 3])), /does not look like a zip/);
    assert.throws(() => ITW.docxText(ITW.makeZip([{ name: 'x.xml', data: 'x' }])), /No document text/);
  });
  test('docxText keeps paragraphs, tabs, line breaks and entities', () => {
    const zip = ITW.makeZip([{ name: 'word/document.xml', data: '<w:document><w:body><w:p><w:r><w:t>A &amp; B &lt;c&gt; &#8217;</w:t></w:r></w:p><w:p/>' +
      '<w:p><w:pPr><w:pStyle w:val="x"/></w:pPr><w:r><w:t xml:space="preserve">One</w:t><w:tab/><w:t>Two</w:t><w:br/><w:t>Three</w:t></w:r></w:p></w:body></w:document>' }]);
    assert.equal(ITW.docxText(zip), 'A & B <c> \u2019\n\nOne\tTwo\nThree');
  });
  test('docxText decodes hexadecimal and astral character references, and leaves impossible ones alone', () => {
    const zip = ITW.makeZip([{ name: 'word/document.xml', data: '<w:p><w:r><w:t>it&#x2019;s &#128512; &#X1F600; &#9999999;</w:t></w:r></w:p>' }]);
    assert.equal(ITW.docxText(zip), 'it\u2019s \u{1F600} \u{1F600} &#9999999;');
  });
  test('buildDocx writes a readable zip whose document holds the headings, escaped', () => {
    const bytes = ITW.buildDocx([{ t: 'title', text: 'Study & <draft>' }, { t: 'h1', text: 'Heading One' }, { t: 'h2', text: 'Heading Two' }, { t: 'p', text: 'Para' },
      { t: 'quote', text: 'Q', cite: 'P01' }, { t: 'bullet', label: 'L', text: 'B' }, { t: 'note', text: 'N' }, { t: 'table', head: ['a', 'b'], rows: [['1', '2']] }], 'Doc');
    const z = ITW.readZip(bytes);
    ['[Content_Types].xml', '_rels/.rels', 'word/document.xml', 'word/_rels/document.xml.rels', 'word/styles.xml', 'docProps/core.xml'].forEach((n) => assert.ok(z.names.includes(n), n));
    const xml = Buffer.from(z.read('word/document.xml')).toString();
    assert.match(xml, /<w:pStyle w:val="Heading1"\/><\/w:pPr><w:r><w:t xml:space="preserve">Heading One</);
    assert.match(xml, /Study &amp; &lt;draft&gt;/);
    assert.equal(ITW.docxText(bytes), 'Study & <draft>\nHeading One\nHeading Two\nPara\n\u201cQ\u201d (P01)\n\u2022 L B\nN\na\nb\n1\n2\n');
  });
});

describe('saving and opening projects', () => {
  const p = sampleProject();
  test('toJson then fromJson gives the same study', () => {
    ITW.redact(p, 'Priya said'); // fills the cached pattern, which must not be saved
    ITW.locateQuote(p, 'Measure first, definitely.', p.transcripts[0].id);
    const json = ITW.toJson(p);
    assert.ok(!/"_tok"|"_re"/.test(json));
    const o = JSON.parse(json);
    assert.equal(o.app, 'in-their-words');
    assert.equal(o.version, ITW.VERSION);
    assert.match(o.saved, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$/);
    const q = ITW.fromJson(json);
    assert.equal(q.transcripts.length, 8);
    assert.equal(q.segments.length, p.segments.length);
    assert.deepEqual(q.codebook, p.codebook);
    assert.equal(q.second.items.length, p.second.items.length);
    assert.equal(ITW.segmentsCsv(q), ITW.segmentsCsv(p));
    assert.equal(ITW.findingsMarkdown(q), ITW.findingsMarkdown(p));
  });
  test('rejects JSON that is not a project, or from a newer version', () => {
    assert.throws(() => ITW.fromJson('not json'), /not valid JSON/);
    assert.throws(() => ITW.fromJson('{"app":"other"}'), /not saved by In their words/);
    assert.throws(() => ITW.fromJson('null'), /not saved by In their words/);
    assert.throws(() => ITW.fromJson('[]'), /not saved by In their words/);
    assert.throws(() => ITW.fromJson('{"app":"in-their-words","version":' + (ITW.VERSION + 1) + '}'), /newer version/);
    assert.equal(ITW.fromJson('\ufeff{"app":"in-their-words","version":1,"name":"Old"}').name, 'Old');
  });
  test('drops segments that point at missing transcripts, missing codes or sentences out of range', () => {
    const o = JSON.parse(ITW.toJson(p));
    const tid = o.transcripts[0].id, code = o.codebook.codes[0].id, n = o.transcripts[0].sentences.length;
    o.segments = [{ tid: 'gone', from: 0, to: 0, code }, { tid, from: 0, to: 0, code: 'c-gone' }, { tid, from: 5, to: 4, code },
      { tid, from: 0, to: n, code }, { tid, from: -1, to: 0, code }, { tid, from: 1, to: 2, code, memo: 'kept' }];
    const q = ITW.fromJson(JSON.stringify(o));
    assert.deepEqual(q.segments.map((s) => [s.from, s.to, s.memo]), [[1, 2, 'kept']]);
  });
  test('fills in fields that older files lack', () => {
    const o = JSON.parse(ITW.toJson(p));
    delete o.transcripts[0].attrs; delete o.transcripts[0].noise; delete o.codebook.codes[0].keywords; delete o.settings.base;
    const q = ITW.fromJson(JSON.stringify(o));
    assert.deepEqual(q.transcripts[0].attrs, {});
    assert.deepEqual(q.transcripts[0].noise, { inaudible: 0, crosstalk: 0, lines: 0 });
    assert.deepEqual(q.codebook.codes[0].keywords, []);
    assert.equal(q.settings.base, 4);
  });
});
