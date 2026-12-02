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
    pages: [{ name: 'page-pasted-from-browser.txt', text: read('data', 'messy', 'page-pasted-from-browser.txt') }].concat(s.pages.slice(0, 4)),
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
    items: a.items.map((it) => ({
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
  };
}

const CASES = { sample: sampleInputs, messy: messyInputs };
if (require.main === module) {
  const which = process.argv[2];
  const out = {};
  for (const k of Object.keys(CASES)) if (!which || which === k) out[k] = dump(CASES[k]());
  process.stdout.write(JSON.stringify(out, null, 1));
}
module.exports = { dump, CASES, messyInputs };
