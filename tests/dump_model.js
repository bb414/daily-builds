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

const CASES = { sample: sampleInputs, messy: messyInputs, second: () => secondInputs(true), secondNoFunding: () => secondInputs(false) };
if (require.main === module) {
  const which = process.argv[2];
  const out = {};
  for (const k of Object.keys(CASES)) {
    if (which && which !== k) continue;
    out[k] = dump(CASES[k]());
    if (k === 'second') out[k].drafting = drafting(CASES[k]());
  }
  process.stdout.write(JSON.stringify(out, null, 1));
}
module.exports = { dump, CASES, messyInputs, secondInputs };
