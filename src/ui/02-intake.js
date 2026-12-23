// ---------------------------------------------------------------- bringing files in

function looksLikeTable(text) {
  const t = text.slice(0, 5000);
  if (/^(subject|to|cc)\s*:/im.test(t.split('\n')[0] || '')) return false;
  const d = M.sniffDelimiter(t);
  const rows = M.csvRows(t, d).filter((r) => r.some((c) => c.trim()));
  if (rows.length < 2) return false;
  const widths = rows.slice(0, 10).map((r) => r.length);
  return widths[0] >= 2 && widths.filter((w) => w === widths[0]).length >= Math.min(rows.length, 10) * 0.7;
}

function kindOf(name, bytes) {
  const ext = M.fileExt(name);
  if (['csv', 'tsv', 'xlsx', 'xlsm', 'ods', 'vcf', 'xls'].includes(ext)) return 'list';
  if (['docx', 'dotx', 'docm', 'dotm'].includes(ext)) return 'docx';
  if (['pptx', 'potx'].includes(ext)) return 'pptx';
  if (ext === 'pdf') return 'pdf';
  if (['eml', 'html', 'htm', 'md', 'msg', 'oft'].includes(ext)) return 'email';
  if (['ttf', 'otf'].includes(ext)) return 'font';
  if (ext === 'json') return 'project';
  if (ext === 'doc') return 'old-doc';
  if (['txt', 'text', ''].includes(ext)) {
    const text = M.decodeText(bytes).text;
    return looksLikeTable(text) ? 'list' : 'email';
  }
  if (bytes.length > 4 && bytes[0] === 0x25 && bytes[1] === 0x50) return 'pdf';
  return 'unknown';
}

async function readPdfTemplate(name, bytes, saved) {
  const pdfjs = await lib('pdfjs');
  let doc;
  try {
    doc = await pdfjs.getDocument({ data: bytes.slice(), isEvalSupported: false, useSystemFonts: false }).promise;
  } catch (e) {
    if (e && e.name === 'PasswordException') throw M.userError(`${name} needs a password to open. Open it, print or save it as a new PDF without the password, and use that copy.`);
    throw M.userError(`${name} could not be read as a PDF (${e && e.message ? e.message : 'it may be damaged'}).`);
  }
  const pages = [];
  for (let i = 1; i <= Math.min(doc.numPages, 20); i++) {
    const p = await doc.getPage(i);
    const vp = p.getViewport({ scale: 1, rotation: 0 });
    pages.push({ w: vp.width, h: vp.height, rotate: p.rotate || 0 });
  }
  const notes = [];
  if (doc.numPages > 20) notes.push(`${name} has ${doc.numPages} pages; boxes can go on the first 20.`);
  const form = [];
  const PDFLib = await lib('pdflib');
  try {
    const pd = await PDFLib.PDFDocument.load(bytes, { updateMetadata: false });
    const f = pd.getForm();
    const pageRefs = pd.getPages().map((pg) => pg.ref);
    for (const field of f.getFields()) {
      const type = field instanceof PDFLib.PDFTextField ? 'text' : field instanceof PDFLib.PDFCheckBox ? 'checkbox' : field instanceof PDFLib.PDFDropdown ? 'dropdown' : field instanceof PDFLib.PDFRadioGroup ? 'radio' : 'other';
      const maxLength = type === 'text' ? field.getMaxLength() || null : null;
      const widgets = field.acroField.getWidgets();
      const w = widgets[0];
      let page = 0, rect = null;
      if (w) {
        const r = w.getRectangle();

        const pref = w.P();
        const idx = pref ? pageRefs.findIndex((ref) => ref === pref || (ref.objectNumber === pref.objectNumber)) : -1;
        page = idx >= 0 ? idx : 0;
        const crop = pd.getPages()[page].getCropBox();
        rect = [r.x - crop.x, r.y - crop.y, r.width, r.height];
      }
      const options = type === 'dropdown' || type === 'radio' ? field.getOptions() : null;
      form.push({ name: field.getName(), type, options, maxLength, page, rect });
    }
  } catch (e) {
    if (/encrypt/i.test(e.message || '')) throw M.userError(`${name} is locked against changes, so names cannot be written onto it. Print it to a new PDF (Save as PDF) and use that copy.`);
    notes.push(`The form fields in ${name} could not be read (${e.message}); text boxes still work.`);
  }
  if (pages.some((p) => p.rotate)) notes.push(`${name} has a turned page; boxes are placed as the page is shown and the text is turned to match.`);
  const tpl = { kind: 'pdf', name, bytes, pages, form, notes, boxes: saved && saved.boxes ? saved.boxes : [], flatten: saved && saved.flatten === false ? false : true };
  if (!form.length && !tpl.boxes.length) {
    tpl.boxes.push({ id: 'b1', page: 0, x: pages[0].w * 0.2, y: pages[0].h * 0.5, w: pages[0].w * 0.6, h: 40, text: '{{Name}}', font: 'archivo-bold', size: 28, minSize: 12, align: 'centre', colour: '#14253d' });
    tpl.notes.push('This PDF has no form fields, so one text box was put in the middle of the first page for the name. Drag it into place, or add more.');
  }
  return tpl;
}

// A run sends one email, so choosing one sets the others aside.
function useOneEmail(tpl) { for (const t of S.templates) if (t.kind === 'email') t.use = t === tpl; }

function addTemplate(tpl, meta) {
  tpl.id = 't' + nextId++;
  tpl.use = meta && meta.use === false ? false : true;
  tpl.label = (meta && meta.label) || M.templateLabel(tpl.name);
  if (tpl.kind === 'email') tpl.attach = (meta && meta.attach) || null;
  for (const b of tpl.boxes || []) if (/^b\d+$/.test(b.id)) nextId = Math.max(nextId, +b.id.slice(1) + 1);
  S.templates.push(tpl);
  return tpl;
}

function emailFromSaved(e, name) {
  const tpl = M.readEmailTemplate(name || 'email.txt', `Subject: ${e.subject || ''}\n\n${e.text || ''}`);
  Object.assign(tpl, { to: e.to || '', cc: e.cc || '', bcc: e.bcc || '', replyTo: e.replyTo || '', html: e.html || '' });
  tpl.notes = [];
  return tpl;
}

// Take in any mix of files. Lists replace the list; templates join the run
// (replacing the sample's own on first use); fonts and project files load.
async function intake(files) {
  if (S.making) return;
  settleNow();
  const problems = [];
  const got = { list: false, templates: 0 };
  const sorted = [];
  for (const file of files) {
    const bytes = new Uint8Array(await file.arrayBuffer());
    sorted.push({ name: file.name || 'pasted.txt', bytes, kind: kindOf(file.name || '', bytes) });
  }
  if (sorted.some((f) => f.kind === 'project')) {
    const p = sorted.find((f) => f.kind === 'project');
    try { await openProject(M.readProject(p.bytes)); say('Project opened.'); } catch (e) { problems.push(e.message); }
    showProblems(problems);
    return;
  }
  const newTemplates = [];
  for (const f of sorted) {
    try {
      if (f.kind === 'list') {
        const list = M.loadList(f.name, f.bytes);
        if (got.list) { problems.push(`${f.name} is a second list. ${S.listFile.name} is being used; bring this one in on its own to use it instead.`); continue; }
        S.list = list;
        S.listFile = { name: f.name, bytes: f.bytes };
        S.headerRow = null;
        S.own = []; S.shared = [];
        forgetChoices();
        got.list = true;
      } else if (f.kind === 'docx') newTemplates.push(Object.assign(M.readDocxTemplate(f.name, f.bytes), { bytes: f.bytes }));
      else if (f.kind === 'pptx') newTemplates.push(Object.assign(M.readPptxTemplate(f.name, f.bytes), { bytes: f.bytes }));
      else if (f.kind === 'pdf') newTemplates.push(await readPdfTemplate(f.name, f.bytes));
      else if (f.kind === 'email') newTemplates.push(M.readEmailTemplate(f.name, f.bytes));
      else if (f.kind === 'font') {
        const metrics = M.fontMetrics(f.bytes);
        S.fonts = S.fonts.filter((x) => x.name !== f.name).concat([{ name: f.name, bytes: f.bytes, metrics }]);
        registerCanvasFont(S.fonts[S.fonts.length - 1]);
        if (metrics.variable) problems.push(`${f.name} is a variable font: PDFs will use only its default weight, which can be very thin. The static version of the font (Regular or Bold) is safer.`);
        say(`${f.name} is ready to choose for PDF boxes.`);
      } else if (f.kind === 'old-doc') problems.push(`${f.name} is an older Word document (.doc). Open it in Word or LibreOffice, save it as .docx, and bring that in.`);
      else problems.push(`${f.name} is not a list, a letter, a PDF, an email or a font, so it was left out.`);
    } catch (e) {
      problems.push(e.user ? e.message : `${f.name} could not be read: ${e.message}`);
    }
  }
  if (newTemplates.length) {
    if (S.sample) S.templates = [];
    for (const t of newTemplates) addTemplate(t);
    if (newTemplates.some((t) => t.kind === 'email')) useOneEmail(newTemplates.filter((t) => t.kind === 'email').pop());
    S.current = S.templates.length - newTemplates.length;
    got.templates = newTemplates.length;
  }
  if (got.list || got.templates) {
    if (S.sample) {
      // the invented half of the sample never mixes with your own files
      if (!got.templates) S.templates = [];
      if (!got.list) { S.list = null; S.listFile = null; forgetChoices(); }
      // the sample's own date and choices do not carry over to your run
      const keep = { pattern: S.settings.pattern, layout: S.settings.layout, emailFrom: S.settings.emailFrom };
      S.settings = Object.assign(M.defaultSettings(), keep);
    }
    S.sample = false;
    S.made = null;
    S.checked = new Set();
    S.proofId = null;
    S.sampleName = S.listFile ? M.templateLabel(S.listFile.name) : 'Your run';
  }
  recompute({ fresh: got.list });
  if (S.plan && S.plan.usesEach && !S.settings.groupBy) {
    // a template with {{each}} means one letter for several rows
    const g = M.groupChoices(S.list).sort((x, y) => (y.repeats > 0) - (x.repeats > 0))[0];
    if (g) { S.settings.groupBy = g.column; recompute({ fresh: got.list }); }
  }
  showProblems(problems);
  if (got.list && !got.templates) say(`Read ${plural(S.list.records.length, 'row')} from ${S.listFile.name}.`);
  else if (got.templates) say(`Added ${plural(got.templates, 'template')}.`);
  const target = got.templates || !S.templates.length ? '#a1' : got.list ? '#a2' : null;
  if (target && !problems.length) document.querySelector(target).scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'start' });
}

function showProblems(problems) {
  const host = $('#a1 .sheet-head');
  $$('.intake-errors').forEach((n) => n.remove());
  if (!problems.length) return;
  const box = h('div.error-box.intake-errors', { role: 'alert' }, h('b', problems.length === 1 ? 'One file could not be used. ' : `${problems.length} files could not be used. `),
    problems.map((p) => h('div', p)));
  host.after(box);
  box.scrollIntoView({ behavior: REDUCED ? 'auto' : 'smooth', block: 'center' });
}

function registerCanvasFont(f) {
  try {
    const face = new FontFace('YNH ' + f.name, f.bytes);
    face.load().then((loaded) => { document.fonts.add(loaded); renderA3({}); }).catch(() => {});
  } catch (e) { /* the preview falls back to Archivo */ }
}

// ---------------------------------------------------------------- the sample and projects

async function loadSample() {
  const data = JSON.parse(document.getElementById('samples').textContent);
  const file = (n) => M.b64decode(data.files[n]);
  S.list = M.loadList(data.list, file(data.list));
  S.listFile = { name: data.list, bytes: file(data.list) };
  S.templates = [];
  for (const t of data.templates) {
    let tpl;
    if (t.kind === 'docx') tpl = Object.assign(M.readDocxTemplate(t.file, file(t.file)), { bytes: file(t.file) });
    else if (t.kind === 'email') tpl = M.readEmailTemplate(t.file, file(t.file));
    else tpl = { kind: 'pdf', name: t.file, bytes: file(t.file), pages: t.pages, form: [], notes: [], boxes: t.boxes.map((b) => Object.assign({}, b)), flatten: true };
    addTemplate(tpl, t);
  }
  S.settings = Object.assign(M.defaultSettings(), data.settings);
  S.current = 0;
  S.sample = true;
  S.sampleName = data.name;
}

// Choices made about one list mean nothing for the next.
function forgetChoices() {
  S.include = {}; S.overrides = {}; S.edits = {}; S.showAll = false;
  S.settings.filter = null; S.settings.groupBy = null; S.settings.skip = null;
}

// Read the list again from another sheet or heading row.
function rereadList(opts) {
  try {
    S.list = M.loadList(S.listFile.name, S.listFile.bytes, opts);
    S.headerRow = opts.headerRow === undefined ? null : opts.headerRow;
    forgetChoices();
    recompute({ fresh: true });
  } catch (e) { showProblems([e.message]); renderA2({}); }
}

async function openProject(p) {
  S.templates = [];
  S.fonts = [];
  for (const f of p.fonts) { const metrics = M.fontMetrics(f.bytes); S.fonts.push({ name: f.name, bytes: f.bytes, metrics }); registerCanvasFont(S.fonts[S.fonts.length - 1]); }
  if (p.listFile) {
    S.list = M.loadList(p.listFile.name, p.listFile.bytes, { sheet: p.sheet, headerRow: p.headerRow });
    S.listFile = p.listFile;
    S.headerRow = p.headerRow;
  }
  for (const t of p.templates) {
    let tpl;
    if (t.kind === 'docx') tpl = Object.assign(M.readDocxTemplate(t.name, t.bytes), { bytes: t.bytes });
    else if (t.kind === 'pptx') tpl = Object.assign(M.readPptxTemplate(t.name, t.bytes), { bytes: t.bytes });
    else if (t.kind === 'pdf') tpl = await readPdfTemplate(t.name, t.bytes, t);
    else tpl = emailFromSaved(t.email || {}, t.name);
    addTemplate(tpl, t);
  }
  p.templates.forEach((t, i) => { if (t.email && t.email.attach) S.templates[i].attach = t.email.attach.map((k) => S.templates[k] && S.templates[k].id).filter(Boolean); });
  S.overrides = p.overrides; S.settings = Object.assign(M.defaultSettings(), p.settings, { date: M.today() }); S.own = p.own; S.shared = p.shared; S.include = p.include; S.edits = p.edits;
  S.sample = false; S.made = null; S.checked = new Set(); S.current = 0; S.proofId = null;
  S.sampleName = p.listFile ? M.templateLabel(p.listFile.name) : 'Saved run';
  recompute({ fresh: true });
}

function projectBytes() {
  return M.utf8(M.projectJson({
    listFile: S.listFile, sheet: S.list && S.list.sheet, headerRow: S.headerRow,
    templates: S.templates.map((t) => Object.assign({}, t, { bytes: t.kind === 'email' ? null : t.bytes, email: t.kind === 'email' ? t : null })),
    fonts: S.fonts, own: S.own, shared: S.shared, overrides: S.overrides, settings: S.settings, include: S.include, edits: S.edits,
  }));
}

function setupDrop() {
  let depth = 0;
  const veil = $('#dropveil');
  window.addEventListener('dragenter', (e) => { if (!e.dataTransfer || !Array.from(e.dataTransfer.types || []).includes('Files')) return; depth++; veil.classList.add('on'); e.preventDefault(); });
  window.addEventListener('dragover', (e) => { if (veil.classList.contains('on')) e.preventDefault(); });
  window.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) veil.classList.remove('on'); });
  window.addEventListener('drop', (e) => {
    depth = 0; veil.classList.remove('on');
    if (!e.dataTransfer || !e.dataTransfer.files.length || S.making) return;
    e.preventDefault();
    intake(Array.from(e.dataTransfer.files));
  });
  $('#pick-any').addEventListener('change', (e) => { if (e.target.files.length) intake(Array.from(e.target.files)); e.target.value = ''; });
  // a table pasted anywhere outside a text box becomes the list
  document.addEventListener('paste', (e) => {
    if (e.target.closest && e.target.closest('input, textarea, [contenteditable]')) return;
    const text = e.clipboardData && e.clipboardData.getData('text/plain');
    if (text && looksLikeTable(text)) { e.preventDefault(); intake([new File([text], 'pasted list.tsv', { type: 'text/plain' })]); }
  });
}
