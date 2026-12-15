// Reading PDFs: objects, cross-reference tables of every vintage, locked files, and damaged ones
// (rebuilt by scanning for whatever objects survived).

class Name { constructor(name) { this.name = name; } }
const NAMES = new Map();
const N = (name) => { let n = NAMES.get(name); if (!n) { n = new Name(name); NAMES.set(name, n); } return n; };
class Ref { constructor(num, gen) { this.num = num; this.gen = gen; } get key() { return this.num; } }
class Str { constructor(s) { this.s = s; } }               // s holds one character per byte
class Op { constructor(op) { this.op = op; } }
class Stream { constructor(dict, raw) { this.dict = dict; this.raw = raw; } }
class PdfProblem extends Error { constructor(code, message) { super(message); this.code = code; } }

const isName = (v, name) => v instanceof Name && (name === undefined || v.name === name);
const isNum = (v) => typeof v === 'number';

const WS = new Uint8Array(256), DELIM = new Uint8Array(256);
for (const c of [0, 9, 10, 12, 13, 32]) WS[c] = 1;
for (const c of '()<>[]{}/%') DELIM[c.charCodeAt(0)] = 1;

class Lexer {
  constructor(bytes, pos = 0, end = bytes.length) { this.b = bytes; this.p = pos; this.end = end; }

  skip() {
    const { b, end } = this;
    while (this.p < end) {
      const c = b[this.p];
      if (WS[c]) this.p++;
      else if (c === 37) { while (this.p < end && b[this.p] !== 10 && b[this.p] !== 13) this.p++; }
      else break;
    }
  }

  // Returns a value, an Op for a bare word, or undefined at the end.
  next(refs = true) {
    this.skip();
    const { b, end } = this;
    if (this.p >= end) return undefined;
    const c = b[this.p];
    if (c === 47) return this.name();
    if ((c >= 48 && c <= 57) || c === 45 || c === 43 || c === 46) return this.number(refs);
    if (c === 40) return this.string();
    if (c === 60) return b[this.p + 1] === 60 ? this.dict(refs) : this.hex();
    if (c === 91) {
      this.p++;
      const out = [];
      for (;;) {
        this.skip();
        if (this.p >= end) return out;
        if (b[this.p] === 93) { this.p++; return out; }
        const v = this.next(refs);
        if (v === undefined) return out;
        if (v instanceof Op) { if (v.op === 'endobj' || v.op === 'endstream' || v.op === '>>') return out; continue; }
        out.push(v);
      }
    }
    if (c === 62 && b[this.p + 1] === 62) { this.p += 2; return new Op('>>'); }
    if (DELIM[c]) { this.p++; return new Op(String.fromCharCode(c)); }
    const from = this.p;
    while (this.p < end && !WS[b[this.p]] && !DELIM[b[this.p]]) this.p++;
    const word = Core.str(b, from, this.p);
    if (word === 'true') return true;
    if (word === 'false') return false;
    if (word === 'null') return null;
    return new Op(word);
  }

  name() {
    const { b, end } = this;
    let out = '';
    this.p++;
    while (this.p < end && !WS[b[this.p]] && !DELIM[b[this.p]]) {
      let c = b[this.p++];
      if (c === 35) {
        const h = parseInt(Core.str(b, this.p, this.p + 2), 16);
        if (!Number.isNaN(h) && /^[0-9a-f]{2}$/i.test(Core.str(b, this.p, this.p + 2))) { c = h; this.p += 2; }
      }
      out += String.fromCharCode(c);
    }
    return N(out);
  }

  number(refs) {
    const { b, end } = this, from = this.p;
    let real = false;
    while (this.p < end) {
      const c = b[this.p];
      if (c === 46) real = true; else if (!((c >= 48 && c <= 57) || c === 45 || c === 43)) break;
      this.p++;
    }
    const text = Core.str(b, from, this.p);
    let v = Number(text);
    if (Number.isNaN(v)) v = parseFloat(text.replace(/^[-+]*(?=[-+])/, '').replace(/(?!^)[-+].*$/, '')) || 0;
    if (refs && !real && v >= 0) {                        // "12 0 R"?
      const back = this.p;
      let q = back, gen = 0, digits = 0;
      while (q < end && WS[b[q]]) q++;
      while (q < end && b[q] >= 48 && b[q] <= 57 && digits < 6) { gen = gen * 10 + b[q] - 48; q++; digits++; }
      if (digits && q > back) {
        let r = q;
        while (r < end && WS[b[r]]) r++;
        if (r > q && b[r] === 82 && (r + 1 >= end || WS[b[r + 1]] || DELIM[b[r + 1]])) { this.p = r + 1; return new Ref(v, gen); }
      }
    }
    return v;
  }

  string() {
    const { b, end } = this;
    let out = '', depth = 1;
    this.p++;
    while (this.p < end) {
      const c = b[this.p++];
      if (c === 40) { depth++; out += '('; }
      else if (c === 41) { if (--depth === 0) break; out += ')'; }
      else if (c === 92) {
        const d = b[this.p++];
        if (d === 110) out += '\n'; else if (d === 114) out += '\r'; else if (d === 116) out += '\t';
        else if (d === 98) out += '\b'; else if (d === 102) out += '\f';
        else if (d >= 48 && d <= 55) {
          let v = d - 48;
          for (let i = 0; i < 2 && b[this.p] >= 48 && b[this.p] <= 55; i++) v = v * 8 + b[this.p++] - 48;
          out += String.fromCharCode(v & 255);
        } else if (d === 13) { if (b[this.p] === 10) this.p++; } else if (d !== 10 && d !== undefined) out += String.fromCharCode(d);
      } else if (c === 13) { out += '\n'; if (b[this.p] === 10) this.p++; }
      else out += String.fromCharCode(c);
    }
    return new Str(out);
  }

  hex() {
    const { b, end } = this;
    let h = '';
    this.p++;
    while (this.p < end && b[this.p] !== 62) {
      const c = b[this.p++];
      if ((c >= 48 && c <= 57) || (c >= 65 && c <= 70) || (c >= 97 && c <= 102)) h += String.fromCharCode(c);
    }
    this.p++;
    if (h.length & 1) h += '0';
    let out = '';
    for (let i = 0; i < h.length; i += 2) out += String.fromCharCode(parseInt(h.substr(i, 2), 16));
    return new Str(out);
  }

  dict(refs) {
    const out = new Map();
    this.p += 2;
    for (;;) {
      const k = this.next(refs);
      if (k === undefined) return out;
      if (k instanceof Op) { if (k.op === '>>' || k.op === 'endobj' || k.op === 'stream') return out; continue; }
      if (!(k instanceof Name)) continue;
      const v = this.next(refs);
      if (v === undefined) return out;
      if (v instanceof Op) { if (v.op === '>>') return out; continue; }
      out.set(k.name, v);
    }
  }
}

// ---- filters ----------------------------------------------------------------------------------

function inflate(data) {
  if (!data.length) return data;
  const zlib = data.length > 2 && (data[0] & 15) === 8 && ((data[0] << 8) | data[1]) % 31 === 0;
  try {
    return zlib ? fflate.unzlibSync(data) : fflate.inflateSync(data);
  } catch (e) {                                           // damaged: keep whatever comes out before the break
    const parts = [];
    const inf = new fflate.Inflate((chunk) => { if (chunk) parts.push(chunk); });
    const body = zlib ? data.subarray(2) : data;
    try {
      for (let i = 0; i < body.length; i += 512) inf.push(body.subarray(i, i + 512), i + 512 >= body.length);
    } catch (e2) { /* the good part is already in `parts` */ }
    return Core.concat(parts);
  }
}

function unpredict(data, parms) {
  const pred = parms.get('Predictor') || 1;
  if (pred <= 1) return data;
  const colors = parms.get('Colors') || 1, bpc = parms.get('BitsPerComponent') || 8, cols = parms.get('Columns') || 1;
  const bpp = Math.max(1, (colors * bpc + 7) >> 3), row = (colors * bpc * cols + 7) >> 3;
  if (pred === 2) {
    if (bpc !== 8) return data;
    const out = data.slice();
    for (let r = 0; r + row <= out.length; r += row) for (let i = bpp; i < row; i++) out[r + i] = (out[r + i] + out[r + i - bpp]) & 255;
    return out;
  }
  const rows = Math.ceil(data.length / (row + 1)), out = new Uint8Array(rows * row);
  for (let y = 0; y < rows; y++) {
    const s = y * (row + 1), d = y * row, type = data[s], up = d - row;
    for (let i = 0; i < row; i++) {
      const raw = s + 1 + i < data.length ? data[s + 1 + i] : 0;
      const a = i >= bpp ? out[d + i - bpp] : 0, b = y ? out[up + i] : 0;
      let v = raw;
      if (type === 1) v += a; else if (type === 2) v += b; else if (type === 3) v += (a + b) >> 1;
      else if (type === 4) {
        const c = y && i >= bpp ? out[up + i - bpp] : 0, p = a + b - c;
        const pa = Math.abs(p - a), pb = Math.abs(p - b), pc = Math.abs(p - c);
        v += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
      }
      out[d + i] = v & 255;
    }
  }
  return out;
}

function lzw(data, early = 1) {
  const out = [];
  let bits = 0, have = 0, width = 9, table = [], prev = null;
  const reset = () => { table = []; for (let i = 0; i < 256; i++) table.push([i]); table.push(null, null); width = 9; prev = null; };
  reset();
  for (let i = 0; i < data.length;) {
    while (have < width && i < data.length) { bits = ((bits << 8) | data[i++]) >>> 0; have += 8; if (have > 24) break; }
    if (have < width) break;
    const code = (bits >>> (have - width)) & ((1 << width) - 1);
    have -= width; bits &= (1 << have) - 1;
    if (code === 256) { reset(); continue; }
    if (code === 257) break;
    let entry = table[code];
    if (!entry) { if (!prev) break; entry = prev.concat(prev[0]); }
    for (const v of entry) out.push(v);
    if (prev) table.push(prev.concat(entry[0]));
    prev = entry;
    const n = table.length + early;
    width = n >= 2048 ? 12 : n >= 1024 ? 11 : n >= 512 ? 10 : 9;
  }
  return Uint8Array.from(out);
}

function ascii85(data) {
  const out = [];
  let t = 0, n = 0;
  for (const c of data) {
    if (WS[c]) continue;
    if (c === 126) break;
    if (c === 122 && n === 0) { out.push(0, 0, 0, 0); continue; }
    if (c < 33 || c > 117) continue;
    t = t * 85 + (c - 33); n++;
    if (n === 5) { out.push((t / 16777216) & 255, (t >>> 16) & 255, (t >>> 8) & 255, t & 255); t = 0; n = 0; }
  }
  if (n > 1) {
    for (let i = n; i < 5; i++) t = t * 85 + 84;
    const tail = [(t / 16777216) & 255, (t >>> 16) & 255, (t >>> 8) & 255];
    out.push(...tail.slice(0, n - 1));
  }
  return Uint8Array.from(out);
}

function asciiHex(data) {
  const lx = new Lexer(Core.concat([Core.bin('<'), data, Core.bin('>')]));
  return Core.bin(lx.hex().s);
}

function runLength(data) {
  const out = [];
  for (let i = 0; i < data.length;) {
    const n = data[i++];
    if (n === 128) break;
    if (n < 128) { for (let j = 0; j <= n && i < data.length; j++) out.push(data[i++]); }
    else { const v = data[i++]; for (let j = 0; j < 257 - n; j++) out.push(v); }
  }
  return Uint8Array.from(out);
}

const FILTER_ALIASES = { Fl: 'FlateDecode', LZW: 'LZWDecode', A85: 'ASCII85Decode', AHx: 'ASCIIHexDecode', RL: 'RunLengthDecode', DCT: 'DCTDecode', CCF: 'CCITTFaxDecode' };

// ---- the document -----------------------------------------------------------------------------

const PAD = Core.bin('\x28\xBF\x4E\x5E\x4E\x75\x8A\x41\x64\x00\x4E\x56\xFF\xFA\x01\x08\x2E\x2E\x00\xB6\xD0\x68\x3E\x80\x2F\x0C\xA9\xFE\x64\x53\x69\x7A');

class PdfDoc {
  constructor(bytes, password = '') {
    this.bytes = bytes;
    this.cache = new Map();
    this.stms = new Map();
    this.repaired = false;
    this.locked = false;                                  // had a password to open it
    this.restricted = false;                              // opens freely but carries "no editing" flags
    const head = Core.indexOf(bytes, '%PDF-', 0, Math.min(bytes.length, 4096));
    this.shift = head > 0 ? head : 0;
    try {
      this.readXref();
      if (!this.looksSound()) throw new PdfProblem('xref', 'page list missing');
    } catch (e) {
      this.rebuild();
    }
    this.unlock(password);
    if (!this.looksSound()) { this.rebuild(); this.unlock(password); }
    if (!this.looksSound()) throw new PdfProblem('damaged', 'This file is too damaged to read: no pages survive in it. Ask for it to be sent again.');
  }

  looksSound() {
    const root = this.get(this.trailer && this.trailer.get('Root'));
    return root instanceof Map && this.get(root.get('Pages')) instanceof Map;
  }

  readXref() {
    this.xref = new Map();
    this.trailer = null;
    const at = Core.lastIndexOf(this.bytes, 'startxref');
    if (at < 0) throw new PdfProblem('xref', 'no startxref');
    let pos = new Lexer(this.bytes, at + 9).next();
    const seen = new Set();
    const queue = [pos];
    while (queue.length) {
      pos = queue.shift();
      if (!isNum(pos) || seen.has(pos)) continue;
      seen.add(pos);
      const t = this.xrefAt(pos + this.shift);
      if (!this.trailer) this.trailer = t;
      if (isNum(t.get('XRefStm'))) queue.push(t.get('XRefStm'));
      if (isNum(t.get('Prev'))) queue.push(t.get('Prev'));
    }
  }

  xrefAt(pos) {
    const lx = new Lexer(this.bytes, pos);
    const first = lx.next(false);
    if (first instanceof Op && first.op === 'xref') {
      for (;;) {
        const start = lx.next(false);
        if (start instanceof Op && start.op === 'trailer') break;
        const count = lx.next(false);
        if (!isNum(start) || !isNum(count)) throw new PdfProblem('xref', 'bad table');
        for (let i = 0; i < count; i++) {
          const off = lx.next(false), gen = lx.next(false), kind = lx.next(false);
          if (!(kind instanceof Op)) throw new PdfProblem('xref', 'bad row');
          if (kind.op === 'n' && !this.xref.has(start + i)) this.xref.set(start + i, { off: off + this.shift, gen });
          else if (kind.op === 'f' && !this.xref.has(start + i)) this.xref.set(start + i, null);
        }
      }
      const t = lx.next();
      if (!(t instanceof Map)) throw new PdfProblem('xref', 'no trailer');
      return t;
    }
    if (!isNum(first)) throw new PdfProblem('xref', 'not a table');
    const obj = this.objectAt(pos, null, true);
    if (!(obj && obj.value instanceof Stream)) throw new PdfProblem('xref', 'not a stream');
    const { dict } = obj.value;
    const data = this.decode(obj.value);
    const w = dict.get('W'), index = dict.get('Index') || [0, dict.get('Size')];
    let p = 0;
    const read = (n, dflt) => { if (!n) return dflt; let v = 0; for (let i = 0; i < n; i++) v = v * 256 + data[p++]; return v; };
    for (let k = 0; k + 1 < index.length; k += 2) {
      for (let i = 0; i < index[k + 1] && p < data.length; i++) {
        const type = read(w[0], 1), a = read(w[1], 0), b = read(w[2], 0), num = index[k] + i;
        if (this.xref.has(num)) continue;
        this.xref.set(num, type === 1 ? { off: a + this.shift, gen: b } : type === 2 ? { stm: a, idx: b } : null);
      }
    }
    return dict;
  }

  // Walk the whole file noting every "12 0 obj", the last copy of each winning.
  rebuild() {
    this.repaired = true;
    this.cache.clear(); this.stms.clear();
    this.xref = new Map();
    const { bytes } = this;
    let trailer = null;
    const roots = [], packed = [];
    for (let p = Core.indexOf(bytes, 'obj'); p >= 0; p = Core.indexOf(bytes, 'obj', p + 3)) {
      if (p > 2 && bytes[p - 1] === 100) continue;        // endobj
      let q = p - 1;
      while (q >= 0 && WS[bytes[q]]) q--;
      const g2 = q;
      while (q >= 0 && bytes[q] >= 48 && bytes[q] <= 57) q--;
      if (q === g2 || !WS[bytes[q]]) continue;
      const gen = Number(Core.str(bytes, q + 1, g2 + 1));
      while (q >= 0 && WS[bytes[q]]) q--;
      const n2 = q;
      while (q >= 0 && bytes[q] >= 48 && bytes[q] <= 57) q--;
      if (q === n2) continue;
      const num = Number(Core.str(bytes, q + 1, n2 + 1));
      this.xref.set(num, { off: q + 1, gen });
      const o = this.objectAt(q + 1, null, true);
      const d = o && (o.value instanceof Stream ? o.value.dict : o.value);
      if (d instanceof Map) {
        const type = d.get('Type');
        if (isName(type, 'Catalog')) roots.push(new Ref(num, gen));
        if (isName(type, 'ObjStm')) packed.push(num);
        if (isName(type, 'XRef') && d.get('Root')) trailer = new Map([...(trailer || []), ...d]);
        if (o.value instanceof Stream && o.end > p) p = Math.max(p, o.end - 12);
      }
    }
    for (let p = Core.indexOf(bytes, 'trailer'); p >= 0; p = Core.indexOf(bytes, 'trailer', p + 7)) {
      const t = new Lexer(bytes, p + 7).next();
      if (t instanceof Map && (t.get('Root') || t.get('Encrypt'))) trailer = new Map([...(trailer || []), ...t]);
    }
    this.trailer = trailer || new Map();
    this.packed = packed;
    if (!this.trailer.get('Encrypt')) this.unpackAll();
    if (!(this.get(this.trailer.get('Root')) instanceof Map) && roots.length) this.trailer.set('Root', roots[roots.length - 1]);
    if (!this.looksSound()) this.adoptPages();
  }

  unpackAll() {                                           // after a rebuild, objects inside object streams
    for (const num of this.packed || []) {
      const s = this.stm(num);
      if (s) s.nums.forEach((n, idx) => { if (!this.xref.get(n)) this.xref.set(n, { stm: num, idx }); });
    }
  }

  adoptPages() {                                          // no page tree left: gather loose pages in file order
    const kids = [];
    let root = null;
    for (const [num, e] of [...this.xref].filter((x) => x[1]).sort((a, b) => (a[1].off || 0) - (b[1].off || 0))) {
      const v = this.get(new Ref(num, e.gen || 0));
      if (!(v instanceof Map)) continue;
      if (isName(v.get('Type'), 'Page')) kids.push(new Ref(num, e.gen || 0));
      if (isName(v.get('Type'), 'Catalog')) root = v;
    }
    if (!kids.length) return;
    const pages = new Map([['Type', N('Pages')], ['Kids', kids], ['Count', kids.length]]);
    root = root || new Map([['Type', N('Catalog')]]);
    root.set('Pages', pages);
    this.trailer.set('Root', root);
  }

  objectAt(off, num, raw = false) {
    const lx = new Lexer(this.bytes, off);
    const n = lx.next(false), gen = lx.next(false), word = lx.next(false);
    if (!isNum(n) || !(word instanceof Op) || !word.op.startsWith('obj')) return null;
    if (num !== null && n !== num) return null;
    if (word.op.length > 3) lx.p -= word.op.length - 3;
    let value = lx.next();
    if (value instanceof Op) value = null;
    if (value instanceof Map) {
      const back = lx.p;
      const kw = lx.next(false);
      if (kw instanceof Op && kw.op.startsWith('stream')) {
        let s = lx.p - (kw.op.length - 6);
        if (this.bytes[s] === 13) s++;
        if (this.bytes[s] === 10) s++;
        let len = value.get('Length');
        if (len instanceof Ref) len = raw && !this.xref.get(len.num) ? null : this.get(len);
        let end = isNum(len) ? s + len : -1;
        if (end < s || end > this.bytes.length || !this.endsStream(end)) {
          end = Core.indexOf(this.bytes, 'endstream', s);
          if (end < 0) { end = Core.indexOf(this.bytes, 'endobj', s); if (end < 0) end = this.bytes.length; }
          if (this.bytes[end - 1] === 10) end--;
          if (this.bytes[end - 1] === 13) end--;
        }
        value = new Stream(value, this.bytes.subarray(s, end));
        lx.p = end;
      } else lx.p = back;
    }
    return { value, num: n, gen, end: lx.p };
  }

  endsStream(end) {
    let p = end;
    while (p < end + 4 && WS[this.bytes[p]]) p++;
    return Core.indexOf(this.bytes, 'endstream', p, p + 9) === p;
  }

  stm(num) {
    if (this.stms.has(num)) return this.stms.get(num);
    this.stms.set(num, null);
    const s = this.get(new Ref(num, 0));
    if (!(s instanceof Stream)) return null;
    const data = this.decode(s), first = this.get(s.dict.get('First')), count = this.get(s.dict.get('N'));
    const lx = new Lexer(data), nums = [], offs = [];
    for (let i = 0; i < count; i++) { nums.push(lx.next(false)); offs.push(lx.next(false)); }
    const out = { data, nums, offs: offs.map((o) => o + first) };
    this.stms.set(num, out);
    return out;
  }

  // Follow references until something real turns up. Anything missing is null.
  get(v) {
    for (let hops = 0; v instanceof Ref && hops < 32; hops++) v = this.load(v);
    return v === undefined || v instanceof Ref ? null : v;
  }

  load(ref) {
    if (this.cache.has(ref.num)) return this.cache.get(ref.num);
    const e = this.xref.get(ref.num);
    let value = null;
    this.cache.set(ref.num, null);
    if (e && e.off !== undefined) {
      const o = this.objectAt(e.off, ref.num);
      if (o) value = this.decryptObject(o.value, ref.num, o.gen);
      else if (!this.repaired) { this.rebuild(); if (this.crypt) this.unpackAll(); return this.load(ref); }
    } else if (e) {
      const s = this.stm(e.stm);
      if (s) {
        let i = e.idx;
        if (s.nums[i] !== ref.num) i = s.nums.indexOf(ref.num);
        if (i >= 0) { value = new Lexer(s.data, s.offs[i]).next(); if (value instanceof Op) value = null; }
      }
    }
    if (value === undefined) value = null;
    this.cache.set(ref.num, value);
    return value;
  }

  // ---- locked files ----
  unlock(password) {
    this.crypt = null;
    const enc = this.get(this.trailer.get('Encrypt'));
    if (!(enc instanceof Map)) return;
    if (!isName(enc.get('Filter'), 'Standard')) throw new PdfProblem('locked', 'This file is locked with a certificate or a rights-management service, so only the program it was made for can open it.');
    const num = (k, d) => { const v = this.get(enc.get(k)); return isNum(v) ? v : d; };
    const s = (k) => { const v = this.get(enc.get(k)); return v instanceof Str ? Core.bin(v.s) : new Uint8Array(0); };
    const V = num('V', 0), R = num('R', 2), P = num('P', 0) | 0;
    let bits = num('Length', 40), method = 'RC4';
    if (V >= 4) {
      const cf = this.get(enc.get('CF')), name = this.get(enc.get('StmF'));
      const f = cf && name ? this.get(cf.get(name.name)) : null;
      const cfm = f ? this.get(f.get('CFM')) : null;
      method = !f || isName(name, 'Identity') ? 'none' : isName(cfm, 'V2') ? 'RC4' : 'AES';
      bits = V === 5 ? 256 : 128;
    }
    if (V === 1) bits = 40;
    if (bits < 40) bits *= 8;
    const n = bits / 8, O = s('O'), U = s('U');
    const ids = this.get(this.trailer.get('ID')), id = ids && this.get(ids[0]) instanceof Str ? Core.bin(this.get(ids[0]).s) : new Uint8Array(0);
    const meta = this.get(enc.get('EncryptMetadata')) !== false;
    let key = null, owner = false;
    const tries = password ? [password, ''] : [''];
    for (const pw of tries) {
      if (R >= 5) {
        const p = Core.utf8(pw.normalize ? pw.normalize('NFKC') : pw).subarray(0, 127), U48 = U.subarray(0, 48);
        const hash = (salt, extra) => (R === 5 ? Core.sha256(Core.concat([p, salt, extra])) : PdfDoc.hardHash(p, salt, extra));
        const same = (a, b) => { for (let i = 0; i < 32; i++) if (a[i] !== b[i]) return false; return true; };
        const none = new Uint8Array(0), iv = new Uint8Array(16);
        if (same(hash(U.subarray(32, 40), none), U)) key = Core.aesDecrypt(hash(U.subarray(40, 48), none), s('UE').subarray(0, 32), iv, false);
        else if (same(hash(O.subarray(32, 40), U48), O)) { key = Core.aesDecrypt(hash(O.subarray(40, 48), U48), s('OE').subarray(0, 32), iv, false); owner = true; }
      } else {
        const pad = (t) => Core.concat([Core.bin(t), PAD]).subarray(0, 32);
        const fileKey = (padded) => {
          const p = new Uint8Array([P & 255, (P >> 8) & 255, (P >> 16) & 255, (P >>> 24) & 255]);
          let h = Core.md5(Core.concat([padded, O.subarray(0, 32), p, id, R >= 4 && !meta ? new Uint8Array([255, 255, 255, 255]) : new Uint8Array(0)]));
          if (R >= 3) for (let i = 0; i < 50; i++) h = Core.md5(h.subarray(0, n));
          return h.slice(0, n);
        };
        const right = (k) => {
          if (R === 2) { const u = Core.rc4(k, PAD); return u.every((v, i) => v === U[i]); }
          let u = Core.rc4(k, Core.md5(Core.concat([PAD, id])));
          for (let i = 1; i < 20; i++) u = Core.rc4(k.map((b) => b ^ i), u);
          return u.every((v, i) => v === U[i]);
        };
        let k = fileKey(pad(pw));
        if (right(k)) key = k;
        else {
          let h = Core.md5(pad(pw));
          if (R >= 3) for (let i = 0; i < 50; i++) h = Core.md5(h);
          h = h.slice(0, n);
          let u = O.slice(0, 32);
          if (R === 2) u = Core.rc4(h, u); else for (let i = 19; i >= 0; i--) u = Core.rc4(h.map((b) => b ^ i), u);
          k = fileKey(u);
          if (right(k)) { key = k; owner = true; }
        }
      }
      if (key) { this.locked = pw !== ''; break; }
    }
    if (!key) throw new PdfProblem(password ? 'wrong-password' : 'password', password ? 'That password does not open this file.' : 'This file needs a password to open.');
    this.restricted = !owner && (P & 0x0c) !== 0x0c;
    this.encNum = this.trailer.get('Encrypt') instanceof Ref ? this.trailer.get('Encrypt').num : -1;
    this.crypt = { key, method, V, meta };
    this.cache.clear(); this.stms.clear();
    if (this.repaired) { this.unpackAll(); if (!this.looksSound()) this.adoptPages(); }
  }

  static hardHash(p, salt, extra) {                       // the slow hash in PDF 2.0 (revision 6)
    let k = Core.sha256(Core.concat([p, salt, extra]));
    for (let i = 0; ; i++) {
      const one = Core.concat([p, k, extra]), many = new Uint8Array(one.length * 64);
      for (let j = 0; j < 64; j++) many.set(one, j * one.length);
      const e = Core.aesEncryptNoPad(k.subarray(0, 16), many, k.subarray(16, 32));
      let m = 0;
      for (let j = 0; j < 16; j++) m += e[j];
      k = m % 3 === 0 ? Core.sha256(e) : Core.sha512(e, m % 3 === 1);
      if (i >= 63 && e[e.length - 1] <= i - 31) break;
    }
    return k.slice(0, 32);
  }

  objectKey(num, gen) {
    const { key, method, V } = this.crypt;
    if (V === 5) return key;
    const extra = [num & 255, (num >> 8) & 255, (num >> 16) & 255, gen & 255, (gen >> 8) & 255];
    if (method === 'AES') extra.push(0x73, 0x41, 0x6c, 0x54);
    return Core.md5(Core.concat([key, Uint8Array.from(extra)])).subarray(0, Math.min(16, key.length + 5));
  }

  decryptBytes(data, num, gen) {
    const { method } = this.crypt;
    if (method === 'none') return data;
    const k = this.objectKey(num, gen);
    return method === 'AES' ? Core.aesDecrypt(k, data) : Core.rc4(k, data);
  }

  decryptObject(v, num, gen) {
    if (!this.crypt || num === this.encNum) return v;
    const walk = (x) => {
      if (x instanceof Str) return new Str(Core.str(this.decryptBytes(Core.bin(x.s), num, gen)));
      if (Array.isArray(x)) return x.map(walk);
      if (x instanceof Map) { const m = new Map(); for (const [k, y] of x) m.set(k, walk(y)); return m; }
      return x;
    };
    if (v instanceof Stream) {
      const t = v.dict.get('Type');
      if (isName(t, 'XRef') || (isName(t, 'Metadata') && !this.crypt.meta)) return v;
      const s = new Stream(walk(v.dict), v.raw);
      const filters = [].concat(this.get(v.dict.get('Filter')) || []);
      if (!filters.some((f) => isName(this.get(f), 'Crypt'))) {
        let done = null;                                  // only decrypt what is really used
        Object.defineProperty(s, 'raw', { configurable: true, get: () => done || (done = this.decryptBytes(v.raw, num, gen)) });
      }
      return s;
    }
    return walk(v);
  }

  // ---- stream contents ----
  filters(stream) {
    const f = this.get(stream.dict.get('Filter') || stream.dict.get('F'));
    const p = this.get(stream.dict.get('DecodeParms') || stream.dict.get('DP'));
    const list = f === null || f === undefined || f instanceof Map ? [] : Array.isArray(f) ? f.map((x) => this.get(x)) : [f];
    const parms = Array.isArray(p) ? p.map((x) => this.get(x)) : [p];
    return list.filter((x) => x instanceof Name).map((x, i) => {
      const m = parms[i] instanceof Map ? new Map([...parms[i]].map(([k, v]) => [k, this.get(v)])) : new Map();
      return { name: FILTER_ALIASES[x.name] || x.name, parms: m };
    });
  }

  // Undo every filter that is plain data compression; stop at a picture format and say which.
  open(stream) {
    let data = stream.raw;
    for (const { name, parms } of this.filters(stream)) {
      if (name === 'FlateDecode') data = unpredict(inflate(data), parms);
      else if (name === 'LZWDecode') data = unpredict(lzw(data, parms.has('EarlyChange') ? parms.get('EarlyChange') : 1), parms);
      else if (name === 'ASCII85Decode') data = ascii85(data);
      else if (name === 'ASCIIHexDecode') data = asciiHex(data);
      else if (name === 'RunLengthDecode') data = runLength(data);
      else if (name !== 'Crypt') return { data, codec: name, parms };
    }
    return { data, codec: null, parms: new Map() };
  }

  decode(stream) { return this.open(stream).data; }

  // ---- pages ----
  pages() {
    if (this.pageList) return this.pageList;
    const out = [], seen = new Set();
    const walk = (v, inherited, ref) => {
      const d = this.get(v);
      if (!(d instanceof Map) || seen.has(d) || out.length > 20000) return;
      seen.add(d);
      const own = { ...inherited };
      for (const k of ['Resources', 'MediaBox', 'CropBox', 'Rotate']) if (d.has(k)) own[k] = d.get(k);
      const kids = this.get(d.get('Kids'));
      if (Array.isArray(kids) && !isName(this.get(d.get('Type')), 'Page')) { for (const k of kids) walk(k, own, k); return; }
      out.push({ dict: d, ref: ref instanceof Ref ? ref : null, inherited: own });
    };
    walk(this.get(this.trailer.get('Root')).get('Pages'), {}, null);
    this.pageList = out.map((p) => {
      const rect = (v) => {
        const a = this.get(v);
        if (!Array.isArray(a) || a.length < 4) return null;
        const r = a.slice(0, 4).map((x) => this.get(x));
        if (!r.every(isNum)) return null;
        return [Math.min(r[0], r[2]), Math.min(r[1], r[3]), Math.max(r[0], r[2]), Math.max(r[1], r[3])];
      };
      const media = rect(p.inherited.MediaBox) || [0, 0, 595.28, 841.89];
      let box = rect(p.inherited.CropBox) || media;
      box = [Math.max(box[0], media[0]), Math.max(box[1], media[1]), Math.min(box[2], media[2]), Math.min(box[3], media[3])];
      if (box[2] - box[0] < 1 || box[3] - box[1] < 1) box = media;
      if (box[2] - box[0] < 1 || box[3] - box[1] < 1) box = [0, 0, 595.28, 841.89];
      const rot = this.get(p.inherited.Rotate);
      const rotate = isNum(rot) ? (((Math.round(rot / 90) * 90) % 360) + 360) % 360 : 0;
      const unit = this.get(p.dict.get('UserUnit'));
      return { dict: p.dict, ref: p.ref, resources: this.get(p.inherited.Resources) || new Map(), box, rotate, unit: isNum(unit) && unit > 0 ? unit : 1 };
    });
    if (!this.pageList.length) throw new PdfProblem('empty', 'This PDF opens but has no pages in it.');
    return this.pageList;
  }

  contents(page) {                                        // one decoded content stream for the page
    const c = this.get(page.dict.get('Contents'));
    const list = Array.isArray(c) ? c.map((x) => this.get(x)) : [c];
    const parts = [];
    for (const s of list) if (s instanceof Stream) parts.push(this.decode(s), Core.bin('\n'));
    return Core.concat(parts);
  }
}

// Text strings in PDFs are UTF-16 with a mark, UTF-8 with a mark, or the PDF's own Latin set.
function textString(v) {
  if (!(v instanceof Str)) return '';
  const { s } = v;
  if (s.startsWith('\xfe\xff')) { let o = ''; for (let i = 2; i + 1 < s.length; i += 2) o += String.fromCharCode((s.charCodeAt(i) << 8) | s.charCodeAt(i + 1)); return o; }
  if (s.startsWith('\xff\xfe')) { let o = ''; for (let i = 2; i + 1 < s.length; i += 2) o += String.fromCharCode((s.charCodeAt(i + 1) << 8) | s.charCodeAt(i)); return o; }
  if (s.startsWith('\xef\xbb\xbf')) return new TextDecoder().decode(Core.bin(s.slice(3)));
  const odd = { 0x80: '•', 0x84: '–', 0x85: '–', 0x8d: '“', 0x8e: '”', 0x8f: '‘', 0x90: '’', 0x92: '™', 0xa0: '€' };
  return s.replace(/[\x80-\xa0]/g, (c) => odd[c.charCodeAt(0)] || ' ');
}
function toTextString(text) {
  if (/^[\x20-\x7e]*$/.test(text)) return new Str(text);
  let s = '\xfe\xff';
  for (let i = 0; i < text.length; i++) { const c = text.charCodeAt(i); s += String.fromCharCode(c >> 8, c & 255); }
  return new Str(s);
}
