// Pages written to trip the newer rules into a late answer: lists without bullets that are
// not PDF text, interview and offer windows, a fee-status table, a modules table, "every
// second Tuesday", a scholarship named on a round's line, a Norwegian page, "advise all
// applicants", late applications that will not be considered. Each line is a hand-worked
// binding deadline (UTC) for a UK applicant and an applicant in India, with and without funding.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const FC = require('../src/model.js');

const DIR = path.join(__dirname, 'fixtures', 'over-eager');
const read = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');
const iso = (ms) => (ms == null ? null : new Date(ms).toISOString().slice(0, 16));

function binds(file) {
  const page = { name: path.basename(file), text: read(file) };
  const out = [];
  for (const [pf, fund] of [['profile-uk.json', true], ['profile-uk.json', false], ['profile-india.json', true], ['profile-india.json', false]]) {
    const profile = JSON.parse(read(pf));
    profile.needFunding = fund;
    const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [page], profile });
    out.push(iso(FC.analyse(project).items[0].bindingMs));
  }
  return out;
}

const WANT = {
  //                                            UK+F                UK-F                IN+F                IN-F
  'pages/amberley-cross-ma-heritage-management.txt': ['2027-01-15T17:00', '2027-07-31T16:00', '2027-01-15T17:00', '2027-03-31T16:00'],
  'pages/glenmoray-msc-coastal-engineering.txt': ['2027-01-08T12:00', '2027-06-30T11:00', '2027-01-08T12:00', '2027-02-26T12:00'],
  'pages/kestrel-ford-msc-marine-robotics.html': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
  'pages/larchmont-mph-public-health.txt': ['2027-03-16T03:59', '2027-03-16T03:59', '2027-03-16T03:59', '2027-03-16T03:59'],
  'pages/penhallow-msc-ocean-engineering.html': ['2027-07-31T22:59', '2027-07-31T22:59', '2027-03-31T22:59', '2027-03-31T22:59'],
  'pages/saint-vale-msc-data-science.md': ['2027-01-15T12:00', '2027-03-31T11:00', '2027-01-15T12:00', '2027-03-31T11:00'],
  'pages/tanjong-merah-msc-urban-mobility.html': ['2027-01-15T09:00', '2027-03-31T15:59', '2027-01-15T09:00', '2027-03-31T15:59'],
  'pages/tromsdal-msc-arctic-shipping.txt': ['2027-01-15T22:59', '2027-01-15T22:59', '2027-01-15T22:59', '2027-01-15T22:59'],
  'variants/kestrel-ford-interviews-only.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
  'variants/penhallow-with-modules-table.html': ['2027-06-30T22:59', '2027-06-30T22:59', '2027-06-30T22:59', '2027-06-30T22:59'],
  'variants/riverholme-closing-date-late.txt': ['2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00'],
  'variants/riverholme-late-not-considered.txt': ['2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00', '2027-04-30T16:00'],
  'variants/saint-vale-start-wording.md': ['2027-01-15T12:00', '2027-03-31T11:00', '2027-01-15T12:00', '2027-03-31T11:00'],
  'variants/westmere-msc-hydrology.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
};

for (const file of Object.keys(WANT)) {
  test('hand-worked deadlines: ' + file, () => {
    assert.deepEqual(binds(file), WANT[file]);
  });
}

test('the rules that were too eager stay in their lane', () => {
  const r = (f) => FC.readProgramme({ name: path.basename(f), text: read(f) }, { y: 2026, m: 12, d: 2 }, { userZone: 'Asia/Kolkata' });
  const glen = FC.cleanText(read('pages/glenmoray-msc-coastal-engineering.txt'));
  assert.ok(glen.split('\n').length > 10, 'a list without bullets is not joined up like PDF text');
  const kes = r('pages/kestrel-ford-msc-marine-robotics.html');
  assert.ok(kes.dates.filter((d) => /2027-03-0[37]/.test(d.date)).every((d) => d.category === 'interview'));
  assert.ok(kes.dates.filter((d) => /2027-04-(01|30)/.test(d.date)).every((d) => d.category === 'decision'));
  const pen = r('pages/penhallow-msc-ocean-engineering.html');
  assert.equal(pen.title, 'MSc Ocean Engineering');
  assert.equal(pen.otherProgrammes, undefined, 'one programme by fee status is not two programmes');
  const mods = r('variants/penhallow-with-modules-table.html');
  assert.equal(mods.title, 'MSc Ocean Engineering');
  assert.ok(!mods.dates.some((d) => d.include && d.date === '2028-05-14'), 'an assessment date is not an application date');
  assert.deepEqual(FC.findDates('sessions run every second Tuesday in March 2027'), []);
  const tan = r('pages/tanjong-merah-msc-urban-mobility.html');
  assert.equal(tan.zone, 'Asia/Singapore');
  assert.ok(!tan.dates.some((d) => d.include && d.date === '2026-12-09'), 'an information session is not a deadline');
  assert.equal(r('pages/tromsdal-msc-arctic-shipping.txt').country, 'Norway');
  const sv = r('pages/saint-vale-msc-data-science.md');
  assert.ok(!sv.warnings.some((w) => /More than one intake/.test(w)), 'Autumn 2027 entry and September 2027 entry are one intake');
  assert.equal(sv.dates.find((d) => d.date === '2027-01-15').audience, 'all', '"open to all applicants" is not international-only');
});

test('their time is the binding date\'s own zone, and a leftover "Saint Vale" is still caught', () => {
  const fourth = path.join(__dirname, 'fixtures', 'fourth-applicant');
  const page = { name: 'w.html', text: fs.readFileSync(path.join(fourth, 'pages', 'weserbergland-msc-renewable-energy.html'), 'utf8') };
  const profile = JSON.parse(fs.readFileSync(path.join(fourth, 'profile-india.json'), 'utf8'));
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [page], profile });
  const a = FC.analyse(project);
  assert.equal(a.items[0].bindingZone, 'AoE');
  assert.match(FC.trackerCSV(project, a), /23:59 AoE/);
  const progs = ['pages/saint-vale-msc-data-science.md', 'pages/glenmoray-msc-coastal-engineering.txt'].map((f) => FC.readProgramme({ name: path.basename(f), text: read(f) }, { y: 2026, m: 12, d: 2 }, {}));
  const glen = progs.find((p) => /Glenmoray/.test(p.institution));
  const c = FC.checkDraft(read('drafts/glenmoray-personal-statement.txt'), glen, progs);
  assert.deepEqual(c.leftovers.map((l) => l.name), ['Saint Vale']);
});
