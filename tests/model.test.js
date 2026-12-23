// Tests of the merge model, run on the MODEL block taken out of the app
// itself so they check the file people open.   node --test tests/model.test.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const Module = require('module');

const ROOT = path.join(__dirname, '..');
const page = fs.readFileSync(path.join(ROOT, 'app', 'index.html'), 'utf8');
const holder = new Module('model');
holder._compile(page.slice(page.indexOf('/* MODEL START */'), page.indexOf('/* MODEL END */')), 'model.js');
const M = holder.exports;
const sample = (p) => new Uint8Array(fs.readFileSync(path.join(ROOT, 'samples', p)));

const W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"';
function docx(body, extra) {
  return M.writeZip([
    { name: '[Content_Types].xml', data: '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>' },
    { name: '_rels/.rels', data: '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>' },
    { name: 'word/document.xml', data: `<?xml version="1.0"?><w:document ${W}><w:body>${body}<w:sectPr/></w:body></w:document>` },
  ].concat(extra || []));
}
const p = (...runs) => `<w:p>${runs.map((r) => (r.startsWith('<') ? r : `<w:r><w:t xml:space="preserve">${r}</w:t></w:r>`)).join('')}</w:p>`;
const field = (instr, shown) => `<w:r><w:fldChar w:fldCharType="begin"/></w:r>${instr.map((i) => (i.startsWith('<') ? i : `<w:r><w:instrText>${i.replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;')}</w:instrText></w:r>`)).join('')}<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>${shown || '«x»'}</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r>`;

function run(csv, tpl, settings, overrides) {
  const list = M.loadList('list.csv', csv);
  const templates = [].concat(tpl).map((t, i) => Object.assign(t, { id: 't' + i }));
  const r = M.makeRun(list, templates, Object.assign({ date: '2026-12-07' }, settings), overrides);
  return { r, plan: M.planRun(r), list, templates };
}
function letters(csv, body, settings) {
  const x = run(csv, M.readDocxTemplate('l.docx', docx(body)), settings);
  return x.plan.people.filter((e) => e.included).map((e) => M.docxParagraphs(M.docxForEntry(x.r, x.plan, x.templates[0], e).bytes));
}
function emails(csv, text, settings) {
  const x = run(csv, M.readEmailTemplate('e.txt', text), settings);
  return x.plan.people.filter((e) => e.included).map((e) => M.emailFor(x.r, x.plan, e));
}

test('deflate and inflate agree with zlib', () => {
  for (const n of [0, 1, 2, 3, 100, 70000]) {
    const data = Uint8Array.from({ length: n }, (x, i) => (i * i >> 3) % 251 & (i % 7 ? 255 : 15));
    assert.deepEqual(new Uint8Array(zlib.inflateRawSync(M.deflateRaw(data))), data);
    for (const level of [0, 1, 9]) assert.deepEqual(M.inflateRaw(new Uint8Array(zlib.deflateRawSync(data, { level }))), data);
  }
});

test('reads lists however they were saved', () => {
  const utf16 = Buffer.concat([Buffer.from([0xFF, 0xFE]), Buffer.from('Name\tEmail\r\nZoë\tz@x.example\r\n', 'utf16le')]);
  assert.equal(M.loadList('u.txt', new Uint8Array(utf16)).records[0].values.Name, 'Zoë');
  const latin = Buffer.from('Name;Gift\r\nRen\xE9e;\xA3250\r\n', 'latin1');
  const l = M.loadList('w.csv', new Uint8Array(latin));
  assert.equal(l.records[0].values.Name, 'Renée');
  assert.equal(l.records[0].values.Gift, '£250');
  const quoted = M.loadList('q.csv', '"Name","Note"\n"Lee, Sam","said ""hi""\nand left"\n');
  assert.deepEqual(quoted.records[0].values, { Name: 'Lee, Sam', Note: 'said "hi"\nand left' });
});

test('finds the headings under title rows and drops the totals row', () => {
  const l = M.loadList('x.xlsx', sample('awkward/case-cup-results-with-title-rows.xlsx'));
  assert.equal(l.headerRow, 4);
  assert.equal(l.records.length, 42);
  assert.match(l.records[1].values.Timestamp, /^2026-11-03 \d\d:\d\d$/);
});

test('headings that repeat keep every column', () => {
  assert.deepEqual(M.loadList('d.csv', 'Email,Email,Email (2)\na@b.cz,2,3').columns.map((c) => c.name), ['Email', 'Email (2)', 'Email (2) (2)']);
});

test('names are tidied without spoiling the ones typed properly', () => {
  for (const [from, to] of [['MARCUS ADEYEMI', 'Marcus Adeyemi'], ['callum mcallister', 'Callum McAllister'], ["SIOBHÁN O'NEILL", "Siobhán O'Neill"], ['J.R. SMITH', 'J.R. Smith'], ['jean-luc van der berg', 'Jean-Luc van der Berg']]) assert.equal(M.titleCaseName(from), to);
  const { r } = run('Full name\nRhys ap Gwilym\nDJ Okafor\n', []);
  assert.deepEqual(r.tidy.changes, []);
});

test('test entries and double sign-ups are held back, the later answer kept', () => {
  const { plan } = run('Timestamp,Name,Email,Team\n01/11/2026 09:00,Test Test,test@x.example,x\n03/11/2026 10:00,Jo Bird,jo@x.example,A\n02/11/2026 10:00,Jo Bird,JO@x.example,B\n', []);
  assert.deepEqual(plan.people.map((e) => e.held), ['test', null, 'duplicate']);
});

test('people without Latin letters or without names are not mistaken for each other', () => {
  assert.equal(run('Name\n王小明\n李雷\nИван Петров\n', []).plan.counts.included, 3);
  assert.equal(run('Ref,Amount\n1001,5\n1002,5\n1003,5\n', []).plan.counts.included, 3);
});

test('a first name is worked out from a full name, never from an email address', () => {
  assert.equal(emails('Name,Email\nDr Hamid Karimi,h@x.example', 'Subject: x\n\n{{First name}} {{Last name}}')[0].text.trim(), 'Hamid Karimi');
  assert.equal(emails('Player,Email\nJo Bird,j@x.example', 'Subject: x\n\n{{First name}}')[0].text.trim(), 'Jo');
  const { plan } = run('Email,Team\nj@x.example,A', M.readEmailTemplate('e.txt', 'Subject: x\n\nHi {{First name}}'));
  assert.equal(plan.issues[0].code, 'unmatched');
});

test('dates and numbers take the format asked for', () => {
  const f = (v, pic) => M.formatValue(v, pic, {});
  assert.equal(f('03/02/2026', 'd MMMM yyyy'), '3 February 2026');
  assert.equal(f('03/02/2026', 'DDDD D MMMM'), 'Tuesday 3 February');
  assert.equal(f('£1,234.5', '£#,##0.00'), '£1,234.50');
  assert.equal(f('7', '000'), '007');
  assert.equal(f('1.234,50', '#,##0.00'), '1,234.50');
  assert.equal(f('not a date', 'd MMMM'), 'not a date');
  assert.equal(M.parseDate('31/02/2026'), null);
});

test('typed placeholders are found however Word split them', () => {
  const [one] = letters('Full name,Team\nJo Bird,Blue', p('Dear ', '{{Fir', 'st na', 'me}}', ', of «Te', 'am».'));
  assert.equal(one[0], 'Dear Jo, of Blue.');
});

test('square brackets only count when they name a column', () => {
  const x = run('Name,Company\nJo Bird,Acme', M.readDocxTemplate('l.docx', docx(p('[Company] and [the Landlord]'))));
  assert.equal(M.docxParagraphs(M.docxForEntry(x.r, x.plan, x.templates[0], x.plan.people[0]).bytes)[0], 'Acme and [the Landlord]');
});

test("Word's own merge fields, switches and IF are followed", () => {
  const body = p(field([' MERGEFIELD First_name \\* Upper '])) + p(field([' MERGEFIELD Paid \\# "£#,##0.00" ']))
    + p(field([' IF ', field([' MERGEFIELD Paid ']), ' >= "100" "Gold" "Silver" ']));
  assert.deepEqual(letters('First name,Paid\nJo,1200\nAl,8', body), [['JO', '£1,200.00', 'Gold'], ['AL', '£8.00', 'Silver']]);
});

test('page numbers and other fields that are not about the list are left alone', () => {
  const x = run('Name\nJo Bird', M.readDocxTemplate('l.docx', docx(p('Page ', field([' PAGE '], '1')))));
  assert.match(M.mergeDocxParts(x.templates[0], M.entryContext(x.r, x.plan, x.plan.people[0]))['word/document.xml'], /PAGE/);
});

test('a line whose fields are all blank is left out, and values are escaped', () => {
  assert.deepEqual(letters('Name,Address 1,Address 2\nA & B <x>,1 High St,', p('{{Name}}') + p('{{Address 1}}') + p('{{Address 2}}') + p('End')), [['A & B <x>', '1 High St', 'End']]);
});

test("the wizard's address block, greeting and data source", () => {
  const list = M.loadList('s.csv', sample('awkward/sponsors-semicolons-windows-1252.csv'));
  const t = M.readDocxTemplate('w.docx', sample('awkward/sponsor-thank-you-from-word-wizard.docx'));
  t.id = 'w';
  const r = M.makeRun(list, [t], { date: '2026-12-01' });
  const plan = M.planRun(r);
  const text = M.docxParagraphs(M.docxForEntry(r, plan, t, plan.people[0]).bytes).join('\n');
  assert.match(text, /Ms Joanna Pike\nHarrow & Pike Advisory\n14 Quayside\nUnit 3\nFernhill\nEast Sussex\nFN1 4QA\n/);
  assert.match(text, /Dear Ms Pike,/);
  assert.match(M.docxParagraphs(M.docxForEntry(r, plan, t, plan.people[6]).bytes).join('\n'), /Dear Sir or Madam,/);
  assert.doesNotMatch(M.mergeDocxParts(t, M.entryContext(r, plan, plan.people[0]))['word/settings.xml'], /mailMerge/);
  // one sponsor has no organisation, which the letter's wording needs
  assert.ok(plan.people[5].issues.some((i) => i.code === 'blank' && i.field === 'Organisation'));
});

test('label sheets move to the next person cell by cell', () => {
  const list = M.loadList('s.csv', sample('awkward/sponsors-semicolons-windows-1252.csv'));
  const t = M.readDocxTemplate('l.docx', sample('awkward/envelope-labels-14-per-sheet.docx'));
  t.id = 'l';
  const r = M.makeRun(list, [t]);
  const out = M.combinedDocx(r, M.planRun(r), t);
  assert.deepEqual([out.sheets, out.perSheet], [1, 14]);
  const text = M.docxParagraphs(out.bytes).join('\n');
  assert.ok(text.indexOf('Joanna Pike') < text.indexOf('Étienne Rousseau'));
});

test('the combined letter gives everyone their own header', () => {
  const list = M.loadList('s.csv', sample('winter-case-cup-signups.csv'));
  const t = M.readDocxTemplate('r.docx', sample('results-letter.docx'));
  t.id = 'r';
  const r = M.makeRun(list, [t]);
  const zip = M.readZip(M.combinedDocx(r, M.planRun(r), t).bytes);
  const headers = zip.entries.filter((e) => /header1-\d+\.xml$/.test(e.name));
  assert.equal(headers.length, 40);
  assert.match(M.partText(M.fromUtf8(headers[0].data)).join(''), /team Ledger Lines/);
});

test('one letter for several rows, with a repeated line and a total', () => {
  const csv = 'Player,Item,Amount\nJo Bird,Kit,£18.50\nAl Fox,Kit,£18.50\nJo Bird,Tour,£120\n';
  assert.equal(emails(csv, 'Subject: x\n\n- {{each}} {{Item}} {{Amount}}\n{{Count}}: {{Total Amount}}', { groupBy: 'Player' })[0].text.trim(), '- Kit £18.50\n- Tour £120\n2: £138.50');
  const [one] = letters(csv, `<w:tbl><w:tr><w:tc>${p('{{each}} {{Item}}')}</w:tc><w:tc>${p('{{Amount}}')}</w:tc></w:tr></w:tbl>`, { groupBy: 'Player' });
  assert.deepEqual(one, ['Kit', '£18.50', 'Tour', '£120']);
});

test('slides are filled, one set for each person', () => {
  const list = M.loadList('s.csv', sample('winter-case-cup-signups.csv'));
  const t = M.readPptxTemplate('b.pptx', sample('more/name-badge.pptx'));
  t.id = 'b';
  const r = M.makeRun(list, [t]);
  const plan = M.planRun(r);
  const text = M.pptxParagraphs(M.combinedDocx(r, plan, t).bytes);
  assert.equal(text.filter((x) => x === 'Winter Case Cup 2026').length, 40);
  assert.ok(text.includes('Tereza Dvořáková'));
  assert.deepEqual(M.leftovers(text), []);
});

test('emails: fallback wording, no header injection, escaped HTML', () => {
  assert.equal(emails('Name,Nick,Email\nJo Bird,,j@x.example', 'Subject: x\n\nHi {{Nick|friend}}')[0].text.trim(), 'Hi friend');
  const m = emails('Name,Email,T\n"Jo\nBcc: evil@x.example",j@x.example,"a\nb"', 'Subject: {{T}}\n\nHi')[0];
  assert.equal(m.subject, 'a b');
  assert.doesNotMatch(M.buildEml(m, []), /^Bcc:/m);
  const x = run('Name,Email\nA & <b>,j@x.example', M.readEmailTemplate('e.html', '<html><title>T</title><body><p>{{Name}}</p></body></html>'));
  assert.equal(M.emailFor(x.r, x.plan, x.plan.people[0]).html, '<p>A &amp; &lt;b&gt;</p>');
});

test('text shrinks to fit its box, then says so', () => {
  const metrics = M.fontMetrics(new Uint8Array(fs.readFileSync(path.join(ROOT, 'fonts', 'Archivo-Bold.ttf'))));
  const box = { x: 0, y: 0, w: 200, h: 30, size: 24, minSize: 12 };
  assert.equal(M.layoutText('Jo', box, metrics).size, 24);
  const long = M.layoutText('Anastasia Konstantinopoulou', box, metrics);
  assert.ok(long.shrunk && long.fits && long.size < 24);
  assert.equal(M.layoutText('Anastasia Konstantinopoulou-Whitfield of Lower Wenham', box, metrics).fits, false);
  assert.deepEqual(M.layoutText('Dvořák', box, M.helveticaMetrics(false)).missing, ['ř']);
});

test('files are matched to people by name or number, never guessed', () => {
  const { r, plan } = run('Name,Ref\nJo Bird,INV-1001\nJo Birdsall,INV-1002\n', []);
  const m = M.matchFiles(['Jo Bird.pdf', 'INV-1002.pdf', 'poster.png'], plan, r);
  assert.equal(m.byPerson[0][0].file, 'Jo Bird.pdf');
  assert.equal(m.byPerson[1][0].file, 'INV-1002.pdf');
  assert.deepEqual(m.unmatched.map((u) => u.file), ['poster.png']);
});

test('a merge log from last time leaves out the people already done', () => {
  const first = run('Name,Email\nJo Bird,j@x.example\n', []);
  const skip = M.readLog('log.csv', M.utf8(M.mergeLogCsv(first.plan)));
  assert.deepEqual(run('Name,Email\nJo Bird,j@x.example\nAl Fox,a@x.example\n', [], { skip }).plan.people.map((e) => e.included), [false, true]);
});

test('file names are safe and never clash', () => {
  const { plan } = run('Name,Email\nSam Lee,a@x.example\nSam Lee,b@x.example\nAna/Ben: Cox?,c@x.example\n', M.readDocxTemplate('letter.docx', docx(p('{{Name}}'))));
  assert.deepEqual(plan.people.map((e) => e.files[0].name), ['Sam Lee - letter.docx', 'Sam Lee - letter 2.docx', 'Ana Ben Cox - letter.docx']);
});

test('files it cannot use are explained in plain words', () => {
  assert.throws(() => M.readListFile('old.xls', Uint8Array.from([0xD0, 0xCF, 0x11, 0xE0, 0, 0, 0, 0])), /older Excel workbook/);
  assert.throws(() => M.readListFile('empty.csv', new Uint8Array(0)), /is empty/);
  assert.throws(() => M.readDocxTemplate('junk.docx', Uint8Array.from([1, 2, 3])), (e) => e.user);
  const cut = M.readDocxTemplate('cut.docx', sample('awkward/results-letter-cut-short.docx'));
  assert.match(cut.notes[0], /cut short or damaged.*header and footer were lost/);
});

test('a saved project opens the same again', () => {
  const state = { listFile: { name: 'l.csv', bytes: M.utf8('Name\nJo') }, templates: [{ kind: 'pdf', name: 'c.pdf', bytes: Uint8Array.from([1, 2]), boxes: [{ text: '{{Name}}' }] }], overrides: { x: { fixed: 'y' } }, edits: { 2: { Name: 'Al' } }, saved: 'now' };
  const back = M.readProject(M.projectJson(state));
  assert.equal(back.listFile.name, 'l.csv');
  assert.deepEqual(Array.from(back.templates[0].bytes), [1, 2]);
  assert.deepEqual(back.edits, { 2: { Name: 'Al' } });
  assert.throws(() => M.readProject('{}'), /not a project file/);
});

test('5,000 people are planned quickly', () => {
  const rows = Array.from({ length: 5000 }, (x, i) => `Person ${String.fromCharCode(65 + i % 26)}${'abcdefghij'[i % 10]} Number${i},p${i}@x.example,${i}`);
  const start = Date.now();
  const { plan } = run('Name,Email,Score\n' + rows.join('\n'), M.readEmailTemplate('e.txt', 'Subject: {{Score}}\n\nHi {{First name}}'));
  assert.equal(plan.counts.included, 5000);
  assert.ok(Date.now() - start < 4000);
});

test('people who are easily confused stay themselves', () => {
  // a parent's address on two children, and two people who typed "none"
  assert.equal(run('Name,Email\nAmy Fox,mum@x.example\nBen Fox,mum@x.example\nJo Ash,none\nAl Ash,none\n', []).plan.counts.included, 4);
  // but the same person with and without an address is one
  assert.equal(run('Name,Email\nAmy Fox,\nAmy Fox,amy@x.example\n', []).plan.counts.included, 1);
  // the buyer is not the attendee
  const { r } = run('Buyer Email,Attendee First Name,Attendee Surname,Attendee Email\npat@x.example,Ada,Orr,ada@x.example\npat@x.example,Eve,Orr,\n', []);
  assert.equal(r.tidy.roles.email, 'Attendee Email');
  assert.deepEqual(r.tidy.people.map((e) => e.label), ['Ada Orr', 'Eve Orr']);
  // a yes or no question is not an address
  assert.equal(run('Name,OK to email you?,Email address\nA B,Yes,a@x.example\nC D,Yes,c@x.example\n', []).plan.counts.included, 2);
});

test('a file for somebody else is never sent to a near namesake', () => {
  const { r, plan } = run('Name,Email\nIan Hall,ian.hall@x.example\nSarah Brown,sarah@x.example\nAnn Lee,al@x.example\nAnn Lee Smith,als@x.example\n', []);
  const m = M.matchFiles(['Brian Halliday.pdf', 'Invoice Sarah Jones.pdf', 'Ann Lee Smith.pdf', 'Ann Lee and Ian Hall.pdf'], plan, r);
  assert.deepEqual(Object.keys(m.byPerson).map((id) => [plan.people[id].person.label, m.byPerson[id][0].file]), [['Ann Lee Smith', 'Ann Lee Smith.pdf']]);
  assert.equal(m.unmatched.length, 3);
});

test('a third run still knows who the first one covered', () => {
  const one = 'Name,Email\nJo Bird,j@x.example\n', two = one + 'Al Fox,a@x.example\n', three = two + 'Mo Ray,m@x.example\n';
  const log1 = M.readLog('log1.csv', M.utf8(M.mergeLogCsv(run(one, []).plan)));
  const log2 = M.readLog('log2.csv', M.utf8(M.mergeLogCsv(run(two, [], { skip: log1 }).plan)));
  assert.deepEqual(run(three, [], { skip: log2 }).plan.people.filter((e) => e.included).map((e) => e.person.label), ['Mo Ray']);
});

test('small decimals, percentages and US dates are read as they were meant', () => {
  assert.equal(M.parseNumber('8.125'), 8.125);
  assert.equal(M.parseNumber('1.234.567,50'), 1234567.5);
  assert.equal(M.formatValue('87.5%', '0.0%', {}), '87.5%');
  assert.equal(M.formatValue('85%', '0', {}), '85%');
  assert.equal(emails('Name,Date of birth\nA B,12/05/2026\nC D,12/25/2026', 'Subject: x\n\n{{Date of birth:d MMMM}}')[0].text.trim(), '5 December');
});

test('filtering happens before rows are put together', () => {
  const out = emails('Player,Paid,Amount\nJo Bird,Yes,£5\nJo Bird,No,£20\nSam Lee,No,£10\nSam Lee,Yes,£25', 'Subject: x\n\n{{Total Amount}}', { groupBy: 'Player', filter: { column: 'Paid', values: ['No'] } });
  assert.deepEqual(out.map((m) => m.text.trim()), ['£20.00', '£10.00']);
});

test('a list without headings loses nobody', () => {
  const { plan, list } = run('Ann Lee,ann@x.example\nBob Ray,bob@x.example\n', []);
  assert.deepEqual(plan.people.map((e) => e.person.label), ['Ann Lee', 'Bob Ray']);
  assert.match(list.notes[0], /no row of headings/);
});

test('deleted words and odd characters do not reach the letter', () => {
  const body = p('Hi {{Name}}', '<w:del w:author="Reviewer"><w:r><w:delText>rude words</w:delText></w:r></w:del>');
  const x = run('Name\n"A\u000bB C"', M.readDocxTemplate('l.docx', docx(body)));
  const xml = M.mergeDocxParts(x.templates[0], M.entryContext(x.r, x.plan, x.plan.people[0]))['word/document.xml'];
  assert.doesNotMatch(xml, /rude|Reviewer|\u000b/);
});

test('a field Word spreads over two paragraphs is pointed out', () => {
  const body = '<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText> IF 1 = 1 "a</w:instrText></w:r></w:p><w:p><w:r><w:instrText>b" "" </w:instrText></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>';
  const x = run('Name\nJo Bird', M.readDocxTemplate('l.docx', docx(body)));
  assert.ok(x.plan.issues.some((i) => i.code === 'template-warning'));
});
