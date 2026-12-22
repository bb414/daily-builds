// Reading real export layouts and messy files.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadModel, sampleProject, messy, project } = require('./helpers');
const S = loadModel();
const sample = sampleProject();
const file = (name) => sample.files.find((f) => f.name === name).text;
const close = (a, b) => assert.ok(Math.abs(a - b) < 0.005, 'expected ' + b + ' got ' + a);

test('amounts are read the way people write them', () => {
  assert.equal(S.parseAmount('£1,234.56'), 1234.56);
  assert.equal(S.parseAmount('(12.30)'), -12.3);
  assert.equal(S.parseAmount('12.30-'), -12.3);
  assert.equal(S.parseAmount('-£5.00'), -5);
  assert.equal(S.parseAmount('-$5'), -5);
  assert.equal(S.parseAmount('45p'), 0.45);
  assert.equal(S.parseAmount('USD 12'), 12);
  assert.equal(S.parseAmount('1.234,56', { decimalComma: true }), 1234.56);
  assert.equal(S.parseAmount('n/a'), null);
  assert.equal(S.parseAmount('twelve'), null);
  assert.deepEqual(S.parseAmount('$71.20', { full: true }), { value: 71.2, ccy: 'USD', pence: false });
});

test('dates: ISO, UK, US, written months and compact', () => {
  assert.equal(S.parseDate('2025-03-04T10:00:00Z'), '2025-03-04');
  assert.equal(S.parseDate('03/04/2025', 'dmy'), '2025-04-03');
  assert.equal(S.parseDate('03/04/2025', 'mdy'), '2025-03-04');
  assert.equal(S.parseDate('4 Mar 2025'), '2025-03-04');
  assert.equal(S.parseDate('Mar 4, 2025'), '2025-03-04');
  assert.equal(S.parseDate('20250304'), '2025-03-04');
  assert.equal(S.parseDate('2025-03-04, 10:12:33'), '2025-03-04');
  assert.equal(S.parseDate('04.03.25', 'dmy'), '2025-03-04');
  assert.equal(S.parseDate('31/02/2025', 'dmy'), null);
  assert.equal(S.parseDate('sometime in March'), null);
  assert.equal(S.decideOrder(['13/01/2025', '02/03/2025']).order, 'dmy');
  assert.equal(S.decideOrder(['01/13/2025', '02/03/2025']).order, 'mdy');
  assert.equal(S.decideOrder(['01/02/2025']).guessed, true);
});

test('CSV: quotes, commas and line breaks inside fields, and old Mac line endings', () => {
  const r = S.parseCSV('a,b\r\n"x, y","he said ""hi"""\r\n"two\nlines",z\n').rows;
  assert.deepEqual(r.map((x) => x.cells), [['a', 'b'], ['x, y', 'he said "hi"'], ['two\nlines', 'z']]);
  assert.equal(r[2].line, 3);
  assert.equal(S.parseCSV('a,b\r1,2\r3,4').rows.length, 3);
  assert.equal(S.parseCSV('a;b;c\n1;2;3').delimiter, ';');
  assert.equal(S.parseCSV('a\tb\tc\n1\t2\t3').delimiter, '\t');
});

test('Trading 212-style exports: pence prices, pound totals, fees, a split as two lines', () => {
  const r = S.readFile('gia-main-2023-2025.csv', file('gia-main-2023-2025.csv'));
  assert.equal(r.layout, 't212');
  const hb = r.txns.find((t) => t.ticker === 'HBRL' && t.kind === 'buy');
  assert.ok(hb.price < 10, 'pence turned into pounds');
  assert.ok(hb.gbpFees > 0, 'stamp duty counted');
  const split = r.txns.find((t) => t.kind === 'split');
  assert.equal(split.ratio, 4);
  assert.ok(split.line > 0);
  assert.ok(r.cash > 10, 'deposits and interest passed over');
  assert.ok(r.dividends > 0);
  // The older layout with a Total (GBP) column.
  const old = S.readFile('old.csv', 'Action,Time,ISIN,Ticker,Name,No. of shares,Price / share,Currency (Price / share),Exchange rate,Total (GBP)\nMarket buy,2024-05-10 10:44:51,GB00BHRBR106,HBRL,Harbour Rail plc,300,4.5154,GBP,1.00,1361.39\n');
  assert.equal(old.txns.length, 1); close(old.txns[0].gbpGross, 1361.39);
});

test('Interactive Brokers statements: sections, dollars, a split in corporate actions', () => {
  const r = S.readFile('ibkr.csv', file('ibkr-activity-2024-2026.csv'));
  assert.equal(r.layout, 'ibkr');
  assert.equal(r.txns.filter((t) => t.kind === 'split').length, 1);
  const t = r.txns.find((x) => x.ticker === 'OSTR');
  assert.equal(t.ccy, 'USD'); assert.equal(t.gbpGross, null);
  assert.match(t.isin, /^US/);
  assert.equal(r.cash, 1, 'the currency conversion is not a trade');
});

test('share plans: releases at market value, shares sold to cover, ESPP at market value', () => {
  const r = S.readFile('plan.csv', file('share-plan-history.csv'));
  assert.equal(r.layout, 'equity');
  assert.equal(r.dateOrder.order, 'mdy');
  const v = r.txns.find((t) => t.sub === 'vest');
  assert.equal(v.kind, 'buy'); assert.equal(v.ccy, 'USD'); close(v.gross, v.qty * v.price);
  const e = r.txns.find((t) => t.sub === 'espp');
  assert.match(e.note, /market value/);
  assert.ok(r.txns.some((t) => t.kind === 'sell' && t.qty === 27));
});

test('Coinbase-style histories: lines above the header, conversions, rewards and sends', () => {
  const r = S.readFile('cb.csv', file('crypto-exchange-transactions.csv'));
  assert.equal(r.layout, 'coinbase');
  assert.match(r.notes.join(' '), /2 lines above the header/);
  const conv = r.txns.filter((t) => /Convert/.test(t.note));
  assert.deepEqual(conv.map((t) => [t.kind, t.ticker]), [['sell', 'ETH'], ['buy', 'BTC']]);
  close(conv[0].gbpGross, conv[1].gbpGross);
  assert.ok(r.txns.some((t) => t.sub === 'reward'));
  assert.ok(r.txns.some((t) => t.kind === 'transfer-out'));
});

test('Hargreaves Lansdown-style statements: the trade in the description, pence', () => {
  const r = S.readFile('hl.csv', file('older-broker-statement.csv'));
  assert.equal(r.layout, 'hl');
  const b = r.txns.find((t) => t.kind === 'buy');
  assert.equal(b.name, 'Fenwick Water plc'); assert.equal(b.qty, 150);
  assert.ok(r.txns.some((t) => t.kind === 'dividend'));
});

test('an ISA is recognised from the file name and left out', () => {
  const r = S.readFile('isa-2024-2026.csv', file('isa-2024-2026.csv'));
  assert.equal(r.layout, 'freetrade'); assert.equal(r.account.type, 'ISA'); assert.equal(r.account.taxFree, true);
  assert.equal(S.readFile('visa-card.csv', 'Date,Type,Ticker,Quantity,Price\n2025-01-02,Buy,ABC,1,1').account.type, 'GIA');
});

test('exchange rates: a Bank of England download, HMRC monthly rates, and the day\'s rate', () => {
  const boe = S.readFile('boe.csv', file('boe-usd-daily-rates.csv'));
  assert.equal(boe.kind, 'rates'); assert.deepEqual(boe.currencies, ['USD']);
  const rates = boe.rates;
  const fri = S.lookupRate(rates, 'USD', '2025-03-07'), sat = S.lookupRate(rates, 'USD', '2025-03-08');
  assert.equal(sat.rate, fri.rate, 'a weekend uses the Friday rate');
  assert.equal(S.lookupRate(rates, 'USD', '2022-06-01'), null, 'no rate a long way from the file');
  const hm = S.readFile('hmrc.csv', messy('hmrc-monthly-rates.csv'));
  assert.equal(hm.kind, 'rates'); assert.equal(hm.rateCount, 6);
  const feb = S.lookupRate(hm.rates, 'EUR', '2025-02-27');
  assert.ok(feb && feb.ranged);
  assert.equal(S.lookupRate(hm.rates, 'USD', '2025-04-02'), null);
});

test('a holdings statement takes its date from the file name', () => {
  const r = S.readFile('gia-main-positions-2026-11-30.csv', file('gia-main-positions-2026-11-30.csv'));
  assert.equal(r.kind, 'holdings'); assert.equal(r.statementDate, '2026-11-30'); assert.equal(r.holdings.length, 3);
});

test('a hand-kept log: title line, blank rows, pound signs, a bad date and a total line', () => {
  const r = S.readFile('my-crypto-log.csv', file('my-crypto-log.csv'));
  assert.equal(r.layout, 'generic');
  assert.equal(r.txns.length, 4);
  assert.deepEqual(r.skipped.map((s) => s.reason), ['date "sometime in March" could not be read', 'a total or balance line, not a transaction']);
  assert.ok(r.txns.every((t) => t.cls === 'crypto'));
});

test('European layout: semicolons, decimal commas and the currency in an unnamed column', () => {
  const r = S.readFile('eu.csv', messy('european-broker-semicolons.csv'));
  assert.equal(r.txns.length, 2);
  const [b, s] = r.txns;
  assert.equal(b.kind, 'buy'); assert.equal(s.kind, 'sell');
  assert.equal(b.ccy, 'USD'); close(b.price, 87.02); close(b.gbpFees, 2);
  assert.ok(Math.abs(b.gbpGross - 2657.9) < 0.05);
});

test('US dates and a currency named in the heading', () => {
  const r = S.readFile('us.csv', messy('us-dates-signed-quantities.csv'));
  assert.equal(r.dateOrder.order, 'mdy');
  assert.deepEqual(r.txns.map((t) => t.kind), ['buy', 'buy', 'sell']);
  assert.ok(r.txns.every((t) => t.ccy === 'USD' && t.gbpGross === null));
  const run = S.run({ files: [{ name: 'us.csv', text: messy('us-dates-signed-quantities.csv') }] }, { asOf: '2026-12-04' });
  assert.ok(run.problems.some((p) => p.level === 'block' && p.ccy === 'USD'));
  const fixed = S.run({ files: [{ name: 'us.csv', text: messy('us-dates-signed-quantities.csv') }], manual: { fx: { USD: 1.25 } } }, { asOf: '2026-12-04' });
  assert.equal(fixed.match.disposals.length, 1);
  assert.ok(fixed.problems.some((p) => /single rate you typed/.test(p.text)));
});

test('columns it does not know can be chosen by hand', () => {
  const r = S.readFile('u.csv', messy('unknown-columns.csv'));
  assert.ok(r.error);
  const m = S.readFile('u.csv', messy('unknown-columns.csv'), { mapping: { date: 'When', side: 'What', asset: 'Thing', qty: 'How many', price: 'Each' } });
  assert.equal(m.error, undefined); assert.equal(m.txns.length, 2);
  assert.deepEqual(m.txns.map((t) => t.kind), ['buy', 'sell']);
});

test('files that are not CSV get a plain message', () => {
  assert.match(S.readFile('x.csv', messy('saved-as-xlsx-by-mistake.csv')).error, /Excel workbook or zip file/);
  assert.match(S.readFile('e.csv', '').error, /empty/);
  assert.match(S.readFile('n.csv', 'hello\nworld\n').error, /No header row/);
});

test('repeated trades: once within an account, twice across two brokers, both if you say so', () => {
  const line = '2025-05-01,Buy,ABC,10,5';
  const same = S.run({ files: [{ name: 'a-2024.csv', text: 'Date,Type,Ticker,Quantity,Price,Account\n' + line + ',Main\n' }, { name: 'a-2025.csv', text: 'Date,Type,Ticker,Quantity,Price\n' + line + '\n' }] }, { asOf: '2026-12-04' });
  assert.equal(same.ledger.duplicates.length, 1, 'a hand-kept log repeating a line counts once');
  const t212 = file('gia-main-2023-2025.csv').split('\r\n');
  const row = t212.find((l) => /Market buy.*HBRL/.test(l));
  const other = row.replace(/EOF\d+/, '');
  const two = S.run({ files: [{ name: 'broker-a.csv', text: t212[0] + '\r\n' + row + '\r\n' }, { name: 'broker-b-statement.csv', text: t212[0] + '\r\n' + other + '\r\n' }],
    accounts: { 'broker-b-statement.csv': { label: 'Another broker' } } }, { asOf: '2026-12-04' });
  assert.equal(two.ledger.duplicates.length, 0, 'identical trades in two real accounts both count');
  const p = { files: [{ name: 'x-2024.csv', text: t212[0] + '\r\n' + row + '\r\n' }, { name: 'x-2025.csv', text: t212[0] + '\r\n' + row + '\r\n' }] };
  const r1 = S.run(p, { asOf: '2026-12-04' });
  assert.equal(r1.ledger.duplicates.length, 1);
  p.manual = { keep: { [r1.ledger.duplicates[0].txn.id]: true } };
  assert.equal(S.run(p, { asOf: '2026-12-04' }).ledger.duplicates.length, 0);
});

test('a holding with no ticker joins the one whose name matches', () => {
  const r = S.run(sample, { asOf: sample.asOf });
  const fen = Object.values(r.ledger.assets).filter((a) => /Fenwick/.test(a.name));
  assert.equal(fen.length, 1);
  assert.ok(S.nameSimilarity('Harbour Rail plc Ordinary 10p', 'HARBOUR RAIL PLC') >= 0.75);
  assert.ok(S.nameSimilarity('Constructor Group', 'Constructor Group') === 1);
});

test('Excel workbooks: every visible sheet, dates from date-formatted cells, pence and charges', async () => {
  const fs = require('fs'), path = require('path');
  const bytes = fs.readFileSync(path.join(__dirname, '..', 'data', 'messy', 'broker-download.xlsx'));
  assert.equal(S.isZip(bytes), true);
  const sheets = await S.xlsxToCsv(bytes);
  assert.deepEqual(sheets.map((s) => s.sheet), ['Transactions', 'Holdings'], 'the hidden sheet is left out');
  assert.equal(S.sheetFileName('broker-download.xlsx', 'Holdings', 2), 'broker-download (Holdings).csv');
  const t = S.readFile('broker-download (Transactions).csv', sheets[0].csv);
  assert.equal(t.layout, 'generic');
  assert.deepEqual(t.txns.map((x) => [x.date, x.kind]), [['2024-07-02', 'buy'], ['2025-01-14', 'buy'], ['2025-11-04', 'sell']]);
  assert.ok(t.txns.every((x) => x.price < 10 && x.gbpFees > 9), 'pence prices and the charges column');
  assert.match(t.skipped[0].reason, /total/);
  const h = S.readFile('broker-download (Holdings).csv', sheets[1].csv);
  assert.equal(h.kind, 'holdings');
  const run = S.run({ files: [{ name: 'broker-download (Transactions).csv', text: sheets[0].csv }, { name: 'broker-download (Holdings).csv', text: sheets[1].csv }] }, { asOf: '2026-12-04' });
  assert.equal(run.match.disposals.length, 1);
  assert.equal(run.reconcile[0].ok, true);
  await assert.rejects(S.xlsxToCsv(Buffer.from('PK\x03\x04 not really a zip')), /zip/);
});

test('"Purchase" is a purchase, except in a share plan where it is an ESPP purchase', () => {
  assert.equal(S.readFile('t.csv', 'Date,Type,Ticker,Quantity,Price\n2025-01-02,Purchase,ABC,1,1\n').txns[0].sub, '');
  const plan = S.readFile('plan.csv', file('share-plan-history.csv'));
  assert.equal(plan.txns.filter((t) => t.sub === 'espp').length, 6);
});

test('the broker\'s own result is read from Trading 212, Interactive Brokers and any Result column', () => {
  const t = S.readFile('a.csv', file('gia-main-2025-2026.csv'));
  const sell = t.txns.find((x) => x.kind === 'sell');
  assert.ok(sell.broker !== null); assert.equal(sell.brokerCcy, 'GBP');
  const ib = S.readFile('ibkr.csv', file('ibkr-activity-2024-2026.csv'));
  const ibs = ib.txns.filter((x) => x.kind === 'sell');
  assert.ok(ibs.every((x) => x.brokerCcy === 'USD' && x.broker !== null));
  const g = S.readFile('g.csv', 'Date,Type,Ticker,Quantity,Price,Realised P/L (GBP)\n2025-01-02,Buy,ABC,10,1,\n2025-03-03,Sell,ABC,10,2,9.50\n');
  assert.equal(g.txns[1].broker, 9.5);
  const r = S.run({ files: [{ name: 'g.csv', text: 'Date,Type,Ticker,Quantity,Price,Fees,Realised P/L (GBP)\n2025-01-02,Buy,ABC,10,1,1,\n2025-01-09,Buy,ABC,10,1,,\n2025-03-03,Sell,ABC,10,2,,10\n2025-03-20,Buy,ABC,5,3,,\n' }] }, { asOf: '2026-12-04' });
  const d = r.match.disposals[0];
  assert.equal(d.broker, 10);
  assert.equal(d.brokerWhy.rules, -9.75);   // 5 matched at £3 a share 17 days later instead of the £1.05 pool average
  assert.equal(d.brokerWhy.rest, -0.5);     // the £1 fee is half in this sale's cost
  assert.ok(d.brokerWhy.reasons.some((x) => /30-day/.test(x)) && d.brokerWhy.reasons.some((x) => /stamp duty/.test(x)));
});

test('daily rates fetched on request: only a currency and whole years go out, and the answer is an ordinary rates file', () => {
  const { loadModel: lm, project: pj } = require('./helpers');
  const S = lm();
  const req = S.ratesRequest('usd', ['2024-01-02', '2023-12-27'], '2026-12-22');
  assert.equal(req.url, 'https://api.frankfurter.dev/v2/rates?from=2022-12-22&to=2024-12-31&base=GBP&quotes=USD&providers=boe');
  assert.equal(S.ratesRequest('USD', ['2026-03-02'], '2026-12-22').to, '2026-12-22');
  assert.equal(S.ratesRequest('GBP', ['2024-01-02'], '2026-12-22'), null);
  assert.equal(S.ratesRequest('USD', [], '2026-12-22'), null);
  assert.equal(S.ratesRequest('U&x', ['2024-01-02'], '2026-12-22'), null);
  // Real rows from the service: no row for the Christmas and New Year bank holidays.
  const rows = [['2023-12-22', 1.2716], ['2023-12-27', 1.2789], ['2023-12-29', 1.2747], ['2024-01-02', 1.2625]].map((x) => ({ date: x[0], base: 'GBP', quote: 'USD', rate: x[1] }));
  const file = S.ratesAnswer(req, rows.concat([{ date: '2024-01-03', base: 'EUR', quote: 'USD', rate: 1.1 }, { date: '=1', base: 'GBP', quote: 'USD', rate: 1 }, null]));
  assert.equal(file.count, 4);
  const read = S.readFile(file.name, file.text, {});
  assert.equal(read.kind, 'rates');
  assert.equal(read.rateCount, 4);
  assert.equal(S.lookupRate(read.rates, 'USD', '2024-01-01').rate, 1.2747);
  for (const bad of [null, {}, [], { status: 422, message: 'invalid currency: ABC' }]) assert.equal(S.ratesAnswer(req, bad), null);
});
