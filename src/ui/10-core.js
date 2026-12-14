/* Travel light: the page. The model above does all reading, cleaning and planning;
   this part paints the sample, decodes and encodes pictures with the browser, and draws
   the light table. Nothing here sends anything anywhere. */
(function () {
'use strict';
const TL = window.TravelLight;
const $ = id => document.getElementById(id);

const S = {
  files: [],
  selected: null,
  view: 'compare',
  preset: 'email',
  custom: {},
  policy: Object.assign({}, TL.DEFAULT_POLICY),
  naming: { pattern: '{name}', order: 'taken', lower: false, spaces: 'keep' },
  whole: { mode: 'none', mb: 14 },
  framing: false,
  alike: [],
  wholeFit: null,
  isSample: true,
  sampleReady: false,
  split: 50,
  loupe: true,
  loupeLevel: 2,
  sort: 'problems',
  support: { webp: false, avif: false, clipboard: false },
  lastPack: null,
  nextId: 1,
  gen: 0,
  added: 0,
  motion: true
};

function el(tag, attrs, kids) {
  const n = document.createElement(tag);
  if (attrs) {
    for (const k in attrs) {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) continue;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k === 'html') n.innerHTML = v;
      else if (k.slice(0, 2) === 'on') n.addEventListener(k.slice(2), v);
      else if (k === 'style') n.setAttribute('style', v);
      else n.setAttribute(k, v === true ? '' : v);
    }
  }
  (kids || []).forEach(c => { if (c !== null && c !== undefined && c !== false) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
  return n;
}

function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); return n; }

const fmt = TL.humanBytes;
function pct(a, b) { return b ? Math.max(0, Math.round((1 - a / b) * 100)) : 0; }
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : (many || one + 's')); }
function words(n) { return ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'][n] || String(n); }
function wait(ms) { return new Promise(r => setTimeout(r, ms)); }
function nextFrame() { return new Promise(r => requestAnimationFrame(() => r())); }

function blobToBytes(blob) { return blob.arrayBuffer().then(b => new Uint8Array(b)); }

function canvasToBlob(canvas, type, quality) {
  return new Promise((resolve, reject) => {
    if (canvas.convertToBlob) {
      canvas.convertToBlob({ type, quality }).then(resolve, reject);
      return;
    }
    canvas.toBlob(b => (b ? resolve(b) : reject(new Error('The browser could not save this picture.'))), type, quality);
  });
}

function makeCanvas(w, h) {
  const c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(w));
  c.height = Math.max(1, Math.round(h));
  return c;
}

function freeCanvas(c) { if (c) { c.width = 1; c.height = 1; } }

async function detectSupport() {
  const c = makeCanvas(2, 2);
  c.getContext('2d').fillRect(0, 0, 2, 2);
  const probe = type => new Promise(r => { try { c.toBlob(b => r(!!b && b.type === type), type, 0.8); } catch (e) { r(false); } });
  S.support.webp = await probe('image/webp');
  S.support.avif = await probe('image/avif');
  S.support.clipboard = !!(navigator.clipboard && window.ClipboardItem);
  freeCanvas(c);
}

function store(key, value) {
  try { localStorage.setItem('travel-light:' + key, JSON.stringify(value)); } catch (e) { /* storage can be off inside a frame */ }
}
function recall(key) {
  try { const v = localStorage.getItem('travel-light:' + key); return v ? JSON.parse(v) : null; } catch (e) { return null; }
}

function saveSettingsLocally() {
  store('settings', TL.settingsFromJson(TL.settingsToJson({ preset: S.preset, custom: S.custom, policy: S.policy, naming: S.naming, whole: S.whole })).settings);
}

function restoreSettings() {
  const s = recall('settings');
  if (!s) return;
  const r = TL.settingsFromJson(JSON.stringify(Object.assign({ app: 'travel-light' }, s)));
  if (r.ok) applySettings(r.settings);
}

function applySettings(s) {
  S.preset = s.preset;
  S.custom = s.custom || {};
  S.policy = Object.assign({}, TL.DEFAULT_POLICY, s.policy);
  S.naming = Object.assign({}, S.naming, s.naming);
  S.whole = Object.assign({ mode: 'none', mb: TL.EMAIL_MB }, s.whole);
}

function preset() { return TL.resolvePreset(S.preset, S.custom); }

function download(blob, name) {
  const a = el('a', { href: URL.createObjectURL(blob), download: name, style: 'display:none' });
  document.body.appendChild(a);
  a.click();
  setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 8000);
}

function today() {
  const d = new Date();
  return { y: d.getFullYear(), mo: d.getMonth() + 1, d: d.getDate(), h: d.getHours(), mi: d.getMinutes(), s: d.getSeconds() };
}
function stampText(t) { return t.y + '-' + String(t.mo).padStart(2, '0') + '-' + String(t.d).padStart(2, '0'); }

function itemById(id) { return S.files.find(f => f.id === id); }
function selectedItem() { return itemById(S.selected) || S.files[0] || null; }
function stopProblem(it) { return it.rec && it.rec.problems.find(p => p.level === 'stop'); }
// A copy is packed only if reading it back found nothing the person chose to remove.
function packable(it) { return !it.exclude && it.out && it.out.blob && it.out.verify && it.out.verify.ok; }
