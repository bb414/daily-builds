/*
 * Runs the browser model on jobs read from stdin and prints the answers as JSON, so the Python tests can check that
 * the companion gives the same ones. The model comes from app/index.html (between MODEL START and MODEL END) when
 * that file exists, otherwise from src/model.js.
 *
 * Input: {"jobs": [{"op": name, ...arguments}]}. Output: {"results": [...]} in the same order.
 */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const root = path.join(__dirname, '..');
const appPath = path.join(root, 'app', 'index.html');
let source;
if (fs.existsSync(appPath) && !process.env.POV_FROM_SRC) {
  const html = fs.readFileSync(appPath, 'utf8');
  const a = html.indexOf('/* MODEL START */'), b = html.indexOf('/* MODEL END */');
  if (a < 0 || b < 0) throw new Error('No MODEL block in app/index.html');
  source = html.slice(a, b + '/* MODEL END */'.length);
} else {
  source = fs.readFileSync(path.join(root, 'src', 'model.js'), 'utf8');
}
const sandbox = { module: { exports: {} } };
vm.createContext(sandbox);
vm.runInContext(source, sandbox);
const M = sandbox.module.exports;

function plain(x) { return JSON.parse(JSON.stringify(x)); }

function run(job) {
  switch (job.op) {
    case 'readIdeas': return M.readIdeas(job.text, job.name, job.override || null);
    case 'build': {
      // Build a project from files, merges and edits, then analyse it and write every file.
      let p = job.project ? M.readProject(job.project).project : M.newProject();
      const reads = [];
      for (const f of job.files || []) {
        const r = M.readIdeas(f.text, f.name, f.override || null);
        reads.push({ read: r, add: M.addIdeas(p, r, job.date || '2026-11-28') });
      }
      const merges = [];
      for (const pair of job.merges || []) merges.push(M.mergeIdeas(p, pair[0], pair[1]));
      for (const e of job.edits || []) {
        const idea = M.findIdea(p, e.id);
        if (!idea) continue;
        for (const k of Object.keys(e.fields || {})) idea[k] = e.fields[k];
        for (const k of Object.keys(e.set || {})) idea.set[k] = e.set[k];
      }
      if (job.settings) for (const k of Object.keys(job.settings)) p.settings[k] = job.settings[k];
      if (job.round) for (const k of Object.keys(job.round)) p.round[k] = job.round[k];
      const agreed = [];
      for (const ag of job.agree || []) { const a0 = M.analyse(p); agreed.push(M.agreePilot(p, a0, ag.id, ag.date)); }
      if (job.snapshot) M.takeSnapshot(p, M.analyse(p), M.fromIso(job.snapshot));
      for (const ev of job.evidence || []) { const pl = M.findPilot(p, ev.id); if (pl) pl.evidence = ev.evidence; }
      const decided = [];
      for (const d of job.decide || []) decided.push(M.decide(p, d.id, d.verdict, d.date, d.by, d.note));
      const later = [];
      for (const f of job.later || []) later.push(M.addIdeas(p, M.readIdeas(f.text, f.name, null), '2026-11-27'));
      const a = M.analyse(p);
      const changes = M.changesSince(p, a);
      const stamp = M.fromIso(job.stamp || '2026-11-28');
      const charters = a.drafts.concat(p.pilots);
      return plain({
        reads, merges, agreed, decided, later, changes, changesText: M.changesText(changes), analysis: { scored: a.scored, portfolio: a.portfolio, drafts: a.drafts, verdicts: a.verdicts, duplicates: a.duplicates, missing: a.missing },
        files: {
          register: M.registerCsv(p), scored: M.scoredCsv(a), portfolio: M.portfolioCsv(a), decisions: M.decisionsCsv(p),
          charters: M.chartersMarkdown(charters, p.settings.org), ics: M.icsFile(charters, stamp), project: M.projectJson(p, stamp)
        },
        due: M.reviewsDue(p, stamp, 60),
        whatMore: M.whatMore(p, a.scored),
        checks: a.drafts.concat(p.pilots).map((c) => M.charterChecks(c, stamp))
      });
    }
    case 'readProject': { const r = M.readProject(job.text); return plain({ messages: r.messages, json: r.project ? M.projectJson(r.project, null) : null }); }
    case 'parseWhen': return job.values.map((v) => M.parseWhen(v));
    case 'readers': return job.values.map((v) => ({ volume: M.readVolume(v), minutes: M.readMinutes(v), share: M.readShare(v), rate: M.readRate(v), money: M.readMoney(v, false, 10000000), yes: M.yesNo(v), dept: M.normaliseDept(v), where: M.whereCategory(v), duration: M.readDuration(v, 'min'), words: M.keyWords(v) }));
    case 'bootstrap': return M.bootstrapSaving(job.before, job.after, job.level, job.seed);
    case 'search': return M.searchBest(job.items, job.cap, job.budget, job.maxN);
    case 'csv': return { table: M.readTable(job.text), csv: M.toCsv(job.rows || []) };
    case 'judge': return plain(M.judgePilot(job.charter));
    case 'ratings': {
      const p = M.readProject(job.project).project;
      const reads = job.sheets.map((sh) => M.readRatings(sh.text, p, sh.name));
      const all = [];
      reads.forEach((r) => r.ratings.forEach((x) => all.push(x)));
      const summary = M.combineRatings(p, all);
      return plain({ template: M.ratingsTemplate(p), reads, summary, csv: M.ratingsCsv(summary), analysis: M.analyse(p).scored, project: M.projectJson(p, null) });
    }
    case 'templates': return { template: M.templateCsv(), questions: M.formQuestions() };
    default: throw new Error('Unknown op ' + job.op);
  }
}

let input = '';
process.stdin.setEncoding('utf8');
process.stdin.on('data', (d) => { input += d; });
process.stdin.on('end', () => {
  const job = JSON.parse(input);
  const results = job.jobs.map(run);
  process.stdout.write(JSON.stringify({ results }));
});
