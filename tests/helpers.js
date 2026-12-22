'use strict';
// Shared helpers for the model tests: loading the model exactly as it ships
// in app/index.html, reading the samples, seeded randomness, small builders
// for test mail (MIME text, TNEF streams), the Python sample writers as an
// independent reference, a worker with a hard time limit, and a tiny stand-in
// for the browser document so the archive page script can be run.

const fs = require('node:fs');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { Worker } = require('node:worker_threads');

const ROOT = path.resolve(__dirname, '..');
const APP = path.join(ROOT, 'app', 'index.html');
const SAMPLES = path.join(ROOT, 'samples');

// --- The model --------------------------------------------------------------

function modelSource() {
  const html = fs.readFileSync(APP, 'utf8');
  const a = html.indexOf('/* MODEL START */');
  const end = '/* MODEL END */';
  const b = html.indexOf(end);
  if (a < 0 || b < a) throw new Error('app/index.html has no model block: run python3 tools/build_app.py');
  return html.slice(a, b + end.length);
}

function evaluateModel(code) {
  const mod = { exports: {} };
  const CC = new Function('module', code + '\nreturn CC;')(mod);
  return { CC, mod };
}

// What tools/build_app.py would put between the markers today.
function expectedModelSource() {
  const dir = path.join(ROOT, 'src', 'model');
  const parts = fs.readdirSync(dir).filter(f => f.endsWith('.js')).sort()
    .map(f => '// ' + f + '\n' + fs.readFileSync(path.join(dir, f), 'utf8'));
  return "/* MODEL START */\nconst CC = (function () {\n'use strict';\n" + parts.join('\n') +
    "\n})();\nif (typeof module !== 'undefined' && module.exports) module.exports = CC;\n/* MODEL END */";
}

// --- Samples ----------------------------------------------------------------

function sampleBytes(rel) { return new Uint8Array(fs.readFileSync(path.join(SAMPLES, rel))); }

function sampleFiles() {
  const top = fs.readdirSync(SAMPLES).filter(f => !f.endsWith('.py') && fs.statSync(path.join(SAMPLES, f)).isFile());
  const awk = fs.readdirSync(path.join(SAMPLES, 'awkward')).map(f => 'awkward/' + f);
  return top.concat(awk).sort();
}

// --- Bytes and text ----------------------------------------------------------

const enc = new TextEncoder();
const dec = new TextDecoder();
const bytes = s => enc.encode(s);
const text = b => dec.decode(b);
const crlf = s => s.replace(/\r?\n/g, '\r\n');
const hex = b => Buffer.from(b).toString('hex');

// mulberry32: small, fast and the same on every run.
function rng(seed) {
  let a = seed >>> 0;
  return function () {
    a = (a + 0x6D2B79F5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function randomBytes(seed, n) {
  const r = rng(seed);
  const out = new Uint8Array(n);
  for (let i = 0; i < n; i++) out[i] = Math.floor(r() * 256);
  return out;
}

// A minimal RFC 4180 reader, strict about line endings outside quotes.
function parseCsv(s) {
  const rows = [];
  let row = [], cell = '', q = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (q) {
      if (c === '"') { if (s[i + 1] === '"') { cell += '"'; i++; } else q = false; } else cell += c;
      continue;
    }
    if (c === '"') { q = true; continue; }
    if (c === ',') { row.push(cell); cell = ''; continue; }
    if (c === '\r' && s[i + 1] === '\n') { row.push(cell); rows.push(row); row = []; cell = ''; i++; continue; }
    if (c === '\n' || c === '\r') throw new Error('bare line break outside quotes at ' + i);
    cell += c;
  }
  if (cell || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

// --- TNEF (MS-OXTNEF) streams built by hand ----------------------------------

const le16 = v => [v & 255, (v >>> 8) & 255];
const le32 = v => [v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255];
const pad4 = a => { while (a.length % 4) a.push(0); return a; };
const utf16 = s => Array.from(Buffer.from(s, 'utf16le'));

function filetime(ms) {
  const v = (BigInt(ms) + 11644473600000n) * 10000n;
  return le32(Number(v & 0xFFFFFFFFn)).concat(le32(Number(v >> 32n)));
}

function tnefAttr(level, id, data) {
  data = Array.from(data);
  let sum = 0;
  for (const b of data) sum = (sum + b) & 0xFFFF;
  return [level].concat(le32(id), le32(data.length), data, le16(sum));
}

// props: [{type, id, value, guid?, name?, lid?}]
function mapiProps(props) {
  let out = le32(props.length);
  for (const p of props) {
    out = out.concat(le16(p.type), le16(p.id));
    if (p.id >= 0x8000) {
      out = out.concat(Array.from(p.guid || new Uint8Array(16)));
      if (p.name) { const nm = utf16(p.name + '\0'); out = out.concat(le32(1), le32(nm.length), pad4(nm)); }
      else out = out.concat(le32(0), le32(p.lid || 0));
    }
    const base = p.type & 0x0FFF, multi = (p.type & 0x1000) !== 0;
    if (base === 0x0003) {
      const vals = multi ? p.value : [p.value];
      if (multi) out = out.concat(le32(vals.length));
      for (const v of vals) out = out.concat(le32(v));
    } else if (base === 0x0040) {
      out = out.concat(filetime(p.value));
    } else {
      let data;
      if (base === 0x001F) data = utf16(p.value + '\0');
      else if (base === 0x001E) data = Array.from(p.value instanceof Uint8Array ? p.value : Buffer.from(p.value + '\0', 'latin1'));
      else data = Array.from(p.value);
      out = out.concat(le32(1), le32(data.length), pad4(data));
    }
  }
  return out;
}

// msg: {codepage, subject8 (bytes), props, attachments: [{title, data, props}]}
function tnef(msg) {
  let out = le32(0x223E9F78).concat(le16(0x0001));
  out = out.concat(tnefAttr(1, 0x00089006, le32(0x00010000)));
  out = out.concat(tnefAttr(1, 0x00069007, le32(msg.codepage || 1252).concat(le32(0))));
  out = out.concat(tnefAttr(1, 0x00078008, Array.from(Buffer.from('IPM.Microsoft Mail.Note\0', 'latin1'))));
  if (msg.subject8) out = out.concat(tnefAttr(1, 0x00018004, Array.from(msg.subject8).concat([0])));
  if (msg.props) out = out.concat(tnefAttr(1, 0x00069003, mapiProps(msg.props)));
  for (const a of msg.attachments || []) {
    out = out.concat(tnefAttr(2, 0x00069002, [1, 0, 255, 255, 255, 255, 255, 255, 255, 255, 0, 0, 0, 0]));
    if (a.title) out = out.concat(tnefAttr(2, 0x00018010, Array.from(Buffer.from(a.title + '\0', 'latin1'))));
    if (a.data) out = out.concat(tnefAttr(2, 0x0006800F, a.data));
    if (a.props) out = out.concat(tnefAttr(2, 0x00069005, mapiProps(a.props)));
  }
  return Uint8Array.from(out);
}

// --- Python: the sample writers are the reference for what the files hold ----

// sys.argv[1] is the samples folder; args follow it; input arrives on stdin.
// -I keeps the environment out, -B keeps bytecode files out of samples/.
function python(code, args, input) {
  const r = spawnSync('python3', ['-I', '-B', '-c', code, SAMPLES].concat(args || []), {
    cwd: ROOT, encoding: 'utf8', input: input || '', maxBuffer: 256 * 1024 * 1024, timeout: 180000,
  });
  if (r.error || r.status !== 0) return { ok: false, error: r.error ? r.error.message : r.stderr };
  return { ok: true, out: r.stdout };
}

function pythonJson(code, args, input) {
  const r = python(code, args, input);
  if (!r.ok) return null;
  try { return JSON.parse(r.out); } catch (e) { return null; }
}

const PY_PREFIX = 'import sys, json, base64, hashlib, datetime as dt\nsys.path.insert(0, sys.argv[1])\nimport writers as W\n';

// --- A worker with a hard time limit -------------------------------------
// fn is (CC, input) => result (or a promise); it is sent as source text and
// run against a fresh copy of the shipped model. A synchronous endless loop
// cannot be stopped by a test timeout, but terminating the worker can.

function inWorker(fn, input, timeoutMs) {
  const src = "const { parentPort, workerData } = require('node:worker_threads');\n" +
    "const CC = new Function('module', workerData.model + '\\nreturn CC;')({ exports: {} });\n" +
    'const fn = (' + fn.toString() + ');\n' +
    'Promise.resolve().then(() => fn(CC, workerData.input)).then(' +
    'r => parentPort.postMessage({ ok: true, r }), e => parentPort.postMessage({ ok: false, e: String(e && e.stack || e) }));';
  return new Promise((resolve, reject) => {
    const w = new Worker(src, { eval: true, workerData: { model: modelSource(), input } });
    const timer = setTimeout(() => { w.terminate(); reject(new Error('worker did not finish within ' + timeoutMs + ' ms')); }, timeoutMs);
    w.once('message', m => { clearTimeout(timer); w.terminate(); m.ok ? resolve(m.r) : reject(new Error(m.e)); });
    w.once('error', e => { clearTimeout(timer); reject(e); });
  });
}

// --- A stand-in for the browser document, enough for the archive script ------

function fakeDocument(jsonText) {
  const make = tag => {
    const el = {
      tagName: tag, children: [], attrs: {}, value: '', srcdoc: '', onclick: null, oninput: null, _html: '',
      setAttribute(k, v) { this.attrs[k] = String(v); },
      removeAttribute(k) { delete this.attrs[k]; },
      appendChild(c) { this.children.push(c); return c; },
      querySelectorAll(sel) {
        const out = [];
        const walk = n => { for (const c of n.children) { if (c.tagName === sel) out.push(c); walk(c); } };
        walk(this);
        return out;
      },
      querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    };
    Object.defineProperty(el, 'innerHTML', {
      get() { return this._html; },
      set(v) { this._html = String(v); this.children = []; },
    });
    return el;
  };
  const byId = { data: make('script'), list: make('ol'), read: make('section'), q: make('input') };
  byId.data.textContent = jsonText;
  return { getElementById: id => byId[id] || null, createElement: make, els: byId };
}

module.exports = {
  ROOT, APP, SAMPLES, modelSource, evaluateModel, expectedModelSource, sampleBytes, sampleFiles,
  enc, dec, bytes, text, crlf, hex, rng, randomBytes, parseCsv,
  tnef, mapiProps, tnefAttr, filetime, python, pythonJson, PY_PREFIX, inWorker, fakeDocument,
};
