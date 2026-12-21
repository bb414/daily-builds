/* ---------------------------------------------------------------------------
   Bytes: text decoding, CRC-32, inflate (RFC 1951) and a small zip reader and
   writer. Inflate is written out here rather than borrowed from the browser so
   the reader behaves the same in Node and in every browser, stays synchronous,
   and keeps whatever it managed to unpack when a download was cut short.
--------------------------------------------------------------------------- */

const CF = {};

CF.latin1 = function (bytes, start, end) {
  start = start || 0;
  end = end === undefined ? bytes.length : end;
  let s = '';
  for (let i = start; i < end; i += 8192) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(end, i + 8192)));
  }
  return s;
};

CF.fromLatin1 = function (s) {
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 255;
  return out;
};

CF.utf8Encode = function (s) {
  const out = [];
  for (let i = 0; i < s.length; i++) {
    let c = s.codePointAt(i);
    if (c > 0xffff) i++;
    else if (c >= 0xd800 && c <= 0xdfff) c = 0xfffd;
    if (c < 0x80) out.push(c);
    else if (c < 0x800) out.push(0xc0 | (c >> 6), 0x80 | (c & 63));
    else if (c < 0x10000) out.push(0xe0 | (c >> 12), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
    else out.push(0xf0 | (c >> 18), 0x80 | ((c >> 12) & 63), 0x80 | ((c >> 6) & 63), 0x80 | (c & 63));
  }
  return new Uint8Array(out);
};

CF.utf8Decode = function (bytes) {
  let s = '';
  let i = 0;
  while (i < bytes.length) {
    const b = bytes[i];
    let c = b;
    let n = 0;
    if (b >= 0xf0 && b < 0xf8) { c = b & 7; n = 3; }
    else if (b >= 0xe0) { c = b & 15; n = 2; }
    else if (b >= 0xc0) { c = b & 31; n = 1; }
    else if (b >= 0x80) { s += String.fromCharCode(0xfffd); i++; continue; }
    if (i + n >= bytes.length + (n ? 0 : 1)) { s += String.fromCharCode(0xfffd); break; }
    let ok = true;
    for (let k = 1; k <= n; k++) {
      const t = bytes[i + k];
      if ((t & 0xc0) !== 0x80) { ok = false; break; }
      c = (c << 6) | (t & 63);
    }
    if (!ok || c > 0x10ffff) { s += String.fromCharCode(0xfffd); i++; continue; }
    s += String.fromCodePoint(c);
    i += n + 1;
  }
  return s;
};

CF.utf16beDecode = function (bytes, start) {
  let s = '';
  for (let i = start || 0; i + 1 < bytes.length; i += 2) s += String.fromCharCode((bytes[i] << 8) | bytes[i + 1]);
  return s;
};

CF.concat = function (parts) {
  let n = 0;
  for (const p of parts) n += p.length;
  const out = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
};

const CRC_TABLE = (function () {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

CF.crc32 = function (bytes) {
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
};

CF.hex8 = function (n) { return (n >>> 0).toString(16).padStart(8, '0'); };

/* ---- inflate ----------------------------------------------------------- */

const LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

function huffman(lengths, n) {
  const count = new Int16Array(16);
  const symbol = new Int16Array(n);
  for (let s = 0; s < n; s++) count[lengths[s]]++;
  count[0] = 0;
  const offs = new Int16Array(16);
  for (let len = 1; len < 15; len++) offs[len + 1] = offs[len] + count[len];
  for (let s = 0; s < n; s++) if (lengths[s]) symbol[offs[lengths[s]]++] = s;
  return { count, symbol };
}

let FIXED = null;
function fixedTables() {
  if (FIXED) return FIXED;
  const l = new Uint8Array(288);
  for (let i = 0; i < 144; i++) l[i] = 8;
  for (let i = 144; i < 256; i++) l[i] = 9;
  for (let i = 256; i < 280; i++) l[i] = 7;
  for (let i = 280; i < 288; i++) l[i] = 8;
  const d = new Uint8Array(30).fill(5);
  FIXED = { lit: huffman(l, 288), dist: huffman(d, 30) };
  return FIXED;
}

const TRUNCATED = { truncated: true };

/* Returns { data, complete }. complete is false when the stream stopped early
   (a cut-short download) or was damaged part way; data holds what came out. */
CF.inflate = function (src) {
  let pos = 0;
  if (src.length >= 2 && (src[0] & 0x0f) === 8 && ((src[0] << 8) | src[1]) % 31 === 0) pos = 2;
  let bitbuf = 0;
  let bitcnt = 0;
  let out = new Uint8Array(Math.max(4096, src.length * 4));
  let olen = 0;
  function grow(n) {
    if (olen + n <= out.length) return;
    let size = out.length * 2;
    while (size < olen + n) size *= 2;
    const next = new Uint8Array(size);
    next.set(out.subarray(0, olen));
    out = next;
  }
  function bits(n) {
    while (bitcnt < n) {
      if (pos >= src.length) throw TRUNCATED;
      bitbuf |= src[pos++] << bitcnt;
      bitcnt += 8;
    }
    const v = bitbuf & ((1 << n) - 1);
    bitbuf >>>= n;
    bitcnt -= n;
    return v;
  }
  function decode(h) {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const count = h.count[len];
      if (code - count < first) return h.symbol[index + (code - first)];
      index += count;
      first += count;
      first <<= 1;
      code <<= 1;
    }
    throw new Error('bad code');
  }
  function codes(lit, dist) {
    for (;;) {
      let sym = decode(lit);
      if (sym < 256) { grow(1); out[olen++] = sym; continue; }
      if (sym === 256) return;
      sym -= 257;
      if (sym >= 29) throw new Error('bad length');
      const len = LEN_BASE[sym] + bits(LEN_EXTRA[sym]);
      const ds = decode(dist);
      if (ds >= 30) throw new Error('bad distance');
      const d = DIST_BASE[ds] + bits(DIST_EXTRA[ds]);
      if (d > olen) throw new Error('distance too far');
      grow(len);
      for (let k = 0; k < len; k++) { out[olen] = out[olen - d]; olen++; }
    }
  }
  let complete = true;
  try {
    let last = 0;
    do {
      last = bits(1);
      const type = bits(2);
      if (type === 0) {
        bitbuf = 0; bitcnt = 0;
        if (pos + 4 > src.length) throw TRUNCATED;
        const len = src[pos] | (src[pos + 1] << 8);
        pos += 4;
        const take = Math.min(len, src.length - pos);
        grow(take);
        out.set(src.subarray(pos, pos + take), olen);
        olen += take;
        pos += take;
        if (take < len) throw TRUNCATED;
      } else if (type === 1) {
        const f = fixedTables();
        codes(f.lit, f.dist);
      } else if (type === 2) {
        const nlen = bits(5) + 257, ndist = bits(5) + 1, ncode = bits(4) + 4;
        const lengths = new Uint8Array(320);
        for (let i = 0; i < ncode; i++) lengths[CL_ORDER[i]] = bits(3);
        for (let i = ncode; i < 19; i++) lengths[CL_ORDER[i]] = 0;
        const lencode = huffman(lengths, 19);
        let idx = 0;
        const ll = new Uint8Array(320);
        while (idx < nlen + ndist) {
          let sym = decode(lencode);
          if (sym < 16) { ll[idx++] = sym; continue; }
          let rep = 0, val = 0;
          if (sym === 16) { if (!idx) throw new Error('bad repeat'); val = ll[idx - 1]; rep = 3 + bits(2); }
          else if (sym === 17) rep = 3 + bits(3);
          else rep = 11 + bits(7);
          if (idx + rep > nlen + ndist) throw new Error('bad lengths');
          while (rep--) ll[idx++] = val;
        }
        const lit = huffman(ll.subarray(0, nlen), nlen);
        const dist = huffman(ll.subarray(nlen, nlen + ndist), ndist);
        codes(lit, dist);
      } else throw new Error('bad block');
    } while (!last);
  } catch (e) {
    complete = false;
  }
  return { data: out.slice(0, olen), complete };
};

/* ---- zip --------------------------------------------------------------- */

function u16(b, o) { return b[o] | (b[o + 1] << 8); }
function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }

/* Reads a zip into [{ name, data, problem }]. Falls back to walking the local
   headers when the central directory at the end is missing (a cut-short zip). */
CF.unzip = function (bytes) {
  const entries = [];
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 66000); i--) {
    if (u32(bytes, i) === 0x06054b50) { eocd = i; break; }
  }
  const names = function (b, o, n, utf) {
    const raw = b.subarray(o, o + n);
    return utf ? CF.utf8Decode(raw) : CF.latin1(raw);
  };
  const take = function (name, method, flags, csize, usize, at) {
    if (name.endsWith('/')) return;
    if (flags & 1) { entries.push({ name, data: null, problem: 'locked' }); return; }
    const raw = bytes.subarray(at, Math.min(bytes.length, at + csize));
    if (method === 0) entries.push({ name, data: raw.slice(), problem: raw.length < csize ? 'cut short' : null });
    else if (method === 8) {
      const r = CF.inflate(raw);
      entries.push({ name, data: r.data, problem: r.complete ? null : 'cut short' });
    } else entries.push({ name, data: null, problem: 'packed in a way this cannot open (method ' + method + ')' });
  };
  if (eocd >= 0) {
    const count = u16(bytes, eocd + 10);
    let p = u32(bytes, eocd + 16);
    for (let k = 0; k < count && p + 46 <= bytes.length && u32(bytes, p) === 0x02014b50; k++) {
      const flags = u16(bytes, p + 8), method = u16(bytes, p + 10);
      const csize = u32(bytes, p + 20), usize = u32(bytes, p + 24);
      const nlen = u16(bytes, p + 28), xlen = u16(bytes, p + 30), clen = u16(bytes, p + 32);
      const local = u32(bytes, p + 42);
      const name = names(bytes, p + 46, nlen, flags & 0x800);
      if (local + 30 <= bytes.length && u32(bytes, local) === 0x04034b50) {
        const at = local + 30 + u16(bytes, local + 26) + u16(bytes, local + 28);
        take(name, method, flags, csize, usize, at);
      }
      p += 46 + nlen + xlen + clen;
    }
    if (entries.length) return entries;
  }
  let p = 0;
  while (p + 30 <= bytes.length) {
    if (u32(bytes, p) !== 0x04034b50) { p++; continue; }
    const flags = u16(bytes, p + 6), method = u16(bytes, p + 8);
    let csize = u32(bytes, p + 18);
    const usize = u32(bytes, p + 22);
    const nlen = u16(bytes, p + 26), xlen = u16(bytes, p + 28);
    const name = names(bytes, p + 30, nlen, flags & 0x800);
    const at = p + 30 + nlen + xlen;
    if ((flags & 8) && csize === 0) {
      let q = at;
      while (q + 4 <= bytes.length && u32(bytes, q) !== 0x04034b50 && u32(bytes, q) !== 0x02014b50) q++;
      csize = q - at;
    }
    take(name, method, flags, csize, usize, at);
    p = at + Math.max(csize, 1);
  }
  return entries;
};

function dosTime(d) {
  const time = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  const date = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  return { time, date };
}

/* Writes a zip of stored (uncompressed) files: [{ name, data }]. */
CF.zip = function (files, when) {
  const stamp = dosTime(when || new Date(2026, 0, 1, 12, 0, 0));
  const locals = [];
  const central = [];
  let offset = 0;
  for (const f of files) {
    const name = CF.utf8Encode(f.name);
    const data = typeof f.data === 'string' ? CF.utf8Encode(f.data) : f.data;
    const crc = CF.crc32(data);
    const h = new Uint8Array(30 + name.length);
    const dv = new DataView(h.buffer);
    dv.setUint32(0, 0x04034b50, true);
    dv.setUint16(4, 20, true);
    dv.setUint16(6, 0x800, true);
    dv.setUint16(8, 0, true);
    dv.setUint16(10, stamp.time, true);
    dv.setUint16(12, stamp.date, true);
    dv.setUint32(14, crc, true);
    dv.setUint32(18, data.length, true);
    dv.setUint32(22, data.length, true);
    dv.setUint16(26, name.length, true);
    h.set(name, 30);
    const c = new Uint8Array(46 + name.length);
    const cv = new DataView(c.buffer);
    cv.setUint32(0, 0x02014b50, true);
    cv.setUint16(4, 20, true);
    cv.setUint16(6, 20, true);
    cv.setUint16(8, 0x800, true);
    cv.setUint16(12, stamp.time, true);
    cv.setUint16(14, stamp.date, true);
    cv.setUint32(16, crc, true);
    cv.setUint32(20, data.length, true);
    cv.setUint32(24, data.length, true);
    cv.setUint16(28, name.length, true);
    cv.setUint32(42, offset, true);
    c.set(name, 46);
    locals.push(h, data);
    central.push(c);
    offset += h.length + data.length;
  }
  let csize = 0;
  for (const c of central) csize += c.length;
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true);
  ev.setUint16(8, files.length, true);
  ev.setUint16(10, files.length, true);
  ev.setUint32(12, csize, true);
  ev.setUint32(16, offset, true);
  return CF.concat(locals.concat(central, [end]));
};
