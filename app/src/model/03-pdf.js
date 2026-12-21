/* ---------------------------------------------------------------------------
   Reading a PDF file: objects, the cross-reference table (classic tables, xref
   streams and object streams), filters, the standard password handler and the
   page tree. When the cross-reference table is missing or wrong (a damaged or
   cut-short file) the objects are found by walking the file instead.
--------------------------------------------------------------------------- */

function PName(name) { this.name = name; }
function PRef(num, gen) { this.num = num; this.gen = gen; }
function PStr(bytes, hex) { this.bytes = bytes; this.hex = !!hex; }
function POp(op) { this.op = op; }
function PStream(dict, raw, num, gen) { this.dict = dict; this.raw = raw; this.num = num; this.gen = gen; }
CF.PName = PName; CF.PRef = PRef; CF.PStr = PStr; CF.POp = POp; CF.PStream = PStream;

const WS = new Uint8Array(256);
[0, 9, 10, 12, 13, 32].forEach(function (c) { WS[c] = 1; });
const DELIM = new Uint8Array(256);
'()<>[]{}/%'.split('').forEach(function (c) { DELIM[c.charCodeAt(0)] = 1; });

function Lexer(bytes, pos, end) {
  this.b = bytes;
  this.pos = pos || 0;
  this.end = end === undefined ? bytes.length : end;
}

Lexer.prototype.skipSpace = function () {
  const b = this.b;
  for (;;) {
    while (this.pos < this.end && WS[b[this.pos]]) this.pos++;
    if (this.pos < this.end && b[this.pos] === 37) {
      while (this.pos < this.end && b[this.pos] !== 10 && b[this.pos] !== 13) this.pos++;
    } else return;
  }
};

/* One token: a number, PName, PStr, POp (keywords and operators), or one of
   the strings '[' ']' '<<' '>>' '{' '}'. Returns undefined at the end. */
Lexer.prototype.next = function () {
  this.skipSpace();
  const b = this.b;
  if (this.pos >= this.end) return undefined;
  const c = b[this.pos];
  if (c === 91) { this.pos++; return '['; }
  if (c === 93) { this.pos++; return ']'; }
  if (c === 123) { this.pos++; return '{'; }
  if (c === 125) { this.pos++; return '}'; }
  if (c === 60) {
    if (b[this.pos + 1] === 60) { this.pos += 2; return '<<'; }
    return this.hexString();
  }
  if (c === 62) {
    if (b[this.pos + 1] === 62) { this.pos += 2; return '>>'; }
    this.pos++;
    return this.next();
  }
  if (c === 40) return this.literalString();
  if (c === 47) {
    this.pos++;
    let s = '';
    while (this.pos < this.end && !WS[b[this.pos]] && !DELIM[b[this.pos]]) {
      const ch = b[this.pos];
      if (ch === 35 && this.pos + 2 < this.end) {
        const h = parseInt(String.fromCharCode(b[this.pos + 1], b[this.pos + 2]), 16);
        if (!isNaN(h)) { s += String.fromCharCode(h); this.pos += 3; continue; }
      }
      s += String.fromCharCode(ch);
      this.pos++;
    }
    return new PName(s);
  }
  if ((c >= 48 && c <= 57) || c === 43 || c === 45 || c === 46) {
    const start = this.pos;
    this.pos++;
    while (this.pos < this.end) {
      const d = b[this.pos];
      if ((d >= 48 && d <= 57) || d === 46) this.pos++;
      else break;
    }
    let s = CF.latin1(b, start, this.pos);
    if (s === '-' || s === '+' || s === '.' || s === '-.') return 0;
    if (s.indexOf('-', 1) > 0) s = s.slice(0, s.indexOf('-', 1));
    const v = parseFloat(s);
    return isNaN(v) ? 0 : v;
  }
  const start = this.pos;
  while (this.pos < this.end && !WS[b[this.pos]] && !DELIM[b[this.pos]]) this.pos++;
  if (this.pos === start) { this.pos++; return this.next(); }
  return new POp(CF.latin1(b, start, this.pos));
};

Lexer.prototype.hexString = function () {
  const b = this.b;
  this.pos++;
  const out = [];
  let hi = -1;
  while (this.pos < this.end && b[this.pos] !== 62) {
    const c = b[this.pos++];
    let v = -1;
    if (c >= 48 && c <= 57) v = c - 48;
    else if (c >= 65 && c <= 70) v = c - 55;
    else if (c >= 97 && c <= 102) v = c - 87;
    if (v < 0) continue;
    if (hi < 0) hi = v; else { out.push((hi << 4) | v); hi = -1; }
  }
  if (hi >= 0) out.push(hi << 4);
  this.pos++;
  return new PStr(new Uint8Array(out), true);
};

Lexer.prototype.literalString = function () {
  const b = this.b;
  this.pos++;
  const out = [];
  let depth = 1;
  while (this.pos < this.end) {
    let c = b[this.pos++];
    if (c === 40) depth++;
    else if (c === 41) { if (--depth === 0) break; }
    else if (c === 92) {
      c = b[this.pos++];
      if (c === 110) c = 10;
      else if (c === 114) c = 13;
      else if (c === 116) c = 9;
      else if (c === 98) c = 8;
      else if (c === 102) c = 12;
      else if (c === 13) { if (b[this.pos] === 10) this.pos++; continue; }
      else if (c === 10) continue;
      else if (c >= 48 && c <= 55) {
        let v = c - 48;
        for (let k = 0; k < 2 && b[this.pos] >= 48 && b[this.pos] <= 55; k++) v = v * 8 + b[this.pos++] - 48;
        c = v & 255;
      }
    }
    out.push(c);
  }
  return new PStr(new Uint8Array(out), false);
};

/* Parser over a lexer; resolves "n g R" into PRef. */
function Parser(lexer) { this.lx = lexer; this.buf = []; }
Parser.prototype.tok = function () { return this.buf.length ? this.buf.shift() : this.lx.next(); };
Parser.prototype.peek = function (k) {
  while (this.buf.length <= k) {
    const t = this.lx.next();
    if (t === undefined) return undefined;
    this.buf.push(t);
  }
  return this.buf[k];
};
Parser.prototype.obj = function (depth) {
  depth = depth || 0;
  const t = this.tok();
  if (t === undefined) return undefined;
  if (depth > 200) return null;
  if (typeof t === 'number') {
    if (Number.isInteger(t) && t >= 0) {
      const g = this.peek(0), r = this.peek(1);
      if (typeof g === 'number' && Number.isInteger(g) && r instanceof POp && r.op === 'R') {
        this.buf.splice(0, 2);
        return new PRef(t, g);
      }
    }
    return t;
  }
  if (t === '[') {
    const arr = [];
    for (;;) {
      const p = this.peek(0);
      if (p === undefined) break;
      if (p === ']') { this.tok(); break; }
      if (p instanceof POp && (p.op === 'endobj' || p.op === 'stream')) break;
      arr.push(this.obj(depth + 1));
    }
    return arr;
  }
  if (t === '<<') {
    const d = Object.create(null);
    for (;;) {
      const k = this.peek(0);
      if (k === undefined) break;
      if (k === '>>') { this.tok(); break; }
      if (k instanceof POp && (k.op === 'endobj' || k.op === 'stream')) break;
      const key = this.tok();
      if (!(key instanceof PName)) continue;
      const nxt = this.peek(0);
      if (nxt === '>>' || nxt === undefined) { d[key.name] = null; continue; }
      d[key.name] = this.obj(depth + 1);
    }
    return d;
  }
  if (t instanceof POp) {
    if (t.op === 'true') return true;
    if (t.op === 'false') return false;
    if (t.op === 'null') return null;
  }
  return t;
};

/* ---- filters ----------------------------------------------------------- */

function unpredict(data, parms) {
  const pred = num(parms && parms.Predictor, 1);
  if (pred < 2) return data;
  const colors = num(parms.Colors, 1), bpc = num(parms.BitsPerComponent, 8), cols = num(parms.Columns, 1);
  const bpp = Math.max(1, Math.ceil(colors * bpc / 8));
  const rowLen = Math.ceil(colors * bpc * cols / 8);
  if (!(rowLen > 0)) return data;
  if (pred === 2) {
    const out = data.slice();
    for (let r = 0; r + rowLen <= out.length; r += rowLen) {
      for (let i = bpp; i < rowLen; i++) out[r + i] = (out[r + i] + out[r + i - bpp]) & 255;
    }
    return out;
  }
  const rows = Math.floor(data.length / (rowLen + 1));
  const out = new Uint8Array(rows * rowLen);
  let prev = new Uint8Array(rowLen);
  for (let r = 0; r < rows; r++) {
    const type = data[r * (rowLen + 1)];
    const row = data.subarray(r * (rowLen + 1) + 1, (r + 1) * (rowLen + 1));
    const cur = out.subarray(r * rowLen, (r + 1) * rowLen);
    for (let i = 0; i < rowLen; i++) {
      const a = i >= bpp ? cur[i - bpp] : 0, up = prev[i], c = i >= bpp ? prev[i - bpp] : 0;
      let v = row[i];
      if (type === 1) v += a;
      else if (type === 2) v += up;
      else if (type === 3) v += (a + up) >> 1;
      else if (type === 4) {
        const p = a + up - c, pa = Math.abs(p - a), pb = Math.abs(p - up), pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? up : c;
      }
      cur[i] = v & 255;
    }
    prev = cur;
  }
  return out;
}

function lzwDecode(data, early) {
  const out = [];
  let dict = [];
  const reset = function () { dict = []; for (let i = 0; i < 256; i++) dict.push([i]); dict.push(null, null); };
  reset();
  let bitPos = 0, width = 9, prev = null;
  const total = data.length * 8;
  while (bitPos + width <= total) {
    let code = 0;
    for (let k = 0; k < width; k++) {
      const byte = data[(bitPos + k) >> 3];
      code = (code << 1) | ((byte >> (7 - ((bitPos + k) & 7))) & 1);
    }
    bitPos += width;
    if (code === 256) { reset(); width = 9; prev = null; continue; }
    if (code === 257) break;
    let entry;
    if (code < dict.length && dict[code]) entry = dict[code];
    else if (prev) entry = prev.concat([prev[0]]);
    else break;
    for (const v of entry) out.push(v);
    if (prev) dict.push(prev.concat([entry[0]]));
    prev = entry;
    const lim = dict.length + early;
    if (lim >= 2048) width = 12; else if (lim >= 1024) width = 11; else if (lim >= 512) width = 10;
    if (dict.length >= 4096) { width = 12; }
  }
  return new Uint8Array(out);
}

function ascii85(data) {
  const out = [];
  let group = [];
  for (let i = 0; i < data.length; i++) {
    const c = data[i];
    if (c === 126) break;
    if (WS[c]) continue;
    if (c === 122 && group.length === 0) { out.push(0, 0, 0, 0); continue; }
    if (c < 33 || c > 117) continue;
    group.push(c - 33);
    if (group.length === 5) {
      let v = 0;
      for (const g of group) v = v * 85 + g;
      out.push((v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255);
      group = [];
    }
  }
  if (group.length > 1) {
    const n = group.length;
    while (group.length < 5) group.push(84);
    let v = 0;
    for (const g of group) v = v * 85 + g;
    const bytes = [(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255];
    for (let k = 0; k < n - 1; k++) out.push(bytes[k]);
  }
  return new Uint8Array(out);
}

function asciiHex(data) {
  const lx = new Lexer(CF.concat([CF.fromLatin1('<'), data, CF.fromLatin1('>')]));
  return lx.hexString().bytes;
}

function runLength(data) {
  const out = [];
  let i = 0;
  while (i < data.length) {
    const n = data[i++];
    if (n === 128) break;
    if (n < 128) { for (let k = 0; k <= n && i < data.length; k++) out.push(data[i++]); }
    else { const v = data[i++]; for (let k = 0; k < 257 - n; k++) out.push(v); }
  }
  return new Uint8Array(out);
}

const IMAGE_FILTERS = { DCTDecode: 1, DCT: 1, JPXDecode: 1, CCITTFaxDecode: 1, CCF: 1, JBIG2Decode: 1 };

/* Decodes a stream's bytes through its filters. Returns { data, complete,
   image } where image names an image filter left undecoded. */
CF.decodeFilters = function (raw, filters, parms) {
  let data = raw;
  let complete = true;
  for (let i = 0; i < filters.length; i++) {
    const f = filters[i];
    const p = parms[i] || null;
    if (f === 'FlateDecode' || f === 'Fl') {
      const r = CF.inflate(data);
      if (!r.complete) complete = false;
      data = unpredict(r.data, p);
    } else if (f === 'LZWDecode' || f === 'LZW') {
      data = unpredict(lzwDecode(data, num(p && p.EarlyChange, 1)), p);
    } else if (f === 'ASCII85Decode' || f === 'A85') data = ascii85(data);
    else if (f === 'ASCIIHexDecode' || f === 'AHx') data = asciiHex(data);
    else if (f === 'RunLengthDecode' || f === 'RL') data = runLength(data);
    else if (f === 'Crypt') continue;
    else if (IMAGE_FILTERS[f]) return { data, complete, image: f };
    else return { data: new Uint8Array(0), complete: false, unknown: f };
  }
  return { data, complete };
};

function num(v, dflt) { return typeof v === 'number' && isFinite(v) ? v : dflt; }
CF.num = num;

/* ---- the document ------------------------------------------------------ */

function PdfError(code, message) { this.code = code; this.message = message; }
CF.PdfError = PdfError;

function PdfDoc(bytes, password) {
  this.bytes = bytes;
  this.xref = new Map();
  this.cache = new Map();
  this.objStms = new Map();
  this.trailer = null;
  this.notes = [];
  this.rebuilt = false;
  this.crypt = null;
  this.cutShort = false;
  const head = CF.latin1(bytes, 0, Math.min(bytes.length, 1024));
  const at = head.indexOf('%PDF-');
  if (at < 0) throw new PdfError('not-pdf', 'This is not a PDF file.');
  this.version = head.slice(at + 5, at + 8);
  const tail = CF.latin1(bytes, Math.max(0, bytes.length - 2048));
  if (tail.indexOf('%%EOF') < 0) this.cutShort = true;
  let ok = false;
  try { ok = this.readXref(); } catch (e) { ok = false; }
  if (ok) ok = this.xrefLooksRight();
  if (!ok) this.rebuild();
  if (!this.trailer) this.trailer = {};
  if (this.cutShort && this.rebuilt) this.notes = this.notes.filter(function (n) { return n.indexOf('index of contents') < 0; });
  if (!this.trailer.Root && !this.xref.size) throw new PdfError('damaged', 'The file is too damaged to read: no part of it could be found.');
  this.setupCrypt(password);
}
CF.PdfDoc = PdfDoc;

PdfDoc.prototype.readXref = function () {
  const b = this.bytes;
  const tail = CF.latin1(b, Math.max(0, b.length - 1100));
  const k = tail.lastIndexOf('startxref');
  if (k < 0) return false;
  const m = /startxref\s+(\d+)/.exec(tail.slice(k));
  if (!m) return false;
  let offset = parseInt(m[1], 10);
  const seen = new Set();
  let trailer = null;
  while (offset >= 0 && offset < b.length && !seen.has(offset)) {
    seen.add(offset);
    const lx = new Lexer(b, offset);
    lx.skipSpace();
    let t;
    if (CF.latin1(b, lx.pos, lx.pos + 4) === 'xref') {
      lx.pos += 4;
      t = this.readXrefTable(lx);
      if (t && typeof t.XRefStm === 'number') this.readXrefStream(t.XRefStm);
    } else {
      t = this.readXrefStream(offset);
    }
    if (!t) return false;
    if (!trailer) trailer = t;
    offset = typeof t.Prev === 'number' ? t.Prev : -1;
  }
  this.trailer = trailer;
  return !!(trailer && trailer.Root);
};

PdfDoc.prototype.readXrefTable = function (lx) {
  const p = new Parser(lx);
  for (;;) {
    const a = p.peek(0);
    if (a instanceof POp && a.op === 'trailer') { p.tok(); break; }
    if (typeof a !== 'number') return null;
    const start = p.tok(), count = p.tok();
    if (typeof count !== 'number') return null;
    for (let i = 0; i < count; i++) {
      const off = p.tok(), gen = p.tok(), kind = p.tok();
      if (typeof off !== 'number' || !(kind instanceof POp)) return null;
      const n = start + i;
      if (kind.op === 'n' && !this.xref.has(n) && off > 0) this.xref.set(n, { type: 1, offset: off, gen });
      else if (!this.xref.has(n)) this.xref.set(n, { type: 0 });
    }
  }
  const d = p.obj();
  return d && typeof d === 'object' ? d : null;
};

PdfDoc.prototype.readXrefStream = function (offset) {
  const o = this.parseIndirectAt(offset, true);
  if (!o || !(o.value instanceof PStream)) return null;
  const st = o.value;
  const d = st.dict;
  if (!d.W || !Array.isArray(d.W)) return null;
  const data = this.decodeStream(st, true).data;
  const w = d.W.map(function (x) { return num(x, 0); });
  const index = Array.isArray(d.Index) ? d.Index : [0, num(d.Size, 0)];
  const rowLen = w[0] + w[1] + w[2];
  let pos = 0;
  const field = function (n, dflt) {
    if (!n) return dflt;
    let v = 0;
    for (let k = 0; k < n; k++) v = v * 256 + data[pos++];
    return v;
  };
  for (let s = 0; s + 1 < index.length; s += 2) {
    const start = index[s], count = index[s + 1];
    for (let i = 0; i < count; i++) {
      if (pos + rowLen > data.length) break;
      const type = field(w[0], 1), f2 = field(w[1], 0), f3 = field(w[2], 0);
      const n = start + i;
      if (this.xref.has(n)) continue;
      if (type === 1) this.xref.set(n, { type: 1, offset: f2, gen: f3 });
      else if (type === 2) this.xref.set(n, { type: 2, stream: f2, index: f3 });
      else this.xref.set(n, { type: 0 });
    }
  }
  return d;
};

PdfDoc.prototype.xrefLooksRight = function () {
  let checked = 0, bad = 0;
  for (const [n, e] of this.xref) {
    if (e.type !== 1) continue;
    if (++checked > 40) break;
    const s = CF.latin1(this.bytes, e.offset, Math.min(this.bytes.length, e.offset + 32));
    if (!new RegExp('^\\s*' + n + '\\s+\\d+\\s+obj').test(s)) bad++;
  }
  if (checked && bad > Math.max(1, checked / 10)) {
    this.notes.push('Its index of contents pointed to the wrong places, so the file was read object by object.');
    return false;
  }
  return true;
};

/* Walks the whole file for "n g obj" when the index is missing or wrong. */
PdfDoc.prototype.rebuild = function () {
  this.rebuilt = true;
  this.xref = new Map();
  this.cache = new Map();
  const b = this.bytes;
  const re = /(\d+)[ \t\r\n\f\0]+(\d+)[ \t\r\n\f\0]+obj\b/g;
  const text = CF.latin1(b);
  let m;
  while ((m = re.exec(text))) {
    const before = m.index === 0 ? ' ' : text[m.index - 1];
    if (/[0-9]/.test(before)) continue;
    this.xref.set(parseInt(m[1], 10), { type: 1, offset: m.index, gen: parseInt(m[2], 10) });
  }
  let trailer = null;
  let t = text.lastIndexOf('trailer');
  while (t >= 0 && !trailer) {
    try {
      const d = new Parser(new Lexer(b, t + 7)).obj();
      if (d && d.Root) trailer = d;
    } catch (e) { /* keep looking */ }
    t = t > 0 ? text.lastIndexOf('trailer', t - 1) : -1;
  }
  // object streams found on the walk add the objects packed inside them
  for (const [n, e] of Array.from(this.xref)) {
    const head = text.slice(e.offset, e.offset + 200);
    if (/\/Type\s*\/ObjStm/.test(head)) {
      try {
        const st = this.get(n);
        if (st instanceof PStream) {
          const list = this.objStmIndex(n, st);
          list.forEach(function (pair, i) { if (!this.xref.has(pair[0])) this.xref.set(pair[0], { type: 2, stream: n, index: i }); }, this);
        }
      } catch (err) { /* skip */ }
    }
    if (!trailer && /\/Type\s*\/XRef/.test(head)) {
      try {
        const st = this.get(n);
        if (st instanceof PStream && st.dict.Root) trailer = st.dict;
      } catch (err) { /* skip */ }
    }
  }
  if (!trailer) {
    for (const [n] of this.xref) {
      try {
        const o = this.get(n);
        if (o && o.Type instanceof PName && o.Type.name === 'Catalog') { trailer = { Root: new PRef(n, 0) }; break; }
      } catch (err) { /* skip */ }
    }
  }
  if (trailer && !trailer.Encrypt) {
    for (let k = text.lastIndexOf('/Encrypt'); k >= 0; k = -1) {
      const d = new Parser(new Lexer(b, k + 8)).obj();
      if (d instanceof PRef || (d && typeof d === 'object')) trailer.Encrypt = d;
    }
  }
  if (trailer && !trailer.ID) {
    const k = text.lastIndexOf('/ID');
    if (k >= 0) {
      const d = new Parser(new Lexer(b, k + 3)).obj();
      if (Array.isArray(d)) trailer.ID = d;
    }
  }
  this.trailer = trailer;
  if (!this.cutShort) this.notes.push('Its index of contents was missing or broken, so the file was read object by object.');
};

PdfDoc.prototype.parseIndirectAt = function (offset, noDecrypt) {
  const lx = new Lexer(this.bytes, offset);
  const p = new Parser(lx);
  const n = p.tok(), g = p.tok(), kw = p.tok();
  if (typeof n !== 'number' || typeof g !== 'number' || !(kw instanceof POp) || kw.op !== 'obj') return null;
  let value = p.obj();
  const after = p.peek(0);
  if (after instanceof POp && after.op === 'stream' && value && typeof value === 'object' && !Array.isArray(value)) {
    p.buf = [];
    let pos = lx.pos;
    const b = this.bytes;
    // the lexer stopped right after the keyword; skip its end of line
    if (b[pos] === 13 && b[pos + 1] === 10) pos += 2;
    else if (b[pos] === 10 || b[pos] === 13) pos += 1;
    let len = value.Length;
    if (len instanceof PRef) {
      try { len = this.get(len); } catch (e) { len = null; }
    }
    let end = -1;
    if (typeof len === 'number' && len >= 0 && pos + len <= b.length) {
      const check = CF.latin1(b, pos + len, Math.min(b.length, pos + len + 24));
      if (/^\s*endstream/.test(check)) end = pos + len;
    }
    if (end < 0) {
      const text = CF.latin1(b, pos, Math.min(b.length, pos + Math.max(4096, (typeof len === 'number' ? len : 0) + 4096)));
      let k = text.indexOf('endstream');
      if (k < 0) {
        const all = CF.latin1(b, pos);
        k = all.indexOf('endstream');
        if (k < 0) { k = all.length; this.cutShort = true; }
      }
      end = pos + k;
      while (end > pos && (b[end - 1] === 10 || b[end - 1] === 13)) end--;
    }
    value = new PStream(value, b.subarray(pos, end), n, g);
  }
  if (!noDecrypt && this.crypt && value !== undefined) value = this.decryptObj(value, n, g);
  return { num: n, gen: g, value };
};

PdfDoc.prototype.objStmIndex = function (n, st) {
  if (this.objStms.has(n)) return this.objStms.get(n).pairs;
  const data = this.decodeStream(st).data;
  const count = num(st.dict.N, 0), first = num(st.dict.First, 0);
  const lx = new Lexer(data, 0, first);
  const pairs = [];
  for (let i = 0; i < count; i++) {
    const a = lx.next(), o = lx.next();
    if (typeof a !== 'number' || typeof o !== 'number') break;
    pairs.push([a, o]);
  }
  this.objStms.set(n, { pairs, data, first });
  return pairs;
};

PdfDoc.prototype.get = function (ref) {
  const n = ref instanceof PRef ? ref.num : ref;
  if (this.cache.has(n)) return this.cache.get(n);
  const e = this.xref.get(n);
  let v = null;
  this.cache.set(n, null);
  if (e && e.type === 1) {
    const o = this.parseIndirectAt(e.offset);
    if (o && o.num === n) v = o.value;
  } else if (e && e.type === 2) {
    const st = this.get(e.stream);
    if (st instanceof PStream) {
      this.objStmIndex(e.stream, st);
      const info = this.objStms.get(e.stream);
      let pair = info.pairs[e.index];
      if (!pair || pair[0] !== n) pair = info.pairs.find(function (p) { return p[0] === n; });
      if (pair) {
        const p = new Parser(new Lexer(info.data, info.first + pair[1]));
        v = p.obj();
      }
    }
  }
  if (v === undefined) v = null;
  this.cache.set(n, v);
  return v;
};

/* Follows references until a direct value. */
PdfDoc.prototype.r = function (v) {
  let guard = 0;
  while (v instanceof PRef && guard++ < 32) v = this.get(v);
  return v;
};

PdfDoc.prototype.decodeStream = function (st, raw) {
  if (!(st instanceof PStream)) return { data: new Uint8Array(0), complete: false };
  if (st.decoded && !raw) return st.decoded;
  const d = st.dict;
  let filters = this.r(d.Filter);
  let parms = this.r(d.DecodeParms) || this.r(d.DP);
  if (!Array.isArray(filters)) filters = filters ? [filters] : [];
  if (!Array.isArray(parms)) parms = [parms];
  const names = filters.map(function (f) { f = this.r(f); return f instanceof PName ? f.name : ''; }, this);
  const ps = names.map(function (n, i) { return this.r(parms[i]) || null; }, this);
  const res = CF.decodeFilters(st.raw, names, ps);
  if (!raw) st.decoded = res;
  return res;
};

/* ---- passwords --------------------------------------------------------- */

const PAD = CF.fromLatin1('\x28\xBF\x4E\x5E\x4E\x75\x8A\x41\x64\x00\x4E\x56\xFF\xFA\x01\x08\x2E\x2E\x00\xB6\xD0\x68\x3E\x80\x2F\x0C\xA9\xFE\x64\x53\x69\x7A');

function padPassword(pw) {
  const b = CF.fromLatin1(pw || '');
  const out = new Uint8Array(32);
  const n = Math.min(32, b.length);
  out.set(b.subarray(0, n));
  out.set(PAD.subarray(0, 32 - n), n);
  return out;
}

function strBytes(v) { return v instanceof PStr ? v.bytes : new Uint8Array(0); }

PdfDoc.prototype.setupCrypt = function (password) {
  const enc = this.r(this.trailer.Encrypt);
  if (!enc) return;
  const filter = enc.Filter instanceof PName ? enc.Filter.name : '';
  if (filter !== 'Standard') throw new PdfError('cert', 'This PDF is locked to a certificate or a digital rights system, not a password, so it cannot be opened here.');
  const V = num(enc.V, 0), R = num(enc.R, 2);
  const O = strBytes(enc.O), U = strBytes(enc.U);
  const P = num(enc.P, -1) | 0;
  const id0 = Array.isArray(this.trailer.ID) ? strBytes(this.r(this.trailer.ID[0])) : new Uint8Array(0);
  let method = 'rc4';
  let len = num(enc.Length, 40) / 8;
  const encryptMeta = enc.EncryptMetadata !== false;
  let stmIdentity = false, strIdentity = false;
  if (V >= 4) {
    const cf = this.r(enc.CF) || {};
    const pick = function (nameObj) {
      const name = nameObj instanceof PName ? nameObj.name : 'Identity';
      if (name === 'Identity') return 'identity';
      const f = cf[name] || {};
      const cfm = f.CFM instanceof PName ? f.CFM.name : 'None';
      if (cfm === 'AESV2') return 'aes128';
      if (cfm === 'AESV3') return 'aes256';
      if (cfm === 'V2') return 'rc4';
      return 'identity';
    };
    const sm = pick(enc.StmF), sm2 = pick(enc.StrF);
    stmIdentity = sm === 'identity';
    strIdentity = sm2 === 'identity';
    method = sm !== 'identity' ? sm : sm2;
    if (method === 'aes128') len = 16;
    if (V === 4 && method === 'rc4') len = num((cf.StdCF || {}).Length, 16);
    if (len > 16 && method !== 'aes256') len = len / 8;
  }
  let key = null;
  this.unlockedWith = null;
  if (R >= 5) {
    const tryPw = function (pw) {
      const p = CF.utf8Encode(pw).subarray(0, 127);
      const valSalt = U.subarray(32, 40), keySalt = U.subarray(40, 48);
      if (bytesEq(hashR6(p, valSalt, new Uint8Array(0), R), U.subarray(0, 32))) {
        const k = hashR6(p, keySalt, new Uint8Array(0), R);
        return CF.aesDecrypt(k, strBytes(enc.UE), new Uint8Array(16), true);
      }
      const u48 = U.subarray(0, 48);
      if (bytesEq(hashR6(p, O.subarray(32, 40), u48, R), O.subarray(0, 32))) {
        const k = hashR6(p, O.subarray(40, 48), u48, R);
        return CF.aesDecrypt(k, strBytes(enc.OE), new Uint8Array(16), true);
      }
      return null;
    };
    key = tryPw('');
    if (key) this.unlockedWith = 'none';
    else if (password) { key = tryPw(password); if (key) this.unlockedWith = 'password'; }
    method = 'aes256';
  } else {
    const userKey = function (pw) {
      const parts = [padPassword(pw), O.subarray(0, 32), new Uint8Array([P & 255, (P >>> 8) & 255, (P >>> 16) & 255, (P >>> 24) & 255]), id0];
      if (R >= 4 && !encryptMeta) parts.push(new Uint8Array([255, 255, 255, 255]));
      let h = CF.md5(CF.concat(parts));
      const n = R === 2 ? 5 : len;
      if (R >= 3) for (let i = 0; i < 50; i++) h = CF.md5(h.subarray(0, n));
      const k = h.slice(0, n);
      let ok;
      if (R === 2) ok = bytesEq(CF.rc4(k, PAD), U.subarray(0, 32));
      else {
        let x = CF.rc4(k, CF.md5(CF.concat([PAD, id0])));
        for (let i = 1; i <= 19; i++) x = CF.rc4(k.map(function (b) { return b ^ i; }), x);
        ok = bytesEq(x, U.subarray(0, 16));
      }
      return ok ? k : null;
    };
    const ownerToUser = function (pw) {
      let h = CF.md5(padPassword(pw));
      const n = R === 2 ? 5 : len;
      if (R >= 3) for (let i = 0; i < 50; i++) h = CF.md5(h);
      const k = h.subarray(0, n);
      let x = O.subarray(0, 32);
      if (R === 2) x = CF.rc4(k, x);
      else for (let i = 19; i >= 0; i--) x = CF.rc4(k.map(function (b) { return b ^ i; }), x);
      let s = CF.latin1(x);
      const padAt = CF.latin1(PAD);
      for (let cut = 0; cut <= 32; cut++) {
        if (padAt.startsWith(s.slice(cut))) { s = s.slice(0, cut); break; }
      }
      return s;
    };
    key = userKey('');
    if (key) this.unlockedWith = 'none';
    else if (password) {
      key = userKey(password);
      if (key) this.unlockedWith = 'password';
      else { key = userKey(ownerToUser(password)); if (key) this.unlockedWith = 'owner'; }
    }
  }
  if (!key) {
    throw new PdfError(password ? 'wrong-password' : 'password',
      password ? 'That password does not open this file.' : 'This statement is locked with a password.');
  }
  this.crypt = { key, method, R, stmIdentity, strIdentity, encryptMeta, encNum: this.trailer.Encrypt instanceof PRef ? this.trailer.Encrypt.num : -1 };
  this.cache = new Map();
  this.objStms = new Map();
  this.locked = { R, method, needed: this.unlockedWith !== 'none' };
};

function bytesEq(a, b) {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return false;
  return true;
}

function hashR6(pw, salt, udata, R) {
  let K = CF.sha256(CF.concat([pw, salt, udata]));
  if (R === 5) return K;
  let i = 0;
  for (;;) {
    const unit = CF.concat([pw, K, udata]);
    const K1 = new Uint8Array(unit.length * 64);
    for (let r = 0; r < 64; r++) K1.set(unit, r * unit.length);
    const E = CF.aesEncryptCbcNoPad(K.subarray(0, 16), K.subarray(16, 32), K1);
    let sum = 0;
    for (let k = 0; k < 16; k++) sum += E[k];
    const m = sum % 3;
    K = m === 0 ? CF.sha256(E) : m === 1 ? CF.sha384(E) : CF.sha512(E);
    i++;
    if (i >= 64 && E[E.length - 1] <= i - 32) break;
  }
  return K.subarray(0, 32);
}
CF.hashR6 = hashR6;

PdfDoc.prototype.objKey = function (n, g) {
  const c = this.crypt;
  if (c.method === 'aes256') return c.key;
  const parts = [c.key, new Uint8Array([n & 255, (n >> 8) & 255, (n >> 16) & 255, g & 255, (g >> 8) & 255])];
  if (c.method === 'aes128') parts.push(CF.fromLatin1('sAlT'));
  return CF.md5(CF.concat(parts)).subarray(0, Math.min(16, c.key.length + 5));
};

PdfDoc.prototype.decryptBytes = function (bytes, n, g, isStream) {
  const c = this.crypt;
  if ((isStream && c.stmIdentity) || (!isStream && c.strIdentity)) return bytes;
  const k = this.objKey(n, g);
  if (c.method === 'rc4') return CF.rc4(k, bytes);
  if (bytes.length < 16) return bytes;
  return CF.aesDecrypt(k, bytes);
};

PdfDoc.prototype.decryptObj = function (v, n, g) {
  if (n === this.crypt.encNum) return v;
  const self = this;
  const walk = function (x, depth) {
    if (depth > 64) return x;
    if (x instanceof PStr) return new PStr(self.decryptBytes(x.bytes, n, g, false), x.hex);
    if (Array.isArray(x)) return x.map(function (y) { return walk(y, depth + 1); });
    if (x instanceof PStream) {
      const d = walk(x.dict, depth + 1);
      const type = d.Type instanceof PName ? d.Type.name : '';
      if (type === 'XRef') return x;
      if (type === 'Metadata' && !self.crypt.encryptMeta) return new PStream(d, x.raw, n, g);
      return new PStream(d, self.decryptBytes(x.raw, n, g, true), n, g);
    }
    if (x && typeof x === 'object' && !(x instanceof PName) && !(x instanceof PRef) && !(x instanceof POp)) {
      const o = Object.create(null);
      for (const k in x) o[k] = walk(x[k], depth + 1);
      return o;
    }
    return x;
  };
  return walk(v, 0);
};

/* ---- pages ------------------------------------------------------------- */

PdfDoc.prototype.pages = function () {
  if (this._pages) return this._pages;
  const out = [];
  const seen = new Set();
  const self = this;
  const inheritKeys = ['Resources', 'MediaBox', 'CropBox', 'Rotate'];
  const walk = function (ref, inherited, depth) {
    if (depth > 64) return;
    const key = ref instanceof PRef ? ref.num : null;
    if (key !== null) { if (seen.has(key)) return; seen.add(key); }
    const node = self.r(ref);
    if (!node || typeof node !== 'object') return;
    const inh = Object.assign({}, inherited);
    for (const k of inheritKeys) if (node[k] !== undefined) inh[k] = node[k];
    const type = node.Type instanceof PName ? node.Type.name : '';
    const kids = self.r(node.Kids);
    if (type === 'Pages' || (Array.isArray(kids) && type !== 'Page')) {
      if (Array.isArray(kids)) for (const k of kids) walk(k, inh, depth + 1);
    } else {
      out.push({ node, ref: key, Resources: self.r(inh.Resources) || {}, MediaBox: self.r(inh.MediaBox), CropBox: self.r(inh.CropBox), Rotate: num(self.r(inh.Rotate), 0) });
    }
  };
  let root = null;
  try { root = this.trailer.Root ? this.r(this.trailer.Root) : null; } catch (e) { root = null; }
  if (root && root.Pages) walk(root.Pages, {}, 0);
  if (!out.length) {
    // page tree lost (cut short or damaged): use every page object found
    const nums = Array.from(this.xref.keys()).sort(function (a, b) { return a - b; });
    for (const n of nums) {
      let o = null;
      try { o = this.get(n); } catch (e) { o = null; }
      if (o && typeof o === 'object' && o.Type instanceof PName && o.Type.name === 'Page') {
        const parent = this.r(o.Parent) || {};
        out.push({ node: o, ref: n, Resources: this.r(o.Resources) || this.r(parent.Resources) || {}, MediaBox: this.r(o.MediaBox) || this.r(parent.MediaBox), CropBox: this.r(o.CropBox), Rotate: num(this.r(o.Rotate !== undefined ? o.Rotate : parent.Rotate), 0) });
      }
    }
    if (out.length) this.notes.push('Its list of pages was missing, so the pages were found one by one.');
  }
  if (!out.length) throw new PdfError('damaged', this.cutShort ? 'The file stops before any of its pages: the download was cut short too early to rescue anything. Download it again.' : 'No pages could be found in this file: it is too damaged to read.');
  for (const p of out) {
    let box = Array.isArray(p.CropBox) && p.CropBox.length === 4 ? p.CropBox : p.MediaBox;
    if (!Array.isArray(box) || box.length !== 4) box = [0, 0, 595.28, 841.89];
    box = box.map(function (v) { return num(self.r(v), 0); });
    p.box = [Math.min(box[0], box[2]), Math.min(box[1], box[3]), Math.max(box[0], box[2]), Math.max(box[1], box[3])];
    p.rotate = ((Math.round(p.Rotate / 90) * 90) % 360 + 360) % 360;
  }
  this._pages = out;
  return out;
};

/* The bytes of a page's content streams joined, and whether any were cut. */
PdfDoc.prototype.pageContent = function (page) {
  let c = this.r(page.node.Contents);
  if (!c) return { data: new Uint8Array(0), complete: true, missing: !page.node.Contents ? false : true };
  if (!Array.isArray(c)) c = [c];
  const parts = [];
  let complete = true;
  let missing = false;
  for (const s of c) {
    const st = this.r(s);
    if (!(st instanceof PStream)) { missing = true; continue; }
    const r = this.decodeStream(st);
    if (!r.complete) complete = false;
    parts.push(r.data, CF.fromLatin1('\n'));
  }
  return { data: CF.concat(parts), complete, missing };
};
