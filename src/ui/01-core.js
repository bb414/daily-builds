// ---------------------------------------------------------------- core
const M = YNH;
const $ = (s, root) => (root || document).querySelector(s);
const $$ = (s, root) => Array.from((root || document).querySelectorAll(s));
const REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

// h('div.class#id', {attrs}, children...)
function h(tag, attrs, ...kids) {
  const m = /^([a-z0-9]+)((?:[.#][\w-]+)*)$/i.exec(tag);
  const node = document.createElement(m ? m[1] : tag);
  if (m && m[2]) for (const part of m[2].match(/[.#][\w-]+/g)) { if (part[0] === '.') node.classList.add(part.slice(1)); else node.id = part.slice(1); }
  if (attrs && (typeof attrs !== 'object' || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const k in attrs || {}) {
    const v = attrs[k];
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k === 'html') node.innerHTML = v;
    else if (k === 'style' && typeof v === 'object') Object.assign(node.style, v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  const add = (k) => { if (k === null || k === undefined || k === false) return; if (Array.isArray(k)) k.forEach(add); else node.append(k instanceof Node ? k : document.createTextNode(String(k))); };
  kids.forEach(add);
  return node;
}
function plural(n, one, many) { return `${n} ${n === 1 ? one : (many || one + 's')}`; }
function words(n) { return ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'][n] || String(n); }
function say(msg) { const l = $('#live'); l.textContent = ''; setTimeout(() => { l.textContent = msg; }, 30); }
function sizeText(n) { return n < 1024 ? `${n} bytes` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`; }
function store(key, value) { try { localStorage.setItem('ynh:' + key, JSON.stringify(value)); } catch (e) { /* storage can be off inside a frame */ } }
function recall(key) { try { const v = localStorage.getItem('ynh:' + key); return v ? JSON.parse(v) : null; } catch (e) { return null; } }

// ---------------------------------------------------------------- packed libraries
async function gunzip(id) {
  const node = document.getElementById(id);
  if (!node) throw new Error(`${id} is missing from the page`);
  if (typeof DecompressionStream === 'undefined') throw new Error('This browser is too old to unpack the PDF tools. Try a current Chrome, Edge, Firefox or Safari.');
  const bin = M.b64decode(node.textContent.trim());
  const stream = new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Uint8Array(await new Response(stream).arrayBuffer());
}
function runScript(code) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(new Blob([code], { type: 'text/javascript' }));
    const s = document.createElement('script');
    s.src = url;
    s.onload = () => { URL.revokeObjectURL(url); resolve(); };
    s.onerror = () => reject(new Error('A packed library would not start.'));
    document.head.appendChild(s);
  });
}
const libCache = {};
function lib(name) {
  if (!libCache[name]) {
    libCache[name] = (async () => {
      if (name === 'pdfjs') {
        // the worker runs on the page itself, which works inside frames too
        await runScript(new TextDecoder().decode(await gunzip('lib-pdfworker')));
        await runScript(new TextDecoder().decode(await gunzip('lib-pdfjs')));
        return window.pdfjsLib;
      }
      if (name === 'pdflib') {
        await runScript(new TextDecoder().decode(await gunzip('lib-pdflib')));
        await runScript(new TextDecoder().decode(await gunzip('lib-fontkit')));
        return window.PDFLib;
      }
      if (name === 'archivo') return gunzip('font-archivo');
      if (name === 'archivo-bold') return gunzip('font-archivo-bold');
      throw new Error('unknown library ' + name);
    })();
  }
  return libCache[name];
}

// ---------------------------------------------------------------- state
const S = {
  listFile: null, list: null, headerRow: null,
  templates: [], fonts: [], metrics: {},
  overrides: {}, settings: M.defaultSettings(), include: {}, edits: {},
  own: [], ownMatch: null, shared: [],
  run: null, plan: null,
  current: 0, selBox: null, placing: false,
  proofId: null, checked: new Set(), showAll: false,
  outputs: { perPerson: true, combined: true, emails: true, log: true, tidied: false, project: false },
  made: null, making: false, sample: true, sampleName: 'Winter Case Cup run', later: null,
};
let nextId = 1;

function metricsFor(font) {
  if (font === 'helvetica') return M.helveticaMetrics(false);
  if (font === 'helvetica-bold') return M.helveticaMetrics(true);
  if (font && font.startsWith('custom:')) { const f = S.fonts.find((x) => 'custom:' + x.name === font); return f ? f.metrics : S.metrics.archivo; }
  return font === 'archivo-bold' ? S.metrics['archivo-bold'] : S.metrics.archivo;
}

// Something typed but not yet taken in (a cell still open, a menu being
// searched by typing) waits here, and is settled before files are made.
function settleLater(fn, ms) { settleNow(); S.later = { fn, timer: setTimeout(settleNow, ms) }; }
function settleNow() { if (!S.later) return; const { fn, timer } = S.later; clearTimeout(timer); S.later = null; fn(); }

// Redrawing replaces the control in use, so find its twin and stay on it.
function keepFocus(draw) {
  const a = document.activeElement;
  const home = a && a.closest && a.closest('section, nav');
  const name = (n) => n.id || n.getAttribute('aria-label') || n.textContent.trim().slice(0, 60);
  const was = home && home.id && a !== home ? { home: home.id, tag: a.tagName, name: name(a), id: a.dataset.id } : null;
  draw();
  if (!was || document.contains(a)) return;
  const twins = $$(`#${was.home} ${was.tag}`);
  const twin = twins.find((n) => (was.id && n.dataset.id === was.id) || name(n) === was.name);
  if (twin) twin.focus({ preventScroll: true });
}

// Rebuild the run and its plan from the state, then redraw what depends on it.
function recompute(opts) {
  opts = opts || {};
  // anything made or checked before this change is out of date
  if (S.made) S.made.stale = true;
  if (!opts.sameOutput) S.checked = new Set();
  if (!S.list) { S.run = null; S.plan = null; renderAll(opts); return; }
  S.run = M.makeRun(S.list, S.templates, S.settings, S.overrides, S.include, S.edits);
  S.plan = M.planRun(S.run);
  S.ownMatch = S.own.length ? M.matchFiles(S.own.map((f) => f.name), S.plan, S.run) : null;
  if (S.metrics.archivo) M.checkPdfFits(S.run, S.plan, metricsFor, S.fonts);
  const inc = S.plan.people.filter((e) => e.included);
  if (S.proofId === null || !inc.some((e) => e.id === S.proofId)) S.proofId = S.plan.proof[0] ? S.plan.proof[0].id : inc[0] ? inc[0].id : null;
  renderAll(opts);
}

function renderAll(opts) { keepFocus(() => drawAll(opts || {})); }
function drawAll(opts) {
  const skip = opts.skip || [];
  if (!skip.includes('a1')) renderA1();
  if (!skip.includes('a2')) renderA2(opts);
  if (!skip.includes('a3')) renderA3(opts);
  if (!skip.includes('a4')) renderA4();
  renderTitleBlock();
  renderLede();
}

function currentTemplate() { return S.templates[Math.min(S.current, S.templates.length - 1)] || null; }
function entryById(id) { return S.plan ? S.plan.people.find((e) => e.id === id) : null; }
function includedEntries() { return S.plan ? S.plan.people.filter((e) => e.included) : []; }
function columnsList() { return S.list ? S.list.columns.map((c) => c.name) : []; }
