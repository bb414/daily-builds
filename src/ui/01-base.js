/* Small helpers, the background worker, and everything that saves a file. */
const $ = id => document.getElementById(id);
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

function el(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === 'html') e.innerHTML = v;
    else if (k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if (k === 'value') e.value = v;
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) e.append(kid);
  return e;
}
function fill(node, ...kids) { node.replaceChildren(...kids.flat().filter(k => k != null && k !== false)); }
function plural(n, one, many) { return n.toLocaleString('en-GB') + ' ' + (n === 1 ? one : many || one + 's'); }
function later(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
function field(label, input, cls) { return el('label', { class: 'f ' + (cls || '') }, el('span', {}, label), input); }
function options(list, chosen) { return list.map(([v, t]) => el('option', { value: v, selected: String(v) === String(chosen) }, t)); }

/* ---- slow work goes to the background, so the page never freezes ---- */
const work = (function () {
  let worker = null;
  let next = 1;
  const waiting = new Map();
  try {
    const src = $('model').textContent + '\nonmessage=e=>{const{id,job,args}=e.data;try{postMessage({id,ok:JOBS[job](...args)})}catch(err){postMessage({id,err:String(err&&err.message||err)})}}';
    worker = new Worker(URL.createObjectURL(new Blob([src], { type: 'text/javascript' })));
    worker.onmessage = e => {
      const w = waiting.get(e.data.id);
      waiting.delete(e.data.id);
      if (w) e.data.err ? w.no(new Error(e.data.err)) : w.yes(e.data.ok);
    };
    worker.onerror = () => {
      const jobs = Array.from(waiting.values());
      worker = null;
      waiting.clear();
      for (const w of jobs) here(w.job, w.args).then(w.yes, w.no);
    };
  } catch (e) { worker = null; }
  function here(job, args) { return new Promise((yes, no) => setTimeout(() => { try { yes(JOBS[job](...args)); } catch (e) { no(e); } }, 20)); }
  return (job, ...args) => {
    if (!worker) return here(job, args);
    return new Promise((yes, no) => { const id = next++; waiting.set(id, { yes, no, job, args }); worker.postMessage({ id, job, args }); });
  };
})();

/* ---- files out ---- */
function download(name, data, type) {
  const url = URL.createObjectURL(data instanceof Blob ? data : new Blob([data], { type }));
  const a = el('a', { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 20000);
}
function sizeOf(data) {
  const n = data.size != null ? data.size : data.length;
  return n < 1024 ? n + ' bytes' : n < 1048576 ? Math.round(n / 1024) + ' KB' : (n / 1048576).toFixed(1) + ' MB';
}
function unpack64(id) {
  const s = atob($(id).textContent.trim());
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}

/* ---- the embedded typeface, read once for the PDFs ---- */
let FONTS = null;
function fonts() {
  if (FONTS) return FONTS;
  const css = document.querySelector('style').textContent;
  const get = w => {
    const s = atob(new RegExp("'Jost';font-weight:" + w + ";src:url\\(data:font/ttf;base64,([^)]+)\\)").exec(css)[1]);
    return readFont(Uint8Array.from(s, c => c.charCodeAt(0)));
  };
  return (FONTS = { 500: get(500), 700: get(700) });
}
// Words in a script the typeface lacks are drawn by the device instead.
function drawText(text, weight, fillWith) {
  const size = 96;
  const c = el('canvas');
  let g = c.getContext('2d');
  const font = weight + ' ' + size + 'px Jost, "Albert Sans", system-ui, sans-serif';
  g.font = font;
  c.width = Math.ceil(g.measureText(text).width) + 4;
  c.height = Math.ceil(size * 1.5);
  g = c.getContext('2d');
  g.font = font;
  g.fillStyle = fillWith;
  g.fillText(text, 0, size * 1.1);
  return Object.assign(splitPixels(g.getImageData(0, 0, c.width, c.height)), { size, ascent: size * 1.1 });
}
function splitPixels(im) {
  const n = im.width * im.height;
  const rgb = new Uint8Array(n * 3);
  const alpha = new Uint8Array(n);
  let solid = true;
  for (let i = 0; i < n; i++) {
    rgb[i * 3] = im.data[i * 4]; rgb[i * 3 + 1] = im.data[i * 4 + 1]; rgb[i * 3 + 2] = im.data[i * 4 + 2];
    alpha[i] = im.data[i * 4 + 3];
    if (alpha[i] < 255) solid = false;
  }
  return { w: im.width, h: im.height, rgb, alpha: solid ? null : alpha };
}
const PICTURES = new Map();
function picture(src) {
  if (!PICTURES.has(src)) PICTURES.set(src, new Promise((yes, no) => { const i = new Image(); i.onload = () => yes(i); i.onerror = () => no(new Error('That picture could not be opened.')); i.src = src; }));
  return PICTURES.get(src);
}
async function logoPixels(src) {
  const i = await picture(src);
  const k = Math.min(1, 700 / Math.max(i.naturalWidth, i.naturalHeight));
  const c = el('canvas', { width: Math.round(i.naturalWidth * k), height: Math.round(i.naturalHeight * k) });
  const g = c.getContext('2d');
  g.drawImage(i, 0, 0, c.width, c.height);
  return splitPixels(g.getImageData(0, 0, c.width, c.height));
}

/* ---- drawing a code on a canvas, logo and all ---- */
async function paintCode(drawing, side) {
  const c = el('canvas', { width: side, height: side });
  const g = c.getContext('2d', { willReadFrequently: true });
  if (drawing.paper !== 'none') { g.fillStyle = drawing.paper; g.fillRect(0, 0, side, side); }
  const k = side / drawing.span;
  g.setTransform(k, 0, 0, k, 0, 0);
  for (const s of drawing.shapes) { g.fillStyle = s.fill; g.fill(new Path2D(pathData(s.cmds)), 'evenodd'); }
  if (drawing.logo) {
    const i = await picture(drawing.logo.src);
    const l = fitInside(drawing.logo, i.naturalWidth / i.naturalHeight);
    g.drawImage(i, l.x, l.y, l.w, l.h);
  }
  return c;
}
function greyOf(canvas) {
  const im = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height);
  return greyFromRgba(im.data, im.width, im.height);
}
async function printOf(drawing) {
  const img = greyOf(await paintCode(drawing, drawing.span * 8));
  return { w: img.w, h: img.h, px: img.px, modules: drawing.span, flip: lightOf(drawing.shapes[0].fill) > lightOf(drawing.paper === 'none' ? '#ffffff' : drawing.paper) };
}
// A PNG says how big it should print, so Word and Pages place it right.
async function pngOf(drawing, mm) {
  const full = mm / drawing.modules * drawing.span;
  const side = Math.min(4000, Math.max(drawing.span * 8, Math.ceil(full / 25.4 * 600 / drawing.span) * drawing.span));
  const canvas = await paintCode(drawing, side);
  const blob = await new Promise(r => canvas.toBlob(r, 'image/png'));
  const bytes = new Uint8Array(await blob.arrayBuffer());
  const per = Math.round(side / (full / 1000));
  const chunk = new Uint8Array(21);
  const d = new DataView(chunk.buffer);
  d.setUint32(0, 9);
  chunk.set([112, 72, 89, 115], 4);
  d.setUint32(8, per); d.setUint32(12, per); chunk[16] = 1;
  d.setUint32(17, crc32(chunk.subarray(4, 17)));
  return { bytes: joinBytes([bytes.subarray(0, 33), chunk, bytes.subarray(33)]), side };
}
