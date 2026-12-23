/* ---------- Sealing: make the redacted copies and prove them ---------- */

const KEEP_PAGE_KEYS = ['Type', 'Parent', 'MediaBox', 'CropBox', 'BleedBox', 'TrimBox', 'ArtBox', 'Rotate', 'Resources', 'Contents', 'UserUnit', 'Group', 'Annots'];

function canvasBlob(canvas, type, q) {
  return new Promise((res, rej) => canvas.toBlob(b => b ? res(b) : rej(new Error('The page picture could not be made.')), type, q));
}

// Prepare the original for copying: forms written onto the page, comments and
// markup taken off, so what is copied is only what you can see.
async function cleanSource(d, PDFLib) {
  let src;
  try { src = await PDFLib.PDFDocument.load(d.bytes, { updateMetadata: false, throwOnInvalidObject: false }); }
  catch (e) { return null; }
  const ex = S.rules.extras;
  try {
    const form = src.getForm();
    if (form.getFields().length) { if (ex.forms === 'flatten') form.flatten({ updateFieldAppearances: true }); }
  } catch (e) { /* a form that cannot be flattened: those pages are rebuilt as pictures instead */ d.formTrouble = true; }
  const { PDFName, PDFArray } = PDFLib;
  for (const page of src.getPages()) {
    const annots = page.node.lookup(PDFName.of('Annots'));
    if (!(annots instanceof PDFArray)) continue;
    const keep = [];
    for (let i = 0; i < annots.size(); i++) {
      const ref = annots.get(i);
      const a = annots.lookup(i);
      const sub = a && a.get && a.get(PDFName.of('Subtype'));
      const name = sub ? sub.toString().replace('/', '') : '';
      if (name === 'Link') {
        // Only web links survive; jumps to other pages would drag those pages
        // (and the words being taken out of them) along into the copy.
        const act = a.lookup(PDFName.of('A'));
        const isWeb = act && act.get && String(act.get(PDFName.of('S'))) === '/URI';
        if (!ex.links && isWeb) { a.delete(PDFName.of('Dest')); a.delete(PDFName.of('P')); keep.push(ref); }
        continue;
      }
      if (name === 'Widget') { if (ex.forms === 'keep') keep.push(ref); continue; }
      if (name === 'Redact' || name === 'FileAttachment') continue;
      if (NU.MARKUP.includes(name) && !ex.comments) keep.push(ref);
    }
    // Kept annotations must not point at other pages, fields or replies, or
    // copying this page would copy those too.
    for (const ref of keep) {
      const a = src.context.lookup(ref);
      if (!a || !a.delete) continue;
      for (const k of ['P', 'Parent', 'Popup', 'IRT', 'Dest']) a.delete(PDFName.of(k));
    }
    if (keep.length) page.node.set(PDFName.of('Annots'), src.context.obj(keep)); else page.node.delete(PDFName.of('Annots'));
  }
  return src;
}

function linkHoldsRemoved(url, removed) {
  let u = String(url || '');
  try { u = decodeURIComponent(u); } catch (e) { /* keep it as written */ }
  u = u.toLowerCase();
  return removed.some(r => r.text && r.text.length > 3 && u.includes(r.text.toLowerCase()));
}

async function sealPdf(d, onStep) {
  const { pdfjs, PDFLib } = await libs();
  const ex = S.rules.extras, q = S.rules.quality, style = S.rules.style;
  const plan = pagePlan(d);
  const removed = activeFinds(d).map(f => ({ text: f.text, kind: f.kind }));
  const src = d.encrypted || d.password ? null : await cleanSource(d, PDFLib);
  // pdf.js draws the rebuilt pages from the cleaned copy when there is one.
  let drawDoc = d.pdf;
  if (src) { try { drawDoc = await openPdfJs(await src.save({ useObjectStreams: false })); } catch (e) { drawDoc = d.pdf; } }
  const out = await PDFLib.PDFDocument.create({ updateMetadata: false });
  const font = await out.embedFont(PDFLib.StandardFonts.Helvetica);
  const charset = new Set(font.getCharacterSet());
  let rebuilt = 0;
  const log = [];
  for (let i = 0; i < d.numPages; i++) {
    const p = d.pages[i];
    const pl = plan[i];
    const hiddenWords = p.groups && p.groups.some(g => g.cls !== 'covered');
    // Switched-off layers would show on a copied page (the copy has no layer
    // settings), so a file with hidden layers has every page rebuilt.
    const layers = ex.layers && d.facts && d.facts.hiddenLayers && d.facts.hiddenLayers.length;
    const raster = !src || pl.rects.length > 0 || ex.flattenAll || (ex.rebuildHidden && hiddenWords) || p.failed || d.formTrouble || layers;
    if (onStep) onStep(i, d.numPages);
    if (!raster) {
      const [copy] = await out.copyPages(src, [i]);
      for (const k of copy.node.keys()) if (!KEEP_PAGE_KEYS.includes(k.toString().replace('/', ''))) copy.node.delete(k);
      out.addPage(copy);
      continue;
    }
    let page;
    try { page = await drawDoc.getPage(i + 1); } catch (e) { log.push({ where: 'page ' + (i + 1), kind: 'page', why: 'Left out: the page could not be drawn', text: '' }); continue; }
    const scale = q.dpi / 72;
    const canvas = document.createElement('canvas');
    const v1 = page.getViewport({ scale: 1 });
    const maxSide = 7000;
    const s = Math.min(scale, maxSide / Math.max(v1.width, v1.height));
    const { view, ctx } = await renderToCanvas(page, s, canvas, true);
    ctx.fillStyle = style.fill === 'white' ? '#fff' : '#000';
    for (const r of pl.rects) {
      const v = toViewRect(view, r);
      ctx.fillRect(Math.floor(v[0]), Math.floor(v[1]), Math.ceil(v[2] - v[0]) + 1, Math.ceil(v[3] - v[1]) + 1);
    }
    if (style.label) {
      ctx.fillStyle = style.fill === 'white' ? '#000' : '#fff';
      for (const f of pl.finds) {
        const v = toViewRect(view, f.rects[0]);
        const hgt = v[3] - v[1];
        ctx.font = '600 ' + Math.max(6, hgt * 0.62) + 'px sans-serif';
        const label = '[' + kindShort(f.kind) + ']';
        ctx.save(); ctx.beginPath(); ctx.rect(v[0], v[1], v[2] - v[0], hgt); ctx.clip();
        ctx.fillText(label, v[0] + 2, v[3] - hgt * 0.25);
        ctx.restore();
      }
    }
    const png = q.format === 'png';
    const blob = await canvasBlob(canvas, png ? 'image/png' : 'image/jpeg', q.jpegQuality);
    const imgBytes = new Uint8Array(await blob.arrayBuffer());
    const img = png ? await out.embedPng(imgBytes) : await out.embedJpg(imgBytes);
    canvas.width = canvas.height = 0;
    const W = v1.width, H = v1.height;
    const np = out.addPage([W, H]);
    np.drawImage(img, { x: 0, y: 0, width: W, height: H });
    // Write back the words still visible, invisibly, so the page can be searched.
    if (p.text && p.text.text) {
      const covered = NU.charsCovered(p.text, pl.rects);
      const runs = NU.keptRuns(p.text, covered, inkOkChars(p));
      const key = np.node.newFontDictionary(font.name, font.ref);
      const ops = [];
      runs.forEach((r, ri) => {
        // A kept word followed, after only a space, by another kept word gets
        // a real space after it, so text pulled out of the page reads as words.
        const nx = runs[ri + 1];
        const spaceAfter = nx && nx.first > r.last + 1 && !/\S/.test(p.text.text.slice(r.last + 1, nx.first));
        const txt = Array.from(r.text).map(ch => charset.has(ch.codePointAt(0)) ? ch : (/\s/.test(ch) ? ' ' : '')).join('').replace(/\s+/g, ' ').trim();
        if (!txt) return;
        // Work in the page's own coordinates, then turn into the rebuilt
        // page's, so turned pages get words running the right way.
        const size = r.size || Math.max(1, (r.box[3] - r.box[1]) / 1.16);
        const o = v1.convertToViewportPoint(r.box[0], r.box[1] + size * 0.24);
        const e2 = v1.convertToViewportPoint(r.box[2], r.box[1] + size * 0.24);
        const dx = e2[0] - o[0], dy = -(e2[1] - o[1]);
        const len = Math.hypot(dx, dy) || 1;
        const cos = dx / len, sin = dy / len;
        const natural = font.widthOfTextAtSize(txt, size) || 1;
        ops.push(PDFLib.beginText(), PDFLib.setFontAndSize(key, size), PDFLib.setTextRenderingMode(PDFLib.TextRenderingMode.Invisible),
          PDFLib.setCharacterSqueeze(Math.max(10, Math.min(400, 100 * len / natural))), PDFLib.setTextMatrix(cos, sin, -sin, cos, o[0], H - o[1]),
          PDFLib.showText(font.encodeText(spaceAfter ? txt + ' ' : txt)), PDFLib.endText());
      });
      if (ops.length) np.pushOperators(...ops);
    }
    rebuilt++;
    page.cleanup();
    await nextFrame();
  }
  if (drawDoc !== d.pdf) drawDoc.destroy();
  // Links that point at something being removed are taken off.
  if (!ex.links) for (const pg of out.getPages()) {
    const { PDFName, PDFArray, PDFDict } = PDFLib;
    const annots = pg.node.lookup(PDFName.of('Annots'));
    if (!(annots instanceof PDFArray)) continue;
    const keep = [];
    for (let i = 0; i < annots.size(); i++) {
      const a = annots.lookup(i);
      const act = a && a.lookup && a.lookup(PDFName.of('A'));
      const uri = act instanceof PDFDict ? act.lookup(PDFName.of('URI')) : null;
      const url = uri ? (uri.decodeText ? uri.decodeText() : uri.toString()) : '';
      if (url && linkHoldsRemoved(url, removed)) continue;
      keep.push(annots.get(i));
    }
    if (keep.length) pg.node.set(PDFName.of('Annots'), out.context.obj(keep)); else pg.node.delete(PDFName.of('Annots'));
  }
  const bytes = await out.save({ useObjectStreams: true });
  for (const f of activeFinds(d)) log.push({ where: 'page ' + (f.page + 1), kind: f.kind, why: f.why, text: f.text });
  for (const b of allBoxes(d)) log.push({ where: 'page ' + (b.page + 1), kind: b.source === 'marked' ? 'covered' : 'box', why: b.source === 'marked' ? 'Marked for redaction in another program' : (b.source === 'template' ? 'A box on every page' : 'A box drawn by hand'), text: '' });
  return { bytes, rebuilt, pages: d.numPages, log, removed };
}

async function sealDocx(d) {
  const skip = new Set(d.finds.filter(f => d.off.has(f.key)).map(f => f.key));
  const res = NU.docxRedact(d.entries, S.rules, findOpts(), skip);
  const bytes = await NU.zip(res.entries);
  return { bytes, log: res.log, removed: res.log.map(l => ({ text: l.text, kind: l.kind })), counts: res.counts };
}

async function sealXlsx(d) {
  const skip = new Set(d.finds.filter(f => d.off.has(f.key)).map(f => f.key));
  const res = NU.xlsxRedact(d.entries, S.rules, findOpts(), skip);
  const bytes = await NU.zip(res.entries);
  return { bytes, log: res.log, removed: res.log.map(l => ({ text: l.text, kind: l.kind })), xcounts: res.counts };
}

async function sealImage(d) {
  const c = document.createElement('canvas');
  c.width = d.w; c.height = d.h;
  const ctx = c.getContext('2d');
  ctx.drawImage(d.img, 0, 0);
  ctx.fillStyle = S.rules.style.fill === 'white' ? '#fff' : '#000';
  for (const b of allBoxes(d)) {
    const r = b.rect;
    ctx.fillRect(Math.floor(Math.min(r[0], r[2])), Math.floor(Math.min(r[1], r[3])), Math.ceil(Math.abs(r[2] - r[0])) + 1, Math.ceil(Math.abs(r[3] - r[1])) + 1);
  }
  const type = d.kind === 'jpeg' ? 'image/jpeg' : 'image/png';
  const blob = await canvasBlob(c, type, 0.92);
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const preview = c.toDataURL('image/jpeg', 0.7);
  c.width = c.height = 0;
  return { bytes, log: allBoxes(d).map(() => ({ where: 'picture', kind: 'box', why: 'A box drawn by hand', text: '' })), removed: [], preview, ext: d.kind === 'jpeg' ? '.jpg' : '.png' };
}

// Read the finished file back the way a stranger would and look for anything
// that was meant to go.
async function proveFile(d, res) {
  let text = '';
  let leftovers = [];
  const pageTexts = [];
  if (d.kind === 'pdf') {
    const doc = await openPdfJs(res.bytes);
    const pages = [];
    for (let i = 0; i < doc.numPages; i++) {
      const pg = await doc.getPage(i + 1);
      const tc = await pg.getTextContent();
      const pt = NU.buildPageText(tc.items).text;
      pageTexts.push(pt);
      text += pt + '\n';
      try { for (const a of (await pg.getAnnotations()) || []) if (a.url) text += '\n' + a.url; } catch (e) { /* none */ }
      pages.push(pg);
    }
    try { const meta = await doc.getMetadata(); text += '\n' + Object.values((meta && meta.info) || {}).filter(v => typeof v === 'string').join('\n'); } catch (e) { /* none */ }
    const pv = h('canvas');
    try { await renderToCanvas(pages[0], 280 / pages[0].getViewport({ scale: 1 }).width, pv, true); res.previewCanvas = pv; } catch (e) { /* no preview */ }
    res.outPages = doc.numPages;
    doc.destroy();
  } else if (d.kind === 'docx') {
    const back = await NU.unzip(res.bytes);
    text = NU.docxAllText(back);
    leftovers = NU.docxInventory(back).items.filter(i => i.risk === 'high');
  } else if (d.kind === 'xlsx') {
    const back = await NU.unzip(res.bytes);
    text = NU.xlsxAllTextFrom(back);
    leftovers = NU.xlsxInventory(back).items.filter(i => i.risk === 'high');
  }
  const proof = NU.proveGone(res.removed || [], text);
  // Say which page anything found again is on.
  for (const l of proof.left) l.pages = pageTexts.map((t, i) => NU.proveGone([l], t).left.length ? i + 1 : 0).filter(Boolean);
  return { proof, leftovers };
}

async function sealAll() {
  if (S.busy) return;
  const ready = S.docs.filter(d => d.state === 'ready');
  if (!ready.length) return;
  S.busy = true;
  renderSealSummary();
  const box = $('#results');
  box.textContent = '';
  box.dataset.state = 'working';
  const bar = h('i');
  const status = h('p', { class: 'hint' }, 'Starting...');
  box.append(h('div', { class: 'progress', role: 'progressbar', 'aria-label': 'Sealing progress' }, bar), status);
  const results = [];
  let done = 0;
  const totalPages = ready.reduce((s, d) => s + (d.numPages || 1), 0);
  try {
    for (const d of ready) {
      let res;
      const step = (i, n) => { status.textContent = 'Sealing ' + d.name + ', page ' + (i + 1) + ' of ' + n; bar.style.width = Math.round((done + i) / totalPages * 100) + '%'; };
      status.textContent = 'Sealing ' + d.name;
      await nextFrame();
      try {
        if (d.kind === 'pdf') res = await sealPdf(d, step);
        else if (d.kind === 'docx') res = await sealDocx(d);
        else if (d.kind === 'xlsx') res = await sealXlsx(d);
        else res = await sealImage(d);
        status.textContent = 'Reading ' + d.name + ' back to check it';
        const chk = await proveFile(d, res);
        res.proof = chk.proof; res.leftovers = chk.leftovers;
      } catch (e) {
        res = { error: plainError(e) };
      }
      res.doc = d;
      res.name = NU.outputName(d.name, 'redacted');
      if (res.ext) res.name = res.name.replace(/\.[^.]+$/, '') + res.ext;
      results.push(res);
      done += d.numPages || 1;
      bar.style.width = Math.round(done / totalPages * 100) + '%';
    }
  } finally {
    S.busy = false;
  }
  const left = results.reduce((s, r) => s + (r.proof ? r.proof.left.length : 0), 0);
  S.sealed = { results, left, kept: results.some(r => r.leftovers && r.leftovers.length) };
  showResults(results);
  renderSealSummary();
  renderStatus();
}

function logRows() {
  const rows = [];
  for (const r of (S.sealed && S.sealed.results) || []) for (const l of r.log || []) rows.push(Object.assign({ file: r.doc.name }, l));
  return rows;
}

const sentence = s => s.charAt(0).toUpperCase() + s.slice(1);

function showResults(results) {
  const box = $('#results');
  box.textContent = '';
  box.dataset.state = 'done';
  const ok = results.filter(r => !r.error);
  // The record also lists link addresses cleared from behind the words, and
  // pages that had to be left out. Neither is one of the things you marked.
  const isLink = l => l.where === 'link address';
  const removedTotal = ok.reduce((s, r) => s + (r.log || []).filter(l => !isLink(l) && l.kind !== 'page').length, 0);
  const linksTotal = ok.reduce((s, r) => s + (r.log || []).filter(isLink).length, 0);
  const kept = ok.filter(r => r.leftovers && r.leftovers.length).length;
  const left = ok.reduce((s, r) => s + (r.proof ? r.proof.left.length : 0), 0);
  const checked = ok.reduce((s, r) => s + (r.proof ? r.proof.checked : 0), 0);
  box.append(h('p', { class: 'done-line' }, left ? left + ' detail' + (left === 1 ? ' is' : 's are') + ' still readable. Look below before sending.' : plural(ok.length, 'sealed copy', 'sealed copies') + ' ready. ' + plural(removedTotal, 'thing') + ' taken out, ' + (kept ? plural(kept, 'file') + ' still carrying extras you kept.' : 'nothing left underneath.')));
  box.append(h('p', { class: 'done-next' }, left
    ? 'Each copy was read back and searched for the ' + plural(checked, 'different detail') + ' that came out. Where something was found again, it is named below: add it under "Words to take out" (or draw a box over it) and seal again before sending.'
    : 'Each copy was read back the way anyone who receives it could read it, and searched for the ' + plural(checked, 'different detail') + ' that came out. ' + (linksTotal ? plural(linksTotal, 'link address', 'link addresses') + ' behind the words held the same details, so ' + (linksTotal === 1 ? 'it was' : 'they were') + ' cleared too. ' : '') + 'Send these copies and keep your originals somewhere safe.'));
  for (const r of results) {
    const d = r.doc;
    if (r.error) { box.append(h('div', { class: 'res' }, h('div'), h('div', null, h('h3', null, d.name), h('p', { class: 'res-left' }, 'This one could not be sealed: ' + r.error)))); continue; }
    const pic = h('div', { class: 'res-pic' });
    if (r.previewCanvas) pic.append(r.previewCanvas);
    else if (r.preview) pic.append(h('img', { src: r.preview, alt: 'The sealed picture' }));
    else pic.append(h('span', { class: 'doc-ico', 'aria-hidden': 'true' }, d.kind === 'docx' ? 'W' : 'X'));
    const facts = [];
    facts.push(fmtBytes(d.size) + ' before, ' + fmtBytes(r.bytes.length) + ' now');
    if (d.kind === 'pdf') facts.push(r.rebuilt ? plural(r.rebuilt, 'page') + ' rebuilt, ' + (r.pages - r.rebuilt) + ' kept exactly' : 'every page kept exactly');
    if (d.kind === 'xlsx' && r.xcounts) {
      const c = r.xcounts;
      const bits = [];
      if (c.cells) bits.push(plural(c.cells, 'cell') + ' redacted');
      if (c.emptied) bits.push(plural(c.emptied, 'hidden cell') + ' emptied');
      if (c.comments) bits.push('comments removed');
      if (c.properties) bits.push('properties cleared');
      if (bits.length) facts.push(sentence(bits.join(', ')));
    }
    if (d.kind === 'docx' && r.counts) {
      const c = r.counts;
      const bits = [];
      if (c.changes) bits.push('tracked changes accepted');
      if (c.comments) bits.push('comments removed');
      if (c.hidden) bits.push(plural(c.hidden, 'hidden run') + ' removed');
      if (c.properties) bits.push('properties cleared');
      if (bits.length) facts.push(sentence(bits.join(', ')));
    }
    const leftHere = r.proof ? r.proof.left : [];
    const bare = !(r.log || []).length, extrasKept = !!(r.leftovers && r.leftovers.length);
    const stamp = h('span', { class: 'stamp thump' + (leftHere.length ? ' bad' : (extrasKept || bare ? ' plain' : '')) }, leftHere.length ? 'STILL READABLE' : (extrasKept ? 'EXTRAS KEPT' : (bare ? 'NOTHING MARKED' : 'NOTHING UNDERNEATH')));
    const proofText = r.proof && r.proof.checked ? (leftHere.length ? 'Found again: ' + leftHere.map(x => '"' + x.text + '"' + (x.pages && x.pages.length ? ' on page ' + x.pages.join(', ') : '')).join('; ') : 'Searched for ' + plural(r.proof.checked, 'different detail') + ': none found.') : (bare ? 'Nothing was marked in this one, so everything it says or shows is still readable.' : (d.kind === 'pdf' || d.kind === 'docx' || d.kind === 'xlsx' ? 'What you boxed held no words to search for; the boxes are painted into the page.' : 'A picture has no words to search; the boxes are painted into it.'));
    const actions = h('div', { class: 'actions' },
      h('button', { type: 'button', class: leftHere.length ? 'dl ghost' : 'dl', onclick: () => { download(r.bytes, r.name, mimeFor(d)); toast('Saved ' + r.name + (leftHere.length ? ', with details still readable' : '')); } }, (leftHere.length ? 'Save anyway: ' : 'Save ') + r.name));
    box.append(h('div', { class: 'res' }, pic, h('div', null,
      h('h3', null, r.name),
      h('p', { class: 'facts' }, facts.join('. ') + '.'),
      h('p', { class: 'proof' }, stamp, h('span', null, proofText)),
      r.leftovers && r.leftovers.length ? h('p', { class: 'res-left' }, 'Still in this file: ' + r.leftovers.map(x => x.label.toLowerCase()).join(', ') + '. Tick them in "What else is in the file?" and seal again.') : null,
      actions)));
  }
  if (ok.length) {
    box.append(h('div', { class: 'bundle' },
      h('p', null, 'Everything in one go'),
      ok.length > 1 ? h('button', { type: 'button', class: 'dl', onclick: saveZip }, 'Save all as a zip') : null,
      h('button', { type: 'button', class: 'dl ghost', onclick: saveLog }, 'Save the record (CSV)'),
      h('button', { type: 'button', class: 'dl ghost', onclick: printRecord }, 'Print the record'),
      h('button', { type: 'button', class: 'dl ghost', onclick: saveRules }, 'Save these choices for next time')));
    const note = NU.handoverNote(ok.map(r => ({ outName: r.name, log: r.log })), S.rules.purpose);
    const ta = h('textarea', { id: 'handover', rows: '4', 'aria-label': 'A note to send with the files' });
    ta.value = note;
    box.append(h('div', { class: 'handover' },
      h('label', { for: 'handover', class: 'set-label' }, 'A note to send with them'),
      h('p', { class: 'hint' }, 'It says what kind of thing was taken out, never the details themselves. Change it as you like.'),
      ta,
      h('button', { type: 'button', class: 'small-btn', onclick: () => copyText(ta.value) }, 'Copy the note')));
    ta.style.height = ta.scrollHeight + 4 + 'px';
  }
  if (!REDUCED()) $$('.stamp.thump', box).forEach((s, i) => { s.style.animationDelay = i * 70 + 'ms'; });
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied. Paste it into your email.'); }
  catch (e) {
    const ta = $('#handover');
    if (ta) { ta.focus(); ta.select(); try { document.execCommand('copy'); toast('Copied. Paste it into your email.'); } catch (e2) { toast('Select the note and copy it with your keyboard.'); } }
  }
}

// A one-page record to print or keep as a PDF: what went from each file,
// by kind and count, and the proof, never the removed details.
function printRecord() {
  const ok = S.sealed.results.filter(r => !r.error);
  const old = $('#printRecord');
  if (old) old.remove();
  const rec = h('section', { id: 'printRecord', class: 'print-record' },
    h('h2', null, 'Redaction record'),
    h('p', null, 'Made with Nothing underneath on ' + new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' }) + ', for: ' + (NU.PURPOSE_BY_ID[S.rules.purpose] || {}).short + '.'),
    ...ok.map(r => h('div', { class: 'pr-file' },
      h('h3', null, r.doc.name + ' → ' + r.name),
      h('p', null, fmtBytes(r.doc.size) + ' before, ' + fmtBytes(r.bytes.length) + ' after. ' + (r.proof && r.proof.checked ? (r.proof.left.length ? r.proof.left.length + ' removed detail(s) still readable.' : 'Read back and searched for ' + plural(r.proof.checked, 'removed detail') + ': none found.') : '')),
      h('ul', null, ...NU.summariseLog(r.log).map(k => h('li', null, k.label + ': ' + k.count))))),
    h('p', { class: 'hint' }, 'This record lists what kind of thing was taken out and where, not the details themselves.'));
  document.body.append(rec);
  document.body.classList.add('printing-record');
  const done = () => { document.body.classList.remove('printing-record'); window.removeEventListener('afterprint', done); };
  window.addEventListener('afterprint', done);
  try { window.print(); } catch (e) { done(); }
  setTimeout(done, 1500);
}

function mimeFor(d) {
  return { pdf: 'application/pdf', docx: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', xlsx: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', png: 'image/png', jpeg: 'image/jpeg' }[d.kind] || 'application/octet-stream';
}

async function saveZip() {
  // Copies with details still readable stay out of the zip; they can be saved one by one.
  const all = S.sealed.results.filter(r => !r.error);
  const ok = all.filter(r => !(r.proof && r.proof.left.length));
  if (!ok.length) { toast('Every copy still has something readable. Fix them and seal again first.'); return; }
  const used = new Set();
  const entries = ok.map(r => { let n = r.name; let k = 2; while (used.has(n)) n = r.name.replace(/(\.[^.]+)$/, ' ' + (k++) + '$1'); used.add(n); return { name: n, data: r.bytes, store: true }; });
  entries.push({ name: 'redaction record.csv', data: NU.utf8(NU.redactionLog(logRows(), !!$('#optLogText').checked)) });
  const z = await NU.zip(entries);
  download(z, 'sealed copies.zip', 'application/zip');
  toast('Saved sealed copies.zip with ' + plural(ok.length, 'file') + ' and the record' + (all.length > ok.length ? '; left out ' + plural(all.length - ok.length, 'copy', 'copies') + ' with details still readable' : ''));
}

function saveLog() {
  download(NU.redactionLog(logRows(), !!$('#optLogText').checked), 'redaction record.csv', 'text/csv');
  toast($('#optLogText').checked ? 'Saved the record, with the removed words in it: keep it private' : 'Saved the record: what kind of thing went where, never the thing itself');
}

function saveRules() {
  download(NU.rulesToJson(S.rules), 'nothing underneath choices.json', 'application/json');
  toast('Saved your choices. Drop the file on this page next time, or use it with the Python companion.');
}
