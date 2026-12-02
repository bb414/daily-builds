// Five ordinary pages of the kind most applicants save, checked last of all: a UK page with
// home and international dates in one sentence, a US page with a fellowship priority date,
// a Dutch table with EU/EEA and non-EU/EEA columns, an Australian page with two intakes and an
// Irish page in Irish time. Hand-worked bindings (UTC) for a UK applicant and one in India.
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');
const FC = require('../src/model.js');

const DIR = path.join(__dirname, 'fixtures', 'plain-pages');
const read = (f) => fs.readFileSync(path.join(DIR, f), 'utf8');
const iso = (ms) => new Date(ms).toISOString().slice(0, 16);
function run(file, pf, fund) {
  const profile = JSON.parse(read(pf));
  profile.needFunding = fund;
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [{ name: file, text: read('pages/' + file) }], profile });
  return FC.analyse(project).items[0];
}

const WANT = {
  //                                              UK+F                UK-F                IN+F                IN-F
  'thornbury-msc-environmental-policy.txt': ['2027-07-31T22:59', '2027-07-31T22:59', '2027-03-31T22:59', '2027-03-31T22:59'],
  'calloway-ms-environmental-engineering.html': ['2026-12-16T04:59', '2027-02-02T04:59', '2026-12-16T04:59', '2027-02-02T04:59'],
  'zuiderkwartier-msc-water-management.html': ['2027-02-01T22:59', '2027-03-01T22:59', '2027-02-01T22:59', '2027-03-01T22:59'],
  'brindabella-coast-master-environmental-science.txt': ['2027-05-31T13:59', '2027-05-31T13:59', '2027-05-31T13:59', '2027-05-31T13:59'],
  'kilbrannagh-ma-irish-literature.txt': ['2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00', '2027-01-15T17:00'],
};
for (const file of Object.keys(WANT)) {
  test('hand-worked deadlines: ' + file, () => {
    const got = [['profile-uk.json', true], ['profile-uk.json', false], ['profile-india.json', true], ['profile-india.json', false]].map(([pf, f]) => iso(run(file, pf, f).bindingMs));
    assert.deepEqual(got, WANT[file]);
  });
}

test('a table with EU/EEA and non-EU/EEA columns gives each date its audience', () => {
  const p = run('zuiderkwartier-msc-water-management.html', 'profile-uk.json', false).p;
  const dl = p.dates.filter((d) => d.category === 'deadline').map((d) => d.date + ':' + d.audience).sort();
  assert.deepEqual(dl, ['2027-03-01:international', '2027-05-01:home']);
});

test('checks that would send someone to pay for a test or trust a conversion are "check" or explained', () => {
  const uk = run('thornbury-msc-environmental-policy.txt', 'profile-uk.json', false);
  const eng = uk.checks.find((c) => c.key === 'english');
  assert.equal(eng.level, 'meets', 'a home applicant with a UK degree is not told to book IELTS for a UK course');
  const ie = run('kilbrannagh-ma-irish-literature.txt', 'profile-india.json', false);
  const deg = ie.checks.find((c) => c.key === 'degree');
  assert.equal(deg.level, 'check', '68% in India is not simply a 2:1');
  assert.match(deg.text, /India/);
  const uk2 = run('thornbury-msc-environmental-policy.txt', 'profile-uk.json', true);
  assert.doesNotMatch(uk2.deadline.reason, /Later rounds/, 'the international date is not an earlier round for a home applicant');
});
