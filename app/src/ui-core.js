/* ---------- Interface: shared state and helpers ---------- */

const $ = (s, el) => (el || document).querySelector(s);
const $$ = (s, el) => Array.from((el || document).querySelectorAll(s));
const REDUCED = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}

function fmtBytes(n) {
  if (n < 1024) return n + ' bytes';
  if (n < 1024 * 1024) return (n / 1024).toFixed(n < 10240 ? 1 : 0) + ' KB';
  return (n / 1024 / 1024).toFixed(n < 10485760 ? 2 : 1) + ' MB';
}

function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }

function b64ToBytes(s) {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

const nextFrame = () => new Promise(r => (typeof requestAnimationFrame === 'function' && !document.hidden ? requestAnimationFrame(() => r()) : setTimeout(r, 0)));

let toastTimer = null;
function toast(msg) {
  const t = $('#toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove('show'), 3200);
}

// Save a file. Works inside a frame too: the link is clicked in this page.
function download(data, name, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: name, style: 'display:none' });
  document.body.append(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(url); a.remove(); }, 4000);
}

function store(key, value) {
  try { if (value === undefined) return JSON.parse(localStorage.getItem('nu.' + key) || 'null'); localStorage.setItem('nu.' + key, JSON.stringify(value)); } catch (e) { return null; }
  return null;
}

/* The two libraries are kept compressed inside this file and unpacked the
   first time a PDF needs reading or writing. */
let libsPromise = null;
async function gunzipText(id) {
  const el = document.getElementById(id);
  const b64 = el.textContent.replace(/^\/\*[\s\S]*?\*\//, '').trim();
  const bytes = b64ToBytes(b64);
  if (typeof DecompressionStream === 'undefined') throw new Error('This browser is too old to unpack the PDF reader. Try a current Chrome, Edge, Firefox or Safari.');
  const out = await new Response(new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
  return out;
}

function libs() {
  if (!libsPromise) libsPromise = (async () => {
    const [pdfjsCode, workerCode, pdflibCode] = await Promise.all([gunzipText('lib-pdfjs'), gunzipText('lib-pdfworker'), gunzipText('lib-pdflib')]);
    (0, eval)(pdfjsCode);
    (0, eval)(pdflibCode);
    const lib = window.pdfjsLib;
    try { lib.GlobalWorkerOptions.workerSrc = URL.createObjectURL(new Blob([workerCode], { type: 'text/javascript' })); }
    catch (e) { lib.GlobalWorkerOptions.workerSrc = ''; }
    return { pdfjs: lib, PDFLib: window.PDFLib };
  })();
  return libsPromise;
}

/* Everything the person has put in and chosen. */
const S = {
  rules: NU.DEFAULT_RULES(),
  docs: [],
  cur: 0,
  page: 0,
  mode: 'review',
  drawing: false,
  sel: null,
  checks: [],
  sealed: null,
  seq: 0,
  busy: false
};

// Redraw something without losing your place when you work by keyboard: the
// same control, or the one that took its position, gets the focus back.
const FOCUSABLE = 'a[href],button,input,select,textarea,summary,[tabindex="0"]';
function keepFocus(redraw) {
  const el = document.activeElement;
  const host = el && el !== document.body ? el.closest('[id]') : null;
  const id = host && host.id, at = host && host !== el ? $$(FOCUSABLE, host).indexOf(el) : -1;
  const out = redraw();
  if (id && !el.isConnected) {
    const again = document.getElementById(id);
    const all = again && at >= 0 ? $$(FOCUSABLE, again) : [];
    const to = at < 0 ? again : (all[Math.min(at, all.length - 1)] || (id === 'wordChips' ? $('#wordInput') : null));
    if (to) to.focus({ preventScroll: true });
  }
  return out;
}

function curDoc() { return S.docs[S.cur] || null; }

function findOpts(page) {
  const r = S.rules;
  return { kinds: r.kinds, words: r.words, keep: r.keep, page };
}

const EXTRA_KEY = {
  comments: 'comments', changes: 'changes', hidden: 'hidden', metadata: 'metadata', custom: 'metadata', template: 'metadata',
  templatepath: 'metadata', rsids: 'metadata', docvars: 'metadata', people: 'metadata', thumbnail: 'metadata', attachments: 'attachments',
  scripts: 'scripts', layers: 'layers', earlier: 'earlier', undercover: 'rebuildHidden', invisible: 'rebuildHidden',
  bookmarks: 'bookmarks', links: 'links', hiddensheets: 'hidden', hiddencells: 'hidden', abspath: 'metadata'
};
const ALWAYS = { earlier: 'A sealed copy is written from scratch, so earlier versions never come with it.', redactmarks: 'These marks become real redactions: they are in the list above.', blackbox: 'These words are taken out for real: they are in the list above.', undercover: 'These words are taken out for real: they are in the list above.', locked: '', embedded: '', pictures: '', pivot: 'Anything taken out of the cells is taken out of this copy of the data too.', extlinks: '', forms: 'Filled-in answers are written onto the page and the fillable form is removed.', white: 'Left as it is: white text on a dark background is fine, so check it in Word and delete it there if it should not be in the file.', exif: '', pngtext: '', alttext: 'Descriptions that hold something being removed are replaced.' };

function extraOn(id) {
  const k = EXTRA_KEY[id];
  if (!k) return null;
  const v = S.rules.extras[k];
  return k === 'forms' ? v !== 'keep' : !!v;
}
