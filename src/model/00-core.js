// ---------------------------------------------------------------------------
// Bytes, text and checksums

const enc = new TextEncoder();

function utf8Bytes(s) { return enc.encode(s); }

function latin1(bytes, start, end) {
  start = start || 0;
  end = end === undefined ? bytes.length : end;
  let out = '';
  for (let i = start; i < end; i += 8192) {
    out += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(end, i + 8192)));
  }
  return out;
}

function latin1Bytes(s) {
  const out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i) & 0xFF;
  return out;
}

function concat(parts) {
  let n = 0;
  for (const p of parts) n += p.length;
  const out = new Uint8Array(n);
  let o = 0;
  for (const p of parts) { out.set(p, o); o += p.length; }
  return out;
}

function indexOfBytes(hay, needle, from, to) {
  const end = (to === undefined ? hay.length : to) - needle.length;
  const first = needle[0];
  outer: for (let i = from || 0; i <= end; i++) {
    if (hay[i] !== first) continue;
    for (let k = 1; k < needle.length; k++) if (hay[i + k] !== needle[k]) continue outer;
    return i;
  }
  return -1;
}

function startsWithBytes(bytes, prefix, at) {
  at = at || 0;
  if (bytes.length - at < prefix.length) return false;
  for (let i = 0; i < prefix.length; i++) if (bytes[at + i] !== prefix[i]) return false;
  return true;
}

function u16(b, o) { return b[o] | (b[o + 1] << 8); }
function u32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }
function i32(b, o) { return b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24); }
function u64(b, o) { return u32(b, o) + u32(b, o + 4) * 4294967296; }

// Base64 that keeps going past damage and says so.
const B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
const B64_INDEX = new Int16Array(256).fill(-1);
for (let i = 0; i < 64; i++) B64_INDEX[B64.charCodeAt(i)] = i;
B64_INDEX['-'.charCodeAt(0)] = 62; // URL-safe variants turn up in some exports
B64_INDEX['_'.charCodeAt(0)] = 63;

function base64Decode(input) {
  const src = typeof input === 'string' ? latin1Bytes(input) : input;
  const out = new Uint8Array(Math.floor(src.length * 3 / 4) + 3);
  let o = 0, acc = 0, bits = 0, bad = 0, ended = false;
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (c === 61) { ended = true; continue; } // '='
    if (c === 13 || c === 10 || c === 32 || c === 9) continue;
    const v = B64_INDEX[c];
    if (v < 0) { bad++; continue; }
    if (ended) { ended = false; bits = 0; acc = 0; } // data after padding: chunks joined together
    acc = (acc << 6) | v;
    bits += 6;
    if (bits >= 8) { bits -= 8; out[o++] = (acc >> bits) & 0xFF; }
  }
  return { bytes: out.subarray(0, o), damaged: bad > 0, leftover: bits >= 6 };
}

function base64Encode(bytes, lineLength) {
  let s = '';
  const n = bytes.length;
  for (let i = 0; i < n; i += 3) {
    const a = bytes[i], b = i + 1 < n ? bytes[i + 1] : 0, c = i + 2 < n ? bytes[i + 2] : 0;
    s += B64[a >> 2] + B64[((a & 3) << 4) | (b >> 4)] +
      (i + 1 < n ? B64[((b & 15) << 2) | (c >> 6)] : '=') + (i + 2 < n ? B64[c & 63] : '=');
  }
  if (!lineLength) return s;
  const lines = [];
  for (let i = 0; i < s.length; i += lineLength) lines.push(s.slice(i, i + lineLength));
  return lines.join('\r\n');
}

function hexVal(c) {
  if (c >= 48 && c <= 57) return c - 48;
  if (c >= 65 && c <= 70) return c - 55;
  if (c >= 97 && c <= 102) return c - 87;
  return -1;
}

function qpDecode(src) {
  const out = new Uint8Array(src.length);
  let o = 0;
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    if (c !== 61) { out[o++] = c; continue; }
    // soft line break: '=' then optional spaces then CRLF or LF
    let j = i + 1;
    while (j < src.length && (src[j] === 32 || src[j] === 9)) j++;
    if (j < src.length && src[j] === 13 && src[j + 1] === 10) { i = j + 1; continue; }
    if (j < src.length && src[j] === 10) { i = j; continue; }
    if (j >= src.length) { i = j; continue; }
    const h = hexVal(src[i + 1]), l = hexVal(src[i + 2]);
    if (h >= 0 && l >= 0) { out[o++] = (h << 4) | l; i += 2; } else out[o++] = c;
  }
  return out.subarray(0, o);
}

function uuDecodeLines(lines) {
  const out = [];
  for (const line of lines) {
    if (!line.length) continue;
    const n = (line.charCodeAt(0) - 32) & 63;
    if (n === 0) break;
    const bytes = [];
    for (let i = 1; i < line.length; i += 4) {
      const c = [0, 1, 2, 3].map(k => (line.charCodeAt(i + k) - 32) & 63);
      bytes.push((c[0] << 2) | (c[1] >> 4), ((c[1] & 15) << 4) | (c[2] >> 2), ((c[2] & 3) << 6) | c[3]);
    }
    for (let k = 0; k < n && k < bytes.length; k++) out.push(bytes[k] & 0xFF);
  }
  return new Uint8Array(out);
}

const CRC_TABLE = new Uint32Array(256);
for (let n = 0; n < 256; n++) {
  let c = n;
  for (let k = 0; k < 8; k++) c = (c & 1) ? (0xEDB88320 ^ (c >>> 1)) : (c >>> 1);
  CRC_TABLE[n] = c >>> 0;
}

function crc32(bytes, seed) {
  let c = (seed === undefined ? 0 : seed) ^ 0xFFFFFFFF;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
  return (c ^ 0xFFFFFFFF) >>> 0;
}

// The compressed-RTF header uses the same table with no inversion.
function rtfCrc(bytes) {
  let c = 0;
  for (let i = 0; i < bytes.length; i++) c = CRC_TABLE[(c ^ bytes[i]) & 0xFF] ^ (c >>> 8);
  return c >>> 0;
}

const SHA_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
  0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
  0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
  0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
  0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
  0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2]);

// SHA-256 that can be fed a piece at a time (a 4 GB mailbox is hashed as it is written).
class Sha256 {
  constructor() {
    this.H = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
    this.W = new Uint32Array(64);
    this.buf = new Uint8Array(64);
    this.used = 0;
    this.length = 0;
  }
  block(b, o) {
    const H = this.H, W = this.W;
    for (let t = 0; t < 16; t++) W[t] = (b[o + 4 * t] << 24) | (b[o + 4 * t + 1] << 16) | (b[o + 4 * t + 2] << 8) | b[o + 4 * t + 3];
    for (let t = 16; t < 64; t++) {
      const x = W[t - 15], y = W[t - 2];
      const s0 = ((x >>> 7) | (x << 25)) ^ ((x >>> 18) | (x << 14)) ^ (x >>> 3);
      const s1 = ((y >>> 17) | (y << 15)) ^ ((y >>> 19) | (y << 13)) ^ (y >>> 10);
      W[t] = (W[t - 16] + s0 + W[t - 7] + s1) | 0;
    }
    let a = H[0], bb = H[1], c = H[2], d = H[3], e = H[4], f = H[5], g = H[6], h = H[7];
    for (let t = 0; t < 64; t++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + S1 + ch + SHA_K[t] + W[t]) | 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const maj = (a & bb) ^ (a & c) ^ (bb & c);
      const t2 = (S0 + maj) | 0;
      h = g; g = f; f = e; e = (d + t1) | 0; d = c; c = bb; bb = a; a = (t1 + t2) | 0;
    }
    H[0] += a; H[1] += bb; H[2] += c; H[3] += d; H[4] += e; H[5] += f; H[6] += g; H[7] += h;
  }
  update(bytes) {
    let i = 0;
    const n = bytes.length;
    this.length += n;
    if (this.used) {
      const take = Math.min(64 - this.used, n);
      this.buf.set(bytes.subarray(0, take), this.used);
      this.used += take;
      i = take;
      if (this.used < 64) return this;
      this.block(this.buf, 0);
      this.used = 0;
    }
    for (; i + 64 <= n; i += 64) this.block(bytes, i);
    if (i < n) { this.buf.set(bytes.subarray(i), 0); this.used = n - i; }
    return this;
  }
  digest() {
    const n = this.length;
    const tail = new Uint8Array(this.used < 56 ? 64 : 128);
    tail.set(this.buf.subarray(0, this.used));
    tail[this.used] = 0x80;
    const bitsHi = Math.floor(n / 0x20000000), bitsLo = (n * 8) >>> 0;
    const L = tail.length;
    tail[L - 8] = bitsHi >>> 24; tail[L - 7] = bitsHi >>> 16; tail[L - 6] = bitsHi >>> 8; tail[L - 5] = bitsHi;
    tail[L - 4] = bitsLo >>> 24; tail[L - 3] = bitsLo >>> 16; tail[L - 2] = bitsLo >>> 8; tail[L - 1] = bitsLo;
    for (let o = 0; o < L; o += 64) this.block(tail, o);
    let hex = '';
    for (let k = 0; k < 8; k++) hex += (this.H[k] >>> 0).toString(16).padStart(8, '0');
    return hex;
  }
}

function sha256(bytes) { return new Sha256().update(bytes).digest(); }

// ---------------------------------------------------------------------------
// Character sets. Labels follow the WHATWG Encoding Standard, which is what
// browsers use; the Python companion maps to the same tables.

const CHARSET_ALIASES = {
  'utf8': 'utf-8', 'unicode-1-1-utf-8': 'utf-8', 'x-unicode20utf8': 'utf-8',
  'cp1250': 'windows-1250', 'cp1251': 'windows-1251', 'cp1252': 'windows-1252', 'cp1253': 'windows-1253',
  'cp1254': 'windows-1254', 'cp1255': 'windows-1255', 'cp1256': 'windows-1256', 'cp1257': 'windows-1257',
  'cp1258': 'windows-1258', 'win-1250': 'windows-1250', 'win-1252': 'windows-1252', 'x-cp1250': 'windows-1250',
  'cp936': 'gbk', 'cp932': 'shift_jis', 'cp949': 'euc-kr', 'cp950': 'big5', 'x-gbk': 'gbk',
  'iso8859-1': 'windows-1252', 'iso8859-2': 'iso-8859-2', 'iso8859-15': 'iso-8859-15',
  'latin-2': 'iso-8859-2', 'latin2': 'iso-8859-2', 'ascii': 'windows-1252', 'us-ascii': 'windows-1252',
  'iso-8859-1': 'windows-1252', 'latin1': 'windows-1252', 'latin-1': 'windows-1252', 'ansi_x3.4-1968': 'windows-1252',
};

const CODEPAGES = {
  65001: 'utf-8', 1200: 'utf-16le', 1201: 'utf-16be', 20127: 'windows-1252', 28591: 'windows-1252',
  28592: 'iso-8859-2', 28593: 'iso-8859-3', 28594: 'iso-8859-4', 28595: 'iso-8859-5', 28596: 'iso-8859-6',
  28597: 'iso-8859-7', 28598: 'iso-8859-8', 28599: 'windows-1254', 28605: 'iso-8859-15',
  874: 'windows-874', 932: 'shift_jis', 936: 'gbk', 949: 'euc-kr', 950: 'big5', 20866: 'koi8-r', 21866: 'koi8-u',
  10000: 'macintosh', 50220: 'iso-2022-jp', 51932: 'euc-jp', 51949: 'euc-kr', 54936: 'gb18030', 866: 'ibm866',
};
for (let cp = 1250; cp <= 1258; cp++) CODEPAGES[cp] = 'windows-' + cp;

function codepageLabel(cp) { return CODEPAGES[cp] || 'windows-1252'; }

const decoderCache = {};
function getDecoder(label) {
  if (label in decoderCache) return decoderCache[label];
  let d = null;
  try { d = new TextDecoder(label); } catch (e) { d = null; }
  decoderCache[label] = d;
  return d;
}

function normaliseCharset(label) {
  let l = String(label || '').trim().toLowerCase().replace(/^["']|["']$/g, '');
  l = l.split('*')[0];
  return CHARSET_ALIASES[l] || l;
}

function utf7Decode(bytes) {
  const s = latin1(bytes);
  let out = '';
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if (ch !== '+') { out += ch; continue; }
    let j = i + 1;
    if (s[j] === '-') { out += '+'; i = j; continue; }
    let acc = 0, bits = 0, units = [];
    while (j < s.length && B64_INDEX[s.charCodeAt(j)] >= 0 && s[j] !== '-' && s[j] !== '_') {
      acc = (acc << 6) | B64_INDEX[s.charCodeAt(j)]; bits += 6;
      if (bits >= 16) { bits -= 16; units.push((acc >> bits) & 0xFFFF); }
      j++;
    }
    out += String.fromCharCode.apply(null, units);
    i = (s[j] === '-') ? j : j - 1;
  }
  return out;
}

function isValidUtf8(bytes) {
  try { new TextDecoder('utf-8', { fatal: true }).decode(bytes); return true; } catch (e) { return false; }
}

function hasHighBytes(bytes) {
  for (let i = 0; i < bytes.length; i++) if (bytes[i] > 127) return true;
  return false;
}

// Decode bytes in a named character set, falling back sensibly.
// Returns {text, charset, note} where note is null or a short reason.
function decodeText(bytes, label) {
  const want = normaliseCharset(label);
  if (want === 'utf-7' || want === 'unicode-1-1-utf-7') return { text: utf7Decode(bytes), charset: 'utf-7', note: null };
  if (want === 'utf-16' || want === 'unicode') {
    // The byte order mark decides; without one, RFC 2781 says big-endian, Microsoft's "unicode" little-endian.
    const label = bytes[0] === 0xFE && bytes[1] === 0xFF ? 'utf-16be' : bytes[0] === 0xFF && bytes[1] === 0xFE ? 'utf-16le' : want === 'unicode' ? 'utf-16le' : 'utf-16be';
    return { text: getDecoder(label).decode(bytes), charset: label, note: null };
  }
  if (!want) {
    if (!hasHighBytes(bytes)) return { text: latin1(bytes), charset: 'us-ascii', note: null };
    if (isValidUtf8(bytes)) return { text: getDecoder('utf-8').decode(bytes), charset: 'utf-8', note: null };
    return { text: getDecoder('windows-1252').decode(bytes), charset: 'windows-1252', note: 'no-charset' };
  }
  if (want === 'utf-8' && hasHighBytes(bytes) && !isValidUtf8(bytes)) {
    return { text: getDecoder('windows-1252').decode(bytes), charset: 'windows-1252', note: 'wrong-charset' };
  }
  const dec = getDecoder(want);
  if (dec) return { text: dec.decode(bytes), charset: want, note: null };
  if (!hasHighBytes(bytes)) return { text: latin1(bytes), charset: 'us-ascii', note: null };
  if (isValidUtf8(bytes)) return { text: getDecoder('utf-8').decode(bytes), charset: 'utf-8', note: 'unknown-charset' };
  return { text: getDecoder('windows-1252').decode(bytes), charset: 'windows-1252', note: 'unknown-charset' };
}

function decodeCodepage(bytes, cp) {
  let end = bytes.length;
  while (end > 0 && bytes[end - 1] === 0) end--;
  return decodeText(bytes.subarray(0, end), codepageLabel(cp)).text;
}

function utf16le(bytes) {
  let end = bytes.length - (bytes.length % 2);
  while (end >= 2 && bytes[end - 1] === 0 && bytes[end - 2] === 0) end -= 2;
  return getDecoder('utf-16le').decode(bytes.subarray(0, end));
}

// Notes are short codes with plain-English text, so both versions can be compared.
const NOTE_TEXT = {
  'no-charset': 'No character set was given, so the text was read as Western European (Windows-1252).',
  'wrong-charset': 'The text said it was UTF-8 but was not, so it was read as Western European (Windows-1252).',
  'unknown-charset': 'The text uses a character set this tool does not know, so a close match was used.',
  'damaged-base64': 'Part of an attachment was damaged in transit; what could be read was kept, but the file may not open.',
  'no-end-boundary': 'The message has no closing marker after its last part, so it may have been cut short.',
  'cut-short': 'This message stops part-way through, so the last part is incomplete.',
  'no-date': 'The message has no date, so it sorts to the end.',
  'date-guessed': 'The date was written in an unusual way and was read as closely as possible.',
  'signed': 'The sender signed this message digitally. The text is shown; the signature itself is not checked here.',
  'encrypted': 'This message is encrypted (S/MIME or PGP). Only the recipient\u2019s mail app, with their private key, can open it.',
  'rights-protected': 'This message is protected by Microsoft rights management and can only be opened in Outlook by the people it was sent to.',
  'tnef-opened': 'Outlook wrapped this message\u2019s attachments in winmail.dat. It has been opened and the files inside are listed.',
  'rtf-body': 'The text was stored as Outlook rich text (RTF) and has been converted.',
  'html-from-rtf': 'The formatted text was stored inside Outlook rich text and has been unwrapped.',
  'by-reference': 'An attachment was a link to a file on the sender\u2019s computer, so the file itself was never sent.',
  'ole-object': 'An embedded Office object could not be extracted on its own.',
  'deleted': 'Your mail program had deleted this message but not yet cleared it from the file.',
  'uuencoded': 'An old-style (uuencoded) attachment was found in the text and taken out as a file.',
  'nested-limit': 'Messages were attached inside messages too many levels deep; the innermost ones were not opened.',
  'meeting': 'This is a meeting or calendar item rather than an ordinary email.',
  'emlx-partial': 'Apple Mail kept this message\u2019s attachments in separate files next to it, so they are not inside this one.',
  'locked-zip': 'This zip is locked with a password, so the files inside could not be read.',
  'not-a-message': 'Outlook item of a kind other than an email (for example a contact or task); what could be read is shown.',
};

function note(code, extra) {
  return { code, text: NOTE_TEXT[code] || code, extra: extra || '' };
}
