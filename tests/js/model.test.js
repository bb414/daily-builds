// Tests for the browser app's model, run against the model block inside the
// built app/index.html:  node --test tests/js/
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const zlib = require('zlib');
const { load, ROOT } = require('./load-model.js');

const CF = load();
const SAMPLES = path.join(ROOT, 'samples');
const AWK = path.join(SAMPLES, 'awkward');

function bytes(file) { return new Uint8Array(fs.readFileSync(file)); }
function read(file, password) { return CF.readStatement(bytes(file), path.basename(file), { password: password || '' }); }
const MAIN = ['kestrel-vale-2026-09.pdf', 'kestrel-vale-2026-10.pdf', 'kestrel-vale-2026-11.pdf', 'larkspur-card-2026-11.pdf'].map((f) => path.join(SAMPLES, f));

test('hashes and ciphers match Node', () => {
  for (const len of [0, 3, 55, 56, 64, 111, 112, 128, 1000]) {
    const data = crypto.randomBytes(len);
    const u = new Uint8Array(data);
    assert.equal(CF.toHex(CF.md5(u)), crypto.createHash('md5').update(data).digest('hex'));
    assert.equal(CF.toHex(CF.sha256(u)), crypto.createHash('sha256').update(data).digest('hex'));
    assert.equal(CF.toHex(CF.sha384(u)), crypto.createHash('sha384').update(data).digest('hex'));
    assert.equal(CF.toHex(CF.sha512(u)), crypto.createHash('sha512').update(data).digest('hex'));
  }
  // RC4 test vector: key "Key", plaintext "Plaintext"
  assert.equal(CF.toHex(CF.rc4(CF.fromLatin1('Key'), CF.fromLatin1('Plaintext'))), 'bbf316e8d940af0ad3');
  for (const kl of [16, 32]) {
    const key = crypto.randomBytes(kl), iv = crypto.randomBytes(16), data = crypto.randomBytes(80);
    const c = crypto.createCipheriv('aes-' + kl * 8 + '-cbc', key, iv);
    const enc = Buffer.concat([c.update(data), c.final()]);
    // stored the PDF way: IV first, padding at the end
    const stored = new Uint8Array(Buffer.concat([iv, enc]));
    assert.deepEqual(Buffer.from(CF.aesDecrypt(new Uint8Array(key), stored)), data);
    const c2 = crypto.createCipheriv('aes-' + kl * 8 + '-cbc', key, iv); c2.setAutoPadding(false);
    const plain = crypto.randomBytes(64);
    assert.deepEqual(Buffer.from(CF.aesEncryptCbcNoPad(new Uint8Array(key), new Uint8Array(iv), new Uint8Array(plain))), Buffer.concat([c2.update(plain), c2.final()]));
  }
});

test('inflate matches zlib and keeps what it can of a cut stream', () => {
  const text = Buffer.from('BALANCE BROUGHT FORWARD 1,234.56\n'.repeat(400));
  for (const level of [0, 1, 6, 9]) {
    const z = zlib.deflateSync(text, { level });
    const r = CF.inflate(new Uint8Array(z));
    assert.equal(r.complete, true);
    assert.deepEqual(Buffer.from(r.data), text);
  }
  const raw = zlib.deflateRawSync(crypto.randomBytes(3000));
  assert.equal(CF.inflate(new Uint8Array(raw)).data.length, 3000);
  const cut = CF.inflate(new Uint8Array(zlib.deflateSync(text).subarray(0, 60)));
  assert.equal(cut.complete, false);
  assert.ok(cut.data.length > 0 && text.toString().startsWith(Buffer.from(cut.data).toString()));
});

test('zip written here unzips here, and the sample download zip opens', () => {
  const z = CF.zip([{ name: 'a.csv', data: 'x,y\r\n' }, { name: 'café/b.txt', data: new Uint8Array([1, 2, 3]) }]);
  const back = CF.unzip(z);
  assert.deepEqual(back.map((e) => e.name), ['a.csv', 'café/b.txt']);
  assert.equal(CF.utf8Decode(back[0].data), 'x,y\r\n');
  const sample = CF.unzip(bytes(path.join(AWK, 'statements-download.zip')));
  assert.deepEqual(sample.map((e) => e.name), ['Statements/kestrel-vale-2026-09.pdf', 'Statements/kestrel-vale-2026-10.pdf']);
  assert.ok(sample.every((e) => !e.problem && CF.latin1(e.data, 0, 5) === '%PDF-'));
});

test('amounts in the ways banks print them', () => {
  const cases = [
    ['1,234.56', 123456, false, ''], ['£12.00', 1200, false, ''], ['12.00 CR', 1200, false, 'CR'], ['611.71 D', 61171, false, 'DR'],
    ['5.00OD', 500, false, 'DR'], ['-48.17', 4817, true, ''], ['48.17-', 4817, true, ''], ['(1,000.00)', 100000, true, ''],
    ['0.05', 5, false, ''], ['\u221212.50', 1250, true, ''], ['12.5', null], ['1,23.45', null], ['3.75%', null], ['BATCH 10693', null], ['2026', null]
  ];
  for (const [t, p, neg, mark] of cases) {
    const a = CF.parseAmount(t, 'uk');
    if (p === null) assert.equal(a, null, t);
    else { assert.equal(a.pence, p, t); assert.equal(a.neg, neg, t); assert.equal(a.mark, mark, t); }
  }
  assert.equal(CF.parseAmount('18 430,50', 'eu').pence, 1843050);
  assert.equal(CF.parseAmount('1.234,56', 'eu').pence, 123456);
  assert.equal(CF.parseAmount('-14 500,00', 'eu').neg, true);
  assert.equal(CF.decimalStyle(['05.09.2026', '18', '430,50', '816,63', '1,99', '10,00']), 'eu');
  assert.equal(CF.decimalStyle(['01/09/26', '1,234.56', '12.00', '7.50']), 'uk');
  assert.equal(CF.money(-123456), '-1,234.56');
  assert.equal(CF.money(5, { plain: true }), '0.05');
});

test('dates in the ways banks print them', () => {
  const d = (t, o) => { const r = CF.parseDate(t, o); return r && [r.d, r.m, r.y]; };
  assert.deepEqual(d('01 Sep'), [1, 9, null]);
  assert.deepEqual(d('1 Sept 2026'), [1, 9, 2026]);
  assert.deepEqual(d('01-Sep-26'), [1, 9, 2026]);
  assert.deepEqual(d('01SEP26'), [1, 9, 2026]);
  assert.deepEqual(d('3rd March 2026'), [3, 3, 2026]);
  assert.deepEqual(d('Sep 30, 2026'), [30, 9, 2026]);
  assert.deepEqual(d('2026-09-30'), [30, 9, 2026]);
  assert.deepEqual(d('30/09/2026'), [30, 9, 2026]);
  assert.deepEqual(d('05.09.2026'), [5, 9, 2026]);
  assert.deepEqual(d('09/30/2026', 'mdy'), [30, 9, 2026]);
  assert.equal(d('31/13/2026'), null);
  assert.equal(d('TILLPOINT'), null);
  assert.equal(CF.dateOrder(['13/01/2026', '01/02/2026']), 'dmy');
  assert.equal(CF.dateOrder(['01/13/2026', '02/01/2026']), 'mdy');
  const p = CF.findPeriod('Statement period 1 Sep to 30 September 2026', 'dmy');
  assert.deepEqual([p.start, p.end], ['2026-09-01', '2026-09-30']);
  const q = CF.findPeriod('Období: 01.09.2026 - 30.09.2026', 'dmy');
  assert.deepEqual([q.start, q.end], ['2026-09-01', '2026-09-30']);
  const card = CF.findPeriod('Statement date 17 November 2026', 'dmy');
  assert.deepEqual([card.start, card.end, card.how], [null, '2026-11-17', 'statement date']);
  // a December row on a statement that ends in January belongs to the year before
  assert.equal(CF.placeYear({ d: 28, m: 12, y: null }, { start: '2025-12-01', end: '2026-01-31' }), 2025);
  assert.equal(CF.placeYear({ d: 2, m: 1, y: null }, { start: '2025-12-01', end: '2026-01-31' }), 2026);
});

test('the main samples read and every balance agrees', () => {
  const sts = MAIN.map((f) => read(f));
  assert.deepEqual(sts.map((s) => s.verdict), ['agrees', 'agrees', 'agrees', 'agrees']);
  assert.deepEqual(sts.map((s) => s.rows.length), [24, 28, 30, 19]);
  const sep = sts[0];
  assert.equal(sep.account.key, '09-01-26 31415926');
  assert.equal(sep.account.kind, 'current');
  assert.deepEqual([sep.period.start, sep.period.end], ['2026-09-01', '2026-09-30']);
  assert.deepEqual([sep.rows[0].date, sep.rows[0].type, sep.rows[0].desc, sep.rows[0].value], ['2026-09-01', 'FPI', 'TILLPOINT PAYOUT BATCH 10693', 56606]);
  assert.equal(sep.rows[1].balance, 309579);
  assert.ok(sep.notes.some((n) => /carried down/.test(n)));
  assert.ok(sep.checks.totals.every((t) => t.ok));
  const oct = sts[1];
  assert.ok(oct.rows.some((r) => r.balance !== null && r.balance < 0), 'overdrawn balances marked D are negative');
  const card = sts[3];
  assert.equal(card.account.kind, 'card');
  assert.equal(card.rows.find((r) => /PAYMENT RECEIVED/.test(r.desc)).value, 41260);
  assert.ok(card.rows.find((r) => /CANDYLINE/.test(r.desc)).desc.includes('USD 15.00'));
  assert.ok(card.notes.some((n) => /opens without a password/.test(n)));
});

test('the awkward samples are each handled or explained', () => {
  const pw = read(path.join(AWK, 'northgate-saver-2026 (password is fudge).pdf'));
  assert.equal(pw.problem, 'password');
  const wrong = read(path.join(AWK, 'northgate-saver-2026 (password is fudge).pdf'), 'toffee');
  assert.equal(wrong.problem, 'wrong-password');
  const ok = read(path.join(AWK, 'northgate-saver-2026 (password is fudge).pdf'), 'fudge');
  assert.equal(ok.verdict, 'agrees');
  assert.equal(ok.pages[0].rotate, 90);
  const owner = read(path.join(AWK, 'northgate-saver-2026 (password is fudge).pdf'), 'northgate-owner');
  assert.equal(owner.verdict, 'agrees', 'the owner password opens it too');
  const pic = read(path.join(AWK, 'kestrel-vale-2026-06 (scanned picture only).pdf'));
  assert.equal(pic.problem, 'picture');
  const layer = read(path.join(AWK, 'kestrel-vale-2026-07 (scanned with text layer).pdf'));
  assert.equal(layer.verdict, 'agrees');
  assert.ok(layer.notes.some((n) => /text layer/.test(n)));
  const cut = read(path.join(AWK, 'kestrel-vale-2026-08 (download cut short).pdf'));
  assert.equal(cut.verdict, 'incomplete');
  assert.ok(cut.rows.length > 10 && cut.checks.bad === 0);
  assert.ok(cut.checks.missing.in > 0 && cut.checks.missing.out > 0);
  const letter = read(path.join(AWK, 'council-letter (not a statement).pdf'));
  assert.equal(letter.problem, 'no-table');
  const idh = read(path.join(AWK, 'pennyroyal-2025-12-to-2026-01.pdf'));
  assert.equal(idh.verdict, 'agrees');
  assert.equal(idh.rows.find((r) => r.date === '2025-12-29').balance < 0, true);
  const nomap = read(path.join(AWK, 'pennyroyal-2026-02-to-03 (font without a letter map).pdf'));
  assert.equal(nomap.verdict, 'agrees');
  assert.ok(nomap.notes.some((n) => /read from the font itself/.test(n)));
  assert.equal(nomap.rows[0].desc, 'SALARY WEXCOMBE LEISURE');
  const thistle = read(path.join(AWK, 'thistle-mutual-2026-10.pdf'));
  assert.equal(thistle.verdict, 'agrees');
  assert.equal(thistle.rows[0].desc, 'BANK GIRO CREDIT WEXCOMBE LEISURE TRUST SALARY OCT');
  const cz = read(path.join(AWK, 'banka-lipova-2026-09.pdf'));
  assert.equal(cz.verdict, 'agrees');
  assert.equal(cz.currency, 'CZK');
  assert.equal(cz.rows.find((r) => /Mzda/.test(r.desc)).value, 2850000);
});

test('malformed files give a plain problem, never an exception', () => {
  const tries = [new Uint8Array(0), new Uint8Array(crypto.randomBytes(5000)), CF.fromLatin1('%PDF-1.4\n' + 'garbage '.repeat(200)), CF.fromLatin1('%PDF-1.7\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n')];
  for (const b of tries) {
    const st = CF.readStatement(b, 'odd.pdf', {});
    assert.ok(st.problem, 'a problem is reported');
    assert.ok(st.message.length > 10);
  }
  const good = bytes(MAIN[0]);
  for (let k = 0; k < 40; k++) {
    const copy = good.slice();
    const at = Math.floor((k + 1) * copy.length / 42);
    for (let j = 0; j < 30; j++) copy[at + j] = (copy[at + j] * 7 + j) & 255;
    const st = CF.readStatement(copy, 'damaged.pdf', {});
    assert.ok(st.verdict, 'damaged copy ' + k + ' still gives an answer');
  }
});

function fakeStatement(rows, opts) {
  opts = opts || {};
  return {
    id: 'x', fileName: 'x.pdf', notes: [], account: { kind: opts.kind || 'current' }, summary: {}, period: null,
    allRows: rows.map((r, i) => Object.assign({ id: 'x-1-' + i, page: 1, line: i, date: '2026-01-0' + (i + 1), desc: 'R' + i, type: '', check: { status: 'unchecked' }, signSure: true }, r)),
    rows: []
  };
}

test('a row read the wrong way round is turned back by the balance', () => {
  const st = fakeStatement([{ special: 'open', balance: 10000, value: 0 }, { value: 2500, balance: 12500 }, { value: 2000, balance: 10500 }, { value: -300, balance: 10200 }]);
  st.rows = st.allRows.filter((r) => !r.special);
  CF.reconcile(st);
  assert.equal(st.verdict, 'fixed');
  assert.equal(st.rows[1].value, -2000);
  assert.equal(st.rows[1].check.status, 'fixed');
  assert.equal(st.checks.fixed, 1);
});

test('unmarked amounts take their direction from the balance without being called mistakes', () => {
  const st = fakeStatement([{ special: 'open', balance: 10000, value: 0 }, { value: 2500, balance: 7500, signSure: false }, { value: 500, balance: 8000, signSure: false }]);
  st.rows = st.allRows.filter((r) => !r.special);
  CF.reconcile(st);
  assert.equal(st.verdict, 'agrees');
  assert.deepEqual(st.rows.map((r) => r.value), [-2500, 500]);
});

test('a missing row shows as a mismatch with the gap in pounds', () => {
  const st = fakeStatement([{ special: 'open', balance: 10000, value: 0 }, { value: -2000, balance: 8000 }, { value: -500, balance: 7000 }, { value: 100, balance: 7100 }]);
  st.rows = st.allRows.filter((r) => !r.special);
  CF.reconcile(st);
  assert.equal(st.verdict, 'mismatch');
  assert.equal(st.rows[1].check.status, 'mismatch');
  assert.match(st.rows[1].check.note, /5\.00 lower/);
  assert.equal(st.rows[2].check.status, 'ok', 'checks pick up again after the gap');
});

test('statements join up, gaps and doubles are found, and edits are checked again', () => {
  const sts = MAIN.map((f) => read(f));
  const book = CF.makeBook(sts, { rows: {}, added: [] });
  assert.equal(book.accounts.length, 2);
  const kv = book.accounts.find((a) => /Kestrel/.test(a.issuer));
  assert.deepEqual(kv.chain.map((l) => l.ok), [true, true]);
  assert.equal(book.counts.rows, 101);
  assert.equal(book.counts.ok, 101);
  const gap = CF.makeBook([sts[0], sts[2]], { rows: {}, added: [] });
  assert.deepEqual(gap.accounts[0].chain[0].gap, { start: '2026-10-01', end: '2026-10-31' });
  assert.equal(gap.accounts[0].chain[0].ok, false);
  const twice = read(MAIN[0]);
  twice.id = 'copy';
  twice.fileName = 'copy.pdf';
  const dup = CF.makeBook([sts[0], twice], { rows: {}, added: [] });
  assert.equal(dup.counts.dups, 24);
  assert.equal(CF.exportRows(dup, {}).length, 24);
  // leaving out a payment breaks the next balance check
  const victim = sts[0].rows[3];
  const edited = CF.makeBook([sts[0]], { rows: { [victim.id]: { deleted: true } }, added: [] });
  assert.equal(edited.statements[0].verdict, 'mismatch');
  // putting it back as an added row mends it
  const mended = CF.makeBook([sts[0]], { rows: { [victim.id]: { deleted: true } }, added: [{ id: 'add-1', statement: sts[0].id, after: sts[0].rows[2].id, date: victim.date, desc: 'typed in', value: victim.value }] });
  assert.equal(mended.statements[0].verdict, 'agrees');
  // changing an amount is checked too
  const changed = CF.makeBook([sts[0]], { rows: { [sts[0].rows[1].id]: { value: -8600 } }, added: [] });
  assert.equal(changed.statements[0].verdict, 'mismatch');
});

test('exports: CSV layouts, Excel, OFX, QIF, names and periods', () => {
  const sts = MAIN.map((f) => read(f));
  const book = CF.makeBook(sts, { rows: {}, added: [] });
  const rows = CF.exportRows(book, {});
  const plain = CF.toCsv(rows, 'plain');
  assert.ok(plain.startsWith('\ufeffDate,Type,Description,Money out,Money in,Balance'));
  assert.equal(plain.trim().split('\r\n').length, 102);
  const free = CF.toCsv(rows, 'freeagent', { bom: false });
  assert.ok(/^\d\d\/\d\d\/\d{4},/.test(free));
  assert.ok(free.split('\r\n').every((l) => !l || l.split(',').length === 3), 'FreeAgent rows have exactly three columns');
  const xero = CF.toCsv(rows, 'xero');
  assert.ok(xero.includes('*Date,*Amount,Payee,Description,Reference'));
  assert.ok(xero.includes('TILLPOINT PAYOUT,BATCH 10693'));
  const risky = CF.toCsv([Object.assign({}, rows[0], { desc: '=HYPERLINK("x")' })], 'signed');
  assert.ok(risky.includes(`"'=HYPERLINK(""x"")"`), 'a formula is written as text');
  const iso = CF.toCsv(rows.slice(0, 1), 'plain', { isoDates: true });
  assert.ok(iso.includes('2026-09-01,FPI'));
  const xlsx = CF.unzip(CF.toXlsx(rows, book));
  const names = xlsx.map((e) => e.name);
  for (const n of ['[Content_Types].xml', 'xl/workbook.xml', 'xl/styles.xml', 'xl/worksheets/sheet1.xml', 'xl/worksheets/sheet2.xml']) assert.ok(names.includes(n), n);
  const sheet = CF.utf8Decode(xlsx.find((e) => e.name === 'xl/worksheets/sheet1.xml').data);
  assert.equal((sheet.match(/<row /g) || []).length, 102);
  assert.ok(sheet.includes('<c r="A2" s="1"><v>46266</v></c>'), '1 Sep 2026 is a real Excel date');
  const kv = book.accounts.find((a) => /Kestrel/.test(a.issuer));
  const mine = rows.filter((r) => r.account === kv.key);
  const ofx = CF.toOfx(mine, kv.statements[0].account, '2026-12-21');
  assert.equal((ofx.match(/<STMTTRN>/g) || []).length, 82);
  assert.ok(ofx.includes('<BANKID>090126<ACCTID>31415926<ACCTTYPE>CHECKING'));
  assert.ok(ofx.includes('<LEDGERBAL><BALAMT>1311.65'));
  const qif = CF.toQif(mine, kv.statements[0].account);
  assert.ok(qif.startsWith('!Type:Bank'));
  assert.equal((qif.match(/\r\n\^/g) || []).length, 82);
  assert.equal(CF.exportName(book, [kv.key], null, null, 'csv'), 'kestrel-and-vale-09-01-26-5926-sep-2026-to-nov-2026.csv');
  const choices = CF.periodChoices(book).map((c) => c.id);
  assert.deepEqual(choices, ['all', 'tax2026', 'cal2026']);
  const taxRows = CF.exportRows(book, { from: '2026-04-06', to: '2027-04-05' });
  assert.equal(taxRows.length, 101);
  assert.equal(CF.exportRows(book, { from: '2026-10-01', to: '2026-10-31', accounts: [kv.key] }).length, 28);
});

test('a work file brings back the statements and the changes', () => {
  const b = bytes(MAIN[0]);
  const text = CF.workFile([{ name: 'kestrel-vale-2026-09.pdf', key: CF.fileKey(b), bytes: b }], { rows: { 'x-1-1': { desc: 'new words' } }, added: [] }, { abc: { all: [] } }, { out: { preset: 'xero' } });
  const back = CF.readWorkFile(text);
  assert.equal(back.files.length, 1);
  assert.deepEqual(Buffer.from(back.files[0].bytes), Buffer.from(b));
  assert.equal(back.edits.rows['x-1-1'].desc, 'new words');
  assert.equal(back.settings.out.preset, 'xero');
  assert.equal(CF.readWorkFile('{"app":"something else"}'), null);
  assert.equal(CF.readWorkFile('not json'), null);
});

test('columns set by hand are used instead of the ones found', () => {
  const st = read(MAIN[0]);
  const cols = st.layout[0].columns.map((c) => Object.assign({}, c));
  // call the paid out column paid in: the balance checks then fail
  const swapped = cols.map((c) => (c.role === 'out' ? Object.assign({}, c, { role: 'in' }) : c.role === 'in' ? Object.assign({}, c, { role: 'out' }) : c));
  const again = CF.readStatement(bytes(MAIN[0]), 'k.pdf', { columns: { all: swapped } });
  assert.equal(again.layout[0].how, 'yours');
  assert.notEqual(again.verdict, 'agrees');
  const letter = CF.readStatement(bytes(path.join(AWK, 'council-letter (not a statement).pdf')), 'letter.pdf', { columns: { all: [{ role: 'date', x0: null, x1: 100 }, { role: 'desc', x0: 100, x1: 400 }, { role: 'amount', x0: 400, x1: null }] } });
  assert.notEqual(letter.problem, 'no-table');
});

test('statements with headings it does not know: money in and out are tried both ways', () => {
  for (const m of ['10', '11']) {
    const st = read(path.join(AWK, 'quayside-2026-' + m + ' (headings nobody else uses).pdf'));
    assert.equal(st.verdict, 'agrees');
    assert.equal(st.layout[0].how, 'guessed');
    assert.ok(st.notes.some((n) => /left of money out/.test(n)));
    assert.ok(st.rows.find((r) => /ALLOWANCE/.test(r.desc)).value > 0);
  }
});

test('columns set for a bank are used for its next statement', () => {
  const file = MAIN[1];
  const first = read(file);
  const key = CF.issuerKey(first);
  assert.equal(key, 'kestrel and vale');
  const cols = first.layout[0].columns.map((c) => (c.role === 'desc' ? Object.assign({}, c, { role: 'desc' }) : c));
  const layouts = { [key]: { issuer: 'Kestrel & Vale', columns: cols, saved: '2026-12-01' } };
  const again = CF.readWithLayouts(bytes(file), 'k.pdf', {}, layouts);
  assert.equal(again.layoutFrom, key);
  assert.equal(again.verdict, 'agrees');
  assert.match(again.notes[0], /columns you set for Kestrel & Vale on 1 Dec 2026/);
  // another bank's statement is left alone
  const card = CF.readWithLayouts(bytes(MAIN[3]), 'c.pdf', {}, layouts);
  assert.equal(card.layoutFrom, undefined);
  // a layout that would leave nothing readable is not used
  const silly = { [key]: { issuer: 'Kestrel & Vale', columns: [{ role: 'ignore', x0: null, x1: null }] } };
  const kept = CF.readWithLayouts(bytes(file), 'k.pdf', {}, silly);
  assert.equal(kept.verdict, 'agrees');
  assert.equal(kept.layoutFrom, undefined);
  const text = CF.workFile([], { rows: {}, added: [] }, {}, {}, layouts);
  assert.deepEqual(CF.readWorkFile(text).layouts, layouts);
});

test('bank downloads: CSV, OFX and QIF read and join the PDF statements', () => {
  const csv = CF.readData(bytes(path.join(AWK, 'kestrel-vale-export-2026-11-16-to-12-18.csv')), 'export.csv');
  assert.equal(csv.source, 'csv');
  assert.equal(csv.verdict, 'agrees');
  assert.equal(csv.account.key, '09-01-26 31415926');
  assert.equal(csv.rows[0].date, '2026-11-16', 'newest-first download turned round');
  assert.ok(csv.notes.some((n) => /turned round/.test(n)));
  const ofx = CF.readData(bytes(path.join(AWK, 'larkspur-card-recent.ofx')), 'card.ofx');
  assert.equal(ofx.account.kind, 'card');
  assert.deepEqual([ofx.period.start, ofx.period.end], ['2026-11-18', '2026-12-17']);
  const sts = MAIN.map((f) => read(f)).concat([csv, ofx]);
  const book = CF.makeBook(sts, { rows: {}, added: [] });
  assert.equal(book.accounts.length, 2);
  const kv = book.accounts.find((a) => /Kestrel/.test(a.issuer));
  assert.equal(kv.statements.length, 4);
  assert.equal(kv.chain[2].overlapDays, 15);
  assert.equal(kv.chain[2].ok, true);
  assert.equal(kv.dups, 16, 'payments on both the November PDF and the download are kept once');
  const card = book.accounts.find((a) => a.kind === 'card');
  assert.equal(card.statements.length, 2);
  assert.equal(card.chain[0].ok, true, 'the card download carries on from the statement');
  assert.ok(card.statements[1].notes.some((n) => /same card ending, 7392/.test(n)));
  const rows = CF.exportRows(book, { accounts: [kv.key] });
  assert.equal(rows.length, 82 + 39 - 16);
  assert.equal(rows[rows.length - 1].date, '2026-12-18');
  // QIF, month-first dates
  const qif = CF.readData(CF.utf8Encode('!Type:Bank\nD12/31/2026\nT-12.50\nPCORNER CAFE\n^\nD01/02/2027\nT1,000.00\nPSALARY\nMJANUARY\n^\n'), 'x.qif');
  assert.deepEqual(qif.rows.map((r) => [r.date, r.value, r.desc]), [['2026-12-31', -1250, 'CORNER CAFE'], ['2027-01-02', 100000, 'SALARY JANUARY']]);
});

test('awkward CSV downloads: semicolons, quotes, code pages, signs and stray lines', () => {
  const semi = CF.readData(CF.utf8Encode('Account statement;;;\nDate;Description;Amount;Balance\n01.09.2026;"Café ""Lípa""; Brno";-12,50;987,50\n02.09.2026;Salary;1.000,00;1.987,50\n;Total;987,50;\n'), 'cz.csv');
  assert.equal(semi.verdict, 'agrees');
  assert.equal(semi.rows[0].desc, 'Café "Lípa"; Brno');
  assert.deepEqual(semi.rows.map((r) => r.value), [-1250, 100000]);
  assert.ok(semi.notes.some((n) => /1 line was left out/.test(n)));
  // Windows code page with a pound sign, split money columns, no balance
  const cp = new Uint8Array([...Buffer.from('Date,Details,Money out,Money in\r\n03/09/2026,Shop '), 0xa3, ...Buffer.from('5 off,4.99,\r\n04/09/2026,Refund,,4.99\r\n')]);
  const w = CF.readData(cp, 'cp.csv');
  assert.equal(w.rows[0].desc, 'Shop \u00a35 off');
  assert.equal(w.verdict, 'unchecked');
  // UTF-16 with a byte order mark, as some Excel exports are
  const u16 = Buffer.concat([Buffer.from([0xff, 0xfe]), Buffer.from('Date\tAmount\n2026-09-05\t(3.00)\n', 'utf16le')]);
  assert.equal(CF.readData(new Uint8Array(u16), 'u.tsv').rows[0].value, -300);
  const none = CF.readData(CF.utf8Encode('name,email\nA,b@c\n'), 'people.csv');
  assert.equal(none.problem, 'no-table');
});

// A page built by hand: each line is [y, [x0, text], [x0, text], ...]; words
// are 5 points a letter wide at size 9.
function page(lines) {
  return {
    pages: [{
      n: 1, width: 595, height: 842, kind: 'text', complete: true,
      lines: lines.map(([y, ...ws]) => {
        const words = ws.map(([x0, text, right]) => {
          const w = text.length * 5;
          return right ? { text, x0: x0 - w, x1: x0, y, size: 9 } : { text, x0, x1: x0 + w, y, size: 9 };
        });
        return { y, size: 9, words, text: words.map((w) => w.text).join(' ') };
      })
    }]
  };
}

test('a payment whose details begin like a balance line is still a payment', () => {
  const doc = page([
    [100, [40, 'Date'], [100, 'Details'], [400, 'Paid', true], [404, 'out'], [480, 'Paid', true], [484, 'in'], [560, 'Balance', true]],
    [115, [40, '01'], [52, 'Sep'], [100, 'Balance'], [140, 'brought'], [180, 'forward'], [560, '100.00', true]],
    [130, [40, '02'], [52, 'Sep'], [100, 'BROUGHT'], [140, 'FORWARD'], [185, 'FROM'], [210, 'SAVINGS'], [500, '50.00', true], [560, '150.00', true]],
    [145, [40, '03'], [52, 'Sep'], [100, 'COUNCIL'], [140, 'TAX'], [160, 'WEXCOMBE'], [205, 'DISTRICT'], [250, 'REFERENCE'], [300, 'ONE'], [320, 'TWO'], [340, 'THREE'], [365, 'FOUR'], [440, '20.00', true], [560, '130.00', true]]
  ]);
  const t = CF.readTable(doc, {});
  const rows = t.rows.filter((r) => !r.special);
  assert.equal(t.rows[0].special, 'open');
  assert.equal(rows.length, 2);
  assert.equal(rows[0].desc.join(' '), 'BROUGHT FORWARD FROM SAVINGS');
  assert.equal(rows[0].in.pence, 5000);
  // the long details run past the start of the Paid out heading but keep every word
  assert.equal(rows[1].desc.join(' '), 'COUNCIL TAX WEXCOMBE DISTRICT REFERENCE ONE TWO THREE FOUR');
  assert.equal(rows[1].out.pence, 2000);
});

test('a card statement that prints its previous balance in the amount column', () => {
  const doc = page([
    [100, [40, 'Date'], [100, 'Description'], [560, 'Amount', true]],
    [115, [40, '18/10/26'], [100, 'PREVIOUS'], [150, 'BALANCE'], [560, '412.60', true]],
    [130, [40, '20/10/26'], [100, 'BAKERS'], [560, '85.73', true]]
  ]);
  const t = CF.readTable(doc, {});
  assert.equal(t.rows[0].special, 'open');
  assert.equal(t.rows.filter((r) => !r.special).length, 1);
});

test('every text field that could start a formula is written as text', () => {
  const row = { date: '2026-09-01', type: '+X', desc: '-1+1', value: -100, balance: 5, accountLabel: '=SUM(A1)', fileName: '@x.pdf', page: 1, check: { status: 'ok' } };
  const csv = CF.toCsv([row], 'plain', { bom: false });
  assert.ok(csv.includes("'+X,'-1+1"));
  assert.ok(csv.includes("'=SUM(A1),'@x.pdf"));
});

test('a large download stays quick', () => {
  const lines = ['Date,Description,Amount,Balance'];
  let bal = 0;
  for (let i = 0; i < 5000; i++) {
    const v = (i % 7 === 0 ? 25000 : -((i * 37) % 4000) - 1);
    bal += v;
    const d = new Date(Date.UTC(2024, 0, 1) + Math.floor(i / 7) * 86400000);
    lines.push(`${d.toISOString().slice(0, 10)},PAYMENT ${i},${(v / 100).toFixed(2)},${(bal / 100).toFixed(2)}`);
  }
  const t0 = Date.now();
  const st = CF.readData(CF.utf8Encode(lines.join('\n')), 'big.csv');
  const book = CF.makeBook([st], { rows: {}, added: [] });
  const csv = CF.toCsv(CF.exportRows(book, {}), 'plain');
  assert.equal(st.verdict, 'agrees');
  assert.equal(st.rows.length, 5000);
  assert.ok(csv.length > 100000);
  assert.ok(Date.now() - t0 < 3000, 'read, checked and written in under three seconds');
});

test('summary labels with dates, and page carries are not the statement\'s closing balance', () => {
  const doc = page([
    [60, [40, 'Opening'], [85, 'balance'], [125, 'on'], [140, '1'], [148, 'Sept'], [172, '2026'], [300, '2,418.36', true]],
    [72, [40, 'Closing'], [85, 'balance'], [125, 'on'], [140, '30'], [153, 'Sept'], [177, '2026'], [300, '5,264.37', true]],
    [100, [40, 'Date'], [100, 'Details'], [560, 'Balance', true]],
    [115, [100, 'Balance'], [140, 'carried'], [180, 'forward'], [560, '3,433.14', true]]
  ]);
  const s = CF.readSummary(doc, { start: '2026-09-01', end: '2026-09-30' }, 'uk');
  assert.equal(s.opening.amount.pence, 241836);
  assert.equal(s.closing.amount.pence, 526437);
});

test('a download that carries straight on from a statement joins its account', () => {
  const sep = read(MAIN[0]);
  const lines = ['Date,Description,Amount,Balance', '01/10/2026,PITCH RENT,-85.00,3435.64', '02/10/2026,CASH,244.40,3680.04'];
  const dl = CF.readData(CF.utf8Encode(lines.join('\n')), 'october.csv');
  const book = CF.makeBook([sep, dl], { rows: {}, added: [] });
  assert.equal(book.accounts.length, 1);
  assert.ok(book.accounts[0].statements[1].notes.some((n) => /opens at 3,520.64/.test(n)));
  // one that does not carry on stays apart, and can be joined by hand
  const odd = CF.readData(CF.utf8Encode('Date,Description,Amount,Balance\n01/03/2027,X,-1.00,99.00\n'), 'odd.csv');
  const apart = CF.makeBook([sep, odd], { rows: {}, added: [] });
  assert.equal(apart.accounts.length, 2);
  assert.ok(apart.statements[1].unjoined);
  const joined = CF.makeBook([sep, odd], { rows: {}, added: [], joins: { [odd.id]: sep.account.key } });
  assert.equal(joined.accounts.length, 1);
  assert.equal(joined.breaks.length, 1, 'its balance does not carry on, which is shown as a break');
});

test('payment IDs come from the payment, so a statement downloaded again has the same IDs', () => {
  const a = read(MAIN[0]);
  const copy = new Uint8Array(fs.readFileSync(MAIN[0]));
  // the same statement with an extra byte at the end, as a second download might differ
  const b = CF.readStatement(CF.concat([copy, CF.fromLatin1('\n')]), 'again.pdf', {});
  assert.notEqual(a.id, b.id);
  assert.deepEqual(CF.paymentIds(a.rows), CF.paymentIds(b.rows));
  const twin = [{ date: '2026-01-01', value: -320, desc: 'CAFE' }, { date: '2026-01-01', value: -320, desc: 'CAFE' }];
  const ids = CF.paymentIds(twin);
  assert.notEqual(ids[0], ids[1], 'two identical coffees on one day keep two IDs');
});

test('wording: totals that disagree, a mismatch that names its row, byte order marks only for spreadsheets', () => {
  const st = fakeStatement([{ special: 'open', balance: 10000, value: 0 }, { value: -2000, balance: 8000, desc: 'GROCER' }, { value: -500, balance: 7000, desc: 'BAKER' }]);
  st.rows = st.allRows.filter((r) => !r.special);
  CF.reconcile(st);
  assert.match(st.checks.mismatches[0].text, /^At 3 Jan 2026, BAKER: /);
  const totals = fakeStatement([{ value: -2000, balance: 8000 }]);
  totals.rows = totals.allRows;
  totals.summary = { closing: { amount: { pence: 9999, neg: false, mark: '' } } };
  CF.reconcile(totals);
  assert.equal(totals.verdict, 'mismatch');
  assert.equal(CF.verdictWords(totals), 'The rows do not add up to the statement\u2019s own totals');
  const row = { date: '2026-09-01', type: '', desc: '+44 7700 900123', value: -100, balance: 5, accountLabel: 'a', fileName: 'f.pdf', page: 1, check: { status: 'ok' } };
  assert.ok(CF.toCsv([row], 'plain').startsWith('\ufeff'));
  const xero = CF.toCsv([row], 'xero');
  assert.ok(!xero.startsWith('\ufeff'));
  assert.ok(xero.includes(',+44 7700 900123,'), 'import layouts keep the text as it is');
});

test('second audit: chained downloads, quiet gaps, card shortfalls and file names', () => {
  const sep = read(MAIN[0]);
  const oct = CF.readData(CF.utf8Encode('Date,Description,Amount,Balance\n01/10/2026,PITCH RENT,-85.00,3435.64\n31/10/2026,FEE,-6.50,3429.14\n'), 'oct.csv');
  const nov = CF.readData(CF.utf8Encode('Date;Description;Amount;Balance\n02.11.2026;CAFÉ ROSÉ;-3,20;3425,94\n'), 'nov.csv');
  const book = CF.makeBook([sep, oct, nov], { rows: {}, added: [] });
  assert.equal(book.accounts.length, 1, 'November joins on after October, itself a download');
  const link = book.accounts[0].chain[1];
  assert.equal(link.ok, true);
  assert.equal(link.quiet, true, 'a day with no statement that the balance carries across is not a gap to look at');
  assert.equal(book.gaps.length, 0);
  // a card statement with a purchase missing: a totals failure, no row blamed
  const card = read(MAIN[3]);
  const missing = card.rows.find((r) => r.value < 0);
  const b2 = CF.makeBook([card], { rows: { [missing.id]: { deleted: true } }, added: [] });
  const st = b2.statements[0];
  assert.equal(st.verdict, 'mismatch');
  assert.equal(st.checks.bad, 0);
  assert.match(st.checks.mismatches[0].text, /owes .* more than these payments explain/);
  assert.ok(st.rows.every((r) => r.check.status === 'totals'));
  assert.equal(CF.safeName('Banka Lipová 2400417730'), 'banka-lipová-2400417730');
  const row = { date: '2026-10-01', value: -1000, desc: 'Card payment TIMBERLINE LEEDS', descLines: ['Card payment TIMBERLINE LEEDS'], type: '' };
  assert.ok(CF.toCsv([row], 'xero').includes(',-10.00,TIMBERLINE LEEDS,Card payment,'));
});
