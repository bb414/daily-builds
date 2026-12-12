'use strict';
/*
  Prints a JSON digest of what the browser app's model makes of some files, so
  tests/test_parity.py can check that the Python companion gives identical
  results. The model is loaded from app/index.html by tests/helpers.js, the same
  way the JavaScript tests load it.

  Run:  node tests/parity_dump.js              the bundled sample, then the messy CSV alone
        node tests/parity_dump.js cases.json   the cases in that file

  A cases file is {"cases": [case, ...]}. Each case is one of
    {"name", "setup": {...} or null, "files": [{"name", "text"}, ...], "raw": true?}
    {"name", "load": "<saved check JSON>", "add": [{"name", "text"}, ...]?}
  Ids are made from the clock and random numbers, so the digest leaves them out
  (and swaps them for J0, S0, H0 placeholders in the saved JSON).
*/
const fs = require('fs');
const path = require('path');
const { load, sampleFiles, ROOT } = require('./helpers');
const { M } = load();

function defaultCases() {
  const s = sampleFiles();
  const messy = 'northgate-payslips-by-hand.csv';
  return [
    { name: 'sample', setup: s.setup, files: s.files, raw: true },
    { name: 'messy', setup: null, files: [{ name: messy, text: fs.readFileSync(path.join(ROOT, 'samples', 'messy', messy), 'utf8') }] }
  ];
}

function cmp(a, b) { a = a == null ? '' : a; b = b == null ? '' : b; return a < b ? -1 : a > b ? 1 : 0; }
function pick(o, keys) { const out = {}; keys.forEach(function (k) { out[k] = o[k] === undefined ? null : o[k]; }); return out; }
function noIds(o, drop) { const out = {}; Object.keys(o).forEach(function (k) { if (drop.indexOf(k) < 0) out[k] = o[k]; }); return out; }

function savedWithPlaceholders(project) {
  let text = M.saveProject(project);
  const swaps = [];
  project.jobs.forEach(function (j, i) { swaps.push([j.id, 'J' + i]); });
  project.payslips.forEach(function (s, i) { swaps.push([s.id, 'S' + i]); });
  project.shifts.forEach(function (s, i) { swaps.push([s.id, 'H' + i]); });
  swaps.sort(function (a, b) { return b[0].length - a[0].length; });
  swaps.forEach(function (sw) { text = text.split(JSON.stringify(sw[0])).join(JSON.stringify(sw[1])); });
  return text;
}

function digest(c) {
  let project, reports = [];
  if (c.load != null) {
    const lp = M.loadProject(c.load);
    if (lp.error) return { name: c.name, error: lp.error };
    project = lp.project;
    (c.add || []).forEach(function (f) { reports.push(M.importFile(project, f, { asOf: project.settings.asOf })); });
  } else {
    const built = M.buildProject(c.setup || null, c.files || []);
    project = built.project; reports = built.reports;
  }
  const an = M.analyse(project);
  const jobName = function (id) { const j = M.jobById(project, id); return j ? j.name : null; };
  const slips = project.payslips.slice().sort(function (a, b) { return cmp(jobName(a.jobId), jobName(b.jobId)) || cmp(a.payDate, b.payDate); });
  const shifts = project.shifts.slice().sort(function (a, b) { return cmp(jobName(a.jobId), jobName(b.jobId)) || cmp(a.date, b.date) || (a.start || 0) - (b.start || 0); });
  const out = {
    name: c.name,
    reports: reports.map(function (r) {
      return { name: r.name, kind: r.kind, added: r.added, duplicates: r.duplicates, problems: r.problems, warnings: r.warnings || [],
        skipped: r.skipped === undefined ? null : r.skipped, unassigned: r.unassigned === undefined ? null : r.unassigned,
        jobs: (r.jobs || []).map(function (j) { return j.name; }) };
    }),
    person: project.person,
    jobs: project.jobs.map(function (j) { return noIds(j, ['id']); }),
    payslips: slips.map(function (s) {
      const chk = an.slips[s.id];
      return { job: jobName(s.jobId), slip: noIds(s, ['id', 'jobId']),
        check: chk ? Object.assign(pick(chk, ['overall', 'yearKey', 'period', 'freq', 'age', 'nmw', 'gross', 'taxable', 'code']), { notes: chk.notes || [], lines: chk.lines }) : null };
    }),
    shifts: shifts.map(function (s) { return Object.assign({ job: jobName(s.jobId) }, noIds(s, ['id', 'jobId'])); }),
    hours: an.jobs.map(function (jr) {
      return { job: jr.job.name, totals: jr.hours.totals, holiday: jr.hours.holiday,
        notYetPaid: jr.hours.notYetPaid.map(function (s) { return s.date; }), outside: jr.hours.outside.map(function (s) { return s.date; }),
        rows: jr.hours.rows.map(function (r) { return Object.assign(noIds(r, ['slipId', 'shifts']), { shiftCount: r.shifts.length }); }) };
    }),
    years: Object.keys(an.years).map(function (yk) {
      const y = an.years[yk];
      return Object.assign(pick(y, ['yearKey', 'label', 'region', 'asOf', 'totals', 'other', 'allowance', 'liabilityNow', 'liabilityYear', 'overNow', 'overYear']), {
        findings: y.findings.map(function (f) { return pick(f, ['kind', 'verdict', 'text']); }),
        split: y.split ? y.split.map(function (s) { return pick(s, ['name', 'allowance', 'code', 'projTaxable']); }) : null,
        jobs: y.jobs.map(function (j) {
          return { name: j.job.name, slips: j.slips, last: j.last.payDate, totals: j.totals, code: j.code.canonical === undefined ? null : j.code.canonical,
            perPeriod: j.perPeriod, avg: j.avg, future: j.future, nextPay: j.nextPay, projTaxable: j.projTaxable, projTax: j.projTax, notes: j.notes };
        })
      });
    }),
    asOf: an.asOf, currentYear: an.currentYear, counts: an.counts, headline: an.headline, unassignedShifts: an.unassignedShifts,
    actions: an.actions.map(function (a) {
      return { who: a.who, title: a.title, owed: a.owed, priority: a.priority, job: a.jobId ? jobName(a.jobId) : null,
        items: a.items.map(function (it) { return pick(it, ['kind', 'text', 'amount', 'chosen', 'optional', 'short', 'evidence']); }), message: a.message, short: a.short || null };
    }),
    eml: an.actions.filter(function (a) { return a.message; }).map(function (a) { return M.makeEml(a.message, 'payroll@example.invalid'); }),
    ledgerCSV: M.ledgerCSV(project, an),
    checksCSV: M.checksCSV(project, an),
    shiftsCSV: M.shiftsCSV(project),
    next: an.next.map((n) => { const c = Object.assign({}, n); delete c.jobId; return c; }),
    reminders: M.reminders(project, an),
    ics: M.makeICS(M.reminders(project, an)),
    saved: savedWithPlaceholders(project)
  };
  if (c.raw) out.savedRaw = M.saveProject(project);
  return out;
}

const arg = process.argv[2];
const cases = arg ? JSON.parse(fs.readFileSync(arg, 'utf8')).cases : defaultCases();
process.stdout.write(JSON.stringify({ cases: cases.map(digest) }));
