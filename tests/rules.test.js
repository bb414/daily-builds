// The share matching rules and the tax-year working, checked against figures worked out by hand.
'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { loadModel, project } = require('./helpers');
const S = loadModel();

function sales(lines, extra) { return S.run(project(lines, extra), { asOf: '2026-12-04' }).match.disposals; }
const close = (a, b, msg) => assert.ok(Math.abs(a - b) < 0.005, (msg || '') + ' expected ' + b + ' got ' + a);

test('a sale is matched first with shares bought the same day', () => {
  const d = sales(['2025-05-01,Buy,ABC,100,1', '2025-05-01,Sell,ABC,40,1.5']);
  assert.equal(d.length, 1);
  assert.deepEqual(d[0].matches.map((m) => m.rule), ['same-day']);
  close(d[0].allowable, 40); close(d[0].gain, 20);
});

test('the pool is at average cost and fees are allowable', () => {
  const d = sales(['2025-05-01,Buy,ABC,100,1.5,5', '2025-06-02,Buy,ABC,50,2', '2025-08-01,Sell,ABC,60,2.5,2']);
  assert.equal(d[0].matches[0].rule, 'pool');
  close(d[0].matches[0].cost, 102);            // 60 x (255 / 150)
  close(d[0].allowable, 104); close(d[0].gain, 46);
});

test('shares bought in the 30 days after a sale are matched before the pool', () => {
  const d = sales(['2025-05-01,Buy,ABC,100,1', '2025-06-02,Sell,ABC,50,2', '2025-06-12,Buy,ABC,20,2.5']);
  assert.deepEqual(d[0].matches.map((m) => [m.rule, m.qty]), [['30-day', 20], ['pool', 30]]);
  close(d[0].allowable, 80); close(d[0].gain, 20);
});

test('a purchase on day 30 is matched and one on day 31 is not', () => {
  const on30 = sales(['2025-05-01,Buy,ABC,100,1', '2025-06-02,Sell,ABC,10,2', '2025-07-02,Buy,ABC,10,3']);
  assert.equal(on30[0].matches[0].rule, '30-day');
  const on31 = sales(['2025-05-01,Buy,ABC,100,1', '2025-06-02,Sell,ABC,10,2', '2025-07-03,Buy,ABC,10,3']);
  assert.deepEqual(on31[0].matches.map((m) => m.rule), ['pool']);
});

test('the earlier sale has first claim on a later purchase', () => {
  const d = sales(['2025-01-06,Buy,ABC,100,1', '2025-03-03,Sell,ABC,10,2', '2025-03-10,Sell,ABC,10,2', '2025-03-20,Buy,ABC,15,3']);
  assert.deepEqual(d[0].matches.map((m) => [m.rule, m.qty]), [['30-day', 10]]);
  assert.deepEqual(d[1].matches.map((m) => [m.rule, m.qty]), [['30-day', 5], ['pool', 5]]);
});

test('the same-day rule comes before an earlier sale\'s 30-day claim', () => {
  const d = sales(['2025-01-06,Buy,ABC,100,1', '2025-03-03,Sell,ABC,10,2', '2025-03-10,Buy,ABC,10,3', '2025-03-10,Sell,ABC,10,3']);
  assert.deepEqual(d[0].matches.map((m) => m.rule), ['pool']);
  assert.deepEqual(d[1].matches.map((m) => m.rule), ['same-day']);
});

test('several trades on one day count as one purchase or one sale', () => {
  const d = sales(['2025-01-06,Buy,ABC,10,1', '2025-01-06,Buy,ABC,10,2', '2025-02-03,Sell,ABC,5,3', '2025-02-03,Sell,ABC,5,4']);
  assert.equal(d.length, 1);
  close(d[0].qty, 10); close(d[0].proceeds, 35); close(d[0].allowable, 15);
});

test('a split changes the number of shares in the pool but not its cost', () => {
  const d = sales(['2025-01-06,Buy,ABC,10,100', '2025-03-03,Split,ABC,4:1,', '2025-04-01,Sell,ABC,20,30']);
  close(d[0].qty, 20); close(d[0].allowable, 500); close(d[0].gain, 100);
});

test('a 30-day match works across a split', () => {
  const r = S.run(project(['2025-01-06,Buy,ABC,10,100', '2025-03-03,Sell,ABC,5,120', '2025-03-10,Split,ABC,2:1,', '2025-03-20,Buy,ABC,10,65']), { asOf: '2026-12-04' });
  const d = r.match.disposals[0];
  assert.deepEqual(d.matches.map((m) => [m.rule, m.qty]), [['30-day', 5]]);
  close(d.allowable, 650); close(d.gain, -50);
  const pool = Object.values(r.match.byAsset)[0].pool;
  close(pool.qty, 20); close(pool.cost, 1000);
});

test('selling more than the files hold is flagged, not guessed', () => {
  const r = S.run(project(['2025-05-01,Buy,ABC,4,1', '2025-06-02,Sell,ABC,10,5']), { asOf: '2026-12-04' });
  const d = r.match.disposals[0];
  close(d.short, 6); close(d.proceeds, 20); close(d.allowable, 4); close(d.gain, 16);
  assert.ok(r.problems.some((p) => p.level === 'block' && /more than your files show/.test(p.text)));
  assert.ok(r.years['2025-26'].incomplete.length > 0);
});

test('an opening position fills the gap before the first export', () => {
  const r = S.run(project(['2025-06-02,Sell,ABC,10,5'], { manual: { openings: [{ ticker: 'ABC', date: '2020-01-06', qty: 10, cost: 25 }] } }), { asOf: '2026-12-04' });
  const d = r.match.disposals[0];
  assert.equal(d.short, 0); close(d.gain, 25);
});

test('tax years run from 6 April to 5 April', () => {
  assert.equal(S.taxYearOf('2026-04-05'), '2025-26');
  assert.equal(S.taxYearOf('2026-04-06'), '2026-27');
  assert.equal(S.filingDeadline('2025-26'), '2027-01-31');
  assert.equal(S.taxYearOf('2000-01-01'), '1999-00');
});

function fake(year, date, gain, proceeds, cls) {
  return { taxYear: year, date, gain, proceeds: proceeds || Math.max(gain, 0) + 1000, allowable: (proceeds || Math.max(gain, 0) + 1000) - gain, cls: cls || 'share', matches: [], ruleEffect: 0, short: 0, asset: 'X', n: 1 };
}
const NOLEDGER = { dividends: [], fxNeeded: {} };

test('gains in the basic rate band are taxed at 18% and the rest at 24% from 2025-26', () => {
  const y = S.summariseYears([fake('2025-26', '2025-09-01', 23000, 30000)], NOLEDGER, { income: 34000 })['2025-26'];
  close(y.taxable, 20000);
  close(y.tax.band, 37700 - (34000 - 12570));
  close(y.tax.total, 16270 * 0.18 + 3730 * 0.24);
  assert.equal(y.mustReport, true);
});

test('the personal allowance tapers away above £100,000', () => {
  const rules = S.rulesFor('2025-26').rules;
  assert.equal(S.personalAllowance(rules, 99000), 12570);
  assert.equal(S.personalAllowance(rules, 110000), 7570);
  assert.equal(S.personalAllowance(rules, 125140), 0);
  const y = S.summariseYears([fake('2025-26', '2025-09-01', 13000)], NOLEDGER, { income: 130000 })['2025-26'];
  close(y.tax.total, 10000 * 0.24);
});

test('a band extension for pension contributions keeps more at the lower rate', () => {
  const base = S.summariseYears([fake('2025-26', '2025-09-01', 13000)], NOLEDGER, { income: 48000 })['2025-26'];
  const ext = S.summariseYears([fake('2025-26', '2025-09-01', 13000)], NOLEDGER, { income: 48000, bandExtension: 5000 })['2025-26'];
  close(base.tax.band, 37700 - 35430);
  close(ext.tax.total - base.tax.total, -5000 * 0.06);
});

test('losses brought forward are used only down to the allowance', () => {
  const y = S.summariseYears([fake('2025-26', '2025-09-01', 4000)], NOLEDGER, { lossesBefore: 5000 })['2025-26'];
  close(y.bfUsed, 1000); close(y.taxable, 0); close(y.cf, 4000);
  assert.equal(y.mustReport, true);
  assert.match(y.reasons[0].text, /no tax/);
});

test('losses in the year are set against gains in full, even if that wastes the allowance', () => {
  const y = S.summariseYears([fake('2025-26', '2025-09-01', 2000), fake('2025-26', '2025-10-01', -1500)], NOLEDGER, {})['2025-26'];
  close(y.net, 500); close(y.taxable, 0); close(y.cf, 0); close(y.aeaLeft, 2500);
});

test('a net loss carries forward through the years and must be claimed within four years', () => {
  const ys = S.summariseYears([fake('2024-25', '2024-09-01', -800), fake('2025-26', '2025-09-01', 5000)], NOLEDGER, {});
  close(ys['2024-25'].cf, 800);
  assert.match(ys['2024-25'].reasons.map((r) => r.text).join(' '), /5 April 2029/);
  close(ys['2025-26'].bf, 800); close(ys['2025-26'].bfUsed, 800); close(ys['2025-26'].taxable, 1200); close(ys['2025-26'].cf, 0);
});

test('years with no sales in between still pass losses on', () => {
  const ys = S.summariseYears([fake('2022-23', '2022-09-01', -800), fake('2025-26', '2025-09-01', 3500)], NOLEDGER, {});
  assert.deepEqual(Object.keys(ys), ['2022-23', '2023-24', '2024-25', '2025-26']);
  close(ys['2025-26'].bfUsed, 500); close(ys['2025-26'].cf, 300);
});

test('selling over £50,000 means reporting even with a small gain', () => {
  const y = S.summariseYears([fake('2025-26', '2025-09-01', 100, 60000)], NOLEDGER, {})['2025-26'];
  assert.equal(y.mustReport, false);
  assert.ok(y.reasons.some((r) => r.must === 'sa' && /£50,000/.test(r.text)));
});

test('2024-25: the rate change on 30 October is handled the cheapest way', () => {
  const rules = S.rulesFor('2024-25').rules;
  function brute(A, B, D, band) {
    D = Math.min(A + B, D);
    let best = Infinity;
    for (let dA = Math.max(0, D - B); dA <= Math.min(D, A) + 1e-9; dA += 5) {
      const tA = A - dA, tB = B - (D - dA);
      for (let rA = 0; rA <= Math.min(band, tA) + 1e-9; rA += 5) {
        const rB = Math.min(band - rA, tB);
        best = Math.min(best, rA * 0.10 + (tA - rA) * 0.20 + rB * 0.18 + (tB - rB) * 0.24);
      }
    }
    return best;
  }
  [[3000, 2500, 3500, 1000], [5000, 8000, 3000, 2000], [10000, 0, 3000, 50000], [0, 9000, 4000, 1000], [6000, 6000, 3000, 0], [2000, 7000, 3000, 4000]].forEach(([A, B, D, band]) => {
    close(S.cgtDue(rules, A, B, D, band).tax, brute(A, B, D, band), JSON.stringify([A, B, D, band]));
  });
  const y = S.summariseYears([fake('2024-25', '2024-09-01', 2000), fake('2024-25', '2024-12-01', 4000)], NOLEDGER, { income: 60000 })['2024-25'];
  close(y.gainsBefore, 2000); close(y.gainsAfter, 4000);
  close(y.tax.total, 2000 * 0.20 + 1000 * 0.24); // the allowance goes against the gains taxed at 24% first
});

test('earlier years use their own allowance and rates', () => {
  const y = S.summariseYears([fake('2022-23', '2022-09-01', 15000)], NOLEDGER, { income: 60000 })['2022-23'];
  close(y.taxable, 2700); close(y.tax.total, 540);
  const later = S.summariseYears([fake('2031-32', '2031-09-01', 4000)], NOLEDGER, {})['2031-32'];
  assert.match(later.rulesAssumed, /not set yet/);
});

test('shares to sell to use the allowance', () => {
  const r = S.sharesForGain({ qty: 1000, avg: 2, cls: 'share' }, 5, 3000, 0, 0);
  assert.equal(r.qty, 1000); assert.equal(r.all, true);
  const r2 = S.sharesForGain({ qty: 5000, avg: 2, cls: 'share' }, 5, 3000, 10, 0);
  assert.equal(r2.qty, 1003); close(r2.gain, 1003 * 3 - 10);
  const r3 = S.sharesForGain({ qty: 50, avg: 8, cls: 'share' }, 5, 3000, 0, 0);
  assert.equal(r3.loss, true); close(r3.gain, -150);
  const c = S.sharesForGain({ qty: 0.5, avg: 30000, cls: 'crypto' }, 70000, 3000, 0, 0);
  assert.ok(c.qty > 0.0749 && c.qty <= 0.075);
});
