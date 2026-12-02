// Prints the model's outputs for fixed inputs as JSON, so the Python companion
// can be checked against it line by line (see companion/tests/test_agreement.py).
//   node tests/dump_model.js            -> all cases
//   node tests/dump_model.js sample     -> one case
const fs = require('fs');
const path = require('path');
const FC = require('../src/model.js');
const { sampleInputs, ROOT } = require('./sample_inputs.js');

function messyInputs() {
  const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), 'utf8');
  const s = sampleInputs();
  return {
    asOf: '2026-12-20T18:30',
    pages: [{ name: 'page-pasted-from-browser.txt', text: read('data', 'messy', 'page-pasted-from-browser.txt') }, { name: 'eastreach-saved-as-single-file.mhtml', text: read('data', 'messy', 'eastreach-saved-as-single-file.mhtml') }].concat(s.pages.slice(0, 4)),
    tracker: read('data', 'messy', 'tracker-excel-semicolons.csv'),
    referees: 'Dr Jane Example - dissertation supervisor - jane@example.ac.uk\nSam Boss; line manager at my internship; America/New_York\nProf. Lee Wong, module convenor',
    profile: { name: 'Alex Test', timeZone: 'America/New_York', homeCountry: 'United Kingdom', needFunding: false, aim: 'earliest', rollingDays: 14,
      degree: { classification: '', percent: 64, gpa: '', predicted: false, englishTaught: false, country: 'India' },
      english: { test: 'IELTS', overall: 6.5, components: { listening: 7, reading: 6.5, writing: 6, speaking: 6.5 }, date: '2025-11-01' }, tests: { gre: true }, busy: [] },
    drafts: [{ name: 'eastreach.md', text: s.drafts[0].text.replace(/Aldermoor/g, 'Eastreach'), programmes: ['eastreach', 'rhinemark'] }],
    done: ['lowmont:referees'],
  };
}

function round(x) { return x == null ? x : Math.round(x * 1000) / 1000; }
function dump(inputs) {
  const { project, report } = FC.buildProject(inputs);
  const a = FC.analyse(project);
  return {
    report,
    programmes: project.programmes,
    referees: project.referees,
    drafts: project.drafts.map((d) => ({ id: d.id, name: d.name, programmeIds: d.programmeIds })),
    offers: FC.compareOffers(a).map((o) => ({ programmeId: o.programmeId, arrival: o.arrival })),
    chaseMails: a.items.filter((it) => it.arrival).map((it) => FC.decisionChaseEmail(it.p, it.arrival, project.profile)),
    items: a.items.map((it) => ({
      arrival: it.arrival,
      id: it.p.id, bindingMs: it.bindingMs, kind: it.deadline.kind, short: it.deadline.short, reason: it.deadline.reason, audience: it.deadline.audience,
      alternatives: it.deadline.alternatives.map((x) => x.ms), fundingSeparate: it.deadline.fundingSeparate.map((x) => x.ms),
      checks: it.checks.map((c) => ({ key: c.key, level: c.level, text: c.text })), refIds: it.refIds, refShort: it.refShort, refDueMs: it.refDueMs,
      tasks: it.tasks.map((t) => ({ id: t.id, day: t.day, title: t.title, detail: t.detail, done: t.done, overdue: t.overdue })),
      drafts: it.drafts.map((d) => { const c = d.check; return { words: c.words, chars: c.chars, charsNoSpaces: c.charsNoSpaces, limitState: c.limitState, over: round(c.over), measure: round(c.measure), leftovers: c.leftovers, placeholders: c.placeholders, mentionsOwn: c.mentionsOwn, topics: c.topics, missingTopics: c.missingTopics }; }),
    })),
    summary: a.summary,
    weeks: a.weeks,
    refPlans: a.referees.map((r) => ({ id: r.referee.id, load: r.load, late: r.late, entries: r.entries })),
    letters: FC.refereeLetters(a, project.profile),
    statements: a.statements,
    documents: a.documents.map((r) => ({ key: r.key, needed: r.needed, have: r.have, cells: Object.keys(r.cells).sort() })),
    ics: FC.toICS(project, a).text,
    trackerCSV: FC.trackerCSV(project, a),
    tasksCSV: FC.tasksCSV(project, a),
    documentsCSV: FC.documentsCSV(project, a),
    digest: FC.weekDigest(project, a, 7),
    markdown: FC.packMarkdown(project, a),
    eml: FC.toEML({ name: 'Hana Nováková', email: 'h@example.com' }, 'Reference request', 'Dear Hana,\nThanks'),
    extras: extras(),
  };
}

// Functions added in the refinement loops, run on fixed inputs.
function extras() {
  const read = (...p) => fs.readFileSync(path.join(ROOT, ...p), 'utf8');
  const asOf = { y: 2026, m: 12, d: 2 };
  const before = FC.readProgramme({ name: 'aldermoor-msc-ai-for-business.html', text: read('data', 'sample', 'pages', 'aldermoor-msc-ai-for-business.html') }, asOf, { userZone: 'Europe/London' });
  const after = FC.readProgramme({ name: 'aldermoor-msc-ai-for-business-resaved.html', text: read('data', 'messy', 'aldermoor-msc-ai-for-business-resaved.html') }, asOf, { userZone: 'Europe/London' });
  before.status = 'drafting';
  return {
    busy: FC.busyFromICS(read('data', 'sample', 'exam-timetable.ics')),
    busyUtc: FC.busyFromICS('BEGIN:VCALENDAR\nBEGIN:VEVENT\nDTSTART:20270114T233000Z\nDTEND:20270115T013000Z\nSUMMARY:Online exam\nEND:VEVENT\nEND:VCALENDAR', 'Asia/Singapore'),
    docx: FC.docxXmlToText('<w:p><w:r><w:t>Dear</w:t></w:r><w:r><w:t xml:space="preserve"> committee,</w:t></w:r></w:p><w:p><w:r><w:t>A&amp;B</w:t><w:tab/><w:t>c</w:t><w:br/><w:t>d</w:t></w:r></w:p>'),
    utf8: FC.utf8Decode([0x43, 0x61, 0x66, 0xc3, 0xa9, 0xff, 0xe2, 0x82, 0x41, 0xf0, 0x9f, 0x8e, 0x93]),
    same: [FC.sameProgramme(before, after), FC.sameProgramme(before, before)],
    compare: FC.comparePrograms(before, after),
    reread: FC.applyReread(before, after, '2026-12-20'),
    tailor: (() => { const { project } = FC.buildProject(sampleInputs()); return project.programmes.map((p) => FC.tailorPlan(project.drafts[0].text, p, project.programmes)); })(),
    paragraphs: [FC.paragraphsOf('one\ntwo'), FC.paragraphsOf('one\n\ntwo\nmore'), FC.paragraphsOf('  ')],
  };
}

// The second applicant in tests/fixtures/second-applicant (as tests/second-applicant.test.js builds it).
const SECOND = path.join(__dirname, 'fixtures', 'second-applicant');
const readSecond = (...p) => fs.readFileSync(path.join(SECOND, ...p), 'utf8');
function secondInputs(needFunding) {
  const profile = JSON.parse(readSecond('profile.json'));
  profile.needFunding = needFunding;
  const pages = fs.readdirSync(path.join(SECOND, 'pages')).sort().map((f) => ({ name: f, text: readSecond('pages', f) }));
  return { asOf: '2026-12-02T09:00', pages, tracker: readSecond('applications.csv'), referees: readSecond('referees.csv'), profile };
}

// the smallest zip reader that will do: stored or deflated entries with sizes in the local header
function unzipEntry(buf, wanted) {
  const zlib = require('zlib');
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

// Linking drafts to programmes and planning cuts that keep greetings, titles and sign-offs.
const SUBJECTS = ['Master of Science in Environmental Economics', 'Master of Data Science', 'MSc Behavioural Science', 'MPhil in Development Studies (full time)', 'MSc',
  "Master's in Public Policy", 'MA (Hons) History of Art', 'M.Sc. Physics', 'PGCert. Teaching and Learning', 'Master of Business Administration (MBA)', 'MSc in  Applied\nStatistics', '', null,
  'Master of Public Health', 'Master of Science', 'Masters in Law and Finance', 'M.A. English Literature', 'MSc.Finance', 'Master of Arts in Arts', 'MEd Education Leadership', 'Masters'];
// Tables: a two-column list of facts, a table with a header row, a blank line inside a table, and rounds with their dates.
const TABLES = [
  '# MSc Test Studies\nKelda University, Leeds, United Kingdom\n\n| References | Two academic references |\n| Deadline | 15 January 2027 |\n| Decision | by 1 March 2027 |\n',
  'MSc Example Studies\nExample University, United Kingdom\n\n| Requirement | Detail |\n|---|---|\n| Degree | Upper second-class honours (2:1) |\n| English | IELTS 6.5 overall with 6.0 in each part |\n' +
    '| References | Two academic references |\n| Statement | Personal statement of up to 800 words |\n| Deadline | 15 January 2027 |',
  'MSc Gap Studies\nGap University, United Kingdom\n\nRound | Closes | Offers released\nPriority | 8 January 2027 | 5 February 2027\n\nMain | 31 March 2027 | 30 April 2027\nApply online.\nFunding | Scholarship deadline\nAward | 15 December 2026',
  'MSc Rounds\nRound University, Canada\n\n| Round | Closes |\n| Priority | 8 January 2027 |\n| Decision | 5 March 2027 |\n| Interview | 20 February 2027 |\n| Start | 6 September 2027 |',
];
const LETTER = 'Dear Admissions Committee,\n\nPersonal statement: MSc Applied AI\n\nI want to build tools that help small charities.\n\nAt Aldermoor I led a data project for a food bank.\n\n' +
  'My career goal is to lead an analytics team.\n\nThank you for considering my application.\n\nYours faithfully,\n\nAlex Morrow';
function drafting(inputs) {
  const progs = FC.buildProject(inputs).project.programmes;
  const soi = readSecond('drafts', 'coldwater-statement-of-intent.txt');
  const docx = FC.docxXmlToText(unzipEntry(fs.readFileSync(path.join(SECOND, 'drafts', 'tavistrand-personal-statement.docx')), 'word/document.xml'));
  const sample = FC.buildProject(sampleInputs()).project.programmes;
  return {
    subjects: SUBJECTS.map((t) => FC.subjectOf(t)).concat(progs.map((p) => FC.subjectOf(p.title))),
    guesses: [['coldwater-statement-of-intent.txt', soi], ['my statement.txt', soi], ['tavistrand-personal-statement.docx', docx], ['draft.docx', docx],
      ['notes.txt', 'Nothing about any of them.'], ['', ''], ['PENNOCK final.md', ''], ['statement.txt', 'Environmental Economics, environmental economics and Data Science.']].map(([n, t]) => FC.guessDraftProgrammes(n, t, progs)),
    tailor: progs.map((p) => [FC.tailorPlan(soi, p, progs), FC.tailorPlan(docx, p, progs)]),
    tables: TABLES.map((text) => FC.readProgramme({ name: 'table.md', text }, { y: 2026, m: 12, d: 2 }, { userZone: 'Europe/London' })),
    frames: [FC.tailorPlan(LETTER, sample[0], sample), FC.tailorPlan('Title only\n\nAnother short line', sample[0], sample), FC.tailorPlan('To whom it may concern,\n\nOne real sentence here.', sample[1], sample),
      FC.tailorPlan('Kind regards, and thanks again for all your help with the application this year.\n\nBody text ends here.\n\nBest\n\nA. Morrow', sample[2], sample)],
  };
}

// The third applicant in tests/fixtures/third-applicant (as tests/third-applicant.test.js builds it), and its variant page alone.
const THIRD = path.join(__dirname, 'fixtures', 'third-applicant');
const readThird = (...p) => fs.readFileSync(path.join(THIRD, ...p), 'utf8');
function thirdProfile(needFunding) {
  const profile = JSON.parse(readThird('profile.json'));
  if (needFunding != null) profile.needFunding = needFunding;
  return profile;
}
function thirdInputs(needFunding) {
  const pages = fs.readdirSync(path.join(THIRD, 'pages')).sort().map((f) => ({ name: f, text: readThird('pages', f) }));
  return { asOf: '2026-12-02T09:00', pages, tracker: readThird('tracker.csv'), referees: readThird('referees.csv'), profile: thirdProfile(needFunding) };
}
function thirdVariantInputs(needFunding) {
  return { asOf: '2026-12-02T09:00', pages: [{ name: 'brindlewood-priority-dec15.html', text: readThird('variants', 'brindlewood-priority-dec15.html') }], profile: thirdProfile(needFunding) };
}

// Loop 8 readings on small inputs: midnight, IST, lower-case US zones, spaced pages, label numbers, definition lists,
// tracker time zones, and short pages for closures, late windows, FAQ answers, studentships, intakes and day-first dates.
const LOOP8_PAGES = [
  'MSc Test Finance\nTest University, Galway, Ireland\nApplications close 15 March 2027 at 17:00 IST.\nFAQ\nQ: How many references do I need?\nA: Two.\nHow do I apply?\n' +
    'Late applications may be considered until 30 June 2027 if places remain.',
  'Master of Public Policy\nTest College, Ohio\nThe office is closed for the holiday on November 26, 2026.\nApplications are due February 1, 2027 at 11:59 pm central time.\n' +
    'The final closing date for all applicants is March 1, 2027.\nStatement of purpose: two pages, double-spaced. Describe the problem you want to work on.',
  'MSc Policy\nWelcome to Test University home\nOpen evening: 20 November 2026, 6pm GMT.\nApply for the MSc by 12 February 2027 and complete the studentship form by 26 February 2027.\n' +
    'Studentship: a stipend of \u00a319,000 a year plus tuition fees \u00a311,750 (home), \u00a324,900 (international).\nApplicants with degrees from the UK, Ireland, the USA or Canada are welcome.',
  'Master of Environmental Management\nTest University, New Zealand\nDomestic applicants may apply until 31 January 2027 for Trimester 1 and 15 June 2027 for Trimester 2.\n' +
    'International applicants: 1 November 2026 for Trimester 1 and 1 May 2027 for Trimester 2.\nThe programme starts 22 February 2027.',
  'MSc Dates\nDay University, Netherlands\nDeadline: 15-01-2027 23:59 CET.\nScholarship deadline: 03-04-2027.\nReferences: two letters.\nUpload the letters yourself with your application.',
  '<h1>MSc Lists</h1><p>List University, Utrecht, Netherlands</p><dl><dt>Application deadline (non-EU/EEA students):</dt><dd>15 January 2027</dd><dt>EU/EEA students</dt><dd>1 May 2027</dd></dl>',
  // tuition audiences written after the amount, and audience headings (the last test in tests/third-applicant.test.js)
  'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition fees 2027/28: \u00a313,950 for home students, \u00a329,400 for international students.',
  'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition fees: GBP 13,950 (home), GBP 29,400 (overseas).',
  'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition 2027/28: Home \u00a311,750; International \u00a324,900.',
  'MSc Fee Test\nFee University, Leeds, United Kingdom\nTuition: \u00a39,000 per year (home) and \u00a321,000 per annum for overseas students; scholarships of \u00a35,000 for EU students.',
  'MSc Test\nTest University home\nApplication deadline: 15 January 2027.',
  'MSc Test\nTest University, Leeds, UK\n\nInternational applicants\nApply by 15 January 2027.\n\nHome applicants\nApply by 30 June 2027.',
  'MSc Test\nTest University, Leeds, UK\n\nKey dates for overseas students\nApply by 15 January 2027 or 1 March 2027.',
];
const ZONE_CSV = 'University,Programme,Deadline,Time,Time zone\n' + ['A Uni,MSc A,15/01/2027,17:00,US Central', 'B Uni,MSc B,15/01/2027,17:00,Asia/Tokyo', 'C Uni,MSc C,15/01/2027,17:00,Singapore',
  'D Uni,MSc D,15/01/2027,17:00,NZ time', 'E Uni,MSc E,15/01/2027,17:00,Pacific time', 'F Uni,MSc F,15/01/2027,17:00,Irish time', 'G Uni,MSc G,15/01/2027,17:00,Eastern',
  'H Uni,MSc H,15/01/2027,17:00,Mars time', 'I Uni,MSc I,15/01/2027,17:00,(CET)', 'J Uni,MSc J,15/01/2027,17:00,los angeles', 'K Uni,MSc K,15/01/2027,17:00,Central Standard Time', 'L Uni,MSc L,1/2/27,,'].join('\n');
function loop8() {
  const asOf = { y: 2026, m: 12, d: 2 };
  return {
    times: ['12:00 midnight CET', '12 noon', '12:00 noon', '12 a.m. midnight', 'midnight', '12.00 midnight', 'by 12 midnight on 3 May'].map((t) => FC.findTime(t)),
    zones: ['17:00 IST', '5pm IST (Irish time)', 'IST', 'Indian Standard Time', 'central time', 'Eastern time', 'pacific standard time', 'mountain time', 'Central European Time'].map((t) => [FC.findZone(t), FC.findZone(t, { irish: true })]),
    limits: ['two pages, double-spaced', '(2 pages, 1.5-spaced)', '3 pages single spaced', 'up to 500 words (max)', '1,000 words, double-spaced)', 'four sides (double spaced'].map((t) => FC.findLimits(t).map((l) => [l, FC.wordsEquivalent(l)])),
    dates: ['Trimester 1 and 15 June 2027', 'Round 2 - 9 March 2027', '1-15 April 2027', 'Intake 3 and 4 May 2027', 'Year 2 and 20 June', 'term 1 - 6 January 2027'].map((t) => FC.findDates(t)),
    html: FC.htmlToText('<dl><dt>Deadline:</dt><dd>15 January 2027</dd><dt>Fee</dt> <dd class="x">EUR 100</dd></dl>'),
    tracker: FC.importTracker(ZONE_CSV, asOf, 'Europe/London'),
    pages: LOOP8_PAGES.map((text, i) => FC.readProgramme({ name: 'loop8-' + i + (text.charAt(0) === '<' ? '.html' : '.txt'), text }, asOf, { userZone: 'Europe/London' })),
  };
}

// The fourth applicant in tests/fixtures/fourth-applicant: six pages for an applicant in India and one in Germany,
// the Dutch page from the third applicant for the German one, and a page with no zone that follows yours.
const FOURTH = path.join(__dirname, 'fixtures', 'fourth-applicant');
const readFourth = (...p) => fs.readFileSync(path.join(FOURTH, ...p), 'utf8');
function fourthInputs(profileFile, needFunding) {
  const profile = JSON.parse(readFourth(profileFile));
  profile.needFunding = needFunding;
  const pages = fs.readdirSync(path.join(FOURTH, 'pages')).sort().map((f) => ({ name: f, text: readFourth('pages', f) }));
  return { asOf: '2026-12-02T09:00', pages, referees: readFourth('referees.csv'), profile };
}
function dutchForGermany(needFunding) {
  const profile = JSON.parse(readFourth('profile-germany.json'));
  profile.needFunding = needFunding;
  return { asOf: '2026-12-02T09:00', pages: [{ name: 'zuiderhaven-msc-urban-water.html', text: readThird('pages', 'zuiderhaven-msc-urban-water.html') }], profile };
}
function loop9() {
  const profile = JSON.parse(readFourth('profile-india.json'));
  profile.timeZone = 'Europe/London';
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [{ name: 'a.txt', text: readFourth('variants', 'ardencairn-msc-data-journalism.txt') }], profile });
  const view = (a) => a.items.map((it) => ({ bindingMs: it.bindingMs, kind: it.deadline.kind, reason: it.deadline.reason, tasks: it.tasks.map((t) => [t.day, t.title]) }));
  const london = view(FC.analyse(project));
  const londonPlan = JSON.parse(JSON.stringify(project.programmes));
  project.profile.timeZone = 'Asia/Kolkata';
  const kolkata = view(FC.analyse(project));
  return {
    follow: { london, londonPlan, kolkata, kolkataPlan: project.programmes },
    clean: ['A very long line of prospectus text that runs on past the margin and\ncontinues here. Another long line that also runs on without stopping at\nthe end of it. ' +
      'A third long line that keeps going and going without any\nfull stop. And a fourth long line of text that wraps onto the next one\nhere. Then an equiv-\nalent word.',
      'Postgraduate virtual open evening: Wednesday 20 January 2027 at six. Book\nMSc Marine Policy', 'due 8 January (UTC\u22125)',
      'Line one of a long prospectus page that keeps running on and on and\n12\nthen continues after a page number without stopping at all and\n- a bullet that stays\n' +
      'and another long line that also runs on without stopping here and\nthere | a table row\nfinal long line of this page with no stop at its end at all, really\nend.'].map((t) => FC.cleanText(t)),
    dates: ['the first Friday in February 2027', 'the last Monday of May 2027', 'the second Tuesday in March 2027', 'the 4th Sunday of December', 'by the last Friday in January',
      'Round 2: 16 January 2027 - 31 March 2027'].map((t) => FC.findDates(t)),
    zones: ['5 p.m. Eastern', '(Eastern time)', '5 p.m. Central European Time', '5pm Central', '11:59 p.m. Pacific', 'p.m. Central Europe'].map((t) => FC.findZone(t)),
    segs: FC.segment('Fees 2027/28\nHome students pay more\n15 January 2027\nKey dates 2026-27\nApplication deadline'),
  };
}

// The over-eager pages (tests/fixtures/over-eager): every page and variant in one plan, for a UK
// applicant and one in India, with and without funding; loop10() adds each page on its own.
const OVER = path.join(__dirname, 'fixtures', 'over-eager');
const readOver = (...p) => fs.readFileSync(path.join(OVER, ...p), 'utf8');
const OVER_FILES = ['pages', 'variants'].flatMap((d) => fs.readdirSync(path.join(OVER, d)).sort().map((f) => d + '/' + f));
function overEagerInputs(profileFile, needFunding) {
  const profile = JSON.parse(readOver(profileFile));
  profile.needFunding = needFunding;
  return { asOf: '2026-12-02T09:00', pages: OVER_FILES.map((f) => ({ name: path.basename(f), text: readOver(f) })), profile };
}
const LOOP10_PAGES = [
  'MSc Start Test\nStart University, Leeds, United Kingdom\nThe final deadline for September 2027 start: 31 March 2027.\nThe programme starts 20 September 2027.',
  'MSc Event Test\nEvent University, Leeds, United Kingdom\nInformation session: 9 December 2026, 14:00 GMT.\nOpen day 16 January 2027.\nApplications close 28 February 2027.',
  'MSc Window Test\nWindow University, Leeds, United Kingdom\nInterviews: 3 March 2027 - 7 March 2027.\nOffers released 1 April 2027 to 30 April 2027.\nApply by 15 January 2027.',
  'MSc Round Test\nRound University, Singapore\nRound 1: 15 January 2027. Round 2: 31 March 2027.\nRound 2 is open to all applicants, but priority goes to citizens.\nRound 1 is open to Singapore citizens and is the only round with scholarships.',
  'MSc Late Test\nLate University, Leeds, United Kingdom\nClosing date: 30 April 2027. Late applications will not be considered.\nApplications received after 30 April 2027 are late applications.',
];
function loop10() {
  const binds = OVER_FILES.map((f) => [['profile-uk.json', true], ['profile-uk.json', false], ['profile-india.json', true], ['profile-india.json', false]].map(([pf, fund]) => {
    const profile = JSON.parse(readOver(pf));
    profile.needFunding = fund;
    const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [{ name: path.basename(f), text: readOver(f) }], profile });
    const it = FC.analyse(project).items[0];
    return [it.bindingMs, it.bindingZone, it.deadline.kind, it.deadline.multiIntake];
  }));
  const fourth = path.join(__dirname, 'fixtures', 'fourth-applicant');
  const { project } = FC.buildProject({ asOf: '2026-12-02T09:00', pages: [{ name: 'w.html', text: fs.readFileSync(path.join(fourth, 'pages', 'weserbergland-msc-renewable-energy.html'), 'utf8') }],
    profile: JSON.parse(fs.readFileSync(path.join(fourth, 'profile-india.json'), 'utf8')) });
  const a = FC.analyse(project);
  const progs = ['pages/saint-vale-msc-data-science.md', 'pages/glenmoray-msc-coastal-engineering.txt'].map((f) => FC.readProgramme({ name: path.basename(f), text: readOver(f) }, { y: 2026, m: 12, d: 2 }, {}));
  const glen = progs.find((p) => /Glenmoray/.test(p.institution));
  return {
    binds,
    aoe: { bindingZone: a.items[0].bindingZone, headline: a.summary.first, tracker: FC.trackerCSV(project, a), ics: FC.toICS(project, a).text, refs: a.referees.map((r) => r.entries) },
    leftovers: FC.checkDraft(readOver('drafts', 'glenmoray-personal-statement.txt'), glen, progs).leftovers,
    names: progs.map((p) => p.institution),
    clean: FC.cleanText(readOver('pages', 'glenmoray-msc-coastal-engineering.txt')),
    dates: ['sessions run every second Tuesday in March 2027', 'each first Monday of May 2027', 'on the last Friday in June 2027', 'by the last Friday in June 2027'].map((t) => FC.findDates(t)),
    pages: LOOP10_PAGES.map((text, i) => FC.readProgramme({ name: 'loop10-' + i + '.txt', text }, { y: 2026, m: 12, d: 2 }, { userZone: 'Europe/London' })),
  };
}

// The five plain pages (tests/fixtures/plain-pages) in one plan, for a UK applicant and one in India, with and without funding.
const PLAIN = path.join(__dirname, 'fixtures', 'plain-pages');
function plainInputs(profileFile, needFunding) {
  const profile = JSON.parse(fs.readFileSync(path.join(PLAIN, profileFile), 'utf8'));
  profile.needFunding = needFunding;
  const pages = fs.readdirSync(path.join(PLAIN, 'pages')).sort().map((f) => ({ name: f, text: fs.readFileSync(path.join(PLAIN, 'pages', f), 'utf8') }));
  return { asOf: '2026-12-02T09:00', pages, profile };
}

const CASES = { sample: sampleInputs, messy: messyInputs, second: () => secondInputs(true), secondNoFunding: () => secondInputs(false),
  plainUk: () => plainInputs('profile-uk.json', true), plainUkNoFunding: () => plainInputs('profile-uk.json', false),
  plainIndia: () => plainInputs('profile-india.json', true), plainIndiaNoFunding: () => plainInputs('profile-india.json', false),
  overEagerUk: () => overEagerInputs('profile-uk.json', true), overEagerUkNoFunding: () => overEagerInputs('profile-uk.json', false),
  overEagerIndia: () => overEagerInputs('profile-india.json', true), overEagerIndiaNoFunding: () => overEagerInputs('profile-india.json', false),
  fourth: () => fourthInputs('profile-india.json', true), fourthNoFunding: () => fourthInputs('profile-india.json', false),
  fourthGermany: () => fourthInputs('profile-germany.json', true), fourthGermanyNoFunding: () => fourthInputs('profile-germany.json', false),
  dutchForGermany: () => dutchForGermany(false), dutchForGermanyFunding: () => dutchForGermany(true),
  third: () => thirdInputs(true), thirdNoFunding: () => thirdInputs(false), thirdVariant: () => thirdVariantInputs(null), thirdVariantNoFunding: () => thirdVariantInputs(false) };
if (require.main === module) {
  const which = process.argv[2];
  const out = {};
  for (const k of Object.keys(CASES)) {
    if (which && which !== k) continue;
    out[k] = dump(CASES[k]());
    if (k === 'second') out[k].drafting = drafting(CASES[k]());
    if (k === 'third') out[k].loop8 = loop8();
    if (k === 'fourth') out[k].loop9 = loop9();
    if (k === 'overEagerUk') out[k].loop10 = loop10();
  }
  process.stdout.write(JSON.stringify(out, null, 1));
}
module.exports = { dump, CASES, messyInputs, secondInputs, thirdInputs };
