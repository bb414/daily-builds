// Tests for the browser app's model (run with: node --test tests/)
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const FC = require('../src/model.js');
const { sampleInputs, ROOT } = require('./sample_inputs.js');

const ASOF = { y: 2026, m: 12, d: 2 };
const read = (name, text) => FC.readProgramme({ name, text }, ASOF, { userZone: 'Europe/London' });
const samplePage = (name) => read(name, fs.readFileSync(path.join(ROOT, 'data', 'sample', 'pages', name), 'utf8'));
const deadline = (p, date) => p.dates.find((d) => d.date === date);
const built = () => FC.buildProject(sampleInputs());

// ------------------------------------------------------------ time zones
test('UK clocks change on the last Sundays of March and October at 01:00 UTC', () => {
  assert.equal(FC.offsetAt('Europe/London', Date.UTC(2027, 2, 28, 0, 59)), 0);
  assert.equal(FC.offsetAt('Europe/London', Date.UTC(2027, 2, 28, 1, 0)), 60);
  assert.equal(FC.offsetAt('Europe/London', Date.UTC(2026, 9, 25, 0, 59)), 60);
  assert.equal(FC.offsetAt('Europe/London', Date.UTC(2026, 9, 25, 1, 0)), 0);
});

test('US Eastern time changes on the second Sunday of March and first Sunday of November', () => {
  // 14 March 2027, 02:00 EST = 07:00 UTC
  assert.equal(FC.offsetAt('America/New_York', Date.UTC(2027, 2, 14, 6, 59)), -300);
  assert.equal(FC.offsetAt('America/New_York', Date.UTC(2027, 2, 14, 7, 0)), -240);
  // 7 November 2027, 02:00 EDT = 06:00 UTC
  assert.equal(FC.offsetAt('America/New_York', Date.UTC(2027, 10, 7, 5, 59)), -240);
  assert.equal(FC.offsetAt('America/New_York', Date.UTC(2027, 10, 7, 6, 0)), -300);
});

test('southern hemisphere summer time runs across the new year', () => {
  assert.equal(FC.offsetAt('Australia/Sydney', Date.UTC(2027, 0, 15)), 660);
  assert.equal(FC.offsetAt('Australia/Sydney', Date.UTC(2027, 6, 15)), 600);
  assert.equal(FC.offsetAt('Pacific/Auckland', Date.UTC(2027, 0, 15)), 780);
  assert.equal(FC.offsetAt('Pacific/Auckland', Date.UTC(2027, 6, 15)), 720);
});

test('a Singapore 17:00 deadline is 09:00 in London in December', () => {
  const ms = FC.localToUtc('Asia/Singapore', 2026, 12, 9, 17, 0);
  const l = FC.utcToLocal('Europe/London', ms);
  assert.deepEqual([l.d, l.h, l.mi, l.abbr], [9, 9, 0, 'GMT']);
});

test('a US 11:59 pm Eastern deadline lands the next morning in London', () => {
  const ms = FC.localToUtc('America/New_York', 2027, 1, 5, 23, 59);
  const l = FC.utcToLocal('Europe/London', ms);
  assert.deepEqual([l.m, l.d, l.h, l.mi], [1, 6, 4, 59]);
});

test('Anywhere on Earth and fixed offsets convert', () => {
  const aoe = FC.localToUtc('AoE', 2027, 3, 1, 23, 59);
  assert.equal(new Date(aoe).toISOString(), '2027-03-02T11:59:00.000Z');
  assert.equal(FC.offsetAt('UTC+8', 0), 480);
  assert.equal(FC.offsetAt('UTC-5:30', 0), -330);
});

// ------------------------------------------------------------ reading dates and times
test('dates in many written forms', () => {
  const f = (s, o) => FC.findDates(s, o).map((d) => [d.y, d.m, d.d]);
  assert.deepEqual(f('Apply by 15 January 2027.'), [[2027, 1, 15]]);
  assert.deepEqual(f('Deadline: January 5, 2027'), [[2027, 1, 5]]);
  assert.deepEqual(f('closes on the 3rd of March 2027'), [[2027, 3, 3]]);
  assert.deepEqual(f('2027-02-14'), [[2027, 2, 14]]);
  assert.deepEqual(f('15/01/2027'), [[2027, 1, 15]]);
  assert.deepEqual(f('15.01.2027'), [[2027, 1, 15]]);
  assert.deepEqual(f('03/25/2027'), [[2027, 3, 25]]);
  assert.deepEqual(f('03/01/2027', { usDates: true }), [[2027, 3, 1]]);
  assert.deepEqual(f('1-15 December 2026'), [[2026, 12, 1], [2026, 12, 15]]);
  assert.deepEqual(f('you may apply in May'), []);
  assert.deepEqual(f('IELTS 6.5 and 7.0 overall'), []);
});

test('times next to dates', () => {
  const t = (s) => { const r = FC.findTime(s); return r ? [r.h, r.mi] : null; };
  assert.deepEqual(t('at 12 noon'), [12, 0]);
  assert.deepEqual(t('11:59 pm'), [23, 59]);
  assert.deepEqual(t('5.00 pm (Singapore time)'), [17, 0]);
  assert.deepEqual(t('at 11:59 p.m. ET'), [23, 59]);
  assert.deepEqual(t('17h00'), [17, 0]);
  assert.deepEqual(t('by midnight'), [23, 59]);
  assert.deepEqual(t('12 a.m.'), [0, 0]);
  assert.equal(t('a GPA of 3.30/4'), null);
});

test('time zones named in prose', () => {
  const z = (s) => (FC.findZone(s) || {}).zone;
  assert.equal(z('12:00 noon UK time'), 'Europe/London');
  assert.equal(z('23:59 CET'), 'Europe/Paris');
  assert.equal(z('(Singapore time, GMT+8)'), 'Asia/Singapore');
  assert.equal(z('11:59 p.m. ET'), 'America/New_York');
  assert.equal(z('23:59 AoE'), 'AoE');
  assert.equal(z('GMT+8'), 'UTC+8');
  assert.equal(z('Swiss time'), 'Europe/Zurich');
  assert.equal(z('no zone here'), undefined);
});

// ------------------------------------------------------------ reading the sample pages
test('Aldermoor: a table of rounds with the time stated once below it', () => {
  const p = samplePage('aldermoor-msc-ai-for-business.html');
  assert.equal(p.title, 'MSc Artificial Intelligence for Business');
  assert.equal(p.institution, 'Aldermoor University');
  assert.equal(p.url, 'https://www.aldermoor.example.ac.uk/study/msc-ai-business');
  const r1 = deadline(p, '2026-12-10');
  assert.equal(r1.category, 'deadline');
  assert.equal(r1.round.label, 'Round 1');
  assert.equal(r1.time, '12:00');
  assert.equal(r1.zone, 'Europe/London');
  assert.equal(deadline(p, '2027-01-28').funding, true, 'round 2 keeps the scholarship');
  assert.equal(deadline(p, '2027-03-25').funding, false);
  assert.deepEqual([p.references.count, p.references.academic, p.references.method], [2, 1, 'portal']);
  assert.equal(p.documents.statement.limit.max, 1000);
  assert.equal(p.prompts.length, 3);
  assert.equal(p.academic.minClass, '2:1');
  assert.equal(p.english.tests.IELTS.overall, 7);
  assert.equal(p.english.tests.IELTS.components.writing, 6.5);
  assert.ok(p.english.waiver && p.english.waiver.ukOnly);
  assert.equal(p.fees.none, true);
});

test('Rhinemark: an application window, a scholarship date and a character limit', () => {
  const p = samplePage('rhinemark-msc-digital-transformation.txt');
  assert.equal(deadline(p, '2026-10-01').category, 'open');
  assert.equal(deadline(p, '2027-01-15').category, 'deadline');
  const s = deadline(p, '2026-12-15');
  assert.equal(s.category, 'funding');
  assert.equal(s.fundingKind, 'application');
  assert.equal(s.zone, 'Europe/Paris');
  const lim = p.documents.statement.limit;
  assert.deepEqual([lim.min, lim.max, lim.unit, lim.spaces], [null, 4000, 'characters', true]);
  assert.equal(p.documents.gmat.status, 'optional');
  assert.equal(p.documents.gre.status, 'optional');
  assert.deepEqual(p.documents.transcript.notes, ['certified copies', 'translation if not in English']);
  assert.deepEqual([p.references.academic, p.references.professional], [1, 1]);
  assert.deepEqual(p.fees.application, { amount: 80, currency: 'EUR' });
  assert.equal(p.academic.gpa, 3);
});

test('Strathlinn: rolling, split closing dates and a scholarship that needs an offer first', () => {
  const p = samplePage('strathlinn-msc-business-analytics.html');
  assert.equal(p.rolling, true);
  assert.equal(deadline(p, '2027-06-30').audience, 'international');
  assert.equal(deadline(p, '2027-07-31').audience, 'home');
  assert.equal(deadline(p, '2027-02-05').fundingKind, 'separate');
  assert.equal(p.offerFirst.weeks, 4);
  assert.equal(p.references.count, 1);
});

test('Lowmont: open and close in one sentence, references due later', () => {
  const p = samplePage('lowmont-msc-management-technology.txt');
  assert.equal(p.title, 'MSc Management, Technology and Economics');
  assert.equal(deadline(p, '2026-11-01').category, 'open');
  assert.equal(deadline(p, '2026-12-16').time, '23:59');
  assert.equal(deadline(p, '2026-12-22').category, 'reference');
  assert.equal(p.academic.minClass, 'First');
  assert.equal(p.documents.gre.status, 'optional');
  assert.ok(p.english.waiver.englishMajority);
});

test('Harbourline: a scholarship round weeks before the course deadline', () => {
  const p = samplePage('harbourline-msc-applied-ai.html');
  const s = deadline(p, '2026-12-09');
  assert.equal(s.category, 'funding');
  assert.equal(s.fundingKind, 'application');
  assert.equal(s.time, '17:00');
  assert.equal(s.zone, 'Asia/Singapore');
  assert.equal(p.references.due.kind, 'offset');
  assert.equal(p.references.due.days, 14);
  assert.deepEqual(p.english.validity.years, 2);
  assert.equal(p.english.validity.from, 'application');
  assert.deepEqual(p.fees.application, { amount: 50, currency: 'SGD' });
  assert.deepEqual([p.start.y, p.start.m], [2027, 8]);
});

test('Halvorsen: US dates, priority round tied to fellowships, a deposit and a decision date', () => {
  const p = samplePage('halvorsen-ms-technology-management.txt');
  const pri = deadline(p, '2027-01-05');
  assert.equal(pri.round.label, 'Priority');
  assert.equal(pri.funding, true);
  assert.equal(deadline(p, '2027-03-15').category, 'decision');
  assert.equal(deadline(p, '2027-04-15').category, 'deposit');
  assert.equal(p.documents.gre.status, 'not required');
  assert.equal(p.documents.gmat.status, 'not required');
  assert.equal(p.references.count, 3);
  assert.deepEqual(p.prompts, ['Your professional goals', 'Why Halvorsen is the right fit']);
  assert.deepEqual(p.fees.deposit.amount, 500);
});

test('Wealdbridge: a Markdown copy with no references and a separate bursary', () => {
  const p = samplePage('wealdbridge-ma-ai-policy.md');
  assert.equal(p.title, 'MA AI Policy and Governance');
  assert.equal(p.institution, 'Wealdbridge University');
  assert.equal(p.references.none, true);
  assert.equal(p.documents.writing.limit.max, 3000);
  assert.equal(deadline(p, '2027-03-12').fundingKind, 'separate');
  assert.equal(p.english.tests.IELTS.components.writing, 7);
  assert.equal(p.english.tests.IELTS.components.reading, 6.5);
});

test('a messy page pasted from a browser still gives its dates and references', () => {
  const p = read('pasted.txt', fs.readFileSync(path.join(ROOT, 'data', 'messy', 'page-pasted-from-browser.txt'), 'utf8'));
  assert.equal(p.institution, 'Eastreach University');
  assert.equal(p.zone, 'Europe/Dublin');
  const first = deadline(p, '2027-01-15');
  assert.equal(first.category, 'deadline');
  assert.equal(first.time, '17:00');
  assert.equal(p.references.method, 'upload');
  assert.deepEqual([p.documents.statement.limit.min, p.documents.statement.limit.max], [600, 900]);
});

// ------------------------------------------------------------ the deadline that binds
test('needing funding moves the binding date to the scholarship round', () => {
  const p = samplePage('harbourline-msc-applied-ai.html');
  const asOf = FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0);
  const withFunding = FC.bindingDeadline(p, { needFunding: true, homeCountry: 'Czechia' }, asOf);
  assert.equal(withFunding.binding.d.date, '2026-12-09');
  assert.equal(withFunding.kind, 'funding');
  const without = FC.bindingDeadline(p, { needFunding: false, homeCountry: 'Czechia' }, asOf);
  assert.equal(without.binding.d.date, '2027-01-31');
});

test('aiming early picks the earliest open round, otherwise the last safe one', () => {
  const p = samplePage('aldermoor-msc-ai-for-business.html');
  const asOf = FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0);
  assert.equal(FC.bindingDeadline(p, { needFunding: true, aim: 'last-safe' }, asOf).binding.d.date, '2027-01-28');
  assert.equal(FC.bindingDeadline(p, { needFunding: true, aim: 'earliest' }, asOf).binding.d.date, '2026-12-10');
  assert.equal(FC.bindingDeadline(p, { needFunding: false, aim: 'last-safe' }, asOf).binding.d.date, '2027-03-25');
  // once round 1 has passed, aiming early means round 2
  const later = FC.localToUtc('Europe/London', 2026, 12, 11, 9, 0);
  assert.equal(FC.bindingDeadline(p, { needFunding: false, aim: 'earliest' }, later).binding.d.date, '2027-01-28');
});

test('a scholarship that needs an offer pulls the application forward by the decision time', () => {
  const p = samplePage('strathlinn-msc-business-analytics.html');
  const asOf = FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0);
  const r = FC.bindingDeadline(p, { needFunding: true, homeCountry: 'Czechia' }, asOf);
  assert.equal(r.binding.d.date, '2027-01-08');
  assert.ok(r.binding.d.derived);
  const noFund = FC.bindingDeadline(p, { needFunding: false, homeCountry: 'Czechia' }, asOf);
  assert.equal(noFund.binding.d.date, '2027-06-30', 'international closing date');
  const home = FC.bindingDeadline(p, { needFunding: false, homeCountry: 'United Kingdom' }, asOf);
  assert.equal(home.binding.d.date, '2027-07-31', 'home closing date');
});

test('closed, rolling and missing deadlines', () => {
  const asOf = FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0);
  const closed = read('x.txt', 'MSc Old\nOld University\nApplication deadline: 1 October 2026.');
  assert.equal(FC.bindingDeadline(closed, {}, asOf).kind, 'closed');
  const rolling = read('y.txt', 'MSc Rolling\nRoll University\nWe review applications on a rolling basis.');
  const r = FC.bindingDeadline(rolling, { rollingDays: 28 }, asOf);
  assert.equal(r.kind, 'rolling');
  assert.equal(r.binding.d.date, '2026-12-30');
  const none = read('z.txt', 'MSc Nothing\nNone University\nA lovely course.');
  assert.equal(FC.bindingDeadline(none, {}, asOf).kind, 'none');
  assert.ok(none.warnings.some((w) => /No application deadline/.test(w)));
});

// ------------------------------------------------------------ requirement checks
test('requirement checks against the applicant', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const byInst = (s) => a.items.find((it) => it.p.institution.includes(s));
  const eng = (s) => byInst(s).checks.find((c) => c.key === 'english');
  assert.equal(eng('Harbourline').level, 'short');
  assert.match(eng('Harbourline').text, /more than two years old/);
  assert.equal(eng('Lowmont').level, 'meets');
  assert.equal(eng('Aldermoor').level, 'check', 'exemption is for completed degrees');
  assert.equal(byInst('Lowmont').checks.find((c) => c.key === 'degree').level, 'short');
  assert.equal(byInst('Strathlinn').checks.find((c) => c.key === 'degree').level, 'meets');
  assert.equal(byInst('Harbourline').checks.find((c) => c.key === 'tracker').level, 'check');
  assert.equal(byInst('Aldermoor').checks.find((c) => c.key === 'tracker').level, 'info');
});

// ------------------------------------------------------------ referees
test('referees are balanced and a missing professional referee is reported', () => {
  const refs = [
    { id: 'a', name: 'Dr A', kind: 'academic' },
    { id: 'b', name: 'Dr B', kind: 'academic' },
  ];
  const mk = (id, count, academic, professional, ms) => ({ p: { id, references: { count, academic, professional } }, bindingMs: ms });
  const plan = FC.planReferees([mk('p1', 2, 1, 1, 1), mk('p2', 1, 1, 0, 2), mk('p3', 1, 0, 0, 3)], refs, {});
  assert.deepEqual(plan.assign.p1, ['a', 'b']);
  assert.deepEqual(plan.assign.p2, ['a']);
  assert.deepEqual(plan.assign.p3, ['b']);
  assert.match(plan.shortfall.p1.join(' '), /professional/);
});

test('one letter per referee, in their own time zone, with nothing in the past promised', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const letters = FC.refereeLetters(a, project.profile);
  assert.equal(letters.length, 3);
  const hana = letters.find((l) => /Hana/.test(l.body));
  assert.match(hana.body, /^Dear Hana,/);
  assert.match(hana.body, /23:59 CET there/);
  assert.match(hana.body, /Tuesday 15 December 2026, 23:59 your time/, 'Prague is on CET too');
  const raman = letters.find((l) => /Dr Raman/.test(l.body));
  assert.match(raman.body, /next day or two/);
  assert.doesNotMatch(raman.body, /arrive by .*November/);
  assert.equal(FC.salutation('Prof. Tom Ellery'), 'Professor Ellery');
  assert.equal(FC.salutation('Dr Priya Raman'), 'Dr Raman');
});

// ------------------------------------------------------------ statements
test('word and character counts', () => {
  assert.equal(FC.countWords('  Hello, world - and well-being.  '), 4);
  assert.equal(FC.countChars('ab c', true), 4);
  assert.equal(FC.countChars('ab c', false), 3);
});

test('draft checks find the limit, another university\'s name and placeholders', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const h = a.items.find((it) => it.p.institution.includes('Harbourline')).drafts[0].check;
  assert.equal(h.limitState, 'over');
  assert.equal(h.over, 59);
  assert.deepEqual(h.leftovers.map((x) => x.name), ['Aldermoor']);
  assert.deepEqual(h.placeholders, ['[programme name]']);
  assert.equal(h.mentionsOwn, false);
  const r = a.items.find((it) => it.p.institution.includes('Rhinemark')).drafts[0].check;
  assert.equal(r.limitState, 'over');
  assert.equal(r.measure, 4043);
  const al = a.items.find((it) => it.p.institution.includes('Aldermoor')).drafts[0].check;
  assert.equal(al.limitState, 'fits');
  assert.equal(al.leftovers.length, 0);
});

test('limits written in different ways', () => {
  const l = (s) => FC.findLimits(s).map((x) => [x.min, x.max, x.unit, x.spaces]);
  assert.deepEqual(l('no more than 1,000 words'), [[null, 1000, 'words', null]]);
  assert.deepEqual(l('max. 4,000 characters including spaces'), [[null, 4000, 'characters', true]]);
  assert.deepEqual(l('3000 characters (excluding spaces)'), [[null, 3000, 'characters', false]]);
  assert.deepEqual(l('between 500 and 800 words'), [[500, 800, 'words', null]]);
  assert.deepEqual(l('two pages maximum'), [[null, 2, 'pages', null]]);
  assert.equal(FC.wordsEquivalent({ max: 4000, unit: 'characters', spaces: true }), 645);
});

// ------------------------------------------------------------ CSV and trackers
test('CSV parsing copes with quotes, commas, BOMs, semicolons and line breaks in cells', () => {
  const rows = FC.parseCSV('﻿a,b,c\n"x, y","say ""hi""","line\nbreak"\n\n1,2,3');
  assert.deepEqual(rows[0].slice(), ['a', 'b', 'c']);
  assert.deepEqual(rows[1].slice(), ['x, y', 'say "hi"', 'line\nbreak']);
  assert.deepEqual(FC.parseCSV('a;b\n1;2')[1].slice(), ['1', '2']);
  assert.deepEqual(FC.parseCSV('a\tb\n1\t2')[1].slice(), ['1', '2']);
});

test('the messy Excel tracker: title rows, semicolons, odd dates and a row with no name', () => {
  const text = fs.readFileSync(path.join(ROOT, 'data', 'messy', 'tracker-excel-semicolons.csv'), 'utf8');
  const r = FC.importTracker(text, ASOF, 'Europe/London');
  assert.equal(r.mapping.institution, 'University');
  assert.equal(r.mapping.title, 'Programme name');
  assert.equal(r.mapping.deadline, 'Closing date');
  assert.equal(r.mapping.status, 'Where I am');
  assert.equal(r.programmes.length, 6, 'the row with only a programme name is kept');
  const ald = r.programmes.find((p) => /Aldermoor/.test(p.institution));
  assert.equal(ald.dates[0].date, '2026-12-10');
  assert.equal(ald.dates[0].time, '12:00');
  assert.equal(ald.status, 'drafting');
  const rh = r.programmes.find((p) => /Rhinemark/.test(p.institution));
  assert.equal(rh.dates[0].zone, 'Europe/Paris');
  assert.deepEqual(rh.fees.application, { amount: 80, currency: 'EUR' });
  const lm = r.programmes.find((p) => /Lowmont/.test(p.institution));
  assert.equal(lm.dates[0].date, '2026-12-16');
  assert.equal(lm.status, 'drafting');
  const reasons = r.problems.map((x) => x.reason).join('\n');
  assert.match(reasons, /next spring/);
  assert.match(reasons, /No university or programme name/);
  assert.match(reasons, /03\/01\/2027/);
  assert.equal(FC.statusFromText('not started'), 'not-started');
  assert.equal(FC.statusFromText('Submitted 28/11'), 'submitted');
  assert.equal(FC.statusFromText('Offer!'), 'offer');
});

test('the sample tracker merges onto the pages and keeps your statuses', () => {
  const { project, report } = built();
  assert.equal(report.tracker.matched, 7);
  assert.equal(report.tracker.added, 0);
  const st = (s) => project.programmes.find((p) => p.institution.includes(s)).status;
  assert.equal(st('Wealdbridge'), 'submitted');
  assert.equal(st('Rhinemark'), 'not-started');
  assert.equal(st('Lowmont'), 'drafting');
});

test('referee lists as CSV or as plain lines', () => {
  const csv = FC.parseReferees(fs.readFileSync(path.join(ROOT, 'data', 'sample', 'referees.csv'), 'utf8'));
  assert.equal(csv.referees.length, 3);
  assert.deepEqual(csv.referees.map((r) => r.kind), ['academic', 'academic', 'professional']);
  assert.equal(csv.referees[2].timeZone, 'Europe/Prague');
  assert.equal(csv.referees[0].leadDays, 28);
  const lines = FC.parseReferees('Dr Jane Example - dissertation supervisor - jane@example.ac.uk\nSam Boss; line manager at my internship');
  assert.equal(lines.referees.length, 2);
  assert.equal(lines.referees[0].email, 'jane@example.ac.uk');
  assert.equal(lines.referees[0].kind, 'academic');
  assert.equal(lines.referees[1].kind, 'professional');
});

// ------------------------------------------------------------ the whole sample
test('the sample worked through: the headline the app shows', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const s = a.summary;
  assert.equal(s.count, 7);
  assert.equal(s.submitted, 2, 'Wealdbridge sent and Strathlinn already holding an offer');
  assert.equal(s.offers, 1);
  assert.equal(s.waiting, 1);
  assert.equal(s.first.institution, 'Harbourline University Singapore');
  assert.equal(s.first.yourDay, 'Wednesday 9 December 2026');
  assert.equal(s.first.yourTime, '09:00');
  assert.equal(s.first.theirTime, '17:00');
  assert.equal(s.first.daysBeforeCourse, 53);
  assert.equal(s.requests, 3);
  assert.equal(s.portalEmails, 11);
});

// ------------------------------------------------------------ exports
test('calendar file: CRLF lines no longer than 75 bytes, one event per deadline and task', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const ics = FC.toICS(project, a);
  assert.match(ics.text, /^BEGIN:VCALENDAR\r\n/);
  assert.match(ics.text, /END:VCALENDAR\r\n$/);
  for (const line of ics.text.split('\r\n')) assert.ok(Buffer.byteLength(line, 'utf8') <= 75, line);
  assert.equal((ics.text.match(/BEGIN:VEVENT/g) || []).length, ics.events);
  assert.match(ics.text, /DTEND:20261209T090000Z/);
  assert.ok(!/\n(?!\s)[^\r]*\n/.test(ics.text.replace(/\r\n/g, '')), 'no bare LF');
});

test('tracker CSV has one row per programme, earliest first, safe against formula injection', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const rows = FC.parseCSV(FC.trackerCSV(project, a));
  assert.equal(rows.length, 8);
  assert.equal(rows[1][0], 'Harbourline University Singapore');
  project.programmes[0].notes = '=HYPERLINK("x")';
  const again = FC.parseCSV(FC.trackerCSV(project, FC.analyse(project)));
  assert.ok(again.some((r) => r.includes("'=HYPERLINK(\"x\")")));
});

test('email drafts encode non-ASCII names in headers', () => {
  const eml = FC.toEML({ name: 'Hana Nováková', email: 'h@example.com' }, 'Reference request', 'Dear Hana,\nThanks');
  assert.match(eml, /^To: "=\?UTF-8\?B\?[A-Za-z0-9+/=]+\?=" <h@example.com>\r\n/);
  assert.match(eml, /X-Unsent: 1\r\n/);
  assert.match(eml, /\r\n\r\nDear Hana,\r\nThanks\r\n$/);
  assert.equal(FC.base64(FC.utf8Bytes('Novák')), Buffer.from('Novák').toString('base64'));
});

test('a plan file round-trips and rejects other files', () => {
  const { project } = built();
  const again = FC.loadProject(FC.serialise(project));
  assert.deepEqual(FC.analyse(again).summary, FC.analyse(project).summary);
  assert.throws(() => FC.loadProject('not json'), /not a Final call plan/);
  assert.throws(() => FC.loadProject('{"hello": 1}'), /no programmes/);
});

// ------------------------------------------------------------ loop 1: more file formats
test('a page saved by Chrome as a single file (.mhtml) is read like the web page', () => {
  const text = fs.readFileSync(path.join(ROOT, 'data', 'messy', 'eastreach-saved-as-single-file.mhtml'), 'utf8');
  assert.ok(FC.looksLikeMhtml(text));
  const p = read('eastreach-saved-as-single-file.mhtml', text);
  assert.equal(p.source.kind, 'mhtml');
  assert.equal(p.title, 'MSc Data Science and Society');
  assert.equal(p.institution, 'Eastreach University');
  assert.equal(p.url, 'https://www.eastreach.example.ie/pg/data-science');
  assert.deepEqual(p.dates.filter((d) => d.category === 'deadline').map((d) => [d.date, d.time, d.zone]), [['2027-01-15', '17:00', 'Europe/Dublin'], ['2027-03-15', '17:00', 'Europe/Dublin']]);
  assert.deepEqual(p.fees.application, { amount: 35, currency: 'EUR' });
});

test('UTF-8 decoding replaces broken bytes instead of failing', () => {
  assert.equal(FC.utf8Decode([0x43, 0x61, 0x66, 0xc3, 0xa9]), 'Café');
  assert.equal(FC.utf8Decode([0x41, 0xff, 0x42]), 'A�B');
  assert.equal(FC.utf8Decode([0xe2, 0x82]), '��');
  assert.equal(FC.utf8Decode([0xf0, 0x9f, 0x8e, 0x93]), '🎓');
});

test('Word document XML becomes paragraphs of text', () => {
  const xml = '<w:document><w:body><w:p><w:r><w:t>Dear</w:t></w:r><w:r><w:t xml:space="preserve"> committee,</w:t></w:r></w:p><w:p><w:r><w:t>Line&amp;two</w:t><w:tab/><w:t>tabbed</w:t></w:r><w:del><w:r><w:delText>gone</w:delText></w:r></w:del></w:p></w:body></w:document>';
  assert.equal(FC.docxXmlToText(xml), 'Dear committee,\nLine&two\ttabbed\n');
});

test('an exam calendar becomes busy periods, ignoring the holidays', () => {
  const b = FC.busyFromICS(fs.readFileSync(path.join(ROOT, 'data', 'sample', 'exam-timetable.ics'), 'utf8'));
  assert.equal(b.events, 5);
  assert.equal(b.examsOnly, true);
  assert.deepEqual(b.periods, [{ from: '2027-01-12', to: '2027-01-14', label: 'Exams (2)' }, { from: '2027-01-19', to: '2027-01-21', label: 'Exams (2)' }]);
  const allDay = FC.busyFromICS('BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART;VALUE=DATE:20270301\nDTEND;VALUE=DATE:20270303\nSUMMARY:Field trip\nEND:VEVENT\nEND:VCALENDAR');
  assert.deepEqual(allDay.periods, [{ from: '2027-03-01', to: '2027-03-02', label: 'Field trip' }]);
  assert.deepEqual(FC.busyFromICS('not a calendar').periods, []);
});

// ------------------------------------------------------------ loop 2: re-reading a changed page
test('re-reading a changed page lists what moved and keeps your own decisions', () => {
  const a = samplePage('aldermoor-msc-ai-for-business.html');
  const b = read('aldermoor-msc-ai-for-business-resaved.html', fs.readFileSync(path.join(ROOT, 'data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html'), 'utf8'));
  assert.ok(FC.sameProgramme(a, b));
  a.status = 'drafting'; a.notes = 'ask about round 1';
  a.dates.push({ id: 'mine', date: '2027-01-20', time: '09:00', zone: 'Europe/London', category: 'interview', snippet: 'Added by you', include: true, audience: 'all' });
  const r = FC.applyReread(a, b, '2026-12-20');
  assert.deepEqual(r.changes.map((c) => c.kind), ['moved', 'statement', 'references']);
  assert.match(r.changes[0].text, /Round 2 deadline moved from Thu 28 Jan 2027 12:00 GMT to Thu 4 Feb 2027 12:00 GMT/);
  assert.equal(r.programme.id, a.id);
  assert.equal(r.programme.status, 'drafting');
  assert.equal(r.programme.notes, 'ask about round 1');
  assert.ok(r.programme.dates.some((d) => d.id === 'mine'), 'dates you added are kept');
  assert.equal(r.programme.history[0].changes.length, 3);
  assert.deepEqual(FC.comparePrograms(a, a), []);
  assert.equal(FC.sameProgramme(a, samplePage('lowmont-msc-management-technology.txt')), false);
});

test('calendar times in UTC are read in your own time zone', () => {
  const ics = 'BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20270114T233000Z\nDTEND:20270115T013000Z\nSUMMARY:Online exam\nEND:VEVENT\nEND:VCALENDAR';
  assert.deepEqual(FC.busyFromICS(ics, 'Asia/Singapore').periods, [{ from: '2027-01-15', to: '2027-01-15', label: 'Online exam' }]);
  assert.deepEqual(FC.busyFromICS(ics, 'Europe/London').periods, [{ from: '2027-01-14', to: '2027-01-15', label: 'Online exam' }]);
});

// ------------------------------------------------------------ loop 3: arrivals
test('after applying: when to hear, the offer, its reply-by date and the real cost', () => {
  const { project } = built();
  const a = FC.analyse(project);
  const st = a.items.find((it) => it.p.institution.includes('Strathlinn'));
  assert.equal(st.p.status, 'offer');
  assert.equal(st.p.submittedOn, '2026-10-12');
  assert.deepEqual(st.p.offer, { replyBy: '2027-01-15', conditions: '2:1' });
  assert.equal(st.arrival.conditionsState, 'on track');
  assert.deepEqual(st.arrival.net, { amount: 27450, currency: 'GBP', mixed: false }, 'international fee, because fees are paid as international');
  assert.ok(st.tasks.some((t) => t.kind === 'reply' && t.day === '2027-01-13'));
  assert.match(st.tasks.find((t) => t.kind === 'funding').detail, /You hold the offer it needs/);
  const we = a.items.find((it) => it.p.institution.includes('Wealdbridge'));
  assert.equal(we.p.submittedOn, '2026-11-28');
  assert.deepEqual([we.arrival.expected.day, we.arrival.expected.basis], ['2027-01-23', 'assumed']);
  assert.equal(we.arrival.chase, false);
  // six weeks after the expected date with no news, it suggests asking
  project.asOf = '2027-02-10T09:00';
  const later = FC.analyse(project).items.find((it) => it.p.institution.includes('Wealdbridge'));
  assert.equal(later.arrival.chase, true);
  assert.ok(later.tasks.some((t) => t.kind === 'decision-chase'));
  const mail = FC.decisionChaseEmail(later.p, later.arrival, project.profile);
  assert.match(mail.body, /I applied for the MA AI Policy and Governance on Saturday 28 November 2026/);
});

test('a scholarship in a different currency is not subtracted from the fee', () => {
  const { project } = built();
  const p = project.programmes.find((x) => x.institution.includes('Strathlinn'));
  p.offer.scholarship = { amount: 3000, currency: 'GBP' };
  let st = FC.analyse(project).items.find((it) => it.p.id === p.id);
  assert.deepEqual(st.arrival.net, { amount: 24450, currency: 'GBP', mixed: false });
  p.offer.scholarship = { amount: 3000, currency: 'EUR' };
  st = FC.analyse(project).items.find((it) => it.p.id === p.id);
  assert.equal(st.arrival.net.mixed, true);
  assert.equal(FC.compareOffers(FC.analyse(project)).length, 1);
});

// ------------------------------------------------------------ loop 4: planning the cut
test('planning the cut from the master statement to Harbourline\'s 500 words', () => {
  const { project } = built();
  const h = project.programmes.find((p) => p.institution.includes('Harbourline'));
  const t = FC.tailorPlan(project.drafts[0].text, h, project.programmes);
  assert.equal(t.unit, 'words');
  assert.equal(t.total, 784);
  assert.equal(t.target, 500);
  assert.ok(t.after <= 500);
  assert.equal(t.trimPct, 0);
  assert.equal(t.rows[3].role, 'rewrite', 'the why-Aldermoor paragraph answers why this programme but names Aldermoor');
  assert.equal(t.rows[4].role, 'keep', 'the problems paragraph answers a Harbourline question');
  assert.ok(t.cuts.every((i) => ['cut', 'trim'].includes(t.rows[i].role)));
  assert.equal(FC.countWords(t.shortened), t.after);
  assert.deepEqual(t.missing, []);
  const r = project.programmes.find((p) => p.institution.includes('Rhinemark'));
  const tr = FC.tailorPlan(project.drafts[0].text, r, project.programmes);
  assert.equal(tr.unit, 'characters');
  assert.ok(tr.after <= 4000);
  assert.equal(FC.countChars(tr.shortened.trim(), true), tr.after);
  assert.deepEqual(FC.paragraphsOf('one\ntwo'), ['one', 'two']);
  assert.deepEqual(FC.paragraphsOf('one\n\ntwo\nmore'), ['one', 'two\nmore']);
});
