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
  assert.equal(R.counts.files, 10);
  assert.equal(R.counts.disposals, 25);
  assert.equal(R.counts.duplicates, 7);
  assert.equal(R.counts.taxFree, 3);
  assert.equal(R.counts.blocks, 0);
  assert.equal(R.counts.skipped, 2);
});

test('2025-26: the figures for the return', () => {
  const y = R.years['2025-26'];
  assert.equal(y.disposals, 12);
  close(y.gains, 5391.02); close(y.losses, 790.85); close(y.net, 4600.17);
  close(y.taxable, 1600.17); close(y.tax.total, 288.03);
  assert.equal(y.mustReport, true);
  assert.equal(y.deadline, '2027-01-31');
  assert.deepEqual(Object.keys(y.categories).sort(), ['crypto', 'shares']);
  assert.equal(y.categories.shares.count + y.categories.crypto.count, 12);
  assert.equal(R.focusYear, '2025-26');
  assert.match(S.headline(R, true), /£1,600\.17.*£288\.03.*31 January 2027/);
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
  const ledgerCsv = S.ledgerCSV(R.ledger);
  const again = S.run({ files: [{ name: 'section-104-ledger.csv', text: ledgerCsv }], manual: {}, person: sample.person }, { asOf: sample.asOf });
  assert.equal(again.match.disposals.length, R.match.disposals.length);
  close(again.years['2025-26'].net, R.years['2025-26'].net);
});

test('the summary text and the calendar', () => {
  const t = S.summaryText(R, '2025-26');
  assert.match(t, /Number of disposals: 10/);
  assert.match(t, /Taxable gain £1,600\.17/);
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
