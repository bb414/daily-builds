// Bytes, hashes and ciphers. Everything here is plain arithmetic on Uint8Arrays so it runs the
// same in a page, in a worker and in Node.js.

const Core = (() => {
  const enc = new TextEncoder();

  function utf8(str) { return enc.encode(str); }

  function bin(str) {                                   // "binary" string (one char per byte) to bytes
    const out = new Uint8Array(str.length);
    for (let i = 0; i < str.length; i++) out[i] = str.charCodeAt(i) & 255;
    return out;
  }

  function str(bytes, from = 0, to = bytes.length) {     // bytes to "binary" string
    let out = '';
    for (let i = from; i < to; i += 8192) {
      out += String.fromCharCode.apply(null, bytes.subarray(i, Math.min(to, i + 8192)));
    }
    return out;
  }

  function concat(parts) {
    let n = 0;
    for (const p of parts) n += p.length;
    const out = new Uint8Array(n);
    n = 0;
    for (const p of parts) { out.set(p, n); n += p.length; }
    return out;
  }

  function indexOf(bytes, needle, from = 0, to = bytes.length) {
    const n = typeof needle === 'string' ? bin(needle) : needle;
    const first = n[0];
    outer: for (let i = from; i <= to - n.length; i++) {
      if (bytes[i] !== first) continue;
      for (let j = 1; j < n.length; j++) if (bytes[i + j] !== n[j]) continue outer;
      return i;
    }
    return -1;
  }

  function lastIndexOf(bytes, needle, from = bytes.length) {
    const n = bin(needle);
    outer: for (let i = Math.min(from, bytes.length - n.length); i >= 0; i--) {
      for (let j = 0; j < n.length; j++) if (bytes[i + j] !== n[j]) continue outer;
      return i;
    }
    return -1;
  }

  // Two independent 32-bit hashes glued together: quick, and enough to spot identical content.
  function quickHash(bytes, seed = 0) {
    let a = 0x811c9dc5 ^ seed, b = 0x1b873593 ^ bytes.length;
    for (let i = 0; i < bytes.length; i++) {
      a = Math.imul(a ^ bytes[i], 0x01000193);
      b = Math.imul(b ^ (bytes[i] + i), 0x5bd1e995); b ^= b >>> 15;
    }
    return (a >>> 0).toString(16).padStart(8, '0') + (b >>> 0).toString(16).padStart(8, '0');
  }

  // ---- MD5 and RC4, needed only to open older locked PDFs -----------------------------------
  const S = [7, 12, 17, 22, 5, 9, 14, 20, 4, 11, 16, 23, 6, 10, 15, 21];
  const K = new Int32Array(64);
  for (let i = 0; i < 64; i++) K[i] = Math.floor(Math.abs(Math.sin(i + 1)) * 4294967296) | 0;

  function md5(data) {
    const len = data.length, blocks = ((len + 8) >>> 6) + 1;
    const buf = new Uint8Array(blocks * 64);
    buf.set(data); buf[len] = 0x80;
    const view = new DataView(buf.buffer);
    view.setUint32(buf.length - 8, (len << 3) >>> 0, true);
    view.setUint32(buf.length - 4, Math.floor(len / 0x20000000), true);
    let a0 = 0x67452301, b0 = 0xefcdab89 | 0, c0 = 0x98badcfe | 0, d0 = 0x10325476;
    const m = new Int32Array(16);
    for (let off = 0; off < buf.length; off += 64) {
      for (let i = 0; i < 16; i++) m[i] = view.getInt32(off + i * 4, true);
      let a = a0, b = b0, c = c0, d = d0;
      for (let i = 0; i < 64; i++) {
        let f, g;
        if (i < 16) { f = (b & c) | (~b & d); g = i; }
        else if (i < 32) { f = (d & b) | (~d & c); g = (5 * i + 1) & 15; }
        else if (i < 48) { f = b ^ c ^ d; g = (3 * i + 5) & 15; }
        else { f = c ^ (b | ~d); g = (7 * i) & 15; }
        const t = (a + f + K[i] + m[g]) | 0;
        const s = S[(i >> 4) * 4 + (i & 3)];
        a = d; d = c; c = b; b = (b + ((t << s) | (t >>> (32 - s)))) | 0;
      }
      a0 = (a0 + a) | 0; b0 = (b0 + b) | 0; c0 = (c0 + c) | 0; d0 = (d0 + d) | 0;
    }
    const out = new Uint8Array(16), ov = new DataView(out.buffer);
    [a0, b0, c0, d0].forEach((v, i) => ov.setInt32(i * 4, v, true));
    return out;
  }

  function rc4(key, data) {
    const s = new Uint8Array(256);
    for (let i = 0; i < 256; i++) s[i] = i;
    for (let i = 0, j = 0; i < 256; i++) {
      j = (j + s[i] + key[i % key.length]) & 255;
      const t = s[i]; s[i] = s[j]; s[j] = t;
    }
    const out = new Uint8Array(data.length);
    for (let n = 0, i = 0, j = 0; n < data.length; n++) {
      i = (i + 1) & 255; j = (j + s[i]) & 255;
      const t = s[i]; s[i] = s[j]; s[j] = t;
      out[n] = data[n] ^ s[(s[i] + s[j]) & 255];
    }
    return out;
  }

  // ---- AES (CBC), both directions because newer locked PDFs hash with the forward cipher ------
  const SBOX = new Uint8Array(256), INV = new Uint8Array(256);
  (() => {
    let p = 1, q = 1;
    do {
      p = p ^ ((p << 1) & 255) ^ (p & 0x80 ? 0x1b : 0);
      q ^= q << 1; q ^= q << 2; q ^= q << 4; q &= 255;
      if (q & 0x80) q ^= 0x09;
      const x = q ^ ((q << 1) | (q >> 7)) ^ ((q << 2) | (q >> 6)) ^ ((q << 3) | (q >> 5)) ^ ((q << 4) | (q >> 4));
      SBOX[p] = (x ^ 0x63) & 255;
    } while (p !== 1);
    SBOX[0] = 0x63;
    for (let i = 0; i < 256; i++) INV[SBOX[i]] = i;
  })();
  const mul = (a, b) => { let r = 0; while (b) { if (b & 1) r ^= a; a = ((a << 1) ^ (a & 0x80 ? 0x1b : 0)) & 255; b >>= 1; } return r; };
  const M9 = new Uint8Array(256), M11 = new Uint8Array(256), M13 = new Uint8Array(256), M14 = new Uint8Array(256), M2 = new Uint8Array(256);
  for (let i = 0; i < 256; i++) { M2[i] = mul(i, 2); M9[i] = mul(i, 9); M11[i] = mul(i, 11); M13[i] = mul(i, 13); M14[i] = mul(i, 14); }

  function expandKey(key) {
    const nk = key.length / 4, rounds = nk + 6, w = new Uint8Array(16 * (rounds + 1));
    w.set(key);
    let rcon = 1;
    for (let i = key.length; i < w.length; i += 4) {
      let t = [w[i - 4], w[i - 3], w[i - 2], w[i - 1]];
      if (i % key.length === 0) {
        t = [SBOX[t[1]] ^ rcon, SBOX[t[2]], SBOX[t[3]], SBOX[t[0]]];
        rcon = mul(rcon, 2);
      } else if (nk > 6 && i % key.length === 16) t = t.map((v) => SBOX[v]);
      for (let j = 0; j < 4; j++) w[i + j] = w[i + j - key.length] ^ t[j];
    }
    return { w, rounds };
  }

  function aesDecrypt(key, data, iv, unpad = true) {
    const { w, rounds } = expandKey(key);
    let start = 0;
    if (!iv) { iv = data.subarray(0, 16); start = 16; }
    const n = (data.length - start) >> 4;
    if (n <= 0) return new Uint8Array(0);
    const out = new Uint8Array(n * 16), s = new Uint8Array(16), t = new Uint8Array(16);
    let prev = iv;
    for (let b = 0; b < n; b++) {
      const off = start + b * 16;
      for (let i = 0; i < 16; i++) s[i] = data[off + i] ^ w[rounds * 16 + i];
      for (let r = rounds - 1; r >= 0; r--) {
        for (let c = 0; c < 4; c++) for (let i = 0; i < 4; i++) t[((c + i) & 3) * 4 + i] = INV[s[c * 4 + i]];
        for (let i = 0; i < 16; i++) t[i] ^= w[r * 16 + i];
        if (r === 0) { s.set(t); break; }
        for (let c = 0; c < 16; c += 4) {
          const a = t[c], d = t[c + 1], e = t[c + 2], f = t[c + 3];
          s[c] = M14[a] ^ M11[d] ^ M13[e] ^ M9[f];
          s[c + 1] = M9[a] ^ M14[d] ^ M11[e] ^ M13[f];
          s[c + 2] = M13[a] ^ M9[d] ^ M14[e] ^ M11[f];
          s[c + 3] = M11[a] ^ M13[d] ^ M9[e] ^ M14[f];
        }
      }
      for (let i = 0; i < 16; i++) out[b * 16 + i] = s[i] ^ prev[i];
      prev = data.subarray(off, off + 16);
    }
    if (!unpad) return out;
    const pad = out[out.length - 1];
    return pad >= 1 && pad <= 16 ? out.subarray(0, out.length - pad) : out;
  }

  function aesEncryptNoPad(key, data, iv) {
    const { w, rounds } = expandKey(key);
    const out = new Uint8Array(data.length), s = new Uint8Array(16), t = new Uint8Array(16);
    let prev = iv;
    for (let off = 0; off + 16 <= data.length; off += 16) {
      for (let i = 0; i < 16; i++) s[i] = data[off + i] ^ prev[i] ^ w[i];
      for (let r = 1; r <= rounds; r++) {
        for (let c = 0; c < 4; c++) for (let i = 0; i < 4; i++) t[c * 4 + i] = SBOX[s[((c + i) & 3) * 4 + i]];
        if (r < rounds) {
          for (let c = 0; c < 16; c += 4) {
            const a = t[c], b = t[c + 1], d = t[c + 2], e = t[c + 3], x = a ^ b ^ d ^ e;
            t[c] = a ^ x ^ M2[a ^ b]; t[c + 1] = b ^ x ^ M2[b ^ d]; t[c + 2] = d ^ x ^ M2[d ^ e]; t[c + 3] = e ^ x ^ M2[e ^ a];
          }
        }
        for (let i = 0; i < 16; i++) s[i] = t[i] ^ w[r * 16 + i];
      }
      out.set(s, off);
      prev = out.subarray(off, off + 16);
    }
    return out;
  }

  // ---- SHA-2 ---------------------------------------------------------------------------------
  function primes(n) {
    const out = [];
    for (let c = 2; out.length < n; c++) if (out.every((p) => c % p)) out.push(c);
    return out;
  }
  function rootBits(p, cube, bits) {                    // first `bits` bits of the fractional part
    const scale = 1n << BigInt(bits), power = cube ? 3n : 2n;
    const target = BigInt(p) * scale ** power;
    let lo = 0n, hi = BigInt(p) * scale;
    while (lo < hi) { const mid = (lo + hi + 1n) >> 1n; if (mid ** power <= target) lo = mid; else hi = mid - 1n; }
    return lo & (scale - 1n);
  }
  let k256 = null, k512 = null;
  function sha256(data) {
    if (!k256) k256 = Int32Array.from(primes(64), (p) => Number(rootBits(p, true, 32)) | 0);
    const h = Int32Array.from(primes(8), (p) => Number(rootBits(p, false, 32)) | 0);
    const blocks = ((data.length + 8) >>> 6) + 1, buf = new Uint8Array(blocks * 64), view = new DataView(buf.buffer);
    buf.set(data); buf[data.length] = 0x80;
    view.setUint32(buf.length - 4, (data.length << 3) >>> 0);
    view.setUint32(buf.length - 8, Math.floor(data.length / 0x20000000));
    const w = new Int32Array(64), rr = (x, n) => (x >>> n) | (x << (32 - n));
    for (let off = 0; off < buf.length; off += 64) {
      for (let i = 0; i < 16; i++) w[i] = view.getInt32(off + i * 4);
      for (let i = 16; i < 64; i++) {
        const a = w[i - 15], b = w[i - 2];
        w[i] = (w[i - 16] + (rr(a, 7) ^ rr(a, 18) ^ (a >>> 3)) + w[i - 7] + (rr(b, 17) ^ rr(b, 19) ^ (b >>> 10))) | 0;
      }
      let [a, b, c, d, e, f, g, hh] = h;
      for (let i = 0; i < 64; i++) {
        const t1 = (hh + (rr(e, 6) ^ rr(e, 11) ^ rr(e, 25)) + ((e & f) ^ (~e & g)) + k256[i] + w[i]) | 0;
        const t2 = ((rr(a, 2) ^ rr(a, 13) ^ rr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
        hh = g; g = f; f = e; e = (d + t1) | 0; d = c; c = b; b = a; a = (t1 + t2) | 0;
      }
      [a, b, c, d, e, f, g, hh].forEach((v, i) => { h[i] = (h[i] + v) | 0; });
    }
    const out = new Uint8Array(32), ov = new DataView(out.buffer);
    h.forEach((v, i) => ov.setInt32(i * 4, v));
    return out;
  }
  function sha512(data, short = false) {                // short = SHA-384
    if (!k512) k512 = primes(80).map((p) => rootBits(p, true, 64));
    const M = (1n << 64n) - 1n, rr = (x, n) => ((x >> n) | (x << (64n - n))) & M;
    const h = primes(16).slice(short ? 8 : 0, short ? 16 : 8).map((p) => rootBits(p, false, 64));
    const blocks = ((data.length + 16) >>> 7) + 1, buf = new Uint8Array(blocks * 128), view = new DataView(buf.buffer);
    buf.set(data); buf[data.length] = 0x80;
    view.setBigUint64(buf.length - 8, BigInt(data.length) * 8n);
    const w = new Array(80);
    for (let off = 0; off < buf.length; off += 128) {
      for (let i = 0; i < 16; i++) w[i] = view.getBigUint64(off + i * 8);
      for (let i = 16; i < 80; i++) {
        const a = w[i - 15], b = w[i - 2];
        w[i] = (w[i - 16] + (rr(a, 1n) ^ rr(a, 8n) ^ (a >> 7n)) + w[i - 7] + (rr(b, 19n) ^ rr(b, 61n) ^ (b >> 6n))) & M;
      }
      let [a, b, c, d, e, f, g, hh] = h;
      for (let i = 0; i < 80; i++) {
        const t1 = (hh + (rr(e, 14n) ^ rr(e, 18n) ^ rr(e, 41n)) + ((e & f) ^ (~e & M & g)) + k512[i] + w[i]) & M;
        const t2 = ((rr(a, 28n) ^ rr(a, 34n) ^ rr(a, 39n)) + ((a & b) ^ (a & c) ^ (b & c))) & M;
        hh = g; g = f; f = e; e = (d + t1) & M; d = c; c = b; b = a; a = (t1 + t2) & M;
      }
      [a, b, c, d, e, f, g, hh].forEach((v, i) => { h[i] = (h[i] + v) & M; });
    }
    const out = new Uint8Array(64), ov = new DataView(out.buffer);
    h.forEach((v, i) => ov.setBigUint64(i * 8, v));
    return short ? out.slice(0, 48) : out;
  }

  // ---- small things the rest of the model shares ---------------------------------------------
  function size(bytes) {                                // file sizes the way people say them
    if (bytes < 1000) return `${bytes} bytes`;
    if (bytes < 999500) return `${Math.round(bytes / 1000)} KB`;
    const mb = bytes / 1e6;
    return `${mb.toFixed(mb < 10 ? 2 : 1).replace(/\.?0+$/, '')} MB`;
  }
  const plural = (n, one, many) => `${n} ${n === 1 ? one : many || `${one}s`}`;
  const round = (n, places = 3) => { const k = 10 ** places; return Math.round(n * k) / k; };
  const range = (a, b) => (a === b ? `page ${a}` : b === a + 1 ? `pages ${a} and ${b}` : `pages ${a} to ${b}`);
  function listOf(words) {
    if (words.length < 2) return words.join('');
    return `${words.slice(0, -1).join(', ')} and ${words[words.length - 1]}`;
  }

  return { utf8, bin, str, concat, indexOf, lastIndexOf, quickHash, md5, rc4, aesDecrypt, aesEncryptNoPad, sha256, sha512, size, plural, round, range, listOf };
})();
