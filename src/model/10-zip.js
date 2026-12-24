// ---------------------------------------------------------------------------
// Zip files: .xlsx and .ods are zips, people zip up a term's worth of rotas,
// and several calendars go back out as one zip. A small inflate (RFC 1951)
// and a store-only zip writer, written for this tool.
// ---------------------------------------------------------------------------

const LEN_BASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEN_EXTRA = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DIST_BASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073,
  4097, 6145, 8193, 12289, 16385, 24577];
const DIST_EXTRA = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

function buildHuffman(lengths) {
  const counts = new Uint16Array(16), offs = new Uint16Array(16);
  for (let i = 0; i < lengths.length; i++) counts[lengths[i]]++;
  counts[0] = 0;
  for (let i = 1; i < 16; i++) offs[i] = offs[i - 1] + counts[i - 1];
  const symbols = new Uint16Array(lengths.length);
  for (let i = 0; i < lengths.length; i++) if (lengths[i]) symbols[offs[lengths[i]]++] = i;
  return { counts: counts, symbols: symbols };
}

function inflateRaw(data, sizeHint) {
  let out = new Uint8Array(sizeHint && sizeHint > 0 ? sizeHint : Math.max(1024, data.length * 4));
  let op = 0, pos = 0, bitBuf = 0, bitCnt = 0;
  function need(n) {
    if (op + n <= out.length) return;
    let size = out.length * 2;
    while (size < op + n) size *= 2;
    const o = new Uint8Array(size); o.set(out.subarray(0, op)); out = o;
  }
  function bits(n) {
    while (bitCnt < n) {
      if (pos >= data.length) throw new Error('The compressed data ends too soon.');
      bitBuf |= data[pos++] << bitCnt; bitCnt += 8;
    }
    const v = bitBuf & ((1 << n) - 1);
    bitBuf >>>= n; bitCnt -= n;
    return v;
  }
  function decode(h) {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const count = h.counts[len];
      if (code - count < first) return h.symbols[index + (code - first)];
      index += count; first += count; first <<= 1; code <<= 1;
    }
    throw new Error('Damaged compressed data.');
  }
  let fixedLit = null, fixedDist = null;
  let final = 0;
  while (!final) {
    final = bits(1);
    const type = bits(2);
    if (type === 0) {
      bitBuf = 0; bitCnt = 0;
      if (pos + 4 > data.length) throw new Error('The compressed data ends too soon.');
      const len = data[pos] | (data[pos + 1] << 8), nlen = data[pos + 2] | (data[pos + 3] << 8);
      if ((len ^ 0xffff) !== nlen) throw new Error('Damaged compressed data.');
      pos += 4;
      if (pos + len > data.length) throw new Error('The compressed data ends too soon.');
      need(len);
      out.set(data.subarray(pos, pos + len), op); op += len; pos += len;
      continue;
    }
    let lit, dist;
    if (type === 1) {
      if (!fixedLit) {
        const l = new Uint8Array(288);
        for (let i = 0; i < 144; i++) l[i] = 8;
        for (let i = 144; i < 256; i++) l[i] = 9;
        for (let i = 256; i < 280; i++) l[i] = 7;
        for (let i = 280; i < 288; i++) l[i] = 8;
        fixedLit = buildHuffman(l);
        const d = new Uint8Array(30); d.fill(5); fixedDist = buildHuffman(d);
      }
      lit = fixedLit; dist = fixedDist;
    } else if (type === 2) {
      const hlit = bits(5) + 257, hdist = bits(5) + 1, hclen = bits(4) + 4;
      const cl = new Uint8Array(19);
      for (let i = 0; i < hclen; i++) cl[CL_ORDER[i]] = bits(3);
      const clh = buildHuffman(cl);
      const lens = new Uint8Array(hlit + hdist);
      for (let i = 0; i < hlit + hdist;) {
        const sym = decode(clh);
        if (sym < 16) lens[i++] = sym;
        else if (sym === 16) { const prev = lens[i - 1]; let r = 3 + bits(2); while (r--) lens[i++] = prev; }
        else if (sym === 17) { let r = 3 + bits(3); while (r--) lens[i++] = 0; }
        else { let r = 11 + bits(7); while (r--) lens[i++] = 0; }
      }
      lit = buildHuffman(lens.subarray(0, hlit));
      dist = buildHuffman(lens.subarray(hlit));
    } else throw new Error('Damaged compressed data.');
    for (;;) {
      const sym = decode(lit);
      if (sym < 256) { need(1); out[op++] = sym; }
      else if (sym === 256) break;
      else {
        const li = sym - 257;
        const len = LEN_BASE[li] + bits(LEN_EXTRA[li]);
        const di = decode(dist);
        const d = DIST_BASE[di] + bits(DIST_EXTRA[di]);
        if (d > op) throw new Error('Damaged compressed data.');
        need(len);
        for (let k = 0; k < len; k++) { out[op] = out[op - d]; op++; }
      }
    }
  }
  return out.subarray(0, op);
}

let CRC_TABLE = null;
function crc32(bytes) {
  if (!CRC_TABLE) {
    CRC_TABLE = new Uint32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      CRC_TABLE[n] = c >>> 0;
    }
  }
  let c = 0xffffffff;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function isZip(b) { return b.length > 4 && b[0] === 0x50 && b[1] === 0x4b && (b[2] === 3 || b[2] === 5) ; }

// Returns [{ name, bytes() }], read from the central directory at the end.
function readZip(b) {
  const u32 = function (i) { return (b[i] | (b[i + 1] << 8) | (b[i + 2] << 16) | (b[i + 3] << 24)) >>> 0; };
  const u16 = function (i) { return b[i] | (b[i + 1] << 8); };
  let eocd = -1;
  for (let i = b.length - 22; i >= Math.max(0, b.length - 66000); i--) {
    if (b[i] === 0x50 && b[i + 1] === 0x4b && b[i + 2] === 5 && b[i + 3] === 6) { eocd = i; break; }
  }
  if (eocd < 0) throw new Error('This zip file is cut short: its table of contents is missing.');
  const count = u16(eocd + 10);
  let p = u32(eocd + 16);
  const entries = [];
  for (let k = 0; k < count; k++) {
    if (u32(p) !== 0x02014b50) throw new Error('This zip file is damaged.');
    const method = u16(p + 10), flags = u16(p + 8);
    const csize = u32(p + 20), usize = u32(p + 24);
    const nlen = u16(p + 28), xlen = u16(p + 30), clen = u16(p + 32);
    const local = u32(p + 42);
    const nameBytes = b.subarray(p + 46, p + 46 + nlen);
    const name = (flags & 0x800) || validUtf8(nameBytes, 0) ? utf8Decode(nameBytes, 0) : cp1252Decode(nameBytes);
    p += 46 + nlen + xlen + clen;
    if (/\/$/.test(name)) continue;
    entries.push({
      name: name, size: usize, encrypted: !!(flags & 1), method: method,
      bytes: (function (local, method, csize, usize, flags) {
        return function () {
          if (flags & 1) throw new Error('This zip is locked with a password.');
          const start = local + 30 + u16(local + 26) + u16(local + 28);
          const raw = b.subarray(start, start + csize);
          if (method === 0) return raw;
          if (method === 8) return inflateRaw(raw, usize);
          throw new Error('This zip uses a kind of compression this tool does not read (method ' + method + ').');
        };
      })(local, method, csize, usize, flags)
    });
  }
  return entries;
}

function zipEntry(entries, name) {
  const low = name.toLowerCase();
  for (let i = 0; i < entries.length; i++) if (entries[i].name.toLowerCase() === low) return entries[i];
  return null;
}

// Store-only zip writer. files: [{ name, data (string or Uint8Array), date? }]
function writeZip(files, when) {
  const parts = [], central = [];
  let offset = 0;
  const dt = when || { y: 2027, m: 1, d: 1, h: 12, mi: 0 };
  const dosTime = (dt.h << 11) | (dt.mi << 5);
  const dosDate = ((dt.y - 1980) << 9) | (dt.m << 5) | dt.d;
  function u16(v) { return [v & 0xff, (v >> 8) & 0xff]; }
  function u32(v) { return [v & 0xff, (v >> 8) & 0xff, (v >> 16) & 0xff, (v >>> 24) & 0xff]; }
  files.forEach(function (f) {
    const data = typeof f.data === 'string' ? utf8Encode(f.data) : f.data;
    const nameB = utf8Encode(f.name);
    const crc = crc32(data);
    const head = [].concat(u32(0x04034b50), u16(20), u16(0x800), u16(0), u16(dosTime), u16(dosDate), u32(crc),
      u32(data.length), u32(data.length), u16(nameB.length), u16(0));
    parts.push(Uint8Array.from(head), nameB, data);
    central.push([[].concat(u32(0x02014b50), u16(20), u16(20), u16(0x800), u16(0), u16(dosTime), u16(dosDate), u32(crc),
      u32(data.length), u32(data.length), u16(nameB.length), u16(0), u16(0), u16(0), u16(0), u32(0), u32(offset)), nameB]);
    offset += head.length + nameB.length + data.length;
  });
  let csize = 0;
  central.forEach(function (c) { const a = Uint8Array.from(c[0]); parts.push(a, c[1]); csize += a.length + c[1].length; });
  parts.push(Uint8Array.from([].concat(u32(0x06054b50), u16(0), u16(0), u16(files.length), u16(files.length), u32(csize), u32(offset), u16(0))));
  let total = 0;
  parts.forEach(function (p) { total += p.length; });
  const out = new Uint8Array(total);
  let o = 0;
  parts.forEach(function (p) { out.set(p, o); o += p.length; });
  return out;
}

M.zip = { inflateRaw, crc32, readZip, writeZip, isZip };
