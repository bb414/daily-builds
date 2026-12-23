// What the page knows, and what happens when it changes.

let timer = 0;
const app = {
  files: new Map(), order: [], job: null, result: null, finals: null, view: 'ask', sample: true, hand: false,
  picked: new Set(), undo: [], turn: 0, working: false, serial: 1, proof: 0, saved: null, today: (() => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; })(), opening: 0, yourName: '', era: 0, made: 0, typedName: false,
};
const EMPTY_ASK = 'One PDF.';

const recs = () => app.order.map((id) => app.files.get(id).rec);
const fileOf = (id) => (app.files.get(id) || {}).rec;
const section = (id) => app.job.sections.find((s) => s.id === id);
const pageKey = (p) => `${p.file}/${p.index}/${p.copy || 0}`;

// Every edit goes through here, so every edit can be undone.
function change(says, fn, { quiet = false } = {}) {
  mark();
  fn(app.job);
  app.hand = true; app.saved = null;
  if (says && !quiet) toast(esc(says), true);
  refresh();
}
// What you type about yourself is left out of it: undoing a page turn should not undo your name.
function mark(removed) {
  app.undo.push({ job: JSON.stringify({ ...app.job, files: undefined, fields: undefined, name: undefined }), removed });
  if (app.undo.length > 60) app.undo.shift();
}
function undo() {
  const last = app.undo.pop();
  if (!last) { toast('Nothing left to undo.'); return; }
  if (last.removed) { const { id, f, at: k } = last.removed; app.files.set(id, f); app.order.splice(k, 0, id); }
  app.job = { ...JSON.parse(last.job), fields: app.job.fields, name: app.job.name, files: recs() };
  strays();
  app.picked.clear(); app.saved = null;
  toast('Undone.');
  refresh();
}

// Pages of files this arrangement has never heard of wait in the tray rather than vanish.
function strays() {
  const { job } = app, known = new Set([...job.sections.flatMap((s) => s.pages), ...job.aside].map((p) => `${p.file}/${p.index}`)), here = (p) => p.file === null || app.files.has(p.file);
  for (const s of job.sections) s.pages = s.pages.filter(here);
  job.aside = job.aside.filter(here);
  for (const r of recs()) r.pages.forEach((p, index) => { if (!known.has(`${r.id}/${index}`)) job.aside.push({ file: r.id, index, turn: p.turn || 0, why: 'spare' }); });
}

function replan(ask = app.job ? app.job.ask : '') {
  const old = app.job || {};
  app.job = Plan.start(ask, recs(), { marks: old.marks, fields: old.fields, name: old.name, size: old.size && { mode: old.size.mode, keep: [], mono: old.size.mono } });
  if (app.typedName) app.job.name = old.name;
  app.hand = false; app.picked.clear(); app.saved = null;
}

// ---- bringing files in -------------------------------------------------------------------------

async function addFiles(list) {
  const incoming = [];
  for (const f of list) incoming.push({ name: f.webkitRelativePath || f.name, bytes: f.bytes instanceof Uint8Array ? f.bytes : new Uint8Array(await f.arrayBuffer()) });
  // A saved pack, or a zip of documents, opens up into what is inside it.
  for (let i = 0; i < incoming.length; i++) {
    const f = incoming[i];
    if (Core.str(f.bytes, 0, 4) !== 'PK\x03\x04' || OnePdf.BringIn.kindOf(f.bytes, f.name).kind !== 'zip') continue;
    try {
      const entries = Zip.list(f.bytes), pack = entries.find((e) => e.name === 'pack.json');
      if (pack) { await reopen(f.bytes, entries, pack); return; }
      const inside = entries.filter((e) => !e.name.endsWith('/') && !/(?:^|\/)(?:__MACOSX|\.DS_Store|Thumbs\.db)/.test(e.name)).map((e) => ({ name: e.name.split('/').pop(), bytes: Zip.read(f.bytes, e) }));
      incoming.splice(i, 1, ...inside); i += inside.length - 1;
    } catch (e) { toast(esc(e.message || 'That zip could not be opened.')); incoming.splice(i, 1); i--; }
  }
  if (app.sample && !app.keepSample) clearAll();
  // Their instructions, saved as a text file and dropped with the rest, are read as instructions.
  if (!app.job || !app.job.ask.trim()) {
    const at = incoming.findIndex((f) => /\.(?:txt|md)$/i.test(f.name) && f.bytes.length < 20000 && Ask.read(new TextDecoder().decode(f.bytes)).rules.filter((r) => r.kind !== 'yours').length >= 2);
    if (at >= 0) { const t = new TextDecoder().decode(incoming.splice(at, 1)[0].bytes).trim(); replan(t); showAsk(false); }
  }
  if (!app.job) replan('');
  // Instructions typed but not read yet are read now, so they are never dropped on the floor.
  if (app.job.ask.trim()) showAsk(false); else if (!$('ask-edit').hidden && $('ask-text').value.trim()) readAsk(); else askStillOpen();
  const added = [];
  app.opening += incoming.length; paintFiles();
  const { era } = app;
  for (const f of incoming) {
    const id = `f${app.serial++}`;
    await openOne(id, f.name, f.bytes);
    if (era !== app.era) return;
    added.push(id); app.opening--;
    paintFiles();
  }
  placeNew(added);
  refresh();
  const bad = added.filter((id) => fileOf(id).problem).length, good = added.length - bad;
  if (!app.booting) toast(`${good ? `${Core.plural(good, 'file')} added.` : ''}${bad ? ` ${Core.plural(bad, 'file needs', 'files need')} a look.` : ''}`);
}

async function openOne(id, name, bytes, password = '') {
  const { era } = app, rec = await engine.open({ id, name, bytes, password });
  if (era !== app.era) { engine.forget(id); return null; }    // the pack it was meant for has been put away
  const f = { rec, bytes, password, pdf: null };
  app.files.set(id, f);
  if (!app.order.includes(id)) app.order.push(id);
  if (rec.problem) return f;
  f.view = rec.view || bytes; delete rec.view;
  f.pdf = openForDrawing(f.view);
  try {
    const pdf = await f.pdf, n = Math.min(pdf.numPages, rec.pages.length);
    if (pdf.numPages !== rec.pages.length) { rec.pages.length = n; rec.notes.push('Some of its pages could not be drawn, so they are left out.'); }
    for (let i = 0; i < n; i++) {                         // the words, for matching and for the name search
      if (i % 25 === 24) progress({ step: 'read', name, done: i + 1, of: n });
      const t = await (await pdf.getPage(i + 1)).getTextContent();
      rec.pages[i].words = t.items.map((x) => x.str + (x.hasEOL ? '\n' : '')).join('');
    }
    rec.text = rec.pages.slice(0, 2).map((p) => p.words || '').join('\n');
    for (let i = 0; i < n; i++) if (rec.pages[i].ask) await pictureOf(id, i);
  } catch (e) { rec.problem = 'This file opens but its pages cannot be drawn. Try opening it yourself and saving it again as a PDF.'; rec.code = 'damaged'; rec.pages = []; }
  return f;
}

// Files added after the pages were arranged by hand are slotted in without disturbing anything.
function placeNew(ids) {
  app.saved = null;                                       // what was saved no longer has everything in it
  if (!app.hand) {
    const had = new Map(app.job.sections.filter((s) => s.item !== null).flatMap((s) => s.pages.map((p) => [p.file, s.item])));
    replan();
    // A file placed by elimination keeps its place when more files arrive, unless a better one turns up.
    for (const s of app.job.sections) {
      if (s.item === null || s.pages.length) continue;
      const back = app.job.aside.filter((p) => p.why === 'spare' && had.get(p.file) === s.item);
      if (!back.length) continue;
      s.pages = back.map(({ file, index, turn }) => ({ file, index, turn }));
      app.job.aside = app.job.aside.filter((p) => !back.includes(p));
      app.job.said = app.job.said.filter((x) => x.kind !== 'spare' || !back.some((p) => p.file === x.file));
    }
    return;
  }
  const fresh = Plan.start(app.job.ask, recs().filter((r) => ids.includes(r.id)));
  app.job.files = recs();
  for (const s of fresh.sections) {
    if (!s.pages.length) continue;
    const home = s.item !== null ? app.job.sections.find((x) => x.item === s.item) : null;
    if (home) home.pages.push(...s.pages); else app.job.sections.push({ ...s, id: `s${app.job.serial++}`, item: null });
  }
  app.job.aside.push(...fresh.aside); app.job.said.push(...fresh.said);
}

function removeFile(id) {
  if (!app.files.has(id)) return;
  const { name } = fileOf(id), k = app.order.indexOf(id);
  mark({ id, f: app.files.get(id), at: app.order.indexOf(id) });      // kept to one side, in case it is wanted back
  app.files.delete(id); app.order = app.order.filter((x) => x !== id);
  if (app.hand) {
    for (const s of app.job.sections) s.pages = s.pages.filter((p) => p.file !== id);
    app.job.sections = app.job.sections.filter((s) => s.pages.length || s.item !== null);
    app.job.aside = app.job.aside.filter((p) => p.file !== id); app.job.said = app.job.said.filter((x) => x.file !== id);
    app.job.files = recs();
  } else replan();
  app.saved = null;
  toast(`${esc(name)} removed.`, true);
  refresh();
  const rest = document.querySelectorAll('[data-remove]'), next = rest[Math.min(k, rest.length - 1)] || $('brought-go');
  if (next) next.focus({ preventScroll: true });
}

// The same request again, for the next person: their words and the settings stay, the files go.
function nextPack() {
  const { ask, marks, size } = app.job;
  clearAll();
  app.job = Plan.start(ask, [], { marks: { ...marks, header: { ...marks.header, text: '' } }, size: { mode: size.mode, keep: [], mono: size.mono } });
  $('strip').dataset.key = '';
  showAsk(false); go('ask');
  toast('Same request, empty pack. Add the next person\'s files.');
}

function clearAll() {
  for (const id of [...app.order, ...app.undo.filter((u) => u.removed).map((u) => u.removed.id)]) engine.forget(id);
  app.turn++; app.era++; app.opening = 0;                 // anything still being opened, built or drawn is no longer wanted
  app.files.clear(); app.order = []; dropPictures('');
  Object.assign(app, { job: null, result: null, finals: null, sample: false, hand: false, undo: [], saved: null, proof: 0, working: false, checks: null, typedName: false, note: undefined, ownNote: false });
  app.picked.clear(); clearTimeout(timer); timer = 0; document.body.classList.remove('working');
  document.body.classList.remove('is-sample');
}

// ---- building ------------------------------------------------------------------------------------

function refresh() {
  app.job.files = recs();
  schedule();
  paint();
}

// True from the moment something changes until the finished file has caught up with it.
const behind = () => !app.booting && (Boolean(timer) || app.working);

function schedule() { clearTimeout(timer); timer = setTimeout(() => { timer = 0; build(); }, 180); }

// Nothing leaves the page until the last change is in it.
async function upToDate() {
  if (timer || app.working) toast('One moment, finishing your last change.');
  while (timer || app.working) await wait(60);
  return Boolean(app.result);
}

async function build() {
  const turn = ++app.turn, { job } = app;
  if (!job.sections.some((s) => s.pages.length)) { Object.assign(app, { result: null, finals: null, checks: null, working: false }); document.body.classList.remove('working'); paint(); return; }
  app.working = true; document.body.classList.add('working');
  const name = Plan.fileName(job.name, job.fields, app.today);
  const hideName = job.rules.some((r) => r.kind === 'anonymous');
  const plain = JSON.parse(JSON.stringify({ ...job, title: hideName ? '' : titleFor(name.name), files: recs().map((r) => ({ ...r, text: '', pages: r.pages.map((p) => ({ ...p, words: undefined })) })) }));
  engine.note = (p) => { if (turn === app.turn) progress(p); };
  try {
    const files = [];
    if (job.split === 'sections') {
      const used = new Set();
      for (const s of job.sections.filter((x) => x.pages.length)) {
        const b = await engine.build(plain, { section: s.id, title: s.title });
        if (turn !== app.turn) return;
        files.push({ ...b, name: uniqueName(fileNameFor(s, name), used), title: s.title });
      }
    } else if (job.split === 'parts' && job.size.limit) {
      const whole = await engine.build({ ...plain, size: { ...plain.size, limit: 0, mode: plain.size.mode === 'limit' ? 'leave' : plain.size.mode } });
      if (turn !== app.turn) return;
      const lay = Plan.layout(plain), cuts = Plan.parts(whole.report.layout, whole.report.weights, job.size.limit);
      for (let i = 0; i < cuts.length; i++) {
        const { from, to } = cuts[i], pages = lay.pages.slice(from, to).map((p) => (p.links ? { ...p, links: p.links.filter((l) => l.to >= from && l.to < to).map((l) => ({ ...l, to: l.to - from })) } : p));
        const b = await engine.build(plain, { pages, rows: [], labels: [{ from: 0, style: 'D', start: job.marks.numbers.start + from }], outline: lay.outline.filter((o) => o.page >= from && o.page < to).map((o) => ({ ...o, page: o.page - from })), title: `Part ${i + 1} of ${cuts.length}` });
        if (turn !== app.turn) return;
        files.push({ ...b, name: cuts.length > 1 ? name.name.replace(/\.pdf$/, ` part ${i + 1} of ${cuts.length}.pdf`) : name.name, from, title: `Part ${i + 1}` });
      }
      files.found = whole.report.found;
    } else files.push({ ...(await engine.build(plain)), name: name.name });
    if (turn !== app.turn) return;
    finish(files, name);
  } catch (e) {
    if (turn !== app.turn) return;
    app.result = null;
    toast(`The pack could not be built: ${esc(e.message)}`);
  } finally {
    if (turn === app.turn) { app.working = false; document.body.classList.remove('working'); engine.note = null; paint(); }
  }
}
const titleFor = (n) => n.replace(/\.pdf$/, '').replace(/_/g, ' ');
const fileNameFor = (s, name) => (/\btitle\b/.test(Plan.nameParts(app.job.name).map((p) => p.field).join(' ')) ? Plan.fileName(app.job.name, app.job.fields, app.today, s.title).name : app.job.name && !name.missing.length ? name.name.replace(/\.pdf$/, `_${Plan.safeName(s.title).replace(/ /g, /_/.test(name.name) ? '_' : ' ')}.pdf`) : `${Plan.safeName(s.title)}.pdf`);
function uniqueName(n, used) { let out = n; for (let k = 2; used.has(out.toLowerCase()); k++) out = n.replace(/\.pdf$/, ` ${k}.pdf`); used.add(out.toLowerCase()); return out; }

function finish(files, name) {
  const found = files.length > 1 && !files.found ? Object.assign({}, ...files.map((f) => f.report.found)) : files.found || files[0].report.found;
  const dpis = files.map((f) => f.report.dpi).filter(Boolean);
  app.finals = files; app.made += 1;
  letGo(app.drawn); app.drawn = null;
  app.result = {
    files: files.map((f) => ({ name: f.name, bytes: f.report.bytes, pages: f.report.pages, sizes: f.report.sizes })), found, missing: app.job.split === 'sections' ? name.missing.filter((m) => m.field !== 'title') : name.missing,
    dpi: dpis.length ? Math.min(...dpis) : 0, lost: [...new Set(files.flatMap((f) => f.report.lost))], inColour: files.some((f) => f.report.inColour), grey: app.job.size.grey && !files.some((f) => f.report.colourLeft), mono: app.job.size.mono, fits: files.every((f) => f.report.fits),
    pictures: files.flatMap((f) => f.report.pictures), ...searchName(),
  };
  app.checks = Plan.checks(app.job, app.result);
}

// For work marked anonymously: is the name anywhere in it?
function searchName() {
  const { fields } = app.job, typed = app.yourName.trim() || [fields.firstname, fields.surname].filter(Boolean).join(' ');
  if (!typed || !app.job.rules.some((r) => r.kind === 'anonymous')) return { nameHits: null, unread: 0 };
  // Whole words only, side by side when they are short, so "Li Wu" is found and "linen wuthering" is not.
  const flat = (s) => ` ${Plan.safeName(s).toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean).join(' ')} `, names = flat(typed).trim().split(' '), pair = [names, names.slice().reverse()].map((n) => ` ${n.join(' ')} `);
  const has = (s) => { const t = flat(s); return pair.some((n) => t.includes(n)) || (names.length > 1 && names.every((n) => n.length > 3 && t.includes(` ${n} `))); };
  const { job, finals } = app, { marks } = job, hits = [];
  let unread = 0;
  for (const f of finals) f.report.layout.forEach((p, i) => {
    if (p.kind !== 'page') return;
    const facts = Plan.factsOf(job, p);
    if (facts.scan || facts.picture) unread++;
    if (has(`${facts.words || ''}\n${facts.answers || ''}`)) hits.push(finals.length > 1 ? `page ${i + 1} of ${f.name}` : marks.numbers.start + i);
  });
  const titled = marks.bookmarks || marks.contents || marks.titles ? job.sections.find((s) => s.pages.length && has(s.title)) : null;
  const nameOwn = marks.header.on && has(marks.header.text) ? 'the line printed on every page' : titled ? `the document name "${titled.title}"` : '';
  return { nameHits: hits, unread, nameOwn };
}

// Finished files that have been replaced: give anything still drawing them a moment, then free them.
const letGo = (drawn) => { if (drawn) setTimeout(() => drawn.forEach((p) => p.then((d) => d.destroy()).catch(() => {})), 4000); };
const finalPdf = (i = 0) => { if (!app.drawn) app.drawn = new Map(); if (!app.drawn.has(i)) app.drawn.set(i, openForDrawing(app.finals[i].bytes)); return app.drawn.get(i); };

// ---- keeping a pack to finish later --------------------------------------------------------------

function packFile() {
  const job = { ...app.job, files: undefined };
  const files = app.order.map((id, i) => ({ id, f: app.files.get(id), path: `files/${String(i + 1).padStart(2, '0')} ${Plan.safeName(app.files.get(id).rec.name)}` }));
  const info = { tool: 'One PDF, please', version: 1, hand: app.hand, yourName: app.yourName, job, files: files.map(({ id, f, path }) => ({ id, path, name: f.rec.name, password: f.password || undefined })) };
  return Zip.make([{ name: 'pack.json', bytes: Core.utf8(JSON.stringify(info, null, 1)) }, ...files.map(({ f, path }) => ({ name: path, bytes: f.bytes }))]);
}

// A pack may have been edited or come from somebody else, so only what makes sense is taken from it.
function soundJob(info) {
  const { job } = info, ids = new Set(info.files.map((f) => f.id)), whole = (v, d = 0) => (Number.isInteger(v) && v >= 0 ? v : d);
  if (info.files.some((f) => !/^f\d+$/.test(f.id))) throw new Error('That pack has been changed in a way this page cannot follow.');
  const fresh = Plan.start(String(job.ask || ''), [], { marks: job.marks, fields: job.fields, size: job.size });
  const page = (p) => ({ file: p.file === null ? null : p.file, index: whole(p.index), turn: [0, 90, 180, 270].includes(p.turn) ? p.turn : 0, ...(Array.isArray(p.crop) && p.crop.length === 4 && p.crop.every((v) => v >= 0 && v <= 1) ? { crop: p.crop } : {}), ...(p.why ? { why: String(p.why) } : {}) });
  const list = (a) => (Array.isArray(a) ? a : []).filter((p) => p.file === null || ids.has(p.file)).map(page);
  const m = job.marks || {}, n = { ...fresh.marks.numbers, ...m.numbers };
  return {
    ...fresh, name: String(job.name || ''), split: ['one', 'sections', 'parts'].includes(job.split) ? job.split : 'one',
    marks: { ...fresh.marks, ...m, numbers: { ...n, start: whole(n.start, 1) || 1 }, header: { ...fresh.marks.header, ...m.header }, labels: { ...fresh.marks.labels, ...m.labels } },
    size: { ...fresh.size, ...job.size, limit: whole((job.size || {}).limit) },
    sections: (job.sections || []).map((s, i) => ({ id: `s${i + 1}`, title: String(s.title || 'Untitled'), item: fresh.items[s.item] ? s.item : null, pages: list(s.pages), keep: true, ...(typeof s.plain === 'boolean' ? { plain: s.plain } : {}) })), serial: (job.sections || []).length + 1,
    aside: list(job.aside), said: (job.said || []).map((s) => ({ ...s, says: String(s.says) })), files: [],
  };
}

async function reopen(bytes, entries, pack) {
  const info = JSON.parse(new TextDecoder().decode(Zip.read(bytes, pack)));
  if (!info.job || !Array.isArray(info.files)) throw new Error('That zip has a pack.json, but not one this page made.');
  clearAll();
  const job = soundJob(info);
  app.opening = info.files.length; app.job = job; showAsk(false); paintFiles();
  for (const f of info.files) {
    const e = entries.find((x) => x.name === f.path);
    if (e) await openOne(f.id, f.name, Zip.read(bytes, e), f.password || '');
    app.serial = Math.max(app.serial, Number(f.id.slice(1)) + 1);
    app.opening--; paintFiles();
  }
  const there = (p) => p.file === null || (fileOf(p.file) && p.index < fileOf(p.file).pages.length);
  for (const x of [...app.job.sections, { pages: app.job.aside }]) x.pages.splice(0, x.pages.length, ...x.pages.filter(there));
  app.hand = Boolean(info.hand); app.yourName = String(info.yourName || '');
  toast('Your pack is back as you left it.');
  refresh();
}
