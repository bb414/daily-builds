// Runs the model inside app/index.html, exactly as it was built, on questions from test_agreement.py.
//   node model_runner.js questions.json answers.json
const cp = require('child_process'), fs = require('fs'), path = require('path');

const ROOT = path.join(__dirname, '..'), at = (p) => path.join(ROOT, p);
const html = fs.readFileSync(at('app/index.html'), 'utf8'), app = { exports: {} };
const source = html.slice(html.indexOf('/* MODEL START */'), html.indexOf('/* MODEL END */'));
new Function('fflate', 'module', source)(require(at('vendor/fflate.js')), app);
const { Ask, Plan, Give, Shrink, Engine } = app.exports;
const ask = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
// The search for a name belongs to the page rather than the model, so it is lifted out of the page's script.
const search = new Function('app', 'Plan', `${html.match(/function searchName\(\) \{[^]*?\n\}/)[0]}\nreturn searchName();`);

function job(q) {                                         // every decision about one job
  const out = Plan.start(q.ask, q.files, q.old), m = q.marks, first = out.sections[0];
  Object.assign(out.fields, q.fields);
  for (const k of Object.keys(m)) out.marks[k] = typeof m[k] === 'object' ? { ...out.marks[k], ...m[k] } : m[k];
  let n = 0;
  for (const s of out.sections) for (const p of s.pages) { const crop = q.crops[n++ % q.crops.length]; if (crop) p.crop = crop; }
  if (q.blank && first) first.pages.unshift({ file: null, index: 0, turn: 0 });
  if (q.swap) out.sections.reverse();
  out.sections.forEach((s, i) => { if (q.plain[i] !== null) s.plain = q.plain[i]; });
  out.split = q.split || out.split; out.size.grey = q.grey;
  const lay = Plan.layout(out), name = Plan.fileName(out.name || q.pattern, out.fields, '2026-12-05', q.title);
  const found = Object.fromEntries(out.sections.map((s, i) => [s.id, [i + 1, i + 1 + (i % 3)]]).slice(q.mislaid)), result = { ...q.result, missing: name.missing, found };
  const start = out.marks.numbers.start, sets = q.result.files.map(({ name: file }, i, all) => ({ name: file, pages: lay.pages.filter((_, k) => k % all.length === i), start: start + i }));
  return {
    job: { ...out, files: undefined }, lay, alone: first ? Plan.layout(out, { section: out.sections[0].id }) : null, name, pieces: Plan.nameParts(q.pattern),
    match: Ask.match(out.items, q.files), starts: q.files.map((f) => (f.pages.length ? Ask.starts(f, out.items) : [])), divide: q.files.map((f) => (f.pages.length && out.items.length ? Ask.divide(f, out.items, true) : null)),
    parts: Plan.parts(lay.pages, q.weights, q.limit), checks: Plan.checks(out, result), index: Give.index(out, sets), note: Give.note(out, result, found),
    labelled: Plan.labelled(out).map((s) => s.id), tags: Object.fromEntries(Plan.tagsOf(out)), search: search({ job: out, yourName: q.typed, finals: sets.map((s) => ({ name: s.name, report: { layout: s.pages } })) }, Plan),
  };
}

// The browser's part, done here by Python (pictures) and pdf.js (words).
const env = {
  async decode(bytes) {
    const script = 'import io,struct,sys\nfrom PIL import Image\nim=Image.open(io.BytesIO(sys.stdin.buffer.read()))\nim=im if im.mode in("L","RGB") else im.convert("RGB")\nsys.stdout.buffer.write(struct.pack("<3I",*im.size,len(im.getbands()))+im.tobytes())';
    const o = cp.spawnSync(ask.python, ['-c', script], { input: Buffer.from(bytes), maxBuffer: 1e9 }).stdout;
    return { w: o.readUInt32LE(0), h: o.readUInt32LE(4), n: o.readUInt32LE(8), data: new Uint8Array(o.subarray(12)) };
  },
};
async function words(bytes) {
  const pdfjs = require(at('vendor/pdf.min.js')), out = [];
  pdfjs.GlobalWorkerOptions.workerSrc = at('vendor/pdf.worker.min.js');
  const doc = await pdfjs.getDocument({ data: new Uint8Array(bytes), isEvalSupported: false, disableFontFace: true, verbosity: 0 }).promise;
  for (let i = 1; i <= doc.numPages; i++) out.push((await (await doc.getPage(i)).getTextContent()).items.map((x) => x.str + (x.hasEOL ? '\n' : '')).join(''));
  return out;
}

async function pack(q) {                                  // real files, all the way to a finished PDF
  const engine = new Engine({ text: new Uint8Array(fs.readFileSync(at('vendor/fonts/HankenGrotesk-text.ttf'))), bold: new Uint8Array(fs.readFileSync(at('vendor/fonts/HankenGrotesk-bold.ttf'))) }, env), files = [];
  for (const [i, file] of q.files.entries()) {
    const bytes = new Uint8Array(fs.readFileSync(file)), rec = await engine.open({ id: `f${i + 1}`, name: path.basename(file), bytes, password: q.password });
    (rec.problem ? [] : await words(rec.view || bytes)).forEach((w, k) => { rec.pages[k].words = w; });
    rec.text = rec.pages.slice(0, 2).map((p) => p.words).join('\n');
    delete rec.view;
    files.push(rec);
  }
  const plan = Plan.start(q.ask, files, { fields: q.fields });
  for (const k of Object.keys(q.marks)) plan.marks[k] = typeof q.marks[k] === 'object' ? { ...plan.marks[k], ...q.marks[k] } : q.marks[k];
  if (q.crop) plan.sections[0].pages[0].crop = q.crop;
  const { bytes, report } = await engine.build(plan);
  fs.writeFileSync(q.out, bytes);
  return { files, job: { ...plan, files: undefined }, layout: report.layout, sizes: report.sizes, found: report.found, fits: report.fits, lost: report.lost, inColour: report.inColour, pictures: report.pictures.length };
}

(async () => {
  const packs = [];
  for (const q of ask.packs) packs.push(await pack(q));
  fs.writeFileSync(process.argv[3], JSON.stringify({ requests: ask.requests.map(Ask.read), jobs: ask.jobs.map(job), tables: ask.tables.map((t) => Shrink.choose(t.pictures, t.room)), packs }));
})();
