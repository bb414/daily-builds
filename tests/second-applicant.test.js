// A second, independent applicant: three invented programme pages written in other
// layouts (a tab-separated rounds table, a Markdown page, an HTML table by applicant type),
// a tracker with its own column names, and a UK applicant rather than an international one.
// These are the cases a fresh-eyes review found the first version misreading.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const FC = require('../src/model.js');

const DIR = path.join(__dirname, 'fixtures', 'second-applicant');
const read = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');
const pages = fs.readdirSync(path.join(DIR, 'pages')).sort().map((f) => ({ name: f, text: read(path.join('pages', f)) }));

function build(needFunding) {
  const profile = JSON.parse(read('profile.json'));
  profile.needFunding = needFunding;
  const { project, report } = FC.buildProject({ asOf: '2026-12-02T09:00', pages, tracker: read('applications.csv'), referees: read('referees.csv'), profile });
  return { project, report, a: FC.analyse(project) };
}
const iso = (ms) => new Date(ms).toISOString().slice(0, 16);
const item = (a, name) => a.items.find((it) => it.p.institution.indexOf(name) === 0);

// the smallest zip reader that will do for a test: stored or deflated entries with sizes in the local header
function unzipEntry(buf, wanted) {
  let i = 0;
  while (i + 30 <= buf.length && buf.readUInt32LE(i) === 0x04034b50) {
    const method = buf.readUInt16LE(i + 8), size = buf.readUInt32LE(i + 18);
    const nameLen = buf.readUInt16LE(i + 26), extraLen = buf.readUInt16LE(i + 28);
    const name = buf.slice(i + 30, i + 30 + nameLen).toString('utf8');
    const start = i + 30 + nameLen + extraLen;
    const data = buf.slice(start, start + size);
    if (name === wanted) return (method === 8 ? zlib.inflateRawSync(data) : data).toString('utf8');
    i = start + size;
  }
  return null;
}

test('every page is read under its own university and time zone', () => {
  const { a } = build(true);
  const got = a.items.map((it) => [it.p.institution, it.p.zone]).sort();
  assert.deepEqual(got, [
    ['Brackenridge University', 'Europe/London'],
    ['Coldwater Bay University', 'America/Los_Angeles'],
    ['Pennock University', 'Europe/London'],
    ['Tavistrand University', 'Australia/Sydney'],
  ]);
});

test('a scholarship tied to a priority round binds to that round, in Melbourne time', () => {
  const t = item(build(true).a, 'Tavistrand');
  const rounds = t.p.dates.filter((d) => d.category === 'deadline').map((d) => [d.date, d.time, d.round && d.round.label]);
  assert.deepEqual(rounds, [['2027-01-08', '17:00', 'Priority'], ['2027-03-31', '17:00', 'Main'], ['2027-05-28', '17:00', 'Final']]);
  assert.equal(iso(t.bindingMs), '2027-01-08T06:00', '5pm AEDT is 6am in London');
  assert.match(t.deadline.short, /priority/i);
  // "until 4 April 2027" is a clock change, not a deadline
  assert.ok(!t.p.dates.some((d) => d.date === '2027-04-04' && d.category === 'deadline'));
  assert.ok(t.p.dates.some((d) => d.date === '2027-02-05' && d.category === 'decision'));
});

test('without funding, the final round binds and the clocks have changed', () => {
  const t = item(build(false).a, 'Tavistrand');
  assert.equal(iso(t.bindingMs), '2027-05-28T07:00', '5pm AEST is 8am BST');
  assert.ok(t.checks.some((c) => c.key === 'tracker' && c.level === 'info'), 'the tracker date is still a live round');
});

test('a table split by applicant type gives each row its own audience', () => {
  const c = item(build(false).a, 'Coldwater');
  const dl = c.p.dates.filter((d) => d.category === 'deadline').map((d) => [d.date, d.time, d.audience]);
  assert.deepEqual(dl, [['2027-01-20', '23:59', 'international'], ['2027-03-01', '23:59', 'home']]);
  // a UK applicant is international in Canada
  assert.equal(iso(c.bindingMs), '2027-01-21T07:59');
});

test('an award that needs a complete application earlier binds when funding matters', () => {
  const c = item(build(true).a, 'Coldwater');
  assert.ok(c.p.dates.some((d) => d.date === '2026-12-15' && d.category === 'funding'));
  assert.equal(iso(c.bindingMs), '2026-12-16T07:59');
  const tracker = c.checks.find((ch) => ch.key === 'tracker');
  assert.match(tracker.text, /20 Jan 2027/);
  assert.match(tracker.text, /15 Dec 2026/);
});

test('Canadian dollars, three letters with two academic, and a letter-grade minimum', () => {
  const c = item(build(true).a, 'Coldwater');
  assert.deepEqual(c.p.fees.application, { amount: 132.25, currency: 'CAD' });
  assert.deepEqual(c.p.fees.tuition, [{ audience: 'international', amount: 11250, currency: 'CAD' }]);
  assert.deepEqual(c.refNeed, { count: 3, academic: 2, professional: 0, unknown: false });
  assert.equal(c.p.academic.grade, 'B+');
  assert.equal(c.p.academic.percent, 76);
  const deg = c.checks.find((ch) => ch.key === 'degree');
  assert.equal(deg.level, 'check', 'grades on another country\'s scale are never called a pass or a fail');
  assert.match(deg.text, /B\+ average \(76%\)/);
  assert.match(deg.text, /2:1 \(67%\)/);
  const stmt = c.p.documents.statement;
  assert.equal(stmt.limit.max, 2500);
  assert.equal(stmt.limit.unit, 'characters');
});

test('Markdown tables: overseas and home rows, an offer-first scholarship and tuition by fee status', () => {
  const fund = item(build(true).a, 'Pennock');
  const dl = fund.p.dates.filter((d) => d.category === 'deadline').map((d) => [d.date, d.time, d.audience]);
  assert.deepEqual(dl, [['2027-03-31', '12:00', 'international'], ['2027-06-30', '12:00', 'home']]);
  assert.ok(fund.p.dates.some((d) => d.date === '2027-09-27' && d.category === 'start'));
  assert.ok(fund.p.rolling, 'rolling admissions noticed');
  assert.ok(fund.p.offerFirst, 'the scholarship needs an offer first');
  // six weeks for a decision, so the application has to be in six weeks before 12 February
  assert.equal(iso(fund.bindingMs), '2027-01-01T23:59');
  assert.equal(fund.p.fees.none, true);
  assert.deepEqual(fund.p.fees.tuition.map((t) => [t.audience, t.amount, t.currency]), [['home', 13950, 'GBP'], ['international', 29400, 'GBP']]);
  assert.equal(fund.refNeed.count, 1);
  assert.equal(fund.refNeed.academic, 1);
  const noFund = item(build(false).a, 'Pennock');
  assert.equal(iso(noFund.bindingMs), '2027-06-30T11:00', 'a home applicant gets the home date, noon BST');
});

test('an entry requirement given as a UK equivalent is compared directly', () => {
  const t = item(build(true).a, 'Tavistrand');
  const deg = t.checks.find((ch) => ch.key === 'degree');
  assert.equal(deg.level, 'meets');
  assert.equal(t.p.academic.minClass, '2:1');
  const eng = t.checks.find((ch) => ch.key === 'english');
  assert.equal(eng.level, 'check');
  assert.match(eng.text, /still in progress/);
});

test('a tracker with its own column names is mapped, matched and merged', () => {
  const { report, project } = build(true);
  assert.equal(report.tracker.mapping.status, "Where I'm at");
  assert.equal(report.tracker.mapping.institution, 'School');
  assert.equal(report.tracker.mapping.deadline, 'Closing');
  assert.equal(report.tracker.matched, 3);
  assert.equal(report.tracker.added, 1);
  assert.ok(report.tracker.problems.some((p) => /10\/02\/2027/.test(p.reason) && /day\/month/.test(p.reason)));
  const status = Object.fromEntries(project.programmes.map((p) => [p.institution.split(' ')[0], p.status]));
  assert.deepEqual(status, { Coldwater: 'not-started', Pennock: 'drafting', Tavistrand: 'drafting', Brackenridge: 'not-started' });
  const brack = project.programmes.find((p) => /Brackenridge/.test(p.institution));
  assert.ok(brack.warnings.some((w) => /time zone/.test(w)), 'a tracker-only row says what is missing');
});

test('each referee is planned where they are needed', () => {
  const { a } = build(true);
  const c = item(a, 'Coldwater');
  assert.equal(c.refIds.length, 3, 'all three, two of them academic');
  const p = item(a, 'Pennock');
  assert.equal(p.refIds.length, 1);
  const academic = new Set(a.items.flatMap((it) => it.refIds));
  assert.ok(academic.size >= 2);
});

test('drafts find their programme by file name or by the university they name', () => {
  const { project } = build(true);
  const progs = project.programmes;
  const cold = progs.find((p) => /Coldwater/.test(p.institution));
  const tav = progs.find((p) => /Tavistrand/.test(p.institution));
  const soi = read('drafts/coldwater-statement-of-intent.txt');
  assert.deepEqual(FC.guessDraftProgrammes('coldwater-statement-of-intent.txt', soi, progs), [cold.id]);
  assert.deepEqual(FC.guessDraftProgrammes('my statement.txt', soi, progs), [cold.id], 'by the name used in the text');
  const xml = unzipEntry(fs.readFileSync(path.join(DIR, 'drafts', 'tavistrand-personal-statement.docx')), 'word/document.xml');
  const text = FC.docxXmlToText(xml);
  assert.ok(FC.countWords(text) > 300);
  assert.deepEqual(FC.guessDraftProgrammes('tavistrand-personal-statement.docx', text, progs), [tav.id]);
});

test('a cut plan keeps the greeting and title out of the opening and counts characters with spaces', () => {
  const { project } = build(true);
  const cold = project.programmes.find((p) => /Coldwater/.test(p.institution));
  const soi = read('drafts/coldwater-statement-of-intent.txt');
  const plan = FC.tailorPlan(soi, cold, project.programmes);
  assert.equal(plan.unit, 'characters');
  assert.equal(plan.target, 2500);
  assert.equal(plan.rows[0].role, 'frame');
  assert.equal(plan.rows[0].reason, 'Greeting.');
  assert.equal(plan.rows[1].role, 'frame');
  assert.equal(plan.rows[2].role, 'keep', 'the first real paragraph is the opening');
  assert.match(plan.rows[2].reason, /^Opening/);
  if (plan.total > plan.target) assert.ok(plan.after <= plan.target || plan.trimPct > 0);
  assert.ok(!plan.cuts.some((i) => plan.rows[i].role === 'frame'), 'frames are never cut');
});

test('the referee letter for this applicant names the right programmes and dates', () => {
  const { a, project } = build(true);
  const letters = FC.refereeLetters(a, project.profile).filter((l) => l.subject);
  assert.equal(letters.length, 3);
  const treloar = letters.find((l) => /Treloar/.test(l.body));
  assert.match(treloar.body, /Coldwater Bay/);
  assert.ok(!/undefined|NaN|null/.test(letters.map((l) => l.subject + l.body).join('\n')));
});

test('the subject of a programme title, for matching drafts', () => {
  assert.equal(FC.subjectOf('Master of Science in Environmental Economics'), 'Environmental Economics');
  assert.equal(FC.subjectOf('Master of Data Science'), 'Data Science');
  assert.equal(FC.subjectOf('MSc Behavioural Science'), 'Behavioural Science');
  assert.equal(FC.subjectOf('MPhil in Development Studies (full time)'), 'Development Studies');
  assert.equal(FC.subjectOf('MSc'), '');
  assert.equal(FC.subjectOf("Master's in Public Policy"), 'Public Policy');
  assert.equal(FC.subjectOf('Master of Public Health'), 'Public Health');
  assert.equal(FC.subjectOf('Master of Business Administration (MBA)'), 'Business Administration');
  assert.equal(FC.subjectOf('M.Sc. Physics'), 'Physics');
  assert.equal(FC.subjectOf('Master of Science'), '');
});

test('a two-column list of facts is not read as a table with a header', () => {
  const text = '# MSc Test Studies\nKelda University, Leeds, United Kingdom\n\n| References | Two academic references |\n| Deadline | 15 January 2027 |\n| Decision | by 1 March 2027 |\n';
  const p = FC.readProgramme({ name: 'kv.md', text }, { y: 2026, m: 12, d: 2 }, { userZone: 'Europe/London' });
  assert.deepEqual(p.dates.map((d) => [d.date, d.category]), [['2027-01-15', 'deadline'], ['2027-03-01', 'decision']]);
  assert.equal(p.references.count, 2);
});
