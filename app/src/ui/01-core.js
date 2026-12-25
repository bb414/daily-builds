// ---------------------------------------------------------------- small helpers
const M = FH;
const $ = (sel, root) => (root || document).querySelector(sel);
const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
function el(tag, attrs, kids) {
  const node = document.createElement(tag);
  if (attrs) {
    Object.keys(attrs).forEach((k) => {
      const v = attrs[k];
      if (v === null || v === undefined || v === false) return;
      if (k === 'class') node.className = v;
      else if (k === 'text') node.textContent = v;
      else if (k === 'html') node.innerHTML = v;
      else if (k.slice(0, 2) === 'on') node.addEventListener(k.slice(2), v);
      else if (k === 'style') node.setAttribute('style', v);
      else node.setAttribute(k, v === true ? '' : v);
    });
  }
  (kids || []).forEach((kid) => { if (kid !== null && kid !== undefined && kid !== false) node.appendChild(typeof kid === 'string' ? document.createTextNode(kid) : kid); });
  return node;
}
function svgEl(tag, attrs) {
  const node = document.createElementNS('http://www.w3.org/2000/svg', tag);
  Object.keys(attrs || {}).forEach((k) => node.setAttribute(k, attrs[k]));
  return node;
}
function fmtBytes(n) {
  if (n < 1024) return n + ' bytes';
  if (n < 1024 * 1024) return Math.round(n / 1024) + ' KB';
  return (n / (1024 * 1024)).toFixed(1) + ' MB';
}
function b64decode(s) {
  const bin = atob(s);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
  return out;
}
const reduceMotion = (() => { try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return false; } })();
const nextFrame = () => new Promise((r) => requestAnimationFrame(() => r()));
const pause = (ms) => new Promise((r) => setTimeout(r, ms));

function status(msg, bad) {
  const s = $('#status');
  s.textContent = msg || '';
  s.classList.toggle('bad', !!bad);
}

// Browser storage can be missing or blocked inside a frame, so every use is guarded.
const store = {
  get(key) { try { const v = window.localStorage.getItem('foldhere:' + key); return v ? JSON.parse(v) : null; } catch (e) { return null; } },
  set(key, value) { try { window.localStorage.setItem('foldhere:' + key, JSON.stringify(value)); return true; } catch (e) { return false; } },
};

// Save bytes as a file. Works inside a frame: the link is clicked in this document.
function download(bytes, name, type) {
  const blob = bytes instanceof Blob ? bytes : new Blob([bytes], { type: type || 'application/octet-stream' });
  const url = URL.createObjectURL(blob);
  const a = el('a', { href: url, download: name });
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

// ---------------------------------------------------------------- the packed libraries
async function gunzip(id) {
  const node = document.getElementById(id);
  if (!node) throw new Error(id + ' is missing from the page');
  if (typeof DecompressionStream === 'undefined') throw new Error('This browser is too old to unpack the PDF tools. A current Chrome, Edge, Firefox or Safari will work.');
  const text = node.textContent;
  const bin = b64decode(text.slice(text.indexOf('*/') + 2).trim());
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
        // the worker runs on the page itself, which also works inside frames and offline
        await runScript(new TextDecoder().decode(await gunzip('lib-pdfworker')));
        await runScript(new TextDecoder().decode(await gunzip('lib-pdfjs')));
        return window.pdfjsLib;
      }
      if (name === 'pdflib') {
        await runScript(new TextDecoder().decode(await gunzip('lib-pdflib')));
        return window.PDFLib;
      }
      throw new Error('unknown library ' + name);
    })();
  }
  return libCache[name];
}

// ---------------------------------------------------------------- state
const SAMPLE_NOTES = {
  booklet: "The sample is an invented rugby club's 14-page matchday programme.",
  handout: 'The sample is a set of invented lecture slides, one of them blank by mistake.',
  poster: "The sample is an invented sweet shop's Christmas window poster, made at A4.",
  cards: "The sample is an invented society's membership card, front and back.",
};
const SAMPLE_SETTINGS = { handout: { perSheet: 3, lines: true } };

const S = {
  job: 'booklet',
  settings: { booklet: Object.assign({}, M.BOOKLET_DEFAULTS), handout: Object.assign({}, M.HANDOUT_DEFAULTS), poster: Object.assign({}, M.POSTER_DEFAULTS), cards: Object.assign({}, M.CARD_DEFAULTS) },
  files: [],          // files read in (see 02-read.js)
  rejected: [],       // files that could not be used, with the reason
  pageOptions: { split: 'auto', useTrim: true, dropBlank: false },
  order: null,        // page ids in the order chosen, or null for as they came
  turns: {},          // page id -> extra clockwise turn
  pages: [],          // the pages in order, for the model
  baseDecisions: [],
  plan: null,
  sample: true,
  sampleCache: {},
  printing: { manual: false, reverseBacks: false, turnBacks: false },
  made: null,
  heroFace: 'front',
};
