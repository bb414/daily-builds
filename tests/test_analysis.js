'use strict';
/* The whole job on the sample: checks, hours, the year, the to-do list and the files. */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const { load, sampleFiles, ROOT } = require('./helpers');
const { M, V, html } = load();
const same = (a, b, msg) => assert.equal(JSON.stringify(a), JSON.stringify(b), msg);

function sample() {
  const { setup, files } = sampleFiles();
  const { project, reports } = M.buildProject(setup, files);
  return { project, reports, an: M.analyse(project) };
}

test('every sample payslip reconciles, including the September refund', () => {
  const { project, an } = sample();
  assert.equal(project.payslips.length, 22);
  assert.equal(an.counts.problems, 0);
  const sept = project.payslips.find((s) => s.payDate === '2026-09-25');
  const tax = an.slips[sept.id].lines.find((l) => l.key === 'tax');
  assert.equal(tax.expected, -13220);
  assert.equal(tax.verdict, 'ok');
  const july = project.payslips.find((s) => s.payDate === '2026-07-24');
  assert.equal(an.slips[july.id].overall, 'ask', 'the month 1 code is worth asking about');
});

test('the hours check finds the unpaid Thursday shift', () => {
  const { an } = sample();
  const bar = an.jobs.find((j) => j.job.id === 'northgate');
  const row = bar.hours.rows.find((r) => r.verdict === 'differs');
  assert.equal(row.payDate, '2026-11-20');
  assert.equal(row.worked, 16.5); assert.equal(row.paid, 13); assert.equal(row.owed, 4025);
  assert.equal(row.nmw.belowUntilPaid, true);
  assert.equal(row.nmw.short, null, 'paying the hours puts the minimum wage right, so it is not counted twice');
  assert.equal(bar.hours.notYetPaid.length, 2);
  assert.equal(bar.hours.holiday.verdict, 'ask');
  const pool = an.jobs.find((j) => j.job.id === 'fernside');
  same(pool.hours.rows.filter((r) => r.worked != null).map((r) => [r.worked, r.paid]), [[54, 54], [50, 50]]);
});

test('the year: overpayment, the stop-now refund and the allowance split', () => {
  const { an } = sample();
  const ys = an.years['2026-27'];
  assert.equal(ys.overYear, 69293);
  assert.equal(ys.overNow, 64520);
  assert.equal(ys.liabilityNow, 0);
  same(ys.split.map((s) => s.code), ['931L', '326L']);
  assert.equal(ys.split.reduce((t, s) => t + s.allowance, 0), 1257000, 'the split shares out exactly the full allowance');
  assert.ok(ys.findings.some((f) => f.kind === 'stop-now'));
});

test('two jobs both on 1257L are caught as an underpayment', () => {
  const p = M.emptyProject();
  p.jobs = [M.newJob({ id: 'a', name: 'A', freq: 'monthly', code: '1257L' }), M.newJob({ id: 'b', name: 'B', freq: 'monthly', code: '1257L' })];
  for (const j of ['a', 'b']) for (let m = 4; m <= 9; m++) {
    const s = M.newSlip(); s.jobId = j; s.payDate = '2026-' + String(m).padStart(2, '0') + '-28'; s.code = '1257L';
    s.items.push({ group: 'pay', type: 'basic', label: 'Pay', amount: 100000 });
    M.finishSlip(s); p.payslips.push(s);
  }
  const ys = M.analyse(p).years['2026-27'];
  assert.ok(ys.findings.some((f) => f.kind === 'double-allowance'));
  assert.ok(ys.overYear < 0);
});

test('a student loan taken while studying is flagged for a refund', () => {
  const p = M.emptyProject();
  p.person.studying = true; p.person.loanPlan = 'plan2';
  p.jobs = [M.newJob({ id: 'a', name: 'Cafe', freq: 'monthly', code: '1257L' })];
  const s = M.newSlip(); s.jobId = 'a'; s.payDate = '2026-07-28'; s.code = '1257L';
  s.items.push({ group: 'pay', type: 'basic', label: 'Pay', amount: 300000 }, { group: 'ded', type: 'sl', label: 'Student loan', amount: 4900 });
  M.finishSlip(s); p.payslips.push(s);
  const an = M.analyse(p);
  assert.ok(an.actions.some((a) => a.who === 'slc'));
  assert.equal(an.slips[s.id].lines.find((l) => l.key === 'sl').studying, true);
});

test('when tax does not match, the likely reason is named', () => {
  const p = M.emptyProject();
  p.jobs = [M.newJob({ id: 'a', name: 'Cafe', freq: 'monthly', code: '1257L' })];
  const s = M.newSlip(); s.jobId = 'a'; s.payDate = '2026-09-28'; s.code = '1257L';
  s.items.push({ group: 'pay', type: 'basic', label: 'Pay', amount: 150000 }, { group: 'ded', type: 'tax', label: 'Tax', amount: 9020 });
  M.finishSlip(s); p.payslips.push(s);
  const line = M.analyse(p).slips[s.id].lines.find((l) => l.key === 'tax');
  assert.equal(line.verdict, 'differs');
  assert.match(line.cause, /week 1 or month 1 basis/);
  const s2 = M.newSlip(); s2.jobId = 'a'; s2.payDate = '2026-10-28'; s2.code = '1257L';
  s2.items.push({ group: 'pay', type: 'basic', label: 'Pay', amount: 150000 }, { group: 'ded', type: 'tax', label: 'Tax', amount: 30000 });
  M.finishSlip(s2); p.payslips.push(s2);
  assert.match(M.analyse(p).slips[s2.id].lines.find((l) => l.key === 'tax').cause, /code BR on a week 1/);
});

test('the to-do list and messages carry the figures', () => {
  const { an } = sample();
  const who = an.actions.map((a) => a.who);
  same(who.slice(0, 2), ['hmrc', 'payroll']);
  const bar = an.actions.find((a) => a.id === 'payroll-northgate');
  assert.equal(bar.owed, 4025);
  assert.match(bar.message.body, /missing 3\.5 h \(£40\.25\)/);
  assert.match(bar.message.body, /Staff tab/);
  assert.ok(!/workplace pension/.test(bar.message.body), 'optional points are left out until ticked');
  const hmrc = an.actions.find((a) => a.who === 'hmrc');
  assert.match(hmrc.message.body, /931L/);
});

test('files: CSV, calendar and email drafts are well formed', () => {
  const { project, an } = sample();
  const ledger = M.ledgerCSV(project, an);
  const rows = M.parseCSV(ledger).rows.filter((r) => r.length > 1);
  assert.equal(rows.length, 23);
  assert.equal(rows[0][0], 'Job');
  const checks = M.checksCSV(project, an);
  assert.ok(M.parseCSV(checks).rows.length > 150);
  const rem = M.reminders(project, an);
  assert.ok(rem.some((r) => /21st birthday/.test(r.title)));
  assert.ok(rem.some((r) => r.date === '2027-04-01'));
  const ics = M.makeICS(rem.concat([{ date: '2026-12-20', title: 'Pay; tax, NI', body: 'Line one\nline two' }]));
  assert.equal((ics.match(/BEGIN:VEVENT/g) || []).length, rem.length + 1);
  assert.ok(ics.split('\r\n').every((l) => Buffer.byteLength(l, 'utf8') <= 75), 'lines are folded at 75 bytes');
  assert.equal(M.parseICS(M.makeICS([{ date: '2026-12-20', title: 'Shift: ' + '£'.repeat(60), body: 'x' }])).events, 1);
  assert.match(ics, /SUMMARY:Pay\\; tax\\, NI/);
  const back = M.parseICS(ics.replace(/SUMMARY:/g, 'SUMMARY:Shift '));
  assert.ok(back.shifts.length === 0 || back.events === rem.length + 1);
  const eml = M.makeEml(an.actions[1].message, 'payroll@example.com');
  assert.match(eml, /^To: payroll@example.com\r\nSubject: Questions about my payslips\r\n/);
  assert.match(eml, /X-Unsent: 1/);
});

test('the views render the sample with no gaps or broken values', () => {
  const samples = { setup: sampleFiles().setup, files: sampleFiles().files };
  const state = V.sampleState(M, samples);
  const out = V.renderAll(M, state);
  const all = Object.values(out.views).join('') + out.lede + out.steps;
  for (const bad of ['undefined', 'NaN', '[object Object]', 'null']) assert.ok(!all.includes(bad), bad);
  assert.match(out.lede, /£692\.93/);
  assert.match(out.steps, /3\.5 h unpaid/);
  assert.match(out.views.year, /931L/);
});

test('the shipped page is self-contained and prerendered', () => {
  assert.ok(!/<script[^>]+src=/i.test(html), 'no external scripts');
  assert.ok(!/<link[^>]+href="http/i.test(html), 'no external stylesheets');
  assert.ok(!/(src|href)="https?:/i.test(html), 'no external resources');
  assert.match(html, /On the sample payslips, the bar job&#39;s BR tax code|On the sample payslips, the bar job's BR tax code/);
  assert.match(html, /<section class="view" id="hours"[^>]*><div class="view-head">/);
  assert.ok(html.includes('SIL Open Font License'));
});

test('no em dash anywhere in the branch', () => {
  const dash = '\u2014';
  const skip = new Set(['.git', 'node_modules', '__pycache__']);
  const hits = [];
  (function walk(dir) {
    for (const f of fs.readdirSync(dir)) {
      if (skip.has(f)) continue;
      const p = path.join(dir, f);
      if (fs.statSync(p).isDirectory()) walk(p);
      else if (/\.(js|py|html|css|md|txt|csv|json|ics|svg)$/.test(f) && fs.readFileSync(p, 'utf8').includes(dash)) hits.push(p);
    }
  })(ROOT);
  same(hits, []);
});

test('the next payslip is forecast from the shifts not paid yet', () => {
  const { an } = sample();
  const bar = an.next.find((n) => n.jobId === 'northgate');
  assert.equal(bar.payDate, '2026-12-18');
  assert.equal(bar.start, '2026-12-07'); assert.equal(bar.end, '2026-12-13');
  assert.equal(bar.hours, 11.5); assert.equal(bar.gross, 13225);
  assert.equal(bar.tax, Math.floor((322600 + 13225) / 100) * 20 - 64520, 'BR carries on cumulatively from the year to date');
  assert.equal(bar.net, bar.gross - bar.tax - bar.ni);
  const pool = an.next.find((n) => n.jobId === 'fernside');
  assert.equal(pool.basis, 'shifts'); assert.equal(pool.hours, 30);
  // With no shifts, the recent average is used
  const p = M.emptyProject();
  p.jobs = [M.newJob({ id: 'a', name: 'Cafe', freq: 'weekly', code: '1257L', rate: 1271 })];
  for (const d of ['2026-11-06', '2026-11-13', '2026-11-20']) { const s = M.newSlip(); s.jobId = 'a'; s.payDate = d; s.code = '1257L'; s.items.push({ group: 'pay', type: 'basic', label: 'Pay', units: 10, rate: 1271, amount: 12710 }); M.finishSlip(s); p.payslips.push(s); }
  const n = M.analyse(p).next[0];
  assert.equal(n.basis, 'average'); assert.equal(n.gross, 12710); assert.equal(n.payDate, '2026-11-27');
  const rem = M.reminders(M.buildProject(sampleFiles().setup, sampleFiles().files).project, an);
  assert.match(rem.find((r) => /Northgate Tap Room payslip/.test(r.title)).body, /expects about £105\.85 take-home/);
});

test('messages carry the details, and a short chat version is ready', () => {
  const { an } = sample();
  const bar = an.actions.find((a) => a.id === 'payroll-northgate');
  assert.match(bar.message.body, /The details:\n\n2\.\n   My shifts:\n   Wed 11 Nov, 17:00 to 22:30: 5\.5 h/);
  assert.match(bar.short, /^Hi, 3 quick questions about my pay at Northgate Tap Room:\n1\) /);
  assert.match(bar.short, /so £40\.25 is missing\./);
  assert.match(bar.short, /Thanks, Jordan\.$/);
  assert.ok(bar.short.length < 500, 'short enough for a chat message');
  const hours = bar.items.find((i) => i.kind === 'hours');
  assert.equal(hours.evidence.length, 4);
});

test('the holiday year: built up, taken, left and the days to take it', () => {
  const { an } = sample();
  const bar = an.jobs.find((j) => j.job.id === 'northgate').hours.holiday;
  assert.equal(bar.ledger.start, '2026-01-01'); assert.equal(bar.ledger.end, '2026-12-31');
  assert.equal(bar.ledger.accrued, 33.49); assert.equal(bar.ledger.taken, 0); assert.equal(bar.ledger.daysLeft, 19);
  assert.equal(bar.verdict, 'ask');
  const pool = an.jobs.find((j) => j.job.id === 'fernside').hours.holiday;
  assert.equal(pool.ledger.start, '2026-04-01'); assert.equal(pool.verdict, 'info');
  same(M.leaveYear('04-06', '2026-04-05'), { start: '2025-04-06', end: '2026-04-05' });
  same(M.leaveYear('bad', '2026-07-01'), { start: '2026-01-01', end: '2026-12-31' });
  // holiday taken shows up from holiday pay lines with hours
  const p = M.emptyProject();
  p.jobs = [M.newJob({ id: 'a', name: 'Cafe', freq: 'weekly', code: '1257L', rate: 1200, holiday: 'accrued', leaveYearStart: '01-01' })];
  for (const [d, h, hol] of [['2026-11-06', 20, 0], ['2026-11-13', 20, 4]]) {
    const s = M.newSlip(); s.jobId = 'a'; s.payDate = d; s.code = '1257L';
    s.items.push({ group: 'pay', type: 'basic', label: 'Pay', units: h, rate: 1200, amount: h * 1200 });
    if (hol) s.items.push({ group: 'pay', type: 'holiday', label: 'Holiday pay', units: hol, rate: 1200, amount: hol * 1200 });
    M.finishSlip(s); p.payslips.push(s);
  }
  p.settings.asOf = '2026-11-20';
  const lg = M.analyse(p).jobs[0].hours.holiday.ledger;
  assert.equal(lg.accrued, 4.83); assert.equal(lg.taken, 4); assert.equal(lg.balance, 0.83);
});

test('ids never collide, so the right payslip is always picked', () => {
  const ids = new Set();
  for (let i = 0; i < 2000; i++) ids.add(M.newSlip().id);
  assert.equal(ids.size, 2000);
  const { project } = sample();
  const all = project.payslips.map((s) => s.id).concat(project.shifts.map((s) => s.id), project.jobs.map((j) => j.id));
  assert.equal(new Set(all).size, all.length);
});
