// A fourth applicant, from the third fresh-eyes review: an applicant in India (and the same
// pages for one in Germany), with text copied out of a PDF prospectus, a German page with an
// AoE scholarship, a Canadian page with two intakes, a Singapore page whose second round is
// for citizens only, a US page whose only deadline is "the first Friday in February", and a
// Hong Kong page that lists three programmes in one table.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const FC = require('../src/model.js');

const DIR = path.join(__dirname, 'fixtures', 'fourth-applicant');
const read = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');
const pages = fs.readdirSync(path.join(DIR, 'pages')).sort().map((f) => ({ name: f, text: read(path.join('pages', f)) }));
const ASOF = { y: 2026, m: 12, d: 2 };
const iso = (ms) => (ms == null ? null : new Date(ms).toISOString().slice(0, 16));
const page = (name) => FC.readProgramme(pages.find((p) => p.name.indexOf(name) === 0), ASOF, { userZone: 'Asia/Kolkata' });

function bindings(profileFile, needFunding) {
  const profile = JSON.parse(read(profileFile));
  profile.needFunding = needFunding;
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages, profile });
  const out = {};
  for (const it of FC.analyse(project).items) out[it.p.institution.split(' ')[0]] = iso(it.bindingMs);
  return out;
}

test('hand-worked binding deadlines for an applicant in India', () => {
  assert.deepEqual(bindings('profile-india.json', true), {
    Bukit: '2027-01-15T15:59', Corrabhal: '2027-02-26T12:00', Pemberton: '2027-02-06T04:59',
    Rideau: '2026-12-16T04:59', Tai: '2027-02-28T04:00', Hochschule: '2027-01-16T11:59',
  });
  assert.deepEqual(bindings('profile-india.json', false), {
    Bukit: '2027-01-15T15:59', Corrabhal: '2027-02-26T12:00', Pemberton: '2027-02-06T04:59',
    Rideau: '2027-01-16T04:59', Tai: '2027-02-28T04:00', Hochschule: '2027-03-31T21:59',
  });
});

test('an applicant from Germany uses the EU dates in Germany and in the Netherlands', () => {
  assert.equal(bindings('profile-germany.json', false).Hochschule, '2027-07-15T21:59');
  assert.equal(bindings('profile-germany.json', true).Hochschule, '2027-01-16T11:59');
  const dutch = { name: 'z.html', text: fs.readFileSync(path.join(__dirname, 'fixtures', 'third-applicant', 'pages', 'zuiderhaven-msc-urban-water.html'), 'utf8') };
  const profile = JSON.parse(read('profile-germany.json'));
  profile.needFunding = false;
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [dutch], profile });
  const it = FC.analyse(project).items[0];
  assert.equal(it.deadline.audience, 'home');
  assert.equal(iso(it.bindingMs), '2027-05-01T21:59');
});

test('a scholarship in AoE does not set the page zone, and its window closes on the funding date', () => {
  const p = page('weserbergland');
  assert.equal(p.zone, 'Europe/Berlin');
  const by = (date) => p.dates.find((d) => d.date === date);
  assert.equal(by('2027-07-15').audience, 'home', '"Bewerbungsschluss (EU/EWR)"');
  assert.equal(by('2027-07-15').category, 'deadline');
  assert.equal(by('2027-01-15').category, 'funding');
  assert.equal(by('2027-01-15').zone, 'AoE');
  assert.equal(by('2027-01-15').fundingKind, 'application', '"must be submitted by the same date"');
  assert.equal(by('2026-11-01').category, 'other', 'the window opening is not a deadline');
  assert.deepEqual(p.prompts, ['Why renewable energy systems', 'Which of our three specialisations you would choose']);
});

test('two intakes: the earliest deadline still open, "Eastern" with p.m., and the first Friday in February', () => {
  const p = page('rideau');
  assert.equal(p.zone, 'America/New_York');
  assert.ok(p.warnings.some((w) => /More than one intake \(September intake, January intake\)/.test(w)));
  const ref = p.dates.find((d) => d.category === 'reference');
  assert.equal(ref.date, '2027-02-05', 'the first Friday in February 2027');
  const profile = JSON.parse(read('profile-india.json'));
  profile.needFunding = false;
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [pages.find((x) => /rideau/.test(x.name))], profile });
  const it = FC.analyse(project).items[0];
  assert.match(it.deadline.reason, /more than one intake/);
  assert.equal(new Date(it.refDueMs).toISOString().slice(0, 10), '2027-02-06', 'referees are told the page\'s own date');
});

test('nth weekdays in any month', () => {
  const d = (t) => { const r = FC.findDates(t); return r.map((x) => [x.y, x.m, x.d]); };
  assert.deepEqual(d('the first Friday in February 2027'), [[2027, 2, 5]]);
  assert.deepEqual(d('the last Monday of May 2027'), [[2027, 5, 31]]);
  assert.deepEqual(d('the second Tuesday in March 2027'), [[2027, 3, 9]]);
});

test('a round for citizens only, and a dash between two full dates is a window', () => {
  const p = page('bukit');
  const r2 = p.dates.find((d) => d.date === '2027-03-31');
  assert.equal(r2.round.n, 2);
  assert.equal(r2.audience, 'home', '"Round 2 is open to Singapore citizens and permanent residents only"');
  assert.equal(p.dates.find((d) => d.date === '2027-01-16').category, 'open');
  assert.deepEqual(p.prompts, ['Why supply chain analytics', 'What you have done so far', 'What you plan to do after the programme']);
});

test('text copied from a PDF: lines joined, words unhyphenated, the all-caps university named', () => {
  const p = page('corrabhal');
  assert.equal(p.institution, 'Corrabhal University');
  const intl = p.dates.find((d) => d.date === '2027-02-26');
  assert.equal(intl.time, '12:00');
  assert.equal(intl.audience, 'international');
  assert.ok(p.offerFirst, '"who hold an offer of a place on the programme" across a line break');
  assert.equal(p.references.academic, 1);
  assert.deepEqual(p.fees.tuition.map((t) => t.audience + ':' + t.amount), ['home:11900', 'international:27300'], '£6,000 off is not tuition');
  assert.deepEqual(p.prompts, ['Why you have chosen this programme', 'What you hope to do after graduating']);
  assert.equal(FC.cleanText('A very long line of prospectus text that runs on past the margin and\ncontinues here. Another long line that also runs on without stopping at\nthe end of it. A third long line that keeps going and going without any\nfull stop. And a fourth long line of text that wraps onto the next one\nhere. Then an equiv-\nalent word.').split('\n').length, 1);
  assert.equal(FC.cleanText('Postgraduate virtual open evening: Wednesday 20 January 2027 at six. Book\nMSc Marine Policy'), 'Postgraduate virtual open evening: Wednesday 20 January 2027 at six. Book\nMSc Marine Policy', 'ordinary pages are not joined up');
});

test('an assistantship is funding, a Unicode minus is a minus, and the only deadline is a weekday phrase', () => {
  const p = page('pemberton');
  const asst = p.dates.find((d) => d.date === '2027-01-08');
  assert.equal(asst.category, 'funding');
  assert.equal(asst.zone, 'America/New_York');
  assert.equal(p.dates.find((d) => d.category === 'deadline').date, '2027-02-05');
  assert.equal(FC.findZone(FC.cleanText('due 8 January (UTC\u22125)')).zone, 'UTC-5');
});

test('a table of several programmes keeps its own row, with rounds and clearing from the column headers', () => {
  const p = page('tai-lam');
  assert.equal(p.title, 'MA Translation and Interpreting');
  assert.deepEqual(p.otherProgrammes, ['MSc Urban Analytics', 'MSocSc Media and Public Affairs']);
  assert.ok(p.warnings.some((w) => /This page lists 3 programmes/.test(w)));
  const own = p.dates.filter((d) => d.include);
  assert.deepEqual(own.map((d) => [d.date, d.round && d.round.label]), [['2026-11-30', 'Main'], ['2027-02-28', 'Late']]);
  assert.equal(own[0].fundingKind, 'application', '"by the Main Round deadline" carries the scholarship');
  assert.ok(p.dates.filter((d) => !d.include).every((d) => /another programme on this page/.test(d.note)));
});

test('a page with no time zone follows yours when yours changes', () => {
  const v = { name: 'a.txt', text: read('variants/ardencairn-msc-data-journalism.txt') };
  const profile = JSON.parse(read('profile-india.json'));
  profile.timeZone = 'Europe/London';
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [v], profile });
  assert.equal(iso(FC.analyse(project).items[0].bindingMs), '2027-02-20T17:00');
  project.profile.timeZone = 'Asia/Kolkata';
  assert.equal(iso(FC.analyse(project).items[0].bindingMs), '2027-02-20T11:30');
  assert.equal(project.programmes[0].zone, 'Asia/Kolkata');
});

test('statements: one leftover university is one entry, and no questions means nothing is "not asked"', () => {
  const progs = pages.map((x) => FC.readProgramme(x, ASOF, { userZone: 'Asia/Kolkata' }));
  const draft = read('drafts/master-statement-shipping.txt');
  const corr = progs.find((p) => /Corrabhal/.test(p.institution));
  const fakeBukit = 'I would bring this experience to Bukit Serene, where the analytics focus at Bukit Serene suits me.';
  const c = FC.checkDraft(draft + '\n\n' + fakeBukit, corr, progs);
  const b = c.leftovers.filter((l) => /Bukit|Serene/.test(l.name));
  assert.equal(b.length, 1);
  assert.equal(b[0].name, 'Bukit Serene');
  const tai = progs.find((p) => /Tai Lam/.test(p.institution));
  const plan = FC.tailorPlan(draft, tai, progs);
  assert.ok(!plan.rows.some((r) => r.reason === 'Not something this programme asks about.'));
});
