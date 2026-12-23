// ---------------------------------------------------------------- bytes and text

const enc = new TextEncoder();
function utf8(str) { return enc.encode(str); }
function fromUtf8(bytes, fatal) {
  return new TextDecoder('utf-8', { fatal: !!fatal }).decode(bytes);
}

// Windows-1252 bytes 0x80 to 0x9F; the rest of the byte range is Latin-1.
const CP1252_HIGH = [0x20AC, 0xFFFD, 0x201A, 0x0192, 0x201E, 0x2026, 0x2020, 0x2021, 0x02C6, 0x2030, 0x0160,
  0x2039, 0x0152, 0xFFFD, 0x017D, 0xFFFD, 0xFFFD, 0x2018, 0x2019, 0x201C, 0x201D, 0x2022, 0x2013, 0x2014,
  0x02DC, 0x2122, 0x0161, 0x203A, 0x0153, 0xFFFD, 0x017E, 0x0178];
function fromCp1252(bytes) {
  let out = '';
  for (let i = 0; i < bytes.length; i++) {
    const b = bytes[i];
    out += String.fromCharCode(b >= 0x80 && b <= 0x9F ? CP1252_HIGH[b - 0x80] : b);
  }
  return out;
}
function fromUtf16(bytes, little) {
  let out = '';
  for (let i = 0; i + 1 < bytes.length; i += 2) {
    out += String.fromCharCode(little ? bytes[i] | (bytes[i + 1] << 8) : (bytes[i] << 8) | bytes[i + 1]);
  }
  return out;
}

// Work out how a text file was saved and decode it. Spreadsheet programs
// save CSV files as UTF-8 (with or without a byte order mark), as Windows-1252
// ("CSV" in older Excel) or as UTF-16 ("Unicode text").
function decodeText(bytes) {
  if (typeof bytes === 'string') return { text: bytes, encoding: 'text' };
  if (bytes.length >= 3 && bytes[0] === 0xEF && bytes[1] === 0xBB && bytes[2] === 0xBF) {
    return { text: fromUtf8(bytes.subarray(3)), encoding: 'UTF-8 with byte order mark' };
  }
  if (bytes.length >= 2 && bytes[0] === 0xFF && bytes[1] === 0xFE) return { text: fromUtf16(bytes.subarray(2), true), encoding: 'UTF-16' };
  if (bytes.length >= 2 && bytes[0] === 0xFE && bytes[1] === 0xFF) return { text: fromUtf16(bytes.subarray(2), false), encoding: 'UTF-16' };
  // UTF-16 without a mark: every other byte is zero in mostly-Latin text
  const probe = Math.min(bytes.length, 400);
  let evenZero = 0, oddZero = 0;
  for (let i = 0; i < probe; i++) if (bytes[i] === 0) { if (i % 2) oddZero++; else evenZero++; }
  if (probe > 8 && oddZero > probe * 0.3 && evenZero === 0) return { text: fromUtf16(bytes, true), encoding: 'UTF-16' };
  if (probe > 8 && evenZero > probe * 0.3 && oddZero === 0) return { text: fromUtf16(bytes, false), encoding: 'UTF-16' };
  try {
    return { text: fromUtf8(bytes, true), encoding: 'UTF-8' };
  } catch (e) {
    return { text: fromCp1252(bytes), encoding: 'Windows-1252' };
  }
}

function b64encode(bytes) {
  const chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  let out = '';
  let i = 0;
  for (; i + 2 < bytes.length; i += 3) {
    const n = (bytes[i] << 16) | (bytes[i + 1] << 8) | bytes[i + 2];
    out += chars[n >> 18] + chars[(n >> 12) & 63] + chars[(n >> 6) & 63] + chars[n & 63];
  }
  if (i < bytes.length) {
    const n = (bytes[i] << 16) | ((i + 1 < bytes.length ? bytes[i + 1] : 0) << 8);
    out += chars[n >> 18] + chars[(n >> 12) & 63] + (i + 1 < bytes.length ? chars[(n >> 6) & 63] : '=') + '=';
  }
  return out;
}
function b64decode(str) {
  const clean = str.replace(/[^A-Za-z0-9+/]/g, '');
  const lookup = {};
  'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'.split('').forEach((c, i) => { lookup[c] = i; });
  const out = new Uint8Array(Math.floor(clean.length * 3 / 4));
  let o = 0, buf = 0, bits = 0;
  for (let i = 0; i < clean.length; i++) {
    buf = (buf << 6) | lookup[clean[i]];
    bits += 6;
    if (bits >= 8) { bits -= 8; out[o++] = (buf >> bits) & 255; }
  }
  return out.subarray(0, o);
}

function concatBytes(list) {
  let len = 0;
  for (const b of list) len += b.length;
  const out = new Uint8Array(len);
  let o = 0;
  for (const b of list) { out.set(b, o); o += b.length; }
  return out;
}

// ---------------------------------------------------------------- CRC-32

const CRC_TABLE = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();
function crc32(bytes) {
  let c = 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}
function hex8(n) { return (n >>> 0).toString(16).padStart(8, '0'); }

// ---------------------------------------------------------------- inflate (RFC 1951)

const LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

function huffTable(lengths) {
  const counts = new Uint16Array(16);
  for (const l of lengths) counts[l]++;
  counts[0] = 0;
  const offs = new Uint16Array(16);
  for (let i = 1; i < 16; i++) offs[i] = offs[i - 1] + counts[i - 1];
  const symbols = new Uint16Array(lengths.length);
  for (let i = 0; i < lengths.length; i++) if (lengths[i]) symbols[offs[lengths[i]]++] = i;
  return { counts, symbols };
}

function inflateRaw(data, sizeHint) {
  let pos = 0, bitBuf = 0, bitCnt = 0;
  let out = new Uint8Array(Math.max(1024, sizeHint || data.length * 4));
  let o = 0;
  function need(n) {
    if (o + n <= out.length) return;
    let size = out.length * 2;
    while (size < o + n) size *= 2;
    const bigger = new Uint8Array(size);
    bigger.set(out.subarray(0, o));
    out = bigger;
  }
  function bits(n) {
    while (bitCnt < n) {
      if (pos >= data.length) throw new Error('compressed data ends early');
      bitBuf |= data[pos++] << bitCnt;
      bitCnt += 8;
    }
    const v = bitBuf & ((1 << n) - 1);
    bitBuf >>>= n;
    bitCnt -= n;
    return v;
  }
  function decode(t) {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const count = t.counts[len];
      if (code - count < first) return t.symbols[index + (code - first)];
      index += count;
      first += count;
      first <<= 1;
      code <<= 1;
    }
    throw new Error('bad compressed data');
  }
  let fixedL = null, fixedD = null;
  let final = 0;
  while (!final) {
    final = bits(1);
    const type = bits(2);
    if (type === 0) {
      bitBuf = 0; bitCnt = 0;
      if (pos + 4 > data.length) throw new Error('compressed data ends early');
      const len = data[pos] | (data[pos + 1] << 8);
      pos += 4;
      if (pos + len > data.length) throw new Error('compressed data ends early');
      need(len);
      out.set(data.subarray(pos, pos + len), o);
      o += len; pos += len;
      continue;
    }
    let lt, dt;
    if (type === 1) {
      if (!fixedL) {
        const l = new Uint8Array(288);
        for (let i = 0; i < 144; i++) l[i] = 8;
        for (let i = 144; i < 256; i++) l[i] = 9;
        for (let i = 256; i < 280; i++) l[i] = 7;
        for (let i = 280; i < 288; i++) l[i] = 8;
        fixedL = huffTable(l);
        fixedD = huffTable(new Uint8Array(30).fill(5));
      }
      lt = fixedL; dt = fixedD;
    } else if (type === 2) {
      const hlit = bits(5) + 257, hdist = bits(5) + 1, hclen = bits(4) + 4;
      const cl = new Uint8Array(19);
      for (let i = 0; i < hclen; i++) cl[CL_ORDER[i]] = bits(3);
      const ct = huffTable(cl);
      const lens = new Uint8Array(hlit + hdist);
      for (let i = 0; i < hlit + hdist;) {
        const sym = decode(ct);
        if (sym < 16) lens[i++] = sym;
        else if (sym === 16) { if (!i) throw new Error('bad compressed data'); const prev = lens[i - 1]; let r = 3 + bits(2); while (r--) lens[i++] = prev; }
        else if (sym === 17) { let r = 3 + bits(3); while (r--) lens[i++] = 0; }
        else { let r = 11 + bits(7); while (r--) lens[i++] = 0; }
      }
      lt = huffTable(lens.subarray(0, hlit));
      dt = huffTable(lens.subarray(hlit));
    } else throw new Error('bad compressed data');
    for (;;) {
      const sym = decode(lt);
      if (sym < 256) { need(1); out[o++] = sym; }
      else if (sym === 256) break;
      else {
        const li = sym - 257;
        if (li >= 29) throw new Error('bad compressed data');
        const len = LEN_BASE[li] + bits(LEN_EXTRA[li]);
        const di = decode(dt);
        const dist = DIST_BASE[di] + bits(DIST_EXTRA[di]);
        if (dist > o) throw new Error('bad compressed data');
        need(len);
        for (let k = 0; k < len; k++) { out[o] = out[o - dist]; o++; }
      }
    }
  }
  return out.slice(0, o);
}

// ---------------------------------------------------------------- deflate (fixed Huffman codes, LZ77)

function deflateRaw(data) {
  const outBytes = [];
  let bitBuf = 0, bitCnt = 0;
  function put(value, n) {
    bitBuf |= value << bitCnt;
    bitCnt += n;
    while (bitCnt >= 8) { outBytes.push(bitBuf & 255); bitBuf >>>= 8; bitCnt -= 8; }
  }
  function rev(code, len) { let r = 0; for (let i = 0; i < len; i++) { r = (r << 1) | (code & 1); code >>= 1; } return r; }
  function lit(sym) {
    if (sym < 144) put(rev(0x30 + sym, 8), 8);
    else if (sym < 256) put(rev(0x190 + sym - 144, 9), 9);
    else if (sym < 280) put(rev(sym - 256, 7), 7);
    else put(rev(0xC0 + sym - 280, 8), 8);
  }
  function lenCode(len) {
    let i = 28;
    while (LEN_BASE[i] > len) i--;
    lit(257 + i);
    if (LEN_EXTRA[i]) put(len - LEN_BASE[i], LEN_EXTRA[i]);
  }
  function distCode(d) {
    let i = 29;
    while (DIST_BASE[i] > d) i--;
    put(rev(i, 5), 5);
    if (DIST_EXTRA[i]) put(d - DIST_BASE[i], DIST_EXTRA[i]);
  }
  put(1, 1); put(1, 2); // one final block, fixed codes
  const HASH = 1 << 15, WIN = 32768;
  const head = new Int32Array(HASH).fill(-1);
  const prev = new Int32Array(data.length);
  const n = data.length;
  let i = 0;
  const hash = (p) => ((data[p] << 10) ^ (data[p + 1] << 5) ^ data[p + 2]) & (HASH - 1);
  while (i < n) {
    let bestLen = 0, bestDist = 0;
    if (i + 2 < n) {
      const h = hash(i);
      let cand = head[h];
      let chain = 48;
      while (cand >= 0 && i - cand <= WIN && chain-- > 0) {
        if (data[cand + bestLen] === data[i + bestLen]) {
          let l = 0;
          const max = Math.min(258, n - i);
          while (l < max && data[cand + l] === data[i + l]) l++;
          if (l > bestLen) { bestLen = l; bestDist = i - cand; if (l === max) break; }
        }
        cand = prev[cand];
      }
      prev[i] = head[h];
      head[h] = i;
    }
    if (bestLen >= 3) {
      lenCode(bestLen);
      distCode(bestDist);
      for (let k = 1; k < bestLen; k++) {
        const p = i + k;
        if (p + 2 < n) { const h = hash(p); prev[p] = head[h]; head[h] = p; }
      }
      i += bestLen;
    } else {
      lit(data[i]);
      i++;
    }
  }
  lit(256);
  if (bitCnt) outBytes.push(bitBuf & 255);
  return Uint8Array.from(outBytes);
}

// ---------------------------------------------------------------- zip

function u16(b, p) { return b[p] | (b[p + 1] << 8); }
function u32(b, p) { return (b[p] | (b[p + 1] << 8) | (b[p + 2] << 16) | (b[p + 3] << 24)) >>> 0; }

// Read a zip (Word, Excel and OpenDocument files are zips). Returns the
// entries it could read and plain-English notes about anything it could not.
// A file cut short has no directory at the end, so the local headers are
// walked from the start instead and every complete entry is kept.
function readZip(bytes) {
  const entries = [];
  const notes = [];
  let damaged = false;
  let eocd = -1;
  for (let p = bytes.length - 22; p >= Math.max(0, bytes.length - 65557); p--) {
    if (u32(bytes, p) === 0x06054b50) { eocd = p; break; }
  }
  function nameOf(flags, raw) { return flags & 0x800 ? fromUtf8(raw) : decodeText(raw).text; }
  function unpack(method, data, size, name) {
    if (method === 0) return data;
    if (method === 8) return inflateRaw(data, size);
    throw new Error(`${name} is packed in a way this page cannot unpack (method ${method})`);
  }
  if (eocd >= 0) {
    const count = u16(bytes, eocd + 10);
    let p = u32(bytes, eocd + 16);
    if (p >= bytes.length) { eocd = -1; }
    else {
      for (let k = 0; k < count && p + 46 <= bytes.length; k++) {
        if (u32(bytes, p) !== 0x02014b50) { damaged = true; break; }
        const flags = u16(bytes, p + 8), method = u16(bytes, p + 10);
        const csize = u32(bytes, p + 20), size = u32(bytes, p + 24);
        const nlen = u16(bytes, p + 28), xlen = u16(bytes, p + 30), clen = u16(bytes, p + 32);
        const local = u32(bytes, p + 42);
        const name = nameOf(flags, bytes.subarray(p + 46, p + 46 + nlen));
        p += 46 + nlen + xlen + clen;
        if (flags & 1) { const e = new Error('password-protected'); e.code = 'encrypted'; throw e; }
        if (name.endsWith('/')) continue;
        if (local + 30 > bytes.length || u32(bytes, local) !== 0x04034b50) { damaged = true; notes.push(`${name} is missing from the file`); continue; }
        const start = local + 30 + u16(bytes, local + 26) + u16(bytes, local + 28);
        try {
          const data = unpack(method, bytes.subarray(start, start + csize), size, name);
          entries.push({ name, data });
        } catch (e) {
          damaged = true;
          notes.push(`${name} could not be unpacked`);
        }
      }
    }
  }
  if (eocd < 0) {
    damaged = true;
    let p = 0;
    while (p + 30 <= bytes.length && u32(bytes, p) === 0x04034b50) {
      const flags = u16(bytes, p + 6), method = u16(bytes, p + 8);
      let csize = u32(bytes, p + 18);
      const size = u32(bytes, p + 22);
      const nlen = u16(bytes, p + 26), xlen = u16(bytes, p + 28);
      const name = nameOf(flags, bytes.subarray(p + 30, p + 30 + nlen));
      const start = p + 30 + nlen + xlen;
      if (flags & 1) { const e = new Error('password-protected'); e.code = 'encrypted'; throw e; }
      if (flags & 8 && csize === 0) {
        // sizes come after the data: look for the next header signature
        let q = start;
        while (q + 4 <= bytes.length && u32(bytes, q) !== 0x08074b50 && u32(bytes, q) !== 0x04034b50) q++;
        csize = q - start;
      }
      if (start + csize > bytes.length) { notes.push(`${name} is cut short`); break; }
      try {
        if (!name.endsWith('/')) entries.push({ name, data: unpack(method, bytes.subarray(start, start + csize), size, name) });
      } catch (e) { notes.push(`${name} could not be unpacked`); }
      p = start + csize;
      if (flags & 8) { if (u32(bytes, p) === 0x08074b50) p += 16; else p += 12; }
    }
  }
  return { entries, notes, damaged };
}

function zipGet(zip, name) {
  const lower = name.toLowerCase();
  const e = zip.entries.find((x) => x.name === name) || zip.entries.find((x) => x.name.toLowerCase() === lower);
  return e ? e.data : null;
}

// Write a zip. Names are stored as UTF-8 with the flag that tells unzip
// programs so; every entry gets the same fixed time so outputs are repeatable.
function writeZip(files, opts) {
  opts = opts || {};
  const chunks = [];
  const central = [];
  let offset = 0;
  const dosTime = 0x4800; // 09:00:00
  const dosDate = ((2026 - 1980) << 9) | (12 << 5) | 23;
  for (const f of files) {
    const data = typeof f.data === 'string' ? utf8(f.data) : f.data;
    const name = utf8(f.name);
    const crc = crc32(data);
    let method = 0, body = data;
    if (opts.compress !== false && data.length > 64 && !f.stored) {
      const packed = deflateRaw(data);
      if (packed.length < data.length) { method = 8; body = packed; }
    }
    const local = new Uint8Array(30 + name.length);
    const dv = new DataView(local.buffer);
    dv.setUint32(0, 0x04034b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, 0x800, true);
    dv.setUint16(8, method, true); dv.setUint16(10, dosTime, true); dv.setUint16(12, dosDate, true);
    dv.setUint32(14, crc, true); dv.setUint32(18, body.length, true); dv.setUint32(22, data.length, true);
    dv.setUint16(26, name.length, true); dv.setUint16(28, 0, true);
    local.set(name, 30);
    const cen = new Uint8Array(46 + name.length);
    const cv = new DataView(cen.buffer);
    cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 20, true); cv.setUint16(6, 20, true); cv.setUint16(8, 0x800, true);
    cv.setUint16(10, method, true); cv.setUint16(12, dosTime, true); cv.setUint16(14, dosDate, true);
    cv.setUint32(16, crc, true); cv.setUint32(20, body.length, true); cv.setUint32(24, data.length, true);
    cv.setUint16(28, name.length, true); cv.setUint32(42, offset, true);
    cen.set(name, 46);
    chunks.push(local, body);
    central.push(cen);
    offset += local.length + body.length;
  }
  const cdSize = central.reduce((s, c) => s + c.length, 0);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, files.length, true); ev.setUint16(10, files.length, true);
  ev.setUint32(12, cdSize, true); ev.setUint32(16, offset, true);
  return concatBytes(chunks.concat(central, [end]));
}
