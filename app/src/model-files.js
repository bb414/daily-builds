/* ---------- Rules files, logs and names ---------- */

const DEFAULT_RULES = () => ({
  tool: 'nothing-underneath', version: VERSION,
  purpose: 'landlord',
  kinds: kindsForPurpose('landlord'),
  words: [], keep: [],
  statement: 'spending', statementKeep: [],
  templates: [],
  style: { fill: 'black', label: false },
  quality: { dpi: 200, format: 'jpeg', jpegQuality: 0.82 },
  extras: { metadata: true, comments: true, changes: true, hidden: true, attachments: true, forms: 'flatten', links: false, bookmarks: true, scripts: true, layers: true, earlier: true, rebuildHidden: true, flattenAll: false }
});

// Read a saved rules file (from this app or the Python companion), keeping
// only settings we know and reporting anything we had to ignore.
function parseRules(json) {
  const base = DEFAULT_RULES();
  const notes = [];
  let obj;
  try { obj = typeof json === 'string' ? JSON.parse(json) : json; } catch (e) { return { rules: base, notes: ['That file is not a rules file (it is not valid JSON).'], ok: false }; }
  if (!obj || typeof obj !== 'object') return { rules: base, notes: ['That file is empty.'], ok: false };
  if (obj.tool && obj.tool !== 'nothing-underneath') notes.push('This file was made by another tool; using what fits.');
  if (obj.purpose && PURPOSE_BY_ID[obj.purpose]) { base.purpose = obj.purpose; base.kinds = kindsForPurpose(obj.purpose); base.statement = PURPOSE_BY_ID[obj.purpose].statement; }
  else if (obj.purpose) notes.push('Unknown purpose "' + obj.purpose + '"; using "' + PURPOSES[0].short + '".');
  if (obj.kinds && typeof obj.kinds === 'object') for (const k of Object.keys(obj.kinds)) { if (KIND_BY_ID[k]) base.kinds[k] = !!obj.kinds[k]; else notes.push('Ignored unknown kind "' + k + '".'); }
  const strList = v => Array.isArray(v) ? v.map(x => String(x).trim()).filter(Boolean).slice(0, 500) : [];
  base.words = strList(obj.words);
  base.keep = strList(obj.keep);
  base.statementKeep = strList(obj.statementKeep);
  if (['none', 'spending', 'all'].includes(obj.statement)) base.statement = obj.statement;
  if (Array.isArray(obj.templates)) base.templates = obj.templates.filter(t => t && [t.x, t.y, t.w, t.h].every(v => typeof v === 'number' && v >= 0 && v <= 1.0001)).map(t => ({ x: t.x, y: t.y, w: t.w, h: t.h, pages: String(t.pages || 'all'), file: t.file ? String(t.file) : '', label: t.label ? String(t.label) : '' }));
  if (obj.style) { if (['black', 'white'].includes(obj.style.fill)) base.style.fill = obj.style.fill; base.style.label = !!obj.style.label; }
  if (obj.quality) {
    const d = Number(obj.quality.dpi); if (d >= 72 && d <= 600) base.quality.dpi = Math.round(d);
    if (['jpeg', 'png'].includes(obj.quality.format)) base.quality.format = obj.quality.format;
    const q = Number(obj.quality.jpegQuality); if (q >= 0.3 && q <= 1) base.quality.jpegQuality = q;
  }
  if (obj.extras && typeof obj.extras === 'object') for (const k of Object.keys(base.extras)) if (k in obj.extras) base.extras[k] = k === 'forms' ? (['flatten', 'remove', 'keep'].includes(obj.extras.forms) ? obj.extras.forms : base.extras.forms) : !!obj.extras[k];
  return { rules: base, notes, ok: true };
}

function rulesToJson(rules) {
  const r = JSON.parse(JSON.stringify(rules));
  r.tool = 'nothing-underneath'; r.version = VERSION;
  return JSON.stringify(r, null, 2) + '\n';
}

function csvCell(v) {
  const s = v == null ? '' : String(v);
  return /[",\n\r]/.test(s) || /^[=+\-@]/.test(s) ? '"' + (/^[=+\-@]/.test(s) ? "'" : '') + s.replace(/"/g, '""') + '"' : s;
}

function toCsv(rows, cols) {
  return '\ufeff' + [cols.map(c => csvCell(c.label)).join(','), ...rows.map(r => cols.map(c => csvCell(typeof c.get === 'function' ? c.get(r) : r[c.key])).join(','))].join('\r\n') + '\r\n';
}

// The record of what was taken out. By default it says what kind of thing went
// and where, never the thing itself, so the log is safe to keep with the file.
function redactionLog(entries, withText) {
  const cols = [
    { label: 'File', key: 'file' }, { label: 'Page or part', key: 'where' }, { label: 'What', get: r => (KIND_BY_ID[r.kind] || { short: r.kind }).short },
    { label: 'Why', key: 'why' }, { label: 'Characters removed', get: r => r.text ? r.text.length : '' }
  ];
  if (withText) cols.push({ label: 'Original text (keep this file private)', key: 'text' });
  return toCsv(entries, cols);
}

/* ---------- Handing over: a note to send with the files ---------- */

const KIND_PHRASE = Object.assign(Object.create(null), {
  word: 'some names and words', covered: 'details someone had blacked out but left in the file', txn: 'what my payments were for',
  email: 'email addresses', phone: 'phone numbers', iban: 'IBANs', card: 'card numbers', cardend: 'the last digits of cards and accounts',
  sortcode: 'sort codes', account: 'account numbers', ni: 'my National Insurance number', nhs: 'NHS numbers', dob: 'dates of birth',
  ref: 'reference numbers', postcode: 'postcodes', address: 'addresses', name: 'names', money: 'amounts', date: 'dates',
  url: 'web addresses', ip: 'IP addresses', box: 'areas I covered by hand'
});

const KEEP_SENTENCE = Object.assign(Object.create(null), {
  landlord: 'My name, address, the dates and the amounts are as they were.',
  official: 'Everything else, including my name, is as it was.',
  public: 'Names, addresses and contact details are covered as well.',
  anonymise: 'People, places and dates have been replaced with blocks.'
});

function listWords(items) {
  if (items.length <= 1) return items.join('');
  return items.slice(0, -1).join(', ') + ' and ' + items[items.length - 1];
}

// Count what a redaction record took out, by kind, most first.
function summariseLog(log) {
  const counts = new Map();
  for (const l of log || []) counts.set(l.kind, (counts.get(l.kind) || 0) + 1);
  return [...counts].map(([kind, count]) => ({ kind, count, label: (KIND_BY_ID[kind] || { short: kind === 'box' ? 'Box drawn by hand' : kind }).short }))
    .sort((a, b) => b.count - a.count || PRIORITY.indexOf(a.kind) - PRIORITY.indexOf(b.kind));
}

// A short note to paste into the email the files go with, saying what was
// taken out (in words, never the details themselves) and what was not.
function handoverNote(files, purposeId) {
  const names = files.map(f => f.outName);
  const kinds = [];
  for (const f of files) for (const k of summariseLog(f.log)) if (!kinds.includes(k.kind)) kinds.push(k.kind);
  // Only kinds of detail are described; a page that could not be drawn is not one.
  const phrases = kinds.filter(k => KIND_PHRASE[k]).map(k => KIND_PHRASE[k]).filter((v, i, a) => a.indexOf(v) === i);
  const lines = [];
  lines.push('Attached ' + (names.length === 1 ? 'is ' : 'are ') + listWords(names) + '.');
  if (phrases.length) lines.push('Before sending, I took out ' + listWords(phrases) + '.');
  if (KEEP_SENTENCE[purposeId]) lines.push(KEEP_SENTENCE[purposeId]);
  lines.push((names.length === 1 ? 'The copy was' : 'Each copy was') + ' checked afterwards: the details are removed from the file, not just covered over.');
  return lines.join(' ');
}

function outputName(name, suffix) {
  const m = /^([\s\S]*?)(\.[A-Za-z0-9]{1,5})?$/.exec(String(name || 'document').replace(/[\r\n\t]+/g, ' '));
  const stem = (m[1] || 'document').replace(/[^\p{L}\p{N} ._\-]+/gu, '').trim() || 'document';
  return stem + ' ' + (suffix || 'redacted') + (m[2] || '');
}

function fileKind(name, bytes) {
  const n = String(name).toLowerCase();
  const b = bytes || new Uint8Array(0);
  const head = latin1(b.subarray(0, Math.min(b.length, 1024)));
  if (head.includes('%PDF-')) return 'pdf';
  if (b[0] === 0x50 && b[1] === 0x4b) return /\.xlsx$/.test(n) ? 'xlsx' : (/\.(docx|docm|dotx)$/.test(n) ? 'docx' : 'zip');
  if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47) return 'png';
  if (b[0] === 0xff && b[1] === 0xd8) return 'jpeg';
  if (head.startsWith('RIFF') && head.slice(8, 12) === 'WEBP') return 'webp';
  if (head.startsWith('GIF8')) return 'gif';
  if (b[0] === 0xd0 && b[1] === 0xcf && b[2] === 0x11 && b[3] === 0xe0) return 'ole';
  if (/ftyp(heic|heix|mif1|hevc)/.test(head.slice(4, 16))) return 'heic';
  if (/\.pdf$/.test(n)) return 'pdf-broken';
  return 'unknown';
}

const UNSUPPORTED = {
  ole: 'This is an old-style Word, Excel or Outlook file (.doc, .xls, .msg). Open it and save it as .docx or as a PDF, then put that in.',
  heic: 'This is an iPhone HEIC photo, which this browser cannot draw. Take a screenshot of it, or export it as JPEG, and put that in.',
  zip: 'This is a zip file. Unzip it and put the documents in one by one.',
  'pdf-broken': 'This file is named .pdf but does not start like a PDF. It may be cut short or not a PDF at all.',
  unknown: 'Nothing underneath reads PDFs, Word documents (.docx), Excel workbooks (.xlsx) and pictures (PNG, JPEG, WebP, GIF). This file is none of those.'
};

/* ---------- Zip (Word and Excel files are zips of XML) ---------- */

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
  return t;
})();

function crc32(data) {
  let c = 0xffffffff;
  for (let i = 0; i < data.length; i++) c = CRC_TABLE[(c ^ data[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

const te = typeof TextEncoder !== 'undefined' ? new TextEncoder() : null;
const td = typeof TextDecoder !== 'undefined' ? new TextDecoder('utf-8') : null;
function utf8(s) { return te.encode(s); }
function fromUtf8(b) { return td.decode(b); }

async function streamThrough(bytes, stream) {
  const blob = new Blob([bytes]);
  const out = await new Response(blob.stream().pipeThrough(stream)).arrayBuffer();
  return new Uint8Array(out);
}

async function inflateRaw(bytes) { return streamThrough(bytes, new DecompressionStream('deflate-raw')); }
async function deflateRaw(bytes) { return streamThrough(bytes, new CompressionStream('deflate-raw')); }

function u16(b, o) { return b[o] | (b[o + 1] << 8); }
function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }

// When a zip's table of contents is missing (the file was cut short), read
// the parts one after another from the start and keep every complete one.
async function unzipRescue(bytes) {
  const b = bytes;
  const entries = [];
  let p = 0;
  while (p + 30 <= b.length && u32(b, p) === 0x04034b50) {
    const flags = u16(b, p + 6), method = u16(b, p + 8);
    const csize = u32(b, p + 18), nlen = u16(b, p + 26), elen = u16(b, p + 28);
    const name = fromUtf8(b.subarray(p + 30, p + 30 + nlen));
    const start = p + 30 + nlen + elen;
    if (flags & 1) throw new Error('This document is password-protected. Open it, remove the password and save a copy.');
    if (flags & 8 || start + csize > b.length) break;
    const raw = b.subarray(start, start + csize);
    try { entries.push({ name, data: method === 0 ? raw.slice() : await inflateRaw(raw) }); } catch (e) { break; }
    p = start + csize;
  }
  if (!entries.length) throw new Error('The file is not a complete zip and nothing in it could be rescued.');
  entries.rescued = true;
  return entries;
}

async function unzip(bytes) {
  const b = bytes;
  let eocd = -1;
  for (let i = b.length - 22; i >= Math.max(0, b.length - 65557); i--) if (u32(b, i) === 0x06054b50) { eocd = i; break; }
  if (eocd < 0) {
    if (u32(b, 0) === 0x04034b50) return unzipRescue(b);
    throw new Error('The file is not a complete zip: its table of contents is missing (it may be cut short).');
  }
  const count = u16(b, eocd + 10);
  let p = u32(b, eocd + 16);
  if (p === 0xffffffff || count === 0xffff) throw new Error('This file uses the large zip format, which is not supported.');
  const entries = [];
  for (let k = 0; k < count; k++) {
    if (u32(b, p) !== 0x02014b50) throw new Error('The zip table of contents is damaged.');
    const flags = u16(b, p + 8), method = u16(b, p + 10);
    const csize = u32(b, p + 20), nlen = u16(b, p + 28), elen = u16(b, p + 30), clen = u16(b, p + 32);
    const local = u32(b, p + 42);
    const name = fromUtf8(b.subarray(p + 46, p + 46 + nlen));
    p += 46 + nlen + elen + clen;
    if (flags & 1) throw new Error('This document is password-protected. Open it, remove the password (File, Info, Protect Document) and save a copy.');
    if (u32(b, local) !== 0x04034b50) throw new Error('A part of the zip ("' + name + '") is damaged.');
    const start = local + 30 + u16(b, local + 26) + u16(b, local + 28);
    const raw = b.subarray(start, start + csize);
    if (raw.length < csize) throw new Error('The file is cut short: "' + name + '" is incomplete.');
    let data;
    if (method === 0) data = raw.slice();
    else if (method === 8) data = await inflateRaw(raw);
    else throw new Error('"' + name + '" uses a compression this tool cannot unpack.');
    entries.push({ name, data });
  }
  return entries;
}

async function zip(entries) {
  const parts = [], central = [];
  let offset = 0;
  const DOS_TIME = 0, DOS_DATE = (2026 - 1980) << 9 | 1 << 5 | 1;
  for (const e of entries) {
    const name = utf8(e.name);
    const data = e.data instanceof Uint8Array ? e.data : utf8(String(e.data));
    const crc = crc32(data);
    let method = 0, body = data;
    if (!e.store && data.length > 64) {
      const d = await deflateRaw(data);
      if (d.length < data.length) { method = 8; body = d; }
    }
    const lh = new Uint8Array(30 + name.length);
    const dv = new DataView(lh.buffer);
    dv.setUint32(0, 0x04034b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, 0x0800, true); dv.setUint16(8, method, true);
    dv.setUint16(10, DOS_TIME, true); dv.setUint16(12, DOS_DATE, true); dv.setUint32(14, crc, true);
    dv.setUint32(18, body.length, true); dv.setUint32(22, data.length, true); dv.setUint16(26, name.length, true); dv.setUint16(28, 0, true);
    lh.set(name, 30);
    const ch = new Uint8Array(46 + name.length);
    const cv = new DataView(ch.buffer);
    cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 20, true); cv.setUint16(6, 20, true); cv.setUint16(8, 0x0800, true); cv.setUint16(10, method, true);
    cv.setUint16(12, DOS_TIME, true); cv.setUint16(14, DOS_DATE, true); cv.setUint32(16, crc, true); cv.setUint32(20, body.length, true); cv.setUint32(24, data.length, true);
    cv.setUint16(28, name.length, true); cv.setUint32(42, offset, true);
    ch.set(name, 46);
    parts.push(lh, body); central.push(ch);
    offset += lh.length + body.length;
  }
  const csize = central.reduce((s, c) => s + c.length, 0);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, entries.length, true); ev.setUint16(10, entries.length, true);
  ev.setUint32(12, csize, true); ev.setUint32(16, offset, true);
  const all = [...parts, ...central, end];
  const out = new Uint8Array(all.reduce((s, a) => s + a.length, 0));
  let o = 0;
  for (const a of all) { out.set(a, o); o += a.length; }
  return out;
}

/* ---------- XML, kept as a list of tags and text so nothing else changes ---------- */

function xmlTokens(xml) {
  const toks = [];
  const re = /<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<[^>]+>|[^<]+/g;
  let m;
  while ((m = re.exec(xml))) {
    const t = m[0];
    if (t[0] === '<' && t[1] !== '!' && t[1] !== '?') {
      const nm = /^<\/?([^\s/>]+)/.exec(t);
      toks.push({ t, tag: nm ? nm[1] : '', close: t[1] === '/', self: /\/>$/.test(t) });
    } else toks.push({ t, text: true });
  }
  return toks;
}

function xmlJoin(toks) { return toks.map(x => x.t).join(''); }

function decodeXml(s) {
  return s.replace(/&(#x[0-9a-f]+|#\d+|amp|lt|gt|quot|apos);/gi, (m, e) => {
    if (e[0] === '#') return String.fromCodePoint(e[1] === 'x' || e[1] === 'X' ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10));
    return { amp: '&', lt: '<', gt: '>', quot: '"', apos: "'" }[e.toLowerCase()];
  });
}

function encodeXml(s) { return s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
function encodeAttr(s) { return encodeXml(s).replace(/"/g, '&quot;'); }

function attr(tag, name) {
  const m = new RegExp('\\s' + name.replace(/[:.]/g, '\\$&') + '="([^"]*)"').exec(tag);
  return m ? decodeXml(m[1]) : null;
}

function setAttr(tag, name, value) {
  const re = new RegExp('(\\s' + name.replace(/[:.]/g, '\\$&') + '=")([^"]*)(")');
  return re.test(tag) ? tag.replace(re, (m, a, b, c) => a + encodeAttr(value) + c) : tag;
}

// Find the end of the element opened at token i (matching nested tags of the same name).
function elementEnd(toks, i) {
  if (toks[i].self) return i;
  const name = toks[i].tag;
  let depth = 0;
  for (let k = i; k < toks.length; k++) {
    const x = toks[k];
    if (x.text || x.tag !== name || x.self) continue;
    if (x.close) { depth--; if (depth === 0) return k; } else depth++;
  }
  return toks.length - 1;
}

// Remove whole elements (with everything inside) whose tag matches.
function dropElements(toks, test) {
  const out = [];
  let removed = 0;
  for (let i = 0; i < toks.length; i++) {
    const x = toks[i];
    if (!x.text && !x.close && test(x.tag, x)) { i = elementEnd(toks, i); removed++; continue; }
    out.push(x);
  }
  return { toks: out, removed };
}

// Remove only the opening and closing tags, keeping what is inside.
function unwrapElements(toks, test) {
  let n = 0;
  const out = toks.filter(x => { if (!x.text && test(x.tag, x)) { if (!x.close) n++; return false; } return true; });
  return { toks: out, removed: n };
}
