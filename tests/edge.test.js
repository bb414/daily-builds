// Loop 6 audit: empty, malformed, very large and oddly formatted inputs.
const test = require('node:test');
const assert = require('node:assert/strict');
const FC = require('../src/model.js');

const ASOF = { y: 2026, m: 12, d: 2 };
const read = (text, name) => FC.readProgramme({ name: name || 'x.txt', text }, ASOF, { userZone: 'Europe/London' });
const asOfMs = FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0);

test('empty and whitespace pages give a named programme with clear warnings, not a crash', () => {
  for (const t of ['', '   \n\n\t', null, undefined]) {
    const p = read(t);
    assert.equal(p.dates.length, 0);
    assert.ok(p.warnings.some((w) => /No application deadline/.test(w)));
    assert.equal(FC.bindingDeadline(p, {}, asOfMs).kind, 'none');
  }
});

test('binary junk is read without throwing', () => {
  let junk = '';
  for (let i = 0; i < 5000; i++) junk += String.fromCharCode((i * 7919) % 65536);
  const p = read(junk, 'junk.bin');
  assert.ok(Array.isArray(p.dates));
});

test('impossible dates are ignored and odd ones are flagged', () => {
  const p = read('MSc Test\nTest University\nApplication deadline: 31 February 2027. Round 2: 30/02/2027. Final deadline: 3/4/2027.');
  assert.ok(!p.dates.some((d) => d.date === '2027-02-31' || d.date === '2027-02-30'));
  const amb = p.dates.find((d) => d.date === '2027-04-03');
  assert.ok(amb && amb.ambiguous, 'day/month order flagged');
  assert.ok(p.warnings.some((w) => /Read 3 April 2027 as day first/.test(w)));
});

test('a page of nearly a megabyte with three hundred dates is read in under two seconds', () => {
  const lines = [];
  for (let i = 0; i < 300; i++) lines.push('Round ' + (i % 9 + 1) + ': ' + (i % 28 + 1) + ' March 2027 at 12:00 UK time. ' + 'Filler text about the programme and its modules. '.repeat(60));
  const big = 'MSc Huge\nHuge University\n' + lines.join('\n');
  assert.ok(big.length > 850000);
  const t0 = Date.now();
  const p = read(big);
  assert.ok(Date.now() - t0 < 2000, 'took ' + (Date.now() - t0) + ' ms');
  assert.ok(p.dates.length >= 300);
});

test('a five-thousand-row tracker imports quickly and reports every bad row', () => {
  const rows = ['University,Programme,Deadline,Status'];
  for (let i = 0; i < 5000; i++) rows.push('Uni ' + i + ',MSc ' + i + ',' + (i % 10 === 0 ? 'soon' : (i % 28 + 1) + '/03/2027') + ',' + (i % 3 ? 'drafting' : ''));
  const t0 = Date.now();
  const r = FC.importTracker(rows.join('\n'), ASOF, 'Europe/London');
  assert.ok(Date.now() - t0 < 3000);
  assert.equal(r.programmes.length, 5000);
  assert.equal(r.problems.filter((x) => /Could not read the deadline/.test(x.reason)).length, 500);
});

test('analysing two hundred programmes stays fast', () => {
  const project = FC.newProject();
  project.asOf = '2026-12-02T09:00';
  for (let i = 0; i < 200; i++) {
    project.programmes.push(read('MSc Number ' + i + '\nPlace ' + i + ' University, United Kingdom\nApplication deadline: ' + (i % 28 + 1) + ' January 2027 at 12:00 UK time. Two references, one academic. Personal statement of up to 800 words.', 'p' + i + '.txt'));
  }
  project.referees = FC.parseReferees('Dr A, academic\nDr B, academic\nC Boss, line manager').referees;
  const t0 = Date.now();
  const a = FC.analyse(project);
  const ics = FC.toICS(project, a);
  FC.trackerCSV(project, a);
  FC.refereeLetters(a, project.profile);
  assert.ok(Date.now() - t0 < 1500, 'took ' + (Date.now() - t0) + ' ms');
  assert.equal(a.items.length, 200);
  assert.ok(ics.events > 200);
});

test('CSV oddities: unterminated quotes, ragged rows, only a header', () => {
  assert.deepEqual(FC.parseCSV('a,b\n"open quote,1\n').length, 2);
  const r = FC.importTracker('University,Deadline\n', ASOF, 'Europe/London');
  assert.equal(r.programmes.length, 0);
  const none = FC.importTracker('just,some,words\n1,2,3', ASOF, 'Europe/London');
  assert.match(none.problems[0].reason, /No header row/);
  const ragged = FC.importTracker('University,Programme,Deadline\nA Uni\nB Uni,MSc B,15/01/2027,extra,cells', ASOF, 'Europe/London');
  assert.equal(ragged.programmes.length, 2);
  assert.equal(ragged.programmes[1].dates[0].date, '2027-01-15');
});

test('merging a two-thousand-row tracker onto your pages is quick, and two programmes at one university stay apart', () => {
  const rows = ['University,Programme,Deadline'];
  for (let i = 0; i < 2000; i++) rows.push('Uni ' + i + ',MSc ' + i + ',' + (i % 28 + 1) + '/03/2027');
  rows.push('Same University,MSc Alpha,01/02/2027', 'Same University,MSc Beta,02/02/2027');
  const pages = [read('MSc Alpha\nSame University\nApplication deadline: 1 February 2027.', 'a.txt')];
  const t0 = Date.now();
  const r = FC.importTracker(rows.join('\n'), ASOF, 'Europe/London');
  const m = FC.mergeTracker(pages, r.programmes);
  assert.ok(Date.now() - t0 < 3000, 'took ' + (Date.now() - t0) + ' ms');
  assert.equal(m.report.matched.length, 1, 'Alpha matches its page');
  assert.equal(m.programmes.length, 2002, 'Beta is added, not merged into Alpha');
});

test('referee lists: empty, no names, odd separators', () => {
  assert.deepEqual(FC.parseReferees('').referees, []);
  assert.equal(FC.parseReferees('Name,Email\n,someone@example.com').problems.length, 1);
  assert.equal(FC.parseReferees('Dr X | supervisor | x@example.ac.uk').referees[0].email, 'x@example.ac.uk');
});

test('a plan with nothing in it, and one with missing fields, still works', () => {
  const a = FC.analyse(FC.newProject(), asOfMs);
  assert.equal(a.items.length, 0);
  assert.equal(a.summary.first, null);
  assert.equal(FC.toICS(FC.newProject(), a).events, 0);
  assert.match(FC.weekDigest(FC.newProject(), a, 7), /Nothing due/);
  const thin = FC.loadProject(JSON.stringify({ programmes: [{ id: 'p1', title: 'MSc', institution: 'X University', dates: [{ id: 'd', date: '2027-01-10', category: 'deadline', zone: 'Europe/London' }] }] }));
  const at = FC.analyse(thin, asOfMs);
  assert.equal(at.items[0].deadline.binding.d.date, '2027-01-10');
  assert.match(at.items[0].deadline.reason, /No time given/);
});

test('deadlines in the past and on daylight-saving change days', () => {
  const p = read('MSc Clock\nClock University, United Kingdom\nApplication deadline: 28 March 2027 at 01:30 UK time.');
  const ms = FC.dateInstant(p.dates[0]);
  assert.equal(new Date(ms).toISOString(), '2027-03-28T01:30:00.000Z', '01:30 does not exist in London that night: read as GMT');
  const q = read('MSc Fall\nFall University, United States\nApplication deadline: November 7, 2027 at 1:30 a.m. ET.');
  assert.equal(new Date(FC.dateInstant(q.dates[0])).toISOString(), '2027-11-07T05:30:00.000Z', 'the first 01:30 (EDT), the safe reading');
  assert.equal(new Date(FC.localToUtc('America/New_York', 2027, 3, 14, 2, 30)).toISOString(), '2027-03-14T07:30:00.000Z', '02:30 does not exist: read as EST');
  assert.equal(new Date(FC.localToUtc('Europe/London', 2026, 10, 25, 1, 30)).toISOString(), '2026-10-25T00:30:00.000Z', 'the first 01:30 in London (BST)');
});

test('statements: empty drafts, drafts with only spaces and enormous drafts', () => {
  const p = read('MSc S\nS University\nPersonal statement: no more than 500 words.');
  assert.equal(FC.checkDraft('', p, [p]).words, 0);
  assert.equal(FC.tailorPlan('   ', p, [p]).rows.length, 0);
  const huge = ('word '.repeat(150) + '\n\n').repeat(400);
  const t0 = Date.now();
  const t = FC.tailorPlan(huge, p, [p]);
  assert.ok(Date.now() - t0 < 1500);
  assert.equal(t.total, 60000);
  assert.ok(t.after <= 500 || t.trimPct > 0);
});

test('names with regular-expression characters do not break the checks', () => {
  const a = read('MSc A\nA+B (Test) University\nDeadline: 1 March 2027.');
  const b = read('MSc B\nC.D* [Inst] University\nDeadline: 2 March 2027.');
  const c = FC.checkDraft('I love A+B (Test) University and C.D* [Inst].', a, [a, b]);
  assert.ok(Array.isArray(c.leftovers));
  assert.ok(Array.isArray(FC.tailorPlan('one\n\ntwo', a, [a, b]).rows));
});

test('a hand-edited plan with broken parts still opens and works', () => {
  const broken = { programmes: [null, 5, { title: 'MSc Thin', dates: [{ date: 'soon' }, { date: '2027-01-10', category: 'weird', zone: 'Mars/Base' }], documents: { cv: null }, fees: [], status: 'whatever', zone: 'Nowhere' }],
    profile: { tests: null, degree: 'first', english: null, busy: [{ from: 'x' }, { from: '2027-01-11', to: '2027-01-12' }], timeZone: 'Moon' }, referees: [{ name: 'Dr X', timeZone: 'Atlantis' }, null], drafts: [{ text: 'hello' }, 7], assignments: [], done: null };
  const p = FC.loadProject(JSON.stringify(broken));
  assert.equal(p.programmes.length, 1);
  assert.equal(p.programmes[0].dates.length, 1);
  assert.equal(p.programmes[0].dates[0].category, 'other');
  assert.equal(p.profile.timeZone, 'Europe/London');
  assert.equal(p.profile.busy.length, 1);
  const a = FC.analyse(p, FC.localToUtc('Europe/London', 2026, 12, 2, 9, 0));
  assert.equal(a.items.length, 1);
  FC.toICS(p, a); FC.trackerCSV(p, a); FC.documentsCSV(p, a); FC.refereeLetters(a, p.profile); FC.weekDigest(p, a, 7);
});

test('names that clash with built-in object properties are not treated as real values', () => {
  const p = FC.loadProject(JSON.stringify({ programmes: [{ title: 'MSc', zone: 'constructor', dates: [{ date: '2027-01-10', category: 'constructor', zone: 'toString' }] }], profile: { timeZone: 'constructor', degree: { classification: 'constructor' } } }));
  assert.equal(p.programmes[0].zone, 'Europe/London');
  assert.equal(p.programmes[0].dates[0].category, 'other');
  assert.equal(p.programmes[0].dates[0].zone, 'Europe/London');
  assert.equal(FC.zoneInfo('constructor'), null);
});
