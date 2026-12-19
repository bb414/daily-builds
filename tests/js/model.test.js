// Tests for the browser app's model, run with: node --test tests/js/*.test.js
const test = require('node:test');
const assert = require('node:assert/strict');
const NU = require('./load-model');
const { item } = NU;

const kindsAll = NU.kindsForPurpose('anonymise');
const find = (text, kinds, words) => NU.findAll(text, { kinds: kinds || kindsAll, words: words || [] }).map(f => f.kind + ':' + f.text);

test('check-digit formulas', () => {
  assert.equal(NU.luhnValid('4000 0012 3456 7899'), true);
  assert.equal(NU.luhnValid('4000 0012 3456 7898'), false);
  assert.equal(NU.ibanValid('GB11 FENM 5241 0831 9266 04'), true);
  assert.equal(NU.ibanValid('GB12 FENM 5241 0831 9266 04'), false);
  assert.equal(NU.ibanValid('DE89 3704 0044 0532 0130 00'), true);
  assert.equal(NU.nhsValid('943 476 5919'), true);
  assert.equal(NU.nhsValid('943 476 5918'), false);
  assert.equal(NU.niValid('PX 52 71 06 A'), true);
  assert.equal(NU.niValid('QQ 12 34 56 C'), false, 'QQ is the example prefix and never issued');
  assert.equal(NU.niValid('GB 12 34 56 A'), false);
  assert.equal(NU.niValid('AB 12 34 56 E'), false);
});

test('bank details are found only with their context', () => {
  const t = 'Sort code: 52-41-08\nAccount number: 31926604\nStatement date 12-03-26';
  assert.deepEqual(find(t, NU.kindsForPurpose('landlord')), ['sortcode:52-41-08', 'account:31926604']);
  assert.deepEqual(find('Paid 52-41-08 on Tuesday', { sortcode: true }), [], 'six digits alone are not a sort code');
  assert.deepEqual(find('sort code 524108 account 31926604', { sortcode: true, account: true }), ['sortcode:524108', 'account:31926604']);
  assert.deepEqual(find('Invoice 31926604', { account: true }), [], 'eight digits without a label are left alone');
  assert.deepEqual(find('current account 31926604, sort code', { account: true }), ['account:31926604'], 'a comma after the number');
  assert.deepEqual(find('account 31926604,90', { account: true }), [], 'not a number with a decimal comma');
});

test('cards, IBANs and National Insurance numbers', () => {
  assert.deepEqual(find('Card 4000 0012 3456 7899 expires 09/28', { card: true }), ['card:4000 0012 3456 7899']);
  assert.deepEqual(find('Ref 4000 0012 3456 7898', { card: true }), [], 'fails the card check');
  assert.deepEqual(find('Debit card ending 7899 used', { cardend: true }), ['cardend:7899']);
  assert.deepEqual(find('**** **** **** 1234', { cardend: true }), ['cardend:**** **** **** 1234']);
  assert.deepEqual(find('IBAN: GB11 FENM 5241 0831 9266 04 BIC', { iban: true }), ['iban:GB11 FENM 5241 0831 9266 04']);
  assert.deepEqual(find('NI number PX 52 71 06 A thanks', { ni: true }), ['ni:PX 52 71 06 A']);
  assert.deepEqual(find('NI number PX527106A', { ni: true }), ['ni:PX527106A']);
});

test('contact details, postcodes and dates of birth', () => {
  assert.deepEqual(find('Call 07700 900461 or 01632 960 418', { phone: true }), ['phone:07700 900461', 'phone:01632 960 418']);
  assert.deepEqual(find('Call +44 (0)7700 900461 now', { phone: true }), ['phone:+44 (0)7700 900461']);
  assert.deepEqual(find('Ring +33 1 23 45 67 89', { phone: true }), ['phone:+33 1 23 45 67 89']);
  assert.deepEqual(find('Paid 1,912.37 on 2026', { phone: true }), []);
  assert.deepEqual(find('Email help@fenmoor.example today', { email: true }), ['email:help@fenmoor.example']);
  assert.deepEqual(find('Hove BN3 9ZX', { postcode: true }), ['postcode:BN3 9ZX']);
  assert.deepEqual(find('date of birth 14/07/2003', { dob: true }), ['dob:14/07/2003']);
  assert.deepEqual(find('DOB: 3 March 1999', { dob: true }), ['dob:3 March 1999']);
  assert.deepEqual(find('NHS number 943 476 5919', { nhs: true }), ['nhs:943 476 5919']);
  assert.deepEqual(find('Order 943 476 5919', { nhs: true }), [], 'NHS numbers need the label');
});

test('labelled references and names', () => {
  assert.deepEqual(find('Employee number: CL-0417', { ref: true }), ['ref:CL-0417']);
  assert.deepEqual(find('Policy no. AB123456X', { ref: true }), ['ref:AB123456X']);
  assert.deepEqual(find('Customer reference: none', { ref: true }), [], 'a reference needs a digit');
  assert.deepEqual(find('Ms Mira Okafor   Account 31926604', { name: true }), ['name:Ms Mira Okafor']);
  assert.deepEqual(find('Dear Harriet Lowe,', { name: true }), ['name:Harriet Lowe']);
  assert.deepEqual(find('Dear Sir or Madam', { name: true }), []);
  assert.deepEqual(find('Employee: Mira Okafor', { name: true }), ['name:Mira Okafor']);
});

test('addresses above a postcode, in plain text', () => {
  const t = 'Ms Mira Okafor\nFlat 3\n27 Larch Row\nHove\nBN3 9ZX\n\nDear Mira';
  assert.deepEqual(find(t, { address: true }), ['address:Flat 3', 'address:27 Larch Row', 'address:Hove', 'address:BN3 9ZX']);
  assert.deepEqual(find('She lives at 14 Larch Row, Hove BN3 9ZX now', { address: true }), ['address:14 Larch Row, Hove BN3 9ZX']);
});

test('addresses on a laid-out page, even beside another column', () => {
  const items = [
    item('Ms Mira Okafor', 40, 760), item('Statement period', 340, 760),
    item('Flat 3', 40, 746), item('1 March 2026 to 31 March 2026', 340, 748),
    item('27 Larch Row', 40, 733), item('Sort code: 52-41-08', 340, 728),
    item('Hove', 40, 720), item('Account number: 31926604', 340, 715),
    item('BN3 9ZX', 40, 707)
  ];
  const page = NU.buildPageText(items);
  const got = NU.findAll(page.text, { kinds: { address: true }, page }).map(f => f.text);
  assert.deepEqual(got, ['Flat 3', '27 Larch Row', 'Hove', 'BN3 9ZX']);
});

test('your own words, including other ways of writing a name', () => {
  const t = 'Transfer to A Okafor. Okafor, Ada signed. ADA OKAFOR. Mira Okafor stays.';
  assert.deepEqual(find(t, { word: true }, ['Ada Okafor']), ['word:A Okafor', 'word:Okafor, Ada', 'word:ADA OKAFOR']);
  assert.deepEqual(find('Contact Ada\nOkafor', { word: true }, ['Ada Okafor']), ['word:Ada\nOkafor'], 'across a line break');
});

test('never-take-out list and overlapping finds', () => {
  const kinds = { email: true, word: true };
  const res = NU.findAll('Write to help@fenmoor.example', { kinds, keep: ['help@fenmoor.example'] });
  assert.equal(res.length, 0);
  const both = NU.findAll('Account number: 31926604', { kinds: { account: true, word: true }, words: ['31926604'] });
  assert.equal(both.length, 1, 'one find for one stretch of text');
});

test('purposes keep what the reader needs', () => {
  const k = NU.kindsForPurpose('landlord');
  assert.equal(k.name, false); assert.equal(k.address, false); assert.equal(k.account, true);
  const pub = NU.kindsForPurpose('public');
  assert.equal(pub.name, true); assert.equal(pub.address, true);
  assert.equal(NU.PURPOSE_BY_ID.landlord.statement, 'spending');
});

test('statement lines: money in and out from the running balance', () => {
  const t = [
    'Date Description Paid out Paid in Balance',
    '01 Mar Rent: Larch Row Properties 895.00 525.36',
    '03 Mar Transfer to A Okafor 400.00 125.36',
    '   ref 2026-03',
    '28 Mar Salary Copperleaf Studios Ltd 1,912.37 2,037.73',
    'Closing balance 2,037.73'
  ].join('\n');
  const { rows } = NU.findStatementRows(t);
  assert.equal(rows.length, 3);
  assert.deepEqual(rows.map(r => r.direction), ['?', 'out', 'in']);
  assert.equal(rows[1].description, 'Transfer to A Okafor');
  assert.equal(rows[1].extra[0].text, 'ref 2026-03', 'continuation line belongs to the row above');
  assert.equal(rows[2].amount, 1912.37);
  const hide = NU.statementRowsToHide(rows, 'spending', []);
  assert.deepEqual(hide.map(r => r.date), ['01 Mar', '03 Mar']);
  assert.deepEqual(NU.statementRowsToHide(rows, 'spending', ['rent']).map(r => r.date), ['03 Mar']);
  assert.equal(NU.statementRowsToHide(rows, 'none', []).length, 0);
});

test('statement columns read from the headings on the page', () => {
  const items = [
    item('Date', 40, 640), item('Description', 100, 640), item('Paid out', 350, 640, 10, 40), item('Paid in', 435, 640, 10, 35), item('Balance', 520, 640, 10, 35),
    item('01 Mar', 40, 620), item('Rent', 100, 620), item('895.00', 360, 620, 10, 30), item('525.36', 525, 620, 10, 30),
    item('15 Mar', 40, 605), item('Refund', 100, 605), item('46.20', 445, 605, 10, 25), item('571.56', 525, 605, 10, 30)
  ];
  const page = NU.buildPageText(items);
  const cf = NU.columnFinder(page);
  assert.equal(cf.columns.length, 3);
  const { rows } = NU.findStatementRows(page.text, cf);
  assert.deepEqual(rows.map(r => r.direction), ['out', 'in']);
  assert.deepEqual(rows.map(r => r.balance), [525.36, 571.56]);
});

test('page text: lines, spaces between items and character boxes', () => {
  const page = NU.buildPageText([item('World', 100, 700), item('Hello', 40, 700), item('Below', 40, 680)]);
  assert.equal(page.text, 'Hello   World\nBelow');
  assert.equal(page.boxes.length, page.text.length);
  assert.equal(page.boxes[5], null, 'added spaces have no box');
  const b = NU.boxesForRange(page, 0, 5, 0);
  assert.equal(b.length, 1);
  assert.ok(Math.abs(b[0][0] - 40) < 0.01 && Math.abs(b[0][2] - 65) < 0.5);
  const two = NU.boxesForRange(page, 0, page.text.length, 0);
  assert.equal(two.length, 2, 'one box per line');
});

test('pieces of text that touch or overlap get a space before a new word', () => {
  const it = (str, x, w) => ({ str, transform: [11, 0, 0, 11, x, 661], width: w, height: 11, fontName: 'f', hasEOL: false });
  assert.equal(NU.buildPageText([it('Membership number', 60, 92), it('HHS-2026-0193', 147.2, 80)]).text, 'Membership number HHS-2026-0193');
  assert.equal(NU.buildPageText([it('Mem', 40, 17), it('bership', 57, 40)]).text, 'Membership', 'a word split in two stays whole');
});

test('rotated and monospaced text', () => {
  const rot = { str: 'UP', transform: [0, 10, -10, 0, 50, 50], width: 12, height: 10, fontName: 'f', hasEOL: false };
  const page = NU.buildPageText([item('Flat', 40, 700), rot]);
  assert.ok(page.text.includes('UP'));
  const bx = page.boxes[page.text.indexOf('U')];
  assert.ok(bx[2] - bx[0] > bx[3] - bx[1], 'a letter turned on its side is wider than tall');
  const mono = NU.buildPageText([{ str: 'iiWW', transform: [10, 0, 0, 10, 0, 0], width: 24, height: 10, fontName: 'm', hasEOL: false }], { monoFonts: { m: true } });
  assert.ok(Math.abs((mono.boxes[0][2] - mono.boxes[0][0]) - (mono.boxes[3][2] - mono.boxes[3][0])) < 0.01);
});

test('covered characters and the words written back', () => {
  const page = NU.buildPageText([item('Account 31926604 ok', 40, 700, 10, 95)]);
  const s = page.text.indexOf('3'), e = s + 8;
  const rects = NU.boxesForRange(page, s, e);
  const covered = NU.charsCovered(page, rects);
  assert.equal(covered.filter((c, i) => c && page.text[i] !== ' ').length, 8);
  const runs = NU.keptRuns(page, covered);
  assert.deepEqual(runs.map(r => r.text), ['Account', 'ok']);
  const ink = new Array(page.text.length).fill(true);
  for (let i = 0; i < 7; i++) ink[i] = false;
  assert.deepEqual(NU.keptRuns(page, covered, ink).map(r => r.text), ['ok'], 'words nobody could see are not written back');
});

test('ink: covered, blank and visible', () => {
  assert.equal(NU.classifyInk(NU.inkStats(new Array(50).fill(0.02))), 'covered');
  assert.equal(NU.classifyInk(NU.inkStats(new Array(50).fill(0.5))), 'covered', 'a grey box hides too');
  assert.equal(NU.classifyInk(NU.inkStats(new Array(50).fill(1))), 'blank');
  const mixed = Array.from({ length: 50 }, (_, i) => (i % 4 === 0 ? 0.1 : 1));
  assert.equal(NU.classifyInk(NU.inkStats(mixed)), 'visible');
  assert.equal(NU.classifyInk(NU.inkStats([])), 'unknown');
});

test('ink findings group covered words and flag words off the page', () => {
  const page = NU.buildPageText([item('Sort code 52-41-08', 340, 728), item('Ghost', 700, 728)]);
  const words = NU.pageWords(page);
  const classes = words.map(w => (w.text === '52-41-08' ? 'covered' : 'visible'));
  const g = NU.inkFindings(page, words, classes, [0, 0, 595, 842]);
  assert.deepEqual(g.map(x => x.cls + ':' + x.text), ['covered:52-41-08', 'offpage:Ghost']);
  const chars = NU.pageChars(page);
  const cc = chars.map(c => (c.start >= page.text.indexOf('5') && c.start < page.text.indexOf('5') + 8 ? 'covered' : 'visible'));
  assert.deepEqual(NU.wordClasses(page, chars, cc), ['visible', 'visible', 'covered', 'visible']);
});

test('earlier versions inside a PDF', () => {
  const enc = s => new TextEncoder().encode(s);
  const one = NU.pdfVersionEnds(enc('%PDF-1.4\n1 0 obj\n%%EOF\n'));
  assert.equal(one.versions, 1);
  const two = NU.pdfVersionEnds(enc('%PDF-1.4\nx\n%%EOF\nupdate\n%%EOF\n'));
  assert.equal(two.versions, 2);
  const lin = NU.pdfVersionEnds(enc('%PDF-1.4\n1 0 obj <</Linearized 1>>\n%%EOF\nrest\n%%EOF\n'));
  assert.equal(lin.versions, 1, 'a fast-web-view marker is not a version');
  assert.deepEqual(NU.wordsDropped('Payday advance Swiftcash Loans 250.00', 'Transfer in 250.00 Student Loans'), ['Payday', 'advance', 'Swiftcash']);
  assert.deepEqual(NU.wordsDropped('Balance 1,233.20', 'Balance 1,233.20'), []);
});

test('a PDF cut short is rescued with a new table of contents', () => {
  const r = NU.rescuePdf(NU.sample('awkward/statement-cut-short.pdf'));
  assert.equal(r.pages, 1);
  assert.equal(r.rebuiltTree, true, 'the page tree pointed at a page that was lost');
  const tail = new TextDecoder('latin1').decode(r.bytes.slice(-300));
  assert.match(tail, /trailer\n<< \/Size \d+ \/Root \d+ 0 R >>\nstartxref\n\d+\n%%EOF/);
  assert.equal(NU.rescuePdf(new TextEncoder().encode('not a pdf')), null);
  assert.equal(NU.rescuePdf(new TextEncoder().encode('%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj')), null, 'no pages, nothing to rescue');
});

test('the sample February statement keeps its first version inside', () => {
  const v = NU.pdfVersionEnds(NU.sample('statement-february-blacked-out.pdf'));
  assert.equal(v.versions, 2);
});

test('proof: removed details searched for in the finished text', () => {
  const removed = [{ text: '52-41-08', kind: 'sortcode' }, { text: 'Mira Okafor', kind: 'word' }, { text: '31926604', kind: 'account' }];
  assert.equal(NU.proveGone(removed, 'Sort code: \u2588\u2588 Account').left.length, 0);
  assert.deepEqual(NU.proveGone(removed, 'sort code 524108').left.map(x => x.text), ['52-41-08'], 'found again without dashes');
  assert.deepEqual(NU.proveGone(removed, 'MIRA  OKAFOR').left.map(x => x.text), ['Mira Okafor']);
  assert.deepEqual(NU.proveGone(removed, '3192 6604').left.map(x => x.text), ['31926604']);
  assert.equal(NU.proveGone(removed, 'balances 12.50 300.00 41.20').left.length, 0);
  assert.equal(NU.proveGone([{ text: 'A Okafor', kind: 'word' }], 'Ms Mira Okafor').left.length, 0, 'whole words only');
  assert.equal(NU.proveGone([{ text: '7899', kind: 'cardend' }], 'paid 43.37 899.72').left.length, 0, 'not across neighbouring amounts');
  assert.equal(NU.proveGone([{ text: '7899', kind: 'cardend' }], 'card ending 7899.').left.length, 1);
});

test('PDF inventory items', () => {
  const items = NU.pdfInventoryItems({
    annots: [{ page: 1, subtype: 'Redact' }, { page: 1, subtype: 'Text', contents: 'note to self', author: 'Mira' }, { page: 2, subtype: 'Link', url: 'https://example.org' }],
    hiddenText: [{ page: 1, text: '31926604', cls: 'covered' }, { page: 1, text: 'white words', cls: 'blank' }],
    forms: [{ name: 'Name', value: 'Mira' }], attachments: ['spending.csv'], outline: ['Statement'], info: { Author: 'Mira Okafor' }, xmp: true,
    js: 1, hiddenLayers: ['Draft'], versions: 2, droppedWords: ['Payday'], encrypted: true
  });
  const ids = items.map(i => i.id);
  assert.deepEqual(ids, ['redactmarks', 'undercover', 'invisible', 'earlier', 'comments', 'forms', 'attachments', 'metadata', 'bookmarks', 'scripts', 'layers', 'links', 'locked']);
  assert.equal(items.find(i => i.id === 'earlier').risk, 'high');
  assert.equal(NU.pdfInventoryItems({}).length, 0);
});

test('rules files: round trip and bad input', () => {
  const r = NU.DEFAULT_RULES();
  r.words = ['Mira Okafor']; r.purpose = 'public'; r.templates = [{ x: 0.5, y: 0.1, w: 0.2, h: 0.05, pages: 'all' }];
  const back = NU.parseRules(NU.rulesToJson(r));
  assert.equal(back.ok, true);
  assert.deepEqual(back.rules.words, ['Mira Okafor']);
  assert.equal(back.rules.templates.length, 1);
  assert.equal(NU.parseRules('{not json').ok, false);
  const odd = NU.parseRules({ purpose: 'nope', kinds: { email: false, wizard: true }, quality: { dpi: 9000 }, templates: [{ x: 3 }] });
  assert.equal(odd.rules.purpose, 'landlord');
  assert.equal(odd.rules.kinds.email, false);
  assert.equal(odd.rules.quality.dpi, 200);
  assert.equal(odd.rules.templates.length, 0);
  assert.ok(odd.notes.some(n => /wizard/.test(n)));
});

test('page lists and templates', () => {
  assert.deepEqual(NU.parsePageList('all', 3), [1, 2, 3]);
  assert.deepEqual(NU.parsePageList('odd', 5), [1, 3, 5]);
  assert.deepEqual(NU.parsePageList('2-end', 4), [2, 3, 4]);
  assert.deepEqual(NU.parsePageList('1, 3-4, 9', 5), [1, 3, 4]);
  const t = NU.rectToTemplate([100, 700, 200, 742], 595, 842);
  const r = NU.templateRect(t, 595, 842);
  r.forEach((v, i) => assert.ok(Math.abs(v - [100, 700, 200, 742][i]) < 1e-9));
});

test('the record never holds removed words unless asked', () => {
  const rows = [{ file: 'a.pdf', where: 'page 1', kind: 'account', why: 'Labelled', text: '31926604' }];
  const plain = NU.redactionLog(rows, false);
  assert.ok(!plain.includes('31926604'));
  assert.ok(plain.startsWith('\ufeffFile,Page or part,What'));
  assert.ok(NU.redactionLog(rows, true).includes('31926604'));
  assert.ok(NU.toCsv([{ a: '=SUM(A1)' }], [{ label: 'A', key: 'a' }]).includes("\"'=SUM(A1)\""), 'formulas are defused');
});

test('file kinds and output names', () => {
  const enc = s => new TextEncoder().encode(s);
  assert.equal(NU.fileKind('a.pdf', enc('%PDF-1.7')), 'pdf');
  assert.equal(NU.fileKind('a.pdf', enc('hello')), 'pdf-broken');
  assert.equal(NU.fileKind('a.docx', new Uint8Array([0x50, 0x4b, 3, 4])), 'docx');
  assert.equal(NU.fileKind('a.doc', new Uint8Array([0xd0, 0xcf, 0x11, 0xe0])), 'ole');
  assert.equal(NU.fileKind('x.png', new Uint8Array([0x89, 0x50, 0x4e, 0x47])), 'png');
  assert.equal(NU.outputName('statement-march.pdf'), 'statement-march redacted.pdf');
  assert.equal(NU.outputName('a/b:c?.pdf'), 'abc redacted.pdf');
});

test('zip round trip and damaged zips', async () => {
  const z = await NU.zip([{ name: 'a.txt', data: 'hello '.repeat(50) }, { name: 'dir/b.txt', data: new Uint8Array([1, 2, 3]) }]);
  const back = await NU.unzip(z);
  assert.deepEqual(back.map(e => e.name), ['a.txt', 'dir/b.txt']);
  assert.equal(NU.fromUtf8(back[0].data), 'hello '.repeat(50));
  const rescued = await NU.unzip(z.slice(0, z.length - 30));
  assert.equal(rescued.rescued, true);
  assert.deepEqual(rescued.map(e => e.name), ['a.txt', 'dir/b.txt']);
  assert.equal(NU.crc32(new TextEncoder().encode('123456789')), 0xcbf43926);
});
