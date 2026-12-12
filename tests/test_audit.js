'use strict';
/* Cases found by the fresh-eyes review: payslips laid out in columns with extra
   fields, the tax period worked out from the pay date, breaks written in words,
   paydays that move for weekends and bank holidays, jobs with no tax code, a
   wrong student loan, an age that is not set, refunds through pay and setup files. */
const test = require('node:test');
const assert = require('node:assert/strict');
const { load } = require('./helpers');
const { M } = load();
const same = (a, b, msg) => assert.equal(JSON.stringify(a), JSON.stringify(b), msg);

const HARBOUR = [
  'Harbour Cafe Ltd',
  'Name            Payroll No   Pay Date     Tax Code   NI Letter   Tax Period',
  'A Tester        40117        28/11/2026   1257L      A           9',
  'Basic Pay       160.00 hrs @ 12.71                2,033.60',
  'PAYE Tax                                            239.20',
  'National Insurance                                   78.84',
  'Net Pay                                           1,715.56'
].join('\n');

function fromCSV(csv, person) {
  const p = M.emptyProject();
  Object.assign(p.person, person || {});
  M.importFile(p, { name: 'harbour.csv', text: csv });
  return { p, an: M.analyse(p, { asOf: '2026-12-12' }) };
}

test('a header row with an extra payroll number column is read by position', () => {
  const s = M.parsePayslipText(HARBOUR, {});
  same([s.payDate, s.code, s.period, s.niLetter, s.employer], ['2026-11-28', '1257L', 9, 'A', 'Harbour Cafe Ltd']);
});

test('the tax period comes from the pay date, with a note when the payslip prints another', () => {
  const p = M.emptyProject();
  M.importFile(p, { name: 'harbour.txt', text: HARBOUR });
  const chk = M.analyse(p, { asOf: '2026-12-12' }).slips[p.payslips[0].id];
  assert.ok(chk.notes.some((n) => /prints month 9, but a payment on 28 Nov 2026 falls in month 8/.test(n)));
});

test('breaks written in words come off the hours', () => {
  same(M.parseRotaText('Mon 7 Dec 9:00-17:00 (1 hr break) Lantern').shifts.map((s) => [s.hours, s.breakMins, s.employer]), [[7, 60, 'Lantern']]);
  same([M.parseBreak('break 45'), M.parseBreak('0.5 h break'), M.parseBreak('no break')], [45, 30, null]);
});

test('paydays follow the employer pattern and move before weekends and bank holidays', () => {
  same(M.paydayPattern(['2026-09-25', '2026-10-30', '2026-11-27']), { kind: 'last-friday' });
  same(M.paydayPattern(['2026-09-30', '2026-10-30', '2026-11-30']), { kind: 'last-working-day' });
  same(M.paydayPattern(['2026-09-15', '2026-10-15', '2026-11-13']), { kind: 'day', day: 15 });
  same(M.nextPaydays('2026-11-27', 'monthly', '2027-03-31', ['2026-09-25', '2026-10-30', '2026-11-27']), ['2026-12-24', '2027-01-29', '2027-02-26', '2027-03-25']);
  same(M.nextPaydays('2026-12-18', 'weekly', '2027-01-08'), ['2026-12-24', '2026-12-31', '2027-01-08']);
});

test('a job with no tax code asks for it instead of guessing the year', () => {
  const { p, an } = fromCSV('Pay date,Employer,Hours,Rate,Gross pay,Tax,NI,Net pay\n27/11/2026,Harbour Cafe,40,12.71,508.40,0,0,508.40\n');
  assert.equal(p.jobs[0].code, '');
  same(an.years[an.currentYear].findings.map((f) => f.kind), ['no-code']);
});

test('the minimum wage when the age is not set', () => {
  let { an, p } = fromCSV('Pay date,Employer,Tax code,Hours,Rate,Gross pay,Tax,NI,Net pay\n27/11/2026,Harbour Cafe,1257L,40,11.00,440.00,0,0,440.00\n');
  let pay = an.slips[p.payslips[0].id].lines.filter((l) => l.key === 'pay')[0];
  assert.equal(pay.verdict, 'ok');
  assert.match(pay.explain.join(' '), /Add your date of birth/);
  ({ an, p } = fromCSV('Pay date,Employer,Tax code,Hours,Rate,Gross pay,Tax,NI,Net pay\n27/11/2026,Harbour Cafe,1257L,40,7.00,280.00,0,0,280.00\n'));
  pay = an.slips[p.payslips[0].id].lines.filter((l) => l.key === 'pay')[0];
  assert.equal(pay.verdict, 'differs');
  assert.match(pay.explain.join(' '), /below every minimum wage rate/);
});

test('a gross-only payslip has no pay lines to add up, and a wrong student loan goes to payroll', () => {
  const { an, p } = fromCSV('Pay date,Employer,Tax code,Gross pay,Tax,NI,Student loan,Net pay\n27/11/2026,Harbour Cafe,1257L,2500.00,0,0,40.00,2460.00\n', { loanPlan: 'plan2' });
  const lines = an.slips[p.payslips[0].id].lines;
  assert.equal(lines.filter((l) => l.key === 'pay')[0].verdict, 'info');
  const payroll = an.actions.filter((a) => a.who === 'payroll')[0];
  const loan = payroll.items.filter((i) => i.kind === 'loan')[0];
  assert.match(loan.text, /student loan £40\.00 taken, but £4\.00 looks right/);
});

test('the next payslip names a refund through pay', () => {
  const { an } = fromCSV('Pay date,Employer,Tax code,Gross pay,Taxable pay to date,Tax,Tax paid to date,NI,Net pay\n27/11/2026,Harbour Cafe,1257L,400.00,10000.00,80.00,1200.00,0,320.00\n');
  assert.equal(an.next[0].payDate, '2026-12-24');
  assert.ok(an.next[0].tax < 0);
  assert.match(an.next[0].notes.join(' '), /The tax is a refund of/);
});

test('a setup file with jobs but no payslips opens as a project', () => {
  const r = M.loadProject(JSON.stringify({ person: { name: 'A. Tester' }, jobs: [{ name: 'Harbour Cafe', code: '1257L' }] }));
  same(r.project.jobs.map((j) => j.name + ' ' + j.code), ['Harbour Cafe 1257L']);
  same(r.project.payslips, []);
});
