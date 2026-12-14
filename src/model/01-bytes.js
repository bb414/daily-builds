// ---------------------------------------------------------------------------
// Bytes: readers, writers, text decoding, CRC-32 and a small inflate.
// ---------------------------------------------------------------------------

function toBytes(b) {
  if (b instanceof Uint8Array) return b;
  if (b && b.buffer instanceof ArrayBuffer) return new Uint8Array(b.buffer, b.byteOffset || 0, b.byteLength);
  return new Uint8Array(b);
}

function rd16(b, o, le) {
  return le ? (b[o] | (b[o + 1] << 8)) : ((b[o] << 8) | b[o + 1]);
}

function rd32(b, o, le) {
  return le
    ? (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16)) + b[o + 3] * 16777216
    : b[o] * 16777216 + ((b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]);
}

function rd24le(b, o) { return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16); }

function ascii(b, s, e) {
  let r = '';
  for (let i = s; i < e && i < b.length; i++) r += String.fromCharCode(b[i]);
  return r;
}

function startsWithAscii(b, o, text) {
  if (o + text.length > b.length) return false;
  for (let i = 0; i < text.length; i++) if (b[o + i] !== text.charCodeAt(i)) return false;
  return true;
}

function indexOfAscii(b, text, from, to) {
  const first = text.charCodeAt(0);
  const end = Math.min(to === undefined ? b.length : to, b.length) - text.length;
  for (let i = from || 0; i <= end; i++) {
    if (b[i] === first && startsWithAscii(b, i, text)) return i;
  }
  return -1;
}

// UTF-8 decoding that never throws. Each byte that does not start a valid sequence
// becomes one U+FFFD; the Python companion uses the same rule so both agree exactly.
function utf8(b, s, e) {
  s = s || 0; e = e === undefined ? b.length : Math.min(e, b.length);
  let r = '';
  let i = s;
  while (i < e) {
    const c = b[i];
    if (c < 0x80) { r += String.fromCharCode(c); i++; continue; }
    let need = 0, cp = 0, min = 0;
    if (c >= 0xC2 && c <= 0xDF) { need = 1; cp = c & 0x1F; min = 0x80; }
    else if (c >= 0xE0 && c <= 0xEF) { need = 2; cp = c & 0x0F; min = 0x800; }
    else if (c >= 0xF0 && c <= 0xF4) { need = 3; cp = c & 0x07; min = 0x10000; }
    else { r += '�'; i++; continue; }
    let ok = i + need < e;
    for (let k = 1; ok && k <= need; k++) {
      const cc = b[i + k];
      if ((cc & 0xC0) !== 0x80) ok = false; else cp = (cp << 6) | (cc & 0x3F);
    }
    if (!ok || cp < min || cp > 0x10FFFF || (cp >= 0xD800 && cp <= 0xDFFF)) { r += '�'; i++; continue; }
    r += String.fromCodePoint(cp);
    i += need + 1;
  }
  return r;
}

function latin1(b, s, e) { return ascii(b, s, e); }

function utf16(b, s, e, le) {
  let r = '';
  for (let i = s; i + 1 < e; i += 2) {
    const c = rd16(b, i, le);
    if (c === 0) break;
    r += String.fromCharCode(c);
  }
  return r;
}

function encodeUtf8(str) {
  const out = [];
  for (const ch of String(str)) {
    let cp = ch.codePointAt(0);
    if (cp < 0x80) out.push(cp);
    else if (cp < 0x800) out.push(0xC0 | (cp >> 6), 0x80 | (cp & 63));
    else if (cp < 0x10000) out.push(0xE0 | (cp >> 12), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
    else out.push(0xF0 | (cp >> 18), 0x80 | ((cp >> 12) & 63), 0x80 | ((cp >> 6) & 63), 0x80 | (cp & 63));
  }
  return new Uint8Array(out);
}

function asciiBytes(str) {
  const out = new Uint8Array(str.length);
  for (let i = 0; i < str.length; i++) out[i] = str.charCodeAt(i) & 0xFF;
  return out;
}

function concatBytes(parts) {
  let n = 0;
  for (const p of parts) n += p.length;
  const out = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

function be16(v) { return new Uint8Array([(v >> 8) & 255, v & 255]); }
function be32(v) { return new Uint8Array([(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255]); }
function le16(v) { return new Uint8Array([v & 255, (v >> 8) & 255]); }
function le32(v) { return new Uint8Array([v & 255, (v >>> 8) & 255, (v >>> 16) & 255, (v >>> 24) & 255]); }

const CRC_TABLE = (function () {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) {
    let c = n;
    for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1;
    t[n] = c >>> 0;
  }
  return t;
})();

function crc32(b, s, e) {
  let c = 0xFFFFFFFF;
  s = s || 0; e = e === undefined ? b.length : e;
  for (let i = s; i < e; i++) c = CRC_TABLE[(c ^ b[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

// A small raw-deflate decoder (after Mark Adler's puff.c), used for the compressed
// text, profile and metadata chunks inside PNG files. It stops at `limit` bytes so a
// hostile file cannot make it run away.
const LBASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEXT = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DBASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const DEXT = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CL_ORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];

function huffTable(lengths, n) {
  const count = new Uint16Array(16), offs = new Uint16Array(16), symbol = new Uint16Array(n);
  for (let i = 0; i < n; i++) count[lengths[i]]++;
  count[0] = 0;
  for (let i = 1; i < 16; i++) offs[i] = offs[i - 1] + count[i - 1];
  for (let i = 0; i < n; i++) if (lengths[i]) symbol[offs[lengths[i]]++] = i;
  return { count, symbol };
}

function inflateRaw(src, limit) {
  limit = limit || 32 * 1024 * 1024;
  let out = new Uint8Array(Math.max(1024, src.length * 4));
  let op = 0, ip = 0, bb = 0, bc = 0;
  function need(n) {
    while (bc < n) {
      if (ip >= src.length) throw new Error('The compressed data ends early.');
      bb |= src[ip++] << bc; bc += 8;
    }
  }
  function bits(n) { need(n); const v = bb & ((1 << n) - 1); bb >>>= n; bc -= n; return v; }
  function ensure(n) {
    if (op + n <= out.length) return;
    if (op + n > limit) throw new Error('The compressed data is larger than this tool will unpack.');
    let nl = out.length * 2;
    while (nl < op + n) nl *= 2;
    const o2 = new Uint8Array(Math.min(nl, limit));
    o2.set(out.subarray(0, op));
    out = o2;
  }
  function decode(h) {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const c = h.count[len];
      if (code - c < first) return h.symbol[index + (code - first)];
      index += c; first += c; first <<= 1; code <<= 1;
    }
    throw new Error('The compressed data is damaged.');
  }
  function codes(lit, dist) {
    for (;;) {
      let sym = decode(lit);
      if (sym < 256) { ensure(1); out[op++] = sym; continue; }
      if (sym === 256) return;
      sym -= 257;
      if (sym >= 29) throw new Error('The compressed data is damaged.');
      const len = LBASE[sym] + bits(LEXT[sym]);
      const ds = decode(dist);
      if (ds >= 30) throw new Error('The compressed data is damaged.');
      const d = DBASE[ds] + bits(DEXT[ds]);
      if (d > op) throw new Error('The compressed data is damaged.');
      ensure(len);
      for (let k = 0; k < len; k++) { out[op] = out[op - d]; op++; }
    }
  }
  let fixedLit = null, fixedDist = null;
  let last = 0;
  do {
    last = bits(1);
    const type = bits(2);
    if (type === 0) {
      bb = 0; bc = 0;
      if (ip + 4 > src.length) throw new Error('The compressed data ends early.');
      const len = src[ip] | (src[ip + 1] << 8);
      const nlen = src[ip + 2] | (src[ip + 3] << 8);
      if ((len ^ 0xFFFF) !== nlen) throw new Error('The compressed data is damaged.');
      ip += 4;
      if (ip + len > src.length) throw new Error('The compressed data ends early.');
      ensure(len);
      out.set(src.subarray(ip, ip + len), op); op += len; ip += len;
    } else if (type === 1) {
      if (!fixedLit) {
        const l = new Uint8Array(288);
        for (let i = 0; i < 144; i++) l[i] = 8;
        for (let i = 144; i < 256; i++) l[i] = 9;
        for (let i = 256; i < 280; i++) l[i] = 7;
        for (let i = 280; i < 288; i++) l[i] = 8;
        fixedLit = huffTable(l, 288);
        const d = new Uint8Array(30).fill(5);
        fixedDist = huffTable(d, 30);
      }
      codes(fixedLit, fixedDist);
    } else if (type === 2) {
      const nlen = bits(5) + 257, ndist = bits(5) + 1, ncode = bits(4) + 4;
      const lengths = new Uint8Array(320);
      for (let i = 0; i < ncode; i++) lengths[CL_ORDER[i]] = bits(3);
      for (let i = ncode; i < 19; i++) lengths[CL_ORDER[i]] = 0;
      const lencode = huffTable(lengths, 19);
      const all = new Uint8Array(nlen + ndist);
      let idx = 0;
      while (idx < nlen + ndist) {
        let sym = decode(lencode);
        if (sym < 16) { all[idx++] = sym; continue; }
        let len = 0, rep = 0;
        if (sym === 16) { if (idx === 0) throw new Error('The compressed data is damaged.'); len = all[idx - 1]; rep = 3 + bits(2); }
        else if (sym === 17) rep = 3 + bits(3);
        else rep = 11 + bits(7);
        if (idx + rep > nlen + ndist) throw new Error('The compressed data is damaged.');
        while (rep--) all[idx++] = len;
      }
      codes(huffTable(all.subarray(0, nlen), nlen), huffTable(all.subarray(nlen), ndist));
    } else {
      throw new Error('The compressed data is damaged.');
    }
  } while (!last);
  return out.slice(0, op);
}

function zlibInflate(data, limit) {
  if (data.length < 2 || (data[0] & 15) !== 8 || ((data[0] << 8) | data[1]) % 31 !== 0) {
    throw new Error('Not zlib-compressed data.');
  }
  return inflateRaw(data.subarray(2), limit);
}

// ---------------------------------------------------------------------------
// What is this file? Judged by its first bytes, never by its name.
// ---------------------------------------------------------------------------

const RAW_EXTS = ['dng', 'cr2', 'cr3', 'nef', 'nrw', 'arw', 'srf', 'sr2', 'orf', 'rw2', 'pef', 'raf', 'srw', 'raw', 'rwl', '3fr', 'iiq', 'x3f'];

const KINDS = {
  jpeg: { label: 'JPEG photo', mime: 'image/jpeg', ext: 'jpg', decode: 'yes', strip: true },
  png: { label: 'PNG image', mime: 'image/png', ext: 'png', decode: 'yes', strip: true },
  webp: { label: 'WebP image', mime: 'image/webp', ext: 'webp', decode: 'yes', strip: true },
  gif: { label: 'GIF image', mime: 'image/gif', ext: 'gif', decode: 'yes', strip: true },
  heic: { label: 'HEIC photo (iPhone and some Android phones)', mime: 'image/heic', ext: 'heic', decode: 'maybe', strip: false },
  avif: { label: 'AVIF image', mime: 'image/avif', ext: 'avif', decode: 'yes', strip: false },
  bmp: { label: 'BMP image', mime: 'image/bmp', ext: 'bmp', decode: 'yes', strip: false },
  tiff: { label: 'TIFF image', mime: 'image/tiff', ext: 'tif', decode: 'maybe', strip: false },
  raw: { label: 'camera RAW file', mime: 'application/octet-stream', ext: 'raw', decode: 'no', strip: false },
  jxl: { label: 'JPEG XL image', mime: 'image/jxl', ext: 'jxl', decode: 'maybe', strip: false },
  ico: { label: 'icon file', mime: 'image/x-icon', ext: 'ico', decode: 'yes', strip: false },
  svg: { label: 'SVG drawing', mime: 'image/svg+xml', ext: 'svg', decode: 'no', strip: false },
  pdf: { label: 'PDF document', mime: 'application/pdf', ext: 'pdf', decode: 'no', strip: false },
  html: { label: 'web page', mime: 'text/html', ext: 'html', decode: 'no', strip: false },
  zip: { label: 'zip archive', mime: 'application/zip', ext: 'zip', decode: 'no', strip: false },
  video: { label: 'video file', mime: 'video/mp4', ext: 'mp4', decode: 'no', strip: false },
  empty: { label: 'empty file', mime: 'application/octet-stream', ext: '', decode: 'no', strip: false },
  unknown: { label: 'file of an unknown kind', mime: 'application/octet-stream', ext: '', decode: 'no', strip: false }
};

function extOf(name) {
  const m = /\.([A-Za-z0-9]{1,5})$/.exec(String(name || ''));
  return m ? m[1].toLowerCase() : '';
}

function baseName(name) {
  const n = String(name || '').split(/[\\/]/).pop();
  const i = n.lastIndexOf('.');
  return i > 0 ? n.slice(0, i) : n;
}

function sniff(bytes, name) {
  const b = toBytes(bytes);
  const ext = extOf(name);
  let kind = 'unknown';
  let brand = '';
  if (b.length === 0) kind = 'empty';
  else if (b[0] === 0xFF && b[1] === 0xD8 && b[2] === 0xFF) kind = 'jpeg';
  else if (b[0] === 0x89 && startsWithAscii(b, 1, 'PNG\r\n\x1a\n')) kind = 'png';
  else if (startsWithAscii(b, 0, 'GIF87a') || startsWithAscii(b, 0, 'GIF89a')) kind = 'gif';
  else if (startsWithAscii(b, 0, 'RIFF') && startsWithAscii(b, 8, 'WEBP')) kind = 'webp';
  else if (b.length >= 12 && startsWithAscii(b, 4, 'ftyp')) {
    brand = ascii(b, 8, 12);
    const compat = ascii(b, 16, Math.min(b.length, 8 + rd32(b, 0)));
    if (/^(heic|heix|hevc|hevx|heim|heis|hevm|hevs)$/.test(brand) || (/^(mif1|msf1)$/.test(brand) && /hei|hev/.test(compat))) kind = 'heic';
    else if (/^(avif|avis)$/.test(brand) || (/^(mif1|msf1)$/.test(brand) && /avif/.test(compat))) kind = 'avif';
    else if (brand === 'crx ') kind = 'raw';
    else if (/^(mif1|msf1)$/.test(brand)) kind = 'heic';
    else kind = 'video';
  }
  else if (b[0] === 0x42 && b[1] === 0x4D && b.length > 26) kind = 'bmp';
  else if ((startsWithAscii(b, 0, 'II') && (b[2] === 42 || b[2] === 0x55 || b[2] === 0x52) && b[3] === 0) ||
           (startsWithAscii(b, 0, 'MM') && b[2] === 0 && b[3] === 42) ||
           startsWithAscii(b, 0, 'IIRO')) {
    kind = (RAW_EXTS.indexOf(ext) >= 0 || b[2] !== 42) ? 'raw' : 'tiff';
  }
  else if (startsWithAscii(b, 0, 'FUJIFILMCCD-RAW')) kind = 'raw';
  else if (startsWithAscii(b, 0, '%PDF')) kind = 'pdf';
  else if (startsWithAscii(b, 0, 'PK\x03\x04') || startsWithAscii(b, 0, 'PK\x05\x06')) kind = 'zip';
  else if ((b[0] === 0xFF && b[1] === 0x0A) || startsWithAscii(b, 4, 'JXL ')) kind = 'jxl';
  else if (b[0] === 0 && b[1] === 0 && b[2] === 1 && b[3] === 0 && b.length > 6) kind = 'ico';
  else {
    const head = ascii(b, 0, Math.min(b.length, 512)).replace(/^﻿|^\xEF\xBB\xBF/, '').trimStart().toLowerCase();
    if (/^<\?xml[\s\S]*<svg|^<svg/.test(head)) kind = 'svg';
    else if (/^<!doctype html|^<html|^<head|^<body/.test(head)) kind = 'html';
  }
  const k = KINDS[kind];
  const notes = [];
  const expected = { jpeg: ['jpg', 'jpeg', 'jpe', 'jfif'], png: ['png'], webp: ['webp'], gif: ['gif'], heic: ['heic', 'heif', 'hif'], avif: ['avif'], tiff: ['tif', 'tiff'], bmp: ['bmp', 'dib'] }[kind];
  if (expected && ext && expected.indexOf(ext) < 0) {
    notes.push('Named .' + ext + ' but it is really a ' + k.label + '. The packed copy gets the right ending.');
  }
  return { kind, label: k.label, mime: k.mime, ext: k.ext, decode: k.decode, canStrip: k.strip, brand: brand.trim(), nameExt: ext, notes };
}
