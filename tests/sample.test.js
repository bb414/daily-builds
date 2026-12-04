// The worked sample, end to end, and everything the app hands back.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadModel, sampleProject, project } = require('./helpers');
const S = loadModel();
const sample = sampleProject();
const R = S.run(sample, { asOf: sample.asOf });
const close = (a, b) => assert.ok(Math.abs(a - b) < 0.005, 'expected ' + b + ' got ' + a);
const sale = (name, date) => R.match.disposals.find((d) => d.assetName.indexOf(name) >= 0 && d.date === date);

test('the sample reads every file and counts each trade once', () => {
  assert.equal(R.counts.files, 11);
  assert.equal(R.counts.trades, 110);
  assert.equal(R.counts.disposals, 25);
  assert.equal(R.counts.duplicates, 7);
  assert.equal(R.counts.taxFree, 3);
  assert.equal(R.counts.blocks, 0);
  assert.equal(R.counts.skipped, 2);
});

test('2025-26: the figures for the return', () => {
  const y = R.years['2025-26'];
  assert.equal(y.disposals, 12);
  close(y.gains, 5391.03); close(y.losses, 813.57); close(y.net, 4577.46);
  close(y.taxable, 1577.46); close(y.tax.total, 283.94);
  close(y.accIncome, 128.27);
  assert.equal(y.mustReport, true);
  assert.equal(y.deadline, '2027-01-31');
  assert.deepEqual(Object.keys(y.categories).sort(), ['crypto', 'shares']);
  assert.equal(y.categories.shares.count + y.categories.crypto.count, 12);
  assert.equal(R.focusYear, '2025-26');
  assert.match(S.headline(R, true), /£1,577\.46.*£283\.94.*31 January 2027/);
});

test('the share-plan sale is caught by the ESPP purchase and the release after it', () => {
  const d = sale('Larkspur', '2025-08-20');
  assert.deepEqual(d.matches.map((m) => [m.rule, m.date, m.qty]), [['30-day', '2025-08-29', 25], ['30-day', '2025-09-15', 33], ['pool', '', 62]]);
  assert.ok(d.poolOnlyGain > d.gain, 'the rule moved gain off this sale');
});

test('shares sold to cover tax are matched with the release the same day', () => {
  const d = sale('Larkspur', '2025-09-15');
  assert.deepEqual(d.matches.map((m) => m.rule), ['same-day']);
  assert.ok(Math.abs(d.gain) < 10);
});

test('a monthly fund purchase a week after a sale is matched first', () => {
  const d = sale('Meridian', '2026-01-08');
  assert.equal(d.matches[0].rule, '30-day'); assert.equal(d.matches[0].date, '2026-01-15');
});

test('buying back in the ISA is not caught by the 30-day rule', () => {
  const d = sale('Harbour Rail', '2026-02-10');
  assert.deepEqual(d.matches.map((m) => m.rule), ['pool']);
});

test('one pool across two brokers and a 4-for-1 split', () => {
  const k = R.match.byAsset[Object.keys(R.match.byAsset).find((x) => /US4985731045/.test(x))];
  assert.equal(k.splits.length, 1); assert.equal(k.splits[0].ratio, 4);
  close(k.pool.qty, 80);
  assert.ok(R.ledger.duplicates.some((d) => d.txn.kind === 'split'), 'the split is in both brokers\' files and counted once');
});

test('the opening position covers the old shares sold from the older account', () => {
  const d = sale('Fenwick', '2025-07-22');
  assert.equal(d.short, 0); close(d.qty, 400);
});

test('the holdings statement agrees with the files', () => {
  assert.equal(R.reconcile.length, 1);
  assert.equal(R.reconcile[0].account, 'Trading 212 general account');
  assert.equal(R.reconcile[0].ok, true);
});

test('regular purchases are spotted and the plan warns about the next release', () => {
  const kinds = R.regular.map((g) => [g.label, g.every]);
  assert.deepEqual(kinds.sort(), [['regular purchase', 'month'], ['share-plan release', 'quarter']]);
  const lr = R.regular.find((g) => g.every === 'quarter');
  assert.equal(lr.next[0], '2026-12-15');
  assert.equal(R.plan.results.length, 1);
  const d = R.plan.results[0];
  close(d.gain, 0); assert.ok(d.ifPool < -100, 'without the release it would have been a loss');
  assert.ok(R.plan.warnings.some((w) => w.kind === 'regular'));
  assert.equal(R.plan.planYear, '2026-27');
});

test('the computation CSV adds up to the year\'s gains and losses', () => {
  const csv = S.computationCSV(R.match.disposals, '2025-26');
  const rows = S.parseCSV(csv).rows.map((r) => r.cells);
  const h = rows[0];
  const gi = h.indexOf('Gain or loss (GBP)');
  let g = 0, l = 0;
  rows.slice(1).forEach((r) => { if (r[gi] !== '') { const v = parseFloat(r[gi]); if (v >= 0) g += v; else l -= v; } });
  close(g, R.years['2025-26'].gains); close(l, R.years['2025-26'].losses);
  const matches = R.match.disposals.filter((d) => d.taxYear === '2025-26').reduce((s, d) => s + d.matches.length, 0);
  assert.equal(rows.length - 1, matches);
  assert.ok(!/'-?\d/.test(csv), 'no apostrophes in front of numbers');
});

test('the pool CSV and the clean ledger can be read back', () => {
  const pool = S.parseCSV(S.poolCSV(R.match)).rows;
  assert.ok(pool.length > 100);
  const ledgerCsv = S.ledgerCSV(R.ledger, R.match);
  const again = S.run({ files: [{ name: 'section-104-ledger.csv', text: ledgerCsv }], manual: {}, person: sample.person }, { asOf: sample.asOf });
  assert.equal(again.match.disposals.length, R.match.disposals.length);
  close(again.years['2025-26'].net, R.years['2025-26'].net);
});

test('the summary text and the calendar', () => {
  const t = S.summaryText(R, '2025-26');
  assert.match(t, /Number of disposals: 10/);
  assert.match(t, /Taxable gain £1,577\.46/);
  const ev = S.remindersFor(R, '2025-26').concat(S.planReminders(R));
  const ics = S.icsFile(ev, '20261204T090000Z');
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, ev.length);
  assert.match(ics, /DTSTART;VALUE=DATE:20270131/);
  assert.ok(ics.split('\r\n').every((l) => l.length <= 75));
  assert.match(ics, /^BEGIN:VCALENDAR\r\n/); assert.match(ics, /END:VCALENDAR\r\n$/);
});

test('a project file opens again with the same result', () => {
  const back = S.readProject(S.projectFile(sample));
  assert.ok(back.project);
  const again = S.run(Object.assign(back.project, { asOf: sample.asOf }), { asOf: sample.asOf });
  assert.deepEqual(S.digest(again), S.digest(R));
  assert.match(S.readProject('{"a":1}').error, /not a Section 104 project/);
  assert.match(S.readProject('not json').error, /not valid JSON/);
});

test('the same files always give the same answer', () => {
  assert.deepEqual(S.digest(S.run(sample, { asOf: sample.asOf })), S.digest(R));
});

test('a large export is quick', () => {
  const lines = [];
  for (let i = 0; i < 6000; i++) {
    const d = new Date(Date.UTC(2021, 0, 4) + Math.floor(i / 4) * 86400000).toISOString().slice(0, 10);
    lines.push(d + ',' + (i % 5 === 4 ? 'Sell' : 'Buy') + ',T' + (i % 12) + ',' + (5 + (i % 7)) + ',' + (10 + (i % 13)));
  }
  const t0 = Date.now();
  const r = S.run(project(lines), { asOf: '2026-12-04' });
  const ms = Date.now() - t0;
  assert.ok(r.match.disposals.length > 500);
  assert.ok(ms < 4000, 'took ' + ms + ' ms');
});

test('accumulation fund income is added to the pool cost on each ex-dividend date', () => {
  const k = Object.keys(R.match.byAsset).find((x) => /MGEI/.test(x));
  const inc = R.match.byAsset[k].ledger.filter((e) => e.what === 'income');
  assert.equal(inc.length, 7);
  inc.forEach((e) => assert.ok(e.cost > 0 && /accumulation income/.test(e.note)));
  const first = inc[0];
  close(first.cost, Math.round(first.poolQty * 0.024 * 100) / 100);
});

test('a share exchange carries the pool over to the new holding', () => {
  const p = project(['2024-01-08,Buy,OLD,100,2', '2025-03-03,Sell,NEW,30,1.5'],
    { manual: { reorgs: [{ from: 'T:OLD', toTicker: 'NEW', toName: 'New Holdings plc', date: '2025-01-06', ratio: 0.5 }] } });
  const r = S.run(p, { asOf: '2026-12-04' });
  assert.equal(r.match.disposals.length, 1);
  const d = r.match.disposals[0];
  assert.equal(d.short, 0);
  close(d.allowable, 120);                 // 30 of the 50 new shares carry 30/50 of the £200 cost
  close(d.gain, 45 - 120);
  assert.ok(r.ledger.decisions.some((x) => /became/.test(x.text)));
  const led = Object.values(r.match.byAsset)[0].ledger;
  assert.ok(led.some((e) => e.what === 'exchange'));
});

test('income typed in by hand, as a total or per unit', () => {
  const base = ['2024-01-08,Buy,FUND,1000,1', '2025-06-02,Sell,FUND,1000,1.2'];
  const total = S.run(project(base, { manual: { income: [{ asset: 'T:FUND', date: '2024-08-01', amount: 25 }] } }), { asOf: '2026-12-04' });
  close(total.match.disposals[0].gain, 200 - 25);
  const per = S.run(project(base, { manual: { income: [{ asset: 'T:FUND', date: '2024-08-01', perUnit: 0.031 }] } }), { asOf: '2026-12-04' });
  close(per.match.disposals[0].gain, 200 - 31);
});

test('the brokers\' own figures against the matching rules', () => {
  const bc = R.years['2025-26'].brokerCheck;
  assert.equal(bc.sales, 4);
  assert.ok(Math.abs(bc.diff) > 1);
  const hb = sale('Harbour Rail', '2024-09-12');
  assert.ok(hb.broker > hb.gain, 'the broker ignores the 30-day rule');
  assert.ok(hb.brokerWhy.reasons.some((x) => /30-day rules/.test(x)));
  const os = sale('Ostler', '2025-12-09');
  assert.ok(Math.abs(os.brokerWhy.diff) < 0.5, 'dollars at the right rates agree with first in, first out here');
  const csv = S.computationCSV(R.match.disposals, '2025-26');
  assert.match(csv.split('\r\n')[0], /Broker's own figure/);
});

test('the checklist before copying the figures', () => {
  const rd = S.readiness(R, '2025-26');
  assert.equal(rd.blocks, 0);
  assert.equal(rd.total, 11);
  assert.ok(rd.items.some((x) => x.level === 'warn' && /2 rows could not be read/.test(x.title)));
  assert.ok(rd.items.some((x) => x.level === 'ok' && /30 days after every sale/.test(x.title)));
  const cov = S.coverage(R.reads);
  const t212 = cov.find((c) => /Trading 212/.test(c.account));
  assert.equal(t212.files.length, 2); assert.equal(t212.gaps.length, 0);
  assert.equal(cov.find((c) => /Interactive/.test(c.account)).to, '2026-11-28', 'the statement period counts');
  // An export that stops a week after a sale is flagged; a gap between two exports is found.
  const one = S.run(project(['2025-01-06,Buy,ABC,100,1', '2025-03-03,Sell,ABC,10,2', '2025-03-10,Buy,ABC,1,2']), { asOf: '2026-12-04' });
  const items = S.readiness(one, '2024-25').items;
  assert.ok(items.some((x) => x.level === 'warn' && /30 days after 1 sale/.test(x.title)));
  assert.ok(items.some((x) => x.level === 'ok' && /No income needed/.test(x.title)), 'no taxable gain, so no income needed');
  const taxed = S.run(project(['2025-01-06,Buy,ABC,100,1', '2025-06-02,Sell,ABC,100,80']), { asOf: '2026-12-04' });
  assert.ok(S.readiness(taxed, '2025-26').items.some((x) => x.level === 'warn' && /No income given/.test(x.title)));
  const p = project(['2025-01-06,Buy,ABC,100,1', '2025-03-03,Sell,ABC,10,2', '2025-03-10,Buy,ABC,1,2']);
  p.files.push({ name: 'trades-later.csv', text: 'Date,Type,Ticker,Quantity,Price\n2025-09-01,Buy,ABC,1,2\n' });
  p.accounts = { 'trades-later.csv': { label: 'trades' } };
  const two = S.readiness(S.run(p, { asOf: '2026-12-04' }), '2024-25').items;
  assert.ok(two.some((x) => x.level === 'warn' && /1 gap/.test(x.title)));
});

test('a sale on the day of a share-plan release is caught by the same-day rule', () => {
  const p = JSON.parse(JSON.stringify(sample));
  p.plan.sales[0].date = '2026-12-15';
  const r = S.run(p, { asOf: p.asOf });
  close(r.plan.results[0].gain, 0);
  assert.ok(r.plan.warnings.some((w) => /on the day of this sale/.test(w.text) && /from 16 Dec 2026/.test(w.text)));
  p.plan.sales[0].date = '2026-12-16';
  const after = S.run(p, { asOf: p.asOf });
  assert.ok(after.plan.results[0].gain < -100, 'sold the day after the release, the loss stands');
});

test('two files in your own layout are two accounts, whatever their account column says', () => {
  const a = 'Date,Type,Ticker,Quantity,Price,Account\n2023-01-10,Buy,ABC,10,1,General account\n2023-06-20,Sell,ABC,5,2,General account\n';
  const b = 'Date,Type,Ticker,Quantity,Price,Account\n2025-03-15,Buy,ABC,10,1,General account\n2025-05-02,Sell,ABC,5,2,General account\n';
  const r = S.run({ files: [{ name: 'old-broker.csv', text: a }, { name: 'new-broker.csv', text: b }] }, { asOf: '2026-12-04' });
  assert.deepEqual(S.coverage(r.reads).map((c) => c.account).sort(), ['new-broker', 'old-broker']);
  assert.ok(S.readiness(r, '2023-24').items.some((x) => x.level === 'warn' && /30 days after 1 sale/.test(x.title)));
  const isa = S.readFile('mine.csv', 'Date,Type,Ticker,Quantity,Price,Account\n2025-01-02,Buy,ABC,1,1,Stocks and Shares ISA\n');
  assert.equal(isa.account.type, 'ISA'); assert.equal(isa.account.label, 'mine ISA');
});

test('cost-like columns that were not used get a note, comments do not', () => {
  const r = S.readFile('log.csv', 'Date,Type,Ticker,Quantity,Price,Comments,Cost basis,Fees & Comm\n2025-01-02,Buy,ABC,1,1,x,1,0.5\n');
  assert.deepEqual(r.notes, []);
  assert.equal(r.txns[0].gbpFees, 0.5);
  const u = S.readFile('log.csv', 'Date,Type,Ticker,Quantity,Price,Platform charge\n2025-01-02,Buy,ABC,1,1,0.5\n');
  assert.ok(u.notes.some((n) => /Platform charge/.test(n)));
});

test('a price list is recognised and used for planning', () => {
  const p = JSON.parse(JSON.stringify(sample));
  p.files.push({ name: 'prices-2026-12-04.csv', text: require('fs').readFileSync(require('path').join(__dirname, '..', 'data', 'sample', 'prices-2026-12-04.csv'), 'utf8') });
  const r = S.run(p, { asOf: p.asOf });
  const pr = r.reads.find((x) => x.kind === 'prices');
  assert.equal(pr.error, undefined); assert.equal(pr.prices.length, 6);
  assert.equal(Object.keys(r.priceList).length, 6);
  assert.equal(r.counts.blocks, 0);
});

test('a price list in pence or pounds is read, one in dollars is left out', () => {
  const r = S.readFile('p.csv', 'Ticker,Price,Currency\nABC,40,USD\nDEF,410,GBX\nGHI,4.10,GBP\n');
  assert.deepEqual(r.prices.map((x) => [x.ticker, Math.round(x.price * 100) / 100]), [['DEF', 4.1], ['GHI', 4.1]]);
  assert.match(r.skipped[0].reason, /in USD/);
});
