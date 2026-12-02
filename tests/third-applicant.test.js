// A third applicant, from the second fresh-eyes review: a Dutch page laid out as a
// definition list, a New Zealand page with two intakes, an Irish FAQ page that says "IST",
// a UK page saved from the browser with its menus, and a US page with a priority round
// that carries fellowships. A UK applicant, so international everywhere but the UK.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const zlib = require('zlib');
const FC = require('../src/model.js');

const DIR = path.join(__dirname, 'fixtures', 'third-applicant');
const read = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');
const pageFiles = fs.readdirSync(path.join(DIR, 'pages')).sort();
const pages = pageFiles.map((f) => ({ name: f, text: read(path.join('pages', f)) }));
const ASOF = { y: 2026, m: 12, d: 2 };

function build(needFunding, extra) {
  const profile = JSON.parse(read('profile.json'));
  profile.needFunding = needFunding;
  const { project, report } = FC.buildProject(Object.assign({ asOf: '2026-12-02T09:00', pages, tracker: read('tracker.csv'), referees: read('referees.csv'), profile }, extra || {}));
  return { project, report, a: FC.analyse(project) };
}
const iso = (ms) => (ms == null ? null : new Date(ms).toISOString().slice(0, 16));
const item = (a, name) => a.items.find((it) => it.p.institution.indexOf(name) >= 0);
const page = (name) => FC.readProgramme(pages.find((p) => p.name.indexOf(name) === 0), ASOF, { userZone: 'Europe/London' });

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

test('hand-worked binding deadlines, with and without funding', () => {
  const want = {
    Brindlewood: ['2027-02-02T05:59', '2027-02-02T05:59'],
    'Kōwhai': ['2027-05-01T05:00', '2027-05-01T05:00'],
    'Lough Carrig': ['2026-12-18T23:59', '2027-01-29T17:00'],
    Saltmarsh: ['2027-02-12T12:00', '2027-07-31T11:00'],
    Zuiderhaven: ['2027-01-10T22:59', '2027-01-15T22:59'],
  };
  for (const [fund, col] of [[true, 0], [false, 1]]) {
    const { a } = build(fund);
    for (const name of Object.keys(want)) assert.equal(iso(item(a, name).bindingMs), want[name][col], name + (fund ? ' with' : ' without') + ' funding');
  }
});

test('a definition list keeps each label with its date, so the audience is not lost', () => {
  const p = page('zuiderhaven');
  assert.equal(p.country, 'Netherlands', 'a sentence listing degree countries is not where the university is');
  assert.equal(p.zone, 'Europe/Amsterdam');
  const by = (date) => p.dates.find((d) => d.date === date);
  assert.equal(by('2027-01-15').audience, 'international', '"non-EU/EEA students" is not "EU/EEA students"');
  assert.equal(by('2027-05-01').audience, 'home');
  assert.equal(by('2027-01-10').category, 'funding');
  assert.equal(by('2027-01-10').fundingKind, 'application');
  assert.deepEqual([p.start.y, p.start.m, p.start.d], [2027, 8, 30]);
  assert.ok(!p.warnings.some((w) => /day first/.test(w)), 'one clearly day-first date settles the order for the page');
  assert.equal(p.references.method, 'upload', '"Upload the letters yourself" follows the reference line');
});

test('two intakes: no phantom range, domestic dates kept apart, and a warning', () => {
  const p = page('kowhai');
  assert.ok(!p.dates.some((d) => d.date === '2027-06-01'), '"Trimester 1 and 15 June" is not a range');
  const dom = p.dates.filter((d) => d.audience === 'home').map((d) => d.date);
  assert.deepEqual(dom, ['2027-01-31', '2027-06-15']);
  assert.ok(p.warnings.some((w) => /More than one intake \(Trimester 1, Trimester 2\)/.test(w)));
  assert.deepEqual([p.start.y, p.start.m], [2027, 2]);
  assert.equal(p.zone, 'Pacific/Auckland');
});

test('IST on an Irish page is Irish time, a late window never binds, and an FAQ answer counts', () => {
  const p = page('lough-carrig');
  const late = p.dates.find((d) => d.date === '2027-06-30');
  assert.equal(late.zone, 'Europe/Dublin');
  assert.equal(late.round.label, 'Late');
  assert.equal(p.references.count, 2, '"Q: How many references do I need? A: Two."');
  assert.equal(p.references.academic, 1);
  assert.ok(!p.prompts.some((q) => /^Q:|closing date|references/i.test(q)), 'FAQ questions are not statement prompts');
  assert.deepEqual(p.prompts, ['Why you want to work in climate finance', 'What you have done so far']);
  assert.equal(p.decisionWeeks, 4);
  const { a } = build(false);
  const it = item(a, 'Lough Carrig');
  assert.ok(it.deadline.alternatives.every((x) => !(x.d.round && x.d.round.label === 'Late')));
});

test('a page saved with its menus: the real title, the real university, UK time and the studentship', () => {
  const p = page('saltmarsh');
  assert.equal(p.title, 'MSc Marine and Coastal Policy');
  assert.equal(p.institution, 'Saltmarsh Abbey University');
  assert.equal(p.zone, 'Europe/London', 'an open evening in GMT does not pin summer deadlines to GMT');
  const f = p.dates.filter((d) => d.category === 'funding').map((d) => [d.date, d.fundingKind]);
  assert.deepEqual(f, [['2027-02-12', 'application'], ['2027-02-26', 'separate']]);
  assert.deepEqual(p.fees.tuition.map((t) => t.amount), [11750, 24900], 'the stipend is not tuition');
  const final = p.dates.find((d) => d.date === '2027-07-31');
  assert.equal(final.audience, 'all', '"for all applicants"');
  assert.ok(!p.dates.some((d) => d.date === '2026-11-27' && d.include), 'a news item is not a deadline');
});

test('lower-case "Central time", a US state, a closure notice and a passed fellowship round', () => {
  const p = page('brindlewood');
  assert.equal(p.zone, 'America/Chicago');
  assert.equal(p.country, 'United States');
  assert.equal(p.rolling, false, '"as space allows" after the deadline is not rolling admissions');
  assert.ok(p.dates.every((d) => !(d.date === '2026-11-27' && d.include)), 'a Thanksgiving closure is not a deadline');
  const prio = p.dates.find((d) => d.round && d.round.label === 'Priority');
  assert.ok(prio.funding, 'fellowships named in the next sentence still ride on the priority deadline');
  assert.ok(!p.prompts.some((q) => /^Questions/.test(q)));
  const lim = p.documents.statement.limit;
  assert.equal(lim.text, 'two pages, double-spaced');
  assert.equal(FC.wordsEquivalent(lim), 500, 'two double-spaced pages hold about 500 words');
  const it = item(build(true).a, 'Brindlewood');
  assert.ok(it.deadline.fundingPassed);
  assert.match(it.deadline.reason, /for a place only/);
});

test('a priority round still ahead binds when funding matters', () => {
  const v = { name: 'brindlewood-priority-dec15.html', text: read('variants/brindlewood-priority-dec15.html') };
  const profile = JSON.parse(read('profile.json'));
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [v], profile });
  assert.equal(iso(FC.analyse(project).items[0].bindingMs), '2026-12-16T05:59');
  profile.needFunding = false;
  const b = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [v], profile });
  assert.equal(iso(FC.analyse(b.project).items[0].bindingMs), '2027-02-02T05:59');
});

test('time zones in a tracker column: names, IANA ids, cities and countries', () => {
  const csv = 'University,Programme,Deadline,Time,Time zone\n' + [
    'A Uni,MSc A,15/01/2027,17:00,US Central', 'B Uni,MSc B,15/01/2027,17:00,Asia/Tokyo', 'C Uni,MSc C,15/01/2027,17:00,Singapore',
    'D Uni,MSc D,15/01/2027,17:00,NZ time', 'E Uni,MSc E,15/01/2027,17:00,Pacific time', 'F Uni,MSc F,15/01/2027,17:00,Irish time',
    'G Uni,MSc G,15/01/2027,17:00,Eastern', 'H Uni,MSc H,15/01/2027,17:00,Mars time',
  ].join('\n');
  const r = FC.importTracker(csv, ASOF, 'Europe/London');
  assert.deepEqual(r.programmes.map((p) => p.zone), ['America/Chicago', 'Asia/Tokyo', 'Asia/Singapore', 'Pacific/Auckland', 'America/Los_Angeles', 'Europe/Dublin', 'America/New_York', 'Europe/London']);
  assert.ok(r.problems.some((p) => /Mars time/.test(p.reason)), 'an unknown zone is reported, not silently London');
  const { report } = build(true);
  assert.equal(report.tracker.matched, 5);
  assert.equal(report.tracker.added, 1);
});

test('"12:00 midnight" is the end of the day, not noon', () => {
  const t = FC.findTime('12:00 midnight CET');
  assert.deepEqual([t.h, t.mi], [23, 59]);
  assert.deepEqual([FC.findTime('12 noon').h, FC.findTime('12:00 noon').h], [12, 12]);
});

test('statements: a small overage is trimmed, pages are double-spaced, and "Coast" is not a leftover name', () => {
  const { project } = build(true);
  const progs = project.programmes;
  const lough = progs.find((p) => /Lough/.test(p.institution));
  const ls = read('drafts/lough-carrig-personal-statement.md');
  const plan = FC.tailorPlan(ls, lough, progs);
  assert.ok(plan.total > plan.target && plan.total - plan.target < 100);
  assert.deepEqual(plan.cuts, [], 'forty-odd characters over is a trim, not a lost paragraph');
  assert.ok(plan.trimPct > 0 && plan.trimPct <= 3);
  assert.deepEqual(plan.missing, FC.checkDraft(ls, lough, progs).missingTopics, 'the plan and the check agree on what is missing');
  const brind = progs.find((p) => /Brindlewood/.test(p.institution));
  const bs = read('drafts/brindlewood-statement-of-purpose.txt');
  const bc = FC.checkDraft(bs, brind, progs);
  assert.equal(bc.measure, Math.ceil(FC.countWords(bs) / 250 * 10) / 10);
  const salt = progs.find((p) => /Saltmarsh/.test(p.institution));
  const xml = unzipEntry(fs.readFileSync(path.join(DIR, 'drafts', 'saltmarsh-personal-statement.docx')), 'word/document.xml');
  const st = FC.docxXmlToText(xml);
  assert.deepEqual(FC.guessDraftProgrammes('saltmarsh-personal-statement.docx', st, progs), [salt.id]);
  const sc = FC.checkDraft(st, salt, progs);
  assert.deepEqual(sc.leftovers, [], '"Solway coast" is not "Kowhai Coast University"');
  assert.deepEqual(bc.leftovers.map((l) => l.name), ['Zuiderhaven'], 'a real leftover still is flagged');
});

test('tuition audiences written after the amount, and audience headings', () => {
  const r = (text) => FC.readProgramme({ name: 'x.txt', text }, ASOF, {});
  const fees = (t) => r('MSc Fee Test\nFee University, Leeds, United Kingdom\n' + t).fees.tuition.map((x) => x.audience + ':' + x.amount);
  assert.deepEqual(fees('Tuition fees 2027/28: £13,950 for home students, £29,400 for international students.'), ['home:13950', 'international:29400']);
  assert.deepEqual(fees('Tuition fees: GBP 13,950 (home), GBP 29,400 (overseas).'), ['home:13950', 'international:29400']);
  assert.deepEqual(fees('Tuition 2027/28: Home £11,750; International £24,900.'), ['home:11750', 'international:24900']);
  assert.deepEqual(r('MSc Test\nTest University home\nApplication deadline: 15 January 2027.').dates.map((d) => d.audience), ['all'], 'a logo link is not an audience');
  const q = r('MSc Test\nTest University, Leeds, UK\n\nInternational applicants\nApply by 15 January 2027.\n\nHome applicants\nApply by 30 June 2027.');
  assert.deepEqual(q.dates.map((d) => d.date + ':' + d.audience), ['2027-01-15:international', '2027-06-30:home']);
});

test('awards in the plural are not tuition either', () => {
  const p = FC.readProgramme({ name: 'x.txt', text: 'MSc Fee Test\nFee University, Leeds, United Kingdom\nFees and funding: tuition £9,500 for home students. Ten scholarships of £5,000 for EU students and bursaries worth up to £2,000 are available.' }, ASOF, {});
  assert.deepEqual(p.fees.tuition.map((x) => x.amount), [9500]);
});
