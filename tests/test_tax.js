'use strict';
/* Income tax, NI, loans, pensions and minimum wage against HMRC's rules. */
const test = require('node:test');
const assert = require('node:assert/strict');
const { load } = require('./helpers');
const { M } = load();

test('tax codes are read in all the ways payslips print them', () => {
  const cases = [
    ['1257L', 'rUK', 'L', 1257, true],
    ['1257L M1', 'rUK', 'L', 1257, false],
    ['1257LW1', 'rUK', 'L', 1257, false],
    ['1257L X', 'rUK', 'L', 1257, false],
    ['1257l/m1', 'rUK', 'L', 1257, false],
    ['S1257L', 'S', 'L', 1257, true],
    ['C1257L', 'C', 'L', 1257, true],
    ['K475', 'rUK', 'K', 475, true],
    ['SK100 W1', 'S', 'K', 100, false],
    ['BR', 'rUK', 'BR', 0, true],
    ['SBR', 'S', 'BR', 0, true],
    ['D0', 'rUK', 'D0', 0, true],
    ['SD2', 'S', 'D2', 0, true],
    ['NT', 'rUK', 'NT', 0, true],
    ['0T M1', 'rUK', '0T', 0, false],
    ['1100M', 'rUK', 'L', 1100, true],
    ['1131N', 'rUK', 'L', 1131, true]
  ];
  for (const [txt, region, kind, num, cum] of cases) {
    const c = M.parseTaxCode(txt);
    assert.equal(c.valid, true, txt);
    assert.equal(c.region, region, txt);
    assert.equal(c.kind, kind, txt);
    assert.equal(c.number, num, txt);
    assert.equal(c.cumulative, cum, txt);
  }
  assert.equal(M.parseTaxCode('1257L M1').emergency, true);
  assert.equal(M.parseTaxCode('1257L').emergency, false);
  for (const bad of ['', 'hello', 'D2', 'L1257', 'K', '12.57L']) assert.equal(M.parseTaxCode(bad).valid, false, bad);
});

test('tax-free pay follows HMRC tables, including codes above 500', () => {
  assert.equal(M.week1Value(1257, 12), 104826); // month 1, code 1257: 214.92 + 2 x 416.67
  assert.equal(M.week1Value(1257, 52), 24192); // week 1: 49.60 + 2 x 96.16
  assert.equal(M.week1Value(500, 12), Math.ceil(500900 / 12)); // 1-500 rule
  assert.equal(M.week1Value(1000, 12), 41667 + Math.ceil(500900 / 12)); // remainder 0 becomes 500
  assert.equal(M.week1Value(501, 52), 9616 + Math.ceil(1900 / 52));
  assert.equal(M.week1Value(0, 12), 0);
});

test('cumulative PAYE matches the specification worked example', () => {
  const r = M.payeTax({ code: '1257L', freq: 'monthly', period: 1, pay: 300000, yearKey: '2026-27' });
  assert.equal(r.tax, 39020); // (3000 - 1048.26 = 1951 whole pounds) x 20%
  const r2 = M.payeTax({ code: '1257L', freq: 'monthly', period: 2, pay: 300000, prevPay: 300000, prevTax: 39020, yearKey: '2026-27' });
  assert.equal(r2.tax, 39040); // 6000 - 2096.52 = 3903 whole pounds: 780.60 due to date
  // A quiet month after a busy one refunds tax through pay
  const r3 = M.payeTax({ code: '1257L', freq: 'monthly', period: 3, pay: 20000, prevPay: 600000, prevTax: 78040, yearKey: '2026-27' });
  assert.ok(r3.tax < 0);
  assert.equal(r3.taxToDate, M.payeTax({ code: '1257L', freq: 'monthly', period: 3, pay: 620000, yearKey: '2026-27' }).taxToDate);
});

test('higher and Scottish bands are applied pro rata to the period', () => {
  // Month 1, £5,000: taxable 3951; basic band month 1 = 37700/12 = 3141.67 (test value 3142)
  const r = M.payeTax({ code: '1257L', freq: 'monthly', period: 1, pay: 500000, yearKey: '2026-27' });
  const basic = Math.trunc(377000000 / 12); // 1/10000 pounds
  const expect = Math.floor((Math.trunc(754000 * 100 / 12) + Math.trunc((3951 * 10000 - basic) * 40 / 100)) / 100);
  assert.equal(r.tax, expect);
  assert.equal(r.tax, 95206); // about a twelfth of the year's tax on £60,000
  // Scottish, month 1, £2,000: taxable 951 -> starter 19% to 330.58, basic 20% above
  const s = M.payeTax({ code: 'S1257L', freq: 'monthly', period: 1, pay: 200000, yearKey: '2026-27' });
  const sc1 = Math.trunc(3967 * 10000 / 12), sk1 = Math.trunc(3967 * 19 * 100 / 12);
  assert.equal(s.tax, Math.floor((sk1 + Math.trunc((951 * 10000 - sc1) * 20 / 100)) / 100));
});

test('BR, D0, NT, 0T and the 50% limit', () => {
  assert.equal(M.payeTax({ code: 'BR', freq: 'weekly', period: 24, pay: 28775, prevPay: 19575, prevTax: 3900, yearKey: '2026-27' }).tax, 9660 - 3900);
  assert.equal(M.payeTax({ code: 'BR W1', freq: 'weekly', period: 24, pay: 28775, yearKey: '2026-27' }).tax, 5740);
  assert.equal(M.payeTax({ code: 'D0', freq: 'monthly', period: 1, pay: 100050, yearKey: '2026-27' }).tax, 40000);
  assert.equal(M.payeTax({ code: 'SD1', freq: 'monthly', period: 1, pay: 100000, yearKey: '2026-27' }).tax, 42000);
  assert.equal(M.payeTax({ code: 'NT', freq: 'monthly', period: 1, pay: 500000, yearKey: '2026-27' }).tax, 0);
  assert.equal(M.payeTax({ code: '0T', freq: 'monthly', period: 1, pay: 100000, yearKey: '2026-27' }).tax, 20000);
  // K code: tax capped at half of pay
  const k = M.payeTax({ code: 'K5000', freq: 'monthly', period: 1, pay: 50000, yearKey: '2026-27' });
  assert.equal(k.tax, 25000);
});

test('emergency month 1 basis ignores earlier pay; week 53 is taxed on its own', () => {
  const m1 = M.payeTax({ code: '1257L M1', freq: 'monthly', period: 4, pay: 134520, prevPay: 182400, prevTax: 0, yearKey: '2026-27' });
  assert.equal(m1.tax, 5920);
  assert.equal(m1.basis, 'non-cumulative');
  const w53 = M.payeTax({ code: '1257L', freq: 'weekly', period: 53, pay: 50000, prevPay: 1000000, prevTax: 0, yearKey: '2026-27' });
  assert.equal(w53.tax, Math.floor((50000 - 24192) / 100) * 20);
});

test('annual tax on the year, with the allowance taper', () => {
  assert.equal(M.annualTax(1587336, '2026-27', 'rUK').tax, Math.floor((1587336 - 1257000) * 0.2));
  assert.equal(M.annualTax(1000000, '2026-27', 'rUK').tax, 0);
  const high = M.annualTax(11000000, '2026-27', 'rUK');
  assert.equal(high.allowance, (12570 - 5000) * 100);
  assert.equal(M.annualTax(12514000, '2026-27', 'rUK').allowance, 0);
  const sc = M.annualTax(3000000, '2026-27', 'S');
  // 19% on 3967, 20% on 12989, 21% on (30000-12570-16956)
  assert.equal(sc.tax, Math.floor(3967 * 19 + 12989 * 20 + (30000 - 12570 - 16956) * 21));
});

test('National Insurance per period by letter', () => {
  assert.equal(M.niEmployee({ pay: 28775, freq: 'weekly', letter: 'A', yearKey: '2026-27' }).ni, 366);
  assert.equal(M.niEmployee({ pay: 134520, freq: 'monthly', letter: 'A', yearKey: '2026-27' }).ni, 2378);
  assert.equal(M.niEmployee({ pay: 100000, freq: 'monthly', letter: 'A', yearKey: '2026-27' }).ni, 0);
  assert.equal(M.niEmployee({ pay: 500000, freq: 'monthly', letter: 'A', yearKey: '2026-27' }).ni, Math.round((418900 - 104800) * 0.08 + (500000 - 418900) * 0.02));
  assert.equal(M.niEmployee({ pay: 300000, freq: 'monthly', letter: 'C', yearKey: '2026-27' }).ni, 0);
  assert.equal(M.niEmployee({ pay: 300000, freq: 'monthly', letter: 'J', yearKey: '2026-27' }).ni, Math.round((300000 - 104800) * 0.02));
  assert.equal(M.niEmployee({ pay: 60000, freq: 'fortnightly', letter: 'M', yearKey: '2026-27' }).ni, Math.round((60000 - 48400) * 0.08));
  // half a penny rounds down
  assert.equal(M.niEmployee({ pay: 24200 + 1069, freq: 'weekly', letter: 'B', yearKey: '2026-27' }).ni, 20); // 1.85% of 10.69 = 19.7765p
  assert.equal(M.niEmployee({ pay: 24200 + 25, freq: 'weekly', letter: 'J', yearKey: '2026-27' }).ni, 0); // 0.5p
  assert.equal(JSON.stringify(M.niThresholds('2025-26', 'weekly')), JSON.stringify({ lel: 12500, pt: 24200, uel: 96700 }));
  assert.equal(M.niThresholds('2026-27', 'monthly').lel, 55900);
});

test('student and postgraduate loans', () => {
  assert.equal(M.loanDeduction({ pay: 300000, plan: 'plan2', freq: 'monthly', yearKey: '2026-27' }).amount, 4900);
  assert.equal(M.loanThreshold('2026-27', 'plan1', 'weekly'), 51730);
  assert.equal(M.loanThreshold('2026-27', 'plan5', 'monthly'), 208333);
  assert.equal(M.loanThreshold('2026-27', 'pgl', 'weekly'), 40384);
  assert.equal(M.loanThreshold('2025-26', 'plan4', 'monthly'), 272875);
  assert.equal(M.loanDeduction({ pay: 300000, plan: 'plan5', freq: 'monthly', yearKey: '2025-26' }).amount, null);
  assert.equal(M.loanDeduction({ pay: 200000, plan: 'pgl', freq: 'monthly', yearKey: '2026-27' }).amount, 1500);
  assert.equal(M.loanDeduction({ pay: 50000, plan: 'plan2', freq: 'weekly', yearKey: '2026-27' }).amount, 0);
});

test('pension contributions on qualifying earnings, all pay and relief at source', () => {
  const q = M.pensionDeduction({ pay: 200000, freq: 'monthly', pension: { status: 'enrolled', basis: 'qualifying', eePct: 5, method: 'net' } });
  assert.equal(q.base, 200000 - 52000);
  assert.equal(q.amount, 7400);
  const ras = M.pensionDeduction({ pay: 200000, freq: 'monthly', pension: { status: 'enrolled', basis: 'qualifying', eePct: 5, method: 'ras' } });
  assert.equal(ras.amount, 5920);
  const full = M.pensionDeduction({ pay: 30000, freq: 'weekly', pension: { status: 'enrolled', basis: 'full', eePct: 3, method: 'net' } });
  assert.equal(full.amount, 900);
});

test('minimum wage by date and age', () => {
  assert.equal(M.nmwRate('2026-11-09', 20).rate, 1085);
  assert.equal(M.nmwRate('2026-03-31', 20).rate, 1000);
  assert.equal(M.nmwRate('2026-04-01', 25).rate, 1271);
  assert.equal(M.nmwRate('2027-04-01', 21).rate, 1321);
  assert.equal(M.nmwRate('2024-06-01', 17).rate, 640);
  assert.equal(M.nmwRate('2026-06-01', 18, true).rate, 800);
});

test('tax periods and years from dates', () => {
  assert.equal(M.taxYearKey('2026-04-05'), '2025-26');
  assert.equal(M.taxYearKey('2026-04-06'), '2026-27');
  assert.equal(M.taxMonth('2026-04-06'), 1);
  assert.equal(M.taxMonth('2026-05-05'), 1);
  assert.equal(M.taxMonth('2026-11-25'), 8);
  assert.equal(M.taxMonth('2027-04-05'), 12);
  assert.equal(M.taxWeek('2026-04-06'), 1);
  assert.equal(M.taxWeek('2026-09-11'), 23);
  assert.equal(M.taxWeek('2027-04-05'), 53);
});
