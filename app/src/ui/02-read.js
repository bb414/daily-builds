// ---------------------------------------------------------------- reading files in
let fileSeq = 0;
const IMAGE_TYPES = ['jpeg', 'png', 'gif', 'webp', 'avif'];

async function readAny(name, bytes) {
  const kind = M.sniff(bytes, name);
  if (kind.type === 'pdf') return readPdfFile(name, bytes);
  if (IMAGE_TYPES.indexOf(kind.type) >= 0) return readImageFile(name, bytes, kind.type);
  return { rejected: true, name, size: bytes.length, why: kind.why || 'Fold here cannot read this kind of file.' };
}

function boxOf(b) { return b ? [b.x, b.y, b.x + b.width, b.y + b.height] : null; }

async function readPdfFile(name, bytes, password) {
  const quick = M.pdfQuickFacts(bytes);
  const rec = { id: ++fileSeq, name, bytes, size: bytes.length, kind: 'pdf', notes: [], raster: false, doc: null, jsdoc: null, pages: [] };
  const PDFLib = await lib('pdflib');
  const pdfjs = await lib('pdfjs');
  // a locked file is unlocked on this device first, so its pages can be copied as they are
  let libBytes = bytes; let unlocked = null;
  if (quick.encrypted) {
    unlocked = await M.decryptPdf(bytes, password || '');
    if (unlocked.needsPassword) {
      return { rejected: true, needsPassword: true, name, bytes, size: bytes.length,
        why: password ? 'That password did not open it. Try again, or ask whoever sent it for an unlocked copy.' : 'This PDF needs a password to open. Type it below to lay it out; it is only used here, on this device.' };
    }
    if (unlocked.error && !unlocked.bytes && /printing off|certificate/.test(unlocked.error)) return { rejected: true, name, size: bytes.length, why: unlocked.error };
    if (unlocked.bytes) libBytes = unlocked.bytes;
  }
  let doc = null; let libErr = null;
  try { doc = await PDFLib.PDFDocument.load(libBytes, { ignoreEncryption: true, updateMetadata: false, throwOnInvalidObject: false }); } catch (e) { libErr = e; }
  let viewBytes = bytes;
  if (quick.cutShort && (!doc || doc.getPageCount() === 0)) {
    // an interrupted download: give it an ending and try again
    const fixed = M.repairCutShort(libBytes);
    if (fixed) {
      try { const again = await PDFLib.PDFDocument.load(fixed, { ignoreEncryption: true, updateMetadata: false, throwOnInvalidObject: false }); if (again.getPageCount() > 0) { doc = again; viewBytes = quick.encrypted ? bytes : fixed; } } catch (e) { libErr = e; }
    }
  }
  let jsdoc = null; let jsErr = null;
  try {
    jsdoc = await pdfjs.getDocument({ data: viewBytes.slice(), isEvalSupported: false, password: password || '', stopAtErrors: false }).promise;
  } catch (e) { jsErr = e; }
  if (jsErr && jsErr.name === 'PasswordException') {
    return { rejected: true, needsPassword: true, name, bytes, size: bytes.length,
      why: password ? 'That password did not open it. Try again, or ask whoever sent it for an unlocked copy.' : 'This PDF needs a password to open. Type it below to lay it out; it is only used here, on this device.' };
  }
  if (doc && doc.getPageCount() === 0 && !quick.cutShort && (!jsdoc || jsdoc.numPages === 0)) {
    return { rejected: true, name, size: bytes.length, why: 'This PDF has no pages in it. It may have been saved before anything was added.' };
  }
  const usable = doc && (!quick.encrypted || (unlocked && unlocked.bytes)) && doc.getPageCount() > 0;
  if (usable) {
    rec.doc = doc;
    rec.pages = doc.getPages().map((p) => ({
      media: boxOf(p.getMediaBox()), crop: boxOf(p.getCropBox()), trim: boxOf(p.getTrimBox()),
      rotate: ((p.getRotation().angle % 360) + 360) % 360, facts: {},
    }));
    if (jsdoc && jsdoc.numPages !== rec.pages.length) rec.notes.push({ bad: false, text: 'The file\'s page list and its pages disagree; ' + rec.pages.length + ' pages were found.' });
    if (unlocked && unlocked.bytes) {
      rec.notes.push({ bad: false, text: password
        ? 'Opened with the password you gave (' + unlocked.method + '). The print file is not locked, so keep it as carefully as the original.'
        : 'This PDF is locked against changes (it opens without a password but forbids editing). It can still be printed, so Fold here opens it just to lay it out: the text stays sharp and searchable.' });
    }
  } else if (jsdoc && jsdoc.numPages > 0) {
    // locked against changes, or damaged: print from detailed pictures of the pages
    rec.raster = true;
    for (let i = 1; i <= jsdoc.numPages; i += 1) {
      const pg = await jsdoc.getPage(i);
      const vp = pg.getViewport({ scale: 1 });
      rec.pages.push({ media: [0, 0, M.round(vp.width, 3), M.round(vp.height, 3)], crop: null, trim: null, rotate: 0, facts: {} });
    }
    rec.kind = 'raster';
    rec.notes.push({ bad: false, text: quick.encrypted
      ? 'This PDF is locked against changes (it opens without a password but forbids editing). It can still be printed, so Fold here prints it from detailed pictures of its pages (200 dots per inch): it will look the same, but the text cannot be searched in the print file.'
      : 'This PDF is damaged, so Fold here prints it from pictures of its pages (200 dots per inch). Check every page is there.' });
  } else {
    return { rejected: true, name, size: bytes.length, why: quick.cutShort
      ? 'This PDF is cut short (it stops part way, probably an interrupted download) and no pages could be rescued. Download it again.'
      : 'This PDF is too damaged to open. ' + (libErr ? 'It may not have finished downloading.' : '') };
  }
  rec.jsdoc = jsdoc;
  if (quick.cutShort) rec.notes.push({ bad: true, text: 'This file stops part way (it has no proper ending), probably an interrupted download. ' + rec.pages.length + (rec.pages.length === 1 ? ' page was' : ' pages were') + ' rescued: check nothing is missing.' });
  return rec;
}

async function readImageFile(name, bytes, type) {
  const rec = { id: ++fileSeq, name, size: bytes.length, kind: 'image', notes: [], pages: [], type: 'jpeg', bytes };
  let width; let height; let orientation = 1; let dpi = null;
  if (type === 'jpeg') {
    const info = M.jpegInfo(bytes);
    width = info.width; height = info.height; orientation = info.orientation; dpi = info.dpi;
    if (orientation !== 1) rec.notes.push({ bad: false, text: 'The camera saved this photo on its side with a note to turn it; it is turned the right way up.' });
  } else if (type === 'png') {
    const info = M.pngInfo(bytes);
    width = info.width; height = info.height; dpi = info.dpi; rec.type = 'png';
  }
  // the preview picture, exactly as stored (turning is done by the layout)
  let bitmap;
  try {
    bitmap = await createImageBitmap(new Blob([bytes]), { imageOrientation: 'none' });
  } catch (e) {
    try { bitmap = await createImageBitmap(new Blob([bytes])); } catch (e2) {
      return { rejected: true, name, size: bytes.length, why: 'This picture could not be opened. It may be damaged, or in a format this browser cannot show.' };
    }
  }
  if (type !== 'jpeg' && type !== 'png') {
    // GIF, WebP and AVIF are redrawn as PNG for the print file
    const c = document.createElement('canvas');
    c.width = bitmap.width; c.height = bitmap.height;
    c.getContext('2d').drawImage(bitmap, 0, 0);
    rec.bytes = new Uint8Array(await (await new Promise((r) => c.toBlob(r, 'image/png'))).arrayBuffer());
    rec.type = 'png';
    width = bitmap.width; height = bitmap.height;
  }
  if (!width || !height) { width = bitmap.width; height = bitmap.height; }
  // some browsers turn the picture anyway: then the preview is already the right way up
  rec.previewShown = orientation !== 1 && bitmap.width === (M.orientationTurn(orientation) % 180 ? height : width) && bitmap.width !== width;
  rec.bitmap = bitmap;
  rec.pages = [M.imagePage(width, height, orientation, dpi)];
  if (Math.max(width, height) < 900) rec.notes.push({ bad: false, text: 'This picture is small (' + width + ' x ' + height + ' pixels), so it will look soft printed large.' });
  return rec;
}

// ---------------------------------------------------------------- measuring pages (in the background)
// Text sizes come from pdf.js's text positions; whether a page is blank, and how near its edges
// anything is printed, from a small picture of the page.
const factQueue = [];
let factBusy = false;
function queueFacts(rec) { factQueue.push(rec); if (!factBusy) runFacts(); }
async function runFacts() {
  factBusy = true;
  while (factQueue.length) {
    const rec = factQueue.shift();
    if (S.files.indexOf(rec) < 0 && !rec.isSample) continue;
    for (let i = 0; i < rec.pages.length; i += 1) {
      try { await measurePage(rec, i); } catch (e) { /* a page that cannot be measured simply has no facts */ }
      if (i % 3 === 2) { scheduleRefresh(true); await pause(0); }
    }
    scheduleRefresh(true);
  }
  factBusy = false;
}

async function measurePage(rec, i) {
  const facts = rec.pages[i].facts;
  if (rec.kind === 'image') return;
  const thumb = await renderSource(rec, i, 240);
  if (thumb) Object.assign(facts, inkFacts(thumb.canvas));
  if (!rec.jsdoc) return;
  const pg = await rec.jsdoc.getPage(i + 1);
  const tc = await pg.getTextContent();
  const bySize = {};
  let chars = 0; let smallest = null;
  // running headers, footers and page numbers (top 4% or bottom 7% of an upright page) are not
  // what anyone reads the page for, so they are left out
  const vy0 = pg.view[1]; const vy1 = pg.view[3]; const vh = vy1 - vy0;
  const upright = (pg.rotate || 0) % 180 === 0;
  tc.items.forEach((it) => {
    const str = (it.str || '').replace(/\s+/g, '');
    if (!str) return;
    const t = it.transform;
    if (upright && vh > 0 && (t[5] < vy0 + 0.07 * vh || t[5] > vy1 - 0.04 * vh)) return;
    const size = Math.hypot(t[2], t[3]) || Math.abs(t[3]) || it.height;
    if (!(size > 1.5)) return;
    const key = Math.round(size * 2) / 2;
    bySize[key] = (bySize[key] || 0) + str.length;
    chars += str.length;
    // page numbers and other scraps are not reading text, so the smallest size counts words of four or more letters
    if (str.length >= 4 && (smallest === null || size < smallest)) smallest = size;
  });
  // the main text size only means something on a page with some real text (a slide has enough)
  if (chars >= 60) {
    let body = null; let best = 0;
    Object.keys(bySize).forEach((k) => { if (bySize[k] > best) { best = bySize[k]; body = Number(k); } });
    facts.body = body;
  }
  if (chars >= 20 && smallest !== null) facts.smallest = M.round(smallest, 2);
  facts.chars = chars;
  if (rec.doc && !rec.raster) {
    const big = largestImage(rec.doc, i);
    // measured the way the page is shown, so a scan stored sideways is judged the right way round
    if (big && chars < 40) { facts.imgPx = rec.pages[i].rotate % 180 ? [big[1], big[0]] : big; facts.imgShare = 1; }
  }
}

function inkFacts(canvas) {
  const w = canvas.width; const h = canvas.height;
  if (!w || !h) return {};
  const data = canvas.getContext('2d', { willReadFrequently: true }).getImageData(0, 0, w, h).data;
  let minX = w; let minY = h; let maxX = -1; let maxY = -1; let count = 0;
  for (let y = 0; y < h; y += 1) {
    for (let x = 0; x < w; x += 1) {
      const k = (y * w + x) * 4;
      if (data[k] < 232 || data[k + 1] < 232 || data[k + 2] < 232) {
        count += 1;
        if (x < minX) minX = x; if (x > maxX) maxX = x; if (y < minY) minY = y; if (y > maxY) maxY = y;
      }
    }
  }
  const blank = count < w * h * 0.0004;
  if (blank || maxX < 0) return { blank: true, ink: null };
  return { blank: false, ink: [M.round(minX / w, 4), M.round(1 - (maxY + 1) / h, 4), M.round((maxX + 1) / w, 4), M.round(1 - minY / h, 4)] };
}

function largestImage(doc, index) {
  try {
    const PDFLib = window.PDFLib;
    const page = doc.getPage(index);
    const res = page.node.Resources();
    if (!res) return null;
    const xo = res.lookup(PDFLib.PDFName.of('XObject'));
    if (!xo || !xo.entries) return null;
    let best = null;
    xo.entries().forEach(([, ref]) => {
      const obj = doc.context.lookup(ref);
      if (!obj || !obj.dict) return;
      const sub = obj.dict.get(PDFLib.PDFName.of('Subtype'));
      if (!sub || sub.toString() !== '/Image') return;
      const w = obj.dict.lookup(PDFLib.PDFName.of('Width')); const h = obj.dict.lookup(PDFLib.PDFName.of('Height'));
      const pw = w ? w.asNumber() : 0; const ph = h ? h.asNumber() : 0;
      if (!best || pw * ph > best[0] * best[1]) best = [pw, ph];
    });
    return best && best[0] >= 300 ? best : null;
  } catch (e) { return null; }
}

// ---------------------------------------------------------------- pictures of source pages
const renderCache = new Map();
const BUCKETS = [120, 240, 480, 960, 1600, 2400];
let renderChain = Promise.resolve();
function bucketFor(px) { for (const b of BUCKETS) if (b >= px) return b; return BUCKETS[BUCKETS.length - 1]; }

// Returns { canvas, map } where map turns canvas pixels into the coordinates the plan uses:
//   map.space 'box'   - the page's own box (for pdf pages; use item.m with the box offset)
//   map.space 'shown' - the page as shown (raster pages and photos already turned)
//   map.space 'raw'   - the photo as stored (use item.m)
function renderSource(rec, index, px) {
  const b = bucketFor(px);
  const key = rec.id + ':' + index + ':' + b;
  if (renderCache.has(key)) return renderCache.get(key);
  const job = renderChain.then(() => drawSource(rec, index, b)).catch(() => null);
  renderChain = job.then(() => null);
  renderCache.set(key, job);
  if (renderCache.size > 160) { const first = renderCache.keys().next().value; renderCache.delete(first); }
  return job;
}

async function drawSource(rec, index, b) {
  if (rec.kind === 'image') {
    const bm = rec.bitmap;
    const k = Math.min(1, b / Math.max(bm.width, bm.height));
    const c = document.createElement('canvas');
    c.width = Math.max(1, Math.round(bm.width * k)); c.height = Math.max(1, Math.round(bm.height * k));
    c.getContext('2d').drawImage(bm, 0, 0, c.width, c.height);
    const p = rec.pages[0];
    const space = rec.previewShown ? 'shown' : 'raw';
    const shown = M.shownSize({ w: p.media[2], h: p.media[3], rotate: p.rotate });
    const w = space === 'shown' ? shown.w : p.media[2]; const h = space === 'shown' ? shown.h : p.media[3];
    return { canvas: c, map: { space, m: [w / c.width, 0, 0, -h / c.height, 0, h] } };
  }
  const pg = await rec.jsdoc.getPage(index + 1);
  const base = pg.getViewport({ scale: 1 });
  const scale = b / Math.max(base.width, base.height);
  const vp = pg.getViewport({ scale });
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(vp.width)); c.height = Math.max(1, Math.round(vp.height));
  const ctx = c.getContext('2d', { willReadFrequently: true });
  ctx.fillStyle = '#fff';
  ctx.fillRect(0, 0, c.width, c.height);
  await pg.render({ canvasContext: ctx, viewport: vp, background: 'rgb(255,255,255)' }).promise;
  if (rec.raster) {
    const p = rec.pages[index];
    return { canvas: c, map: { space: 'shown', m: [p.media[2] / c.width, 0, 0, -p.media[3] / c.height, 0, p.media[3]] } };
  }
  // pdf.js maps PDF space to canvas pixels with vp.transform; invert it
  const [a, bb, cc, d, e, f] = vp.transform;
  const det = a * d - bb * cc;
  const inv = [d / det, -bb / det, -cc / det, a / det, (cc * f - d * e) / det, (bb * e - a * f) / det];
  return { canvas: c, map: { space: 'pdf', m: inv } };
}

// Pictures of every page of a locked or damaged file, for the print file (200 dots per inch).
async function rasterPages(rec, indices, onStep) {
  rec.rasterImages = rec.rasterImages || {};
  for (const i of indices) {
    if (rec.rasterImages[i]) continue;
    const pg = await rec.jsdoc.getPage(i + 1);
    const vp = pg.getViewport({ scale: 200 / 72 });
    const c = document.createElement('canvas');
    c.width = Math.round(vp.width); c.height = Math.round(vp.height);
    const ctx = c.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, c.width, c.height);
    await pg.render({ canvasContext: ctx, viewport: vp }).promise;
    const blob = await new Promise((r) => c.toBlob(r, 'image/jpeg', 0.88));
    rec.rasterImages[i] = new Uint8Array(await blob.arrayBuffer());
    c.width = 1; c.height = 1;
    if (onStep) onStep(i);
    await pause(0);
  }
}
