/* Opening what people actually have: PDFs at their true size, and the
   pictures tucked inside Word files, slide decks and zips. */
const PDF_PAGES = 80;
let pdfReady = null;
async function gunzip(id) {
  return new Response(new Blob([unpack64(id)]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
}
function pdfTool() {
  return pdfReady || (pdfReady = (async () => {
    const [main, helper] = await Promise.all([gunzip('pdfjs-gz'), gunzip('pdfworker-gz')]);
    const url = s => URL.createObjectURL(new Blob([s], { type: 'text/javascript' }));
    await new Promise((yes, no) => document.head.append(el('script', { src: url(main), onload: yes, onerror: no })));
    pdfjsLib.GlobalWorkerOptions.workerSrc = url(helper);
    return pdfjsLib;
  })());
}
class Locked extends Error { constructor(wrong) { super('locked'); this.wrong = wrong; } }

async function readPdf(bytes, name, password, progress) {
  const lib = await pdfTool();
  let doc;
  try {
    doc = await lib.getDocument({ data: bytes, password, verbosity: 0, isEvalSupported: false }).promise;
  } catch (e) {
    if (e.name === 'PasswordException') throw new Locked(e.code === 2);
    throw new Error('“' + name + '” is damaged or cut short, so its pages cannot be drawn.');
  }
  const out = [];
  const none = [];
  const pages = Math.min(doc.numPages, PDF_PAGES);
  for (let i = 1; i <= pages; i++) {
    if (pages > 1) progress('page ' + i + ' of ' + pages);
    const page = await doc.getPage(i);
    const plain = page.getViewport({ scale: 1 });
    // 300 dots to the inch, or as near as a big poster allows.
    const scale = Math.min(300 / 72, 3600 / Math.max(plain.width, plain.height));
    const view = page.getViewport({ scale });
    const c = el('canvas', { width: Math.max(1, Math.round(view.width)), height: Math.max(1, Math.round(view.height)) });
    const g = c.getContext('2d', { willReadFrequently: true });
    g.fillStyle = '#fff';
    g.fillRect(0, 0, c.width, c.height);
    try { await page.render({ canvasContext: g, viewport: view }).promise; } catch (e) { none.push(i); continue; }
    const perMm = scale * 72 / 25.4;
    const entry = await readCanvas(c, pages > 1 ? name + ', page ' + i : name, { note: 'Printed at ' + paperName(plain.width / 72 * 25.4, plain.height / 72 * 25.4) });
    for (const code of entry.codes) code.mm = code.measure.pixels * code.size / perMm;
    page.cleanup();
    if (entry.codes.length || entry.nearly.length || pages === 1) out.push(entry);
    else none.push(i);
    if (none.length === pages) out.push(entry);
  }
  if (none.length && out.length && pages > 1) out[0].note += '. Nothing on ' + (none.length === 1 ? 'page ' : 'pages ') + none.slice(0, 12).join(', ') + (none.length > 12 ? ' and ' + (none.length - 12) + ' more' : '');
  if (doc.numPages > PDF_PAGES) out[0].note += '. Only the first ' + PDF_PAGES + ' pages were read';
  doc.destroy();
  return out;
}
function paperName(w, h) {
  const size = { A0: [841, 1189], A1: [594, 841], A2: [420, 594], A3: [297, 420], A4: [210, 297], A5: [148, 210], A6: [105, 148] };
  const [a, b] = [Math.min(w, h), Math.max(w, h)];
  for (const [k, [x, y]] of Object.entries(size)) if (Math.abs(a - x) < 3 && Math.abs(b - y) < 3) return k;
  return Math.round(w) + ' × ' + Math.round(h) + ' mm';
}
async function readBundle(bytes, name, progress) {
  let zip;
  try { zip = await openZip(bytes); } catch (e) { throw new Error('“' + name + '” is damaged or cut short.'); }
  const office = zip.names.some(n => /^(word|ppt|xl)\//.test(n)) || zip.names.includes('content.xml');
  const inside = zip.names.filter(n => /\.(png|jpe?g|gif|webp|bmp|svg|pdf)$/i.test(n) && !/(^|\/)(\._|__MACOSX)/.test(n)).slice(0, 200);
  if (!inside.length) throw new Error('“' + name + '” has no pictures inside it' + (office ? '. If the code was drawn with shapes, save the file as a PDF and drop that in.' : '.'));
  const out = [];
  let empty = 0;
  for (const [i, part] of inside.entries()) {
    progress((i + 1) + ' of ' + inside.length);
    const short = part.split('/').pop();
    let data;
    try { data = await zip.read(part); } catch (e) { throw new Error('“' + name + '” ' + (/password/.test(e.message) ? 'is protected with a password.' : 'is damaged, so what is inside it cannot be opened.')); }
    try {
      const got = /\.pdf$/i.test(short) ? await readPdf(data, short, '', progress) : [await readCanvas(await openPicture(new Blob([data], /\.svg$/i.test(short) ? { type: 'image/svg+xml' } : {}), short), office ? name : short, office ? { note: 'Picture ' + short + ' inside the file' } : {})];
      for (const g of got) if (g.codes.length || g.nearly.length) out.push(g); else empty++;
    } catch (e) { empty++; }
  }
  if (!out.length) throw new Error('None of the ' + plural(inside.length, 'picture') + ' inside “' + name + '” has a QR code on it.');
  if (empty) out[0].note = (out[0].note ? out[0].note + '. ' : '') + plural(empty, 'other picture') + ' had no code';
  return out;
}
async function readAny(file, password, tell) {
  const head = new Uint8Array(await file.slice(0, 1024).arrayBuffer());
  const start = String.fromCharCode(...head);
  const progress = tell || (() => {});
  if (start.includes('%PDF')) return readPdf(new Uint8Array(await file.arrayBuffer()), file.name, password, progress);
  if (start.startsWith('PK')) return readBundle(new Uint8Array(await file.arrayBuffer()), file.name, progress);
  if (start.startsWith('ÐÏ')) throw new Error('“' + file.name + '” is an old-style or password-protected Office file. Save it as a PDF and drop that in.');
  return [await readCanvas(await openPicture(file, file.name), file.name)];
}
