// ---------------------------------------------------------------- bytes and text

const te = new TextEncoder();
function utf8Encode(s) { return te.encode(s); }
function decodeAs(bytes, encoding) {
  try { return new TextDecoder(encoding, { fatal: false }).decode(bytes); } catch (e) { return new TextDecoder('windows-1252').decode(bytes); }
}
function isValidUtf8(b, start, end) {
  let i = start || 0;
  const n = end === undefined ? b.length : end;
  while (i < n) {
    const c = b[i];
    if (c < 0x80) { i++; continue; }
    let need = 0;
    if (c >= 0xC2 && c <= 0xDF) need = 1; else if (c >= 0xE0 && c <= 0xEF) need = 2; else if (c >= 0xF0 && c <= 0xF4) need = 3; else return false;
    if (i + need >= n) return true; // a character cut at the very end is fine
    for (let k = 1; k <= need; k++) if ((b[i + k] & 0xC0) !== 0x80) return false;
    i += need + 1;
  }
  return true;
}
function u16be(b, o) { return (b[o] << 8) | b[o + 1]; }
function u32be(b, o) { return ((b[o] << 24) >>> 0) + (b[o + 1] << 16) + (b[o + 2] << 8) + b[o + 3]; }
function u16le(b, o) { return b[o] | (b[o + 1] << 8); }
function u32le(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16)) + ((b[o + 3] << 24) >>> 0); }
function concatBytes(parts) {
  let n = 0;
  for (const p of parts) n += p.length;
  const out = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}
function bytesStartWith(b, sig, at) {
  at = at || 0;
  if (typeof sig === 'string') { for (let i = 0; i < sig.length; i++) if (b[at + i] !== sig.charCodeAt(i)) return false; return true; }
  for (let i = 0; i < sig.length; i++) if (b[at + i] !== sig[i]) return false;
  return true;
}
function latin1(b, start, end) { let s = ''; for (let i = start; i < end; i++) s += String.fromCharCode(b[i]); return s; }

const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
function b64encode(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 3) {
    const a = bytes[i], b = bytes[i + 1], c = bytes[i + 2];
    s += B64[a >> 2] + B64[((a & 3) << 4) | ((b || 0) >> 4)] + (i + 1 < bytes.length ? B64[((b & 15) << 2) | ((c || 0) >> 6)] : '=') + (i + 2 < bytes.length ? B64[c & 63] : '=');
  }
  return s;
}
function b64decode(str) {
  const clean = String(str).replace(/[^A-Za-z0-9+/_-]/g, '');
  const out = new Uint8Array(Math.floor(clean.length * 3 / 4));
  let o = 0, buf = 0, bits = 0;
  for (let i = 0; i < clean.length; i++) {
    let v = B64.indexOf(clean[i]);
    if (v < 0) v = clean[i] === '-' ? 62 : 63;
    buf = (buf << 6) | v; bits += 6;
    if (bits >= 8) { bits -= 8; out[o++] = (buf >> bits) & 255; }
  }
  return out.subarray(0, o);
}

// a short, stable fingerprint (FNV-1a, 32 bits) used for IDs that stay the same when a book is made again
function fnv(str, seed) {
  let h = seed === undefined ? 0x811c9dc5 : seed;
  for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return h >>> 0;
}
function fnvBytes(b) { let h = 0x811c9dc5; for (let i = 0; i < b.length; i++) { h ^= b[i]; h = Math.imul(h, 0x01000193) >>> 0; } return h >>> 0; }
function hex8(n) { return (n >>> 0).toString(16).padStart(8, '0'); }
function stableUuid(text) {
  const a = hex8(fnv(text)), b = hex8(fnv(text, 0x12345678)), c = hex8(fnv(text, 0x9e3779b9)), d = hex8(fnv(text, 0x7f4a7c15));
  return `${a}-${b.slice(0, 4)}-4${b.slice(5, 8)}-a${c.slice(1, 4)}-${c.slice(4)}${d}`;
}

// ---------------------------------------------------------------- guessing a text encoding

// letters each language uses beyond plain ASCII; an encoding wins when its reading fits one language well
const LANG_LETTERS = {
  cs: 'áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ', sk: 'áäčďéíĺľňóôŕšťúýžÁÄČĎÉÍĹĽŇÓÔŔŠŤÚÝŽ', pl: 'ąćęłńóśźżĄĆĘŁŃÓŚŹŻ',
  hu: 'áéíóöőúüűÁÉÍÓÖŐÚÜŰ', hr: 'čćđšžČĆĐŠŽ', ro: 'ăâîșțşţĂÂÎȘȚŞŢ', de: 'äöüßÄÖÜ', fr: 'àâæçèéêëîïôœùûüÿÀÂÆÇÈÉÊËÎÏÔŒÙÛÜŸ',
  es: 'áéíñóúüÁÉÍÑÓÚÜ¿¡', it: 'àèéìíòóùÀÈÉÌÒÙ', pt: 'àáâãçéêíóôõúÀÁÂÃÇÉÊÍÓÔÕÚ', nl: 'éëïöüÉËÏÖÜ', da: 'æøåÆØÅéÉ', sv: 'åäöÅÄÖéÉ',
  ru: 'абвгдеёжзийклмнопрстуфхцчшщъыьэюяАБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ', uk: 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюяАБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЬЮЯ',
};
const ENCODING_LANGS = {
  'windows-1250': ['cs', 'sk', 'pl', 'hu', 'hr', 'ro'], 'iso-8859-2': ['cs', 'sk', 'pl', 'hu', 'hr', 'ro'],
  'windows-1252': ['de', 'fr', 'es', 'it', 'pt', 'nl', 'da', 'sv'], 'windows-1251': ['ru', 'uk'], 'koi8-r': ['ru'],
};
const NEUTRAL = new Set('“”„‘’‚«»–…•€£§°©®™ \u00a0·×÷±¹²³½¼¾'.split(''));
function encodingScore(text) {
  let best = -Infinity, bestLang = null;
  const counts = new Map();
  for (const ch of text) if (ch.charCodeAt(0) > 127) counts.set(ch, (counts.get(ch) || 0) + 1);
  for (const [lang, letters] of Object.entries(LANG_LETTERS)) {
    let s = 0;
    for (const [ch, n] of counts) {
      if (letters.includes(ch)) s += n * 2;
      else if (NEUTRAL.has(ch)) s += 0;
      else if (/[\u0080-\u009f\ufffd]/.test(ch)) s -= n * 8;
      else s -= n * 4;
    }
    if (s > best) { best = s; bestLang = lang; }
  }
  return { score: best, lang: bestLang };
}
// returns { encoding, text, why, lang }
function decodeUnknown(bytes, hint) {
  if (bytes[0] === 0xEF && bytes[1] === 0xBB && bytes[2] === 0xBF) return { encoding: 'utf-8', text: decodeAs(bytes.subarray(3), 'utf-8'), why: 'marked as UTF-8 at the start of the file' };
  if (bytes[0] === 0xFF && bytes[1] === 0xFE) return { encoding: 'utf-16le', text: decodeAs(bytes.subarray(2), 'utf-16le'), why: 'marked as UTF-16 at the start of the file' };
  if (bytes[0] === 0xFE && bytes[1] === 0xFF) return { encoding: 'utf-16be', text: decodeAs(bytes.subarray(2), 'utf-16be'), why: 'marked as UTF-16 at the start of the file' };
  // UTF-16 without a mark: every other byte zero
  if (bytes.length > 8) {
    let zEven = 0, zOdd = 0;
    const n = Math.min(bytes.length, 2000);
    for (let i = 0; i < n; i++) if (bytes[i] === 0) { if (i % 2) zOdd++; else zEven++; }
    if (zOdd > n * 0.3 && zEven < n * 0.02) return { encoding: 'utf-16le', text: decodeAs(bytes, 'utf-16le'), why: 'looks like UTF-16 without a marker' };
    if (zEven > n * 0.3 && zOdd < n * 0.02) return { encoding: 'utf-16be', text: decodeAs(bytes, 'utf-16be'), why: 'looks like UTF-16 without a marker' };
  }
  if (hint) {
    const h = normaliseEncodingName(hint);
    if (h && h !== 'utf-8') return { encoding: h, text: decodeAs(bytes, h), why: `the file says it is ${h}` };
  }
  if (isValidUtf8(bytes)) return { encoding: 'utf-8', text: decodeAs(bytes, 'utf-8'), why: 'reads cleanly as UTF-8' };
  let best = null;
  for (const enc of Object.keys(ENCODING_LANGS)) {
    const text = decodeAs(bytes, enc);
    const sc = encodingScore(text);
    if (!ENCODING_LANGS[enc].includes(sc.lang)) sc.score -= 5;
    if (!best || sc.score > best.score) best = { encoding: enc, text, score: sc.score, lang: sc.lang };
  }
  const names = { 'windows-1250': 'Windows-1250 (Central European)', 'iso-8859-2': 'ISO-8859-2 (Central European)', 'windows-1252': 'Windows-1252 (Western European)', 'windows-1251': 'Windows-1251 (Cyrillic)', 'koi8-r': 'KOI8-R (Russian)' };
  return { encoding: best.encoding, text: best.text, lang: best.lang, why: `not UTF-8; the letters only make sense as ${names[best.encoding]}` };
}
function normaliseEncodingName(name) {
  const n = String(name || '').trim().toLowerCase().replace(/^x-/, '');
  if (!n) return null;
  if (/^utf-?8$/.test(n)) return 'utf-8';
  if (/^(cp|windows-?)125([0-8])$/.test(n)) return 'windows-125' + n.slice(-1);
  if (/^(iso-?8859-?|latin)(\d+)$/.test(n)) { const m = n.match(/(\d+)$/)[1]; return m === '1' ? 'windows-1252' : 'iso-8859-' + m; }
  if (n === 'ascii' || n === 'us-ascii') return 'windows-1252';
  if (/^utf-?16/.test(n)) return n.includes('be') ? 'utf-16be' : 'utf-16le';
  if (n === 'koi8-r' || n === 'koi8r') return 'koi8-r';
  try { new TextDecoder(n); return n; } catch (e) { return null; }
}

// ---------------------------------------------------------------- inflate (RFC 1951), written out so it also runs outside the browser

const LBASE = [3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258];
const LEXT = [0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0];
const DBASE = [1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577];
const DEXT = [0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13];
const CLORDER = [16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15];
function huffTable(lengths) {
  const counts = new Uint16Array(16), offs = new Uint16Array(16), symbols = new Uint16Array(lengths.length);
  for (const l of lengths) counts[l]++;
  counts[0] = 0;
  for (let i = 1; i < 16; i++) offs[i] = offs[i - 1] + counts[i - 1];
  for (let s = 0; s < lengths.length; s++) if (lengths[s]) symbols[offs[lengths[s]]++] = s;
  return { counts, symbols };
}
let FIXED_L = null, FIXED_D = null;
function fixedTables() {
  if (!FIXED_L) {
    const l = new Uint8Array(288);
    for (let i = 0; i < 288; i++) l[i] = i < 144 ? 8 : i < 256 ? 9 : i < 280 ? 7 : 8;
    FIXED_L = huffTable(l);
    FIXED_D = huffTable(new Uint8Array(30).fill(5));
  }
  return [FIXED_L, FIXED_D];
}
// inflates raw deflate data from `start`; returns {out, end, complete}; a cut-short stream gives what was there
function inflateRaw(src, start, sizeHint) {
  let pos = start || 0, bitbuf = 0, bitcnt = 0;
  let out = new Uint8Array(Math.max(1024, sizeHint || src.length * 4));
  let o = 0;
  const ensure = (n) => { if (o + n > out.length) { const nn = new Uint8Array(Math.max(out.length * 2, o + n)); nn.set(out.subarray(0, o)); out = nn; } };
  const bits = (n) => {
    while (bitcnt < n) { if (pos >= src.length) throw new Error('cut short'); bitbuf |= src[pos++] << bitcnt; bitcnt += 8; }
    const v = bitbuf & ((1 << n) - 1); bitbuf >>>= n; bitcnt -= n; return v;
  };
  const decode = (h) => {
    let code = 0, first = 0, index = 0;
    for (let len = 1; len < 16; len++) {
      code |= bits(1);
      const count = h.counts[len];
      if (code - first < count) return h.symbols[index + code - first];
      index += count; first += count; first <<= 1; code <<= 1;
    }
    throw new Error('bad code');
  };
  let complete = false;
  try {
    let last = 0;
    while (!last) {
      last = bits(1);
      const type = bits(2);
      if (type === 0) {
        bitbuf = 0; bitcnt = 0;
        if (pos + 4 > src.length) throw new Error('cut short');
        const len = src[pos] | (src[pos + 1] << 8);
        pos += 4;
        const avail = Math.min(len, src.length - pos);
        ensure(avail); out.set(src.subarray(pos, pos + avail), o); o += avail; pos += avail;
        if (avail < len) throw new Error('cut short');
        continue;
      }
      let lt, dt;
      if (type === 1) [lt, dt] = fixedTables();
      else if (type === 2) {
        const hlit = bits(5) + 257, hdist = bits(5) + 1, hclen = bits(4) + 4;
        const cl = new Uint8Array(19);
        for (let i = 0; i < hclen; i++) cl[CLORDER[i]] = bits(3);
        const clt = huffTable(cl);
        const lens = new Uint8Array(hlit + hdist);
        for (let i = 0; i < hlit + hdist;) {
          const sym = decode(clt);
          if (sym < 16) lens[i++] = sym;
          else {
            let rep = 0, val = 0;
            if (sym === 16) { if (!i) throw new Error('bad lengths'); val = lens[i - 1]; rep = 3 + bits(2); }
            else if (sym === 17) rep = 3 + bits(3); else rep = 11 + bits(7);
            while (rep-- && i < hlit + hdist) lens[i++] = val;
          }
        }
        lt = huffTable(lens.subarray(0, hlit)); dt = huffTable(lens.subarray(hlit));
      } else throw new Error('bad block type');
      for (;;) {
        const sym = decode(lt);
        if (sym < 256) { ensure(1); out[o++] = sym; }
        else if (sym === 256) break;
        else {
          const li = sym - 257;
          if (li >= 29) throw new Error('bad length');
          const len = LBASE[li] + bits(LEXT[li]);
          const di = decode(dt);
          const dist = DBASE[di] + bits(DEXT[di]);
          if (dist > o) throw new Error('bad distance');
          ensure(len);
          for (let k = 0; k < len; k++) { out[o] = out[o - dist]; o++; }
        }
      }
    }
    complete = true;
  } catch (e) { complete = false; }
  return { out: out.subarray(0, o), end: pos, complete };
}
function gunzip(bytes) {
  if (bytes[0] !== 0x1f || bytes[1] !== 0x8b) throw new Error('not gzip');
  const flg = bytes[3];
  let p = 10;
  if (flg & 4) p += 2 + u16le(bytes, p);
  if (flg & 8) { while (bytes[p]) p++; p++; }
  if (flg & 16) { while (bytes[p]) p++; p++; }
  if (flg & 2) p += 2;
  return inflateRaw(bytes, p).out;
}

// ---------------------------------------------------------------- deflate: LZ77 with fixed Huffman codes (small, steady, good enough for text)

function deflateRaw(data) {
  const out = [];
  let cur = 0, nbits = 0;
  const put = (v, n) => { cur |= v << nbits; nbits += n; while (nbits >= 8) { out.push(cur & 255); cur >>>= 8; nbits -= 8; } };
  const putRev = (code, len) => { let r = 0; for (let i = 0; i < len; i++) { r = (r << 1) | (code & 1); code >>= 1; } put(r, len); };
  const lit = (c) => { if (c < 144) putRev(0x30 + c, 8); else putRev(0x190 + c - 144, 9); };
  const sym = (s) => { if (s < 280) putRev(s - 256, 7); else putRev(0xC0 + s - 280, 8); };
  put(1, 1); put(1, 2);
  const n = data.length;
  const head = new Int32Array(1 << 15).fill(-1), prev = new Int32Array(Math.max(1, n));
  const hash = (i) => ((data[i] << 10) ^ (data[i + 1] << 5) ^ data[i + 2]) & 0x7fff;
  let i = 0;
  while (i < n) {
    let bestLen = 0, bestDist = 0;
    if (i + 2 < n) {
      const h = hash(i);
      let j = head[h], steps = 48;
      while (j >= 0 && i - j <= 32768 && steps--) {
        if (data[j + bestLen] === data[i + bestLen]) {
          let l = 0;
          const max = Math.min(258, n - i);
          while (l < max && data[j + l] === data[i + l]) l++;
          if (l > bestLen) { bestLen = l; bestDist = i - j; if (l === max) break; }
        }
        j = prev[j];
      }
      prev[i] = head[h]; head[h] = i;
    }
    if (bestLen >= 3) {
      let li = 0; while (li < 28 && LBASE[li + 1] <= bestLen) li++;
      sym(257 + li); if (LEXT[li]) put(bestLen - LBASE[li], LEXT[li]);
      let di = 0; while (di < 29 && DBASE[di + 1] <= bestDist) di++;
      putRev(di, 5); if (DEXT[di]) put(bestDist - DBASE[di], DEXT[di]);
      for (let k = 1; k < bestLen; k++) { const p = i + k; if (p + 2 < n) { const h = hash(p); prev[p] = head[h]; head[h] = p; } }
      i += bestLen;
    } else { lit(data[i]); i++; }
  }
  sym(256);
  if (nbits) out.push(cur & 255);
  return Uint8Array.from(out);
}

// ---------------------------------------------------------------- CRC-32

let CRC_TABLE = null;
function crc32(b) {
  if (!CRC_TABLE) { CRC_TABLE = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; CRC_TABLE[n] = c >>> 0; } }
  let c = 0xFFFFFFFF;
  for (let i = 0; i < b.length; i++) c = CRC_TABLE[(c ^ b[i]) & 255] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

// ---------------------------------------------------------------- zip files: reading (damaged ones too) and writing

const CP437 = 'ÇüéâäàåçêëèïîìÄÅÉæÆôöòûùÿÖÜ¢£¥₧ƒáíóúñÑªº¿⌐¬½¼¡«»░▒▓│┤╡╢╖╕╣║╗╝╜╛┐└┴┬├─┼╞╟╚╔╩╦╠═╬╧╨╤╥╙╘╒╓╫╪┘┌█▄▌▐▀αßΓπΣσµτΦΘΩδ∞φε∩≡±≥≤⌠⌡÷≈°∙·√ⁿ²■\u00a0';
function zipName(raw, utf8flag) {
  if (utf8flag || isValidUtf8(raw)) return decodeAs(raw, 'utf-8');
  let s = '';
  for (const c of raw) s += c < 128 ? String.fromCharCode(c) : CP437[c - 128];
  return s;
}
// returns { entries: [{name, method, size, csize, flags, encrypted, offset, read()}], notes: [], damaged }
function readZip(bytes) {
  const notes = [];
  let eocd = -1;
  for (let i = bytes.length - 22; i >= Math.max(0, bytes.length - 65557); i--) {
    if (bytes[i] === 0x50 && bytes[i + 1] === 0x4b && bytes[i + 2] === 5 && bytes[i + 3] === 6) { eocd = i; break; }
  }
  let entries = [];
  let damaged = false;
  if (eocd >= 0) {
    let count = u16le(bytes, eocd + 10), cdOff = u32le(bytes, eocd + 16);
    // zip64
    if ((count === 0xFFFF || cdOff === 0xFFFFFFFF) && eocd >= 20 && u32le(bytes, eocd - 20) === 0x07064b50) {
      const z64 = Number(u32le(bytes, eocd - 12)) + Number(u32le(bytes, eocd - 8)) * 4294967296;
      if (u32le(bytes, z64) === 0x06064b50) { count = u32le(bytes, z64 + 32); cdOff = u32le(bytes, z64 + 48) + u32le(bytes, z64 + 52) * 4294967296; }
    }
    let p = cdOff;
    // a zip glued onto something else: shift by the difference
    if (u32le(bytes, p) !== 0x02014b50) {
      const cdSize = u32le(bytes, eocd + 12);
      const guess = eocd - cdSize;
      if (guess >= 0 && u32le(bytes, guess) === 0x02014b50) { const shift = guess - cdOff; p = guess; notes.push({ code: 'zip-shifted', shift }); }
    }
    let ok = true;
    for (let k = 0; k < count; k++) {
      if (p + 46 > bytes.length || u32le(bytes, p) !== 0x02014b50) { ok = false; break; }
      const flags = u16le(bytes, p + 8), method = u16le(bytes, p + 10);
      let csize = u32le(bytes, p + 20), size = u32le(bytes, p + 24);
      const nlen = u16le(bytes, p + 28), elen = u16le(bytes, p + 30), clen = u16le(bytes, p + 32);
      let off = u32le(bytes, p + 42);
      const rawName = bytes.subarray(p + 46, p + 46 + nlen);
      // zip64 extra field
      let e = p + 46 + nlen;
      const eEnd = e + elen;
      while (e + 4 <= eEnd) {
        const id = u16le(bytes, e), sz = u16le(bytes, e + 2);
        if (id === 1) {
          let q = e + 4;
          if (size === 0xFFFFFFFF) { size = u32le(bytes, q) + u32le(bytes, q + 4) * 4294967296; q += 8; }
          if (csize === 0xFFFFFFFF) { csize = u32le(bytes, q) + u32le(bytes, q + 4) * 4294967296; q += 8; }
          if (off === 0xFFFFFFFF) { off = u32le(bytes, q) + u32le(bytes, q + 4) * 4294967296; }
        }
        e += 4 + sz;
      }
      entries.push({ name: zipName(rawName, flags & 0x800), method, size, csize, flags, encrypted: !!(flags & 1), local: off, crc: u32le(bytes, p + 16) });
      p += 46 + nlen + elen + clen;
    }
    if (!ok) { damaged = true; entries = []; }
    // fix offsets for shifted zips
    const shift = (notes.find((n) => n.code === 'zip-shifted') || {}).shift || 0;
    if (shift) for (const en of entries) en.local += shift;
  } else damaged = true;
  if (damaged) {
    // no usable directory: walk the local headers from the front, as a rescue
    entries = [];
    let p = 0;
    while (p + 30 <= bytes.length) {
      if (u32le(bytes, p) !== 0x04034b50) {
        const next = findSig(bytes, p + 1, 0x04034b50);
        if (next < 0) break;
        p = next; continue;
      }
      const flags = u16le(bytes, p + 6), method = u16le(bytes, p + 8);
      let csize = u32le(bytes, p + 18), size = u32le(bytes, p + 22);
      const nlen = u16le(bytes, p + 26), elen = u16le(bytes, p + 28);
      const name = zipName(bytes.subarray(p + 30, p + 30 + nlen), flags & 0x800);
      const dataStart = p + 30 + nlen + elen;
      if (flags & 8 || csize === 0 && method === 8) {
        // sizes come after the data: find where the data stops
        if (method === 8) { const r = inflateRaw(bytes, dataStart, 0); csize = r.end - dataStart; size = r.out.length; }
        else { const nx = findSig(bytes, dataStart, 0x04034b50); csize = (nx < 0 ? bytes.length : nx) - dataStart; size = csize; }
      }
      entries.push({ name, method, size, csize, flags, encrypted: !!(flags & 1), local: p, crc: u32le(bytes, p + 14), rescued: true });
      p = dataStart + csize;
    }
  }
  for (const en of entries) {
    en.read = () => readZipEntry(bytes, en);
  }
  return { entries, notes, damaged };
}
function findSig(bytes, from, sig) {
  const a = sig & 255, b = (sig >>> 8) & 255, c = (sig >>> 16) & 255, d = sig >>> 24;
  for (let i = from; i + 3 < bytes.length; i++) if (bytes[i] === a && bytes[i + 1] === b && bytes[i + 2] === c && bytes[i + 3] === d) return i;
  return -1;
}
// returns { data, complete }
function readZipEntry(bytes, en) {
  const p = en.local;
  if (u32le(bytes, p) !== 0x04034b50) return { data: new Uint8Array(0), complete: false };
  const start = p + 30 + u16le(bytes, p + 26) + u16le(bytes, p + 28);
  const end = Math.min(bytes.length, start + en.csize);
  if (en.encrypted) return { data: bytes.subarray(start, end), complete: false, encrypted: true };
  if (en.method === 0) return { data: bytes.subarray(start, end), complete: end - start === en.csize };
  if (en.method === 8) {
    const r = inflateRaw(bytes, start, en.size);
    return { data: r.out, complete: r.complete && start + en.csize <= bytes.length };
  }
  return { data: new Uint8Array(0), complete: false, unsupported: en.method };
}
function dosTime(d) {
  const t = (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1);
  const dd = ((d.getFullYear() - 1980) << 9) | ((d.getMonth() + 1) << 5) | d.getDate();
  return [t, dd];
}
// files: [{ name, data (Uint8Array or string), store }]
function writeZip(files, when) {
  const date = when || new Date(2026, 0, 1, 12, 0, 0);
  const [t, d] = dosTime(date);
  const parts = [], central = [];
  let offset = 0;
  for (const f of files) {
    const raw = typeof f.data === 'string' ? utf8Encode(f.data) : f.data;
    const nameBytes = utf8Encode(f.name);
    const utf = /[^\x20-\x7e]/.test(f.name) ? 0x800 : 0;
    let method = 0, body = raw;
    if (!f.store && raw.length > 64) { const z = deflateRaw(raw); if (z.length < raw.length) { method = 8; body = z; } }
    const crc = crc32(raw);
    const lh = new Uint8Array(30 + nameBytes.length);
    const dv = new DataView(lh.buffer);
    dv.setUint32(0, 0x04034b50, true); dv.setUint16(4, 20, true); dv.setUint16(6, utf, true); dv.setUint16(8, method, true);
    dv.setUint16(10, t, true); dv.setUint16(12, d, true); dv.setUint32(14, crc, true); dv.setUint32(18, body.length, true);
    dv.setUint32(22, raw.length, true); dv.setUint16(26, nameBytes.length, true); dv.setUint16(28, 0, true);
    lh.set(nameBytes, 30);
    const ch = new Uint8Array(46 + nameBytes.length);
    const cv = new DataView(ch.buffer);
    cv.setUint32(0, 0x02014b50, true); cv.setUint16(4, 20, true); cv.setUint16(6, 20, true); cv.setUint16(8, utf, true); cv.setUint16(10, method, true);
    cv.setUint16(12, t, true); cv.setUint16(14, d, true); cv.setUint32(16, crc, true); cv.setUint32(20, body.length, true); cv.setUint32(24, raw.length, true);
    cv.setUint16(28, nameBytes.length, true); cv.setUint32(38, f.name.endsWith('/') ? 0x10 : 0x81A40000, true); cv.setUint32(42, offset, true);
    ch.set(nameBytes, 46);
    parts.push(lh, body); central.push(ch);
    offset += lh.length + body.length;
  }
  const cdSize = central.reduce((s, c) => s + c.length, 0);
  const end = new Uint8Array(22);
  const ev = new DataView(end.buffer);
  ev.setUint32(0, 0x06054b50, true); ev.setUint16(8, files.length, true); ev.setUint16(10, files.length, true);
  ev.setUint32(12, cdSize, true); ev.setUint32(16, offset, true);
  return concatBytes([...parts, ...central, end]);
}

// ---------------------------------------------------------------- pictures: what kind and how big, from the bytes alone

function sniffImage(b) {
  if (!b || b.length < 4) return null;
  if (b[0] === 0xFF && b[1] === 0xD8) {
    let p = 2;
    while (p + 9 < b.length) {
      if (b[p] !== 0xFF) { p++; continue; }
      const m = b[p + 1];
      if (m >= 0xC0 && m <= 0xCF && m !== 0xC4 && m !== 0xC8 && m !== 0xCC) return { mime: 'image/jpeg', ext: 'jpg', height: u16be(b, p + 5), width: u16be(b, p + 7) };
      if (m === 0xD8 || m === 0x01 || (m >= 0xD0 && m <= 0xD7)) { p += 2; continue; }
      p += 2 + u16be(b, p + 2);
    }
    return { mime: 'image/jpeg', ext: 'jpg', width: 0, height: 0 };
  }
  if (bytesStartWith(b, [0x89, 0x50, 0x4E, 0x47])) return { mime: 'image/png', ext: 'png', width: u32be(b, 16), height: u32be(b, 20) };
  if (bytesStartWith(b, 'GIF8')) return { mime: 'image/gif', ext: 'gif', width: u16le(b, 6), height: u16le(b, 8) };
  if (bytesStartWith(b, 'BM')) return { mime: 'image/bmp', ext: 'bmp', width: u32le(b, 18), height: Math.abs(u32le(b, 22) | 0) };
  if (bytesStartWith(b, 'RIFF') && bytesStartWith(b, 'WEBP', 8)) {
    let w = 0, h = 0;
    if (bytesStartWith(b, 'VP8X', 12)) { w = 1 + (b[24] | (b[25] << 8) | (b[26] << 16)); h = 1 + (b[27] | (b[28] << 8) | (b[29] << 16)); }
    else if (bytesStartWith(b, 'VP8 ', 12)) { w = u16le(b, 26) & 0x3fff; h = u16le(b, 28) & 0x3fff; }
    else if (bytesStartWith(b, 'VP8L', 12)) { const v = u32le(b, 21); w = (v & 0x3fff) + 1; h = ((v >> 14) & 0x3fff) + 1; }
    return { mime: 'image/webp', ext: 'webp', width: w, height: h };
  }
  if ((b[0] === 0x49 && b[1] === 0x49 && b[2] === 42) || (b[0] === 0x4D && b[1] === 0x4D && b[3] === 42)) return { mime: 'image/tiff', ext: 'tif', width: 0, height: 0 };
  if (b[0] === 1 && b[1] === 0 && b[2] === 0 && b[3] === 0 && bytesStartWith(b, ' EMF', 40)) return { mime: 'image/emf', ext: 'emf', width: 0, height: 0 };
  if (bytesStartWith(b, [0xD7, 0xCD, 0xC6, 0x9A])) return { mime: 'image/wmf', ext: 'wmf', width: 0, height: 0 };
  const head = latin1(b, 0, Math.min(b.length, 400));
  if (/<svg[\s>]/i.test(head)) {
    const w = head.match(/\swidth="([\d.]+)/), h = head.match(/\sheight="([\d.]+)/);
    return { mime: 'image/svg+xml', ext: 'svg', width: w ? +w[1] : 0, height: h ? +h[1] : 0 };
  }
  return null;
}
const READER_IMAGES = new Set(['image/jpeg', 'image/png', 'image/gif', 'image/svg+xml']);
