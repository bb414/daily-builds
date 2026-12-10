/*
 * Runs the app's model on one project and prints a JSON summary, for the
 * agreement test against the Python companion (tests/test_agreement.py).
 *
 *   node tests/js_runner.js MODEL_FILE < {"files": [...], "settings": {...}}
 *
 * MODEL_FILE holds the model text cut from the built app (between the
 * MODEL START and MODEL END markers). A file entry may carry "xlsx" (the
 * workbook as base64) instead of text or rows; it is read with readXlsx and
 * each sheet becomes a file of rows, as the app does.
 */
'use strict';

const fs = require('fs');
const zlib = require('zlib');

function cmpText(a, b) { return a < b ? -1 : a > b ? 1 : 0; }

/* The same summary as summarise() in tests/test_agreement.py. */
function summarise(WM, input, files) {
  const settings = input.settings || {};
  const given = input.agreed || {};
  const r = WM.analyse({ files, settings, agreed: given });
  const v = x => (x === undefined ? null : x);
  const tables = r.tables.map(t => ({
    name: v(t.name), kind: t.kind, date: v(t.date), dateSource: v(t.dateSource), layout: v(t.layout), order: v(t.order),
    dateStyle: v(t.dateStyle),
    decimalComma: v(t.decimalComma), rowsRead: t.rowsRead, notes: t.notes, skipped: t.skipped, missing: v(t.missing),
    mapping: v(t.mapping), auto: v(t.auto), headers: t.headers, preamble: v(t.preamble), deals: t.deals, targets: v(t.targets),
  }));
  if (!r.ok) return { ok: false, warnings: r.warnings, tables, pipelines: v(r.pipelines) };
  const fc = f => (f ? { owners: f.owners, total: f.total } : null);
  const keys = list => list.map(x => (x.p || x).key);
  const review = input.review || {};
  const agreed = {};
  r.B.deals.slice(0, 4).forEach((d, i) => {
    agreed[d.key] = [{ close: '2027-01-15', note: 'Agreed in the review' }, { stage: 'Proposal', amount: 12000 },
      { nextStep: 'Call the buyer, "soon"' }, { note: '' }][i];
  });
  const firstOwner = r.owners[0];
  const messages = {};
  for (const o of r.owners) messages[o] = WM.ownerMessage(r, o, review);
  const h = WM.headline(r);
  return {
    ok: true, tables, warnings: r.warnings,
    A: r.A ? { name: r.A.name, date: r.A.date } : null,
    B: { name: r.B.name, date: r.B.date },
    window: r.window, base: r.base, currencies: r.currencies,
    stages: r.stages.map(s => ({ name: s.name, kind: s.kind, prob: s.prob, order: s.order, key: s.key, probSource: s.probSource,
      count: s.count, openIndex: s.openIndex })),
    bridge: r.cmp.bridge, counts: r.cmp.counts, days: v(r.cmp.days),
    pairs: r.cmp.pairs.map(p => ({ key: p.key, flow: p.flow, delta: p.delta, how: p.how, text: p.text, changes: p.changes }))
      .sort((x, y) => cmpText(x.key, y.key)),
    lists: {
      slips: keys(r.cmp.slips), pulls: keys(r.cmp.pulls), stageMoves: keys(r.cmp.stageMoves), won: keys(r.cmp.won),
      lost: keys(r.cmp.lost), created: keys(r.cmp.created), valueChanges: keys(r.cmp.valueChanges), ownerChanges: keys(r.cmp.ownerChanges),
    },
    dealsB: r.B.deals,
    histB: r.B.deals.map(d => r.hist.get(d)),
    issues: r.issues.map(i => ({ id: i.id, code: i.code, severity: i.severity, text: i.text, question: i.question, owner: i.owner })),
    forecastA: fc(r.forecastA), forecastB: fc(r.forecastB),
    owners: r.owners, targets: r.targets,
    headline: h ? h.text : null,
    headlineParts: h ? { from: h.from, to: h.to, change: h.change, biggestOut: h.biggestOut, biggestIn: h.biggestIn } : null,
    movementsCSV: WM.movementsCSV(r),
    issuesCSV: WM.issuesCSV(r, review),
    forecastCSV: WM.forecastCSV(r),
    dealsCSV: WM.dealsCSV(r.B),
    summaryMarkdown: WM.summaryMarkdown(r, review),
    ownerMessages: messages,
    eml: firstOwner ? WM.emlDraft('', 'Pipeline review ' + r.window.label + ': deals to look at', messages[firstOwner]) : null,
    crmUpdate: WM.crmUpdateCSV(r, agreed),
    crmUpdateGiven: WM.crmUpdateCSV(r, given),
    promises: r.promises.map(it => ({ key: it.key, on: it.on, name: it.name, owner: it.owner, status: it.status, fields: it.fields,
      dealKey: it.deal ? it.deal.key : null, text: WM.promiseText(it, r.base) })),
    weekly: r.weekly,
    merges: r.merges,
    pipelines: r.pipelines,
    followUpsICS: WM.followUpsICS(r, given, '20261210T090000Z'),
    followUpsMade: WM.followUpsICS(r, agreed),
    projectJSON: WM.projectJSON({ files: input.files.filter(f => !f.xlsx), settings, reviewDate: input.reviewDate, agreed: given }),
    helpers: {
      fnv1a: r.B.deals.map(d => WM.fnv1a(d.key)),
      validIso: ['2026-12-07', '2026-02-30', '2026-12-7', ' 2026-12-07', 20261207, null, 'soon'].map(WM.validIso),
      icsFold: r.B.deals.slice(0, 5).map(d => WM.icsFold('SUMMARY:' + d.name + ' £ – \u{1F680} ' + d.name + ' ' + d.account)),
      exportDate: [['2027-01-29', 'iso'], ['2027-01-29', 'dmy'], ['2027-01-29', 'mdy'], ['2027-01-29', null], ['soon', 'dmy'], ['', 'mdy']]
        .map(x => WM.exportDate(x[0], x[1])),
      snapshotDateFromName: ['x 03-04-2026.csv', 'x 03-04-2026.csv|mdy', 'x 13-04-2026.csv|mdy', 'x 04-13-2026.csv', 'x 31.12.2026.csv',
        'x 12_31_2026.csv|dmy', 'x 2026-12-07.csv|mdy', 'x 32-01-2026.csv'].map(n => WM.snapshotDateFromName(n.split('|')[0], n.split('|')[1])),
    },
  };
}

async function main() {
  const modelText = fs.readFileSync(process.argv[2], 'utf8');
  const WM = new Function('module', modelText + '; return WM;')({});
  const input = JSON.parse(fs.readFileSync(0, 'utf8'));
  const files = [];
  for (const f of input.files || []) {
    if (f.xlsx) {
      const sheets = await WM.readXlsx(new Uint8Array(Buffer.from(f.xlsx, 'base64')), b => zlib.inflateRawSync(b));
      sheets.forEach(s => files.push({ name: sheets.length > 1 ? f.name.replace(/\.xlsx?m?$/i, '') + ' (' + s.name + ').xlsx' : f.name, rows: s.rows }));
    } else files.push(f);
  }
  process.stdout.write(JSON.stringify(summarise(WM, input, files)));
}

main().catch(e => { process.stderr.write(String(e && e.stack || e) + '\n'); process.exit(1); });
