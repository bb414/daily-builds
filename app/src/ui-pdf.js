/* ---------- Reading files: PDFs, Word documents and pictures ---------- */

function plainError(e) {
  const m = String((e && e.message) || e || 'unknown problem');
  if (/Invalid PDF structure|Invalid XRef|startxref|xref/i.test(m)) return 'its structure is damaged or it is cut short.';
  if (/Missing PDF/i.test(m)) return 'it does not contain a PDF.';
  return m.replace(/\.$/, '') + '.';
}

function newDoc(name, bytes) {
  return {
    id: 'd' + (++S.seq), name, bytes, size: bytes.length, kind: NU.fileKind(name, bytes), state: 'reading', problem: '',
    pages: [], finds: [], rows: [], off: new Set(), picks: {}, boxes: [], inventory: [], progress: 0
  };
}

async function readDoc(d, onProgress) {
  try {
    if (d.kind === 'pdf') await readPdf(d, onProgress);
    else if (d.kind === 'docx') await readDocx(d);
    else if (['png', 'jpeg', 'webp', 'gif'].includes(d.kind)) await readImage(d);
    else if (d.kind === 'xlsx' && typeof readXlsx === 'function') await readXlsx(d);
    else { d.state = 'failed'; d.problem = NU.UNSUPPORTED[d.kind] || NU.UNSUPPORTED.unknown; }
  } catch (e) {
    d.state = 'failed';
    d.problem = d.problem || ('It could not be read: ' + plainError(e));
  }
  if (d.state === 'reading') d.state = 'ready';
  computeFinds(d);
}

/* --- PDF --- */

async function openPdfJs(bytes, password) {
  const { pdfjs } = await libs();
  return pdfjs.getDocument({ data: bytes.slice(), password: password || undefined, isEvalSupported: false, verbosity: 0, stopAtErrors: false }).promise;
}

function sampleLums(img, W, H, r) {
  // r is [x0, y0, x1, y1] in canvas pixels; sample the inner part of it.
  let x0 = Math.max(0, Math.floor(r[0] + (r[2] - r[0]) * 0.1)), x1 = Math.min(W, Math.ceil(r[2] - (r[2] - r[0]) * 0.1));
  let y0 = Math.max(0, Math.floor(r[1] + (r[3] - r[1]) * 0.18)), y1 = Math.min(H, Math.ceil(r[3] - (r[3] - r[1]) * 0.18));
  const out = [];
  if (x1 <= x0 || y1 <= y0) return out;
  const step = Math.max(1, Math.floor(Math.sqrt((x1 - x0) * (y1 - y0) / 400)));
  for (let y = y0; y < y1; y += step) for (let x = x0; x < x1; x += step) {
    const i = (y * W + x) * 4;
    out.push((0.2126 * img[i] + 0.7152 * img[i + 1] + 0.0722 * img[i + 2]) / 255);
  }
  return out;
}

function toViewRect(view, box) {
  const r = view.convertToViewportRectangle(box);
  return [Math.min(r[0], r[2]), Math.min(r[1], r[3]), Math.max(r[0], r[2]), Math.max(r[1], r[3])];
}

async function renderToCanvas(page, scale, canvas, withAnnots) {
  const { pdfjs } = await libs();
  const view = page.getViewport({ scale });
  canvas.width = Math.max(1, Math.floor(view.width));
  canvas.height = Math.max(1, Math.floor(view.height));
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  await page.render({ canvasContext: ctx, viewport: view, background: 'rgb(255,255,255)', annotationMode: withAnnots === false ? pdfjs.AnnotationMode.DISABLE : pdfjs.AnnotationMode.ENABLE }).promise;
  return { view, ctx };
}

// Read one page: its words with their places, and what a reader actually sees
// where each word sits (to catch words under boxes and words nobody can see).
async function readPdfPage(doc, i, withInk, detail) {
  const page = await doc.getPage(i + 1);
  const view1 = page.getViewport({ scale: 1 });
  const tc = await page.getTextContent();
  const mono = {};
  for (const [k, st] of Object.entries(tc.styles || {})) if (st && st.fontFamily === 'monospace') mono[k] = true;
  const text = NU.buildPageText(tc.items, { monoFonts: mono });
  const p = { index: i, w: view1.width, h: view1.height, rotate: view1.rotation, view: view1, text, words: [], classes: [], groups: [], annots: [], pageBox: page.view.slice() };
  try {
    p.annots = (await page.getAnnotations()) || [];
  } catch (e) { p.annots = []; }
  if (withInk && text.text.trim()) {
    const scale = Math.max(1, Math.min(2, 1100 / Math.max(view1.width, view1.height))) * (detail || 1);
    const c = document.createElement('canvas');
    const { view, ctx } = await renderToCanvas(page, scale, c, true);
    const img = ctx.getImageData(0, 0, c.width, c.height).data;
    p.words = NU.pageWords(text);
    const chars = NU.pageChars(text);
    const charClasses = chars.map(ch => NU.classifyInk(NU.inkStats(sampleLums(img, c.width, c.height, toViewRect(view, ch.box)))));
    p.classes = NU.wordClasses(text, chars, charClasses);
    p.groups = NU.inkFindings(text, p.words, p.classes, p.pageBox);
    // Find the edges of the dark box each covered group sits under, so words
    // under one box are counted as one box.
    for (const g of p.groups) {
      if (g.cls !== 'covered') continue;
      const r = toViewRect(view, g.box);
      const cx = Math.round((r[0] + r[2]) / 2), cy = Math.round((r[1] + r[3]) / 2);
      const lum = (x, y) => { const i = (y * c.width + x) * 4; return (0.2126 * img[i] + 0.7152 * img[i + 1] + 0.0722 * img[i + 2]) / 255; };
      const dark = (x, y) => x >= 0 && y >= 0 && x < c.width && y < c.height && lum(x, y) < 0.5;
      if (!dark(cx, cy)) continue;
      let x0 = cx, x1 = cx, y0 = cy, y1 = cy;
      while (dark(x0 - 1, cy)) x0--;
      while (dark(x1 + 1, cy)) x1++;
      while (dark(cx, y0 - 1)) y0--;
      while (dark(cx, y1 + 1)) y1++;
      const a = view.convertToPdfPoint(x0, y0), b = view.convertToPdfPoint(x1 + 1, y1 + 1);
      g.darkBox = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
    }
    c.width = c.height = 0;
  }
  page.cleanup();
  return p;
}

function inkOkChars(p) {
  if (!p.words.length) return null;
  const ok = new Array(p.text.text.length).fill(true);
  p.words.forEach((w, k) => { if (p.classes[k] === 'covered' || p.classes[k] === 'blank') for (let i = w.start; i < w.end; i++) ok[i] = false; });
  p.groups.forEach(g => { if (g.cls === 'offpage' || g.cls === 'tiny') for (let i = g.start; i < g.end; i++) ok[i] = false; });
  return ok;
}

async function pdfFacts(doc, pages, bytes, password) {
  const facts = { annots: [], hiddenText: [], forms: [], attachments: [], outline: [], hiddenLayers: [], info: {}, xmp: false, js: 0, versions: 1, droppedWords: [] };
  try { const meta = await doc.getMetadata(); facts.info = (meta && meta.info) || {}; facts.xmp = !!(meta && meta.metadata); } catch (e) { /* no properties */ }
  pages.forEach(p => {
    for (const a of p.annots) {
      facts.annots.push({ page: p.index + 1, subtype: a.subtype, contents: (a.contentsObj && a.contentsObj.str) || a.contents || '', author: (a.titleObj && a.titleObj.str) || '', url: a.url || '', rect: a.rect });
    }
    for (const g of p.groups) facts.hiddenText.push({ page: p.index + 1, text: g.text, cls: g.cls });
  });
  try { const f = await doc.getFieldObjects(); if (f) for (const [name, arr] of Object.entries(f)) { const v = arr && arr.find(x => x.value != null && x.value !== ''); facts.forms.push({ name, value: v ? v.value : '' }); } } catch (e) { /* no form */ }
  try { const at = await doc.getAttachments(); if (at) facts.attachments = Object.values(at).map(a => a.filename || 'attachment'); } catch (e) { /* none */ }
  try {
    const walk = (items, out) => { for (const it of items || []) { out.push(it.title); walk(it.items, out); } return out; };
    facts.outline = walk(await doc.getOutline(), []).filter(Boolean);
  } catch (e) { /* none */ }
  try { const js = await doc.getJSActions(); facts.js = js ? Object.keys(js).length : 0; } catch (e) { /* none */ }
  try {
    const oc = await doc.getOptionalContentConfig();
    if (oc && oc.getGroups) { const g = oc.getGroups(); if (g) for (const grp of Object.values(g)) if (grp && grp.visible === false) facts.hiddenLayers.push(grp.name || 'unnamed layer'); }
  } catch (e) { /* none */ }
  const v = NU.pdfVersionEnds(bytes);
  facts.versions = Math.max(1, v.versions);
  if (v.versions > 1) {
    const latest = pages.map(p => p.text.text).join('\n');
    const dropped = [], lines = [];
    for (const end of v.ends.slice(0, -1).slice(-3)) {
      try {
        const old = await openPdfJs(bytes.slice(0, end), password);
        let t = '';
        for (let i = 0; i < Math.min(old.numPages, 60); i++) { const pg = await old.getPage(i + 1); const tc = await pg.getTextContent(); t += NU.buildPageText(tc.items).text + '\n'; }
        const fresh = NU.wordsDropped(t, latest);
        for (const w of fresh) if (!dropped.includes(w)) dropped.push(w);
        // The lines of the earlier version those words sat on, for context.
        for (const line of t.split('\n')) if (fresh.some(w => line.includes(w)) && !lines.includes(line.trim())) lines.push(line.trim());
        old.destroy();
      } catch (e) { /* an earlier version that cannot be opened on its own */ }
    }
    facts.droppedWords = dropped;
    facts.droppedLines = lines.slice(0, 6);
    facts.versionEnds = v.ends;
  }
  facts.encrypted = !!password || /\/Encrypt\b/.test(NU.latin1(bytes.subarray(Math.max(0, bytes.length - 4096))));
  return facts;
}

async function readPdf(d, onProgress) {
  let doc;
  try { doc = await openPdfJs(d.bytes, d.password); }
  catch (e) {
    if (e && e.name === 'PasswordException') {
      d.state = 'locked';
      d.problem = e.code === 2 ? 'That password did not open it. Check it and try again.' : 'This PDF is locked with a password. Type it here to open it; it stays on this device.';
      return;
    }
    // A file cut short or with a broken table of contents: rebuild it from
    // the complete parts and keep whatever pages survived.
    const r = NU.rescuePdf(d.bytes);
    if (r) { try { doc = await openPdfJs(r.bytes); d.bytes = r.bytes; d.rescued = r; } catch (e2) { doc = null; } }
    if (!doc) {
      d.state = 'failed';
      d.problem = 'This PDF could not be read: ' + plainError(e) + ' Nothing in it could be rescued.';
      return;
    }
    d.notes = (d.notes || []).concat('This PDF was cut short or damaged. Its table of contents was rebuilt and ' + plural(r.pages, 'page was', 'pages were') + ' rescued; anything after the damage is lost, so check it against the original.');
  }
  d.pdf = doc;
  d.numPages = doc.numPages;
  d.pages = [];
  for (let i = 0; i < doc.numPages; i++) {
    try { d.pages.push(await readPdfPage(doc, i, true, doc.numPages > 60 ? 0.75 : 1)); }
    catch (e) { d.pages.push({ index: i, w: 595, h: 842, text: { text: '', boxes: [], lines: [] }, words: [], classes: [], groups: [], annots: [], failed: true, view: null }); }
    d.progress = (i + 1) / doc.numPages;
    if (onProgress) onProgress(d);
    if (i % 3 === 2) await nextFrame();
  }
  d.scanPages = d.pages.filter(p => !p.failed && !p.text.text.trim()).length;
  d.failedPages = d.pages.filter(p => p.failed).length;
  d.facts = await pdfFacts(doc, d.pages, d.bytes, d.password);
  d.inventory = NU.pdfInventoryItems(d.facts);
  // Areas someone marked for redaction in another program but never applied become boxes.
  d.pages.forEach(p => p.annots.filter(a => a.subtype === 'Redact' && a.rect).forEach(a => d.boxes.push({ id: 'b' + (++S.seq), page: p.index, rect: a.rect.slice(), source: 'marked' })));
  if (d.scanPages) d.notes = (d.notes || []).concat(d.scanPages === d.numPages ? 'This is a scan: its pages are pictures, so there are no words to find. Draw boxes over anything to take out.' : plural(d.scanPages, 'page is a picture', 'pages are pictures') + ' with no words to find. Draw boxes on ' + (d.scanPages === 1 ? 'it' : 'them') + '.');
  if (d.failedPages) d.notes = (d.notes || []).concat(plural(d.failedPages, 'page') + ' could not be read; ' + (d.failedPages === 1 ? 'it' : 'they') + ' will be rebuilt as a picture if it can be drawn, or left out.');
}

/* --- Word --- */

async function readDocx(d) {
  try { d.entries = await NU.unzip(d.bytes); }
  catch (e) { d.state = 'failed'; d.problem = 'This Word file could not be opened: ' + plainError(e); return; }
  if (d.entries.rescued) d.notes = ['This file was cut short. It was read from the parts that survived; check the sealed copy against the original.'];
  if (!d.entries.some(e => e.name === 'word/document.xml')) { d.state = 'failed'; d.problem = 'This zip is not a Word document (it has no word/document.xml inside).'; return; }
  const inv = NU.docxInventory(d.entries);
  d.inventory = inv.items;
  d.numPages = 1;
}

/* --- Excel --- */

async function readXlsx(d) {
  try { d.entries = await NU.unzip(d.bytes); }
  catch (e) { d.state = 'failed'; d.problem = 'This workbook could not be opened: ' + plainError(e); return; }
  if (d.entries.rescued) d.notes = ['This file was cut short. It was read from the parts that survived; check the sealed copy against the original.'];
  try { const inv = NU.xlsxInventory(d.entries); d.inventory = inv.items; NU.xlsxRead(d.entries); }
  catch (e) { d.state = 'failed'; d.problem = plainError(e); return; }
  d.numPages = 1;
}

function xlsxFinds(d) {
  const res = NU.xlsxFindList(d.entries, S.rules, findOpts());
  d.book = res.book;
  d.finds = res.list.map(f => Object.assign(f, { page: 0 }));
}

/* --- Pictures --- */

async function readImage(d) {
  const type = { png: 'image/png', jpeg: 'image/jpeg', webp: 'image/webp', gif: 'image/gif' }[d.kind];
  try { d.img = await createImageBitmap(new Blob([d.bytes], { type })); }
  catch (e) { d.state = 'failed'; d.problem = 'This picture could not be drawn by the browser; it may be damaged.'; return; }
  d.w = d.img.width; d.h = d.img.height;
  d.numPages = 1;
  d.notes = ['Pictures have no words to search. Drag boxes over anything to take out; the copy you get back also loses the hidden camera details.'];
  const head = NU.latin1(d.bytes.subarray(0, Math.min(d.bytes.length, 65536)));
  d.inventory = [];
  if (/Exif/.test(head)) d.inventory.push({ id: 'exif', label: 'Camera details', detail: 'Hidden details from the camera or phone' + (/GPS/.test(head) ? ', possibly including where it was taken' : '') + '. The sealed copy is drawn afresh, so none of them come with it.', risk: /GPS/.test(head) ? 'high' : 'low', samples: [], count: 1 });
  if (/tEXt|iTXt|eXIf/.test(head) && d.kind === 'png') d.inventory.push({ id: 'pngtext', label: 'Notes saved in the picture', detail: 'Text saved inside the PNG by the program that made it. The sealed copy leaves it behind.', risk: 'low', samples: [], count: 1 });
}

/* --- What to take out --- */

function padBox(b, pad) { return [b[0] - pad, b[1] - pad, b[2] + pad, b[3] + pad]; }

function computeFinds(d) {
  d.finds = [];
  d.rows = [];
  if (d.state !== 'ready') return;
  const rules = S.rules;
  if (d.kind === 'pdf') {
    let prevCols = null;
    d.pages.forEach((p, pi) => {
      if (!p.text || !p.text.text) return;
      for (const f of NU.findAll(p.text.text, findOpts(p.text))) {
        d.finds.push({ key: pi + '|' + f.start + '|' + f.end + '|' + f.kind, kind: f.kind, why: f.why, text: f.text, page: pi, start: f.start, end: f.end, rects: NU.boxesForRange(p.text, f.start, f.end) });
      }
      for (const g of p.groups.filter(g => g.cls === 'covered')) {
        d.finds.push({ key: pi + '|' + g.start + '|' + g.end + '|covered', kind: 'covered', why: 'Already under a box, but the words were still in the file', text: g.text, page: pi, start: g.start, end: g.end, rects: [padBox(g.box, 1)] });
      }
      const cf = NU.columnFinder(p.text, prevCols);
      if (cf.columns.length) prevCols = cf.columns;
      const st = NU.findStatementRows(p.text.text, cf);
      st.rows.forEach(r => {
        const key = 'row|' + pi + '|' + r.line;
        const ruleHide = !(rules.statementKeep || []).some(k => r.description.toLowerCase().includes(k.toLowerCase())) && (rules.statement === 'all' || (rules.statement === 'spending' && r.direction !== 'in'));
        const hide = d.picks[key] != null ? d.picks[key] : ruleHide;
        const row = Object.assign({}, r, { key, page: pi, hide });
        d.rows.push(row);
        if (hide) {
          let rects = NU.boxesForRange(p.text, r.start, r.end);
          for (const x of r.extra) rects = rects.concat(NU.boxesForRange(p.text, x.start, x.end));
          d.finds.push({ key, kind: 'txn', why: r.direction === 'in' ? 'Money in' : (r.direction === 'out' ? 'Money out: what it was spent on' : 'A payment'), text: r.description + (r.extra.length ? ' ' + r.extra.map(x => x.text).join(' ') : ''), page: pi, start: r.start, end: r.end, rects, row: true, amount: r.amount, date: r.date });
        }
      });
    });
  } else if (d.kind === 'docx') {
    d.finds = NU.docxFindList(d.entries, rules, findOpts()).map(f => Object.assign(f, { page: 0 }));
    d.readParts = NU.docxReadParts(d.entries, rules);
  } else if (d.kind === 'xlsx' && typeof xlsxFinds === 'function') {
    xlsxFinds(d);
  }
  // Boxes drawn once "on every page" become boxes on each matching page.
  d.templateBoxes = [];
  if (d.kind === 'pdf') for (const t of rules.templates) {
    if (t.file && t.file !== d.name) continue;
    for (const pn of NU.parsePageList(t.pages, d.numPages)) {
      const p = d.pages[pn - 1];
      if (!p || !p.view) continue;
      const vr = NU.templateRect(t, p.w, p.h);
      const a = p.view.convertToPdfPoint(vr[0], p.h - vr[1]), b = p.view.convertToPdfPoint(vr[2], p.h - vr[3]);
      d.templateBoxes.push({ id: 't' + pn + '|' + rules.templates.indexOf(t), page: pn - 1, rect: [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])], source: 'template', tpl: rules.templates.indexOf(t) });
    }
  }
}

function activeFinds(d) { return d.finds.filter(f => !d.off.has(f.key)); }
function allBoxes(d) { return d.boxes.concat(d.templateBoxes || []); }

// Everything that will be covered on each page of a document.
function pagePlan(d) {
  const plan = Array.from({ length: d.numPages || 1 }, () => ({ rects: [], finds: [] }));
  for (const f of activeFinds(d)) if (plan[f.page || 0]) { plan[f.page || 0].rects.push(...f.rects); plan[f.page || 0].finds.push(f); }
  for (const b of allBoxes(d)) if (plan[b.page]) plan[b.page].rects.push(b.rect);
  return plan;
}

function docCounts(d) {
  const act = activeFinds(d);
  const boxes = allBoxes(d).length;
  return { finds: act.length, boxes, total: act.length + boxes, off: d.finds.length - act.length, extras: (d.inventory || []).filter(i => extraOn(i.id) || ALWAYS[i.id] != null).length };
}
