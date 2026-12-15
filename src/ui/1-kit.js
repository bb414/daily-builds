// Small helpers, the two workers (ours for building, pdf.js for drawing) and the page pictures.

const { Core, Ask, Plan, Shrink, Zip, Give } = OnePdf;
const $ = (id) => document.getElementById(id);
const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const wait = (ms) => new Promise((r) => { setTimeout(r, ms); });
const ICON = {
  met: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 8.8 6.2 12.4 13.6 3.6"/></svg>',
  broken: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M3.4 3.4 12.6 12.6M12.8 3.2 3.2 12.8"/></svg>',
  you: '<svg class="i" viewBox="0 0 16 16" aria-hidden="true"><path d="M4.6 5.6C4.8 2 11.4 2 11.2 5.6 11 8 8 7.8 8 10.2M8 13.2v.4"/></svg>',
};
const STATE = { met: 'Done: ', broken: 'To fix: ', you: 'For you to check: ' };

// Redrawing a view changes only what is different. So the keyboard keeps its place, half-typed
// words stay, and a click that began just before the redraw still lands on something.
function redraw(box, html) {
  const next = document.createElement(box.tagName);
  next.innerHTML = html;
  match(box, next);
}
function match(was, now) {
  const old = [...was.childNodes], next = [...now.childNodes];
  next.forEach((n, i) => {
    const o = old[i];
    if (!o) was.append(n);
    else if (o.nodeName !== n.nodeName || (n.nodeType === 1 && n.dataset.pic !== o.dataset.pic)) o.replaceWith(n);
    else if (n.nodeType !== 1) { if (o.data !== n.data) o.data = n.data; } else same(o, n);
  });
  for (const o of old.slice(next.length)) o.remove();
}
function same(o, n) {
  const typing = o === document.activeElement && o.defaultValue === n.defaultValue;     // half typed, and nothing new to say about it
  if (n.dataset.pic && ['turn', 'crop'].some((k) => o.dataset[k] !== n.dataset[k])) { o.replaceWith(n); return; }
  if (n.dataset.pic) return;                              // a page picture that is already drawn
  for (const a of n.attributes) if (o.getAttribute(a.name) !== a.value) o.setAttribute(a.name, a.value);
  for (const a of [...o.attributes]) if (!n.hasAttribute(a.name) && a.name !== 'open') o.removeAttribute(a.name);
  if (n.dataset.own === undefined) match(o, n);           // data-own: filled in by somebody else
  if (o.type === 'checkbox' || o.type === 'radio') o.checked = n.checked;
  else if (/^(?:INPUT|SELECT|TEXTAREA)$/.test(o.nodeName) && !typing && o.value !== n.value) o.value = n.value;
}

function fromBase64(id) {
  const s = atob($(id).textContent.trim()), out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
const unpackText = (id) => new TextDecoder().decode(fflate.unzlibSync(fromBase64(id)));

const FONTS = (() => {
  const all = fflate.unzlibSync(fromBase64('b-fonts')), cut = new DataView(all.buffer, all.byteOffset).getUint32(0);
  return { text: all.slice(4, 4 + cut), bold: all.slice(4 + cut) };
})();
const faces = { text: new OnePdf.TypeFace(FONTS.text, 'text'), bold: new OnePdf.TypeFace(FONTS.bold, 'bold') };

// ---- the engine, in a worker when the browser allows one -------------------------------------

async function decodePicture(bytes) {
  const bmp = await createImageBitmap(new Blob([bytes]), { colorSpaceConversion: 'none', imageOrientation: 'none' }).catch(() => createImageBitmap(new Blob([bytes])));
  const w = bmp.width, h = bmp.height;
  const c = typeof OffscreenCanvas === 'undefined' ? Object.assign(document.createElement('canvas'), { width: w, height: h }) : new OffscreenCanvas(w, h);
  const g = c.getContext('2d', { willReadFrequently: true });
  g.drawImage(bmp, 0, 0);
  bmp.close();
  return { w, h, n: 4, data: g.getImageData(0, 0, w, h).data };
}

const engine = (() => {
  const glue = `${decodePicture}
    let engine;
    const idle = [], queue = [], busy = new Map();
    function next() { while (idle.length && queue.length) { const hand = idle.pop(), t = queue.shift(); busy.set(hand, t); hand.postMessage({ id: 1, call: 'squeeze', args: t.args }); } }
    function hire(url, count) {                           // spare workers for the heavy part, where the browser allows them
      for (let i = 0; i < count; i++) {
        let hand;
        try { hand = new Worker(url); } catch (e) { return; }
        const done = (ok, value) => { const t = busy.get(hand); busy.delete(hand); if (t) t[ok ? 'yes' : 'no'](value); };
        hand.onmessage = ({ data }) => { if (data.ready) { engine.env.lanes = idle.push(hand) + busy.size; engine.env.squeeze = (...args) => new Promise((yes, no) => { queue.push({ args, yes, no }); next(); }); return; } done(!data.error, data.ok); idle.push(hand); next(); };
        hand.onerror = () => done(false);
        hand.postMessage({ id: 0, call: 'ready' });
      }
    }
    onmessage = async ({ data: { id, call, args } }) => {
      try {
        if (call === 'ready') { postMessage({ ready: typeof OffscreenCanvas !== 'undefined' }); return; }
        if (call === 'squeeze') { const ok = OnePdf.Engine.squeeze(await decodePicture(args[0]), args[1]); postMessage({ id, ok }); return; }
        if (call === 'start') { engine = new OnePdf.Engine(args[0], { decode: decodePicture }); engine.progress = (p) => postMessage({ note: p }); postMessage({ id, ok: typeof OffscreenCanvas !== 'undefined' }); hire(args[1], args[2]); return; }
        const ok = await engine[call](...args);
        postMessage({ id, ok }, ok && ok.bytes instanceof Uint8Array && ok.bytes.byteLength === ok.bytes.buffer.byteLength ? [ok.bytes.buffer] : []);
      } catch (e) { postMessage({ id, error: String((e && e.message) || e) }); }
    };`;
  const waiting = new Map();
  let serial = 0, post, ready;
  const api = { note: null };
  const settle = ({ id, ok, error, note }) => {
    if (note) { if (api.note) api.note(note); return; }
    const w = waiting.get(id);
    waiting.delete(id);
    if (w) { if (error) w.no(new Error(error)); else w.yes(ok); }
  };
  const here = () => {                                    // no worker: run in the page, pausing often
    const e = new OnePdf.Engine(FONTS, { decode: decodePicture });
    e.progress = async (p) => { if (api.note) api.note(p); await wait(0); };
    post = async ({ id, call, args }) => { try { settle({ id, ok: await e[call](...args) }); } catch (err) { settle({ id, error: String(err.message || err) }); } };
  };
  const send = (call, args) => new Promise((yes, no) => { const id = ++serial; waiting.set(id, { yes, no }); post({ id, call, args }); });
  ready = new Promise((done) => {
    try {
      const src = `${$('s-fflate').textContent}\n${$('s-model').textContent}\n${glue}`;
      const url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' })), w = new Worker(url);
      w.onmessage = (e) => settle(e.data);
      w.onerror = () => { here(); done(); };
      post = (m) => w.postMessage(m);
      send('start', [FONTS, url, Math.max(1, Math.min(4, (navigator.hardwareConcurrency || 2) - 1))]).then((ok) => { if (!ok) here(); done(); });
    } catch (e) { here(); done(); }
  });
  for (const call of ['open', 'build', 'forget']) api[call] = async (...args) => { await ready; return send(call, args); };
  return api;
})();

// ---- pdf.js, for drawing pages ---------------------------------------------------------------

const drawing = (async () => {
  const s = document.createElement('script');
  s.textContent = unpackText('b-pdfjs');
  document.head.append(s);
  const lib = window.pdfjsLib || window['pdfjs-dist/build/pdf'];
  lib.GlobalWorkerOptions.workerSrc = URL.createObjectURL(new Blob([unpackText('b-pdfworker')], { type: 'text/javascript' }));
  // Started here rather than by pdf.js, which will not start one for a page opened from a folder
  // and would quietly do all its work in the page instead.
  let port = null;
  try { port = new Worker(lib.GlobalWorkerOptions.workerSrc); } catch (e) { /* pdf.js falls back by itself */ }
  return { lib, worker: new lib.PDFWorker({ port, verbosity: 0 }) };
})();

const openForDrawing = async (bytes) => { const { lib, worker } = await drawing; return lib.getDocument({ data: bytes.slice(), worker, isEvalSupported: false, verbosity: 0 }).promise; };

// Draw one page upright at a given width in CSS pixels. `turn` adds to the page's own rotation.
const turnCrop = ([a, b, c, d], turn) => (turn === 90 ? [1 - d, a, 1 - b, c] : turn === 180 ? [1 - c, 1 - d, 1 - a, 1 - b] : turn === 270 ? [b, 1 - c, d, 1 - a] : [a, b, c, d]);
async function drawPage(pdf, number, { width, turn = 0, scale = 0, crop = null, density = Math.min(2, window.devicePixelRatio || 1) }) {
  const page = await pdf.getPage(number), rotation = (page.rotate + turn) % 360;
  const base = page.getViewport({ scale: 1, rotation }), k = scale || (width / base.width) * density;
  const view = page.getViewport({ scale: k, rotation });
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(view.width)); c.height = Math.max(1, Math.round(view.height));
  const g = c.getContext('2d', { alpha: false });
  g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
  await page.render({ canvasContext: g, viewport: view }).promise;
  page.cleanup();
  if (!crop) return c;
  const [x0, y0, x1, y1] = turnCrop(crop, turn), cut = document.createElement('canvas');
  cut.width = Math.max(1, Math.round((x1 - x0) * c.width)); cut.height = Math.max(1, Math.round((y1 - y0) * c.height));
  cut.getContext('2d').drawImage(c, -Math.round(x0 * c.width), -Math.round(y0 * c.height));
  return cut;
}

const toBlob = (canvas, type = 'image/jpeg', q = 0.86) => new Promise((r) => { canvas.toBlob(r, type, q); });

// Page pictures, drawn once each and kept.
const pictures = new Map();
async function pictureOf(fileId, index) {
  const key = `${fileId}/${index}`;
  if (!pictures.has(key)) {
    pictures.set(key, (async () => {
      const f = app.files.get(fileId);
      const c = await drawPage(await f.pdf, index + 1, { width: 190, density: 2 });
      if (f.rec.pages[index].ask) judgeDrawn(f.rec.pages[index], c);
      return { url: URL.createObjectURL(await toBlob(c)), w: c.width, h: c.height };
    })());
  }
  return pictures.get(key);
}
function dropPictures(start) {
  for (const [k, p] of pictures) if (k.startsWith(start)) { pictures.delete(k); p.then((x) => URL.revokeObjectURL(x.url)).catch(() => {}); }
}
function judgeDrawn(facts, c) {                           // scans in formats only pdf.js can read
  delete facts.ask;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height);
  OnePdf.Engine.judge(facts, OnePdf.Look.shrinkGrey({ w: c.width, h: c.height, n: 4, data: d.data }, 480));
}

function save(name, bytes, type = 'application/pdf') {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([bytes], { type }));
  a.download = name;
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}

let toastTimer = 0;
function toast(html, undo) {
  const t = $('toast');
  t.innerHTML = `<span>${html}</span>${undo ? '<button type="button" class="word" data-do="undo">Undo</button>' : ''}`;
  t.classList.add('up');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('up'), undo ? 7000 : 4200);
}
