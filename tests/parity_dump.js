// Runs the browser app's own model on the cases it is given and prints what it
// said, so tests/test_parity.py can hold the Python companion to the same answers.
//
//     node tests/parity_dump.js < cases.json > answers.json
//
// The model is taken out of app/index.html, not out of src/, because the built
// page is what people use. Bytes travel both ways as { "$b64": "..." }.
const fs = require('fs');
const path = require('path');

const page = fs.readFileSync(path.join(__dirname, '..', 'app', 'index.html'), 'utf8');
const from = page.indexOf('/* MODEL START */'), to = page.indexOf('/* MODEL END */');
if (from < 0 || to < 0) throw new Error('app/index.html has no MODEL block');
const model = new module.constructor('model');
model.paths = module.paths;
model._compile(page.slice(from, to), 'model.js');
const M = model.exports;

const bytes = (x) => new Uint8Array(Buffer.from(x.$b64, 'base64'));
function unpack(x) {
  if (Array.isArray(x)) return x.map(unpack);
  if (x && typeof x === 'object') {
    if (x.$b64 !== undefined) return bytes(x);
    return Object.fromEntries(Object.entries(x).map(([k, v]) => [k, unpack(v)]));
  }
  return x;
}

// Errors meant for people are part of the answer; anything else is a crash.
function attempt(fn) {
  try { const v = fn(); return v === undefined ? null : v; } catch (e) { return { error: e.user ? e.message : 'crash' }; }
}

// Things the model does but does not hand out by themselves.
const EXTRA = {
  xml: (s) => M.serializeXml(M.parseXml(s)),
  charset: (cs) => M.parseMime(`Content-Type: text/plain; charset=${cs}\nContent-Transfer-Encoding: quoted-printable\n\n=A4=E8=E9 5`).text,
};

// A Word or PowerPoint file as its parts: XML as text, the rest as checksums.
function contents(zipBytes) {
  const out = {};
  for (const e of M.readZip(zipBytes).entries) out[e.name] = /\.(xml|rels)$/i.test(e.name) ? M.fromUtf8(e.data) : M.crc32(e.data);
  return out;
}

const fonts = {
  archivo: M.fontMetrics(fs.readFileSync(path.join(__dirname, '..', 'fonts', 'Archivo-Regular.ttf'))),
  'archivo-bold': M.fontMetrics(fs.readFileSync(path.join(__dirname, '..', 'fonts', 'Archivo-Bold.ttf'))),
  helvetica: M.helveticaMetrics(false),
  'helvetica-bold': M.helveticaMetrics(true),
};
const metricsFor = (font) => fonts[font] || fonts.archivo;

function readTemplate(t, i) {
  const data = t.data && bytes(t.data);
  let tpl;
  if (t.kind === 'pdf') tpl = { kind: 'pdf', name: t.name, boxes: t.boxes || [], form: t.form || [], notes: [] };
  else tpl = { docx: M.readDocxTemplate, pptx: M.readPptxTemplate, email: M.readEmailTemplate }[t.kind](t.name, data);
  return Object.assign(tpl, { id: 't' + (i + 1), label: t.label || M.templateLabel(t.name) });
}

function describeTemplate(t) {
  return { notes: t.notes, warnings: t.warnings, fields: t.fields, hasNext: !!t.hasNext, subject: t.subject, to: t.to, cc: t.cc, bcc: t.bcc, replyTo: t.replyTo, text: t.text, html: t.html };
}

function boxes(run, plan, tpl, entry) {
  const value = M.personValue(run, plan, entry.person, entry.number);
  return tpl.boxes.map((b) => {
    const text = M.boxText(b, value, run.list.columns.map((c) => c.name));
    const metrics = metricsFor(b.font);
    const lay = M.layoutText(text, b, metrics);
    return { text, layout: lay, lines: M.placeLines(lay, b, metrics) };
  });
}

function dumpRun(c) {
  const list = M.loadList(c.list.name, bytes(c.list.data), {});
  const templates = c.templates.map(readTemplate);
  const described = templates.map((t) => describeTemplate(t));
  const settings = Object.assign({}, c.settings);
  if (c.log) settings.skip = M.readLog('log.csv', c.log);
  const run = M.makeRun(list, templates, settings, c.overrides, c.include, c.edits);
  const plan = M.planRun(run);
  const before = JSON.parse(JSON.stringify(plan.proof));
  M.checkPdfFits(run, plan, metricsFor, []);
  const inc = plan.people.filter((e) => e.included);
  const out = { list, templates: described, roles: run.tidy.roles, changes: run.tidy.changes, before, people: run.tidy.people.map((p) => Object.assign({}, p, { original: undefined })), office: {}, combined: {}, notes: {}, eml: [], boxes: [], form: [] };
  out.plan = { mapping: plan.mapping, fields: plan.fields, issues: plan.issues, counts: plan.counts, proof: plan.proof,
    people: plan.people.map((e) => ({ id: e.id, included: e.included, reason: e.reason, number: e.number, issues: e.issues, values: e.values, files: e.files, email: e.email })) };
  for (const t of templates) {
    if (t.kind === 'docx' || t.kind === 'pptx') {
      if (!t.hasNext) for (const e of inc.slice(0, c.most || 5)) {
        const r = M.docxForEntry(run, plan, t, e);
        out.office[`${t.id} ${e.id}`] = contents(r.bytes);
        out.notes[`${t.id} ${e.id}`] = { notes: r.notes, left: M.leftovers(t.kind === 'pptx' ? M.pptxParagraphs(r.bytes) : M.docxParagraphs(r.bytes)) };
      }
      out.combined[t.id] = contents(M.combinedDocx(run, plan, t).bytes);
    } else if (t.kind === 'pdf') for (const e of inc) { out.boxes.push(boxes(run, plan, t, e)); out.form.push(M.formValues(run, plan, t, e)); }
    else for (const e of inc) {
      const msg = M.emailFor(run, plan, e);
      out.eml.push(M.buildEml(msg, []), M.buildEml(msg, (c.attachments || []).map((a) => ({ name: a.name, data: bytes(a.data) })), { draft: false, date: 'Wed, 23 Dec 2026 09:00:00 +0000' }));
    }
  }
  out.log = M.mergeLogCsv(plan, inc.length ? { [inc[0].id]: { files: ['a.pdf', 'b, c.docx'], email: 'x.eml' } } : {});
  out.tidied = M.tidiedListCsv(run, plan);
  out.matched = M.matchFiles(c.files || [], plan, run);
  return out;
}

// A project as the app saves it, with an email that carries only some of the documents.
function saveProject(p) {
  const templates = p.templates.map((t, i) => Object.assign(readTemplate(t, i), { bytes: t.kind === 'email' ? null : bytes(t.data), attach: t.attach || null }));
  const pack = (list) => list.map((f) => ({ name: f.name, bytes: bytes(f.data) }));
  return M.projectJson({ own: pack(p.own), shared: pack(p.shared), listFile: { name: p.list.name, bytes: bytes(p.list.data) }, templates, overrides: p.overrides, settings: p.settings, saved: '2026-12-23T09:00:00.000Z' });
}

const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const answers = {
  calls: cases.calls.map(([fn, ...args]) => attempt(() => (EXTRA[fn] ? EXTRA[fn](...args) : M[fn](...unpack(args))))),
  lists: cases.lists.map((l) => attempt(() => {
    const list = M.loadList(l.name, bytes(l.data), { sheet: l.sheet, headerRow: l.headerRow });
    return Object.assign({ groups: M.groupChoices(list), roles: M.roleColumns(list) }, list);
  })),
  zips: cases.zips.map((z) => attempt(() => { const r = M.readZip(bytes(z)); return { damaged: r.damaged, notes: r.notes, entries: r.entries.map((e) => [e.name, M.crc32(e.data)]) }; })),
  runs: cases.runs.map((c) => attempt(() => dumpRun(c))),
  project: saveProject(cases.project),
};
process.stdout.write(JSON.stringify(answers));
